"""Read English abstracts in page order, even if PDF text streams interleave."""
import re

from source_probe import norm

_LABEL = re.compile(r'^a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b[\s:|.‐‑—–-]*', re.I)
_END = re.compile(r'(?:^|(?<=[.!?。])\s+)(?:key\s*words?\b|index terms\b|CCS concepts\b|'
                  r'(?:[I1]\.?\s*)?introduction\b|ACM reference format\b|contents\b|'
                  r'OCIS codes\b|©|0?20\d\d the author\b|doi:|https?://doi\.org)', re.I)
_FOOT = re.compile(r'^(?:[*∗†‡]|manuscript received|received \d|permission to make|'
                   r'copyright|correspondence:|c⃝|authorized licensed|downloaded from|this (?:work|article) is '
                   r'(?:licensed|distributed)|published (?:by|online)|corresponding author|'
                   r'figure \d|fig\. \d|references\b|acknowledg|©|\d{4}[-–]\d{4})', re.I)
_BAD = re.compile(r'@[\w.-]+\.\w+|(?:^|\s)(?:\d+\.?\s+introduction\b|university of |all rights reserved|'
                  r'keywords?:|CCS concepts\b|manuscript received|permission to make|'
                  r'authorized licensed|corresponding author|arxiv:|copyright ©)|'
                  r'\.{4}|\ufffd|[\ue000-\uf8ff]', re.I)
_FINISH = re.compile(r'[.?!。！？][”’")\]]?$')


def _valid(text):
    return (60 <= len(text) <= 6000 and _FINISH.search(text) and not _BAD.search(text)
            and len(re.findall(r'\b[a-z]{2,}\b', text)) >= 6)


def _blocks(page):
    return sorted([(x, y, r, b, norm(t)) for x,y,r,b,t,*_ in page.get_text('blocks')
                   if t.strip() and r-x > 12
                   # Some PDFs contain a second, garbled text layer underneath the readable one.
                   and not (len(t) > 140 and not re.search('[a-z]{2,}',t)
                            and len(re.findall(r'[A-Z]',t)) > len(t)*.45)], key=lambda b: (round(b[1]/3), b[0]))


def _join(parts):
    return norm('\n'.join(parts))


def _column(blocks, anchor, y, width):
    """Keep sidebar material and adjacent columns out of a vertical run."""
    x = (anchor[0]+anchor[2])/2
    for b in blocks:
        if b[1] < y-3 or not b[0]-4 <= x <= b[2]+4 and abs(b[0]-anchor[0]) > 13:
            continue
        if anchor[2]-anchor[0] < width*.48 and b[2]-b[0] > width*.67:
            break
        yield b


def _run(blocks, anchor, y, width, start='', bottom=None):
    parts = [start] if start else []
    at = bottom
    for b in _column(blocks, anchor, y, width):
        text = b[4]
        if at is not None and at-3 <= b[1] <= at+96 and _END.match(text):
            return _join(parts), True
        if _FOOT.match(text) or _LABEL.match(text) or (at is not None and b[1]-at > 30):
            break
        if at is not None and b[1] < at-6:
            continue
        end = _END.search(text)
        if end:
            parts.append(text[:end.start()])
            return _join(parts), True
        if parts and _FINISH.search(parts[-1]) and (b[1]-at > 15 or abs(b[0]-anchor[0]) > 24):
            break
        parts.append(text)
        at = b[3]
    return _join(parts), False


def _labelled(doc, number, blocks, width):
    for top in blocks:
        label = _LABEL.match(top[4])
        if not label:
            # A single full-width PDF stream may contain affiliations, the entire
            # abstract and the start of the next section in the same block.
            inline = re.search(r'\sAbstract[:—–-]?\s+', top[4])
            if inline and top[2]-top[0] > width*.6:
                part = top[4][inline.end():]
                stop = _END.search(part)
                if stop and _valid(part[:stop.start()]):
                    return dict(abstract=part[:stop.start()], page=number, ended=True, extraction='英文摘要栏')
            continue
        start = top[4][label.end():]
        if top[4].startswith('abstract ') and start[:1].islower():
            continue
        end = _END.search(start)
        if end:
            start = start[:end.start()]
        anchor = top
        if not start:
            x = (top[0]+top[2])/2
            anchor = next((b for b in blocks if top[3]-3 <= b[1] <= top[3]+36
                           and b[0]-3 <= x <= b[2]+3 and b[2]-b[0] > width*.21), None)
            if not anchor:
                continue
        if end:
            body, stopped = start, True
        else:
            body, stopped = _run(blocks, anchor, top[3], width, start, top[3] if start else None)
        result = dict(page=number, ended=True, extraction='英文摘要栏')
        if not stopped and body and (not _FINISH.search(body) or (anchor[2] < width*.55 and
                any(b[0] > anchor[2]-3 and b[1] > top[1] and re.match(r'key\s*words\b|index terms\b',b[4],re.I) for b in blocks))):
            # A column or page switch is accepted only with an explicit terminator.
            continuation, span_width = blocks, width
            if anchor[2] < width*.55:
                candidates = [b for b in blocks if b[0] > anchor[2]-3 and abs(b[1]-top[1]) < 18 and len(b[4]) > 15]
            elif number < len(doc) and top[1] > doc[number-1].rect.height*.48:
                next_page = doc[number]
                continuation, span_width = _blocks(next_page), next_page.rect.width
                candidates = [b for b in continuation if b[0] < next_page.rect.width*.28 and b[1] < next_page.rect.height*.25
                              and b[3]-b[1] > 13 and len(b[4]) >= 42]
                result['pageEnd'] = number+1
            else:
                continue
            if not candidates:
                continue
            other = candidates[0]
            tail, stopped = _run(continuation, other, other[1], span_width)
            if not stopped or not tail:
                continue
            body = _join([body, tail])
            result['extraction'] = '英文摘要栏（跨页）' if 'pageEnd' in result else '英文摘要栏（跨栏）'
        if _valid(body) and (stopped or len(body) >= 120):
            if len(body)>3400 or not stopped:
                result['extraction'] += '（边界待核）'
            return dict(result, abstract=body)


