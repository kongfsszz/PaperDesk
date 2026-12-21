"""Offline topic matching and constrained folder names shared by both archiving modes."""
from contextlib import closing
import re
import sqlite3
import unicodedata
from pathlib import Path
from collections import defaultdict

UNKNOWN='方向待核'
DEFAULTS={
    '光网络':'光网络|光传送|光互连|光交换|optical network|optical networks|optical switching|optical transport|optical interconnect|optical datacenter|WDM|OTN|fgOTN|ROADM|OXC|optical switch|optical switches',
    '光接入与PON':'光接入|无源光网络|光线路终端|PON|GPON|EPON|FTTH|ONU|ONUs|passive optical|optical access',
    '光通信与器件':'光通信|光纤|光子学|激光器|相干光|光调制|光电器件|photonics|optical communication|optical communications|optical fiber|optical fibre|coherent optical|laser|lasers|modulator|EDFA',
    '全息与多模态':'全息|触觉|多模态|元宇宙|holographic|holography|metaverse|multimodal|multi modal|haptic|haptics|tactile|cross modal',
    '分布式训练与算力网络':'分布式训练|分布式学习|算力网络|集合通信|distributed learning|distributed training|distributed deep learning|distributed machine learning|federated learning|collective communication|allreduce|all reduce|allgather|all gather|gpu cluster|distributed llm training',
    '卫星网络':'卫星|星地|satellite|satellites|non terrestrial|space based|LEO',
    '网络编码':'网络编码|network coding|network coded',
    '语义通信':'语义通信|语义传输|semantic communication|semantic communications|semantic transmission',
    '边缘计算与推理':'边缘计算|边缘推理|edge computing|edge inference|mobile edge|MEC',
    '无线通信':'无线通信|移动通信|无线接入|wireless|cellular network|cellular networks|5G|6G|radio access|MIMO',
    '智能体与大模型':'智能体|大模型|大语言模型|agentic|LLM|LLMs|large language model|large language models|multi agent',
    '机器学习':'机器学习|深度学习|神经网络|强化学习|machine learning|deep learning|neural network|neural networks|reinforcement learning',
    '计算机视觉':'计算机视觉|图像分割|目标检测|视频理解|computer vision|image segmentation|object detection|image classification|visual tracking',
    '确定性网络':'确定性网络|时间敏感网络|deterministic networking|DetNet|time sensitive networking|TSN',
    '可见光通信':'可见光通信|可见光通讯|visible light communication|visible light communications|LiFi',
    '网络系统与协议':'网络协议|数据中心网络|拥塞控制|路由协议|network protocol|congestion control|datacenter network|data center network|TCP|QUIC|ethernet',
    '网络安全':'网络安全|信息安全|入侵检测|network security|cybersecurity|intrusion detection',
    '通感一体化':'通感一体|通信感知一体|integrated sensing and communication|ISAC',
    '生物学':'生物学|生物多样性|分子生物|生物信息|生物科学|生态学|植物学|植物生长|植物群落|生态系统|动物学|细胞生物|基因组|遗传学|蛋白质|光合作用|物种多样性|进化生物|biological|biology|biologist|bioinformatics|botany|biodiversity|photosynthesis|ecology|ecological|ecosystem|ecosystems|genomics|genetics|cell biology|molecular biology|plant growth|flowering|species richness|plant diversity|plants|genome|genomes|protein|proteins|gene expression',
    '医学与健康':'临床|医学|疾病|诊疗|患者|公共卫生|clinical|medical|patients|public health|diagnosis|epidemiology',
    '物理学':'物理学|量子力学|粒子物理|凝聚态|quantum mechanics|particle physics|condensed matter|astrophysics',
    '化学':'化学|催化剂|有机合成|催化反应|chemistry|catalysis|chemical reaction|catalysts',
    '材料科学':'材料科学|纳米材料|复合材料|二维材料|materials science|nanomaterials|composite materials|perovskite',
    '环境科学':'环境科学|气候变化|碳排放|水污染|空气质量|climate change|carbon emissions|environmental science|air quality',
    '能源与电力':'光伏|风力发电|电力系统|锂电池|太阳能电池|power systems|photovoltaic|lithium ion battery|solar cells|wind power',
    '数学':'数论|几何学|微分方程|拓扑学|number theory|differential equations|algebraic geometry',
    '心理学':'心理学|认知心理|心理健康|psychology|psychological|mental health',
    '经济与管理':'经济学|宏观经济|企业管理|经济增长|economics|econometrics|economic growth',
    '教育学':'教育学|课堂教学|教育研究|学习成效|educational research|pedagogy',
    '跨学科研究':'跨学科|interdisciplinary',
}
TOPICS=tuple(DEFAULTS)
ALIASES={'生物':'生物学','生命科学':'生物学','生物科学':'生物学','生物学研究':'生物学','biology':'生物学','生态学':'生物学',
         '人工智能与机器学习':'机器学习','通信与光网络':'光网络','医学':'医学与健康','光接入与pon':'光接入与PON',
         '光接入网':'光接入与PON','光通信':'光通信与器件','计算机网络':'网络系统与协议'}

