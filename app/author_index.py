"""Local author lookup. Derived names never change the reviewed catalog or citation fields."""
from collections import Counter
import json
import re
import unicodedata

VERSION = 1
HAN = re.compile(r'[\u3400-\u9fff]')
STOP = re.compile(
    r'(?i)^(?:abstract\b|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b|index terms\b|key\s*words?\b|'
    r'introduction\b|(?:i|1)\.?\s*introduction\b|references\b|contents\b|received\b|'
    r'corresponding author\b|manuscript received|this (?:article|paper)\b|copyright\b|'
    r'摘\s*要|关\s*键\s*词|引\s*言|前\s*言|参考文献|收稿日期|摘要|©)')
NON_NAME = re.compile(
    r"(?i)\b(?:the|in|on|based|with|of|an|is|for|to|from|via|study|using|new|design|analysis|paper|"
    r"authors?|editor|admin(?:istrator)?|user|writer|unknown|anonymous|microsoft|word|latex|default|"
    r"article|research|science|systems?|journal|press|transactions|letters|conference|proceedings|"
    r"ieee|acm|osa|optica|member|fellow|senior|student|society|department|dept|faculty|school|"
    r"group|univ\w*|college|technology|engineering|laborator\w*|labs?|institut\w*|centre|center|"
    r"inc|corp\w*|ltd|company|china|usa|uk|germany|canada|france|australia|spain|italy|japan|"
    r"korea|india|singapore|taiwan|hong kong|new york|united states|united kingdom|beijing|shanghai|"
    r"communications?|networks?|computing|email|address|doi|arxiv|fig|vol|phd|et al)\b|"
    r"\b(?:central|academy|politecnico|polytechnic\w*|polytechnique|ecole|collaboration|national|"
    r"object identifier|technolog\w*|city|state|internet|computer|digital|optical|lightwave|technical|"
    r"wireless|electric\w*|power|fiber|alibaba|cloud|energy|industrial|systems|advanced|learning|"
    r"road|street|avenue|processing|intelligence|data|access|transmission|innovations?|solutions?|"
    r"province|sciences|photonics|polytechnic|electronics|solutions|department|stream|co|telecom\w*|department|graduate|report|open call|information|service|international|"
    r"springer|elsevier|north|south|west|east|hong kong|shenzhen|tokyo|zhejiang|seoul|madrid|paris)\b|"
    r'中国|作者|大学|公司|学院|摘要|关键词|研究|期刊|收稿|基金|学报|中心|实验|院士|导师|教授|专业|学位|学号|姓名|全日制|培养|硕士|博士|等$')
MARKS = re.compile(r'[\d⁰-⁹*∗†‡§✉✦✩⋆✝※#✶✳✱✽✻∥☯♦♢♣♠♡♥¶✤\u200b\ufeff\ue000-\uf8ff]+')
PARTICLES = {'da','das','de','del','della','der','di','do','dos','du','el','la','le','van','von','den','al','bin','ibn','y'}


def fold(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s).lower() if not unicodedata.combining(c))


def key(s):
    return ''.join(c for c in fold(s) if c.isalpha() or c.isdigit())


def matches(names, query):
    """Match one person at a time. A short surname like Li must not match Alice or Liu."""
    tokens = re.findall(r'[^\W_]+', fold(query))
    if not tokens:
        return False
    for name in names:
        if HAN.search(query):
            if ''.join(tokens) in key(name):
                return True
        else:
            parts = re.findall(r'[^\W_]+', fold(name))
            if not (Counter(tokens) - Counter(parts)):
                return True
    return False


def person(part):
    part = re.sub(r'^\s*\d+(?:st|nd|rd|th)\s+','',part,flags=re.I)
    part = re.sub(r'\s+[a-h]\s*$', '',part.strip())
    part = MARKS.sub('',part).strip(" .:•·()[]{}-–—")
    part = re.sub(r'^(?:[Aa]nd |AND |[Bb]y |作者\s*[:：]?\s*)','',part)
    part = re.sub(r'\s+',' ',part).strip()
    if not part or len(part)>65 or NON_NAME.search(part):
        return ''
    if HAN.search(part):
        compact = part.replace(' ','')
        return compact if re.fullmatch(r'[\u3400-\u9fff]{2,4}(?:·[\u3400-\u9fff]{1,6})?',compact) else ''
    words = re.split(r"[\s.\-‐‑'’]+",part.strip('.'))
    if not 2<=len(words)<=6 or not any(len(w)>=2 for w in words):
        return ''
    if not all(w.isalpha() and (w[0].isupper() or w in PARTICLES) for w in words):
        return ''
    return part


