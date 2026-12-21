"""Page-local, extractive reading. All offsets point into the archived, normalized page text."""
import re
from collections import defaultdict

FIELDS={
    'question':'研究问题','novelty':'创新点','method':'实验与方法','finding':'关键结论','limit':'局限性'
}
SIGNALS={
    'question':r'\b(?:we (?:study|address|investigate|consider|explore|focus on)|aims? to|our goal|the problem of|remains? (?:a |an )?(?:open|challenge)|challenges?|bottlenecks?|difficult(?:y|ies)?|struggle|suffer from|urgent need|critical issue)\b|针对|旨在|面临|亟待|瓶颈|难以|存在.{1,18}问题|研究目的',
    'novelty':r'\b(?:(?:we|this (?:paper|work|study)|our work) (?:here |first |therefore |further |also |hereby |specifically |now )?(?:propose|introduce|present|develop|design|build|demonstrate|provide|devise|implement|report)s?|our (?:main |key )?contributions?|for the first time|we make the following|a novel)\b|本文.{0,35}(?:提出|设计|构建|引入|实现)|首次|提出了|主要贡献|创新点|本研究.{0,20}(?:提出|构建)',
    'method':r'\b(?:we (?:use|evaluate|implement|conduct|simulate|compare|test|train|measure|perform|employ|build|set|adopt|deploy)|simulation (?:setup|parameters|environment)|experiment(?:al)? (?:setup|settings|testbed)|test[ -]?bed|was (?:measured|evaluated|implemented)|our experiment|we have implemented)\b|仿真(?:设置|参数|环境|平台|采用)|实验(?:设置|参数|平台|环境|系统|装置|采用)|采用.{2,24}(?:验证|仿真|实验)|搭建|选取.{1,18}作为',
    'finding':r'\b(?:results? (?:show|demonstrate|indicate|suggest|reveal|confirm|illustrate)s?|we (?:find|found|observe|demonstrate|show|conclude|achieve|quantify)|outperform(?:s|ed)?|improves? (?:the|by)|reduces? (?:the|by)|experiments? (?:demonstrate|show)|our (?:approach|scheme|method|design) (?:achieves?|offers?))\b|结果.{0,8}(?:表明|显示|证明)|实验发现|研究发现|可以看出|与.{2,14}相比.{0,30}(?:提高|降低|减少|提升)',
    'limit':r'\b(?:a limitation of (?:our|this)|our (?:main |current )?limitations?|limitations? (?:of|to) (?:our|this)|our (?:work|approach|method|design|model|system|scheme|implementation|analysis|study|prototype) (?:is |has |does |can )?(?:limited|cannot|not |only |suffers|requires)|we (?:did not|do not|cannot|have not|are unable to|restrict (?:our|this)|only (?:consider|evaluate|focus|study|test))|beyond the scope of (?:this|our)|(?:we leave|we defer) .{0,70}future work)\b|(?:本文|本研究|所提方法|本系统).{0,30}(?:尚未|局限|未考虑|仅考虑|只考虑|没有考虑|仍存在|不足之处)|存在以下局限|有待进一步'
}
SIGNALS['question']+=r'|调制带宽.{0,10}限制|为了解决|受限于|研究现状|受限于.{1,20}带宽'
SIGNALS['novelty']+=r'|提出一种|\b(?:is|are) proposed (?:to|for|in this|and)\b'
SIGNALS['method']+=r'|经测试|介绍了.{2,38}(?:原理|技术)|by (?:simulating|experimentally|measuring)|we evaluated'
SIGNALS['finding']+=r'|传输速率达到|experiments? (?:prove|indicate|confirm)|experimental results|training efficiency|our results'
SIGNALS={k:re.compile(v,re.I) for k,v in SIGNALS.items()}
NOISE=re.compile(r'(?i)authorized licensed|downloaded on |restrictions apply|permission to make|copyright ©|personal use is permitted|creativecommons.org|@[\w.-]+\.\w|all rights reserved|http[s]?://|received \d+ |corresponding author|published by|申请学位|国家自然科学基金|学位论文原创性|版权所有')
REFS=re.compile(r'(?i)(?:^|\s)(?:REFERENCES|BIBLIOGRAPHY|参考文献)\s*[:：]?\s*(?=\[?\s*1[.\]、 ]|[A-Z]\.\s+[A-Z])')
HEAD=re.compile(r'(?i)\babstract\s*[.:\-–—]?\s+|摘\s*要\s*[:：]?\s*')
SEPARATOR=re.compile(r'[。！？；!?;]|(?<!\bFig)(?<!\bet al)(?<!\bi\.e)(?<!\be\.g)(?<!\b[A-Za-z])\.(?=\s|$)',re.I)
N=r'[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+−-]?\d+)?'
# A bare M, m, or s in a formula is ambiguous. Only accept supported number/unit pairs.
UNITS=[
('衰减系数',r'dB\s*/\s*(?:km|m)'),
('时延系数',r'(?:[μµunm]s)\s*/\s*km'),
('传输速率',r'(?:[kKMGTPE]?(?:bit|Bit|b|B)(?:ps|/s(?:ec)?|it/s)|[kKMGT]比特/秒)'),
('符号速率',r'(?:[kKMG]?Baud|[kKMG]Bd)'),
('频率',r'[GTMkK]?Hz|赫兹'),
('光功率',r'dB[mW]'),
('分贝值',r'dB'),
('时间',r'(?:p|n|μ|µ|u|m)s(?:ec)?|seconds?|毫秒|微秒|纳秒|秒|s'),
('长度',r'km|nm|[μµu]m|mm|cm|公里|千米|纳米|米|m'),
('单位速率功耗',r'(?:[kKmμµu]?W)/(?:[TMGk]?(?:b(?:it)?/s|bps))'),
('功率',r'[kKMmμµu]?W|瓦特|毫瓦'),
('能耗',r'[kKmunpfμµ]?J(?:/(?:bit|b))?|焦耳'),
('数据量',r'[KMGTk]i?[Bb](?:ytes?|its?)?|[Bb]ytes?|字节'),
('帧率',r'fps|FPS|帧/秒'),
('比例',r'[%％]'),
('数量',r'(?:GPUs?|ONUs?|servers?|nodes?|racks?|wavelengths?|channels?|个(?:节点|用户|波长|通道|服务器|数据中心))')]
UNIT_RE='|'.join('(?:'+p+')' for _,p in UNITS)
PARAM=re.compile(r'(?<![a-zA-Z0-9.,/+\-−^])(?P<value>'+N+r'(?:\s*(?:[–—~～至]|到|-(?=\s*\d)|\bto\b|\band\b)\s*'+N+r')?)\s*(?:[-‑–]|\[)?\s*(?P<unit>'+UNIT_RE+r')(?![a-zA-Z0-9/])')
NAMES=[
('传输速率',r'fiber link|link (?:capacity|rate|bandwidth)|per link|bandwidth of (?:each|the) link|链路|光纤容量','链路速率或容量'),
('传输速率',r'demand|request(?:ed)? bandwidth|带宽需求|请求带宽','带宽需求'),
('传输速率',r'throughput|吞吐','吞吐量'),('传输速率',r'upstream|上行','上行速率'),('传输速率',r'downstream|下行','下行速率'),
('时间',r'differential.delay|差分时延','差分时延'),('时间',r'reconfigur|switching (?:time|delay)|tuning time|重构|切换|调谐','重构或切换时间'),
('时间',r'scheduling|调度周期|调度间隔','调度时间'),('时间',r'arrival window|到达窗口','到达窗口'),
('时间',r'round.trip|\brtt\b|往返','往返时延'),('时间',r'propagation|传播','传播时延'),
('时间',r'latency|delay|时延|延迟','时延'),('时间',r'epoch|training time|训练时间','训练时间'),
('频率',r'bandwidth|带宽','频谱带宽'),('长度',r'wavelength|波长','波长'),('长度',r'reach|transmission distance|光纤|fiber|距离|length','距离或长度'),
('数据量',r'gradient|梯度','梯度数据量'),('数据量',r'message|消息','消息大小'),('数据量',r'buffer|缓存','缓存容量'),
('功率',r'consum|功耗','功耗'),('分贝值',r'loss|损耗','损耗'),('分贝值',r'\bsnr\b|信噪','信噪比')]
NAMES=[(kind,re.compile(p,re.I),name) for kind,p,name in NAMES]
SCENE=re.compile(r'\b(?:simulat\w*|assum\w*|experiment\w*|testbed|test bed|we (?:use|set|evaluate|consider|measure|employ)|when|under|given|if|for (?:each|a |the )|in (?:this|our)|topology|scenario|setup|prototype|configuration|baseline|Mininet|NS-3|performance evaluation)\b|仿真|实验|场景|假设|条件|设置|采用|当.{1,32}时|配置|测试|拓扑',re.I)
SETTING=re.compile(r'\b(?:set to|set at|we set|assum\w*|configured|default|randomly|uniformly|ranges? from|each|maximum capacity|parameters?|fixed|interval|threshold|bandwidth demand)\b|设为|设置|取值|假定|假设|阈值|参数|均匀分布',re.I)
RESULT=re.compile(r'\b(?:achiev|improv|reduc|increas|decreas|observ|measur|outperform|result|reach|obtain)\w*|提升|实验表明|实验结果|测得|降低|提高|减少|达到',re.I)
ARR=[(name,re.compile(regex)) for name,regex in UNITS]

