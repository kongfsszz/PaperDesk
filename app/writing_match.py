"""Local claim-by-claim retrieval. A lexical match is a candidate, not an entailment verdict."""
import re
from research_index import connect,norm,words
import retrieval as kb
from providers import Problem

STOP=set("the and are this that were been have has with for but from into than using used among most such their study paper shown shows results suggest these those therefore during would should based system research proposed experiment experiments paper method methods model performance when which very".split())
WEAK=set('本文 本文中 研究 这些 这种 问题 本次 一个 进行 可以 根据 表明 由于 结果 实验 数据 不同 本文提出 使用 发现 指出 影响 主要 通过 以及 方法 模型 采用 因此 关于 如何 说明 分析 具有 相关 论文 条件 存在 其中 上述 我们 所有 发现 增加 降低'.split())
SPLIT=re.compile(r'[\n。！？!?；;]+|(?<!\d)\.(?=\s|$)|(?<=\d)\.(?=\s+[A-Z]|$)')
STOP.update('was per its also could can will than may our any not all one each more only some while where that between two here'.split())
NUM=re.compile(r'(?<![\w.])\d+(?:\.\d+)?(?!\d|\.\d)',re.ASCII)
ALIASES=(('阅读时间','阅读用时','reading time','reading duration'),('阅读速度','reading speed'),
         ('反应时间','响应时间','response time','reaction time'),('平均值','平均','mean','average'),
         ('延迟','延时','delay','latency'),('准确率','准确度','accuracy'),('样本量','sample size'),
         ('对照组','control group'),('置信区间','confidence interval'),('标准差','standard deviation'))
TIME_UNITS={'秒':'s','seconds':'s','second':'s','毫秒':'ms','milliseconds':'ms','millisecond':'ms',
            '微秒':'μs','microseconds':'μs','microsecond':'μs','us':'μs','纳秒':'ns','nanoseconds':'ns',
            '分钟':'min','minutes':'min','minute':'min','小时':'h','hours':'h','hour':'h'}
TIME_UNITS.update({'percent':'%','per cent':'%','nanosecond':'ns','msec':'ms','sec':'s'})
UNIT=re.compile(r'\s*(milliseconds?|microseconds?|nanoseconds?|seconds?|minutes?|hours?|min|msec|sec|[mμun]?s|h|percent|per cent|%|毫秒|微秒|纳秒|分钟|小时|秒)(?![a-z])')


def quantities(text):
    values=set()
    text=norm(text)
    for m in NUM.finditer(text):
        unit=UNIT.match(text,m.end())
        if unit:values.add((m[0],TIME_UNITS.get(unit[1],unit[1])))
    return values


def concepts(claim):
    result={}
    used=set()
    text=norm(claim)
    # Prefer phrases and existing bilingual synonyms. Keep independent CJK bigrams for new terms.
    for group in ALIASES:
        label=next((t for t in group if t in text and not t.isascii()),None)
        if label:
            choices=tuple(map(words,group))
            result[label]=choices
            used.update(choices)
    for group in kb.concepts(claim):
        label=next((s.replace(' ','') for s in group if s.replace(' ','') in text.replace(' ','')),group[0])
        if label in STOP or label in WEAK or label.isdecimal():continue
        if len(group)>1:
            choices=tuple(t for t in group if len(t)>1)
            if choices:
                result[label]=choices
                used.update(choices)
    for term in re.findall(r'[a-zμ][a-zμ0-9]+|[一-鿿]{2,}',text):
        if term in STOP or term in WEAK or term in used:continue
        parts=[term] if term.isascii() or len(term)<=3 else [term[i:i+2] for i in range(len(term)-1)]
        for t in parts:
            if t not in WEAK and words(t) not in used and not re.search(r'[的是在和有了与及]',t):
                result.setdefault(t,(words(t),))
    entries=list(result.items())
    if len(entries)>26:entries=[entries[round(i*(len(entries)-1)/25)] for i in range(26)]
    return dict(entries)


def candidates(db,claim,terms_hint=''):
    groups=concepts(terms_hint or claim)
    terms=list(dict.fromkeys(t for g in groups.values() for t in g if t))[:85]
    if not terms:return []
    query=' OR '.join('"'+t+'"' for t in terms)
    sql="""SELECT s.*,p.identity FROM terms JOIN spans s ON terms.rowid=s.sid
        JOIN papers p ON p.id=s.rid JOIN lib.records r ON r.id=p.id AND r.digest=p.digest AND r.path=p.path
        WHERE terms MATCH ? AND r.pending=0 AND json_extract(r.info,'$.status')='已归档'
        ORDER BY rank LIMIT 240"""
    numbers=set(NUM.findall(claim))
    ranked=[]
    for order,row in enumerate(db.execute(sql,(query,))):
        raw=row['quote']
        hay=' '+words(raw)+' '
        hits=[label for label,variants in groups.items() if any(' '+v+' ' in hay for v in variants)]
        if not hits:continue
        same=numbers & set(NUM.findall(raw))
        # Don't match a long paragraph on one generic word or a number alone.
        if len(groups)>2 and len(hits)<2 and not same and not any(len(groups[h])>1 for h in hits):continue
        score=sum(2 if len(groups[t])>1 else 1 for t in hits)+min(len(same),2)*2+3/(1+order/5)
        if len(raw)<18:score-=1
        ranked.append((score,row,hits,numbers-same))
    out=[];seen=set()
    for _,r,keys,missing in sorted(ranked,key=lambda x:-x[0]):
        if r['identity'] in seen:continue
        doc=kb.safe_doc(db,r['rid'])
        hit=kb.cite(db,doc,r)
        if hit['measures'] and all(m['verdict']=='排除' for m in hit['measures']):continue
        try:
            page=kb.nearby(db,r['rid'],r['page'],r['sid'])
        except ValueError:
            continue
        if page['quote']!=r['quote']:continue
        paper=hit['paper']
        out.append(dict(rid=r['rid'],page=r['page'],sid=r['sid'],quote=r['quote'],offset=page['offset'],
                        title=paper['title'],venue=paper['venue'],year=paper['year'],doi=paper['doi'],
                        tag=hit['tag'],keys=keys[:6],missing=sorted(missing)[:6],
                        units=[v+' '+u for v,u in sorted(quantities(claim)-quantities(r['quote'])) if v not in missing][:6]))
        seen.add(r['identity'])
        if len(out)>=3:break
    from claim_review import assess
    for h in out:h['assessment']=assess(claim,h)
    return out


def match(state,text):
    claims=[part.strip() for part in SPLIT.split(text) if len(part.strip())>=2]
    if not claims:raise Problem('请先输入一段需要查证的文字。')
    with connect(state) as db:
        db.execute('BEGIN')
        rows=[dict(claim=q[:400],hits=candidates(db,q[:400])) for q in claims[:8]]
    return dict(claims=rows,partial=len(claims)>8 or any(len(q)>400 for q in claims[:8]))
