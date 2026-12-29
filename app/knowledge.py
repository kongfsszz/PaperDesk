"""Local paper library. One immutable file version per digest, with separately linked sources."""
from contextlib import closing
import csv
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
import tempfile
import fitz
from source_probe import long, norm, fingerprint, inspect
from bibliography import improve
from paper_ai import obtain
from topic_rules import UNKNOWN,topic_name
from providers import Store

def init(a):
    a.db.executescript("""
    CREATE TABLE IF NOT EXISTS pages(record INTEGER NOT NULL,page INTEGER NOT NULL,text TEXT,
       PRIMARY KEY(record,page));
    CREATE TABLE IF NOT EXISTS locations(record INTEGER,source TEXT,original TEXT,added TEXT,
       UNIQUE(record,original));
    CREATE TABLE IF NOT EXISTS indexed(record INTEGER PRIMARY KEY,available INTEGER);
    CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(content,record UNINDEXED,page UNINDEXED);
    """)
    for rid,path,raw in a.db.execute("SELECT id,path,info FROM records WHERE pending=0 AND id NOT IN (SELECT record FROM indexed)").fetchall():
        dst=a.root/path
        if dst.is_file():
            link_pages(a,rid,dst,json.loads(raw))
    a.db.commit()

def get_existing(a,digest,verify=False):
    for rid,rel,raw in a.db.execute("SELECT id,path,info FROM records WHERE pending=0 AND digest=? ORDER BY id",(digest,)):
        path=a.root/rel
        if path.is_file() and (not verify or fingerprint(path)==digest):
            return rid,rel,json.loads(raw)
    return None

def converted_pdf_pages(doc):
    """Keep source page numbers, including pages without an extractable text layer."""
    for pg in doc:
        yield pg.number+1,norm(pg.get_text())

def link_pages(a,rid,path,item):
    meta=' '.join([item.get(k,'') or '' for k in ('title','zh','topic','venue','year','doi','summary','abstract')]+item.get('keywords',[]))
    pages=[]
    error=''
    if item.get('status')!='重复下载' and path.suffix.lower()=='.caj':
        try:
            from caj_reader import read_pages
            for num,raw in enumerate(read_pages(path),1):
                text=norm(re.sub('[\ue000-\uf8ff]',' ',raw))
                if 'OCR' in item.get('extraction','') and num==item['page']:
                    text=item['title']+' '+item['abstract']
                if text:pages.append((rid,num,text))
        except Exception as e:
            error=type(e).__name__
    if item.get('status')!='重复下载' and path.suffix.lower()=='.pdf':
        try:
            with fitz.open(str(long(path)),filetype='pdf') as doc:
                for number,text in converted_pdf_pages(doc):
                    if item.get('page')==number and 'OCR' in item.get('extraction',''):
                        text=item['title']+' '+item.get('abstract','')
                    if text:pages.append((rid,number,text))
        except Exception as e:
            error=type(e).__name__
    with a.db:
        if error:
            item['pageError']=error
            a.db.execute("UPDATE records SET info=? WHERE id=?",(json.dumps(item,ensure_ascii=False),rid))
        a.db.executemany("INSERT OR REPLACE INTO pages VALUES(?,?,?)",pages)
        a.db.execute("INSERT INTO search_fts(content,record,page) VALUES(?,?,0)",(meta,rid))
        a.db.executemany("INSERT INTO search_fts(record,page,content) VALUES(?,?,?)",pages)
        a.db.execute("INSERT OR REPLACE INTO indexed VALUES(?,?)",(rid,len(pages)))

def safe_part(s,maximum=70):
    s=re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]',' ',norm(s))
    s=' '.join(s.split())[:maximum].strip(' .-')
    if re.fullmatch(r'(CON|NUL|PRN|AUX|COM\d|LPT\d)(?:\..*)?',s,re.I):s='_'+s
    return s

def title_text(s):
    return re.sub(r'(?<=[\u4e00-\u9fff]),(?=\S)','，',s)

def book_record(r,ai):
    if not ai or not topic_name(ai.get('topic')):raise ValueError('分类名称无效，暂不移动')
    ai=dict(ai,topic=topic_name(ai['topic']))
    fields=('title','venue','year','date','basis','doi','page','pageEnd','pages','abstract','extraction',
            'source','version','kind','ts','original','ended','verified','venueNote','summaryBasis','alternate','externalRecord','excerpt')
    item={k:r[k] for k in fields if k in r}
    item.update(ai)
    item['zh']=title_text(item['zh'])
    item['summary']=title_text(item['summary'])
    item['tags']=[ai['topic']]+ai.get('keywords',[])
    item['topic']=ai['topic']
    item['added']=datetime.now().isoformat(timespec='seconds')
    reasons=[]
    if item['topic']==UNKNOWN or item.get('provisionalTopic'):reasons.append('方向待核')
    if not item['venue']:reasons.append('刊会待核')
    if not item['year']:reasons.append('年份待核')
    if item.get('externalRecord'):reasons.append('公开摘要补录')
    elif item['kind']=='CAJ' and not item.get('abstract'):reasons.append('CAJ 仅题录，摘要待核')
    elif not item.get('abstract'):reasons.append('未发现可用摘要')
    elif 'OCR' in item.get('extraction',''):reasons.append('OCR 待核')
    elif '无标题摘要' in item.get('extraction',''):reasons.append('无标题摘要待核')
    elif not item.get('ended') or '边界待核' in item.get('extraction',''):reasons.append('摘要边界待核')
    if '冲突' in item.get('basis',''):reasons.append('出版信息冲突')
    item['reason']='、'.join(reasons)
    item['status']='待确认' if reasons else '已归档'
    item['basis']='题名依据：'+r.get('ts','首页')+'。出版信息：'+(r.get('basis','') or '待核')
    if item.get('archiveMode')=='rules':
        item['basis']+='。本地规则命中 '+('、'.join(item.get('ruleEvidence',[])) or '未识别，请人工填写方向')
    elif item.get('provisionalTopic'):
        item['basis']+='。模型未定方向，先按本地规则存放，命中 '+'、'.join(item['ruleEvidence'])
    return item

