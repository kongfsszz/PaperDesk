"""Local multilingual retrieval. Neither paper content nor user questions leave the machine."""
import csv,math,sys,sqlite3,os,json,re,time,hashlib,collections,contextlib
from pathlib import Path
from research_index import STATE,HOME,VERSION,words,norm,compact,connect,stats,build,current
from reading_extract import FIELDS,SETTING,RESULT

# Each line represents one concept. Multiword forms are matched as phrases.
SYNONYMS="""光开关|光交换机|光交换|optical switch|optical switches|optical switching|optical circuit switch|optical circuit switches|ocs|rotor switch
重构时间|切换时间|调谐时间|重配置时间|重构时延|切换时延|重配置|重构|reconfiguration time|reconfiguration speed|reconfiguration delay|switching time|switching speed|tuning time|reconfiguration
链路带宽|链路速率|链路容量|link bandwidth|link capacity|link speed|link rate|per link|fiber link|光纤链路
带宽需求|bandwidth demand|bandwidth requirement|bandwidth requests
带宽|bandwidth|capacity|容量
光纤衰减系数|光纤衰减|衰减系数|光纤损耗|fiber loss|fiber attenuation|attenuation coefficient|attenuation|db/km
传播时延|传播延迟|传输延迟|propagation delay|propagation latency|propagation time
差分时延|时延差|differential delay|delay difference
时延|延迟|latency|delay
往返时延|rtt|round trip time|round trip delay
调度周期|调度间隔|scheduling interval|scheduling period|scheduling every|scheduling window
传输距离|传输长度|光纤长度|传输范围|传输距离|reach|distance|length|公里|km
数据中心|datacenter|datacenters|data center|data centers|dcn
跨数据中心|跨地域|广域网|geo distributed|inter dc|inter datacenter|cross datacenter|wide area
无源光网络|pon|passive optical network|p o n
光网络单元|onu|onus|optical network unit
光线路终端|olt|optical line terminal
光网络|optical network|optical networks
光功率|optical power|received power|launch power|dbm
速率|data rate|line rate|bit rate|rate|gbps|gb/s|gbit/s
波长|wavelength|wavelengths
发射功率|发射光功率|transmit power|transmitted power|launch power
发射机|发射器|transmitter
接收机灵敏度|接收灵敏度|receiver sensitivity|sensitivity
误码率|误比特率|ber|bit error rate|bit error ratio
信噪比|snr|signal to noise ratio
分光比|split ratio|splitting ratio
波分复用|wdm|wavelength division multiplexing
分布式训练|分布式机器学习|分布式深度学习|distributed training|distributed learning|distributed deep learning|distributed machine learning|distributed dnn|llm training
集合通信|集体通信|collective communication|collectives|allreduce|all reduce|allgather|all gather
网络编码|network coding|network coded|networkcoding
全光|all optical|alloptical
梯度|gradient|gradients
消息大小|消息长度|message size|message sizes
能耗|功耗|能源消耗|power consumption|energy consumption|energy cost|power model|energy efficiency|energy
吞吐量|吞吐率|throughput
流完成时间|flow completion time|fct
光放大器|掺铒光纤放大器|edfa|amplifier
网络拓扑|拓扑|topology|topologies
可见光通信|visible light communication|vlc
卫星|satellite|satellites
低轨卫星|leo|low earth orbit
全息|holographic|holography
虚拟现实|virtual reality|vr
语义通信|semantic communications|semantic communication
边缘计算|edge computing|mec
确定性网络|deterministic networking|detnet|tsn
强化学习|reinforcement learning|drl
大语言模型|大模型|llm|llms|large language model
训练时间|training time|time to train
丢包率|packet loss|packet loss rate
频率|frequency
仿真参数|参数设置|仿真设置|simulation parameters|simulation setup|we set|we assume
实验方法|实验环境|测试平台|experimental setup|testbed|we evaluate|we implement
局限性|局限|limitations|future work|we do not
gbps|gb/s|gbit/s
mbps|mb/s|mbit/s
微秒|μs|us|microseconds
毫秒|ms|milliseconds
纳秒|ns|nanoseconds
公里|千米|km"""
GROUPS=[tuple(dict.fromkeys(x.split('|'))) for x in SYNONYMS.splitlines()]
SKIP=set('what how which the are is a an this for with as by in of does do can for used use to from and papers paper that have many compare between find tell me about on at research methods values parameter parameters typical give'.split())
STOP_ZH=re.compile('请帮我|请问|帮我|找出|哪些|文献|文章|论文|原文|参数值|参数|通常|一般|具体|研究|里面|采用了|采用|设置为|设置|设定|是多少|多少|多大|有没有|比较|对比|不同|有什么|怎么|如何|使用|情况|取值|可以|给出|证据|来源|查找|检索|依据|涉及|分别|介绍|请|对应|条件|问题|模型中|了|的|中|在|和|与|及|或|下|为|是|有|到|从|用|按|等|查')
REQUEST_WORDS=re.compile(
    '我的个人文献知识库|我的文献库|个人知识库|知识库|论文库|文献库|资料库|帮我|麻烦|请你|给我|明确|提供|告诉我|举例|列出|展示|显示|附上|列举|同时|包括|对应|标注|标出|指出|'
    '具体数值|参数值|仿真条件|使用条件|实验条件|适用条件|实验场景|数据来源|第几页|所在页|页码|原句|出处|原话|哪一页|原始文献|引文|引用|证据|参考文献|单位|关键结论|相关内容|'
    '适用范围|典型值|典型|常用|大概|一般|分别|大约|如何选择|哪些|几个|有没有|相关|曾经|用到了|用过|用了|采用过|一下|哪篇|哪几篇|到底|需要|设定为|设成|查阅|找一下|对照')
