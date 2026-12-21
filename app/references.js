'use strict';
// The writing page owns the project and editor. The dialog only edits its project bibliography.
(()=>{
const panel=$('referenceDialog'),root=$('refContent');
let pid=0,items=[],style='ieee',papers=[],lock=false,which=0;
const notice=(message,warn=false)=>{
 const n=$('refStatus');if(n){n.textContent=message;n.className=warn?'warning':'muted'}
};
const safe=fn=>async(...args)=>{
 try{await fn(...args)}catch(e){notice(e.message,true)}
};
function action(label,fn,cls=''){
 const b=el('button',label,cls);b.type='button';b.onclick=safe(fn);return b
}
function line(...children){
 const host=el('div',undefined,'actions');host.append(...children);return host
}
function pick(name,choices,current){
 const select=el('select');select.setAttribute('aria-label',name);setOptions(select,choices,current);return select
}
function field(name,node){
 const x=el('label',name);x.append(node);return x
}
function rtf(text){
 let out='{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Times New Roman;}}\\uc1\\fs22 ';
 for(let i=0;i<text.length;i++){
  const c=text[i],n=text.charCodeAt(i);
  out+=c==='\n'?'\\par\n':c==='\\'||c==='{'||c==='}'?'\\'+c:n>127?'\\u'+(n>32767?n-65536:n)+'?':c
 }
 return out+'}'
}
function available(){
 return items.filter(r=>!r.unavailable)
}
function exportList(format){
 const valid=available();
 if(!valid.length)throw Error('没有可导出的有效题录。');
 if(valid.length!==items.length)throw Error('存在不可用原件，请先核对已关联的来源。');
 if(valid.some(r=>r.warnings.includes('引用键重复')))throw Error('有重复的引用键，请先修改。');
 const warnings=valid.filter(r=>r.warnings.length).length;
 if(warnings&&!confirm(warnings+' 条题录有缺项或重复提示。仍然按现有字段导出草稿吗？'))return;
 const ext=format==='bib'?'bib':format==='rtf'?'rtf':'txt';
 const key=ext==='bib'?'bib':style;
 const entries=key==='apa'?[...valid].sort((a,b)=>a.formats.apa.localeCompare(b.formats.apa)):valid;
 const content=entries.map(r=>r.formats[key]).join('\n\n')+'\n';
 const file=new Blob([ext==='rtf'?rtf(content):content],{type:ext==='rtf'?'application/rtf':'text/plain;charset=utf-8'});
 const a=el('a'),url=URL.createObjectURL(file);
 a.href=url;a.download=project.title.replace(/[\\/:*?"<>|]/g,'_').slice(0,75)+'-参考文献.'+ext;
 a.click();setTimeout(()=>URL.revokeObjectURL(url),10000)
}
async function copy(text){
 await navigator.clipboard.writeText(text);notice('已复制到剪贴板')
}
function go(link){
 if(!confirmLeave())return;
 panel.close();location.href=link
}
let unsaved=false;
function confirmLeave(){return !unsaved||confirm('题录修改尚未保存，放弃这次修改吗？')}
function close(){if(confirmLeave())panel.close()}
$('closeRefs').onclick=close;
panel.oncancel=e=>{e.preventDefault();close()};
panel.onclose=()=>{which++;unsaved=false;root.replaceChildren()};
function apiRef(op,r,extra={}){
 return api({op,project:pid,...(r?{rid:r.rid,rev:r.rev}:{}),...extra})
}
async function refresh(message=''){
 const seq=++which;
 const result=await apiRef('references');
 if(seq!==which||!panel.open)return;
 items=result.items;home();notice(message)
}
const fields={key:'引用键',type:'文献类型',title:'题名',authors:'作者，按“姓, 名”填写，多位作者用分号分隔',venue:'期刊或会议',year:'年份',volume:'卷',issue:'期',pages:'出版页码或文章号',doi:'DOI'};
function frame(){
 const status=el('p');status.id='refStatus';status.setAttribute('role','status');
 const wrap=el('div');root.replaceChildren(status,wrap);
 return wrap
}
function edit(r){
 unsaved=false;
 const seq=++which,wrap=frame(),form=el('div',undefined,'editRef'),input={};
 const preview=el('div',undefined,'lookupPreview');
 for(const [k,name] of Object.entries(fields)){
  const x=k==='type'?pick('类型',[['article','期刊论文'],['inproceedings','会议论文'],['misc','其他']],r.fields[k]):el(k==='authors'||k==='title'?'textarea':'input');
  x.value=r.fields[k];x.oninput=()=>{unsaved=true;preview.replaceChildren()};
  const row=field(name,x);
  if(['title','authors','venue','doi'].includes(k))row.className='wide';
  form.append(row);input[k]=x
 }
 const values=()=>Object.fromEntries(Object.entries(input).map(([k,v])=>[k,v.value.trim()]));
 function compare(changes){
  const before=values();preview.replaceChildren(el('h3','候选题录 · 请对照原件'));
  for(const [k,v] of Object.entries(changes)){
   if(v!==before[k])preview.append(el('p',fields[k]+'　'+(before[k]||'空缺')+' → '+v))
  }
  preview.append(action('填入表单，稍后保存',()=>{
   for(const [k,v] of Object.entries(changes))input[k].value=v;
   unsaved=true;preview.replaceChildren();notice('已填入候选值，核对后点击“保存题录”。')
  }));
  notice('请先确认候选题名、版本和作者。');preview.scrollIntoView({block:'nearest'})
 }
 const file=el('input');file.type='file';file.accept='.bib';file.hidden=true;
 file.setAttribute('aria-label','本地 BibTeX 文件');
 file.onchange=safe(async()=>{
  const src=file.files[0];if(!src)return;
  if(src.size>8*1024*1024)throw Error('请使用 8 MB 以内的 BibTeX 文件。');
  const rows=parseBib(new TextDecoder('utf-8',{fatal:true}).decode(await src.arrayBuffer()));
  if(!rows.length)throw Error('没有解析到 BibTeX 条目，请检查文件格式。');
  const before=values();
  const matches=rows.filter(x=>x.doi&&x.doi===before.doi.toLowerCase()||x.title&&x.title.toLowerCase()===before.title.toLowerCase());
  if(rows.length>1&&matches.length!==1)throw Error('文件中无法唯一匹配题录，请单独导入对应条目。');
  compare(Object.fromEntries(Object.entries(matches[0]||rows[0]).filter(([k,v])=>v&&k in fields)))
 });
 const local=action('本地 .bib 补全',()=>{file.value='';file.click()});
 const online=action('从 Crossref 补全',async()=>{
  const before=values(),term=before.doi||before.title;
  if(!term)throw Error('请先填写题名或 DOI。');
  if(!confirm('将以下'+(before.doi?' DOI':'题名')+' 发给 Crossref 查询公开题录，不发送稿件正文。确认继续吗？\n\n'+term))return;
  online.disabled=true;notice('正在查询 Crossref…');
  try{
   const result=await apiRef('ref-lookup',r,{fields:before,confirm:true});
   if(which!==seq||!panel.open)return;
   if(JSON.stringify(before)!==JSON.stringify(values()))throw Error('输入已变化，请重新查询。');
   compare(result.preview)
  }finally{online.disabled=false}
 });
 const save=action('保存题录',async()=>{
  const edited=values();
  if(edited.key!==r.fields.key&&!confirm('更换引用键后，已有正文中的引用不会自动改写。继续吗？'))return;
  save.disabled=true;
  try{
   await apiRef('ref-edit',r,{fields:edited});
   if(seq===which){unsaved=false;await refresh('已保存此稿件的题录。')}
  }finally{save.disabled=false}
 },'primary');
 wrap.append(line(action('← 参考文献',()=>{if(confirmLeave())home()}),el('b','编辑题录 · 仅影响当前稿件')),
  form,line(save,local,file,online),preview);
 panel.scrollTop=0
}
function card(r){
 const row=el('section',undefined,'refItem'),f=r.fields;
 row.append(el('h3',r.index+'　'+f.title),el('p',r.formats[style],'formatted'));
 row.append(el('p','引用键 '+f.key+'　·　'+r.links.length+' 条原句'+(r.pinned?'　·　手动加入':'')));
 if(r.warnings.length)row.append(el('p',r.warnings.join('　·　'),'warning'));
 const bar=line();
 if(!r.unavailable){
  bar.append(action('复制条目',()=>copy(r.formats[style])),action('复制 LaTeX 引用',()=>copy('\\cite{'+f.key+'}')),
   action('原页与笔记',()=>go(Desk.url('writing')+'#notes&rid='+r.rid+'&n='+(r.links[0]?.page||1))));
  if(!lock)bar.append(action('编辑 / 补全',()=>edit(r)))
 }
 if(!lock&&r.pinned)bar.append(action('取消手动加入',async()=>{
  if(!confirm('取消手动加入？已关联原句的论文仍会保留，原件不会删除。'))return;
  await apiRef('ref-remove',r);await refresh('已取消手动加入。')
 },'plain'));
 row.append(bar);
 if(r.links.length){
  const links=el('details');links.append(el('summary','查看关联段落和原句'));
  for(const l of r.links){
   links.append(el('blockquote',l.quote),line(
    action('回到片段 · '+l.label,async()=>{
     panel.close();await openView('write',{project:pid,item:l.item})
    },'plain'),
    action('原件第 '+l.page+' 页',()=>go(Desk.url('writing')+'#notes&rid='+r.rid+'&n='+l.page),'plain')))
  }
  row.append(links)
 }
 return row
}
function home(){
 which++;unsaved=false;
 const wrap=frame(),top=el('div',undefined,'row'),list=el('div'),q=el('input');
 val('refHeading','参考文献 · '+project.title);
 const formats=pick('参考文献样式',[['ieee','IEEE'],['apa','APA'],['gb','GB/T 7714']],style);
 top.append(el('b','本稿 '+items.length+' 篇　·　'+items.filter(r=>r.links.length).length+' 篇有关联原句'),
   line(formats,action('导出 BibTeX',()=>exportList('bib')),action('导出文本',()=>exportList('txt')),
   action('Word / WPS · RTF',()=>exportList('rtf')),action('核对 .tex / .bib',audit)));
 wrap.append(top,el('p','按本稿已关联的原句自动汇总，也可手动加入。格式为可编辑草稿，出版页码需查题录，不能直接套用文件页码。'));
 if(!lock){
  const available=papers.filter(p=>!items.some(r=>r.rid===p.id&&r.pinned));
  const find=el('input'),choices=pick('选择论文',[]);
  find.type='search';find.placeholder='搜题名、编号或 DOI';find.setAttribute('aria-label','搜索论文库');
  const add=action('加入本稿',async()=>{
   if(!choices.value)throw Error('请先选择一篇论文。');
   add.disabled=true;
   try{await apiRef('ref-add',null,{rid:+choices.value});await refresh('文献已加入当前稿件。')}finally{add.disabled=false}
  },'primary');
  function filter(){
   const text=find.value.trim().toLowerCase();
   const shown=available.filter(p=>[p.zh,p.title,p.id,p.doi].join(' ').toLowerCase().includes(text));
   setOptions(choices,[['',shown.length?'选择文献 · '+shown.length+' 篇':'没有匹配的论文'],...shown.map(p=>[p.id,p.id+' · '+(p.zh||p.title)])]);
   add.disabled=!shown.length
  }
  filter();find.oninput=filter;
  const toolbar=line(find,choices,add);toolbar.classList.add('refAdd');wrap.append(toolbar)
 }
 q.type='search';q.placeholder='在本稿中搜作者、题名、引用键或 DOI';q.setAttribute('aria-label','筛选本稿文献');
 const draw=()=>{
  const needle=q.value.toLowerCase().trim(),visible=items.filter(r=>Object.values(r.fields).join(' ').toLowerCase().includes(needle));
  list.replaceChildren(...visible.map(card));
  if(!visible.length)list.append(el('p',items.length?'本稿中没有匹配的文献。':'从论文库加入一篇文献，或在写作时点“关联本段”。','refEmpty'))
 };
 q.oninput=draw;formats.onchange=()=>{style=formats.value;draw()};
 wrap.append(q,list);draw();panel.scrollTop=0
}
click('openRefs',async()=>{
 await flush();pid=project.id;lock=!!project.archived;
 papers=(await api({op:'catalog'})).papers;
 if(project?.id!==pid||mode!=='write')return;
 frame();panel.showModal();
 try{await refresh()}catch(e){panel.close();throw e}
});

function parseBib(data){
 const entries=[],open=/@([a-z]+)\s*([{(])\s*([^,()\s{}]+)\s*,/gi;
 let match;
 while((match=open.exec(data))){
  let depth=1,i=open.lastIndex,quote=false,closing=match[2]==='('?')':'}';
  for(;i<data.length&&depth;i++){
   const ch=data[i];
   if(ch==='\\'){i++;continue}
   if(ch==='"'&&depth===1)quote=!quote;
   if(!quote){
    if(ch==='{')depth++;
    else if(ch==='}'&&depth>1||ch===closing&&depth===1)depth--
   }
  }
  if(depth)throw Error('BibTeX 条目未闭合，请检查 '+match[3]);
  const body=data.slice(open.lastIndex,i-1);
  function val(key){
   const result=body.match(new RegExp('(?:^|,)\\s*'+key+'\\s*=\\s*(?:\\{([^{}]*)\\}|"([^"]*)"|([^,\\n]+))','i'));
   return result?(result[1]||result[2]||result[3]||'').replace(/[{}]/g,'').trim():''
  }
  if(!['string','comment','preamble'].includes(match[1].toLowerCase()))
   entries.push({key:match[3],doi:val('doi').replace(/^https?:\/\/(?:dx\.)?doi\.org\//i,'').replace(/\\([_&%#])/g,'$1').toLowerCase(),
    title:val('title').replace(/\\([_&%#])/g,'$1'),authors:val('author').replace(/\s+and\s+/gi,'; '),year:val('year'),
    volume:val('volume'),issue:val('number'),pages:val('pages').replace(/--/g,'-'),
    venue:val('journal')||val('booktitle')||val('howpublished'),
    type:({article:'article',inproceedings:'inproceedings',conference:'inproceedings'})[match[1].toLowerCase()]||'misc'});
  open.lastIndex=i
 }
 return entries
}
function texKeys(raw){
 const input=raw.replace(/(^|[^\\])%[^\n]*/gm,'$1').replace(/\\begin\{(?:verbatim|lstlisting)\}[\s\S]*?\\end\{(?:verbatim|lstlisting)\}/g,'');
 const cited=new Set();
 for(const m of input.matchAll(/\\(?:cite(?:t|p|alp|alt|author|year)?|autocite|parencite|textcite|nocite|footcite|supercite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^{}]*)\}/gi)){
  for(const k of m[1].split(','))if(k.trim())cited.add(k.trim())
 }
 return cited
}
function audit(){
 const wrap=frame(),picker=el('input'),out=el('div');
 picker.type='file';picker.multiple=true;picker.accept='.tex,.bib';picker.setAttribute('aria-label','选择 TeX 和 BibTeX 文件');
 wrap.append(line(action('← 返回文献表',home),el('b','本地引用核对')),
 el('p','选择同一稿件的 .tex 和 .bib 文件，可多选。只在本页读取 UTF-8 文本，不上传、不执行 LaTeX。未选 .bib 时用本稿题录。仅读取常见引用命令和字段，分文件稿件请同时选入各章节。'),picker,out);
 picker.onchange=safe(async()=>{
  notice('');out.replaceChildren();const files=Array.from(picker.files);
  if(!files.length)return;
  if(files.reduce((n,f)=>n+f.size,0)>8*1024*1024)throw Error('一次最多选择 8 MB 的文本文件。');
  let tex=[],bib=[];
  for(const file of files){
   if(!/\.(bib|tex)$/i.test(file.name))throw Error('请选择 .bib 或 .tex 文件。');
   const value=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
   (/\.bib$/i.test(file.name)?bib:tex).push(value)
  }
  const cited=texKeys(tex.join('\n'));
  const refs=bib.length?parseBib(bib.join('\n')):items.map(r=>({...r.fields,doi:r.fields.doi.toLowerCase()}));
  const keys=new Set(),dois=new Map(),titles=new Map(),issues=[];
  const known=new Map(items.map(r=>[r.fields.key,r.fields.doi.toLowerCase()]));
  for(const v of refs){
   if(keys.has(v.key))issues.push('重复引用键　'+v.key);
   keys.add(v.key);
   if(!v.doi)issues.push('缺 DOI　'+v.key);
   else{
    if(!/^10\.\d{4,9}\/[^\s<>]+$/i.test(v.doi))issues.push('DOI 格式待核　'+v.key);
    if(dois.has(v.doi))issues.push('重复 DOI　'+dois.get(v.doi)+' / '+v.key);
    dois.set(v.doi,v.key);
    if(known.get(v.key)&&known.get(v.key)!==v.doi)issues.push('与本稿题录 DOI 不同　'+v.key)
   }
   const title=v.title.toLowerCase().replace(/\s+/g,' ');
   if(title&&titles.has(title))issues.push('同题文献　'+titles.get(title)+' / '+v.key);
   if(title)titles.set(title,v.key);
   if(tex.length&&!cited.has('*')&&!cited.has(v.key))issues.push('正文未引用　'+v.key)
  }
  for(const key of cited)if(key!=='*'&&!keys.has(key))issues.unshift('缺少题录　'+key);
  if(bib.length&&!refs.length)issues.unshift('没有解析到 BibTeX 条目，请检查文件格式。');
  if(tex.length&&!cited.size)issues.unshift('没有识别到引用命令，请检查文件是否完整。');
  out.append(el('h3',refs.length+' 条题录 · '+cited.size+' 个引用键 · '+issues.length+' 项提示'));
  for(const issue of issues.slice(0,300))out.append(el('p',issue,'warning'));
  if(issues.length>300)out.append(el('p','仅显示前 300 项。'));
  if(!issues.length)out.append(el('p','在可解析的键和 DOI 中未发现冲突。请另行核对原文和复杂宏。'))
 });
 panel.scrollTop=0
}
})();
