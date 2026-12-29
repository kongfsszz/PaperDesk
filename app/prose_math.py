"""Protect short in-line expressions printed in ordinary body fonts."""
import re
import unicodedata

import fitz


# Keep the grammar deliberately narrow. Never absorb the next word in a
# sentence or guess the scope of a fraction, a matrix, or a broken equation.
_LETTER = r'A-Za-zΑ-Ωα-ω'
_SCRIPT = r'(?:[_^][+\-−]?[A-Za-z0-9]{1,6}|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻₀-₉]+)'
_VAR = rf'[{_LETTER}]{{1,3}}\d*(?:{_SCRIPT}){{0,2}}'
_NUM = r'(?:(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+\-−]?\d+)?)(?:%|[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?'
_ATOM = rf'(?:{_VAR}(?:\({_VAR}\))?|{_NUM}(?:{_VAR})?)'
_OP = r'[+\-−*/×÷·±]'
_EXPR = rf'[+\-−]?{_ATOM}(?:\s*{_OP}\s*{_ATOM}){{0,6}}'
_REL = r'(?:<=|>=|!=|[=<>≤≥≠≈])'
_EQUATION = re.compile(
    rf'(?<![\w.^])(?:{_EXPR}(?:\s*{_REL}\s*{_EXPR}){{1,4}}|[{_LETTER}]{_SCRIPT})(?!\w|[(_^]|\.\d)')
_SKIP = re.compile(
    r'^(?:fig(?:ure)?\.?\s*\d|table\s|algorithm\s|references\b|\[\d+\])'
    r'|(?:https?://|www\.|@|⟦|⟧|\[\s*M\s*\d+\s*\])'
    r'|\b(?:university|institute|laboratory|department of|college of|school of|member,?\s+IEEE)\b',
    re.I)


def _row(line):
    """Keep raw character offsets, including superscripts lost by NFKC."""
    text, glyphs = [], []
    previous = None
    for span in line['spans']:
        chars = span.get('chars')
        if not chars:
            if span['text'].strip():
                return '', []
            text.append(' ')
            glyphs.append(None)
            previous = None
            continue
        shifted = (span['size'] < .85 * line['size'] or
                   abs(span['origin'][1] - line['baseline']) > .22 * line['size'])
        if shifted and re.fullmatch('[A-Za-z0-9]+', span['text']) and previous:
            text.append('^' if span['origin'][1] < line['baseline'] else '_')
            glyphs.append(None)
        for c in chars:
            if previous and c['bbox'][0] - previous[2] > .108 * line['size'] and not shifted:
                text.append(' ')
                glyphs.append(None)
            previous = c['bbox']
            text.append(c['c'])
            glyphs.extend([(previous, shifted)] * len(c['c']))
    return ''.join(text), glyphs


def _expression(line, text, glyphs):
    rect = fitz.Rect()
    marks = []
    for item in glyphs:
        if item is None:
            continue
        box, shifted = item
        rect |= fitz.Rect(box)
        if shifted:
            marks.append(list(box))
    if rect.is_empty or rect.height > 2.1 * line['size'] or not line['box'].contains(rect):
        return
    if not marks:
        rect.y0 = max(rect.y0, line['baseline'] - .9 * line['size'])
    return dict(text=' '.join(text.split()), clip=list(rect), baseline=line['baseline'], marks=marks)


def plain_inline(lines):
    """Return a masked paragraph and the exact source clips for its expressions."""
    source = ' '.join(line['text'] for line in lines)
    if (_SKIP.search(source) or not re.search(r'[=<>≤≥≠≈_^]', source)
            or any(not line.get('horizontal', True) for line in lines)):
        return
    formulas, rows = [], []
    for line in lines:
        row, glyphs = _row(line)
        if not row:
            return
        matches = list(_EQUATION.finditer(row))
        chunks = []
        offset = 0
        for m in matches:
            # An unresolved operator means part of a longer expression
            # would be sent to the translator. Leave it to the caller.
            if (re.search(_OP + r'\s*$', row[:m.start()]) or
                    re.match(r'\s*' + _OP, row[m.end():])):
                return
            expression = _expression(line, m[0], glyphs[m.start():m.end()])
            if not expression or len(formulas) >= 64:
                return
            formulas.append(expression)
            chunks.extend([row[offset:m.start()], ' [M%d] ' % len(formulas)])
            offset = m.end()
        chunks.append(row[offset:])
        masked = ''.join(chunks)
        if (re.search(r'[=<>≤≥≠≈∫∏∑√∂∇∮\ufffd\ue000-\uf8ff]', masked) or
                (matches and not re.search('[a-z]{2,}', masked))):
            return
        rows.append(masked)
    if not formulas:
        return
    template = re.sub(r'(?<=[A-Za-z])-\s*\n(?=[a-z])', '', '\n'.join(rows))
    template = ' '.join(unicodedata.normalize('NFKC', template).replace('\u00ad', '').split())
    if len(re.findall(r'[A-Za-z]{2,}', template)) < 5:
        return
    return dict(template=template, inline=formulas)