def target(a,item,digest):
    topic=safe_part(item['topic'],30) or '方向待核'
    venue=safe_part(item.get('venue',''),70) or '刊会待核'
    year=item.get('year','')
    if not re.fullmatch(r'(?:19|20)\d{2}',year):year='年份待核'
    if item.get('manuscript') and not item.get('year'):year='未发表'
    folder=a.root/'论文库'/topic/venue/year
    if item['status']=='重复下载':folder=a.root/'重复下载'
    a.checkdir(folder)
    ext='.caj' if item['kind']=='CAJ' else '.pdf'
    prefix=item['date']+'_'+topic+'_'
    title=safe_part(item['zh'],180) or '待核题名'
    for i in range(1000):
        end=('' if not i else ' ('+str(i+1)+')')+ext
        t=title
        while len(str(folder/(prefix+t+end)).encode('utf-16-le'))>472 and t:t=t[:-1]
        if len(t)<len(title):
            if len(t)<13:raise OSError('路径过长，请缩短资料库父目录')
            t=t[:-11].strip()+'~'+digest[:9]
        dest=folder/(prefix+t.rstrip(' .')+end)
        if not os.path.lexists(dest):return dest
    raise OSError('同名文件过多')

def provenance(a,rid,places):
    with a.db:
        a.db.executemany('INSERT OR IGNORE INTO locations VALUES(?,?,?,?)',
           [(rid,source,str(path),datetime.now().isoformat(timespec='seconds')) for source,path in places])

def put(a,source,r,ai,digest,places,historical=False,duplicate=None):
    from archive import regular
    source=long(source)
    if not regular(source):raise ValueError('不处理链接')
    if not historical and source.parent!=long(a.inbox):raise ValueError('仅允许在收件箱移动文件')
    existing=get_existing(a,digest)
    if historical and existing:
        provenance(a,existing[0],places)
        return existing[0]
    if duplicate:
        item=dict(duplicate[2])
        item.pop('supplements',None)
        item.update(status='重复下载',same=duplicate[1],original=r['original'],date=r['date'],source='收件箱',
                    added=datetime.now().isoformat(timespec='seconds'),reason='同内容已入库，保留本次下载副本')
    else:
        item=book_record(r,ai)
    dst=target(a,item,digest)
    rel=dst.relative_to(a.root).as_posix()
    with a.db:
        rid=a.db.execute('INSERT INTO records(digest,path,info,pending) VALUES(?,?,?,1)',
                        (digest,rel,json.dumps(item,ensure_ascii=False))).lastrowid
    try:
        if os.name!='nt': raise OSError('此版本仅支持 Windows 非覆盖式移动')
        if historical:
            with tempfile.TemporaryDirectory(prefix='copy_',dir=a.state) as td:
                stage=Path(td)/'paper.part'
                shutil.copyfile(source,stage)
                if fingerprint(stage)!=digest:raise ValueError('下载文件有变化，已停止归档')
                os.rename(stage,dst)
        else:
            if fingerprint(source)!=digest:raise ValueError('模型处理期间文件已更新，请重新检查')
            os.rename(source,dst)
    except Exception:
        if not dst.exists():
            with a.db:a.db.execute('DELETE FROM records WHERE id=? AND pending=1',(rid,))
        raise
    with a.db:a.db.execute('UPDATE records SET pending=0 WHERE id=?',(rid,))
    provenance(a,rid,places)
    link_pages(a,rid,dst,item)
    a.dirty=True
    return rid

