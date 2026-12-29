"""Conservative, text-only replacements in converted PDF coordinates."""
from collections import Counter
from hashlib import sha256
import re
import unicodedata

import fitz
from providers import Problem
from display_context import join_display
from layout_flow import combine, separate, tall_paragraphs
from prose_math import plain_inline

MAX_PAGES = 1600
MAX_TEXT = 4_000_000
_MATH = re.compile(r'^(?:CMMI|CMEX|CMSY|MSAM|MSBM)|math|symbol|dingbat|STIX.*(?:sym|integral)', re.I)
_LINK = re.compile(r'(?:https?://|www\.|\S+@\S+|doi\s*[:.]|10\.\d{4,9}/|©|⃝|ISBN|ISSN|OCIS codes|authorized licensed use)', re.I)
_HEADING = re.compile(r'^(?:(?:\d+(?:\.\d+)*|[IVX]+|[A-H])[.)]?\s+)?(?:abstract|introduction|related work|background|problem formulation|methodology|methods?|results?(?: and (?:discussion|conclusions?))?|discussion|conclusions?|experiments?|evaluation|references|acknowledg[e]?ments?|future work|appendix|summary|simulation results|numerical results|system model|proposed (?:method|scheme|algorithm))\s*[:.]?$', re.I)
_REFS = re.compile(r'^(?:[IVX\d]+\.?\s+)?(?:references|bibliography|literature cited)\s*$', re.I)
_CAPTION = re.compile(r'^(?:fig(?:ure)?\.?|table)\s*(?:\d+|[IVX]+)\b',re.I)


_NUMBERED = re.compile(r'^(?:[IVX]{1,7}\.|[A-H]\.|[1-9]\d?(?:\.\d+)*\.?)\s+[A-Z][^:;=!?]{3,100}$')
_MARK = re.compile(r'\[\s*M\s*(\d+)\s*\]',re.I)
_FORMULA = re.compile(r'⟦([^⟦⟧]+)⟧')


def _heading(text):
    return bool(_HEADING.fullmatch(text) or (
        _NUMBERED.fullmatch(text) and len(re.findall('[A-Za-z]{2,}',text))>=2
        and (text.isupper() or re.match(r'^[A-H]\.', text) and
             not re.search(r'\b(is with|university|department|fellow|IEEE|member)\b',text,re.I))))


def _spaced(span):
    # In tightly justified columns, spaces can be narrower than MuPDF's default threshold.
    chars=span.get('chars')
    if not chars:
        return span['text']
    out=[]
    for i,c in enumerate(chars):
        if i and c['bbox'][0]-chars[i-1]['bbox'][2] > .108*span['size']:
            out.append(' ')
        out.append(c['c'])
    return ''.join(out)


def _inline(lines,min_words=5):
    # Keep the original glyphs of each inline expression as one indivisible item.
    # CMR digits/braces share the baseline with CMMI variables in TeX PDFs.
    formulae=[]
    rows=[]
    for line in lines:
        spans=list(line['spans'])
        tokens=list(line['tokens'])
        # Some embedded math fonts encode a product sign as a control glyph
        # which Python otherwise considers whitespace.
        for n,s in enumerate(spans):
            if s['font'].upper().startswith('CMEX') and re.fullmatch(r'[\x00-\x1f]',s['text']):
                spans[n]=dict(s,text='…')
                tokens[n]='…'
        chunks=[]
        i=0
        def math(s):
            return _MATH.search(s['font']) or re.match(r'^CM(?:R|BX|TI)\d',s['font'],re.I)
        while i<len(spans):
            if not math(spans[i]) or not spans[i]['text'].strip():
                chunks.append(_spaced(spans[i]))
                i+=1
                continue
            j=i+1
            while j<len(spans) and (math(spans[j]) or not spans[j]['text'].strip()):
                j+=1
            while not spans[j-1]['text'].strip():
                j-=1
            if not any(_MATH.search(s['font']) or re.match(r'^CMBX\d',s['font']) for s in spans[i:j]):
                chunks.extend(_spaced(s) for s in spans[i:j])
                i=j
                continue
            expr=_norm(''.join(tokens[i:j]))
            expr=re.sub(r'[\x00-\x1f]','…',expr)
            if not expr or '⟦' in expr or '⟧' in expr or len(formulae)>=64:
                return
            boxes=[fitz.Rect(c['bbox']) for s in spans[i:j] for c in s['chars']
                   if c['c'].strip() or s['text']=='…']
            if not boxes:
                return
            rect=boxes[0]
            for r in boxes[1:]:
                rect|=r
            if rect.is_empty or rect.height>line['size']*2.1:
                return
            # Font ascent boxes are taller than the ink and may reach the
            # previous line. Never copy parts of a neighboring line.
            if any(s['font'].upper().startswith('CMEX') for s in spans[i:j]):
                rect.y0=max(rect.y0,line['baseline']-.995*line['size'])
            elif all(abs(s['origin'][1]-line['baseline'])<line['size']*.31 for s in spans[i:j]):
                rect.y0=max(rect.y0,line['baseline']-.84*line['size'])
            # Detached subscripts and numerators may miss the central redaction
            # band of the surrounding line. Use their own small interior boxes.
            marks=[s['bbox'] for s in spans[i:j] if s['text'].strip() and
                   (s['size']<line['size']*.85 or abs(s['origin'][1]-line['baseline'])>line['size']*.22)]
            formulae.append(dict(text=expr,clip=list(rect),baseline=line['baseline'],marks=marks))
            chunks.append(' [M%d] '%len(formulae))
            i=j
        rows.append(''.join(chunks))
    masked=_norm(re.sub(r'(?<=[A-Za-z])-\s*\n(?=[a-z])','', '\n'.join(rows)))
    prose=_MARK.sub(' ',masked)
    if (not formulae or len(_MARK.findall(masked))!=len(formulae) or
            len(re.findall('[a-zA-Z]{2,}',prose))<min_words or
            re.search(r'[\ufffd\ue000-\uf8ff∫∏∑√∂∇∮=⟦⟧]',prose)):
        return
    return dict(inline=formulae,template=masked)


