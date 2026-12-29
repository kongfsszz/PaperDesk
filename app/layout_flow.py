"""Paragraphs with fixed equations. Only the prose areas are ever rewritten."""
from collections import Counter
import re

import fitz

_TAG = re.compile(r'\[M([0-9]+)\]')
_MATH = re.compile(r'^(?:CM(?:MI|SY|R|BX|EX)|MSAM|MSBM)|math|symbol', re.I)


def combine(parts, anchors):
    """Give the model one paragraph, keeping independent physical text boxes."""
    if len(parts)!=len(anchors)+1 or not all(parts) or len(set(anchors))!=len(anchors):
        return
    items, words, masked = [], [], []
    for n,part in enumerate(parts):
        if ('segments' in part or '⟦' in part['text'] or '⟧' in part['text']
                or _TAG.search(part['text'])):
            return
        if n:
            label=anchors[n-1]
            items.append(dict(text=label,fixed=True))
            words.append(label)
            masked.append('[M%d]'%len(items))
        offset=len(items)
        words.append(part['text'])
        masked.append(_TAG.sub(lambda m:'[M%d]'%(offset+int(m[1])),part.get('template',part['text'])))
        items.extend(part.get('inline',[]))
    text=' '.join(words)
    template=' '.join(masked)
    if (len(items)>64 or max(len(text),len(template))>12000 or
            len(_TAG.findall(template))!=len(items) or
            any(sum(item['text']==label for item in items)!=1 for label in anchors)):
        return
    box=fitz.Rect(parts[0]['box'])
    for part in parts[1:]:
        box|=fitz.Rect(part['box'])
    return dict(text=text,box=list(box),segments=parts,inline=items,template=template,
                size=parts[0]['size'],center=False,bold=False,indices=[],color=parts[0]['color'],
                lines=[r for part in parts for r in part['lines']])


def separate(block,translated):
    """A rearranged equation must never be assigned to a different paragraph box."""
    result=[]
    for item in block['inline']:
        if item.get('fixed'):
            tag='⟦'+item['text']+'⟧'
            if translated.count(tag)!=1:
                return
            head,translated=translated.split(tag,1)
            result.append(head.strip())
    result.append(translated.strip())
    if len(result)!=len(block['segments']):
        return
    for i,(part,text) in enumerate(zip(block['segments'],result)):
        # Punctuation after a display belongs to the formula line or the
        # preceding sentence. Don't strand it at the start of a Chinese line.
        if i:
            text=result[i]=text.lstrip('。，,.;；、 \t')
        if (not text or Counter(re.findall('⟦([^⟦⟧]+)⟧',text))!=
                Counter(i['text'] for i in part.get('inline',[]))):
            return
    return result


def _section(rows,area,mask):
    """Remove only source runs in this section, typeset in its unobstructed area."""
    if not rows or area.width<16 or area.height<5:
        return
    text=' '.join(r['text'] for r in rows)
    text=re.sub(r'(?<=[a-zA-Z])- (?=[a-z])','',text)
    if not re.search('[a-z]{2}',text):
        return
    protected=mask(rows,min_words=1)
    if not protected and any(r['math'] for r in rows):
        return
    return dict(text=text,box=list(area),lines=[list(area)],bands=[list(r['box']) for r in rows],
                color=rows[0]['color'],size=rows[0]['size'],bold=False,center=False,
                indices=[],**(protected or {}))


def _slice(row,spans,make_line):
    if not spans:
        return
    rect=fitz.Rect(spans[0]['bbox'])
    for s in spans[1:]:
        rect|=fitz.Rect(s['bbox'])
    return make_line(dict(bbox=list(rect),dir=(1.,0.),wmode=0,spans=spans),row['group'])


def _matrix(lines,i,blocks,mask,make_line):
    """A matrix between the head and tail of a sentence in the same column."""
    left=lines[i]
    end=next((j for j in range(i+1,min(i+66,len(lines))) if lines[j]['text']=='\x12'),None)
    if i<2 or end is None or end+1>=len(lines):
        return
    opening,prefix=lines[i-2:i]
    right,suffix=lines[end:end+2]
    fs=opening['size']
    x0,x1=prefix['box'].x0,suffix['box'].x1
    if not (prefix['text'].endswith('=') and re.search(r'[a-z]{2}',opening['text'])
            and re.match(r'[a-z]',suffix['text']) and x0<left['box'].x0<right['box'].x0<x1
            and abs(left['baseline']-right['baseline'])<fs*.2
            and abs(prefix['baseline']-suffix['baseline'])<fs*.3
            and prefix['box'].x1<=left['box'].x0+.3 and suffix['box'].x0>=right['box'].x1-.3
            and abs(opening['box'].x1-x1)<fs*1.5 and abs(opening['box'].x0-x0)<fs*1.8
            and fs*.9<prefix['baseline']-opening['baseline']<3.5*fs
            and opening['box'].width>fs*10):
        return
    inside=lines[i+1:end]
    if len(inside)<2 or not all(r['box'].x0>=left['box'].x0 and r['box'].x1<=right['box'].x1+1
            and abs(r['baseline']-prefix['baseline'])<fs*2 and not re.search('[a-z]{4}',r['text']) for r in inside):
        return
    tail=next((b for b in blocks if abs(b['box'][0]-x0)<fs and abs(b['box'][2]-x1)<fs and
               0<b['box'][1]-suffix['baseline']<2.6*fs and re.match('[a-z]',b['text'])),None)
    if not tail or tail.get('segments') or not re.search('[a-z]{2}',prefix['text']):
        return
    spans=prefix['spans']
    k=len(spans)
    while k and (_MATH.search(spans[k-1]['font']) or not spans[k-1]['text'].strip()):
        k-=1
    split=_slice(prefix,spans[:k],make_line)
    if not split or k==len(spans):
        return
    name=''.join(prefix['tokens'][k:]).strip()
    if not name or not name.endswith('='):
        return
    first=_section([opening,split],fitz.Rect(opening['box']),mask)
    if not first:
        return
    following=dict(tail)
    for key in ('text','template'):
        if key in following:
            following[key]=suffix['text']+' '+following[key]
    following['bands']=[list(suffix['box'])]+tail.get('bands',tail['lines'])
    segment=combine([first,following],[name+' [矩阵]'])
    return segment,[tail],lines[i-2:end+2]


