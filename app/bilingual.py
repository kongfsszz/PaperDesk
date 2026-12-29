"""Prepare converted pages before inference, and cache individual translations locally."""
from collections import OrderedDict
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3
import threading

import local_translation
from providers import Problem

MAX_PAGES = 1600
MAX_TEXT = 4_000_000


def paragraphs(text):
    """Group sentences without dropping headings, references, numbers or the end of a page."""
    text = text.strip()
    for line in re.split(r'\n\s*\n', text):
        line = ' '.join(line.split())
        while len(line) > 630:
            stops = [m.end() for m in re.finditer(r'[.!?][”")\]]?\s+(?=[A-Z0-9(“\[])', line[:631])]
            stop = stops[-1] if stops and stops[-1] >= 180 else line.rfind(' ', 180, 630)
            if stop < 0:
                stop = 630
            yield line[:stop].strip()
            line = line[stop:].lstrip()
        if line:
            yield line


def archive_pages(state, rid):
    from library_view import catalog_file
    from research import refresh
    from research_index import connect
    from retrieval import safe_doc
    from source_probe import fingerprint

    path, digest = catalog_file(state, rid)
    if path.suffix.lower() != '.pdf':
        raise Problem('目前的中英对照支持 PDF 文献。')
    if fingerprint(path) != digest:
        raise Problem('原件已变化，请更新归档后再打开对照。')
    # Refresh the derived view, including any OCR added after the initial conversion.
    refresh(state, force=(state/'逐页识别'/(digest+'.json')).is_file())
    with connect(state) as db:
        indexed = db.execute('SELECT available FROM lib.indexed WHERE record=?', (rid,)).fetchone()
        if indexed is None:
            raise Problem('这篇论文还在转换中，请在归档完成后重试。')
        try:
            doc = safe_doc(db, rid)
        except ValueError:
            raise Problem('这篇文献暂时没有可用的转换记录，请检查归档状态。') from None
        meta = json.loads(doc['meta'])
        if doc['digest'] != digest or meta.get('status') not in ('已归档', '待确认'):
            raise Problem('文献记录已经更新，请从论文库重新打开。')
        pages = dict(db.execute('SELECT page,text FROM reading_pages WHERE record=? ORDER BY page', (rid,)))
        ocr = set()
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ocr'").fetchone():
            ocr = {r[0] for r in db.execute('SELECT page FROM ocr WHERE record=?', (rid,))}
        total = max(int(meta.get('pages') or 0), max(pages, default=0))
        # Archive conversion can substitute title + abstract on a scanned cover.
        if 'OCR' in (meta.get('extraction') or ''):
            original = json.loads(db.execute('SELECT info FROM lib.records WHERE id=?', (rid,)).fetchone()[0])
            n = original.get('page')
            if n not in ocr and pages.get(n) == (original.get('title') or '')+' '+(original.get('abstract') or ''):
                pages.pop(n, None)
    return digest, meta.get('title') or meta.get('zh') or '文献 '+str(rid), total, pages, ocr


def _layout_handle(digest, groups, parts, inline=()):
    key = ['layout-v1', digest, groups, parts]
    if inline:
        # A newly protected formula must not hit its old plain-text cache entry.
        key.append(sorted(inline))
    return sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()


def _formula_keys(inline):
    """Only the masking template and ordered original expressions affect translation."""
    return {idx: (block.get('template'), tuple(
        item['text'] if isinstance(item, dict) else item for item in block['inline']))
        for idx, block in inline.items()}


def _page_positions(groups, parts):
    """Only a unique occurrence on the same source page can be reused."""
    positions = {}
    offset = 0
    for page, count in enumerate(groups):
        for idx in range(offset, offset+count):
            key = (page, parts[idx])
            positions[key] = None if key in positions else idx
        offset += count
    return positions