def segments(page,text,last):
    stop=REFS.search(text)
    if stop:text=text[:stop.start()]
    if page>last*.45 and re.match(r'^.{0,135}?\[\s*\d+\]\s*[A-Z]\.',text) and len(re.findall(r'\[\s*\d+\]',text))>=3:return
    if page<=3:
        match=HEAD.search(text[:2300])
        if match and match.start()>25 and not re.search(r'\.\s+(?:We|The)\s',text[:match.start()]):
            text_start=match.end()
        else:text_start=0
    else:text_start=0
    pos=text_start
    ends=[m.end() for m in SEPARATOR.finditer(text,pos) if not (
          m.start()>0 and text[m.start()-1].isdigit() and text[m.start()]=='.'
          and re.match(r'\s+\d',text[m.end():m.end()+6]))]+[len(text)]
    for end in ends:
        start=pos
        pos=end
        while start<end:
            finish=min(end,start+550)
            if finish<end:
                space=text.rfind(' ',start+335,finish)
                if space!=-1:finish=space
            raw=text[start:finish]
            q=raw.strip()
            a=start+len(raw)-len(raw.lstrip())
            start=finish
            if len(q)<12 or NOISE.search(q) or len(re.findall(r'[A-Za-z\u4e00-\u9fff]',q))<7:continue
            if re.match(r'^\[\d+\].*(?:vol\.|pp\.|Proc\.|et al\.)',q) or q.count('doi:')>0:continue
            yield a,q

