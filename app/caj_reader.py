"""Read plain text layers in CAJ/HN documents. No external libraries, conversions on disk or password handling."""
from pathlib import Path
import re
import zlib
import fitz
import unicodedata

def hn_pages(data):
    # The Han text layer stores a two-byte GB character in each glyph record.
    marker=re.compile(rb'\x01\x80.{4}(.{2})',re.DOTALL)
    for match in re.finditer(rb'x[\x9c\xda\x01]',data):
        try:
            o=zlib.decompressobj().decompress(data[match.start():match.start()+350000],1500000)
        except zlib.error:
            continue
        if o[:2]!=b'\x1c\x80':continue
        glyphs=[]
        for item in marker.finditer(o):
            unit=item[1][::-1]
            if unit[:1]==b'\xa3' and unit[1]<160:
                if unit[1] in [138,141]:glyphs.append('\n')
                continue
            ch=unit.decode('gb18030',errors='ignore').strip('\x00')
            if ch:glyphs.append(ch)
        yield unicodedata.normalize('NFKC',''.join(glyphs))

def caj_pages(data,render=None):
    # CAJ with embedded standard PDF objects. Build an in-memory page tree for text extraction.
    first=re.search(rb'\b\d+ \d+ obj',data)
    if first is None:return
    stream=b'%PDF-1.4\n'+data[first.start():]+b'\n%%EOF'
    with fitz.open(stream=stream,filetype='pdf') as d:
        if d.needs_pass or d.xref_length()>100000:return
        page_ids=[i for i in range(1,d.xref_length()) if d.xref_get_key(i,'Type')[1]=='/Page']
        if not page_ids:return
        groups={}
        for page_id in page_ids:
            ptr=d.xref_get_key(page_id,'Parent')[1].split()[0]
            if ptr.isdigit() and int(ptr) not in groups:
                kids=d.xref_get_key(int(ptr),'Kids')[1]
                groups[int(ptr)]=[int(n) for n in re.findall(r'(\d+) 0 R',kids)]
        ordered=[v for group in groups.values() for v in group]
        if len(ordered)==len(page_ids) and set(ordered)==set(page_ids):
            page_ids=ordered
        xref=d.xref_length()+1
    kids=' '.join(str(idx)+' 0 R' for idx in page_ids)
    suffix=f'\n{xref} 0 obj\n<</Type /Pages /Count {len(page_ids)} /Kids [{kids}]>>\nendobj\n{xref+1} 0 obj\n<</Type /Catalog /Pages {xref} 0 R>>\nendobj\ntrailer\n<</Root {xref+1} 0 R /Size {xref+2}>>\n%%EOF\n'
    with fitz.open(stream=stream+suffix.encode(),filetype='pdf') as d:
        if d.needs_pass:return
        for p in d:
            if render is not None:render(p)
            yield p.get_text()

def read_pages(path):
    from source_probe import long
    p=long(path)
    if p.stat().st_size>120*1024*1024:return []
    data=p.read_bytes()
    if data.startswith(b'HN\x00'):return list(hn_pages(data))
    if data.startswith(b'CAJ\x00'):return list(caj_pages(data))
    return []

def caj_info(row,path,pages=None):
    from source_probe import norm
    if pages is None:pages=read_pages(path)
    def normalized(s):
        return norm(re.sub('[\ue000-\uf8ff]',' ',s))
    row['title']=Path(path).stem.rsplit('_',1)[0].replace('_','、')
    row['pages']=len(pages)
    if not pages:return row
    front=re.sub(r'\s+','',''.join(normalized(s) for s in pages[:3]))
    dates=re.findall(r'((?:19|20)\d{2})年\d{1,2}月',front)
    if '学位' in front or '导师' in front or '硕士' in front or '博士' in front:
        row.update(venue='学位论文',year=dates[0] if dates else '',basis='学位论文扉页，年份按封面',thesis=True)
    from abstracts import chinese
    detected=chinese(pages[:15],row['title'])
    if detected:
        row.update(detected)
        row['extraction']='CAJ 中文摘要至关键词，文字层可能有误'
        return row
    for i,t in enumerate(pages[:12]):
        s=normalized(t)
        pos=s[:165].rfind('摘要')
        if pos<0:continue
        text=s[pos+2:].lstrip(' ：:')
        if len(text)<65 or re.search('签名|学号|研究生姓名|^目\\s*录|\\.{6,}',text):continue
        end=i
        while '关键词' not in text and end<i+3 and end+1<len(pages):
            end+=1
            more=re.sub(r'^.{0,20}学位论文','',normalized(pages[end]))
            text=re.sub(r'\s[IVX]+$','',text)+re.sub(r'^(?:11|II)\s+','',more)
        if '关键词' not in text:continue
        text=text.split('关键词')[0].strip()
        if len(text)<65 or len(text)>6500:continue
        row.update(abstract=text,ended=True,page=i+1,extraction='CAJ 文字层，排版与字符可能有误')
        if end>i:row['pageEnd']=end+1
        break
    return row
