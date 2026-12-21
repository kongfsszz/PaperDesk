"""Compare the pending queue to the local library. No deletion and no network."""
from contextlib import closing
import collections
import csv
from datetime import datetime
import hashlib
import itertools
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
import fitz
import os
import threading
from source_probe import BASE, STATE, fingerprint

LOCK=threading.Lock()

def normalized(s):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',s or '').casefold())

def identify(rid,raw,path,digest,pending):
    m=json.loads(raw)
    return dict(id=rid,m=m,path=path,digest=digest,pending=pending,
                title=normalized(m.get('title')),doi=(m.get('doi') or '').lower().strip(),
                rev=hashlib.sha256((str(pending)+'\0'+path+'\0'+digest+'\0'+raw).encode()).hexdigest())

def records(db):
    return {r[0]:identify(*r) for r in db.execute('SELECT id,info,path,digest,pending FROM records WHERE pending IN(0,2)')}

def is_wait(r):
    return r['pending']==0 and r['m']['status']=='待确认'

def valid_path(root,r,deleted=False):
    rel=Path(r['path'])
    area='论文回收站' if deleted else ('重复下载' if r['m']['status']=='重复下载' else '论文库')
    if not rel.parts or rel.parts[0]!=area or rel.is_absolute() or rel.drive or '..' in rel.parts or ':' in r['path'] or rel.suffix.lower() not in ('.pdf','.caj'):
        raise ValueError('文件不在归档区')
    file=root/rel
    here=root
    for piece in rel.parts:
        here=here/piece
        if getattr(here.lstat(),'st_file_attributes',0)&0x400:raise ValueError('文件或目录包含链接')
    if not file.is_file() or file.resolve()!=file:raise ValueError('原件不可用')
    return file

def reading(db,rid):
    rows=db.execute('SELECT page,text FROM pages WHERE record=? ORDER BY page',(rid,)).fetchall()
    # The index is used to find candidates only. Render the actual PDFs before labelling a match.
    text='\n'.join(str(n)+' '+normalized(raw) for n,raw in rows)
    return hashlib.sha256(text.encode()).hexdigest() if len(text)>800 else ''

def visual(a,b):
    if a.suffix.lower()!='.pdf' or b.suffix.lower()!='.pdf':return {}
    with fitz.open(str(a)) as x,fitz.open(str(b)) as y:
        if len(x)!=len(y) or not len(x) or x.needs_pass or y.needs_pass:return {}
        changes=[];words=[];notes=[]
        for n,(one,two) in enumerate(zip(x,y),1):
            if len(one.annot_xrefs())!=len(two.annot_xrefs()):notes.append(n)
            if one.get_text()!=two.get_text():words.append(n)
            if max(one.rect.get_area(),two.rect.get_area())>3500000:return {}
            if one.rect!=two.rect or one.get_pixmap(dpi=120).digest!=two.get_pixmap(dpi=120).digest:
                changes.append(n)
        return dict(count=len(x),diff=changes,text_diff=words,annotation_count_diff=notes,
                    outline_diff=x.get_toc()!=y.get_toc(),attachment_count=x.embfile_count()+y.embfile_count())

def compare(root,db,known,full=False):
    with LOCK:
        cache=root/'运行数据'/'查重快照.json'
        try:old=json.loads(cache.read_text(encoding='utf8'))
        except (OSError,ValueError):old={}
        active={i:d for i,d in known.items() if d['pending']==0}
        folders={};facts={};bad=[]
        for i,d in active.items():
            prior=old.get('files',{}).get(str(i),{})
            try:
                f=valid_path(root,d);st=f.stat()
                sign=[d['digest'],st.st_size,st.st_mtime_ns]
                if not full and sign==prior.get('sign'):
                    facts[i]=prior
                else:
                    if fingerprint(f)!=d['digest']:raise ValueError()
                    facts[i]={'sign':sign,'text':reading(db,i)}
                folders[i]=f
            except (OSError,ValueError):
                bad.append(i)
        pairs=collections.defaultdict(list)
        for kind in ('digest','text','title','doi'):
            buckets=collections.defaultdict(list)
            for i,d in active.items():
                val=facts.get(i,{}).get('text') if kind=='text' else d[kind]
                if val and (kind not in ('digest','text') or i in facts):buckets[val].append(i)
            for members in buckets.values():
                for i,j in itertools.combinations(sorted(members),2):
                    if is_wait(active[i]) or is_wait(active[j]):pairs[(i,j)].append(kind)
        comparisons={}
        for (i,j),tags in pairs.items():
            key=f'{i}-{j}'
            v={}
            if 'text' in tags and 'digest' not in tags:
                prev=old.get('pairs',{}).get(key,{})
                if not full and all(facts[x]==old.get('files',{}).get(str(x)) for x in (i,j)) and prev.get('visual'):
                    v=prev['visual']
                else:
                    try:v=visual(folders[i],folders[j])
                    except (RuntimeError,ValueError,OSError):pass
            if 'digest' in tags:level=0
            elif v and not v['diff'] and not v['text_diff']:level=1
            elif 'text' in tags:level=2
            elif 'doi' in tags:level=3
            else:level=4
            comparisons[key]=dict(a=i,b=j,level=level,tags=tags,visual=v)
        value=dict(files={str(i):v for i,v in facts.items()},pairs=comparisons,bad=bad)
        if full or any(old.get(k)!=v for k,v in value.items()):
            value['when']=datetime.now().isoformat(timespec='seconds')
            tmp=cache.with_suffix('.tmp')
            tmp.write_text(json.dumps(value,ensure_ascii=False),encoding='utf8')
            os.replace(tmp,cache)
        else:value['when']=old['when']
        return value

LABELS=['文件完全相同','逐页文字和画面一致','正文相同，版面需核对','同一 DOI','同题版本']

def report(state=STATE):
    with closing(sqlite3.connect((state/'目录.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        docs=records(db)
        res=compare(state.parent,db,docs,full=True)
    pairs=res['pairs'].values()
    ids={p[k] for p in pairs for k in ('a','b') if is_wait(docs[p[k]])}
    with (state/'待确认查重对照.csv').open('w',encoding='utf-8-sig',newline='') as file:
        w=csv.writer(file)
        w.writerow(['类型','文献 A','原题 A','状态 A','文献 B','原题 B','状态 B','匹配依据','画面不同的文件页','路径 A','路径 B'])
        for p in sorted(pairs,key=lambda x:(x['level'],x['a'],x['b'])):
            a,b=docs[p['a']],docs[p['b']]
            v=p['visual']
            w.writerow([LABELS[p['level']],p['a'],a['m']['title'],a['m']['status'],p['b'],b['m']['title'],b['m']['status'],
                        '、'.join(dict(digest='文件哈希',title='规范化原题',doi='题录 DOI',text='逐页规范化文字')[x] for x in p['tags']),
                        ('、'.join(map(str,v['diff'])) or '无') if v else '未逐页渲染',a['path'],b['path']])
    print('核对',len(res['files']),'异常',res['bad'],'待确认中存在关联',len(ids),'配对',collections.Counter(p['level'] for p in pairs))
    for p in pairs:
        if p['level']<=2: print(p)

if __name__=='__main__':report()