def topic_name(value):
    if not isinstance(value,str):return ''
    label=unicodedata.normalize('NFKC',value).strip()
    label=ALIASES.get(label.casefold(),label)
    # Exactly one ordinary directory component. Never interpret a model response as a path.
    if not re.fullmatch(r'[A-Za-z0-9一-鿿][A-Za-z0-9一-鿿·&+ -]{0,22}[A-Za-z0-9一-鿿+]',label):return ''
    if not re.search('[一-鿿]',label) or label in {'待确认','未分类','其他','未知','不确定','论文库','重复下载','论文回收站','运行数据','未识别'}:return ''
    return label

def custom_rules(text):
    if not isinstance(text,str) or len(text)>7000:raise ValueError('自定义规则总长最多 7000 字。')
    rules={}
    for n,line in enumerate(text.splitlines(),1):
        if not line.strip():continue
        parts=re.split(r'[=:：＝]',line,maxsplit=1)
        name=topic_name(parts[0])
        keys=list(dict.fromkeys(v.strip() for v in re.split('[,，、;；|]',parts[-1]) if v.strip()))
        if len(parts)!=2 or not name or name==UNKNOWN or not keys or len(keys)>40 or any(len(x)>60 or not re.search('[一-鿿a-zA-Z0-9]',x) for x in keys):
            raise ValueError(f'请检查第 {n} 行。示例：天文学 = 星系, 恒星, galaxy。分类名为 2–24 字，须含中文。')
        if name in rules:raise ValueError(f'请把第 {n} 行的同名分类合并。')
        rules[name]=keys
    if len(rules)>50:raise ValueError('最多自定义 50 个分类。')
    return rules

def catalog(state,custom=''):
    labels=list(TOPICS)+list(custom_rules(custom))
    dbpath=Path(state)/'目录.sqlite3'
    if dbpath.is_file():
        with closing(sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            labels.extend(topic_name(x[0]) for x in db.execute("SELECT DISTINCT json_extract(info,'$.topic') FROM records WHERE pending=0"))
    return tuple(dict.fromkeys(x for x in labels if x and x!=UNKNOWN))

def fold(t):
    s=unicodedata.normalize('NFKC',t or '').casefold()
    return re.sub(r'[\s\-‐‑–—_/]+',' ',s).strip()

def matches(word,text):
    key=fold(word)
    if not key:return False
    if key not in text:return False
    if re.search('[一-鿿]',key):return True
    return bool(re.search(r'(?<![a-z0-9])'+re.escape(key)+r'(?![a-z0-9])',text))

def local(row,extra=''):
    title=(row.get('title') or '').strip()
    if not title:raise ValueError('缺少原文题名。')
    title_text=fold(title)
    abstract=fold(row.get('abstract','')[:4200])
    scores=defaultdict(int);evidence=defaultdict(list)
    for custom,pairs in ((False,((name,words.split('|'))for name,words in DEFAULTS.items())),
                         (True,custom_rules(extra).items())):
        for topic,terms in pairs:
            for word in terms:
                in_title=matches(word,title_text)
                if not in_title and not matches(word,abstract):continue
                weight=9 if in_title else 2
                if custom:weight+=18
                if len(word)>=9 or len(re.findall('[一-鿿]',word))>=4:weight+=2 if in_title else 1
                scores[topic]+=weight
                evidence[topic].append((weight,word))
    best=sorted(scores,key=lambda k:-scores[k])
    name=best[0] if best else UNKNOWN
    if best and len(best)>1 and scores[best[1]]==scores[name]:name=UNKNOWN
    if best and scores[best[0]]<4 and not any(matches(x,title_text) for _,x in evidence[best[0]]):name=UNKNOWN
    keywords=list(dict.fromkeys(w for _,w in sorted(evidence.get(name,[]),key=lambda item:-item[0])))[:5]
    return dict(zh=title,topic=name,keywords=keywords,summary='',models=[],archiveMode='rules',
                ruleEvidence=keywords,topicCandidates=best[:3])
