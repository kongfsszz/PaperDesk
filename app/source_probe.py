"""Local, bounded document inspection for history import and the live inbox."""
from pathlib import Path
import hashlib
import json
import os
import re
import unicodedata
import html
from datetime import datetime
import fitz

BASE=Path(__file__).resolve().parent
STATE=BASE/'运行数据'
STATE.mkdir(exist_ok=True)
fitz.TOOLS.mupdf_display_errors(False)
fitz.TOOLS.mupdf_display_warnings(False)

def long(p):
    if os.name=='nt' and not str(p).startswith('\\\\?\\'):
        return Path('\\\\?\\'+str(Path(p).absolute()))
    return Path(p)

def fingerprint(p):
    digest=hashlib.sha256()
    with long(p).open('rb') as file:
        for data in iter(lambda:file.read(1024*1024),b''):
            digest.update(data)
    return digest.hexdigest()

def norm(t):
    t=unicodedata.normalize("NFKC",html.unescape(t or '')).replace('\u00ad','')
    t=re.sub(r'(?<=[A-Za-z])-\s*\n(?=[a-z])','',t)
    t=re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',' ',t)
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','', ' '.join(t.split()))

ABSTRACT=re.compile(r'(?:^|[\s:。•|])(?:abstract\b|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b|摘\s*要|内\s*容\s*提\s*要|概\s*要|摘\s*要\s*[:：])[\s\.。:：,;\-–—_]*',re.I)
STOP=re.compile(r'(?:\n|(?<=[。\.!;!?？])\s*|(?<=\s))(?:(?:index\s*terms|key\s*words?|key\s*phrases|CCS\s*Concepts|ACM\s*Reference|OCIS\s*codes?|关\s*键\s*[词字]|中图分类号|分类号|文献标志码|DOI *[:：])\b|(?:I[.．]|1[.．)]?|Ⅰ[.．]?)\s*(?:introduction|introduc\s*tion|背景|引言|绪论)\b|Introduction\s*\n|©\s*20\d\d|[0-9]{4}[-–]\d{4}/|\b(?:Received|Manuscript received)\s+(?:[A-Z][a-z]{2,8}|\d+ )|收稿日期)',re.I)
SENSITIVE=re.compile(r'准考证|身份证|个人简历|申请表|银行流水|合同书|支付凭证|证明材料|体检|发票|缴费|录取通知|报销单|成绩单|劳动合同|保密协议|工资表|学籍|账单|工资单|缴款|体检|购票|报到证|奖学金申请|职称评审|就业协议|薪资|户口|行程单|资格审查|证书编号|面试名单|登记表|报销|报名表|安全承诺书|学位申请|申请材料|内部资料|严禁外传|机密|严格保密|请勿外传|保密等级|confidential\s+review|letter of recommendation|invoice\b|curriculum vitae|passport number',re.I)
THESIS=re.compile(r'(?:博|硕)士(?:专业)?学位论文|[博硕]士研究生(?:毕业|学位)论文|学位类别|申请.{0,12}学位论文|博士论文|硕士论文|dissertation (?:submitted|presented)',re.I)
PAPER=re.compile(r'\b(?:IEEE|Optica Publishing|Elsevier|Springer|ACM|Research Article|Optical Society of America|USENIX|Research Paper|Research Letter|technical paper|Proceedings of|open access|received.{0,30}accepted)\b|arXiv[: ]|中国光学|光通信研究|光电子|收稿日期|文献标识码|中图分类号|基金项目|光学学报|通信学报',re.I)
NOFILE=re.compile(r'^(?:readme|manual|syllabus|通知|表格|附件\d{0,2}[- ：.])|产品说明书|使用手册|实习报告|标准草案|征求意见稿|审稿意见|评阅书|课程大纲|课程设计|实验报告|开题报告|中期检查|招标文件|操作指南|工作报告|简报|个人陈述|自我介绍|奖学金|招聘简章|采购清单|简历|报告模板|项目申报|专利申请|评审意见|合同|参会指南|参会手册|会议日程|电子回单|会议议程|产品手册|考试大纲|考试须知|个人信息',re.I)
DOI=re.compile(r'(?<!\d)10\.\d{4,9}/[-A-Za-z0-9_./():;+]+',re.I)
SUPPLEMENT=re.compile(r'\b(?:supplementary|supplemental|supporting)\s+(?:information|material[s]?|data|appendix|file[s]?)\b|\bMOESM\d+\b|补充(?:信息|材料|资料|数据)|支持信息',re.I)