def _unlabelled(blocks, number, width):
    # A long paragraph alone is insufficient. Require a transition from front matter
    # to an explicit section boundary or a known change of publication layout.
    if number != 1 or any(_LABEL.match(b[4]) for b in blocks):
        return None
    for i,b in enumerate(blocks):
        if _END.match(b[4]) and re.match(r'(?:[1I]\.?\s*)?introduction\b',b[4],re.I):
            break
        if (i < 2 or b[2]-b[0] < width*.50 or b[1] < 85 or len(b[4]) < 185
                or re.match('Citation |Terms of use|Publisher |Published |Version ',b[4],re.I)
                or not re.match(r'[A-Z]', b[4]) or _FOOT.match(b[4])):
            continue
        body = b[4]
        end = _END.search(body)
        after = [r for r in blocks[i+1:] if r[1] >= b[3]-4 and r[0] < b[2]-10 and r[2] > b[0]+10]
        if end:
            body = body[:end.start()]
        if not end and not _FINISH.search(body) and after:
            nxt = after[0]
            if (abs(nxt[0]-b[0]) < 10 and nxt[1]-b[3] < 15 and re.match('[a-z]',nxt[4])):
                body = _join([body, nxt[4]])
                after = after[1:]
        if not _valid(body) or len(body) < 185 or not after:
            continue
        below = min((q for q in after if q[1] < after[0][1]+7),key=lambda q:abs(q[0]-b[0]))[4]
        boundary = re.match(r'^(?:key\s*words?\b|(?:[1I]\.?\s*)?introduction\b)',below,re.I)
        front = ' '.join(q[4] for q in blocks if q[1] <= b[3])
        if not (boundary or (end and re.match(r'key\s*words|index terms|©',end[0].strip(),re.I)) or (re.search(r'arxiv:',front,re.I) and re.search(r'https?://',below))
                or (re.search(r'\bnature\b',front,re.I) and 'Received:' in front and 'Accepted:' in front
                    and len(after) > 1 and after[0][2]-after[0][0] < width*.49)):
            continue
        return dict(abstract=body,page=number,ended=True,extraction='版面定位的无标题摘要')


def english(doc, number):
    page = doc[number-1]
    blocks = _blocks(page)
    width = page.rect.width
    return _labelled(doc, number, blocks, width) or _unlabelled(blocks, number, width)


def _ocr_body(part):
    # OCR can read an ACM footer before the next column. Both the licensing text
    # and its closing DOI must be present. These spans always require review.
    cut = re.search(r'(?:\s+[•∗*†]|\s+cc\s+(?:\d+\s+){1,4}[a-z]{1,4}\s+NC\s+SA\b)',part,re.I)
    if cut:
        notice = part[cut.start():]
        if re.search(r'This work is licen[cs]ed|Permission to make digital',notice,re.I):
            closing = re.search(r'doi\.org/10\.\d{4,9}/\d+\.\d+(?:\s+|$)',notice,re.I)
            if closing and re.search(r'author|email addresses|NC SA\b',notice[:180],re.I):
                return norm(part[:cut.start()]+' '+notice[closing.end():])
            if re.match(r'\s+[*∗]The email addresses\b',notice,re.I) and _FINISH.search(part[:cut.start()]):
                return norm(part[:cut.start()])
            return ''
    if re.search(r'licen[cs]ed under|ISBN|corresponding author|email addresses|copyright held|'
                 r'\b(?:university|department|institute|faculty)\b.{0,65}\b(?:USA|Canada|Italy|China|Germany)\b',part,re.I):
        return ''
    return norm(part)


def ocr_abstract(text, number):
    """Only a delimited passage from a local OCR layer, always marked for review."""
    for marker in re.finditer(r'(?:^|\s)abstract\b[\s:|.‐‑—–-]*', text, re.I):
        part = text[marker.end():]
        end = _END.search(part)
        if end:
            body = _ocr_body(part[:end.start()])
            if _valid(body):
                return dict(abstract=body, page=number, ended=True, extraction='本地 OCR 摘要栏（待核）')