def concepts(q):
    q=norm(q)
    q=REQUEST_WORDS.sub(' ',q)
    out=[]
    def add(iterable):
        group=tuple(dict.fromkeys(t for t in (words(a) for a in iterable) if t))
        if group and group not in out:out.append(group)
    for word,group in sorted(((t,g) for g in GROUPS for t in g if re.search('[一-鿿]',t)),key=lambda x:-len(x[0])):
        if word in q:add(group);q=q.replace(word,' ')
    for part in re.findall(r'[\u3400-\u9fff]+|[a-zμ]+[a-zμ0-9]*|\d+(?:\.\d+)?',q):
        if re.match('[一-鿿]',part):
            for t in STOP_ZH.split(part):
                if len(t)>1:add([t])
        elif part not in SKIP:
            candidates=[g for g in GROUPS if part in g]
            narrow={'allreduce','allgather','gpu','gbps','mbps','km','edfa','onu','olt','pon'}
            if part in ('allreduce','allgather'):add([part,'all '+part[3:]])
            elif part in ('gbps','mbps','km'):add(candidates[-1])
            elif part in narrow or not candidates:add([part])
            else:add(candidates[0])
    return out[:12]

def safe_doc(db,rid):
    r=db.execute('''SELECT p.* FROM papers p JOIN lib.records r ON p.id=r.id AND r.path=p.path
                    AND r.digest=p.digest WHERE p.id=? AND r.pending=0''',(rid,)).fetchone()
    if not r:raise ValueError('未找到当前文献，请刷新索引')
    return r

def view(r):
    meta=json.loads(r['meta'])
    return dict(id=r['id'],title=meta['title'],zh=meta['zh'],venue=meta['venue'],year=meta['year'],
                topic=meta['topic'],file=r['path'],format=meta['kind'],indexed=r['pages'],
                doi=meta['doi'],note=meta['reason'],doiNote=meta['verified'],pages=meta['pages'])

def resolved(db,rid,root=HOME):
    r=safe_doc(db,rid)
    path=(root/r['path']).resolve(strict=True)
    if (not path.is_relative_to(root/'论文库') or path.suffix.lower() not in ('.pdf','.caj')
        or path!=root/r['path'] or not path.is_file()):raise ValueError('归档路径异常')
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    if h.hexdigest()!=r['digest']:raise ValueError('文件已变化，不能按旧页码引用')
    return path

