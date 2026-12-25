"""Local writing projects and page notes. This database is never searched by MCP or AI."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import threading
import time

from providers import Problem
from research_index import connect, compact
import retrieval as kb

DB_NAME = '写作.sqlite3'
KINDS = ('灵感', '句子', '段落')
_LOCK = threading.RLock()


def require(ok, message='请检查输入内容。'):
    if not ok:
        raise Problem(message)


def number(value, minimum=1):
    require(type(value) is int and minimum <= value <= 2147483647)
    return value


def clean(value, limit):
    require(isinstance(value, str) and '\x00' not in value and len(value) <= limit,
            f'请填写不超过 {limit} 字的文字。')
    return value


@contextmanager
def database(state):
    with _LOCK:
        path = Path(state)/DB_NAME
        require(path.resolve() == path.absolute(), '笔记库路径异常。')
        db = sqlite3.connect(path, timeout=6)
        db.row_factory = sqlite3.Row
        try:
            db.executescript("""
              PRAGMA foreign_keys=ON;
              CREATE TABLE IF NOT EXISTS projects(
                id INTEGER PRIMARY KEY, title TEXT NOT NULL UNIQUE COLLATE NOCASE,
                archived INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL);
              CREATE TABLE IF NOT EXISTS vault_config(
                id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL);
              CREATE TABLE IF NOT EXISTS vault_links(
                source TEXT PRIMARY KEY, project INTEGER REFERENCES projects(id),
                data TEXT, hidden INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS entries(
                id INTEGER PRIMARY KEY, project INTEGER REFERENCES projects(id), rid INTEGER,
                digest TEXT, page INTEGER NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
                body TEXT NOT NULL, refs TEXT NOT NULL DEFAULT '[]', deleted INTEGER NOT NULL DEFAULT 0,
                rev INTEGER NOT NULL DEFAULT 1, updated INTEGER NOT NULL,
                CHECK ((project IS NULL) <> (rid IS NULL)));
              CREATE INDEX IF NOT EXISTS by_project ON entries(project, updated);
              CREATE INDEX IF NOT EXISTS by_paper ON entries(rid, digest, page);
              CREATE TABLE IF NOT EXISTS history(
                entry INTEGER NOT NULL REFERENCES entries(id), rev INTEGER NOT NULL, snapshot TEXT NOT NULL,
                PRIMARY KEY(entry,rev));
              CREATE TABLE IF NOT EXISTS project_refs(
                project INTEGER NOT NULL REFERENCES projects(id), rid INTEGER NOT NULL, digest TEXT NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0, fields TEXT NOT NULL DEFAULT '{}',
                rev INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(project,rid));
            """)
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()


def timestamp():
    return time.time_ns()//1000000


def entry(row):
    d = dict(row)
    d.pop('digest',None)
    d['refs'] = json.loads(d['refs'])
    return d


def catalog(state):
    from author_index import cached
    with connect(state) as ref:
        authors=cached(ref,attached=True)
        items = [kb.view(row) for row in ref.execute("""SELECT p.* FROM papers p JOIN lib.records r
            ON r.id=p.id AND r.digest=p.digest AND r.path=p.path WHERE r.pending=0
            AND json_extract(r.info,'$.status')='已归档' ORDER BY p.id DESC""")]
    with database(state) as db:
        projects=[dict(row) for row in db.execute("""SELECT p.*,count(e.id) AS total FROM projects p
            LEFT JOIN entries e ON e.project=p.id AND e.deleted=0 GROUP BY p.id ORDER BY p.archived,p.updated DESC,p.id DESC""")]
        counts=dict(db.execute('SELECT rid,count(*) FROM entries WHERE rid IS NOT NULL AND deleted=0 GROUP BY rid'))
    for doc in items:
        doc.update(authors.get(doc['id'],{}))
        doc['notes']=counts.get(doc['id'],0)
    return dict(projects=projects,papers=items)


def reference(ref,rid):
    doc=kb.safe_doc(ref,number(rid))
    require(json.loads(doc['meta']).get('status')=='已归档','请先确认文献归档状态。')
    return doc


def preview(state, data):
    import fitz
    page=number(data.get('page'))
    rid=number(data.get('rid'))
    with connect(state) as ref:
        reference(ref,rid)
        path=kb.resolved(ref,rid,state.parent)
    require(path.suffix.lower()=='.pdf','此格式请在原阅读器中打开。')
    with fitz.open(str(path)) as pdf:
        require(page<=len(pdf),'文件页码超出范围。')
        p=pdf[page-1]
        scale=min(3,2000/max(p.rect.width,p.rect.height,1))
        return p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).tobytes('png')


def evidence(state,data):
    require(isinstance(data,dict))
    with connect(state) as ref:
        rid=number(data.get('rid'))
        doc=reference(ref,rid)
        kb.resolved(ref,rid,state.parent)
        n=number(data.get('page'))
        sid=number(data['sid']) if data.get('sid') else None
        h=kb.nearby(ref,rid,n,sid)
        quote=h['quote']
        if not sid:
            quote=clean(data.get('quote',''),1200).strip()
        require(quote and quote in h['text'],'没有在对应原页找到这段引文。请重新选择。')
        require(not data.get('quote') or isinstance(data['quote'],str) and quote==data['quote'].strip(),
                '引文已更新，请重新检索。')
        d=h['paper']
        return dict(rid=rid,page=n,quote=quote,offset=h['offset'] if sid else h['text'].index(quote),
                    title=d['title'],doi=d['doi'],year=d['year'],
                    venue=d['venue'],digest=doc['digest'])


def saved_opinion(source,selection,body):
    """Keep the reason separate from the literal quotation, scoped to the reviewed statement."""
    info=selection.get('assessment')
    if not info or not selection.get('claim'):return
    require(isinstance(info,dict))
    claim=clean(selection['claim'],400).strip()
    require(claim and claim in body,'段落已修改，请重新检索。')
    basis=clean(info.get('basis',''),500)
    require(not basis or basis in source['quote'],'核查依据已经改变，请重新检索。')
    require(info.get('tone') in ('risk','match','neutral') and info.get('mode') in ('本地提示','AI 建议'))
    source.update(claim=claim,assessment=dict(mode=info['mode'],tone=info['tone'],basis=basis,
        reason=clean(info['reason'],650),label=clean(info['label'],24),caution=clean(info.get('caution',''),650)))


def project(db,pid,edit=False):
    p=db.execute('SELECT * FROM projects WHERE id=?',(number(pid),)).fetchone()
    require(p,'稿件不存在。')
    if edit:require(not p['archived'],'请先将稿件恢复为进行中。')
    return p


def owner(state,db,d,edit=False):
    if d.get('project'):
        pid=project(db,d['project'],edit)['id']
        require(not d.get('rid'),'不能同时写入文献和稿件。')
        return pid,None,None,0
    rid=number(d.get('rid'))
    with connect(state) as ref:
        p=reference(ref,rid)
        pages=int(json.loads(p['meta']).get('pages') or p['pages'] or 1)
        return None,rid,p['digest'],pages


def get_entry(db,key,scope):
    row=db.execute('SELECT * FROM entries WHERE id=?',(number(key),)).fetchone()
    require(row and (row['project'],row['rid'],row['digest'])==scope[:3],'这条记录不属于当前稿件或论文。')
    return row


def update(db,old,new,rev):
    require(old['rev']==rev,'另一窗口已更新这条记录。请复制当前文字后刷新，防止覆盖。')
    db.execute('INSERT INTO history VALUES (?,?,?)',(old['id'],old['rev'],compact(dict(old))))
    db.execute("""UPDATE entries SET kind=:kind,title=:title,body=:body,refs=:refs,
                page=:page,deleted=:deleted,rev=rev+1,updated=:updated WHERE id=:id""",
               dict(new,id=old['id'],updated=timestamp()))


def edit_entry(db,state,d,op):
    scope=owner(state,db,d,op not in ('entries','history'))
    pid,rid,digest,pages=scope
    if op=='entries':
        rows=db.execute("""SELECT * FROM entries WHERE project IS ? AND rid IS ? AND digest IS ?
                    ORDER BY updated DESC,id DESC""",scope[:3])
        return dict(entries=[entry(x) for x in rows])
    old=get_entry(db,d['id'],scope) if d.get('id') else None
    now=timestamp()
    if op=='save':
        body=clean(d.get('body',''),20000)
        title=clean(d.get('title',''),150).strip()
        require(body.strip() or title,'请输入笔记内容。')
        kind=d.get('kind','灵感') if pid else '笔记'
        require(not pid or kind in KINDS,'请选择灵感、句子或段落。')
        n=0 if pid else number(d.get('page',0),0)
        require(n<=pages,'请选择正确的文件页码。')
        if old is None:
            key=db.execute("""INSERT INTO entries(project,rid,digest,page,kind,title,body,updated)
                              VALUES(?,?,?,?,?,?,?,?)""",(pid,rid,digest,n,kind,title,body,now)).lastrowid
        else:
            require(not old['deleted'],'请先还原记录。')
            key=old['id']
            update(db,old,dict(dict(old),body=body,kind=kind,title=title,page=n),d.get('rev'))
    else:
        require(old,'请先保存这条记录。')
        key=old['id']
        new=dict(old)
        if op=='history':
            rows=db.execute("""SELECT rev,snapshot FROM history WHERE entry=? AND rev<?
                         ORDER BY rev DESC LIMIT 20""",(key,number(d.get('before',2147483647))))
            return dict(history=[entry(json.loads(x['snapshot'])) for x in rows])
        if op=='revert':
            row=db.execute('SELECT snapshot FROM history WHERE entry=? AND rev=?',(key,number(d.get('version')))).fetchone()
            require(row,'没有该版本。')
            new=json.loads(row[0])
            new['deleted']=0
        elif op=='trash' or op=='restore':
            new['deleted']=int(op=='trash')
        elif op in ('attach','detach'):
            require(pid and not old['deleted'],'请选择稿件中的写作片段。')
            refs=json.loads(old['refs'])
            if op=='attach':
                source=evidence(state,d['source'])
                saved_opinion(source,d['source'],old['body'])
                require(not any(all(r[k]==source[k] for k in ('rid','page','quote')) for r in refs),'已关联这条原句。')
                require(len(refs)<40,'每个片段最多关联 40 条证据。')
                refs.append(source)
            else:
                i=number(d['index'],0)
                require(i<len(refs))
                refs.pop(i)
            new['refs']=compact(refs)
        else:raise Problem('未知的笔记操作。')
        update(db,old,new,d.get('rev'))
    if pid:db.execute('UPDATE projects SET updated=? WHERE id=?',(now,pid))
    return dict(entry=entry(get_entry(db,key,scope)))


def dispatch(state,d):
    op=d.get('op')
    if isinstance(op,str) and op.startswith('vault-'):
        from chatvault_link import dispatch as vault_dispatch
        return vault_dispatch(state,d)
    if op=='review-model':
        from research import route_info
        info=route_info(state)
        return dict(model=info['ask'],revision=info['revision'])
    if op=='review-claims':
        from claim_review import review
        return review(state,d)
    if op in ('references','ref-add','ref-remove','ref-edit','ref-lookup'):
        from citations import handle
        return handle(state,d)
    if op in ('catalog','match'):
        from research import refresh
        refresh(state)
    if op=='catalog':return catalog(state)
    if op=='match':
        from writing_match import match
        return match(state,clean(d.get('text',''),20000))
    if op=='page':
        with connect(state) as ref:
            rid=number(d.get('rid'))
            reference(ref,rid)
            return kb.nearby(ref,rid,number(d['page']))
    with database(state) as db:
        if op in ('create','rename','archive'):
            pid=d.get('project')
            if op!='create':project(db,pid)
            if op=='archive':
                require(type(d['archived']) is bool)
                db.execute('UPDATE projects SET archived=?,updated=? WHERE id=?',(d['archived'],timestamp(),pid))
            else:
                title=clean(d.get('title',''),100).strip()
                require(title,'请填写稿件名称。')
                try:
                    if op=='create':
                        pid=db.execute('INSERT INTO projects(title,updated) VALUES(?,?)',(title,timestamp())).lastrowid
                    else:
                        db.execute('UPDATE projects SET title=?,updated=? WHERE id=?',(title,timestamp(),pid))
                except sqlite3.IntegrityError as e:raise Problem('已有同名稿件，请换个名称。') from e
            return dict(project=pid)
        return edit_entry(db,state,d,op)
