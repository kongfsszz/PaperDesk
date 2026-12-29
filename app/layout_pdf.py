"""Conservative, text-only replacements in converted PDF coordinates."""
from collections import Counter
from hashlib import sha256
import re
import unicodedata

import fitz
from providers import Problem

MAX_PAGES = 1600
MAX_TEXT = 4_000_000
_MATH = re.compile(r'^(?:CMMI|CMEX|CMSY|MSAM|MSBM)|math|symbol|dingbat|STIX.*(?:sym|integral)', re.I)
_LINK = re.compile(r'(?:https?://|www\.|\S+@\S+|doi\s*[:.]|10\.\d{4,9}/|©|⃝|ISBN|ISSN|OCIS codes|authorized licensed use)', re.I)
_HEADING = re.compile(r'^(?:(?:\d+(?:\.\d+)*|[IVX]+|[A-H])[.)]?\s+)?(?:abstract|introduction|related work|background|problem formulation|methodology|methods?|results?(?: and (?:discussion|conclusions?))?|discussion|conclusions?|experiments?|evaluation|references|acknowledg[e]?ments?|future work|appendix|summary|simulation results|numerical results|system model|proposed (?:method|scheme|algorithm))\s*[:.]?$', re.I)
_REFS = re.compile(r'^(?:[IVX\d]+\.?\s+)?(?:references|bibliography|literature cited)\s*$', re.I)
_CAPTION = re.compile(r'^(?:fig(?:ure)?\.?|table)\s*(?:\d+|[IVX]+)\b',re.I)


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
                math=math_chars,baseline=dominant['origin'][1])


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


def _candidate(lines,body):
    text=_join(lines)
    first=lines[0]
    fs=first['size']
    heading=bool(_HEADING.fullmatch(text))
    if not text or len(text)>12000 or _LINK.search(text):
        return
    latin=len(re.findall('[a-zA-Z]',text))
    if latin<4 or 6*len(re.findall(r'[\u3400-\u9fff]',text))>latin:
        return
    if re.search(r'[\ufffd\ue000-\uf8ff∫∏∑√∂∇∮]',text) or text.count('=')>1:
        return
    if sum(l['math'] for l in lines)>max(1,latin*.10):
        return
    words=re.findall(r'[A-Za-z]{2,}',text)
    caption=bool(_CAPTION.match(text))
    # Leave affiliations, bylines, plot labels, running heads, code and lists of values in place.
    if not heading and not caption:
        if len(words)<3 or not re.search(r'[a-z]{2}',text):
            return
        if text.startswith(('(', '[', 'arXiv:', 'Vol.', 'Algorithm ')) or text.count('|')>1:
            return
        if len(text)<310 and re.search(r'\b(?:university|institute|school of|college of|department of|laboratory|fellow,?\s+IEEE|senior member|IEEE transactions on)\b',text,re.I):
            return
        if len(text)<210 and text.count(',')>=2 and not re.search(r'\b(?:the|of|for|with|from|is|in|to|are|this)\b',text,re.I):
            return
        if len(lines)==1 and len(words)<6 and not (first['bold'] or fs>body*1.12):
            return
        if len(text)<125 and re.search(r'[=≠∈≥≤±→]',text):
            return
    rect=fitz.Rect(first['box'])
    for l in lines[1:]:
        rect|=l['box']
    if rect.width<fs*3 or rect.height<fs*.65:
        return
    centered=(len(lines)>1 and max(abs(l['box'].x0+l['box'].x1-rect.x0-rect.x1) for l in lines)<fs*1.4
              and (caption or fs>body*1.18 or first['bold']))
    return dict(text=text,box=list(rect),lines=[list(l['box']) for l in lines],
                indices=sorted(set(i for l in lines for i in l['indices'] if i in text)),
                size=fs,bold=heading or first['bold'],color=first['color'],center=centered or caption)


def _convert(page):
    flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
    raw=page.get_text('dict',flags=flags)
    all_lines=[l for i,b in enumerate(raw['blocks']) if b['type']==0
               for line in b['lines'] if (l:=_line(line,i)) and l['text']]
    if not all_lines or page.rotation or len(all_lines)>4000:
        return [],len(all_lines)
    hist=Counter()
    for l in all_lines:
        hist[round(l['size'],1)]+=len(l['text'])
    body=hist.most_common(1)[0][0]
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
        block=_candidate(groups,body)
        if block:
            box=fitz.Rect(block['box'])
            # A replacement may only occupy its own text column. Never spread across
            # unrelated lines, formulas, adjacent columns or floating figures.
            ids={id(l) for l in groups}
            if (not any(box.intersects(im) for im in pictures) and
                not any(id(l) not in ids and _intrudes(box,l['box']) for l in all_lines)):
                if abs((box.x0+box.x1)/2-page.rect.width/2)<body and block['bold']:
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
            or box.y0<page.rect.height*.027 or box.y1>page.rect.height*.968
            or _LINK.search(text) or _grid(line,rules)
            or any(box.intersects(picture) for picture in pictures)
            or (line['math'] and len(text)<35)
            or re.match(r'^(?:\[\d+\]|\d{1,3}\.)?[\s\d.,()+−*/<>=≥≤\-]+$',text)):
            finish()
            retained+=1
            continue
        if groups and (not _compatible(groups[-1],line,groups[0],body) or len(groups)>=50):
            finish()
        groups.append(line)
    finish()
    return candidates,retained