def translate_inline(block,translate):
    """Never ask the model to regenerate an equation. Require all its anchors."""
    src=block['template']
    formulas=block['inline']
    def restore(match):
        return '⟦'+formulas[int(match[1])-1]['text']+'⟧'
    def attempt(text):
        answer=translate(text).translate(str.maketrans('［］','[]'))
        if ('⟦' not in answer and '⟧' not in answer and
                Counter(_MARK.findall(answer))==Counter(_MARK.findall(text))):
            value=_MARK.sub(restore,answer)
            if 'segments' not in block:
                return value
            regions=separate(block,value)
            if regions and all(re.search(r'[\u3400-\u9fff]',_FORMULA.sub('',s)) for s in regions):
                return value
    result=attempt(src)
    if result:
        return result
    if 'segments' in block:
        # An intact full-paragraph pass is preferred. If an equation boundary
        # was lost, retry complete adjoining clauses before splitting any words.
        pieces=[]
        fixed=iter(item for item in formulas if item.get('fixed'))
        for n,part in enumerate(block['segments']):
            if n:
                pieces.append('⟦'+next(fixed)['text']+'⟧')
            pieces.append(translate_inline(part,translate) if 'inline' in part else translate(part['text']))
        return ''.join(pieces)
    # Retry only when the model omitted or duplicated a marker. Keep formula-only
    # runs local, translating the intervening words without touching the symbols.
    segments=[]
    start=0
    for m in _MARK.finditer(src):
        segments.extend([src[start:m.start()],m.group()])
        start=m.end()
    segments.append(src[start:])
    pieces=[]
    for n,part in enumerate(segments):
        if n%2:
            pieces.append(_MARK.sub(restore,part))
        elif re.search(r'[a-zA-Z]{2,}',part):
            pieces.append(translate(part.strip()).strip())
        else:
            pieces.append(part.strip())
    return ''.join(pieces)


def _norm(text):
    return ' '.join(unicodedata.normalize('NFKC',text).replace('\u00ad','').split())


def _line(line, group):
    spans = [s for s in line['spans'] if s['text'].strip()]
    if not spans:
        return None
    dominant = max(spans,key=lambda s:len(s['text'].strip()))
    # Keep lowered math indices distinct. The text layer often reports d_i as "di".
    tokens=[]
    indices=[]
    previous=None
    for s in line['spans']:
        token=s['text']
        if (previous and _MATH.search(previous['font']) and s['size']<previous['size']*.88
                and re.fullmatch(r'[a-zA-Z0-9]{1,8}',token)):
            token=('_' if s['origin'][1]>previous['origin'][1] else '^')+token
            indices.append(previous['text'].strip()[-1:]+token)
        tokens.append(token)
        previous=s
    text = _norm(''.join(tokens))
    size = dominant['size']
    bold = bool(dominant['flags'] & 16 or re.search('bold|medi|demi',dominant['font'],re.I))
    math_chars = sum(len(s['text']) for s in spans if _MATH.search(s['font']))
    box=fitz.Rect(line['bbox'])
    # A caption can introduce a full expression whose continuation occupies another
    # line. Only translate the prefix up to the first math span, keeping its coordinates.
    if _CAPTION.match(text) and '=' in text and math_chars:
        first=next(i for i,s in enumerate(line['spans']) if _MATH.search(s['font']))
        prefix=_norm(''.join(tokens[:first]))
        if len(prefix)>22:
            box.x1=line['spans'][first]['bbox'][0]-.5
            text=prefix
            math_chars=0
    return dict(box=box,text=text,size=size,group=group,bold=bold,indices=indices,
                color=dominant['color'],horizontal=line['dir'][0]>.999 and line['wmode']==0,
                math=math_chars,baseline=dominant['origin'][1],spans=line['spans'],tokens=tokens)