def inbox_one(a,src,snap):
    from archive import snapshot
    digest=fingerprint(src)
    duplicate=get_existing(a,digest,verify=True)
    info=inspect(src)
    if duplicate:
        put(a,src,info,None,digest,[('收件箱',src)],duplicate=duplicate)
        return '重复下载'
    if info['state'] in ('unknown','excluded','scan','other'):
        raise ValueError(info.get('why') or '未确认是论文，文件留在收件箱')
    if info['kind']=='CAJ':
        from caj_reader import caj_info
        caj_info(info,src)
    if info['kind']=='PDF':
        improve(info,src)
        if (not info['title'] or not(info.get('abstract') or info.get('doi') or info.get('venue') or info.get('thesis')) or
             re.search(r'copyright and consent|请勿外传|学位论文评选|Paper Template|Please Capitalise',info['title'],re.I)):
            raise ValueError('非论文或信息不完整，文件未移动')
    if not info['title']:raise ValueError('题名待核')
    a.receipt(src,snap)
    settings=Store(a.state).archive
    a.inference=src.name if settings['mode']=='model' else ''
    a.pulse(True)
    try:
        result,why=obtain([info],a.state,retries=0)[0]
        if not result:raise ValueError('分类待重试：'+why)
    finally:
        a.inference=''
    if snapshot(src)!=snap:raise ValueError('下载内容已变化')
    if result.get('archiveMode')=='model' and result['topic']==UNKNOWN:
        from topic_rules import local
        candidate=local(info,settings['rules'])
        if candidate['topic']!=UNKNOWN:
            result=dict(result,topic=candidate['topic'],provisionalTopic=True,ruleEvidence=candidate['ruleEvidence'])
    rid=put(a,src,info,result,digest,[('收件箱',src)])
    a.imported_id=rid
    a.last_record=json.loads(a.db.execute('SELECT info FROM records WHERE id=?',(rid,)).fetchone()[0])
    print('已入库',rid,result['topic'],flush=True)
    return '已入库'

def ocr_text(db,state):
    """Merge optional local OCR by immutable document digest, without editing archive records."""
    folder=state/'逐页识别'
    if not folder.is_dir():return {}
    overlay={}
    for r,digest,raw in db.execute("SELECT id,digest,info FROM records WHERE pending=0 AND info LIKE '%OCR%'"):
        if not re.fullmatch(r'[a-f0-9]{64}',digest):continue
        f=folder/(digest+'.json')
        if not f.is_file():continue
        m=json.loads(raw)
        if m.get('status')=='重复下载' or m.get('kind')!='PDF' or 'OCR' not in str(m.get('extraction')):continue
        try:
            data=json.loads(f.read_bytes())
            if data['digest']==digest:
                overlay.update({(r,int(n)):t for n,t in data['pages'].items() if isinstance(t,str) and 0<int(n)<=int(m['pages'])})
        except (OSError,ValueError,TypeError,KeyError):
            print('保留旧索引，补充文字不可读',r)
    return overlay

def fulltext_chunks(a,overlay=None):
    folder=a.state/'全文'
    a.checkdir(folder)
    data=[]
    newest=a.db.execute('SELECT max(record) FROM indexed').fetchone()[0] or 0
    for start in range(1,newest+1,18):
        group=(start-1)//18
        file=folder/f'pages-{group}.js'
        end=start+18
        last=a.db.execute('SELECT max(record) FROM indexed WHERE record>=? AND record<?',(start,end)).fetchone()[0]
        if last is None:continue
        if not file.is_file() or last>=a.last_export:
            payload=[[id,p,t] for id,p,t in a.db.execute("SELECT record,page,text FROM pages WHERE record>=? AND record<? AND record IN (SELECT id FROM records WHERE pending=0) ORDER BY record,page",(start,end))]
            if overlay:
                pages={(rid,n):t for rid,n,t in payload}
                pages.update({k:v for k,v in overlay.items() if start<=k[0]<end})
                payload=[[rid,n,t] for (rid,n),t in sorted(pages.items())]
            tmp=file.with_suffix('.new')
            tmp.write_text('window.paperPages='+json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')+';\n',encoding='utf8')
            os.replace(tmp,file)
        data.append(group)
    a.last_export=newest+1
    return data

def search(query,limit=12,dbpath=None):
    from source_probe import STATE
    with closing(sqlite3.connect((dbpath or STATE/'目录.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        clause='instr(lower(content),lower(?))>0'
        value=query
        if re.fullmatch(r'[a-zA-Z0-9 ]+',query) and query.strip():
            clause='search_fts MATCH ?'
            value='"'+query+'"'
        overlay=ocr_text(db,(dbpath or STATE/'目录.sqlite3').parent)
        extra=[(rid,n,t) for (rid,n),t in overlay.items() if query.lower() in t.lower()]
        hits=db.execute('SELECT record,page,content FROM search_fts WHERE '+clause+' AND page>0 AND record IN (SELECT id FROM records WHERE pending=0) LIMIT ?',(value,limit+len(overlay)))
        combined=extra+[(rid,n,t) for rid,n,t in hits if (rid,n) not in overlay]
        for rid,page,text in combined[:limit]:
            rel,meta=db.execute('SELECT path,info FROM records WHERE id=?',(rid,)).fetchone()
            pos=max(0,text.lower().find(query.lower()))
            yield dict(paper=json.loads(meta)['title'],page=page,file=rel,excerpt=text[max(0,pos-70):pos+175])
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('query')
    for hit in search(p.parse_args().query):print(json.dumps(hit,ensure_ascii=False))