def note_key(d,s,m):
    return hashlib.sha256(compact([d['digest'],s['page'],s['offset'],s['quote'],m['literal'],m['name']]).encode()).hexdigest()

def features(db,p,s,with_notes=True):
    out=[]
    for m in db.execute('SELECT * FROM measures WHERE sid=? ORDER BY mid',(s['sid'],)):
        result=dict(m)
        key=note_key(p,s,m)
        marked=db.execute('select verdict,note from reviews where key=?',(key,)).fetchone() if with_notes else None
        result.update(key=key,verdict=marked[0] if marked else '待核',note=marked[1] if marked else '')
        out.append(result)
    return out

def cite(db,p,s,doc=True):
    meta=json.loads(p['meta'])
    tag='原文摘录'
    if 'OCR' in meta['extraction'] or meta['kind']=='CAJ' or re.search('[\ue000-\uf8ff]',s['quote']):tag='识别文本 · 核对版面'
    if re.search('[袁冤遥]{1}',s['quote']) and len(re.findall('[袁冤遥]',s['quote']))>=3:tag='文本编码待核'
    out=dict(sid=s['sid'],page=s['page'],offset=s['offset'],quote=s['quote'],rid=p['id'],tag=tag,
             measures=features(db,p,s))
    if doc:out['paper']=view(p)
    return out

def overview(db):
    from author_index import cached
    authors=cached(db,attached=True)
    result=stats(db)
    papers=[]
    for x in db.execute('SELECT p.*,coalesce(n,0) AS n FROM papers p LEFT JOIN (select rid,count(*) AS n from measures group by rid) q ON p.id=q.rid ORDER BY p.id'):
        d=view(x)
        d.update(authors.get(d['id'],{}))
        d.update(n=x['n'],sections=sum(bool(a) for a in json.loads(x['card']).values()))
        papers.append(d)
    result['list']=papers
    result['kinds']=[dict(x) for x in db.execute('SELECT kind,count(*) AS n FROM measures GROUP BY kind ORDER BY n DESC')]
    # Historical notes follow a paper when restored, but no longer count as live evidence.
    checked={r[0] for r in db.execute("SELECT key FROM reviews WHERE verdict='已核'")}
    result['reviewed']=0
    if checked:
        for m in db.execute("""SELECT p.digest,s.page,s.offset,s.quote,m.literal,m.name FROM measures m
                            JOIN spans s USING(sid) JOIN papers p ON p.id=s.rid"""):
            if note_key(m,m,m) in checked:result['reviewed']+=1
    return result

def paper(db,rid):
    p=safe_doc(db,rid)
    meta=json.loads(p['meta'])
    fields={}
    for k,ids in json.loads(p['card']).items():
        fields[k]=[cite(db,p,db.execute('SELECT * FROM spans WHERE sid=? AND rid=?',(i,rid)).fetchone(),False) for i in ids]
    extra=db.execute('SELECT answer FROM readings WHERE key=?',(p['digest']+VERSION,)).fetchone()
    return dict(paper=view(p),fields=fields,labels=FIELDS,summary=meta['summary'],basis=meta['summaryBasis'],
                keywords=meta['keywords'],extraction=meta['extraction'],analysis=json.loads(extra[0]) if extra else None,
                params=db.execute('SELECT count(*) FROM measures WHERE rid=?',(rid,)).fetchone()[0])

def nearby(db,rid,n,sid=None):
    p=safe_doc(db,rid)
    r=db.execute('SELECT text FROM reading_pages WHERE record=? AND page=?',(rid,n)).fetchone()
    if not r:raise ValueError('此页没有可读索引，请查原文件')
    s=db.execute('SELECT * FROM spans WHERE sid=? AND rid=? AND page=?',(sid,rid,n)).fetchone()
    if sid is not None and not s:raise ValueError('证据编号和页面不一致')
    if s and r[0][s['offset']:s['offset']+len(s['quote'])]!=s['quote']:raise ValueError('页内偏移已变化，请刷新索引')
    return dict(paper=view(p),page=n,text=r[0],offset=s['offset'] if s else 0,quote=s['quote'] if s else '')