def _rules(page):
    """Find grid boundaries, including rules expressed as thin filled rectangles."""
    vertical, horizontal = [], []
    def add(x0,y0,x1,y1):
        x0,x1=sorted((x0,x1))
        y0,y1=sorted((y0,y1))
        if x1-x0<=2 and y1-y0>5:
            vertical.append((x0,y0,y1))
        if y1-y0<=2 and x1-x0>25:
            horizontal.append((y0,x0,x1))
    for d in page.get_cdrawings():
        for item in d['items']:
            if item[0]=='l':
                add(*item[1],*item[2])
            elif item[0]=='re':
                x,y,r,b=item[1]
                if r-x<3 or b-y<3:
                    add(x,y,r,b)
                else:
                    add(x,y,r,y);add(x,b,r,b);add(x,y,x,b);add(r,y,r,b)
    return vertical,horizontal


def _grid(line,rules):
    rect=line['box']
    cx=(rect.x0+rect.x1)/2
    cy=(rect.y0+rect.y1)/2
    vertical,horizontal=rules
    # Two vertical edges in the same row protect ruled tables and boxed algorithms.
    edges = [x for x,top,bottom in vertical if top-1 <= cy <= bottom+1]
    if any(x<=cx for x in edges) and any(x>cx for x in edges):
        return True
    ys=[y for y,l,r in horizontal if l-1<=cx<=r+1 and abs(y-cy)<line['size']*2.4]
    return any(y<cy for y in ys) and any(y>=cy for y in ys)


def _join(lines):
    return _norm(re.sub(r'(?<=[A-Za-z])-\n(?=[a-z])','', '\n'.join(l['text'] for l in lines)))


def _compatible(prev,line,first,body):
    a,b=prev['box'],line['box']
    fs=prev['size']
    dy=line['baseline']-prev['baseline']
    if dy<fs*.61 or dy>fs*1.74 or abs(fs-line['size'])>fs*.2:
        return False
    if (min(a.x1,b.x1)<=max(a.x0,b.x0) or _HEADING.fullmatch(line['text'])
            or _HEADING.fullmatch(prev['text'])):
        return False
    if prev['group']==line['group']:
        return True
    centered=abs((a.x0+a.x1)-(b.x0+b.x1))<fs*2
    if (fs>=body*1.22 or _CAPTION.match(first['text'])) and centered:
        return True
    return (abs(a.x0-b.x0)<1.6*fs and dy<1.46*fs and prev['bold']==line['bold']
            and not re.search(r'[.!?:。]\s*$',prev['text']))


def _candidate(lines,body,enhance=False,paragraphs=False):
    text=_join(lines)
    first=lines[0]
    fs=first['size']
    heading=_heading(text) if enhance else bool(_HEADING.fullmatch(text))
    if enhance and (re.search(r'^(?:Received\s*\d+|Manuscript received)',text,re.I) or
                    re.search(r'\b(?:Fellow|Member)\s*,?\s+IEEE\b',text,re.I) or
                    heading and re.match(r'^[A-H]\.',text) and fs<body*.88):
        return
    if not text or len(text)>12000 or _LINK.search(text):
        return
    latin=len(re.findall('[a-zA-Z]',text))
    if latin<4 or 6*len(re.findall(r'[\u3400-\u9fff]',text))>latin:
        return
    math=sum(l['math'] for l in lines)
    protected=_inline(lines) if enhance and math and not _CAPTION.match(text) else None
    if paragraphs and not math and not _CAPTION.match(text):
        protected=plain_inline(lines)
    if not protected and (re.search(r'[\ufffd\ue000-\uf8ff∫∏∑√∂∇∮]',text)
                          or text.count('=')>1 or math>max(1,latin*.10)):
        return
    words=re.findall(r'[A-Za-z]{2,}',text)
    caption=bool(_CAPTION.match(text))
    # Leave affiliations, bylines, plot labels, running heads, code and lists of values in place.
    if not heading and not caption:
        if len(words)<3 or not re.search(r'[a-z]{2}',text):
            return
        if text.startswith(('[', 'arXiv:', 'Vol.', 'Algorithm ')) or (not protected and text.count('|')>1):
            return
        if text.startswith('(') and not (enhance and len(words)>=10 and re.match(r'^\(e\.g\.',text,re.I)):
            return
        if len(text)<310 and re.search(r'\b(?:university|institute|school of|college of|department of|laboratory|fellow,?\s+IEEE|senior member|IEEE transactions on)\b',text,re.I):
            return
        if len(text)<210 and text.count(',')>=2 and not re.search(r'\b(?:the|of|for|with|from|is|in|to|are|this)\b',text,re.I):
            return
        if len(lines)==1 and len(words)<6 and not (protected or first['bold'] or fs>body*1.12):
            return
        if not protected and len(text)<125 and re.search(r'[=≠∈≥≤±→]',text):
            return
    rect=fitz.Rect(first['box'])
    for l in lines[1:]:
        rect|=l['box']
    if rect.width<fs*3 or rect.height<fs*.65:
        return
    centered=(len(lines)>1 and max(abs(l['box'].x0+l['box'].x1-rect.x0-rect.x1) for l in lines)<fs*1.4
              and (caption or fs>body*1.18 or first['bold']))
    return dict(text=text,box=list(rect),lines=[list(l['box']) for l in lines],
                bands=[list(r) for l in lines for r in l.get('pieces',[l['box']])],
                indices=sorted(set(i for l in lines for i in l['indices'] if i in text)),
                size=fs,bold=heading or first['bold'],color=first['color'],center=centered or caption,
                **(protected or {}))


