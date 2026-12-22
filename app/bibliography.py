"""Refine abstract bounds and bibliographic fields with evidence present in the PDF."""
from source_probe import *
from archive import title_for

TRIM=re.compile(r'(?:\s+(?:©|Downloaded (?:from|on)|Authorized licensed|Permission to make|ACM Reference Format|Published as a conference paper|[Aa]r[Xx]iv\s*:\s*\d{4}\.\d+|Received (?:on )?\d{1,2} \w+ 20\d\d|This (?:work|article) (?:was supported|is licensed)|(?:[Aa]dditional )?Key [Ww]ords|[Kk]eywords\b|Index Terms|CCS CONCEPTS|https?://doi\.org|[一二三四五六七八九]、引言)|(?<=[。.!?])\s*(?:关键词|关键字|中图分类号|文献标识码|I\. INTRODUCTION|\d+\.? Introduction|1\.? 引言|关键词:))',re.I)
def tidy_abstract(t):
    t=norm(t)
    t=TRIM.split(t,1)[0]
    t=re.sub('[\uE000-\uF8FF]','',t)
    t=re.sub(r'^[】\]：:、— \-]+','',t)
    return norm(t)

def labelled_block(page):
    blocks=[norm(b[4]) for b in page.get_text('blocks')]
    for pos,s in enumerate(blocks[:28]):
        match=re.match(r'^abstract(?:[\s:—–.-]+|$)',s,re.I)
        if not match:continue
        body=s[match.end():].strip()
        if len(body)<48:continue
        if re.search(r'@|received \d|Manuscript received|1\. INTRODUCTION',body,re.I):continue
        for j in range(pos+1,min(pos+20,len(blocks))):
            if re.match(r'^(?:Index Terms|Key\s*words)\b',blocks[j],re.I):
                if j==pos+1:return body
                last=blocks[j-1]
                if not re.search(r'[.!?。]$',body) and re.match('[a-z]',last) and len(last)>38 and not re.search(r'@|\bInstitution\b|Orcid|manuscript|University',last,re.I):
                    return body+' '+last
                if body.endswith('.') and len(body)>110:return body
                break
    return ''

def improve(r,p):
    with fitz.open(str(long(p)),filetype="pdf") as d:
        first=norm(d[0].get_text())
        n=0
        if ('Latest updates:' in first[:190] or 'See discussions, stats' in first[:120] or 'included in the Proceedings of the' in first[:250]) and len(d)>1:n=1
        page=d[n]
        t=norm(page.get_text())
        block=labelled_block(page)
        if block and not r.get('extraction'):
            r.update(abstract=block,page=n+1,ended=True,extraction='正文摘要栏')
        if re.search(r"^(?:\.\s*\. |(?:IEEE )?Paper (?:Template|Title)|Title: Please|Conference title|128-TACCL|ECOC 2022 Paper|arxiv:|Word template)|\ufffd",r['title'],re.I):
            name,_=title_for(page,{})
            if name and not re.search(r'[\ufffd$]{1}|Please Capitalise',name):
                r.update(title=name,ts='正文题名')
        if not r.get('abstract') and 'Journal of Optical Communications and Networking' in first[:170]:
            for b in page.get_text('blocks'):
                txt=norm(b[4])
                if len(txt)>315 and not re.search(r'@\w+|University,|^1\. |^Received\b',txt):
                    r.update(abstract=txt,page=n+1,ended=True,extraction='按刊头下摘要区提取')
                    break
        if not r.get('extraction','').startswith(('中文摘要','英文摘要栏','版面定位')):
            r['abstract']=tidy_abstract(r.get('abstract',''))
        if not r['abstract']:r['page']=0
        elif not re.search(r'[。!?.！？”）)]$|https?://\S+$',r['abstract']):
            r['ended']=False
        if not r['venue'] or not r['year']:
            evidence(first,d,r)
        if 'LaTeX Class Files'.lower() in first[:55].lower() or re.search(r'VOL\. X[, ]',first[:120]):
            r.update(venue='稿件',year='',basis='期刊版式为模板，不视为出版记录')
        if r.get('thesis') or (len(d)>38 and re.search('学.{0,3}位.{0,3}论.{0,3}文|硕士|学.{0,3}号|学科专业',first[:490])):
            r.update(venue='学位论文',thesis=True,basis='学位论文封面')
            m=re.findall(r'(?:19|20)\d{2}(?=年|[ .-][01]?\d(?:\D|$))',first[:1300])
            r['year']=m[-1] if m else ''
        if '中文译稿' in r['original'] or '中文审阅稿' in first[:120]:
            r['version']='中文译稿' if '译稿' in r['original'] else '审阅稿'
        return r