def grade(db,mid,key,verdict,note):
    if verdict not in ('已核','待核','排除') or not isinstance(note,str) or len(note)>450:raise ValueError('无效的复核标记')
    m=db.execute('select * from measures where mid=?',(mid,)).fetchone()
    if not m:raise ValueError('该参数已变化')
    s=db.execute('select * from spans where sid=?',(m['sid'],)).fetchone()
    p=safe_doc(db,s['rid'])
    if key!=note_key(p,s,m):raise ValueError('请刷新后重试')
    with db:db.execute('INSERT OR REPLACE INTO reviews VALUES(?,?,?,?)',(key,verdict,note,int(time.time())))
    return dict(verdict=verdict,note=note)

def in_group(hay,g):
    return any((' '+a+' ') in hay for a in g)
def txt_index(t):return ' '+words(t)+' '
def search(db,q,limit=10,rid=0,topic='',distinct=True,parameter=False,kind='',unit='',verdict='',skip=0,role='',*,allowed=None):
    """Rank sentences, not entire documents. Metadata may supply topic, never the quoted evidence."""
    q=q.strip()[:350]
    groups=concepts(q)
    limit=max(1,min(limit,100));skip=max(0,skip)
    if not parameter and not q:raise ValueError('请输入研究问题')
    if q and not groups and q not in ('%','％'):return []
    docs={r['id']:r for r in db.execute('SELECT * FROM papers')
          if (allowed is None or r['id'] in allowed) and (not rid or rid==r['id'])
          and (not topic or json.loads(r['meta'])['topic']==topic)}
    if not docs:return []
    hints={};optical=set()
    for i,r in docs.items():
        d=json.loads(r['meta'])
        t=txt_index(' '.join([d['title'],d['zh'],d['topic'],' '.join(d['keywords'] or [])]))
        hints[i]={b for b,g in enumerate(groups) if in_group(t,g)}
        if ' optical ' in t:
            optical.add(i)
            hints[i].update(b for b,g in enumerate(groups) if 'optical switch' in g and re.search(r'\b(?:switch|switches|switching|ocs)\b',t))
    if parameter:
        filters=[];vals=[]
        for k,v in (('m.rid',rid),('m.kind',kind),('m.unit',unit),('m.role',role)):
            if v:filters.append(k+'=?');vals.append(v)
        sql='SELECT s.*,m.mid,m.name,m.kind,m.unit,m.role,m.value,m.literal FROM measures m JOIN spans s USING(sid)'
        if filters:sql+=' WHERE '+' AND '.join(filters)
        data=db.execute(sql,vals)
    else:
        query=' OR '.join('"'+a+'"' for g in groups for a in g)
        if not query:return []
        sql='SELECT s.* FROM terms JOIN spans s ON s.sid=terms.rowid WHERE terms MATCH ?'
        vals=[query]
        if rid:sql+=' AND s.rid=?';vals.append(rid)
        data=db.execute(sql+' ORDER BY rank LIMIT 8500',vals)
    candidates=[];seen=collections.Counter();inpaper=collections.defaultdict(set)
    primary=set()
    for pattern,mapped in (
        (r'衰减|db/km|attenuation','衰减系数'),
        (r'重构|切换|时延|延迟|调度周期|调度间隔|时间|reconfigur|latency|delay|μs|微秒|毫秒','时间'),
        (r'传输距离|传输长度|距离|波长|reach|公里|光纤长度','长度'),
        (r'带宽|速率|吞吐|gbps|gb/s|bandwidth|link rate','传输速率'),
        (r'功耗|能耗|energy|power consumption','功率'),
        (r'能量|能耗|energy','能耗'),
        (r'频率|ghz|mhz','频率'),
        (r'光功率|灵敏度|dbm','光功率'),
        (r'损耗|信噪比|snr','分贝值'),
        (r'消息大小|消息长度|message size|梯度','数据量')):
        if re.search(pattern,q,re.I):primary.add(mapped)
    indicates_param=parameter or re.search('多少|取值|多大|参数|设定|设置|多长|是多少|数值|微秒|单位|gbps|how (?:much|long|many)',q,re.I)
    reviews={x['key']:x['verdict'] for x in db.execute('SELECT key,verdict FROM reviews')} if parameter else {}
    for x in data:
        i=x['rid']
        if i not in docs:continue
        if parameter and verdict and reviews.get(note_key(docs[i],x,x),'待核')!=verdict:continue
        quote=x['quote']
        if q and not groups and q not in quote:continue
        if groups:
            t=txt_index(quote+(' '+x['name']+' '+x['kind'] if parameter else ''))
            matches={b for b,g in enumerate(groups) if in_group(t,g)}
            if i in optical and ' prototype switch ' in t:
                matches.update(b for b,g in enumerate(groups) if 'optical switch' in g)
            if not matches:continue
            seen.update(matches)
            inpaper[i].update(matches)
        else:matches=set()
        candidates.append((x,matches))
    required={j for j,g in enumerate(groups) if len(g)==1 and re.match(r'^[a-z0-9μ]+$',g[0]) and g[0] not in ('data','time','network','rate','used','results','delay','link','over','per','each','study','power','test','value','method','change','upper','lower')}
    weights=[min(3,1+math.log((len(candidates)+1)/(seen[j]+1))*.37) for j in range(len(groups))]
    verified={r['key'] for r in db.execute("SELECT key from reviews where verdict='已核'")}
    relevant_verified=set()
    if verified and not parameter and candidates:
        eligible=compact([x['sid'] for x,match in candidates])
        for item in db.execute("""SELECT s.rid,s.page,s.offset,s.sid,s.quote,m.literal,m.name
                FROM spans s JOIN measures m USING(sid)
                WHERE s.sid IN (SELECT value FROM json_each(?))""",(eligible,)):
            if note_key(docs[item['rid']],item,item) in verified:relevant_verified.add(item['sid'])
    rank=[]
    measures=collections.defaultdict(set)
    if not parameter and candidates:
        for sid,klass in db.execute('select sid,kind from measures'):measures[sid].add(klass)
    for x,match in candidates:
        i=x['rid'];paperhint=hints[i]-match
        relevant=match|paperhint
        extra={j for j in inpaper[i]-relevant if groups[j][0] in ('gpu','pon','onu','olt','allreduce','allgather','edfa','llm')}
        relevant|=extra
        if required and not required.issubset(relevant):continue
        if len(groups)>=2 and len(relevant)<math.ceil(len(groups)*.6):continue
        if len(groups)==2 and len(match)==0:continue
        if extra and not any(j not in required for j in match):continue
        quote=x['quote']
        score=10*sum(weights[j] for j in match)+6*sum(weights[j] for j in paperhint)
        if q and norm(q) in norm(quote):score+=4
        kinds={x['kind']} if parameter else measures.get(x['sid'],set())
        if indicates_param and kinds:score+=5
        if x['sid'] in relevant_verified:score+=6
        if primary and kinds:
            if primary.intersection(kinds):score+=11
            else:score-=5
        if parameter and reviews.get(note_key(docs[i],x,x))=='已核':score+=4
        if re.search(r'\bbut assume\b|assumed in|measured .*whereas|实验.{1,25}假设',quote,re.I):score+=14
        if primary and primary.intersection(kinds) and SETTING.search(quote):score+=3
        if 'optical switch' in [v for g in groups for v in g] and 'prototype switch' in quote:score+=6
        if SETTING.search(quote):score+=2
        if RESULT.search(quote):score+=1.4
        if re.search(r'\b(?:but|whereas|assume|prototype|testbed|we set|measured)\b|仿真|设置|实验',quote,re.I):score+=1.8
        if re.search(r'\[\s*\d+\s*\]|^fig\.|^table|^图',quote,re.I):score-=2
        if len(quote)>360 or len(quote)<30:score-=5
        if re.search(r'\bTable \d|表\s*\d+|^[^一-鿿a-zA-Z]{2}',quote):score-=4
        if 'OCR' in docs[i]['meta'] or re.search('[\ue000-\uf8ff]',quote):score-=4
        if parameter:
            if x['role'] in ('设置或约束','结果或测量'):score+=1
            if x['name'] in q:score+=7
            if not q:score=4 if reviews.get(note_key(docs[i],x,x))=='已核' else 0
        rank.append((-score,x['sid'],x))
    rank.sort(key=lambda t:(t[0],t[1]))
    hits=[];identities=set();perdoc=collections.Counter();n=0
    for neg,_,x in rank:
        d=docs[x['rid']]
        if distinct and d['identity'] in identities:continue
        if not parameter and not rid and perdoc[d['id']]>=3:continue
        hit=cite(db,d,x)
        if parameter:
            item=next(m for m in hit['measures'] if m['mid']==x['mid'])
            if verdict and item['verdict']!=verdict:continue
            hit['measures']=[item]
        else:
            hit['measures']=[m for m in hit['measures'] if m['verdict']!='排除']
            if not hit['measures'] and x['sid'] in measures:continue
        identities.add(d['identity']);perdoc[d['id']]+=1
        n+=1
        if n<=skip:continue
        hit['ref']='E'+str(n)
        hits.append(hit)
        if len(hits)>=limit:break
    return hits