def _lines(page):
    flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES
    raw=page.get_text('rawdict',flags=flags)
    for i,b in enumerate(raw['blocks']):
        for line in b.get('lines',[]):
            for s in line['spans']:
                s['text']=''.join(c['c'] for c in s['chars'])
            l=_line(line,i)
            if l and l['text']:
                yield l


def _stitch(lines,body,center):
    """Join fragments of a justified line, including separately extracted indices."""
    merged=[]
    for line in lines:
        if merged and line['horizontal'] and merged[-1]['horizontal']:
            prev=merged[-1]
            a,b=prev['box'],line['box']
            gap=b.x0-a.x1
            math=prev['math'] or line['math']
            same=prev['group']==line['group']
            small=math and min(prev['size'],line['size'])<body*.82
            fraction=(prev['math'] and line['math'] and a.x0<b.x0<a.x1<b.x1
                      and abs(prev['baseline']-line['baseline'])<body*.16)
            numerator=(same and small and prev['text'].endswith('=') and
                       line['baseline']<prev['baseline']-body*.25)
            near=(-1.2 if small else -.85)*body<=gap<=(2.15*body if same and math else 1.55*body if same else .48*body)
            if (min(prev['size'],line['size'])>=body*.45
                    and (near or fraction or numerator and 0<=gap<body*6)
                    and abs(prev['baseline']-line['baseline'])<body*(.61 if small else .42 if math else .13)
                    and (same or math) and not a.x1<center<b.x0
                    and not _CAPTION.match(prev['text'])):
                base=prev if prev['size']>=line['size'] else line
                sep=' ' if gap>body*.1 else ''
                spans=prev['spans']+line['spans']
                tokens=prev['tokens']+line['tokens']
                if sep:
                    spans=prev['spans']+[dict(line['spans'][0],text=' ',chars=[])]+line['spans']
                    tokens=prev['tokens']+[' ']+line['tokens']
                pieces=prev.get('pieces',[a])+line.get('pieces',[b])
                merged[-1]=dict(base,box=a|b,group=line['group'],spans=spans,tokens=tokens,pieces=pieces,
                                text=prev['text']+sep+line['text'],indices=prev['indices']+line['indices'],
                                math=prev['math']+line['math'])
                continue
        merged.append(line)
    return merged