def is_supplement(name,first=''):
    label=norm(name).replace('_',' ').replace('-',' ')
    return bool(SUPPLEMENT.search(label) or SUPPLEMENT.search(norm(first)[:150]))

def doi_for(text,sub):
    for source in [sub,text[:1900],'\n'.join(x for x in text.splitlines() if re.search('doi|digital object|doi.org',x,re.I))]:
        match=DOI.search(source)
        if match:
            val=match[0].rstrip('.;,:')
            if len(val)<140 and 'XXXXX' not in val.upper():return val
    return ''

def extract_abs(text):
    from abstracts import chinese
    found=chinese([text])
    if found:return found['abstract'],True
    t=unicodedata.normalize('NFKC',text).replace('\u00ad','')
    for match in ABSTRACT.finditer(t):
        if match.start()>7800:break
        # A line break before "abstract" in running prose is not a heading.
        if (re.search('abstract',match[0],re.I)
                and re.search(r'\b(?:an?|the|this|our|that)\s*$',t[max(0,match.start()-24):match.start()],re.I)):
            continue
        body=t[match.end():]
        if not body or re.match(r'^(?:\.\.|[·\s]{5}|[\d.]{2,}\s*\n)',body):continue
        stop=STOP.search(body)
        candidate=norm(body[:stop.start()] if stop else body)
        if len(candidate)<35 or candidate.startswith(('is a','is an','of the','ing ','s ')): continue
        if len(candidate)>3400:
            cut=max(candidate.rfind('. ',0,2850),candidate.rfind('。',0,2050))
            candidate=candidate[:cut+1] if cut>160 else candidate[:2200]
        return candidate, bool(stop)
    return '',False

def pubinfo(meta,front):
    from archive import publication
    venue,year,way=publication(meta,front)
    sub=norm(meta.get('subject',''))
    if '冲突' in way:return venue,year,way
    if not venue:
        parts=sub.split(';')
        if len(parts)>=3 and re.fullmatch(r'(19|20)\d{2}',parts[1].strip()) and len(parts[0])>4:
            name=re.split(r' \| ',parts[0])[0]
            if re.search('IEEE|ACM|conference|journal|transactions|communications|symposium|workshop|Photonics|Optics',name,re.I):
                a=re.findall(r'\(([A-Z][A-Za-z0-9-]{1,12})\)',name)
                venue=a[-1] if a else name[:72].strip()
                year=parts[1].strip()
                way='出版属性'
    ar=re.search(r'\barXiv\s*:\s*(\d{2})(\d\d)\.\d{4,5}',front,re.I)
    if (not venue or venue=='arXiv') and ar:
        venue,year,way='arXiv','20'+ar.group(1),'预印本编号年份'
    return venue,year,way