def _radical(lines,i,blocks,mask,make_line):
    """An expression that wraps from the end of one line onto stacked radicals."""
    first=lines[i]
    if (not first['math'] or '=' not in first['text'] or
            not re.search(r'[+−/\-]\s*$',first['text']) or i<3):
        return
    fs=first['size']
    end=i+1
    while end<len(lines) and end<i+8 and not re.search('[a-z]{3}',lines[end]['text']):
        end+=1
    if end<=i+1 or end+1>=len(lines):
        return
    head,rest=lines[end:end+2]
    spans=head['spans']
    k=next((k for k,s in enumerate(spans) if not _MATH.search(s['font']) and
            re.search('[a-z]{2}',s['text'])),None)
    if not k:
        return
    tail=_slice(head,spans[k:],make_line)
    if (not tail or not rest['horizontal'] or
            not fs*.95<head['baseline']-first['baseline']<fs*2.6 or
            not fs*.9<rest['baseline']-head['baseline']<fs*1.6 or
            abs(first['box'].x1-head['box'].x1)>fs or abs(rest['box'].x1-head['box'].x1)>fs*2 or
            abs(lines[i+1]['box'].x0-rest['box'].x0)>fs*1.6 or len(rest['text'])<18):
        return
    # Find the previous inline equation and prose on both sides of it.
    start=i-1
    while start>=0 and lines[start]['group']==first['group']:
        start-=1
    before=lines[start+1:i]
    j=next((j for j,l in enumerate(before) if l['math'] and '=' in l['text']),None)
    if not j or j==len(before)-1 or any(l['math'] for l in before[:j]+before[j+1:]):
        return
    eq=before[j]
    if not (abs(eq['baseline']-first['baseline'])<fs*.3 and eq['box'].x1<first['box'].x0
            and all(l['horizontal'] for l in before)):
        return
    preceding=[l for l in before[:j] if l['baseline']<first['baseline']-.6*fs]
    if not preceding:
        return
    home=fitz.Rect(preceding[0]['box'])
    for r in preceding[1:]:
        home|=r['box']
    bridge=fitz.Rect(before[j+1]['box']) | before[-1]['box']
    if home.width<fs*8 or bridge.x0<eq['box'].x1 or bridge.x1>first['box'].x0:
        return
    sections=[_section(before[:j],home,mask),_section(before[j+1:],bridge,mask),
              _section([tail,rest],fitz.Rect(rest['box']),mask)]
    if not all(sections):
        return
    segment=combine(sections,[eq['text'].rstrip('.'),first['text'].split('=')[0].strip()+' = [跨行根式]'])
    if segment and eq['text'].endswith('.'):
        segment['template']=segment['template'].replace('[M1] ','[M1]. ',1)
    old=[b for b in blocks if abs(b['box'][2]-first['box'].x1)<fs and
         abs(b['box'][1]-home.y0)<fs*.5 and b['box'][3]<rest['box'].y0]
    return segment,old,lines[start+1:end+2]


def tall_paragraphs(page,lines,blocks,overhangs,mask,make_line,inside_table):
    """Recover only a bounded, unobstructed region. Unknown constructs stay intact."""
    if not overhangs or page.rotation or len(lines)>4000:
        return blocks
    pictures=[fitz.Rect(im['bbox']) for im in page.get_image_info()]
    for i,row in enumerate(lines):
        if not row['horizontal']:
            continue
        found=None
        if row['text']=='\x10':
            found=_matrix(lines,i,blocks,mask,make_line)
        elif (row['math'] and '=' in row['text'] and
              any(abs(g.y0-row['baseline'])<row['size'] and g.x0<row['box'].x0 for g in overhangs)):
            found=_radical(lines,i,blocks,mask,make_line)
        if not found or not found[0]:
            continue
        group,replaced,inputs=found
        if not replaced or any(not s['horizontal'] or inside_table(s) for s in inputs):
            continue
        bounds=fitz.Rect(group['box'])
        for src in inputs:
            bounds|=src['box']
        if not page.rect.contains(bounds) or any(bounds.intersects(im) for im in pictures):
            continue
        if any(b not in replaced and (bounds & fitz.Rect(b['box'])).height>group['size']*.3
               and (bounds & fitz.Rect(b['box'])).width>1 for b in blocks):
            continue
        group['box']=list(bounds)
        pos=min(blocks.index(b) for b in replaced)
        blocks=[b for b in blocks if b not in replaced]
        blocks.insert(pos,group)
    return blocks