def _convert(page,all_lines,enhance=False,paragraphs=False):
    source_lines=all_lines
    if not all_lines or page.rotation or len(all_lines)>4000:
        return [],len(all_lines)
    hist=Counter()
    for l in all_lines:
        hist[round(l['size'],1)]+=len(l['text'])
    body=hist.most_common(1)[0][0]
    if enhance:
        # A dropped initial occupies the first two lines of prose. It belongs to
        # the paragraph, even when the extractor put it in a separate text block.
        merged=[]
        stitched=_stitch(all_lines,body,page.rect.width/2)
        # The denominator may itself have been emitted in several pieces.
        for line in _stitch(stitched,body,page.rect.width/2):
            if merged:
                cap=merged[-1]
                if (cap['size']>body*2 and re.fullmatch('[A-Z]',cap['text']) and
                    re.match(r'^[A-Z]+\s',line['text']) and cap['horizontal'] and
                    0<=line['box'].x0-cap['box'].x1<body and
                    abs(cap['box'].y0-line['box'].y0)<body*.6):
                    merged.pop()
                    line=dict(line,text=cap['text']+line['text'],box=cap['box']|line['box'],
                              initial=[list(cap['box']),list(line['box'])])
            merged.append(line)
        all_lines=merged
    pictures=[fitz.Rect(im['bbox']) for im in page.get_image_info()]
    rules=_rules(page)
    candidates=[]
    groups=[]
    retained=0
    references=False
    def finish():
        nonlocal retained
        if not groups:
            return
        block=_candidate(groups,body,enhance,paragraphs)
        if block:
            if groups[0].get('initial'):
                block['bands'][:1]=groups[0]['initial']
            box=fitz.Rect(block['box'])
            # A replacement may only occupy its own text column. Never spread across
            # unrelated lines, formulas, adjacent columns or floating figures.
            ids={id(l) for l in groups}
            if enhance:
                # Bounding boxes of a neighboring superscript can intrude into
                # the paragraph even though its baseline is outside. Trim only
                # the available whitespace, never the neighboring expression.
                for other in all_lines:
                    r=other['box']
                    if id(other) in ids or not _intrudes(box,r):
                        continue
                    if r.y0<box.y0 and r.y1<groups[0]['baseline']-body*.28:
                        box.y0=r.y1
                    elif r.y1>box.y1 and r.y0>groups[-1]['baseline']+body*.08:
                        box.y1=r.y0
                block['box']=list(box)
            if (not any(box.intersects(im) for im in pictures) and
                not any(id(l) not in ids and _intrudes(box,l['box']) for l in all_lines)):
                if (abs((box.x0+box.x1)/2-page.rect.width/2)<body and block['bold']
                    or enhance and _heading(block['text']) and block['text'].isupper()):
                    block['center']=True
                candidates.append(block)
            else:
                retained+=1
        else:
            retained+=1
        groups.clear()
    for line in all_lines:
        text=line['text']
        box=line['box']
        fs=line['size']
        if _REFS.fullmatch(text):
            finish()
            references=True
        if (references or not line['horizontal'] or not 4<=fs<=48 or not page.rect.contains(box)
            or enhance and page.number>0 and box.y1<page.rect.height*.065 and fs<body*.93
            or box.y0<page.rect.height*.027 or box.y1>page.rect.height*.968
            or _LINK.search(text) or _grid(line,rules)
            or any(box.intersects(picture) for picture in pictures)
            or (line['math'] and len(text)<35 and not (enhance and re.search('[a-z]{3}',text)))
            or re.match(r'^(?:\[\d+\]|\d{1,3}\.)?[\s\d.,()+−*/<>=≥≤\-]+$',text)):
            finish()
            retained+=1
            continue
        continuation=(enhance and groups and line['math'] and line['box'].height>fs*1.6
                      and abs(groups[-1]['box'].x0-box.x0)<body*.2 and box.width>body*12
                      and .95*fs<line['baseline']-groups[-1]['baseline']<1.4*fs)
        # A short final word can sit left of the indented first line and have
        # no horizontal overlap with it, just before a displayed equation.
        if paragraphs and groups and re.fullmatch(r'(?:as|by|below|follows)[:.]?',text):
            prev=groups[-1]
            continuation=(prev['group']==line['group'] and prev['box'].width>fs*8 and
                          abs(prev['box'].x0-box.x0)<fs*1.7 and abs(prev['size']-fs)<fs*.15
                          and .8*fs<line['baseline']-prev['baseline']<1.6*fs)
        if groups and (not continuation and not _compatible(groups[-1],line,groups[0],body) or len(groups)>=50 or
                       enhance and ((_heading(text) and line['size']>=body*.9) or
                                    (_heading(groups[-1]['text']) and groups[-1]['size']>=body*.9))):
            finish()
        groups.append(line)
    finish()
    if paragraphs:
        stop=next((i for i,l in enumerate(source_lines) if _REFS.fullmatch(l['text'])),len(source_lines))
        prose=source_lines[:stop]
        candidates=tall_paragraphs(page,prose,candidates,_overhangs(page),_inline,_line,
                                   lambda l:_grid(l,rules))
        candidates=join_display(page,prose,candidates,combine)
    return candidates,retained


def _intrudes(a,b):
    overlap=a&b
    return (not overlap.is_empty and overlap.width>1 and
            overlap.height>min(3.0,b.height*.30))


