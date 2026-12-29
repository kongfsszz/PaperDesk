"""Optional, resumable inbox translation. Only the local workbench owns a worker."""
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading

from providers import Problem
import local_translation
from layout_jobs import LayoutJobs

DB = '自动翻译.sqlite3'
OUT = '中文译稿'


@contextmanager
def database(state):
    path = state/DB
    if path.resolve() != path.absolute():
        raise Problem('自动翻译记录路径异常。')
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('''CREATE TABLE IF NOT EXISTS settings(
            id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER,pdf INTEGER,model TEXT,
            layout TEXT NOT NULL DEFAULT 'text')''')
        db.execute('''CREATE TABLE IF NOT EXISTS jobs(
            rid INTEGER PRIMARY KEY, digest TEXT UNIQUE, phase TEXT, model TEXT,
            done INTEGER DEFAULT 0, total INTEGER DEFAULT 0, problem TEXT DEFAULT '',
            filename TEXT DEFAULT '', checksum TEXT DEFAULT '', doc TEXT DEFAULT '',
            layout TEXT NOT NULL DEFAULT 'text')''')
        if db.execute('PRAGMA user_version').fetchone()[0] == 0:
            # Upgrade existing queues in place. Recheck the schema after acquiring the write lock.
            db.execute('BEGIN IMMEDIATE')
            for table in ('settings','jobs'):
                if not any(c['name']=='layout' for c in db.execute(f'PRAGMA table_info({table})')):
                    db.execute(f"ALTER TABLE {table} ADD COLUMN layout TEXT NOT NULL DEFAULT 'text'")
            db.execute('PRAGMA user_version=1')
            db.commit()
        yield db


def settings(db):
    row = db.execute('SELECT * FROM settings WHERE id=1').fetchone()
    return dict(enabled=bool(row and row['enabled']), pdf=bool(row and row['pdf']),
                model=row['model'] if row else '', layout=row['layout'] if row else 'text')


def pdf_mode(cfg):
    return cfg.get('layout', 'text') if cfg['pdf'] else 'text'


def has_layout_job(state, rid):
    """Read completed jobs using the layout originally used, even after preferences change."""
    if type(rid) is not int or rid < 1 or not (state/DB).is_file():
        return False
    try:
        with database(state) as db:
            row = db.execute('SELECT phase,layout,doc FROM jobs WHERE rid=?',(rid,)).fetchone()
            if not row:
                return False
            cfg = settings(db)
            if row['phase'] in ('wait','run') and cfg['enabled']:
                return pdf_mode(cfg) == 'layout'
            return bool(row['doc']) and row['layout'] == 'layout'
    except (OSError, sqlite3.Error, Problem):
        return False


def models_for(state):
    try:
        return local_translation.dispatch(state, {'op':'models'})['models']
    except (ValueError, OSError, ImportError, Problem, AttributeError):
        return {}


def options(state, data):
    op = data.get('op')
    if op == 'paper':
        rid = data.get('rid')
        if type(rid) is not int or rid < 1:
            raise Problem('请检查文献编号。')
        if not (state/DB).exists():
            return {}
        with database(state) as db:
            r = db.execute('SELECT * FROM jobs WHERE rid=?', (rid,)).fetchone()
            if not r:
                return {}
            if r['doc'] and r['doc'] != data.get('doc'):
                # Re-segmenting the same paper changes the cache identity, but
                # does not invalidate an earlier, independently verified PDF.
                if r['phase']=='done' and r['layout']=='layout' and r['filename']:
                    try:
                        pdf_file(state,rid)
                    except (Problem,OSError,ValueError):
                        return {}
                    return dict(active=False,pdf=True)
                return {}
            config = settings(db)
            active = bool(config['enabled'] and r['phase'] in ('wait','run'))
            return dict(active=active, model=config['model'] if active else r['model'],
                        layout=pdf_mode(config) if active else r['layout'],
                        phase=r['phase'], done=r['done'], total=r['total'], pdf=bool(r['filename']))
    models = models_for(state)
    default = 'vox' if 'vox' in models else next(iter(models), '')
    if op == 'status' and not (state/DB).exists():
        return dict(enabled=False, pdf=False, layout='text', model=default, models=models,
                    pending=0, failed=0, running=False, progress='')
    with database(state) as db:
        if op == 'save':
            enabled, pdf, model = (data.get(k) for k in ('enabled','pdf','model'))
            layout = data.get('layout',settings(db)['layout'])
            if (type(enabled) is not bool or type(pdf) is not bool or not isinstance(model,str)
                    or layout not in ('text','layout')):
                raise Problem('请检查自动翻译选项。')
            if model not in models and (enabled or model != settings(db)['model']):
                raise Problem('本机模型不可用，请先按照教程配置。')
            db.execute('INSERT OR REPLACE INTO settings(id,enabled,pdf,model,layout) VALUES(1,?,?,?,?)',
                       (enabled,pdf,model,layout))
        elif op == 'retry':
            db.execute("UPDATE jobs SET phase='wait',problem='' WHERE phase='error'")
        elif op != 'status':
            raise Problem('不支持的自动翻译操作。')
        cfg = settings(db)
        pending, failed = db.execute("""SELECT count(*) FILTER (WHERE phase IN ('wait','run')),
                                  count(*) FILTER (WHERE phase='error') FROM jobs""").fetchone()
        current = db.execute("SELECT * FROM jobs WHERE phase='run' LIMIT 1").fetchone()
        progress = ''
        if current:
            progress = f"文献 {current['rid']} · {current['done']} / {current['total']} 段"
        elif failed:
            progress = db.execute("SELECT problem FROM jobs WHERE phase='error' ORDER BY rid DESC LIMIT 1").fetchone()[0]
        elif cfg['enabled'] and not pending:
            last = db.execute("SELECT * FROM jobs WHERE phase='done' ORDER BY rid DESC LIMIT 1").fetchone()
            if last:
                progress = f"文献 {last['rid']} 已翻译" + ('，中文 PDF 已保存。' if last['filename'] else '。')
        cfg['model'] = cfg['model'] or default
        return dict(**cfg, models=models, pending=pending, failed=failed,
                    running=current is not None, progress=progress)


