"""Join interrupted prose for translation without touching the display in between."""
import re

import fitz


_LEAD = re.compile(
    r'\b(?:(?:given|defined|expressed|described|represented|written|calculated|'
    r'computed|formulated|obtained|determined|modeled|modelled|denoted)\s+(?:as|by)|'
    r'(?:we|one)\s+(?:have|get|obtain|derive)|as follows|(?:is|are) equal to)\s*[:,]?$', re.I)
_TAIL = re.compile(r'^(?:[,;]\s*)?(?:where|in which|for which|with|such that|and where)\b', re.I)
_LABEL = re.compile(r'(?<!\S)\((?:[A-Z]\.)?\d{1,4}(?:\.\d+)*[a-z]?\)\s*$')
_CAPTION = re.compile(r'^(?:fig(?:ure)?\.?|table|algorithm|listing)\s*\w', re.I)


def _gap(first, second, middle):
    if 'segments' in first or 'segments' in second:
        return
    if (not _LEAD.search(first['text']) or not _TAIL.match(second['text'])
            or _CAPTION.match(first['text']) or first.get('center') or second.get('center')):
        return
    a, b = fitz.Rect(first['box']), fitz.Rect(second['box'])
    em = first['size']
    if (abs(second['size']-em) > em*.15 or abs(a.x0-b.x0) > em*1.8
            or not em*.72 < b.y0-a.y1 < em*8):
        return
    start, end = min(a.x0,b.x0), max(a.x1,b.x1)
    x0, x1 = start-em*.5, end+em*2
    if end < middle:
        x1 = min(x1,middle)
    if start > middle:
        x0 = max(x0,middle)
    return fitz.Rect(x0, a.y1, x1, b.y0)


def _number(gap, lines, em):
    labels = []
    equation = False
    for line in lines:
        r = line['box']
        if not (gap.y0 < (r.y0+r.y1)/2 < gap.y1 and gap.x0 < (r.x0+r.x1)/2 < gap.x1):
            continue
        text = line['text']
        if (not line['horizontal'] or r.x0 < gap.x0 or r.x1 > gap.x1
                or _CAPTION.match(text) or re.search(r'[a-zA-Z]{4,}\s+[a-zA-Z]{4,}',text)):
            return
        label = _LABEL.search(text)
        if label:
            if r.x1 < gap.x0 + gap.width*.58:
                return
            labels.append(label[0].strip())
            text = text[:label.start()]
        if re.search(r'[=<>≡∝≈≤≥∈∑∫]', text) or (line['math'] >= 2 and r.width > em):
            equation = True
    if equation and len(labels)==1:
        return labels[0]


def join_display(page, lines, blocks, combine):
    """Only pair adjacent, same-column prose with unambiguous equation context."""
    joined = []
    pictures = None
    for block in blocks:
        gap = _gap(joined[-1], block, page.rect.width/2) if joined else None
        if gap is not None:
            em = joined[-1]['size']
            number = _number(gap, lines, em)
            if number:
                if pictures is None:
                    pictures = [fitz.Rect(im['bbox']) for im in page.get_image_info()]
                    drawings = [fitz.Rect(d['rect']) for d in page.get_cdrawings() if 'rect' in d]
                # A fraction bar is normal. Avoid grid rules, plots, and pictures.
                obstructed = any(r.intersects(gap) for r in pictures) or any(
                    (r+(-.1,-.1,.1,.1)).intersects(gap)
                    and (r.height > em*.7 or r.width > gap.width*.55) for r in drawings)
                if not obstructed:
                    pair = combine([joined[-1],block], ['公式 '+number])
                    if pair:
                        joined[-1] = pair
                        continue
        joined.append(block)
    return joined