def _intrudes(a,b):
    overlap=a&b
    return (not overlap.is_empty and overlap.width>1 and
            overlap.height>min(3.0,b.height*.30))


def prepare(content):
    """Return translatable groups after the entire source has been converted."""
    pages=[]
    count=retained=length=0
    with fitz.open(stream=content,filetype='pdf') as pdf:
        if not pdf.is_pdf or pdf.needs_pass or len(pdf)>MAX_PAGES:
            raise Problem('请使用未加密、页数不超过 1600 页的 PDF。')
        title=(pdf.metadata or {}).get('title') or ''
        for page in pdf:
            # Never apply an existing pending redaction belonging to the user.
            if any(page.annots(types=[fitz.PDF_ANNOT_REDACT])):
                raise Problem('原件含有待应用的删改标记，请先另存副本处理。')
            blocks,kept=_convert(page)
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
    return dict(title=title[:500],pages=pages,retained=retained,source=sha256(content).hexdigest())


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
            r'[a-zA-Z][_^][a-zA-Z0-9]+|[<>≤≥≈=]\s*[-+]?\d+(?:\.\d+)?%?|\d+(?:\.\d+)?%|\d+\.\d+|(?<![a-zA-Z])[a-zA-Z]\s*[+-]\s*\d+(?![a-zA-Z0-9])',s))
    return literals(source)==literals(result)


def _fit(block, result, font):
    box=fitz.Rect(block['box'])
    source=block['text']
    text=_TERMS.get(source.lower(),' '.join(unicodedata.normalize('NFC',result).split()))
    text=re.sub(r'(?<=[\u3400-\u9fff]),\s*(?=[\u3400-\u9fff])','，',text)
    if not _safe_text(source,text):
        return None
    if not text or not re.search(r'[\u3400-\u9fff]',text):
        return None
    if len(text)>max(100,len(block['text'])*2):
        return None
    widths=font.char_lengths(text,fontsize=1)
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
        n=len(spans)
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


def _rewrite(page, jobs, font):
    # Use only the central band of each source line. Adjacent glyphs' ascenders
    # and descenders often have overlapping font boxes even when ink is separate.
    for block,_,_ in jobs:
        for rect in block['lines']:
            r=fitz.Rect(rect)
            band=fitz.Rect(r.x0+.1,r.y0+r.height*.38,r.x1-.1,r.y1-r.height*.38)
            if not band.is_empty:
                page.add_redact_annot(band,fill=False,cross_out=False)
    if not page.apply_redactions(images=0,graphics=0,text=0):
        raise Problem('无法安全替换原文字层，请改用文字对照。')
    writers={}
    for block, size, lines in jobs:
        style=block['color'],block['bold']
        if style not in writers:
            writers[style]=fitz.TextWriter(page.rect)
        for point,text in lines:
            _write_line(writers[style],point,text,font,size,block['indices'])
    for (color,bold),writer in writers.items():
        rgb=tuple(((color>>bit)&255)/255 for bit in (16,8,0))
        writer.write_text(page,color=rgb,render_mode=2 if bold else 0)


def render(content, document, results):
    """Apply only validated replacements to an in-memory copy; never change the original."""
    if sha256(content).hexdigest()!=document['source']:
        raise Problem('文献原件已变化，无法复用旧版面。')
    replaced=fallback=0
    font=fitz.Font('cjk')
    with fitz.open(stream=content,filetype='pdf') as pdf:
        for record in document['pages']:
            jobs=[]
            for block in record['blocks']:
                translated=results.get(block['id'])
                if not translated:
                    raise Problem('文献还有未完成的译段。')
                fit=_fit(block,translated,font)
                if fit is None:
                    fallback+=1
                else:
                    jobs.append((block,*fit))
            if not jobs:
                continue
            page=pdf[record['page']-1]
            _rewrite(page,jobs,font)
            replaced+=len(jobs)
        if not replaced:
            raise Problem('未找到可安全放入原版面的译文，请改用文字对照。')
        document.update(replaced=replaced,fallback=fallback)
        pdf.set_metadata(dict(pdf.metadata,title=(document.get('title') or 'PDF')+' · 原版式中文译稿',
                              subject='PaperDesk 本机机器翻译，复杂区域保留原文，引用请核对原件。'))
        pdf.subset_fonts()
        return pdf.tobytes(garbage=3,deflate=True)
