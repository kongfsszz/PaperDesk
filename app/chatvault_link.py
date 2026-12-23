"""Opt-in local bridge. Read committed ChatVault project memory only, never chats or drafts."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time

from providers import Problem
from workspace import DB_NAME, database, project, require, timestamp

INTERVAL = 60
_lock = threading.RLock()
_workers = set()
_GENERIC = re.compile(r'^(?:new project|project|untitled|新建文件夹|新项目|未命名|主任务|项目|工作区)[ _-]*\d*$', re.I)
_EXCLUDE = re.compile(r'汇报|答辩|演示文稿|幻灯片|软件开发|插件开发|归档助手|文献管理|知识库|工作台|'
                      r'\b(?:slides?|presentation|pptx?|software|plugin|paperdesk|chatvault)\b', re.I)
_TITLE = re.compile(r'论文|手稿|稿件|学位论文|投稿|返修|修回|修订稿|英文稿|文献综述|'
                    r'\b(?:paper|manuscript|dissertation|thesis|submission|revision|rebuttal)\b', re.I)
_WRITING = re.compile(r'论文|稿件|初稿|修订|审稿|投稿|终稿|修回|撰写|引言|英文稿|参考文献|'
                      r'Overleaf|LaTeX|manuscript|reviewer|rebuttal|submission', re.I)
_SOURCES = re.compile(r'\.(?:tex|docx?|odt|typ)\b', re.I)


def home():
    custom = os.environ.get('PROJECTMEMORY_HOME')
    local = os.environ.get('LOCALAPPDATA')
    return Path(custom) if custom else (Path(local) if local else Path.home()/'.local'/'share')/'ProjectMemory'


def classify(item):
    """Never infer a manuscript from a paper mentioned in a conversation."""
    name, task = item['name'], item['task']
    label = (name+' '+task).replace('_',' ').replace('-',' ')
    if _EXCLUDE.search(label):
        return ''
    files = item['files']
    activity = item['progress']+' '+item['next']
    source = _SOURCES.search(files)
    writing = _WRITING.search(activity)
    explicit = _TITLE.search(label)
    if not explicit and not source and not re.search('Overleaf|LaTeX|英文稿|投稿|手稿|修回|审稿|manuscript',activity,re.I):
        return ''
    named = not _GENERIC.fullmatch(name) or not _GENERIC.fullmatch(task)
    if named and ((source and (writing or explicit)) or
                  (explicit and writing and not re.search(r'\.(?:py|js|exe|pptx)\b',files,re.I))):
        return 'paper'
    return 'candidate'


def _read(path):
    if not path.is_file():
        return '未找到 ChatVault 项目记忆', {}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.6)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        config = db.execute("SELECT value FROM auto_config WHERE k='settings'").fetchone()
        if config and json.loads(config[0]).get('enabled',True) is not True:
            return 'ChatVault 已暂停自动交接', {}
        items = {}
        # Do not read draft changes, decision records, messages, or previous versions.
        for row in db.execute("""SELECT p.id,p.name,p.root,t.task,v.v AS version,v.stamp,
                substr(json_extract(v.doc,'$.progress'),1,4000) AS progress,
                substr(json_extract(v.doc,'$.next'),1,2000) AS next,
                substr(json_extract(v.doc,'$.files'),1,3000) AS files
            FROM projects p JOIN tasks t ON t.pid=p.id
            JOIN versions v ON v.pid=t.pid AND v.task=t.task
            WHERE p.mode='auto' AND v.v=(SELECT max(last.v) FROM versions last
                  WHERE last.pid=t.pid AND last.task=t.task)
            ORDER BY v.stamp DESC"""):
            item = dict(row)
            pid = item.pop('id')
            if not all(isinstance(x,str) and x.strip() for x in (pid,item['name'],item['task'])):
                continue
            for field in ('root','progress','next','files'):
                if not isinstance(item[field],str):
                    item[field]=''
            item['key'] = hashlib.sha256((pid+'\0'+item['task']).encode()).hexdigest()
            item['title'] = (item['name'] if item['task']=='主任务' else
                             item['name']+' · '+item['task'])[:100]
            item['kind'] = classify(item)
            items[item['key']] = item
        return '',items


def _status(db):
    row = db.execute('SELECT enabled FROM vault_config WHERE id=1').fetchone()
    return bool(row and row[0])


def _link(db, item, pid=None):
    if pid is None:
        try:
            pid = db.execute('INSERT INTO projects(title,updated) VALUES(?,?)',
                             (item['title'],timestamp())).lastrowid
        except sqlite3.IntegrityError:
            raise Problem('已有同名稿件，请选择关联已有稿件。')
    else:
        project(db,pid,True)
    db.execute("""INSERT OR REPLACE INTO vault_links(source,project,data,hidden)
                  VALUES(?,?,?,0)""",(item['key'],pid,json.dumps(item,ensure_ascii=False)))
    return pid


def _merge(db,items,action):
    key = action.get('key')
    op = action.get('op')
    selected = None
    if op in ('vault-link','vault-ignore','vault-unlink','vault-restore'):
        require(isinstance(key,str) and len(key)==64)
        existing = db.execute('SELECT project,hidden FROM vault_links WHERE source=?',(key,)).fetchone()
        if op=='vault-unlink':
            require(existing and existing[0] and existing[0]==action.get('project'),'关联已变化，请刷新。')
            db.execute("UPDATE vault_links SET project=NULL,data=NULL,hidden=0 WHERE source=?",(key,))
        elif op=='vault-restore':
            require(existing and existing[1],'候选状态已变化。')
            db.execute('UPDATE vault_links SET hidden=0 WHERE source=?',(key,))
        else:
            require(key in items and items[key]['kind'] and not (existing and existing[0]),
                    '候选已变化，请刷新列表。')
            if op=='vault-ignore':
                db.execute('INSERT OR REPLACE INTO vault_links(source,hidden) VALUES(?,1)',(key,))
            else:
                selected = _link(db,items[key],action.get('project'))
    records = {r['source']:r for r in db.execute('SELECT * FROM vault_links')}
    local = {r['id']:r for r in db.execute('SELECT * FROM projects')}
    titles = {r['title'].casefold() for r in local.values()}
    sources, candidates, ignored = [],[],[]
    for k,row in records.items():
        if row['project'] is None:
            continue
        saved = json.loads(row['data'])
        p = local[row['project']]
        fresh = items.get(k)
        if not p['archived'] and fresh and fresh!=saved:
            db.execute('UPDATE vault_links SET data=? WHERE source=?',(json.dumps(fresh,ensure_ascii=False),k))
            saved=fresh
        sources.append(dict(saved,project=p['id'],frozen=bool(p['archived'] or not fresh)))
    for k,item in items.items():
        row = records.get(k)
        if not item['kind'] or (row and row['project'] is not None):
            continue
        duplicate = item['title'].casefold() in titles
        if not row and item['kind']=='paper' and not duplicate:
            pid = _link(db,item)
            titles.add(item['title'].casefold())
            sources.append(dict(item,project=pid,frozen=False))
            continue
        reason = ('已停止关联' if row else '已有同名稿件' if duplicate else '需核对是否为独立稿件')
        group = ignored if row and row['hidden'] else candidates
        group.append(dict(key=k,title=item['title'],root=item['root'],reason=reason,stamp=item['stamp']))
    sources.sort(key=lambda s:s['stamp'],reverse=True)
    return dict(sources=sources,candidates=candidates,ignored=ignored,selected=selected)


def sync(state,action=None):
    """Serialize a short, read-only snapshot and one writing-library transaction."""
    action = action or {}
    with _lock:
        with database(state) as db:
            if action.get('op')=='vault-toggle':
                value=action.get('enabled')
                require(type(value) is bool)
                db.execute('INSERT OR REPLACE INTO vault_config(id,enabled) VALUES(1,?)',(int(value),))
            enabled = _status(db)
        items,problem = {},''
        if enabled:
            try:
                problem,items = _read(home()/'memory.sqlite')
            except (OSError,sqlite3.Error,TypeError,ValueError,AttributeError):
                problem='暂时无法读取 ChatVault，保留上次记录'
        with database(state) as db:
            require(action.get('op') not in ('vault-link','vault-ignore','vault-restore') or enabled and not problem,
                    '请先恢复 ChatVault 联动。')
            result = _merge(db,items,action)
            result['projects'] = [dict(p) for p in db.execute('SELECT id,title,archived FROM projects ORDER BY archived,updated DESC,id DESC')]
        return dict(result,enabled=enabled,problem=problem)


def _watch(state):
    while True:
        with _lock:
            try:
                if not sync(state)['enabled']:
                    _workers.discard(state)
                    return
            except (sqlite3.Error,OSError,Problem,ValueError):
                pass  # A locked or unavailable writing database can be retried next minute.
        time.sleep(INTERVAL)


def start(state):
    """Opted-in workspaces keep up even when no browser tab is open."""
    state = Path(state)
    with _lock:
        if state in _workers or not (state/DB_NAME).is_file():
            return
        try:
            with database(state) as db:
                if not _status(db):
                    return
        except (sqlite3.Error,OSError,Problem):
            return
        _workers.add(state)
        threading.Thread(target=_watch,args=(state,),name='paperdesk-chatvault',daemon=True).start()


def dispatch(state,action):
    require(action.get('op') in ('vault-sync','vault-toggle','vault-link','vault-unlink','vault-ignore','vault-restore'))
    result = sync(state,action)
    if result['enabled']:
        start(state)
    return result