def prepare(content):
    """Return translatable groups after the entire source has been converted."""
    pages=[]
    previous={'groups':[],'parts':[]}
    prior={'groups':[],'parts':[],'inline':{}}
    references=False
    count=retained=length=old_length=0
    with fitz.open(stream=content,filetype='pdf') as pdf:
        if not pdf.is_pdf or pdf.needs_pass or len(pdf)>MAX_PAGES:
            raise Problem('请使用未加密、页数不超过 1600 页的 PDF。')
        title=(pdf.metadata or {}).get('title') or ''
        for page in pdf:
            # Never apply an existing pending redaction belonging to the user.
            if any(page.annots(types=[fitz.PDF_ANNOT_REDACT])):
                raise Problem('原件含有待应用的删改标记，请先另存副本处理。')
            lines=list(_lines(page))
            old,_=_convert(page,lines)
            previous['groups'].append(len(old))
            previous['parts'].extend(b['text'] for b in old)
            old_length+=sum(len(b['text']) for b in old)
            if old_length>MAX_TEXT or len(previous['parts'])>30000:
                raise Problem('转换文字过多，请分卷翻译。')
            if references and any(re.fullmatch(r'(?:appendix|supplementary material)(?:\s+[A-Z0-9])?',l['text'],re.I)
                                  for l in lines[:8]):
                references=False
            if references:
                blocks,kept=[],len(lines)
                prior_blocks=[]
            else:
                prior_blocks,_=_convert(page,lines,True)
                blocks,kept=_convert(page,lines,True,True)
                references=any(_REFS.fullmatch(l['text']) for l in lines)
            prior['groups'].append(len(prior_blocks))
            for b in prior_blocks:
                if 'inline' in b:
                    prior['inline'][len(prior['parts'])]=dict(template=b['template'],
                        inline=[{'text':item['text']} for item in b['inline']])
                prior['parts'].append(b['text'])
            retained+=kept
            for block in blocks:
                block['id']=count
                count+=1
                length+=len(block['text'])
            if length>MAX_TEXT or count>30000:
                raise Problem('转换文字过多，请分卷翻译。')
            pages.append(dict(page=page.number+1,ocr=False,blocks=blocks))
    if not count:
        raise Problem('未找到能安全替换的英文正文。扫描件或轮廓文字请先做 OCR，或使用文字对照。')
    return dict(title=title[:500],pages=pages,retained=retained,source=sha256(content).hexdigest(),
                previous=previous,prior_layout=prior)


def _wrap(text, widths, limit):
    """Break at CJK boundaries but keep Latin words and short numeric tokens together."""
    start=0
    while start<len(text):
        end=start
        line=0
        while end<len(text) and line+widths[end]<=limit:
            line+=widths[end]
            end+=1
        if end==start:
            return
        if end<len(text):
            if text[end].isascii() and text[end].isalnum():
                word=end
                while word>start and text[word-1].isascii() and (text[word-1].isalnum() or text[word-1] in '._-/'):
                    word-=1
                if word>start and end-word<24:
                    end=word
            while end>start+1 and (text[end] in '，。！？、：；》】」）,.!?:;%)]”' or text[end-1] in '“「《【（(['):
                end-=1
        if text[start:end].strip():
            yield start,end
        start=end
        while start<len(text) and text[start].isspace():
            start+=1


_TERMS={'problem formulation':'问题描述','methodology':'研究方法','introduction':'引言',
        'related work':'相关工作','results and conclusion':'结果与结论','conclusion':'结论',
        'conclusions':'结论','discussion':'讨论','results':'结果','abstract':'摘要'}


def _safe_text(source, result):
    # Textual comparisons and indexed variables are easy for small models to lose.
    # Reject the entire replacement on a mismatch. Do not invent missing values.
    def literals(s):
        s=unicodedata.normalize('NFKC',s).replace('−','-').replace('<=','≤').replace('>=','≥')
        return Counter(re.sub(r'\s+','',x) for x in re.findall(
            r'(?<![a-zA-Z])[a-zA-Z][_^][a-zA-Z0-9]+|[<>≤≥≈=]\s*[-+]?\d+(?:\.\d+)?%?|\d+(?:\.\d+)?%|\d+\.\d+|(?<![a-zA-Z])[a-zA-Z]\s*[+-]\s*\d+(?![a-zA-Z0-9])',s))
    return literals(source)==literals(result)


def _symbol(i):
    return chr(0xe000+i)


def _formula_size(block,item):
    return fitz.Rect(item['clip']).width/block['size']+.18