class Reader:
    def __init__(self, state):
        self.state = state
        self.documents = OrderedDict()
        self.inline = {}
        self.lock = threading.Lock()
        self.inflight = set()

    def prepare(self, digest, title, total, pages, ocr):
        if not total or not any((text or '').strip() for text in pages.values()):
            raise Problem('未转换出可翻译的正文。扫描件请先完成 OCR 文字识别，再打开对照。')
        if total > MAX_PAGES or sum(len(s or '') for s in pages.values()) > MAX_TEXT:
            raise Problem('文献过长，请拆分为较短的 PDF 后再转换。')
        rows, parts = [], []
        for n in range(1, total+1):
            blocks = []
            for text in paragraphs(pages.get(n) or ''):
                blocks.append({'id': len(parts), 'text': text})
                parts.append(text)
            rows.append({'page': n, 'blocks': blocks, 'ocr': n in ocr})
        # A changed file, OCR overlay or segmentation cannot inherit stale translations.
        handle = sha256(json.dumps([digest, rows], ensure_ascii=False).encode()).hexdigest()
        self._remember(handle,parts)
        return dict(doc=handle, title=title, pages=rows)

    def register_layout(self, digest, document):
        """Keep layout blocks separate from full text, even for the same original."""
        blocks = [block for page in document['pages'] for block in page['blocks']]
        parts = [block['text'] for block in blocks]
        inline = {i: block for i, block in enumerate(blocks) if 'inline' in block}
        groups = [len(page['blocks']) for page in document['pages']]
        formulas = _formula_keys(inline)
        prior = document.get('prior_layout')
        # v1.0.17 used only the positions of mixed blocks. Keep that identity
        # for a known identical plan, including existing automatic PDF links.
        if prior and prior['groups'] == groups and prior['parts'] == parts and (
                _formula_keys(prior.get('inline', {})) == formulas):
            handle = _layout_handle(digest, groups, parts, inline)
        elif formulas or prior:
            key = ['layout-v2', digest, groups, parts, sorted(formulas.items())]
            handle = sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()
        else:
            handle = _layout_handle(digest, groups, parts)
        versions = [v for v in (prior, document.get('previous')) if v]
        if versions and (self.state/'对照翻译.sqlite3').is_file():
            self._reuse_layout(digest, versions, handle, groups, parts, formulas)
        self._remember(handle, parts, inline)
        return handle

    def _reuse_layout(self, digest, versions, handle, groups, parts, formulas):
        sources = {}
        for version in versions:
            counts, texts = version['groups'], version['parts']
            if len(counts) != len(groups) or sum(counts) != len(texts):
                continue
            original = version.get('inline', {})
            old = _layout_handle(digest, counts, texts, original)
            if old != handle:
                sources.setdefault(old, (counts, texts, _formula_keys(original)))
        if not sources:
            return
        with closing(self.database()) as db, db:
            if not any(db.execute('SELECT 1 FROM results WHERE doc=? LIMIT 1', (old,)).fetchone()
                       for old in sources):
                return
            # Claim and copy in one transaction. Clearing the new layout must stay
            # effective even when a previous layout still has translations.
            db.execute('CREATE TABLE IF NOT EXISTS layout_migrations(doc TEXT PRIMARY KEY)')
            if not db.execute('INSERT OR IGNORE INTO layout_migrations VALUES(?)', (handle,)).rowcount:
                return
            new = _page_positions(groups, parts)
            for old, (counts, texts, old_formulas) in sources.items():
                remap = {}
                for key, src in _page_positions(counts, texts).items():
                    dest = new.get(key)
                    if (src is not None and dest is not None
                            and old_formulas.get(src) == formulas.get(dest)):
                        remap[src] = dest
                rows = db.execute('SELECT model,part,translation FROM results WHERE doc=?', (old,))
                db.executemany('INSERT OR IGNORE INTO results(doc,model,part,translation) VALUES(?,?,?,?)',
                               ((handle, model, remap[src], value) for model, src, value in rows if src in remap))
                # A cleared result must stay cleared even when a pre-v1.0.17
                # copy still exists. The newer layout has already imported it.
                if db.execute('SELECT 1 FROM layout_migrations WHERE doc=?', (old,)).fetchone():
                    break

    def _remember(self, handle, parts, inline=None):
        with self.lock:
            self.documents[handle] = parts
            if inline:
                self.inline[handle] = inline
            self.documents.move_to_end(handle)
            while len(self.documents) > 8:
                evicted, _ = self.documents.popitem(last=False)
                self.inline.pop(evicted, None)

    def convert(self, content):
        """Local file picker: same page conversion as the archive, no file or catalog writes."""
        import fitz
        from knowledge import converted_pdf_pages
        from original_reader import _render_lock
        if b'%PDF-' not in content[:1024]:
            raise Problem('请选择有效的 PDF 文件。')
        try:
            with _render_lock, fitz.open(stream=content, filetype='pdf') as pdf:
                if not pdf.is_pdf or pdf.needs_pass:
                    raise Problem('请先在本机打开并另存可读取的 PDF。')
                if len(pdf) > MAX_PAGES:
                    raise Problem('页数过多，请分卷转换。')
                title = (pdf.metadata or {}).get('title') or ''
                total = len(pdf)
                pages, size = {}, 0
                for n, text in converted_pdf_pages(pdf):
                    size += len(text)
                    if size > MAX_TEXT:
                        raise Problem('文献过长，请先拆分为较短的 PDF。')
                    pages[n] = text
        except Problem:
            raise
        except (RuntimeError, ValueError, OverflowError, OSError):
            raise Problem('PDF 转换失败，请检查原文件是否完整。') from None
        return self.prepare(sha256(content).hexdigest(), title[:500], total, pages, set())

    def database(self):
        path = self.state/'对照翻译.sqlite3'
        if path.resolve() != path.absolute():
            raise Problem('对照翻译缓存路径异常。')
        db = sqlite3.connect(path, timeout=8)
        db.execute('''CREATE TABLE IF NOT EXISTS results(
            doc TEXT NOT NULL, model TEXT NOT NULL, part INTEGER NOT NULL, translation TEXT NOT NULL,
            PRIMARY KEY(doc,model,part))''')
        return db

    def dispatch(self, data):
        op = data.get('op')
        if op == 'prepare':
            return self.prepare(*archive_pages(self.state, data.get('rid')))
        handle, model = data.get('doc'), data.get('model')
        with self.lock:
            if not isinstance(handle, str) or handle not in self.documents:
                raise Problem('转换结果已释放，请重新打开这篇论文。已完成的译文会保留。')
            self.documents.move_to_end(handle)
            parts = self.documents[handle]
            inline = self.inline.get(handle)
        if not isinstance(model, str) or model not in local_translation.dispatch(self.state, {'op':'models'})['models']:
            raise Problem('请选择可用的本机翻译模型。')
        with closing(self.database()) as db:
            if op == 'cache':
                return {'results': dict(db.execute('SELECT part,translation FROM results WHERE doc=? AND model=?',
                                                   (handle, model)))}
            if op == 'clear':
                with self.lock:
                    if any(k[:2] == (handle, model) for k in self.inflight):
                        raise Problem('还有段落正在翻译，请稍后再清除。')
                    with db:
                        db.execute('DELETE FROM results WHERE doc=? AND model=?', (handle, model))
                return {'results': {}}
            idx = data.get('part')
            if op != 'part' or type(idx) is not int or not 0 <= idx < len(parts):
                raise Problem('请检查对照段落编号。')
            key = (handle, model, idx)
            found = db.execute('SELECT translation FROM results WHERE doc=? AND model=? AND part=?', key).fetchone()
            if found:
                return {'translation': found[0]}
        with self.lock:
            if key in self.inflight:
                raise Problem('另一个窗口正在翻译此段，请稍后继续。')
            self.inflight.add(key)
        try:
            def translate(text):
                return local_translation.dispatch(self.state, {'model': model, 'target': 'zh', 'text': text})['translation']

            if inline and idx in inline:
                from layout_pdf import translate_inline
                value = translate_inline(inline[idx], translate)
            else:
                value = translate(parts[idx])
            result = {'translation': value}
            with closing(self.database()) as db, db:
                db.execute('INSERT OR REPLACE INTO results VALUES(?,?,?,?)', (*key, result['translation']))
            return result
        finally:
            with self.lock:
                self.inflight.discard(key)