def quantities(q,prev=''):
    if len(q)>490 or re.search(r'(?:\d{4}\s*,\s*(?:vol\.|pp\.)|ISBN|©|https?://)',q,re.I):return
    if re.search(r'(?i)\b(?:vol\.?|conf\.?|pp\.)\s*(?:\(|\d).{0,85}\[\d+\]|\[\d+\].{0,90}(?:19|20)\d\d.{0,160}(?:proc\.|conf\.|journal|vol\.)',q):return
    matches=list(PARAM.finditer(q))
    if not matches or len(matches)>6:return
    for m in matches:
        val,u=m['value'],m['unit']
        if 'and' in val and not re.search(r'between\s*$',q[:m.start()],re.I):
            val=val.split('and')[-1].strip()
        if u in ('s','m') and not re.search(r'time|second|duration|period|length|distance|fiber|delay|latency|interval|时延|时间|距离|长度',q,re.I):continue
        if u in ('s','m') and re.match(r'\s+of\b',q[m.end():],re.I):continue
        if u in ('nm','mm','km','μm','m','cm') and re.match(r'\s*[²³]| ?[23]\s*(?:的|[,;，。])',q[m.end():]):continue
        if u in ('J','W') and not re.search(r'energy|power|consum|watt|joule|功耗|功率|能耗|能量',q,re.I):continue
        if re.search(r'[\ue000-\uf8ff]',q) or re.search(r'\d[ .]\s+$',q[:m.start()]):continue
        if re.search(r'(?:[/×]\s*10\s*|\d\.\s+)$',q[:m.start()]):continue
        if val.startswith(('−','-')) and u not in ('dBm','dB','dBW'):continue
        if re.search(r'(?:10\s*[×x]\s*10|10\s*[\-−^])\s*$',q[:m.start()]):continue
        if u=='%' and len(q)<28:continue
        direct=m.group()
        if val!=m['value']:direct=direct[direct.rfind(val):]
        kind=next(k for k,p in ARR if p.fullmatch(u))
        if kind=='长度' and u in ('km','千米','公里'):name='传输距离或长度'
        elif kind=='数量':name=u
        else:name=kind
        nearby=q[max(0,m.start()-68):m.end()+32]
        pos=min(68,m.start())
        choices=[(min(abs(found.start()-pos),abs(found.end()-pos)),label)
                for group,pattern,label in NAMES if group==kind for found in pattern.finditer(nearby)]
        if choices:name=min(choices)[1]
        condition=q if SCENE.search(q) or SETTING.search(q) else (prev if 15<len(prev)<335 and SCENE.search(prev) else '')
        role='设置或约束' if SETTING.search(q) else '结果或测量' if RESULT.search(q) else '用途待核'
        if re.search(r'\[\d+(?:,\s*\d+)*\]',q):role='含文献引用'
        if len(matches)>3 or re.search(r'\b(?:fig\.|table [iv\d])|表\s*\d|图\s*\d',q,re.I):role='图表或多值'
        if len(matches)>1 and re.search(r'\b(?:but|while|whereas|respectively)\b|分别|相比',q,re.I):role='对照或多值'
        if re.search('袁|遥|冤',q) and len(re.findall('[袁遥冤]',q))>=3:role='编码待核'
        if kind=='时间' and re.search(r'prototype switch|重构|reconfigur',q,re.I) and 'prototype switch' in q and 'reconfiguration' in q:name='重构或切换时间'
        yield dict(name=name,kind=kind,value=val,unit=u,literal=direct,role=role,condition=condition)