def _fit(block, result, font):
    box=fitz.Rect(block['box'])
    source=block['text']
    text=_TERMS.get(source.lower(),' '.join(unicodedata.normalize('NFC',result).split()))
    text=re.sub(r'(?<=[\u3400-\u9fff]),\s*(?=[\u3400-\u9fff])','，',text)
    if 'inline' in block:
        items=block['inline']
        if (Counter(m[1] for m in _FORMULA.finditer(text))!=Counter(i['text'] for i in items)
                or re.search(r'[\ue000-\uf8ff]',text)):
            return None
        tokens={}
        for i,item in enumerate(items):
            tokens.setdefault(item['text'],[]).append(_symbol(i))
        text=_FORMULA.sub(lambda m:tokens[m[1]].pop(),text)
        if re.search('[⟦⟧]',text):
            return None
        text=re.sub(r' *([\ue000-\ue03f]) *',r'\1',text)
        source=_MARK.sub(' ',block['template'])
    if not _safe_text(source,text):
        return None
    if not text or not re.search(r'[\u3400-\u9fff]',text):
        return None
    if len(text)>max(100,len(block['text'])*2):
        return None
    widths=list(font.char_lengths(text,fontsize=1))
    for n,c in enumerate(text):
        if 'inline' in block and 0xe000<=ord(c)<0xe040:
            widths[n]=_formula_size(block,block['inline'][ord(c)-0xe000])
    width=box.width-.8
    height=box.height
    base=block['size']
    # A Chinese glyph's ink occupies approximately one em. Work from measured
    # advances and size the whole paragraph *before* changing the source page.
    for pct in range(108 if len(block['lines'])>1 else 100,73,-2):
        size=base*pct/100
        if size<min(6.4,base):
            break
        spans=list(_wrap(text,widths,width/size))
        if not spans or spans[-1][1]!=len(text):
            continue
        if any(sum(widths[a:b])*size>width+.01 for a,b in spans):
            continue
        n=len(spans)
        if 'inline' in block:
            # TeX limits and stacked fractions need more headroom than regular
            # text. Keep them clear of the previous and following baselines.
            top=[];bottom=[]
            for a,b in spans:
                above,below=.86,.17
                for ch in text[a:b]:
                    if 0xe000<=ord(ch)<0xe040:
                        item=block['inline'][ord(ch)-0xe000]
                        above=max(above,(item['baseline']-item['clip'][1])/base)
                        below=max(below,(item['clip'][3]-item['baseline'])/base)
                top.append(above*size);bottom.append(below*size)
            steps=[max(1.21*size,bottom[i]+top[i+1]+size*.07) for i in range(n-1)]
            free=height-top[0]-sum(steps)-bottom[-1]
            if free<0:
                continue
            pad=min(.13*base,free/2)
            extra=min(.35*size,(free-2*pad)/max(1,n-1))
            y=box.y0+top[0]+(free/2 if n==1 else pad)
            result=[]
            for i,(a,b) in enumerate(spans):
                result.append(((box.x0+.35,y),text[a:b].rstrip()))
                if i<n-1:
                    y+=steps[i]+extra
            return size,result
        if (n-1)*size*1.19+size>height+.42:
            continue
        step=min(1.56*size,(height-size)/max(1,n-1))
        if n==1:
            step=0
        space=max(0,height-size-(n-1)*step)
        y=box.y0+size*.854+(space/2 if n==1 or block['center'] else 0)
        result=[]
        for a,b in spans:
            line=text[a:b].rstrip()
            x=box.x0+.35
            if block['center']:
                x=box.x0+(box.width-size*sum(widths[a:b]))/2
            result.append(((x,y),line))
            y+=step
        return size,result


def _write_line(writer, origin, text, font, size, indices):
    if not indices:
        writer.append(origin,text,font=font,fontsize=size)
        return
    x,y=origin
    pattern='|'.join(map(re.escape,sorted(indices,key=len,reverse=True)))
    start=0
    for match in re.finditer(pattern,text):
        main=text[start:match.start()+1]
        token=match.group()
        writer.append((x,y),main,font=font,fontsize=size)
        x+=font.text_length(main,fontsize=size)
        writer.append((x,y+size*(.14 if token[1]=='_' else -.36)),token[2:],font=font,fontsize=size*.7)
        x+=font.text_length(token[2:],fontsize=size*.7)+size*.11
        start=match.end()
    if text[start:]:
        writer.append((x,y),text[start:],font=font,fontsize=size)


def _write_mixed(writer,point,text,font,size,block,placements):
    x,y=point
    for run in re.split(r'([\ue000-\ue03f])',text):
        if not run:
            continue
        if ord(run[0])<0xe000 or ord(run[0])>=0xe040:
            writer.append((x,y),run,font=font,fontsize=size)
            x+=font.text_length(run,fontsize=size)
            continue
        item=block['inline'][ord(run)-0xe000]
        clip=fitz.Rect(item['clip'])
        factor=size/block['size']
        left=x+size*.09
        top=y-(item['baseline']-clip.y0)*factor
        dest=fitz.Rect(left,top,left+clip.width*factor,top+clip.height*factor)
        placements.append((dest,clip))
        x+=_formula_size(block,item)*size


