"""A project bibliography combines manually added papers and cited evidence."""
from collections import Counter
import html
import json
import re
from urllib.parse import quote
import requests

from providers import Problem
from research_index import connect,compact
from workspace import database, project, require, number, clean, reference
import retrieval as kb

FIELDS={'title':800,'authors':3000,'venue':500,'year':4,'doi':250,'volume':50,
        'issue':50,'pages':80,'type':20,'key':70}
DOI=re.compile(r'10\.\d{4,9}/[^\s"<>\\{}]+',re.I)


def doi(value):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',value.strip(),flags=re.I).strip()


def validate(fields):
    require(isinstance(fields,dict) and set(fields)<=FIELDS.keys())
    v={k:clean(fields.get(k,''),limit).strip() for k,limit in FIELDS.items()}
    require(v['title'],'题名不能为空。')
    require(re.fullmatch(r'[A-Za-z0-9][\w.:-]{0,69}',v['key'],re.ASCII),'请用英文字母或数字开头的引用键。')
    require(v['type'] in ('article','inproceedings','misc'),'请选择文献类型。')
    require(not v['year'] or re.fullmatch('[0-9]{4}',v['year']),'年份应为四位数字。')
    v['doi']=doi(v['doi'])
    require(not v['doi'] or DOI.fullmatch(v['doi']),'DOI 格式不正确。')
    return v


def tex(text):
    escapes={'\\':r'\textbackslash{}','~':r'\textasciitilde{}','^':r'\textasciicircum{}'}
    return ''.join(escapes.get(c,'\\'+c if c in '{}$%&#_' else ' ' if c in '\r\n\t' else c) for c in text)


def formats(f,index):
    authors=[s.strip() for s in re.split(r'[;；\n]',f['authors']) if s.strip()]
    t,y,v=f['title'],f['year'],f['venue']
    kind=f['type']
    conf=kind=='inproceedings'
    fields=dict(title=t,author=' and '.join(authors),year=y,volume=f['volume'],number=f['issue'],
                pages=re.sub(r'[-–—]+','--',f['pages']),doi=f['doi'])
    fields['booktitle' if conf else 'journal' if kind=='article' else 'howpublished']=v
    parts=[k+' = {'+tex(value)+'}' for k,value in fields.items() if value]
    bib='@'+kind+'{'+f['key']+',\n  '+',\n  '.join(parts)+'\n}'
    def author(a,style):
        if ',' not in a:return a
        surname,names=a.split(',',1)
        initials=' '.join(n[0].upper()+'.' for n in names.split() if n)
        if style=='apa':return surname+', '+initials
        if style=='gb':return surname.upper()+' '+initials.replace('.','')
        return initials+' '+surname
    def people(style):
        vals=[author(a,style) for a in authors]
        if style=='gb' and len(vals)>3:return ', '.join(vals[:3])+', et al.'
        if len(vals)<2 or style=='gb':return ', '.join(vals)
        return ', '.join(vals[:-1])+(',' if len(vals)>2 else '')+(' & ' if style=='apa' else ' and ')+vals[-1]
    def join(*parts):return ', '.join(s for s in parts if s)
    def period(*parts):return ' '.join(s if s.endswith(('.','?','!')) else s+'.' for s in parts if s)
    vol,num,pages=f['volume'],f['issue'],f['pages']
    loc=vol+('('+num+')' if num else '')
    doi_text='doi: '+f['doi'] if f['doi'] else ''
    ieee=f'[{index}] '+join(people('ieee'),'“'+t+'”',('in ' if conf and v else '')+v,
            'vol. '+vol if vol else '', 'no. '+num if num else '',
            'pp. '+pages if pages else '',y,doi_text)+'.'
    apa=period(people('apa'),'('+y+')' if y else '',t,join(('In ' if conf and v else '')+v,loc,pages))
    if f['doi']:apa+=' https://doi.org/'+f['doi']
    article=t+('[C]//'+v if conf else '[J]' if kind=='article' else '[Z]')
    pub=join('' if conf else v,y,loc)+(': '+pages if pages else '')
    gb=f'[{index}] '+period(people('gb'),article,pub,doi_text)
    return dict(bib=bib,ieee=ieee,apa=apa,gb=gb)


def bibliography(db,state,pid):
    refs={}
    for row in db.execute('SELECT * FROM project_refs WHERE project=? ORDER BY rowid',(pid,)):
        r=dict(row)
        r['fields']=json.loads(r['fields'])
        refs[r['rid']]=dict(r,links=[])
    for row in db.execute('SELECT id,title,body,refs FROM entries WHERE project=? AND deleted=0 ORDER BY id',(pid,)):
        for src in json.loads(row['refs']):
            rid=src['rid']
            r=refs.setdefault(rid,dict(rid=rid,pinned=0,digest=src['digest'],rev=0,fields={},links=[]))
            if r['digest']!=src['digest']:r['conflict']=True
            r['links'].append(dict(item=row['id'],label=row['title'] or row['body'][:55],page=src['page'],
                                   quote=src['quote'],title=src['title']))
    result=[]
    with connect(state) as lib:
        for r in refs.values():
            if not (r['pinned'] or r['links']):continue
            try:
                doc=reference(lib,r['rid'])
                meta=kb.view(doc)
                unavailable=doc['digest']!=r['digest'] or bool(r.get('conflict'))
            except (ValueError,Problem):
                unavailable=True
            f={k:'' for k in FIELDS}
            if unavailable:
                f['title']=r['links'][0]['title'] if r['links'] else '原件待核对'
            else:
                for k in ('title','venue','year','doi'):f[k]=str(meta.get(k) or '')
            f.update(key='pd'+str(r['rid']),type='article')
            f.update(r['fields'])
            r.update(fields=f,unavailable=unavailable)
            result.append(r)
    def counts(field):
        return Counter(re.sub(r'\s+',' ',r['fields'][field].lower()).strip() for r in result)
    dois,titles,keys=map(counts,('doi','title','key'))
    for i,r in enumerate(result,1):
        f=r['fields']
        flags=[]
        if r['unavailable']:flags.append('原件已变更或不可用')
        for field,title in [('authors','作者'),('year','年份'),('venue','来源'),('pages','页码或文章号'),('doi','DOI')]:
            if not f[field]:flags.append('缺'+title)
        if f['doi'] and not DOI.fullmatch(f['doi']):flags.append('DOI 格式待核')
        if f['doi'] and dois[f['doi'].lower()]>1:flags.append('重复 DOI')
        if titles[re.sub(r'\s+',' ',f['title'].lower()).strip()]>1:flags.append('同题文献')
        if keys[f['key'].lower()]>1:flags.append('引用键重复')
        r.update(warnings=flags,formats=formats(f,i),index=i)
    return result


