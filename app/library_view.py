"""Authenticated library view for the loopback UI. No directory tree is served."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path

import explorer_window
from providers import Problem

FOLDERS = {'archive': '论文库', 'inbox': '00_收件箱', 'duplicates': '重复下载'}
JSON = 'application/json'


def snapshot(path, name, default=None):
    # Parse the offline export strictly as JSON. Never execute a data file over HTTP.
    if not path.exists() and default is not None:
        return default
    prefix = 'window.' + name + '='
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError()
    text = path.read_text(encoding='utf-8').strip()
    if not text.startswith(prefix) or not text.endswith(';'):
        raise ValueError()
    return json.loads(text[len(prefix):-1])


def open_folder(root, key):
    target = root / FOLDERS[key]
    if (target.resolve(strict=True) != target or not target.is_dir()
            or getattr(target.lstat(), 'st_file_attributes', 0) & 0x400):
        raise Problem('本机目录不可用。')
    explorer_window.show(target)


def catalog_file(state, rid):
    from paper_review import get_db
    from duplicate_review import valid_path
    if type(rid) is not int or rid <= 0:
        raise Problem('请先选择论文库中的文献。')
    with closing(get_db(state)) as db:
        row = db.execute('SELECT path,info,digest FROM records WHERE id=? AND pending=0', (rid,)).fetchone()
    if not row:
        raise Problem('原件已移出论文库，请刷新后再试。')
    try:
        path = valid_path(state.parent, {'path': row[0], 'm': json.loads(row[1])})
        return path, row[2]
    except (OSError, ValueError) as exc:
        raise Problem('本地原件已移走或无法读取，请核对文件位置后重试。') from exc


def original(state, rid):
    path, expected = catalog_file(state, rid)
    try:
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
    except (OSError, ValueError) as exc:
        raise Problem('本地原件已移走或无法读取，请核对文件位置后重试。') from exc
    if digest != expected:
        raise Problem('原件已经变化，请核对后再打开。')
    return content, 'application/pdf' if path.suffix.lower() == '.pdf' else 'application/octet-stream'


def dispatch(state, data):
    op = data.get('op')
    try:
        if op in ('translation-path','translation-show'):
            from auto_translate import pdf_file
            path=pdf_file(state,data.get('rid'))
            if op=='translation-path':
                return {'path':str(path)}, JSON
            explorer_window.show(path,select=True)
            return {'opened':True}, JSON
        if op == 'reminder':
            from reminder_prefs import change
            return change(state, data), JSON
        if op in ('copy-check','copy-trash'):
            from paper_review import handle
            return handle(state, data), JSON
        if op in ('inbox-show','inbox-preview','supplement-check','supplement-attach','supplement-open','supplement-show','supplement-path','inbox-path'):
            from supplements import dispatch as supplements
            return supplements(state, data)
        if op == 'folder':
            open_folder(state.parent, data['key'])
            return {'opened': True}, JSON
        if op in ('show-original', 'original-path'):
            from source_probe import fingerprint
            path, expected = catalog_file(state, data.get('rid'))
            if fingerprint(path) != expected:
                raise Problem('文件内容已变化，请先核对原件。')
            if op == 'original-path':
                return {'path': str(path)}, JSON
            explorer_window.show(path, select=True)
            return {'opened': True}, JSON
        if op == 'open-original':
            from original_reader import read_page
            return read_page(state,data), JSON
        if op == 'original':
            return original(state, int(data['rid']))
        if op == 'examples':
            path = Path(__file__).resolve().with_name('library_examples.js')
            return {'rows': snapshot(path, 'paperExamples')}, JSON
        if op in ('catalog', 'health'):
            health = snapshot(state/'状态.js', 'libraryHealth', {})
            from auto_translate import ready_ids
            health['translated']=ready_ids(state)
            health['fileActions'] = True
            from reminder_prefs import muted
            from source_probe import is_supplement
            hidden=muted(state)
            health['mutedKeys']=sorted(hidden)
            # A toggle, a replacement or an attachment can precede the watcher's next heartbeat.
            old=health.get('errors',[])
            issues,quiet=[],[]
            for entry in old+health.get('mutedInbox',[]):
                name=entry['name']
                if Path(name).name!=name or not (state.parent/'00_收件箱'/name).is_file():
                    continue
                entry.setdefault('error','已恢复提醒，等待重新检查')
                if is_supplement(name) or '补充材料' in entry['error']:
                    entry['supplement']=True
                (quiet if entry.get('reminderKey') in hidden else issues).append(entry)
            health.update(errors=issues,mutedInbox=quiet,waiting=max(0,health.get('waiting',0)-len(old)+len(issues)))
            value = {'health': health}
            if op == 'catalog':
                value.update(rows=snapshot(state/'目录.js', 'libraryRows', []),
                             inbox=str(state.parent/FOLDERS['inbox']) + os.sep)
            return value, JSON
        if op == 'pages':
            volume = data.get('volume')
            if type(volume) is not int or not 0 <= volume < 10**9:
                raise ValueError()
            pages = snapshot(state/'全文'/f'pages-{volume}.js', 'paperPages')
            return {'pages': pages}, JSON
    except OSError as exc:
        raise Problem('未能读取本机目录或文件，请确认归档助手已启动。') from exc
    raise ValueError()