def split_names(line, *, inverted=False):
    line = unicodedata.normalize('NFKC',line)
    line = re.sub(r'\(\s*\d+(?:\s*,\s*\d+)*\s*\)','',line)
    line = re.sub(r'(?<=[a-zA-Z])\d+[\s]*·\s*',', ',line)
    line = re.sub(r'(?i)\b(?:graduate student|student|senior|life senior|life)?\s*(?:member|fellow)\s*,\s*(?:IEEE|OSA|ACM)\b',',',line)
    # Remove affiliation numbers without swallowing a separator between adjacent names.
    line = re.sub(r'(?<=\D),\s*\d+(?:,\d+)*(?=\s+[A-Z]|\s+AND\b)',', ',line)
    line = re.sub(r'(?i)\b(?:and|et al)\b|[、，;&；]|\s{3,}',',',line)
    line = re.split(r'[（(]|https?://',line,1)[0]
    # Cities after an affiliation are not coauthors.
    parts = []
    for p in line.split(','):
        if re.search(r'(?i)\b(?:univ\w*|school|dep\w*t|faculty|college|institut\w*|laborator\w*|department|academy|faculity)\b|大学|学院|研究院',p):
            break
        parts.extend(p.split('/') if HAN.search(p) else [p])
    if inverted and len(parts)==2 and not HAN.search(line) and all(p.strip().isalpha() for p in parts):
        name = person(parts[1].strip()+' '+parts[0].strip())
        if name:
            return [name]
    return [name for p in parts if (name:=person(p))]


def byline(lines,title):
    """Read only the title's following byline. Never scan the abstract or bibliography for names."""
    target = key(title)
    if len(target)<4:
        return []
    lines = [unicodedata.normalize('NFKC',s).strip() for s in lines if s.strip()][:220]
    stop = next((i for i,s in enumerate(lines) if re.match(r'(?i)^(?:references|参考文献)\s*$',s)),len(lines))
    lines = lines[:stop]
    keys = [key(s) for s in lines]
    joined = ''.join(keys)
    pos = joined.find(target)
    if pos>=0 and joined.count(target)>1 and ('citation' in joined[:pos] or
            (HAN.search(title) and joined.find(target,pos+len(target))<850)):
        pos = joined.find(target,pos+len(target))
    if pos<0 and len(target)>=18:
        # A running header, line break or missing ligature may split the title.
        target = target[-16:]
        pos = joined.find(target)
    if pos<0:
        return []
    end = pos+len(target)
    names = []
    n = 0
    for i,part in enumerate(keys):
        n += len(part)
        if n>=end:
            break
    # Theses list advisers and departments next to the actual author. Only use a labelled name.
    tail = MARKS.sub('',re.sub(r'\s+','',''.join(lines[i+1:i+48])))
    if re.search(r'学号|指导教师|研究生姓名|导师姓名',tail):
        who = re.search(r'(?:研究生姓名|作者姓名|学生姓名|姓名|作者)[:：]?([一-龥]{2,4}?)(?=学号|学科|专业|培养|指导|导师|院系|学院|[^\u3400-\u9fff]|$)',tail)
        return [who[1]] if who else []
    if n-end>2:  # Some text extractors combine a title and the first author.
        offset = end-(n-len(part))
        for j in range(len(lines[i])):
            if len(key(lines[i][:j+1]))>=offset:
                names.extend(split_names(lines[i][j+1:]))
                break
    skipped = 0
    for line in lines[i+1:i+51]:
        if STOP.search(line):
            break
        if re.match(r'(?i)^(?:digital object identifier|version of record|approved by|date of publication|published online|open call article|funding|doi\s*:)',line):
            break
        if '@' in line:
            skipped += 1
            continue
        line = re.split(r'(?i)\babstract\b|摘\s*要\s*[:：]',line,1)[0]
        if len(line)>650 or (len(line)>100 and not re.search(r'[,，、;；]',line)):
            break
        found = split_names(line)
        if found:
            if skipped and names and not (
                    re.match(r'^\d+(?:st|nd|rd|th)\s+',line) or ',' in line
                    or any(w.isupper() for w in line.split()) or skipped>1):
                continue
            names.extend(found)
            skipped = 0
        elif len(key(line))>2:
            skipped += 1
            if skipped>7 or (skipped>3 and not names):
                break
    return [n for n in dict.fromkeys(names) if key(n) not in key(title)][:100]