def crossref(fields):
    return crossref_matches(fields)[0]


def crossref_matches(fields,limit=1):
    identifier=doi(fields['doi'])
    require(not identifier or DOI.fullmatch(identifier),'请检查 DOI 格式。')
    url='https://api.crossref.org/works'
    params={}
    if identifier:url+='/'+quote(identifier,safe='')
    else:params={'query.title':fields['title'][:350],'rows':limit}
    try:
        with requests.Session() as client:
            client.trust_env=False
            resp=client.get(url,params=params,headers={'User-Agent':'PaperDesk/0.3 (citation lookup)'},
                            allow_redirects=False,timeout=(6,16))
            require(resp.status_code==200,'Crossref 未返回可用的记录，请检查 DOI 或手工补录。')
            message=resp.json()['message']
        results=[]
        for data in ([message] if identifier else message['items'][:limit]):
            if not identifier and (not data.get('DOI') or not data.get('title')):continue
            newdoi=doi(data['DOI'])
            require(DOI.fullmatch(newdoi) and len(newdoi)<=FIELDS['doi'] and (not identifier or newdoi.lower()==identifier.lower()),
                    'Crossref 返回的 DOI 与查询不一致。')
            def first(k):
                return html.unescape(re.sub('<[^>]*>','',(data.get(k) or [''])[0])).strip()
            authors=['%s, %s'%(a['family'],a['given']) if a.get('family') and a.get('given')
                     else a.get('name') or a.get('family') or '' for a in data.get('author',[])]
            year=((data.get('published') or data.get('issued') or {}).get('date-parts') or [['']])[0][0]
            changes=dict(title=first('title'),authors='; '.join(a for a in authors if a),year=str(year),
                         venue=first('container-title'),volume=data.get('volume'),issue=data.get('issue'),
                         pages=data.get('page') or data.get('article-number'),doi=newdoi,
                         type={'journal-article':'article','proceedings-article':'inproceedings'}.get(data.get('type')))
            require(changes['title'],'返回记录缺少题名，请手工填写。')
            results.append({k:str(v)[:FIELDS[k]] for k,v in changes.items() if v})
        require(results,'Crossref 没有匹配的题录，请核对 DOI 或原文题名。')
        return results
    except (requests.RequestException,KeyError,ValueError,IndexError,AttributeError,TypeError) as e:
        raise Problem('未能读取 Crossref 记录，请核实题名、DOI 或网络连接。') from e


def handle(state,d):
    op=d['op']
    pid=number(d.get('project'))
    with database(state) as db:
        project(db,pid,op!='references')
        if op=='references':return dict(items=bibliography(db,state,pid))
        rid=number(d.get('rid'))
        old=db.execute('SELECT * FROM project_refs WHERE project=? AND rid=?',(pid,rid)).fetchone()
        if op=='ref-remove':
            require(old and old['pinned'] and old['rev']==d.get('rev'),'记录已变化，请刷新列表。')
            db.execute('UPDATE project_refs SET pinned=0,rev=rev+1 WHERE project=? AND rid=?',(pid,rid))
            return dict(ok=True)
        with connect(state) as lib:doc=reference(lib,rid)
        digest=doc['digest']
        require(not old or old['digest']==digest,'原文件已经变化，无法自动合并。')
        if op=='ref-add':
            db.execute("""INSERT INTO project_refs(project,rid,digest,pinned) VALUES(?,?,?,1)
              ON CONFLICT(project,rid) DO UPDATE SET pinned=1,rev=rev+1""",(pid,rid,digest))
            return dict(ok=True)
        items=bibliography(db,state,pid)
        row=next((r for r in items if r['rid']==rid),None)
        require(row and not row['unavailable'] and d.get('rev')==row['rev'],'记录已变化，请刷新列表。')
        if op=='ref-edit':
            fields=validate(d.get('fields'))
            require(all(x['rid']==rid or x['fields']['key'].lower()!=fields['key'].lower() for x in items),
                    '本稿已有相同引用键。')
            db.execute("""INSERT INTO project_refs(project,rid,digest,fields) VALUES(?,?,?,?)
                 ON CONFLICT(project,rid) DO UPDATE SET fields=excluded.fields,rev=rev+1""",
                 (pid,rid,digest,compact(fields)))
            return dict(ok=True)
        require(op=='ref-lookup' and d.get('confirm') is True,'需要先确认联网查询。')
        fields=validate(d.get('fields'))
    return dict(preview=crossref(fields))