def choose(spans,last):
    candidates=defaultdict(list)
    for x in spans:
        q=x['quote']
        if not 26<=len(q)<=450 or q.count('=')>2 or len(re.findall(r'\b\d+\b',q))>16:continue
        if re.search(r'^(?:Fig\.|Table |Figure |\[\d+\])',q,re.I):continue
        for key,signal in SIGNALS.items():
            hit=signal.search(q)
            if not hit:continue
            score=4+int(60<len(q)<260)+2*(hit.start()<50)+min(2,len(signal.findall(q)))
            if key in ('question','novelty'):
                score+=4*(x['page']<=2)+int(bool(re.search(r'our|we |this (?:paper|work)|本文|我们',q,re.I)))
                if key=='novelty':score+=3*bool(re.search(r'we (?:propose|present|introduce|design)|this paper|本文|提出了',q,re.I))
            elif key=='method':
                score+=4*bool(SCENE.search(q))+2*(x['page']>1)+int(bool(x['amounts']))
            elif key=='finding':
                score+=3*bool(RESULT.search(q))+2*(x['page']>last*.5)+4*bool(x['amounts'])
            else:score+=2*(x['page']>last*.5)
            if re.search(r'\[\d+\]',q):score-=3
            candidates[key].append((score,x))
    cards={}
    used=set()
    for key in ('limit','novelty','method','finding','question'):
        pool=sorted(candidates[key],key=lambda t:-t[0])
        cards[key]=[]
        for score,x in pool:
            if x['quote'] in used:continue
            cards[key].append(x['sid'])
            used.add(x['quote'])
            if len(cards[key])==2:break
    return {key:cards[key] for key in FIELDS}