def extract(root,db,rid,item,path):
    explicit = item.get('authors') or item.get('author')
    if explicit:
        names = re.split(r'[;；\n]',explicit) if isinstance(explicit,str) else explicit
        if isinstance(names,list):
            names = [n.strip() for n in names if isinstance(n,str) and n.strip()]
            if names:
                return names,'题录'
    title = item.get('title','')
    if item.get('kind')=='CAJ':
        row = db.execute('SELECT text FROM pages WHERE record=? AND page=1',(rid,)).fetchone()
        if row and title and title in row[0]:
            tail = row[0].split(title,1)[1][:240]
            head = re.split(r'摘\s*要|[（(]|关\s*键\s*词|作者单位',tail)[0]
            return split_names(head),'首页署名'
        return [],''
    if item.get('kind')!='PDF':
        return [],''
    from duplicate_review import valid_path
    from source_probe import long
    import fitz
    file = valid_path(root,dict(path=path,m=item))
    with fitz.open(str(long(file)),filetype='pdf') as pdf:
        for page in range(min(len(pdf),2)):
            names = byline(pdf[page].get_text().splitlines(),title)
            if names:
                return names,('首页署名' if page==0 else '第 2 页署名')
        raw = (pdf.metadata or {}).get('author') or ''
        names = [name for part in re.split(r'[;；\n]',raw[:1800]) for name in split_names(part,inverted=True)]
        return list(dict.fromkeys(names))[:100],'PDF 作者属性'


def cached(db, *, attached=False):
    schema = 'lib' if attached else 'main'
    if not db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name='paper_authors'").fetchone():
        return {}
    data = {}
    for rid,names,source in db.execute(f"""SELECT a.rid,a.names,a.source FROM {schema}.paper_authors a
            JOIN {schema}.records r ON r.id=a.rid AND r.digest=a.digest
            WHERE r.pending=0 AND a.version=?""",(VERSION,)):
        data[rid] = dict(authors=json.loads(names),authorSource=source)
    return data


def refresh(root,db):
    """Only inspect new files. Keep review revisions and page/evidence IDs unchanged."""
    db.execute("""CREATE TABLE IF NOT EXISTS paper_authors(
        rid INTEGER PRIMARY KEY,digest TEXT,version INTEGER,names TEXT,source TEXT)""")
    missing = db.execute("""SELECT r.id,r.digest,r.path,r.info FROM records r
        LEFT JOIN paper_authors a ON a.rid=r.id AND a.digest=r.digest AND a.version=?
        WHERE r.pending=0 AND a.rid IS NULL""",(VERSION,)).fetchall()
    updates = []
    for rid,digest,path,raw in missing:
        try:
            names,source = extract(root,db,rid,json.loads(raw),path)
        except (OSError,ValueError,RuntimeError,IndexError,TypeError):
            continue
        updates.append((rid,digest,VERSION,json.dumps(names,ensure_ascii=False),source if names else ''))
    with db:
        db.executemany("INSERT OR REPLACE INTO paper_authors VALUES(?,?,?,?,?)",updates)
        db.execute("""DELETE FROM paper_authors WHERE NOT EXISTS
            (SELECT 1 FROM records r WHERE r.id=rid AND r.digest=paper_authors.digest AND r.pending=0)""")
    return cached(db)