def evidence(first,d,r):
    front=first[:600]
    def keep(venue,year,why):
        r.update(venue=venue,year=year,basis=why)
    if '冲突' in r['basis']:return
    if 'Journal of Optical Communications and Networking' in front[:160]:
        m=re.search(r'(20\d{2})\s*/\s*Journal of Optical',front,re.I)
        if m:return keep('JOCN',m[1],'首页刊期')
    for name,p in [('Nature Photonics','Nature Photonics'),('Nature Communications','Nature Communications'),
                   ('Science','Science'),('JMLR','Journal of Machine Learning Research'),('Nature','Nature'),
                   ('Optics Express','Optics Express'),('Optics Letters','Optics Letters'),
                   ('IEEE Communications Magazine','IEEE Communications Magazine'),('IEEE Network','IEEE Network'),
                   ('ACM SIGCOMM','SIGCOMM'),('NeurIPS',r'(?:Conference on Neural Information Processing Systems|NeurIPS)'),
                   ('AAAI','AAAI Conference on Artificial Intelligence'),('CVPR','CVPR'),('ICML','ICML'),
                   ('ICLR','ICLR'),('ICCV','ICCV'),('MMSys','MMSys'),('CHI','CHI'),
                   ('Journal of Mathematical Psychology','Journal of Mathematical Psychology')]:
        pat=rf'(?i)(?:^|[\s|]){p}\b(?:\s*\||\s+Vol|\s*\(|,|[ 0-9:]{{1,8}}\(|\s*[•·]|\s+20|\s+[\x27’]\d\d|\s*\d+\s*[,.(])'
        lines=d[0].get_text().splitlines()
        for line in lines:
            if not re.search(pat,line):continue
            m=re.search(r'\b(19\d\d|20\d\d)\b',line.split('10.')[0])
            if m:return keep(name,m[0],'首页出版标识')
    if re.search(r'AAAI Conference on Artificial Intelligence|AAAI-\d\d',first,re.I):
        m=re.search(r'AAAI-(\d\d)\b',first)
        if m:return keep('AAAI','20'+m[1],'首页会议标识')
    if re.search(r'arXiv\s*:\s*\d{4}\.\d{4}',first,re.I):
        m=re.search(r'arXiv\s*:\s*(\d{2})\d{2}\.',first,re.I)
        return keep('arXiv','20'+m[1],'预印本编号年份')
    m=re.search(r'((?:IEEE\s+)?(?:TRANSACTIONS ON|JOURNAL OF) [A-Za-z ,\-&]{5,64}),?\s*VOL\. *\d+.+?\b(20\d\d)\b',front,re.I)
    if m:return keep(m[1].rstrip(', ').title().replace('Ieee','IEEE'),m[2],'卷期刊头')
    for name in ('光通信研究','光通信技术','电信科学','无线电通信技术','中兴通讯技术','光学学报','中国激光','物理学报','计算机工程','通信学报','光学精密工程','光电子技术','激光与光电子学进展','光电子·激光','邮电设计技术','现代电信科技','电力信息与通信技术','电信工程技术与标准化','电力系统自动化','电力系统通信','电子学报','软件学报','电子与信息学报','光纤与电缆及其应用技术','移动通信','网络与信息安全学报','电信快报','信息通信技术与政策','中国科学:信息科学','光通信系统与网络'):
        if name in front[:250]:
            m=re.search(r'((?:19|20)\d{2})\s*年',front[:222])
            if m:return keep(name,m[1],'中文刊头')
