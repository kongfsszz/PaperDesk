"""Per-document review. Only an explicit choice in the authenticated local UI mutates a file."""
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid
from archive import Archive,catalog_write
from duplicate_review import records,compare,is_wait,valid_path,LABELS
from knowledge import safe_part,target
from providers import Problem
from source_probe import BASE,fingerprint

def check(ok,reason):
    if not ok:raise Problem(reason)

def stamp():return datetime.now().isoformat(timespec='microseconds')

def get_db(state):
    return sqlite3.connect((state/'目录.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)

def public(d,sources):
    meta=d['m']
    result={k:meta.get(k,'') for k in ('title','zh','venue','year','doi','page','pageEnd','pages','reason',
                    'basis','verified','topic','kind','status','original','date','extraction','source','filename')}
    if is_wait(d):
        from review_assist import batch_hold
        result['batchHold']=batch_hold(meta)
        result['abstract']=meta.get('abstract','')
        result['excerpt']=meta.get('excerpt','')
    result.update(id=d['id'],rev=d['rev'],path=d['path'],deleted=bool(d['pending']==2),
                  fileName=Path(d['path']).name,signature=d['digest'][:12],sources=sources)
    if result['deleted']:
        result.update(removed=meta['removed']['at'],before=meta['removed']['original'],linkCount=len(meta['removed']['links']))
    return result

def queue(state,full=False):
    with closing(get_db(state)) as db:
        from author_index import cached
        authors=cached(db)
        docs=records(db)
        audit=compare(state.parent,db,docs,full)
        places={}
        for rid,source in db.execute('SELECT record,source FROM locations ORDER BY record'):
            places.setdefault(rid,[]).append(source)
    related={p[k] for p in audit['pairs'].values() for k in ('a','b')}
    from reminder_prefs import muted,paper_key
    hidden=muted(state)
    selected=[public(d,places.get(i,[])) for i,d in docs.items() if is_wait(d) or d['pending']==2 or i in related]
    for item in selected:
        doc=docs[item['id']]
        item.update(authors.get(item['id'],{}))
        if is_wait(doc):
            key=paper_key(doc['id'],doc['digest'])
            item.update(reminderKey=key,muted=key in hidden)
    from topic_rules import catalog
    from providers import Store
    store=Store(state)
    try:
        model=store.model_label('ask')
    except Problem:
        model=''
    return dict(rows=selected,pairs=list(audit['pairs'].values()),checked=len(audit['files']),labels=LABELS,
                topics=catalog(state,store.archive['rules']),revision=store.rev,reviewModel=model,
                when=audit['when'],unavailable=audit['bad'],
                venues=sorted({r['m']['venue'] for r in docs.values() if r['m'].get('venue') and not r['pending']}))

def clean(d,k,limit,required=False):
    v=d.get(k,'')
    check(isinstance(v,str) and len(v)<=limit and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',v),'请检查字段长度或控制符。')
    v=' '.join(v.split())
    check(not required or v,'请填写题名和出版信息。')
    return v

def revised(old,choice):
    from topic_rules import topic_name,UNKNOWN
    check(isinstance(choice,dict) and choice.get('checked') is True,'请先核对原件并勾选确认。')
    meta=old.copy()
    topic=topic_name(choice.get('topic',old.get('topic','')))
    check(topic and topic!=UNKNOWN,'请选择研究方向或输入新的中文方向名。')
    meta['topic']=topic
    meta.pop('provisionalTopic',None)
    meta['tags']=list(dict.fromkeys([topic]+old.get('keywords',[])))
    if topic!=old.get('topic'):meta['topicReviewed']=True
    kind=choice.get('type')
    check(kind in ('published','draft','thesis','preprint'),'请选择文献类型。')
    meta['title']=clean(choice,'title',900,True)
    meta['zh']=clean(choice,'zh',500,True)
    venue=clean(choice,'venue',160)
    year=clean(choice,'year',4)
    if kind=='draft':
        venue='稿件';year=''
    else:
        if kind=='thesis':venue='学位论文'
        check(venue and venue not in ('稿件','刊会待核','未确认','待确认','未知') and safe_part(venue),'请核实刊会名称，或选择未发表稿件。')
        check(re.fullmatch(r'(?:19|20)[0-9]{2}',year),'请填写可核实的四位年份。')
    meta.update(venue=venue,year=year,manuscript=kind=='draft',publicationType=kind)
    doi=re.sub(r'(?i)^(?:https?://(?:dx\.)?doi.org/|doi\s*:\s*)','',clean(choice,'doi',350))
    check(not doi or doi==old.get('doi') or re.fullmatch(r'10\.[0-9]{4,9}/\S+',doi,re.I),'DOI 格式不正确。无法核实时可以留空。')
    if doi!=old.get('doi',''):meta['verified']='人工录入，未联网核实' if doi else ''
    meta['doi']=doi
    abstract=clean(choice,'abstract',20000)
    no_abs=choice.get('noAbstract') is True
    check(bool(abstract)!=no_abs,'请填写核实后的原文摘要，或明确选择没有可用的原文摘要。')
    p=clean(choice,'page',5)
    check(not p or p.isascii() and p.isdigit() and int(p)>0 and (not old.get('pages') or int(p)<=int(old['pages'])),'请检查摘要所在文件页码。')
    if no_abs:p=''
    if p!=str(old.get('page') or '') or abstract!=' '.join((old.get('abstract') or '').split()):meta.pop('pageEnd',None)
    if choice.get('pageEnd') is not None and not no_abs:
        end=choice['pageEnd']
        check(p and type(end) is int and int(p)<end<=int(old.get('pages') or 0),'请检查摘要结束页。')
        meta['pageEnd']=end
    if abstract!=' '.join((old.get('abstract') or '').split()):
        # Never present a machine summary of an old abstract as a summary of new text.
        meta['summary']=''
        for k in ('summaryBasis','externalRecord','excerpt'):meta.pop(k,None)
    meta.update(abstract=abstract,page=int(p) if p else 0,ended=bool(abstract),status='已归档',reason='')
    basis=clean(choice,'evidence',500,True)
    meta.update(reviewed=stamp(),reviewNote=basis,previousBasis=old.get('basis',''),
                basis='人工核对。'+basis+('。没有可核实的原文摘要。' if no_abs else ''))
    return meta

def link_plan(root,d,action):
    check(not d['m'].get('removed',{}).get('links'),'此版本不处理外部迁移记录。')
    return [],0

def choose_dst(app,d,action,meta):
    root=app.root
    src=valid_path(root,d,d['pending']==2)
    check(fingerprint(src)==d['digest'],'文件内容发生过变化，请重新核查后再操作。')
    if action=='trash':
        dst=root/'论文回收站'/str(d['id'])/('原文'+src.suffix.lower())
    elif action=='restore':
        before=Path(meta['removed']['original'])
        area='重复下载' if meta['status']=='重复下载' else '论文库'
        check(len(before.parts)>=2 and before.parts[0]==area and '..' not in before.parts and ':' not in str(before) and before.suffix.lower()==src.suffix.lower(),'原位置异常。')
        dst=root/before
    else:
        if all(meta.get(k)==d['m'].get(k) for k in ('zh','topic','venue','year')) and not meta.get('manuscript'):
            return src,src
        dst=target(app,meta,d['digest'])
    app.checkdir(dst.parent)
    check(dst!=src and not os.path.lexists(dst),'目标文件已存在，未覆盖。请先检查归档目录。')
    return src,dst

def record_change(app,d,action,src,dst,meta,plan):
    root=app.root
    rel=dst.relative_to(root).as_posix()
    if action=='trash':
        meta['removed']=dict(original=d['path'],links=[x[0] for x in plan],at=stamp())
    if action=='restore':
        meta.pop('removed')
        meta['restoredAt']=stamp()
    key=uuid.uuid4().hex
    tx=app.state/'核对记录'/key
    app.checkdir(tx)
    moves=[]
    if src!=dst:moves.append((src,dst,d['digest']))
    history=dict(action=action,id=d['id'],old=d['path'],new=rel,at=stamp(),digest=d['digest'],oldInfo=d['m'])
    def journal(stage):
        payload=dict(history,stage=stage,steps=[[str(a),str(b),key] for a,b,key in moves])
        tmp=tx/'记录.new'
        with tmp.open('w',encoding='utf8') as f:
            json.dump(payload,f,ensure_ascii=False)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,tx/'记录.json')
    journal('准备')
    done=[]
    def transfer(a,b,digest):
        check(os.name=='nt' and not os.path.lexists(b),'目标路径已被占用。')
        check(a.is_file() and not a.is_symlink() and fingerprint(a)==digest,'文件在核对时发生变化，操作已暂停。')
        os.rename(a,b)
        done.append((a,b,digest))
    db=app.db
    db.execute('CREATE TABLE IF NOT EXISTS curation(tx TEXT PRIMARY KEY,rid INTEGER,action TEXT,at TEXT,before TEXT,after TEXT)')
    db.execute('BEGIN IMMEDIATE')
    try:
        now=db.execute('SELECT path,pending,info,digest FROM records WHERE id=?',(d['id'],)).fetchone()
        check(now and now[0]==d['path'] and now[1]==d['pending'] and json.loads(now[2])==d['m'] and now[3]==d['digest'],'记录发生变化，请刷新。')
        for step in moves:transfer(*step)
        check(fingerprint(dst)==d['digest'],'文件移动后校验失败。')
        text=json.dumps(meta,ensure_ascii=False)
        db.execute('UPDATE records SET path=?,info=?,pending=? WHERE id=?',(rel,text,2 if action=='trash' else 0,d['id']))
        if action=='save':
            index=' '.join([meta.get(k,'') or '' for k in ('title','zh','topic','venue','year','doi','summary','abstract')]+meta.get('keywords',[]))
            db.execute('DELETE FROM search_fts WHERE record=? AND page=0',(d['id'],))
            db.execute('INSERT INTO search_fts(content,record,page) VALUES(?,?,0)',(index,d['id']))
            if src!=dst:
                for other,raw in db.execute('SELECT id,info FROM records WHERE pending=0 AND id!=?',(d['id'],)).fetchall():
                    obj=json.loads(raw)
                    changed=False
                    for attr in ('same','alternate'):
                        if obj.get(attr)==d['path']:obj[attr]=rel;changed=True
                    if changed:db.execute('UPDATE records SET info=? WHERE id=?',(json.dumps(obj,ensure_ascii=False),other))
        db.execute('INSERT INTO curation VALUES(?,?,?,?,?,?)',(key,d['id'],action,history['at'],json.dumps(history,ensure_ascii=False),text))
        db.commit()
    except Exception:
        db.rollback()
        try:
            for old,new,code in reversed(done):
                check(not os.path.lexists(old) and fingerprint(new)==code,'恢复时发现同名文件，请保留核对记录。')
                os.rename(new,old)
            journal('已回滚')
        except Exception as ex:
            raise Problem('回滚需要检查，请先保留运行数据下的核对记录 '+key) from ex
        raise
    try:journal('完成')
    except OSError:pass
    return rel

def copy_pair(root,docs,rid):
    """Never offer removal on a shared title, DOI or stored filename alone."""
    copy=docs.get(rid)
    check(copy and not copy['pending'] and copy['m'].get('status')=='重复下载','这份副本已不在重复下载中，请刷新。')
    src=valid_path(root,copy)
    check(fingerprint(src)==copy['digest'],'下载副本内容已变化，请先人工核对。')
    for other in docs.values():
        if other['pending'] or other['digest']!=copy['digest'] or other['m'].get('status') not in ('已归档','待确认'):
            continue
        try:
            kept=valid_path(root,other)
            if src.samefile(kept) or fingerprint(kept)!=copy['digest']:continue
        except (ValueError,OSError):
            continue
        return dict(id=rid,rev=copy['rev'],path=copy['path'],keepId=other['id'],keepRev=other['rev'],
                    keepPath=other['path'],keepStatus=other['m']['status'],signature=copy['digest'][:12])
    raise Problem('未找到内容完全相同且能正常读取的库内原件。已保留副本，请检查原件位置。')


def operate(state,data):
    op=data.get('op')
    if op=='list':return queue(state)
    if op=='rescan':return queue(state,True)
    if op in ('assist','folder','extract-abstract'):
        from review_assist import inspect_pending
        return inspect_pending(state,data)
    rid=data.get('id')
    check(type(rid) is int and rid>0 and op in ('save','prepare','trash','restore','copy-check','copy-trash'),'请指定一篇文献。')
    root=state.parent.resolve()
    with catalog_write(root),closing(get_db(state)) as db:
        docs=records(db)
        d=docs.get(rid)
        if op in ('copy-check','copy-trash'):
            pair=copy_pair(root,docs,rid)
            if op=='copy-check':return pair
            check(data.get('keepId')==pair['keepId'] and data.get('keepRev')==pair['keepRev']
                  and data.get('confirmation')=='删除副本 '+str(rid),'保留件或确认信息已变化，请重新核对。')
        check(d and d['rev']==data.get('rev'),'题录已变更，请刷新核对清单。')
        check(op=='copy-trash' or (op=='restore' and d['pending']==2) or (op!='restore' and is_wait(d)),'当前状态不允许此操作。')
        if op=='prepare':
            links,skipped=link_plan(root,d,'trash')
            return dict(count=len(links),skipped=skipped,name=Path(d['path']).name,id=rid)
        if op=='trash':
            check(data.get('confirmation')=='删除 '+str(rid),'请核实删除的文件编号。')
        if op=='restore':check(data.get('confirmation')=='还原 '+str(rid),'请选择要还原的文件。')
        if op=='copy-trash':op='trash'
        meta=revised(d['m'],data.get('choice')) if op=='save' else d['m'].copy()
        app=Archive(root)
        try:
            src,dst=choose_dst(app,d,op,meta)
            copy=meta.get('status')=='重复下载'
            plan,skipped=link_plan(root,d,op) if src!=dst and not copy else ([],0)
            if op=='trash' and not copy:
                check(data.get('links')==len(plan),'关联的快捷方式数量已改变，请重新检查。')
            path=record_change(app,d,op,src,dst,meta,plan)
            warning=''
            try:
                app.export()
                from research_index import connect,current
                with connect(state) as research_db:
                    if not current(research_db):warning='目录已保存，研究索引将在下次查询时更新。'
            except Exception:
                warning='变更已保存。关闭占用文件的程序并重启归档助手以刷新页面。'
            return dict(id=rid,path=path,action=op,links=len(plan),skipped=skipped,warning=warning)
        finally:app.db.close()

def handle(state,data):
    try:return operate(state,data)
    except Problem:raise
    except FileNotFoundError as e:raise Problem('原件或来源目录不存在，未完成变更。请核对文件位置。') from e
    except (OSError,sqlite3.Error) as e:raise Problem('文件或目录被占用，或当前没有写入权限。请检查文件并重试。') from e
    except (ValueError,KeyError) as e:raise Problem('记录或路径未通过校验，已停止操作。') from e

def preview(state,params):
    import fitz
    with closing(get_db(state)) as db:
        d=records(db).get(params.get('id'))
        n=params.get('page')
        check(d and d['pending']==0 and d['rev']==params.get('rev') and type(n) is int,'预览记录已更新，请刷新。')
        root=state.parent.resolve()
        path=valid_path(root,d)
        check(path.suffix.lower()=='.pdf' and fingerprint(path)==d['digest'],'原件已改变或无法在这里预览。')
    with fitz.open(str(path)) as doc:
        check(1<=n<=len(doc),'页码超出范围。')
        p=doc[n-1]
        scale=min(2.5,1650/max(p.rect.width,p.rect.height,1))
        return p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).tobytes('png')
