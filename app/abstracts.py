"""Bounded, local abstract extraction. Never generate text for a missing abstract."""
import re
import unicodedata

from source_probe import norm

_LABEL = r'(?:中\s*文\s*)?(?:摘\s*要|内\s*容\s*提\s*要|提\s*要|概\s*要)'
_KEY = r'(?:关\s*键\s*[词字]|主\s*题\s*词)'
_START = re.compile(r'(?:^|(?<=[\s。；;])|(?=[【\[〔〈]))[【\[〔〈(]?[ \t]*' + _LABEL +
                    r'(?=[\s】\]〕〉):︰.·—-])[\s】\]〕〉):︰.·—-]*', re.M)
_END = re.compile(r'(?:^|(?<=[\s。！？.!?])|(?=[【\[〔〈]))[【\[〔〈(]?[ \t]*(?:' +
                  _KEY + r'|中图分类号|文献标[志识]码|key\s*words?)(?=[\s】\]〕〉):︰·—-]|$)', re.M | re.I)
_BREAK = re.compile(r'(?m)^\s*(?:(?:[01一][.、]?\s*)?(?:引\s*言|绪\s*论|前\s*言)|目\s*录|参考文献|致谢|'
                    r'(?:英\s*文\s*)?[\[【]?abstract\b|第[一1]章|收稿日期|中图分类号|文献标[志识]码|'
                    r'(?:I|1)\.?\s*introduction\b)', re.I)
_NUMBER = re.compile(r'[-—–]?\s*(?:第\s*)?(?:[IVXL]{1,7}|\d{1,3})(?:\s*页)?\s*[-—–]?', re.I)


def _clean(text):
    text = unicodedata.normalize('NFKC', text or '')
    return re.sub('[\u200b\ufeff\ue000-\uf8ff]', ' ', text).replace('\r', '\n')


def _body(parts):
    return re.sub(r'(?<=[。！？；，、：])\s+(?=[一-鿿])', '', norm('\n'.join(parts)))


def _valid(text):
    return (32 <= len(text) <= 7000 and len(re.findall('[一-鿿]', text)) >= 16
            and not re.search(r'\.{4}|…{2}|·{5}|研究生姓名|学号\s*[:：]|签名\s*[:：]|目\s*录', text[:150]))


def _continuation(text, title):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # A running title often precedes a Roman page number on the second page.
    if len(lines) > 1 and _NUMBER.fullmatch(lines[1]) and len(lines[0]) < 95:
        lines = lines[2:]
    for _ in range(3):
        if not lines:
            break
        first = norm(lines[0])
        if (_NUMBER.fullmatch(first) or re.fullmatch(_LABEL, first)
                or (title and first == norm(title))
                or re.fullmatch(r'.{0,45}(?:学位论文|硕士论文|博士论文)', first)):
            lines.pop(0)
        else:
            break
    return '\n'.join(lines)


def chinese(pages, title='', offset=0):
    """Return only bounded Chinese spans. The page list is in original file order."""
    for i, raw in enumerate(pages):
        text = _clean(raw)
        # A thesis may print 摘要 twice, in the running header and after its title.
        for match in reversed(list(_START.finditer(text[:7800]))):
            parts = []
            for j in range(i, min(len(pages), i + 4)):
                part = text[match.end():] if j == i else _continuation(_clean(pages[j]), title)
                if not part.strip() or (j > i and _START.search(part[:150])):
                    break
                end = _END.search(part)
                stop = _BREAK.search(part)
                if stop and (not end or stop.start() < end.start()):
                    heading = norm(stop[0])
                    body = _body(parts + [part[:stop.start()]])
                    if (_valid(body) and body.endswith(('。','！','？'))
                            and re.fullmatch(r'(?:[01一][.、]?)?(?:引言|绪论|前言)|(?:英文)?[\[【]?abstract',heading,re.I)
                            and not _START.search(body) and not re.search(r'收稿|基金项目|通讯作者',body)):
                        result = dict(abstract=body,page=offset+i+1,ended=True,extraction='中文摘要至下一节（边界待核）')
                        if j > i and part[:stop.start()].strip():
                            result['pageEnd'] = offset+j+1
                        elif j > i+1:
                            result['pageEnd'] = offset+j
                        return result
                    break
                if end:
                    part = part[:end.start()]
                lines = part.strip().splitlines()
                if lines and _NUMBER.fullmatch(lines[-1].strip()):
                    lines.pop()
                parts.append('\n'.join(lines))
                if end:
                    body = _body(parts)
                    if _valid(body) and not _START.search(body):
                        result = dict(abstract=body, page=offset+i+1, ended=True, extraction='中文摘要至关键词')
                        if j > i:
                            result['pageEnd'] = offset+j+1
                        return result
                    break
                if sum(map(len, parts)) > 12000:
                    break
    return None