def english(title, sample):
    """Conservative text heuristic. Do not ask another model to classify language."""
    text = (title+' '+sample)[:8000]
    latin = len(re.findall('[A-Za-z]', text))
    if latin < 60 or len(re.findall(r'[\u3400-\u9fff]', text)) * 6 > latin:
        return False
    words = set(re.findall(r'[a-z]+', text.lower()))
    return len(words.intersection('the of and is are in that using a an to for with from we this on by our as at was results'.split())) >= 3


def enqueue(state, catalog, rid):
    """Called only after a new, non-duplicate inbox import has been converted."""
    if not rid or not (state/DB).is_file():
        return
    with database(state) as db:
        cfg = settings(db)
        if not cfg['enabled']:
            return
        row = catalog.execute('''SELECT r.digest,r.info FROM records r JOIN indexed i ON i.record=r.id
                                 WHERE r.id=? AND r.pending=0 AND i.available>0''', (rid,)).fetchone()
        if not row:
            return
        digest, raw = row
        m = json.loads(raw)
        if m.get('kind') != 'PDF' or m.get('status') not in ('已归档','待确认'):
            return
        sample = ' '.join(r[0] for r in catalog.execute(
            'SELECT substr(text,1,3500) FROM pages WHERE record=? ORDER BY page LIMIT 3', (rid,)))
        if not english(m.get('title') or '', sample):
            return
        db.execute("INSERT OR IGNORE INTO jobs(rid,digest,phase,model,layout) VALUES(?,?,'wait',?,?)",
                   (rid,digest,cfg['model'],pdf_mode(cfg)))


def directory(state):
    path = state.parent/OUT
    if path.resolve() != path.absolute() or (path.exists() and
            (not path.is_dir() or getattr(path.lstat(),'st_file_attributes',0) & 0x400)):
        raise Problem('中文译稿目录不可用，请检查同名文件或目录链接。')
    return path


def ready_ids(state):
    if not (state/DB).is_file():
        return []
    try:
        with database(state) as db:
            return [r[0] for r in db.execute("SELECT rid FROM jobs WHERE phase='done' AND filename<>''")]
    except (OSError, sqlite3.Error, Problem):
        return []


def pdf_file(state, rid):
    from library_view import catalog_file
    _, digest = catalog_file(state, rid)
    if not (state/DB).exists():
        raise Problem('此文献没有自动生成的中文 PDF。')
    with database(state) as db:
        row = db.execute("SELECT filename,checksum FROM jobs WHERE rid=? AND digest=? AND phase='done'",
                         (rid, digest)).fetchone()
    if not row or not row[0] or Path(row[0]).name != row[0] or ':' in row[0] or not row[0].endswith('.pdf'):
        raise Problem('中文译稿尚未生成。')
    path = directory(state)/row[0]
    if not path.is_file() or path.resolve() != path.absolute():
        raise Problem('中文译稿已移动，请检查中文译稿目录。')
    if hashlib.sha256(path.read_bytes()).hexdigest() != row[1]:
        raise Problem('中文译稿已被其他程序修改，请从文件夹核对。')
    return path