def validate(db):
    broken=0;items=0
    cursor=db.execute('''SELECT s.sid,s.rid,s.page,s.offset,s.quote,t.text FROM spans s
        LEFT JOIN reading_pages t ON t.record=s.rid AND t.page=s.page ORDER BY s.rid,s.page''')
    for sid,rid,n,a,q,text in cursor:
        if not text or text[a:a+len(q)]!=q:broken+=1
        items+=1
    badunits=db.execute('''SELECT count(*) FROM measures m JOIN spans s USING(sid)
        WHERE instr(s.quote,m.literal)=0 OR instr(m.literal,m.value)=0 OR instr(m.literal,m.unit)=0''').fetchone()[0]
    return dict(spans=items,missing=broken,unmatched_units=badunits)

def excel_safe(v):
    if isinstance(v,str) and v.lstrip().startswith(('=','+','@','-')):return "'"+v
    return v

def export(db,out):
    docs={r['id']:r for r in db.execute('select * from papers')}
    reviews={m['key']:m for m in db.execute('select * from reviews')}
    count=0
    tmp=out.with_suffix('.csv.part')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['文献编号','中文题名','原题','发表年（题录）','刊会（题录）','方向','参数名（自动）','量纲分类','数值原样','单位原样','原始表达','类型（待核）','场景线索（原文）','所在文件页','页内原句（解析文本）','文本识别','人工复核','注记','归档路径','SHA256','页内字符位置'])
        for row in db.execute('SELECT m.*,s.page,s.offset,s.quote FROM measures m JOIN spans s USING(sid) ORDER BY m.mid'):
            d=docs[row['rid']]
            t=json.loads(d['meta'])
            mark=reviews.get(note_key(d,row,row))
            writer.writerow([excel_safe(v) for v in [row['rid'],t['zh'],t['title'],t['year'],t['venue'],t['topic'],
                row['name'],row['kind'],row['value'],row['unit'],row['literal'],row['role'],row['context'] or '待核',
                row['page'],row['quote'],t['extraction'] or t['kind'],mark['verdict'] if mark else '待核',
                mark['note'] if mark else '',str(out.parent.parent/d['path']),d['digest'],row['offset']]])
            count+=1
    os.replace(tmp,out)
    return count