def _layout(page, number):
    blocks = [b for b in page.get_text('blocks') if len(b) >= 5 and norm(b[4])]
    # Some journals paint the labels separately from the full-width body.
    def label(b):
        return re.sub(r'[\s【】\[\]〔〕()〈〉:]', '', _clean(b[4]))
    for top in blocks:
        if not re.fullmatch(_LABEL, label(top)):
            continue
        bottom = min((b for b in blocks if re.fullmatch(_KEY, label(b)) and b[1] > top[1]+4
                      and abs(b[0]-top[0]) < 32), key=lambda b: b[1], default=None)
        if not bottom:
            continue
        lines = [b for b in blocks if b[0] >= top[2]-2 and top[1]-4 <= b[1] < bottom[1]-4
                 and b[3] <= bottom[1]+3]
        if not lines or min(b[1] for b in lines) > top[3]+4:
            continue
        body = _body(_clean(b[4]) for b in sorted(lines, key=lambda b: (b[1], b[0])))
        if _valid(body) and not _BREAK.search(body) and not _END.search(body):
            return dict(abstract=body, page=number, ended=True, extraction='中文摘要与关键词栏之间的正文')
    return None


def _acm(page, number):
    # Unlabelled ACM abstracts end just above the CCS classification block.
    blocks = [norm(b[4]) for b in page.get_text('blocks', sort=True) if norm(b[4])]
    for i, line in enumerate(blocks[:14]):
        if i < 2 or not re.match(r'CCS\s+Concepts\b', line, re.I):
            continue
        if not re.search(r'ACM Reference Format', ' '.join(blocks[i:i+6]), re.I):
            continue
        text = blocks[i-1]
        if (180 <= len(text) <= 3400 and text.endswith(('.', '!', '?'))
                and not re.search(r'@|copyright|^abstract\b|^1\.? introduction|permission to make', text, re.I)):
            return dict(abstract=text, page=number, ended=True, extraction='ACM 分类栏前的无标题摘要')
    return None


def pdf_abstract(doc, title='', thesis=False, hint=0):
    """Prefer a complete Chinese abstract, including in bilingual and multi-page files."""
    limit = min(len(doc), 14 if thesis or len(doc) > 38 else 3)
    if 0 < hint <= 14:
        limit = min(len(doc), max(limit, hint))
    from abstract_layout import english
    fallback = None
    for i in range(limit):
        page = doc[i]
        text = page.get_text()
        if _START.search(_clean(text[:7800])):
            found = _layout(page, i+1) or chinese([text], title, i)
            if found:
                return found
            if (thesis or len(doc) > 38) and i+1 < len(doc):
                pages = [text]+[doc[j].get_text() for j in range(i+1, min(i+4, len(doc)))]
                found = chinese(pages, title, i)
                if found:
                    return found
        if i < 2 and re.search('CCS Concepts', text, re.I) and not re.search(r'\babstract\b', text, re.I):
            found = _acm(page, i+1)
            if found:
                return found
        if not fallback and (i < 2 or i+1 == hint) and not thesis:
            fallback = english(doc, i+1)
        if (i == 0 and not thesis and hint <= 1 and not re.search('[一-鿿]', text)
                and re.search(r'\babstract\b', text, re.I)
                and not re.search('Latest updates|See discussions|Proceedings of the', text[:380], re.I)):
            break
    return fallback