def store_pdf(state, rid, title, content):
    from knowledge import safe_part
    folder = directory(state)
    folder.mkdir(exist_ok=True)
    name = f'文献{rid} - {safe_part(title, 78) or "英文文献"} - 中文译稿'
    checksum = hashlib.sha256(content).hexdigest()
    # Use an atomic, non-overwriting Windows rename, including after an interrupted run.
    with tempfile.NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as tmp:
        tmp.write(content)
    path = Path(tmp.name)
    try:
        for i in range(1000):
            target = folder/(name+('' if i == 0 else f' ({i})')+'.pdf')
            if target.exists():
                if target.is_file() and target.resolve()==target and hashlib.sha256(target.read_bytes()).hexdigest()==checksum:
                    return target.name, checksum
                continue
            try:
                if os.name == 'nt':
                    path.rename(target)
                else:
                    os.link(path,target)
                return target.name, checksum
            except FileExistsError:
                continue
        raise Problem('同名译稿过多，请检查中文译稿目录。')
    finally:
        path.unlink(missing_ok=True)


class Worker:
    def __init__(self, state, reader):
        self.state, self.reader = state, reader
        self.layouts = LayoutJobs(reader)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, name='paper-translation', daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join()

    def loop(self):
        while not self.stop.is_set():
            try:
                if (self.state/DB).is_file() and self.run_one():
                    continue
            except (OSError, sqlite3.Error, Problem):
                pass
            self.stop.wait(4)

    def run_one(self):
        with database(self.state) as db:
            cfg = settings(db)
            if not cfg['enabled']:
                db.execute("UPDATE jobs SET phase='wait' WHERE phase='run'")
                return False
            job = db.execute("SELECT * FROM jobs WHERE phase IN ('wait','run') ORDER BY rid LIMIT 1").fetchone()
            if not job:
                return False
            rid = job['rid']
            db.execute("UPDATE jobs SET phase='run',model=?,layout=?,doc='',done=0,total=0,problem='' WHERE rid=?",
                       (cfg['model'],pdf_mode(cfg),rid))
        try:
            self.process(rid,job['digest'],cfg)
        except Exception as exc:
            reason = str(exc) if isinstance(exc,Problem) else '请核查模型、原件和译稿目录后重试。'
            with database(self.state) as db:
                db.execute("UPDATE jobs SET phase='error',problem=? WHERE rid=?", (f'文献 {rid} · '+reason[:140],rid))
        return True

    def paused(self, rid, cfg):
        with database(self.state) as db:
            if not self.stop.is_set() and settings(db) == cfg:
                return False
            db.execute("UPDATE jobs SET phase='wait' WHERE rid=?", (rid,))
            return True

    def process(self, rid, digest, cfg):
        from library_view import catalog_file
        from source_probe import fingerprint
        model = cfg['model']
        label = models_for(self.state).get(model)
        if not label:
            raise Problem('所选本机翻译模型不可用，请检查设置。')
        if catalog_file(self.state, rid)[1] != digest:
            raise Problem('文献版本已改变，未翻译。')
        plan = self.layouts.archive(rid, digest) if pdf_mode(cfg)=='layout' else None
        if plan:
            handle, title, parts = plan.handle, plan.title, range(plan.count)
        else:
            document = self.reader.dispatch({'op':'prepare','rid':rid})
            handle, title = document['doc'], document['title']
            parts = [p['id'] for page in document['pages'] for p in page['blocks']]
        request = dict(doc=handle, model=model)
        results = self.reader.dispatch(dict(request, op='cache'))['results']
        with database(self.state) as db:
            db.execute('UPDATE jobs SET doc=?,done=?,total=? WHERE rid=?',
                       (handle,len(results),len(parts),rid))
        for number in parts:
            if number in results:
                continue
            if self.paused(rid,cfg):
                return
            if plan:
                results[number] = self.layouts.part(plan, model, number)
            else:
                results[number] = self.reader.dispatch(dict(request,op='part',part=number))['translation']
            with database(self.state) as db:
                db.execute('UPDATE jobs SET done=? WHERE rid=?',(len(results),rid))
            self.stop.wait(.25)
        if self.paused(rid,cfg):
            return
        name = checksum = ''
        if cfg['pdf']:
            if plan:
                content = self.layouts.render(plan,results)
            else:
                from chinese_pdf import render
                from original_reader import _render_lock
                with _render_lock:
                    content = render(document,results,label)
            if self.paused(rid,cfg):
                return
            src, current = catalog_file(self.state,rid)
            if current != digest or fingerprint(src) != digest:
                raise Problem('文献版本已改变，未写入译稿。')
            name,checksum = store_pdf(self.state,rid,title,content)
        with database(self.state) as db:
            db.execute("UPDATE jobs SET phase='done',filename=?,checksum=? WHERE rid=?",
                       (name,checksum,rid))
