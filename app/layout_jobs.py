"""Share layout-specific text and translations without persisting uploaded PDFs."""
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import threading

from bilingual import archive_pages
from library_view import catalog_file
from original_reader import _render_lock
from providers import Problem


def archive_bytes(state, rid, digest):
    path, expected = catalog_file(state, rid)
    if path.suffix.lower() != '.pdf' or expected != digest:
        raise Problem('文献版本已改变，请重新打开 PDF。')
    try:
        content = path.read_bytes()
    except OSError:
        raise Problem('无法读取 PDF，请核查原件。') from None
    if sha256(content).hexdigest() != digest:
        raise Problem('原文件已更改，请重新归档后再翻译。')
    return content


@dataclass
class Plan:
    digest: str
    rid: int | None
    content: bytes | None
    document: dict
    handle: str
    count: int
    title: str

    def reading(self):
        # The comparison view needs no coordinates, image data or font information.
        pages = [dict(page=p['page'], ocr=bool(p.get('ocr')),
                      blocks=[dict(id=b['id'], text=b['text']) for b in p['blocks']])
                 for p in self.document['pages']]
        return dict(layout=True, doc=self.handle, title=self.title, pages=pages,
                    retained=self.document.get('retained', 0))


class LayoutJobs:
    def __init__(self, reader):
        self.reader = reader
        self.state = reader.state
        self.lock = threading.Lock()
        self.translating = threading.Lock()
        self.active = OrderedDict()

    def prepare(self, content, digest, rid=None, title=''):
        from layout_pdf import prepare
        if b'%PDF-' not in content[:1024]:
            raise Problem('请选择可读取的 PDF 文件。')
        try:
            with _render_lock:
                document = prepare(content)
        except Problem:
            raise
        except (RuntimeError, ValueError, OverflowError, OSError):
            raise Problem('版面分析失败，请检查文件是否完整或受密码保护。') from None
        pages = document['pages']
        count = sum(len(p['blocks']) for p in pages)
        if not count:
            raise Problem('未找到可安全替换的英文段落，扫描件或复杂版面请使用文字对照。')
        handle = self.reader.register_layout(digest, document)
        return Plan(digest, rid, None if rid else content, document, handle, count,
                    title or document.get('title') or '英文文献')

    def archive(self, rid, expected=None):
        digest, title = archive_pages(self.state, rid)[:2]
        if expected is not None and expected != digest:
            raise Problem('归档版本已更新，请重新打开文献。')
        content = archive_bytes(self.state, rid, digest)
        return self.prepare(content, digest, rid, title)

    def _touch(self, plan):
        # Reader keeps a separate LRU of text. Restore an active plan after other papers were opened.
        with self.reader.lock:
            if plan.handle in self.reader.documents:
                return
        self.reader.register_layout(plan.digest, plan.document)

    def part(self, plan, model, number):
        if type(number) is not int or not 0 <= number < plan.count:
            raise Problem('请检查版面分段编号。')
        # A concurrent request for the same segment will observe the first request's cache entry.
        with self.translating:
            self._touch(plan)
            data = dict(op='part',doc=plan.handle,model=model,part=number)
            return self.reader.dispatch(data)['translation']

    def render(self, plan, results):
        from layout_pdf import render
        if any(not results.get(i) for i in range(plan.count)):
            raise Problem('还有段落未完成，请继续翻译后再生成 PDF。')
        content = plan.content if plan.rid is None else archive_bytes(self.state,plan.rid,plan.digest)
        try:
            with _render_lock:
                return render(content, plan.document, results)
        except Problem:
            raise
        except (RuntimeError, ValueError, OverflowError, OSError):
            raise Problem('无法生成原版式 PDF，已完成的译段仍保存在本机。') from None

    def dispatch(self, data, content=None):
        op = data.get('op')
        model = data.get('model')
        if not isinstance(model, str) or not model:
            raise Problem('请选择翻译模型。')
        if op == 'prepare':
            from local_translation import dispatch
            if model not in dispatch(self.state, {'op':'models'})['models']:
                raise Problem('请选择可用的本机翻译模型。')
            if content is None:
                plan = self.archive(data.get('rid'))
            else:
                plan = self.prepare(content, sha256(content).hexdigest())
            results = self.reader.dispatch(dict(op='cache',doc=plan.handle,model=model))['results']
            # Keep at most two manual plans. Only a file-picker job holds its PDF in memory.
            with self.lock:
                key = (plan.handle,model)
                self.active[key] = plan
                self.active.move_to_end(key)
                while len(self.active) > 2:
                    self.active.popitem(last=False)
            info = dict(doc=plan.handle,count=plan.count,completed=sorted(results),
                        retained=plan.document.get('retained',0))
            if data.get('preview') is True:
                info['reading'] = plan.reading()
            return info
        handle = data.get('doc')
        key = (handle,model)
        with self.lock:
            if not isinstance(handle,str) or key not in self.active:
                raise Problem('请重新选择 PDF 和模型，已完成的段落可以继续使用。')
            self.active.move_to_end(key)
            plan = self.active[key]
        if op == 'part':
            translation = self.part(plan, model, data.get('part'))
            return {'ok':True, 'translation':translation}
        if op == 'pdf':
            self._touch(plan)
            results = self.reader.dispatch(dict(op='cache',doc=handle,model=model))['results']
            content = self.render(plan,results)
            pages=plan.document.get('fallback_pages',[])
            return content, {'X-Layout-Fallback-Pages':','.join(map(str,pages[:12])),
                             'X-Layout-Fallback':int(plan.document.get('fallback',0)),
                             'X-Layout-Replaced':int(plan.document.get('replaced',plan.count))}
        raise Problem('未知的版面翻译操作。')
