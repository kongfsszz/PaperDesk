"""Local reminder preferences. Leave catalog revisions, review results and files intact."""
import hashlib
import json
import os
from contextlib import closing

from providers import Problem


def inbox_key(name, stamp):
    return hashlib.sha256(json.dumps(['inbox', name, stamp]).encode()).hexdigest()


def paper_key(rid, digest):
    return hashlib.sha256(f'paper:{rid}:{digest}'.encode()).hexdigest()


def muted(state, *, writing=False):
    try:
        values = json.loads((state/'已关闭提醒.json').read_text('utf8'))
        if not isinstance(values,list) or not all(isinstance(v,str) and len(v)==64 for v in values):
            raise ValueError()
        return set(values)
    except FileNotFoundError:
        return set()
    except (OSError,ValueError) as exc:
        if writing:
            raise Problem('无法读取已关闭的提醒，原设置已保留。') from exc
        return set()


def change(state, data):
    from archive import catalog_write, snapshot
    from duplicate_review import identify, is_wait
    from paper_review import get_db, check
    from supplements import inbox_file
    rid, quiet = data.get('rid'), data.get('muted')
    check(type(quiet) is bool, '请指定是否关闭提醒。')
    with catalog_write(state.parent):
        if 'rid' in data:
            check(type(rid) is int and rid>0, '请先选择一份待确认文献。')
            with closing(get_db(state)) as db:
                row=db.execute('SELECT id,info,path,digest,pending FROM records WHERE id=? AND pending=0',(rid,)).fetchone()
            check(row and is_wait(identify(*row)), '文献已处理，请刷新列表。')
            key=paper_key(rid,row[3])
        else:
            path=inbox_file(state,data.get('name'))
            key=inbox_key(path.name,snapshot(path))
        check(data.get('key')==key, '文件已变化，请刷新后再操作。')
        keys=muted(state,writing=True)
        if quiet:
            keys.add(key)
        else:
            keys.discard(key)
        path=state/'已关闭提醒.json'
        tmp=path.with_suffix('.new')
        tmp.write_text(json.dumps(sorted(keys)),encoding='utf8')
        os.replace(tmp,path)
        return dict(muted=quiet)