def _overhangs(page):
    # CMEX reports the top of radicals and matrix delimiters as the baseline.
    # Their extraction boxes can sit a line above their actual ink.
    return [fitz.Rect(s['bbox']) for b in page.get_text('dict',
            flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']
            for line in b.get('lines',[]) for s in line['spans']
            if s['font'].upper().startswith('CMEX') and s['text'] in ('\n','\x10','\x12')]


def _rewrite(page, jobs, font, original, overhangs):
    # Use only the central band of each source line. Adjacent glyphs' ascenders
    # and descenders often have overlapping font boxes even when ink is separate.
    items=[item for block,_,_ in jobs for item in block.get('inline',[])]
    # Move fraction rules with the expression, never erase unrelated line art.
    # This pass only covers thin strokes entirely inside a protected formula.
    rules=[]
    for d in page.get_cdrawings() if items else ():
        if 'rect' not in d:
            continue
        r=fitz.Rect(d['rect'])
        if r.width>1 and r.height<.7 and any(
                (fitz.Rect(f['clip'])+(-1.5,0,1.5,0)).contains(r.tl)
                and (fitz.Rect(f['clip'])+(-1.5,0,1.5,0)).contains(r.br) for f in items):
            rules.append(r+(-.6,-.6,.6,.6))
    if rules:
        for rule in rules:
            page.add_redact_annot(rule,fill=False,cross_out=False)
        page.apply_redactions(images=0,graphics=1,text=1)
    for block,_,_ in jobs:
        extra=[m for f in block.get('inline',[]) for m in f['marks']]
        for rect in block.get('bands',block['lines'])+extra:
            r=fitz.Rect(rect)
            band=fitz.Rect(r.x0+.1,r.y0+r.height*.38,r.x1-.1,r.y1-r.height*.38)
            for glyph in overhangs:
                if band.intersects(glyph):
                    band.y1=min(band.y1,glyph.y0-.08)
                    band.y0=max(r.y0+.02,min(band.y0,band.y1-.5))
            if not band.is_empty:
                page.add_redact_annot(band,fill=False,cross_out=False)
    if not page.apply_redactions(images=0,graphics=0,text=0):
        raise Problem('无法安全替换原文字层，请改用文字对照。')
    writers={}
    placements=[]
    for block, size, lines in jobs:
        style=block['color'],block['bold']
        if style not in writers:
            writers[style]=fitz.TextWriter(page.rect)
        for point,text in lines:
            if 'inline' in block:
                _write_mixed(writers[style],point,text,font,size,block,placements)
            else:
                _write_line(writers[style],point,text,font,size,block['indices'])
    for (color,bold),writer in writers.items():
        rgb=tuple(((color>>bit)&255)/255 for bit in (16,8,0))
        writer.write_text(page,color=rgb,render_mode=2 if bold else 0)
    for dest,clip in placements:
        page.show_pdf_page(dest,original,page.number,clip=clip)


def render(content, document, results):
    """Apply only validated replacements to an in-memory copy; never change the original."""
    if sha256(content).hexdigest()!=document['source']:
        raise Problem('文献原件已变化，无法复用旧版面。')
    replaced=fallback=0
    kept_pages=set()
    font=fitz.Font('cjk')
    with fitz.open(stream=content,filetype='pdf') as pdf, fitz.open(stream=content,filetype='pdf') as original:
        for record in document['pages']:
            if not record['blocks']:
                continue
            page=pdf[record['page']-1]
            overhangs=_overhangs(page)
            jobs=[]
            for block in record['blocks']:
                translated=results.get(block['id'])
                if not translated:
                    raise Problem('文献还有未完成的译段。')
                segments=block.get('segments',[block])
                values=separate(block,translated) if 'segments' in block else [translated]
                ready=[]
                for region,value in zip(segments,values or ()):
                    fit=_fit(region,value,font)
                    clash=any(glyph.intersects(fitz.Rect(mark)) and glyph.y0<=mark[1]+1
                              for glyph in overhangs for item in region.get('inline',[])
                              for mark in item['marks'])
                    if fit is None or clash:
                        break
                    ready.append((region,*fit))
                # One unsafe section must not leave half of a sentence in English.
                if len(ready)!=len(segments):
                    fallback+=1
                    kept_pages.add(record['page'])
                else:
                    jobs.extend(ready)
                    replaced+=1
            if not jobs:
                continue
            _rewrite(page,jobs,font,original,overhangs)
        if not replaced:
            raise Problem('未找到可安全放入原版面的译文，请改用文字对照。')
        document.update(replaced=replaced,fallback=fallback,fallback_pages=sorted(kept_pages))
        pdf.set_metadata(dict(pdf.metadata,title=(document.get('title') or 'PDF')+' · 原版式中文译稿',
                              subject='PaperDesk 本机机器翻译，复杂区域保留原文，引用请核对原件。'))
        pdf.subset_fonts()
        return pdf.tobytes(garbage=3,deflate=True)
