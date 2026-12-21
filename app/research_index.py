"""Derived research index, independent of the original archive, with reproducible page offsets."""
from pathlib import Path
import json,sqlite3,os,hashlib,re,time,sys,contextlib,unicodedata
from reading_extract import choose,quantities,segments,FIELDS
HOME=Path(__file__).resolve().parent
STATE=HOME/'运行数据'
VERSION='source-v3'
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def norm(t):
    t=unicodedata.normalize('NFKC',t).casefold()
    t=re.sub(r'[\-–‑—_]+',' ',t)
    t=re.sub(r'(?<=\d)(?=[a-zμ])',' ',t)
    return ' '.join(t.split())

def words(t):
    # English words and CJK characters share a positional index for phrase matching.
    return ' '.join(re.findall('[a-z0-9μ]+|[\u3400-\u9fff]',norm(t)))

@contextlib.contextmanager
def connect(state=STATE,writing=False):
    db=sqlite3.connect((state/'研究证据.sqlite3').resolve().as_uri()+('?mode=rwc' if writing else '?mode=ro'),uri=True,timeout=25)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA busy_timeout=25000')
    if writing:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS papers(id INTEGER PRIMARY KEY,digest TEXT,version TEXT,path TEXT,
            meta TEXT,pages INTEGER,card TEXT,identity TEXT);
        CREATE TABLE IF NOT EXISTS spans(sid INTEGER PRIMARY KEY,rid INTEGER,page INTEGER,offset INTEGER,quote TEXT);
        CREATE INDEX IF NOT EXISTS by_paper ON spans(rid,page);
        CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(body,content='',tokenize='unicode61');
        CREATE TABLE IF NOT EXISTS measures(mid INTEGER PRIMARY KEY,sid INTEGER,rid INTEGER,
           name TEXT,kind TEXT,value TEXT,unit TEXT,literal TEXT,role TEXT,context TEXT);
        CREATE INDEX IF NOT EXISTS by_span ON measures(sid);
        CREATE INDEX IF NOT EXISTS by_record ON measures(rid);
        CREATE INDEX IF NOT EXISTS by_kind ON measures(kind);
        CREATE TABLE IF NOT EXISTS reviews(key TEXT PRIMARY KEY,verdict TEXT,note TEXT,at INTEGER);
        CREATE TABLE IF NOT EXISTS readings(key TEXT PRIMARY KEY,answer TEXT,at INTEGER);
        CREATE TABLE IF NOT EXISTS ocr(record INTEGER,page INTEGER,text TEXT,PRIMARY KEY(record,page));
        """)
    try:
        db.execute('ATTACH DATABASE ? AS lib',((state/'目录.sqlite3').resolve().as_uri()+'?mode=ro',))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ocr'").fetchone():
            db.execute("""CREATE TEMP VIEW reading_pages AS SELECT record,page,text FROM main.ocr UNION ALL
                SELECT record,page,text FROM lib.pages p WHERE NOT EXISTS
                (SELECT 1 FROM main.ocr o WHERE o.record=p.record AND o.page=p.page)""")
        else:db.execute('CREATE TEMP VIEW reading_pages AS SELECT record,page,text FROM lib.pages')
        if not writing:db.execute('PRAGMA query_only=ON')
        yield db
    finally:db.close()

def current(db):
    if db.execute('SELECT 1 FROM papers p LEFT JOIN lib.records r ON r.id=p.id WHERE r.id IS NULL OR r.pending!=0 LIMIT 1').fetchone():return False
    return db.execute("""SELECT count(*) FROM lib.records r LEFT JOIN lib.indexed i ON r.id=i.record
      LEFT JOIN papers p ON p.id=r.id WHERE r.pending=0 AND json_extract(r.info,'$.status')!='重复下载'
        AND (p.id IS NULL OR p.digest!=r.digest OR p.version!=? OR coalesce(json_extract(p.meta,'$.basePages'),p.pages)!=coalesce(i.available,0)
             OR p.path!=r.path OR json_extract(r.info,'$.status') IS NOT json_extract(p.meta,'$.status'))""",(VERSION,)).fetchone()[0]==0

def insert(db,row,info,overlay=None,overlay_id=''):
    rid=row['id']
    content=dict(db.execute('SELECT page,text FROM lib.pages WHERE record=?',(rid,)))
    overlay=overlay or {}
    content.update(overlay)
    pages=sorted(content.items())
    last=max(content,default=0)
    spans=[]
    for page,raw in pages:
        prev=''
        for offset,q in segments(page,raw,last):
            assert raw[offset:offset+len(q)]==q
            amounts=list(quantities(q,prev))
            spans.append(dict(rid=rid,page=page,offset=offset,quote=q,amounts=amounts))
            prev=q
    meta={key:info.get(key) or '' for key in ('title','zh','topic','venue','year','kind','doi','reason',
          'extraction','summary','summaryBasis','externalRecord','verified','page','pages','status','keywords')}
    identity=re.sub(r'[^\w]','',norm(info['title'])) or row['digest']
    with db:
        db.execute('DELETE FROM ocr WHERE record=?',(rid,))
        if overlay:
            meta['basePages']=row['available']
            meta['overlay_id']=overlay_id
            meta['extraction']='Windows OCR，按列补读 '+str(len(overlay))+' 页，引用前须核对版面'
            db.executemany('INSERT INTO ocr VALUES(?,?,?)',[(rid,n,t) for n,t in overlay.items()])
        for old in db.execute('SELECT sid,quote FROM spans WHERE rid=?',(rid,)).fetchall():
            db.execute("INSERT INTO terms(terms,rowid,body) VALUES('delete',?,?)",(old['sid'],words(old['quote'])))
        db.execute("DELETE FROM measures WHERE rid=?",(rid,))
        db.execute("DELETE FROM spans WHERE rid=?",(rid,))
        for x in spans:
            sid=db.execute('INSERT INTO spans(rid,page,offset,quote) VALUES(:rid,:page,:offset,:quote)',x).lastrowid
            x['sid']=sid
            db.execute('INSERT INTO terms(rowid,body) VALUES(?,?)',(sid,words(x['quote'])))
            for a in x['amounts']:
                assert a['literal'] in x['quote'] and a['unit'] in a['literal'] and a['value'] in a['literal']
                db.execute("""INSERT INTO measures(sid,rid,name,kind,value,unit,literal,role,context)
                              VALUES(?,?,?,?,?,?,?,?,?)""",(sid,rid,a['name'],a['kind'],a['value'],a['unit'],a['literal'],a['role'],a['condition']))
        db.execute('INSERT OR REPLACE INTO papers VALUES(?,?,?,?,?,?,?,?)',
                  (rid,row['digest'],VERSION,row['path'],compact(meta),len(pages),compact(choose(spans,last)),identity))

def build(state=STATE,progress=None):
    with connect(state,True) as db:
        rows=db.execute("""SELECT r.id,r.path,r.info,r.digest,coalesce(i.available,0) AS available
                           FROM lib.records r LEFT JOIN lib.indexed i ON r.id=i.record WHERE pending=0 ORDER BY r.id""").fetchall()
        known={r['id']:r for r in db.execute('SELECT * FROM papers')}
        valid=set()
        changed=0
        for row in rows:
            info=json.loads(row['info'])
            if info.get('status')=='重复下载':continue
            valid.add(row['id'])
            old=known.get(row['id'])
            overlay={};overlay_id=''
            if info.get('kind')=='PDF' and 'OCR' in (info.get('extraction') or ''):
                cache=state/'逐页识别'/(row['digest']+'.json')
                if cache.is_file():
                    data=cache.read_bytes()
                    patch=json.loads(data)
                    if patch['digest']==row['digest']:
                        overlay={int(n):s for n,s in patch['pages'].items() if 1<=int(n)<=int(info.get('pages') or 0) and isinstance(s,str)}
                        if overlay:overlay_id=hashlib.sha256(data).hexdigest()
            oldmeta=json.loads(old['meta']) if old else {}
            if (old and old['version']==VERSION and old['digest']==row['digest']
                and oldmeta.get('overlay_id','')==overlay_id and oldmeta.get('basePages',old['pages'])==row['available']
                and old['path']==row['path'] and oldmeta.get('status')==info['status']):continue
            if (old and old['version']==VERSION and old['digest']==row['digest']
                and oldmeta.get('overlay_id','')==overlay_id and oldmeta.get('basePages',old['pages'])==row['available']):
                # Refiling changes the catalog, not the page text or evidence identifiers.
                for field in ('title','zh','topic','year','venue','reason','doi','status','verified','page','summary'):
                    oldmeta[field]=info.get(field) or ''
                identity=re.sub(r'[^\w]','',norm(info['title'])) or row['digest']
                with db:db.execute('UPDATE papers SET path=?,meta=?,identity=? WHERE id=?',
                                   (row['path'],compact(oldmeta),identity,row['id']))
                changed+=1
                continue
            insert(db,row,info,overlay,overlay_id)
            cache_key=row['digest']+VERSION
            saved=db.execute('SELECT answer FROM readings WHERE key=?',(cache_key,)).fetchone()
            if saved:
                answer=json.loads(saved[0])
                for src in answer.get('sources',[]):
                    match=db.execute('SELECT sid FROM spans WHERE rid=? AND page=? AND offset=? AND quote=?',
                                     (row['id'],src['page'],src['offset'],src['quote'])).fetchone()
                    if match:src['sid']=match[0]
                with db:db.execute('UPDATE readings SET answer=? WHERE key=?',(compact(answer),cache_key))
            changed+=1
            if progress and (changed%25==0 or changed==1):progress(changed,len(rows))
        for rid in set(known)-valid:
            with db:
                for old in db.execute('SELECT sid,quote FROM spans WHERE rid=?',(rid,)).fetchall():
                    db.execute("INSERT INTO terms(terms,rowid,body) VALUES('delete',?,?)",(old['sid'],words(old['quote'])))
                db.execute('DELETE FROM measures WHERE rid=?',(rid,))
                db.execute('DELETE FROM spans WHERE rid=?',(rid,))
                db.execute('DELETE FROM ocr WHERE record=?',(rid,))
                db.execute('DELETE FROM papers WHERE id=?',(rid,))
        result=stats(db)
        result['updated']=changed
        return result

def stats(db):
    s=dict(db.execute("""SELECT count(*) AS papers,coalesce(sum(pages>0),0) AS indexed,
      coalesce(sum(pages),0) AS pages,count(distinct identity) AS titles FROM papers""").fetchone())
    s.update(dict(db.execute("SELECT count(*) AS params,count(distinct rid) AS paramPapers FROM measures").fetchone()))
    s['spans']=db.execute('SELECT count(*) FROM spans').fetchone()[0]
    s['cards']=db.execute("SELECT count(*) FROM papers WHERE card GLOB '*[0-9]*'").fetchone()[0]
    return s

if __name__=='__main__':
    print(build(progress=lambda a,b:print('indexed',a,'/',b,flush=True)))
