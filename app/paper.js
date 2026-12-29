'use strict';
const $=id=>document.getElementById(id);
const rid=Number(location.pathname.split('/').pop());
const notice=text=>{$('state').textContent=text;$('state').hidden=!text};
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e};
const link=(text,href,cls)=>{const a=el('a',text,cls);a.href=href;return a};
function button(label,fn,cls){
 const b=el('button',label,cls);b.type='button';
 b.onclick=async()=>{try{await fn(b)}catch(e){notice(e.message);$('state').scrollIntoView({block:'nearest'})}};
 return b
}
async function api(op,data={}){
 const response=await fetch('/api/research',{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':Desk.ticket},body:JSON.stringify({op,rid,...data})});
 if(response.status===403)throw Error('连接已过期，请从托盘重新打开论文库。');
 const value=await response.json();
 if(!response.ok)throw Error(value.error||'暂时无法读取本篇论文。');
 return value
}
const notes=(page,id)=>Desk.url('writing')+'#notes&rid='+rid+(page?'&n='+page:'')+(id?'&item='+id:'');
const original=(page=1)=>Desk.openOriginal(rid,page,document.querySelector('h1').textContent);
const review=()=>link('核对题录',Desk.url('review')+'#paper='+rid);
function dialog(title,...children){
 $('context-title').textContent=title;$('content').replaceChildren(...children);
 if(!$('context').open)$('context').showModal();
 $('context').scrollTop=0
}
$('close').onclick=()=>$('context').close();
async function copy(text,b){
 try{
  await navigator.clipboard.writeText(text);
  const label=b.textContent;b.textContent='已复制';b.disabled=true;
  setTimeout(()=>{b.textContent=label;b.disabled=false},1400)
 }catch{
  const field=el('textarea');field.readOnly=true;field.value=text;
  dialog('按 Ctrl+C 复制选中的内容',field);field.select()
 }
}
function tabs(){
 const deep=location.hash==='#deep';
 $('overview').hidden=deep;$('deep-reading').hidden=!deep;
 const current=deep?'deep-tab':'home-tab';
 for(const id of ['home-tab','deep-tab']){
  if(id===current)$(id).setAttribute('aria-current','page');else $(id).removeAttribute('aria-current')
 }
 document.title=document.querySelector('h1').textContent+' · '+$(current).textContent
}
async function thumbnail(){
 if(!matchMedia('(min-width:581px)').matches)return;
 const data=await Desk.library({op:'open-original',rid,page:1});
 if(!data.image)return;
 const image=new Image();image.alt='';image.src='data:image/png;base64,'+data.image;
 await image.decode();$('thumbnail').replaceChildren(image);$('thumbnail').hidden=false;
 $('thumbnail').onclick=()=>original()
}
function heading(v){
 const p=v.paper,title=p.zh||p.title||'文献 '+rid;
 $('meta').append(el('span',v.status,'badge'),[p.topic,p.venue,p.year].filter(Boolean).join('  ·  '));
 document.querySelector('h1').textContent=title;
 if(p.title&&p.title!==title){$('original-title').textContent=p.title;$('original-title').hidden=false}
 if(v.authors.length>7){
  const d=el('details');d.append(el('summary',v.authors.slice(0,4).join('、')+' 等 '+v.authors.length+' 位作者'),el('p',v.authors.join('、')));
  $('authors').append(d)
 }else $('authors').textContent=v.authors.join('、');
 const row=$('paper-actions');
 row.append(button('查看原文',()=>original(),'primary'));
 if(p.format==='PDF'){
  row.append(button('原版式翻译',()=>Desk.translatePdf(rid)),button('中英对照',()=>Desk.bilingual(rid)));
  if(v.pdfReady)row.append(button('查看中文 PDF',()=>Desk.preview({source:'translation',rid},1,'中文译稿 · '+title)))
 }
 row.append(v.status==='已归档'?link('阅读笔记',notes()):review());
 $('home-tab').href=Desk.paperUrl(rid);$('deep-tab').href=Desk.paperUrl(rid,true);
 $('params').href=Desk.url('values')+'&rid='+rid;$('params').textContent='参数证据 '+v.params
}
function overview(v){
 const p=v.paper;
 const part=(host,title)=>{
  const box=el('section',null,'part'),row=el('div',null,'row between');
  row.append(el('h2',title));box.append(row);host.append(box);return box
 };
 const body=$('abstract');
 if(v.summary){
  const intro=part(body,v.externalRecord?'AI 公开摘要概述':'AI 概述');
  if(v.basis)intro.firstChild.append(el('span',v.basis,'muted'));
  intro.append(el('p',v.summary))
 }
 const label=v.externalRecord?'公开摘要':v.abstract&&!v.ended?'原文摘要片段':'原文摘要',abs=part(body,label);
 if(v.abstract){
  abs.firstChild.append(button(v.ended?'翻译摘要':'翻译摘要片段',()=>Desk.translate(v.abstract,label)));
  abs.append(el('p',v.abstract))
 }else abs.append(el('p','未提取到原文摘要，可打开原文查看。','muted'));
 const actions=el('div',null,'row');
 actions.append(button('查看第 '+(v.page||1)+' 页',()=>original(v.page||1)));
 if(p.title)actions.append(button('翻译标题',()=>Desk.translate(p.title,'论文标题')));
 abs.append(actions);
 const terms=[...new Set([...(v.keywords||[]),...v.tags])].filter(Boolean);
 if(terms.length){
  const list=el('div',null,'keywords');
  for(const term of terms)list.append(el('span',term,'badge'));
  part(body,'关键词与标签').append(list)
 }
 const reading=part(body,'论文深读');
 reading.firstChild.append(link('打开深读 →',Desk.paperUrl(rid,true)));
 const count=Object.values(v.fields).filter(rows=>rows.length).length;
 reading.append(el('p','已在 '+count+' / '+Object.keys(v.labels).length+' 个方面找到候选原句。'+(v.analysis?'已保存 AI 中文深读。':'可按页核对原文。'),'muted'));
 const notesBox=$('recent'),row=el('div',null,'row between');
 row.append(el('h2','阅读笔记 '+v.noteCount),v.status==='已归档'?link(v.noteCount?'查看全部':'写笔记',notes()):review());notesBox.append(row);
 if(!v.notes.length)notesBox.append(el('p',v.status==='已归档'?'还没有笔记。添加后，这里会显示最近三条。':'核对归档后即可写笔记。','muted'));
 for(const note of v.notes){
  const a=link('',notes(note.page,note.id),'note');
  a.append(el('b',note.title||'未命名笔记'),el('span',[(note.page?'第 '+note.page+' 页':''),note.body].filter(Boolean).join(' · ')));notesBox.append(a)
 }
 const details=$('details'),list=el('dl');
 details.append(el('h2','文献信息'),list);
 function field(key,value){if(value)list.append(el('dt',key),el('dd',value))}
 field('刊会',p.venue);field('年份',p.year);field('收件',v.date);
 field('文件',[p.format,p.pages?p.pages+' 页':'','已索引 '+p.indexed+' 页'].filter(Boolean).join(' · '));
 if(p.doi){
  field('DOI',p.doi);list.lastChild.append(' ',button('复制',b=>copy(p.doi,b)));
  field('依据',p.doiNote||'题录待核')
 }
 for(const text of [p.note,v.extraction,p.pages&&p.indexed<p.pages?'部分页面未提取到文字。':''])if(text)details.append(el('p',text,'muted'));
 const files=el('div',null,'row');
 files.append(button('打开文件所在位置',b=>Desk.locateFile({rid},b)),Desk.pathButton({rid}));
 details.append(files)
}
async function context(h){
 const data=await api('page',{page:h.page,sid:h.sid});
 const text=el('p',null,'passage'),mark=el('mark',data.quote);
 text.append(data.text.slice(0,data.offset),mark,data.text.slice(data.offset+data.quote.length));
 const row=el('div',null,'row');
 row.append(button('查看原文',()=>original(h.page)),button('翻译原句',()=>Desk.translate(data.quote,'第 '+h.page+' 页原句')));
 dialog('文献 '+rid+' · 文件第 '+data.page+' 页',row,text);
 requestAnimationFrame(()=>mark.scrollIntoView({block:'center'}))
}
function section(host,title){
 const box=el('section',null,'section'),body=el('div');
 box.append(el('h3',title),body);host.append(box);return body
}
function evidence(v){
 const host=$('evidence'),p=v.paper;
 host.append(el('h2','原文摘录'),el('p','本机按关键词提取候选句，请结合上下文判断。页码以原文件为准。','muted'));
 for(const [key,title] of Object.entries(v.labels)){
  const body=section(host,title);
  if(!v.fields[key].length)body.append(el('p',p.indexed?'未定位到明确原句，请查原文。':'此文献缺少可读正文。','muted'));
  for(const h of v.fields[key]){
   const source=el('div',null,'source'),row=el('div',null,'row');
   if(h.tag&&h.tag!=='原文摘录')row.append(el('span',h.tag,'muted'));
   const citation=[p.title,[p.venue,p.year].filter(Boolean).join(' · '),p.format+' 文件第 '+h.page+' 页','“'+h.quote+'”',p.file,p.note?'题录提示　'+p.note:''].filter(Boolean).join('\n');
   row.append(button('第 '+h.page+' 页上下文',()=>context(h)),button('查看原文',()=>original(h.page)),
    button('翻译原句',()=>Desk.translate(h.quote,'第 '+h.page+' 页原句')),button('复制引文与出处',b=>copy(citation,b)));
   if(v.status==='已归档')row.append(link('本页笔记',notes(h.page)));
   source.append(el('p',h.quote),row);body.append(source)
  }
 }
}
function analysis(v,data){
 const b=$('analyze'),status=$('analysis-state'),host=$('analysis');
 b.hidden=v.paper.indexed<2;b.textContent=data?'重新生成中文深读':'生成 AI 中文深读';
 host.replaceChildren();
 status.textContent=data?data.model+' · 基于 '+data.source_count+' 段精选原文。点击证据编号查看上下文。':
   b.hidden?'可检索正文不足两页，暂不能生成中文深读。':'下方可直接查看本机摘录。生成中文深读前会请你确认使用的模型和材料。';
 if(data)for(const [key,label] of Object.entries(v.labels)){
  const body=section(host,label),claims=data.claims.filter(c=>c.field===key);
  if(!claims.length)body.append(el('p','精选材料未给出可核实依据。','muted'));
  for(const c of claims){
   const line=el('p',c.text);
   for(const ref of c.refs){
    const h=data.sources?.find(s=>s.ref===ref);
    if(h)line.append(button(ref+' · 第 '+h.page+' 页',()=>context(h),'ref'))
   }
   body.append(line)
  }
 }
 b.onclick=()=>dialog('生成中文深读',el('p','使用 '+v.routes.read+'。'),
  el('p','将本篇题名和最多 36 段精选原文提交给模型，原文件不会发送。请确认这些材料可以交给该模型处理。'),
  el('p','分析保存在本机，重新生成会更新当前分析。','muted'),
  button('确认并生成',async()=>{
   $('context').close();if(b.disabled)return;
   b.disabled=true;status.textContent='正在生成中文深读…';
   try{analysis(v,await api('analyze',{revision:v.routes.revision}))}
   catch(e){status.textContent=e.message}
   finally{b.disabled=false}
  },'primary'))
}
async function start(){
 $('number').textContent='文献 '+rid;
 const v=await api('paper-home');
 heading(v);overview(v);evidence(v);analysis(v,v.analysis);tabs();
 window.addEventListener('hashchange',tabs);
 notice('');$('profile').hidden=false;
 if(v.paper.format==='PDF')thumbnail().catch(()=>{}) // The optional cover must not block reading.
}
start().catch(e=>notice(e.message));