def inspect(path, source='收件箱', historical=False):
    from archive import title_for,plausible
    p=long(path)
    st=p.stat()
    row={'source':source,'original':path.name,'date':datetime.fromtimestamp(st.st_ctime).date().isoformat(),
         'size':st.st_size,'state':'review','why':'','title':'','venue':'','year':'','doi':'','abstract':'','page':0,'pages':0,'basis':'','ts':'','ai_ok':False}
    def stop(why,state='review'):
        row.update(state=state,why=why)
        return row
    if SENSITIVE.search(p.stem) or NOFILE.search(p.stem):
        return stop('事务文件或非论文文件名','excluded')
    with p.open('rb') as f:
        head=f.read(1024)
        f.seek(max(0,st.st_size-4096))
        tail=f.read()
    if b'%PDF-' not in head:
        if p.suffix.lower()=='.caj' and head.startswith((b'CAJ',b'HN',b'KDH')):
            row.update(title=re.sub(r'[_＿].*$','',p.stem),ts='CAJ 文件名',kind='CAJ')
            return stop('CAJ 需专用阅读器','caj')
        return stop('非 PDF 格式','unknown')
    row['kind']='PDF'
    if b'%%EOF' not in tail and not historical:return stop('PDF 未完整写入','unknown')
    try:
        with fitz.open(str(p),filetype='pdf') as doc:
            if doc.needs_pass or not doc.page_count or not doc.is_pdf:return stop('受保护或空文件','unknown')
            row['pages']=len(doc)
            meta=doc.metadata or {}
            page=doc[0]
            first=page.get_text()
            title,ts=title_for(page,meta)
            if (SENSITIVE.search(norm(first)[:360]) or SENSITIVE.search(title) or
                re.search(r'IEEE COPYRIGHT AND CONSENT|CopyrightReceipt|论文评选|关于印发|评审材料|Title: Please Capitalise|Request for Comments:',norm(first)[:290],re.I)):
                return stop('疑似私人或非学术文档','excluded')
            if NOFILE.search(title) or re.match(r'^(?:ETSI|3GPP\s+(?:TS|TR)|ITU-T[\s\n]|RFC\s*\d{3,}|IEEE (?:Std|Standard))',norm(first),re.I):
                return stop('标准、材料或非论文内容','excluded')
            if not title or re.search(r'pdf|untitled|Microsoft|模板|word |^[A-Za-z]{1,10}\d{4,}|^doi[: ]|^Vol\.',title,re.I):
                alt,_=title_for(page,{})
                if alt:title,ts=alt,'首页排版推测'
            compact=norm(first)
            if not historical and is_supplement(path.name,first):
                return stop('检测到补充材料，可关联主论文','other')
            thesis=bool(THESIS.search(compact[:1300]))
            if thesis or not title:
                stem=re.sub(r'(?:[_＿][\u4e00-\u9fff]{2,5})?(?:\s*\(\d+\))?$','',p.stem).replace('_',' ')
                if plausible(stem):title,ts=stem,'文件名'
            row.update(title=title,ts=ts)
            from abstracts import pdf_abstract
            detected=pdf_abstract(doc,title,thesis)
            if detected:
                row.update(detected)
                abstract,ended,page_no=detected['abstract'],True,detected['page']
            else:
                abstract,ended=extract_abs(first)
                page_no=1 if abstract else 0
            extra=0
            if not abstract and len(doc)>1 and (thesis or len(compact)>120 or (not historical and len(doc)<150)):
                for i in range(1,min(len(doc),14 if thesis else (5 if len(doc)>40 else 2))):
                    text=doc[i].get_text()
                    extra+=len(text)
                    candidate,ok=extract_abs(text)
                    if len(candidate)>90 and not re.search(r'\.{5}|…{3}|目录',candidate[:100]):
                        abstract,ended,page_no=candidate,ok,i+1
                        break
            venue,year,way=pubinfo(meta,first)
            doi=doi_for(first,meta.get('subject',''))
            prelim=bool(PAPER.search(compact[:1800]+compact[-700:]) or doi or venue)
            row.update(abstract=abstract,page=page_no,ended=ended,venue=venue,year=year,basis=way,doi=doi,thesis=thesis)
            if len(compact)<40 and extra<70 and not abstract:return stop('首页文字不可提取','scan' if len(doc)>1 else 'excluded')
            if len(doc)==1 and not abstract:return stop('单页图表或非论文','excluded')
            if not abstract and not prelim and not thesis:return stop('未找到论文标识','other')
            if thesis or (abstract and (prelim or len(abstract)>=170)) or (prelim and len(doc)>=2 and (venue or doi) and title):
                row['state']='candidate'
            if not title and len(compact)>40:row['title']=compact[:150]
            if row['state']=='candidate':
                genuine=thesis or bool(abstract and (prelim or re.search('关键词|参考文献|key words|keywords',compact,re.I)))
                row['ai_ok']=bool(genuine and row['title'] and not SENSITIVE.search(abstract[:500]))
            return row
    except Exception as e:
        return stop('无法解析 '+type(e).__name__,'unknown')
