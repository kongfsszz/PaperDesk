'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
const show=(id,on)=>$(id).hidden=!on;
const val=(id,text)=>$(id).textContent=text;
const date=t=>new Date(t).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
const run=f=>async (...a)=>{try{await f(...a)}catch(e){error(e)}};
const button=(title,fn,cls='')=>{const b=el('button',title,cls);b.type='button';b.onclick=run(fn);return b};
const click=(id,f)=>$(id).onclick=run(f);
const setOptions=(node,items,selected)=>{node.replaceChildren(...items.map(([id,t])=>new Option(t,id)));if(selected!==undefined)node.value=selected};
function error(e){
 if($('dialog').open)$('dialog').close();
 show('loading',false);show('error',true);val('error',e.message||'操作未完成，请稍后重试。');
 $('error').scrollIntoView({block:'nearest'})
}
async function api(payload,route='workspace'){
 const r=await fetch('/api/'+route,{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':Desk.ticket},body:JSON.stringify(payload),cache:'no-store'});
 if(r.status===403)throw Error('当前连接已过期。请从托盘重新进入，未保存的文字请先复制。');
 if(!r.ok)throw Error((await r.json()).error||'操作未完成，请重试。');
 return route==='workspace'?r.json():r.blob()
}
function dialog(title){
 val('dialogTitle',title);$('dialogBody').replaceChildren();
 if(!$('dialog').open)$('dialog').showModal();
 $('dialog').scrollTop=0;return $('dialogBody')
}
click('close',()=>$('dialog').close());
let catalog={papers:[],projects:[]},mode='',project=null,paper=null,page=1,rows=[],item=null,bin=false;
let dirty=false,saving=null,saveTimer,findTimer,serial=0,renderId=0,loadId=0,src='',asText=false;
let pending=0,editingProject=false;
const owner=()=>mode==='notes'?{rid:paper.id}:{project:project.id};
const writable=()=>!bin&&!(mode==='write'&&project?.archived);
const target=()=>mode==='notes'?'notes&rid='+paper.id+'&n='+page:'project='+project.id;
function route(replace=false){
 const hash=mode==='notes'&&!paper?'notes':mode==='write'&&!project?'':target()+(item?'&item='+item.id:'');
 Desk.route(hash,replace)
}
function editChanged(){
 if(!writable())return;
 dirty=true;val('saved','等待保存');val('count',$('body').value.length.toLocaleString()+' 字');
 clearTimeout(saveTimer);saveTimer=setTimeout(run(flush),750);
 if(mode==='write')schedule()
}
function merge(data){
 rows=[data,...rows.filter(x=>x.id!==data.id)];
 item=data;route(true);drawList();drawRefs();updateActions()
}
function updateActions(){
 const can=writable();
 for(const id of ['body','title','kind','scope','save','quote'])$(id).disabled=!can;
 $('newEntry').disabled=mode==='write'&&!!project?.archived;
 show('save',can);show('history',!!item&&can);show('remove',!!item&&(can||bin&&!(mode==='write'&&project?.archived)));
 val('remove',bin?'还原':'移入回收站');
 show('links',mode==='write'&&!!item?.refs?.length);
 show('evidence',mode==='write'&&can);
}
async function flush(){
 clearTimeout(saveTimer);
 if(saving)await saving;
 if(!dirty)return;
 const d={...owner(),op:'save',body:$('body').value,title:$('title').value,kind:$('kind').value,page:Number($('scope').value)||0};
 if(item)Object.assign(d,{id:item.id,rev:item.rev});
 if(!d.body.trim()&&!d.title.trim()&&!item){dirty=false;val('saved','');return}
 dirty=false;val('saved','保存中…');
 saving=(async()=>{
  try{
   const result=await api(d);
   merge(result.entry);
   val('saved',dirty?'等待保存':'已保存 · '+date(item.updated));
   show('error',false)
  }catch(e){
   dirty=true;val('saved','未保存');throw e
  }finally{saving=null}
 })();
 await saving;
 if(dirty)await flush()
}
function chooseScope(n){
 const available=[...new Set([page,n].filter(x=>x>0))];
 setOptions($('scope'),[...available.map(k=>[k,'第 '+k+' 页笔记']),[0,'整篇心得']],n)
}
function selectItem(x,changeRoute=true){
 clearTimeout(saveTimer);dirty=false;item=x;show('error',false);
 $('title').value=x?.title||'';$('body').value=x?.body||'';
 $('kind').value=x?.kind||(['灵感','句子','段落'].includes($('kindFilter').value)?$('kindFilter').value:'灵感');
 if(mode==='notes')chooseScope(x?x.page:page);
 val('count',$('body').value.length.toLocaleString()+' 字');
 val('saved',x?'已保存 · '+date(x.updated):bin?'回收站':'新记录');
 if(changeRoute)route(true);
 drawList();drawRefs();updateActions();schedule()
}
function drawList(){
 const host=$('list'),q=$('filter').value.trim().toLowerCase(),f=$('kindFilter').value;
 host.replaceChildren();
 const visible=rows.filter(x=>!!x.deleted===bin&&
  (!f||f==='current'&&x.page===page||f==='whole'&&x.page===0||x.kind===f)&&
  (!q||(x.title+' '+x.body).toLowerCase().includes(q)));
 val('deleted',bin?'返回列表':'回收站');
 val('listTitle',bin?'回收站':(mode==='notes'?'笔记':'写作片段')+' · '+visible.length);
 for(const x of visible){
  const b=button('',async()=>{
   await flush();
   const latest=rows.find(y=>y.id===x.id);
   if(mode==='notes'&&latest.page&&latest.page!==page){page=latest.page;renderPage()}
   selectItem(latest)
  });
  b.append(el('b',x.title||x.body.trim().slice(0,52)),
     el('span',(mode==='notes'?(x.page?'第 '+x.page+' 页':'整篇心得'):x.kind)+'　'+date(x.updated)+(x.refs.length?' · '+x.refs.length+' 条证据':'')));
  b.setAttribute('aria-current',String(x.id===item?.id));host.append(b)
 }
 if(!visible.length)host.append(el('p',bin?'回收站为空。':q||f?'没有匹配的记录。':mode==='notes'?'可为当前页写多条笔记，或切换到整篇心得。':'写下第一条灵感，系统会自动保存。'))
}
function resetList(){
 bin=false;$('filter').value='';
 setOptions($('kindFilter'),mode==='notes'?[['','全部笔记'],['current','只看本页'],['whole','整篇心得']]:[['','全部类型'],['灵感','灵感'],['句子','句子'],['段落','段落']])
}
async function changeEntry(op,data={}){
 await flush();
 if(!item)throw Error('请先保存一条记录。');
 const changing=item.id,view=loadId;
 const r=await api({...owner(),op,id:item.id,rev:item.rev,...data});
 if(view!==loadId||item?.id!==changing)return;
 merge(r.entry);
 if(dirty||saving)return;
 if(op==='attach'||op==='detach'){
  val('saved','已保存 · '+date(item.updated));
  if(lastReport)renderMatches(lastReport);
  return
 }
 if(op==='trash'||op==='restore')selectItem(rows.find(x=>!!x.deleted===bin)||null);
 else selectItem(r.entry)
}
click('newEntry',async()=>{
 await flush();bin=false;
 $('filter').value='';selectItem(null);
 if(mode==='notes'&&$('kindFilter').value==='whole')chooseScope(0);
 $('body').focus()
});
click('save',async()=>{await flush();if(!item)$('body').focus()});
click('remove',async()=>{if(!bin&&!confirm('将这条记录移入回收站？之后可以还原。'))return;await changeEntry(bin?'restore':'trash')});
click('deleted',async()=>{
 await flush();bin=!bin;$('filter').value='';$('kindFilter').value='';
 selectItem(rows.find(x=>!!x.deleted===bin)||null)
});
click('history',async()=>{
 await flush();if(!item)return;
 const content=dialog('历史版本');
 async function list(before){
  const {history}=await api({...owner(),op:'history',id:item.id,before});
  for(const h of history){
   const line=el('div',undefined,'version');
   line.append(el('b',date(h.updated)+' · 版本 '+h.rev+'　'+h.title),el('p',h.body,'longtext'),
     el('p',h.refs.length+' 条关联证据'),button('恢复此版本',async()=>{
      if(!confirm('恢复此版本？现有版本也会保存在历史中。'))return;
      await changeEntry('revert',{version:h.rev});$('dialog').close()
     }));content.append(line)
  }
  if(!content.children.length)content.append(el('p','还没有更早的版本。'));
  if(history.length===20){
   const more=button('更早版本',async()=>{more.remove();await list(history[19].rev)});content.append(more)
  }
 }
 await list()
});
for(const id of ['title','body'])$(id).oninput=editChanged;
for(const id of ['scope','kind'])$(id).onchange=()=>{if(item||$('body').value||$('title').value)editChanged()};
$('kindFilter').onchange=drawList;$('filter').oninput=drawList;
window.addEventListener('beforeunload',e=>{if(dirty||saving||pending){e.preventDefault();e.returnValue=''}});
window.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'&&!$('layout').hidden){e.preventDefault();run(flush)()}});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&dirty)run(flush)()});
document.addEventListener('click',e=>{
 const a=e.target.closest('a[href]');
 if(a&&(dirty||saving)&&!a.target&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey){
  e.preventDefault();run(async()=>{await flush();location.href=a.href})()
 }
},true);
function form(rename=false){
 editingProject=rename;show('projectForm',true);
 val('formTitle',rename?'修改稿件名称':'新建稿件');val('create',rename?'保存名称':'创建稿件');
 $('projectName').value=rename?project.title:'';
 show('cancel',!!project);$('projectName').focus()
}
click('newProject',async()=>{await flush();form()});
click('rename',async()=>{await flush();form(true)});
click('cancel',()=>show('projectForm',false));
$('projectForm').onsubmit=run(async e=>{
 e.preventDefault();await flush();
 const result=await api({op:editingProject?'rename':'create',project:editingProject?project.id:null,title:$('projectName').value});
 await openView('write',{project:result.project})
});
click('archive',async()=>{
 await flush();if(!project.archived&&!confirm('归档这篇稿件？所有片段和证据会保留，恢复后可继续编辑。'))return;
 await api({op:'archive',project:project.id,archived:!project.archived});
 await openView('write',{project:project.id})
});
$('projects').onchange=run(async()=>{
 const id=+$('projects').value;$('projects').value=project.id;
 await openView('write',{project:id})
});
function listPapers(){
 const q=$('findPaper').value.toLowerCase().trim();
 const number=Desk.paperNumber(q,catalog.papers),match=Desk.authorMatcher(q);
 const shown=catalog.papers.filter(p=>number?String(p.id)===number:!q||p.authors?.some(match)||[p.zh,p.title,p.doi].join(' ').toLowerCase().includes(q));
 setOptions($('papers'),[['',shown.length?'请选择论文':'未找到匹配文献'],...shown.map(p=>[p.id,'文献 '+p.id+' · '+(p.notes?'['+p.notes+' 条笔记] ':'')+(p.zh||p.title)])],paper?.id||'');
 $('papers').disabled=!shown.length
}
$('findPaper').oninput=listPapers;
$('papers').onchange=run(async()=>{const id=+$('papers').value;$('papers').value=paper?.id||'';if(id)await openView('notes',{rid:id})});
function clearReader(){
 renderId++;if(src){URL.revokeObjectURL(src);src=''}
 $('sheet')?.remove();val('pageText','')
}
async function renderPage(){
 clearReader();
 const token=renderId;
 $('number').value=page;$('number').max=paper.pages;
 val('pages',paper.pages);$('prev').disabled=page<=1;$('next').disabled=page>=paper.pages;
 show('zoom',!asText);show('textMode',paper.format==='PDF');val('textMode',asText?'查看原页':'查看文字');
 show('pageText',false);show('excerpt',false);
 show('pageInfo',true);val('pageInfo','正在读取原文…');
 $('canvas').scrollTop=0;
 try{
  const d={rid:paper.id,page};
  const content=asText?await api({...d,op:'page'}):await api(d,'read-preview');
  if(token!==renderId)return;
  show('pageInfo',false);
  if(asText){val('pageText',content.text);show('pageText',true);show('excerpt',true)}
  else{
   const sheet=new Image();sheet.id='sheet';sheet.alt='论文原页 · 文件第 '+page+' 页';
   src=URL.createObjectURL(content);sheet.src=src;
   await sheet.decode();
   if(token===renderId)$('canvas').append(sheet)
  }
 }catch(e){if(token===renderId)val('pageInfo','无法读取此页，请尝试打开原件。'+e.message)}
}
async function turn(n){
 await flush();
 if(!Number.isInteger(n)||n<1||n>paper.pages){$('number').value=page;throw Error('页码超出文件范围。')}
 if(n===page)return;
 page=n;bin=false;$('filter').value='';
 if($('kindFilter').value==='whole')$('kindFilter').value='';
 selectItem(null);await renderPage()
}
click('prev',()=>turn(page-1));click('next',()=>turn(page+1));
$('number').onchange=run(()=>turn(Number($('number').value)));
$('number').onkeydown=e=>{if(e.key==='Enter')$('number').blur()};
click('zoom',()=>{const big=$('canvas').classList.toggle('large');val('zoom',big?'适合宽度':'放大')});
click('textMode',()=>{asText=!asText;return renderPage()});
click('openOriginal',()=>Desk.openOriginal(paper.id,page,paper.zh||paper.title));
click('locateOriginal',()=>Desk.locateFile({rid:paper.id},$('locateOriginal')));
let copyOriginal;
function selectedText(){
 const s=getSelection();
 if(!s.rangeCount||!$('pageText').contains(s.anchorNode)||!$('pageText').contains(s.focusNode)||!s.toString().trim())throw Error('请在左侧原文中选中一段文字。');
 if(s.toString().trim().length>1200)throw Error('每次请摘录 1200 字以内。');
 return s.toString().trim()
}
for(const id of ['quote','quoteWrite'])$(id).onmousedown=e=>e.preventDefault();
click('quote',()=>{
 const t=selectedText(),node=$('body');
 const s=(node.value?'\n\n':'')+'「'+t+'」\n— 文件第 '+page+' 页\n';
 if(node.value.length+s.length>20000)throw Error('当前笔记过长，请另建一条笔记。');
 node.value+=s;node.focus();editChanged()
});
click('quoteWrite',async()=>{
 const source={rid:paper.id,page,quote:selectedText()};
 await flush();
 const host=dialog('关联原句到写作片段');
 const projects=catalog.projects.filter(p=>!p.archived);
 host.append(el('blockquote',source.quote));
 if(!projects.length){host.append(el('p','请先在“我的稿件”中新建稿件和片段。'));return}
 const select=el('select'),clips=el('select');
 select.setAttribute('aria-label','目标稿件');clips.setAttribute('aria-label','目标片段');
 setOptions(select,projects.map(p=>[p.id,p.title]));
 let options=[];
 const attach=button('确认关联',async()=>{
  const target=options.find(x=>x.id===+clips.value);
  if(!target)return;
  await api({op:'attach',project:target.project,id:target.id,rev:target.rev,source});
  $('dialog').close();val('saved','原句已关联到所选稿件')
 },'primary');
 host.append(select,clips,attach);
 select.onchange=run(async()=>{
  const id=+select.value;attach.disabled=true;clips.replaceChildren();
  const result=await api({op:'entries',project:id});
  if(id!==+select.value)return;
  options=result.entries.filter(x=>!x.deleted);attach.disabled=!options.length;
  setOptions(clips,options.length?options.map(x=>[x.id,x.kind+' · '+(x.title||x.body.slice(0,45))]):[['','请先在该稿件中保存片段']])
 });
 await select.onchange()
});
function sourceBox(h,index,claim){
 const box=el('div',undefined,'source');
 const a=h.assessment;
 if(a){
  const badge=el('div',undefined,'checkline '+a.tone);
  const earlier=index!==undefined&&h.claim;
  badge.append(el('b',a.label),el('span',(earlier?'关联时的':'')+a.mode));box.append(badge);
  if(earlier){
   box.append(el('p','核查原句　'+h.claim));
   if(!$('body').value.includes(h.claim))box.append(el('p','正文已变化，请重新核查。','warning'))
  }
 }
 const quote=el('blockquote',h.quote);
 if(a?.basis&&h.quote.includes(a.basis)){
  const i=h.quote.indexOf(a.basis);
  quote.replaceChildren(h.quote.slice(0,i),el('mark',a.basis),h.quote.slice(i+a.basis.length))
 }
 box.append(el('b',h.title),el('p',[h.venue,h.year,'文件第 '+h.page+' 页',h.tag].filter(Boolean).join(' · ')),quote);
 if(a)box.append(el('p',a.reason,'reason'));
 if(a?.caution)box.append(el('p',a.caution,'warning'));
 if(h.keys)box.append(el('p','匹配词　'+h.keys.join('、')));
 const bar=el('div',undefined,'actions');
 bar.append(button('上下文',async()=>{
  const p=await api({op:'page',rid:h.rid,page:h.page});
  const host=dialog('文件第 '+h.page+' 页 · '+h.title),body=el('div',undefined,'longtext');
   const pos=Number.isInteger(h.offset)?Array.from(p.text).slice(0,h.offset).join('').length:0;
   const i=p.text.startsWith(h.quote,pos)?pos:p.text.indexOf(h.quote);
  if(i<0)body.textContent='原页已变化，请打开原件核对。';
  else{body.append(p.text.slice(0,i),el('mark',h.quote),p.text.slice(i+h.quote.length))}
  host.append(body);body.querySelector('mark')?.scrollIntoView({block:'center'})
 }));
 const link=el('a','原页与笔记 ↗');link.href=Desk.url('writing')+'#notes&rid='+h.rid+'&n='+h.page;
 bar.append(link);
 if(index===undefined){
  const attached=item?.refs.some(x=>x.rid===h.rid&&x.page===h.page&&x.quote===h.quote);
  const add=button(attached?'已关联':'关联本段',()=>changeEntry('attach',{source:{...h,claim}}),'primary');
  add.disabled=!!attached;bar.append(add)
 }else if(writable()){
  bar.append(button('取消关联',()=>changeEntry('detach',{index}),'plain'))
 }
 box.append(bar);return box
}
function drawRefs(){
 const linked=$('linked');linked.replaceChildren();
 if(item)for(const [i,h] of item.refs.entries())linked.append(sourceBox(h,i))
}
let lastReport=null;
function schedule(){
 lastReport=null;
 clearTimeout(findTimer);serial++;$('matches').replaceChildren();val('matchInfo','');
 if(mode!=='write'||!writable()||!project)return;
 if(!$('body').value.trim()){val('matchInfo','写下需要查证的文字后，候选原句和页码会出现在这里。');return}
 if($('auto').checked&&$('body').value.trim().length>=6){
  val('matchInfo','输入结束后自动查找…');
  findTimer=setTimeout(run(search),1100)
 }
}
async function search(ai=false){
 clearTimeout(findTimer);
 const text=$('body').value.trim(),seq=++serial;
 if(!text){$('body').focus();return}
 try{
  const payload={op:'match',text};
  if(ai===true){
   const config=await api({op:'review-model'});
   if(seq!==serial)return;
   if(!confirm('使用 '+config.model+' 核查本段？\n将发送本段前 8 句（每句最多 400 字），以及本机检索到的候选原句与相邻文字。最多请求两次，可能消耗额度。不会发送整篇稿件或 PDF。')){
    if(lastReport)renderMatches(lastReport);else await search();
    return
   }
   Object.assign(payload,{op:'review-claims',revision:config.revision,confirm:true});
   $('aiMatch').disabled=true;
   val('matchInfo','正在扩展检索词并逐句核对证据…')
  }else val('matchInfo','正在本机索引中查找…');
  const v=await api(payload);
  if(seq!==serial)return;
  renderMatches(v)
 }catch(e){
  if(seq!==serial)return;
  if(ai===true&&!lastReport)await search();
  if(text===$('body').value.trim())val('matchInfo',e.message)
 }finally{if(ai===true)$('aiMatch').disabled=false}
}
function renderMatches(v){
  lastReport=v;
  $('matches').replaceChildren();
  const total=v.claims.reduce((s,c)=>s+c.hits.length,0);
  val('matchInfo',total+' 条候选 · '+v.claims.length+' 句'+(v.ai?' · AI 已核查 '+v.checked+' 条，仍需人工核对':' · 本地提示')+(v.partial?'。仅处理前 8 句，每句最多 400 字。':''));
  for(const claim of v.claims){
   const section=el('section');
   section.append(el('h3',claim.claim));
   if(!claim.hits.length)section.append(el('p','未找到匹配依据。可以换用更具体的关键词，或补充英文术语。'));
   for(const h of claim.hits)section.append(sourceBox(h,undefined,claim.claim));
   $('matches').append(section)
  }
}
click('match',()=>search());click('aiMatch',()=>search(true));$('auto').onchange=schedule;
click('pickQuote',async()=>{await flush();await openView('notes',{})});
async function exportText(){
 await flush();
 const name=mode==='write'?project.title:paper.title;
 const lines=['# '+name,''];
 for(const x of rows.filter(x=>!x.deleted).reverse()){
  lines.push('## '+(mode==='notes'?(x.page?'文件第 '+x.page+' 页':'整篇心得'):x.kind)+'　'+x.title,'',x.body,'');
  for(const h of x.refs)lines.push('> '+h.quote.replaceAll('\n','\n> '),'',h.title+' · 文件第 '+h.page+' 页'+(h.doi?' · DOI '+h.doi:''),'')
 }
 const a=el('a'),url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/markdown;charset=utf-8'}));
 a.href=url;a.download=name.replace(/[\\/:*?"<>|]/g,'_').slice(0,80)+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),20000)
}
click('export',exportText);click('exportNotes',exportText);
// ChatVault progress is read-only and stays outside the editor and AI requests.
let vaultData=null,vaultSeq=0,vaultBusy=false;
function projectOptions(){
 setOptions($('projects'),catalog.projects.map(x=>[x.id,(x.archived?'[已归档] ':'')+x.title]),project.id)
}
function vaultPath(row,source){
 const loc=el('details',undefined,'vault-files');
 loc.append(el('summary','目录和关联文件'));
 if(source.root){
  const r=el('div',undefined,'row');
  const copy=button('复制目录',async()=>{
   try{await navigator.clipboard.writeText(source.root);copy.textContent='已复制'}
   catch{copy.textContent='请选中目录复制'}
  },'plain');
  r.append(el('code',source.root),copy);loc.append(r)
 }
 loc.append(el('p',source.files||'项目还没有记录关联文件。'));
 row.append(loc)
}
function paintVault(data){
 vaultData=data;
 const n=data.candidates.length,active=data.enabled&&!data.problem;
 val('vaultButton',!data.enabled?'连接 ChatVault':data.problem?'ChatVault · 暂停':n?'ChatVault · '+n+' 待选':'ChatVault · 已连接');
 const rows=data.sources.filter(s=>s.project===project?.id),panel=$('vaultPanel');
 const existing=panel.querySelector('details[open]')?.closest('article')?.dataset.key;
 panel.replaceChildren();panel.hidden=!rows.length;
 for(const s of rows){
  const block=el('article'),heading=el('div',undefined,'row'),info=el('div',undefined,'actions');
  block.dataset.key=s.key;
  info.append(el('b','Codex 写作进度'),el('span',s.title,'muted'));
  heading.append(info,el('span',(s.frozen||!active?'上次记录':'ChatVault')+' · '+date(s.stamp)+' · v'+s.version,'muted'));
  const cols=el('div',undefined,'vault-grid');
  for(const [title,value] of [['最近完成',s.progress],['下一步',s.next]]){
   const cell=el('div');cell.append(el('h3',title),el('p',value||'暂无记录'));cols.append(cell)
  }
  block.append(heading,cols);vaultPath(block,s);
  if(s.key===existing)block.querySelector('details').open=true;
  panel.append(block)
 }
}
function refreshProjects(data){
 const list=data.projects;
 const signature=ps=>JSON.stringify(ps.map(x=>[x.id,x.title,x.archived]));
 if(signature(list)!==signature(catalog.projects)){
  const old=new Map(catalog.projects.map(x=>[x.id,x]));
  catalog.projects=list.map(x=>({...old.get(x.id),...x}));
  if(project)projectOptions()
 }
}
async function vaultChange(action){
 if(vaultBusy)return;
 vaultBusy=true;vaultSeq++;
 const host=$('dialogBody');
 try{
  const data=await api(action);
  if(mode!=='write')return;
  refreshProjects(data);paintVault(data);
  if(!$('dialog').open||!host.querySelector('.vault-config'))return;
  const first=!project&&!$('projectName').value.trim()&&data.projects.find(p=>!p.archived);
  if(data.selected||first){
   $('dialog').close();
   await openView('write',{project:data.selected||first.id});
  }else vaultManager(action.op==='vault-sync')
 }catch(e){
  if($('dialog').open&&host.querySelector('.vault-config')){
   const error=el('p',e.message,'vault-error');error.setAttribute('role','alert');host.prepend(error)
  }else throw e
 }finally{vaultBusy=false}
}
function vaultManager(refreshed=false){
 const d=vaultData;
 if(!d)return;
 const host=dialog('ChatVault 联动'),config=el('div',undefined,'vault-config'),bar=el('div',undefined,'row');
 const active=d.enabled&&!d.problem;
 bar.append(el('h3',!d.enabled?'自动记录已关闭':d.problem||'每分钟同步一次'),button(d.enabled?'暂停联动':'开启联动',
  ()=>vaultChange({op:'vault-toggle',enabled:!d.enabled}),d.enabled?'':'primary'));
 config.append(bar,el('p','只读取本机 ChatVault 已保存的项目进度、下一步、目录和关联文件。明确的论文自动建稿，存疑的由你选择。不会读取聊天记录、覆盖手写片段或调用 AI。'));
 host.append(config);
 if(d.enabled)config.append(button('立即同步',()=>vaultChange({op:'vault-sync'}),'plain'));
 if(active&&refreshed){
  const status=el('span','已同步 · '+new Date().toLocaleTimeString('zh-CN'),'muted');
  status.setAttribute('role','status');config.append(status)
 }
 if(!active)host.append(el('p','已保存的稿件和进度会保留。请确认 ChatVault 已开启自动交接，且对应项目为自动模式。'));
 function card(src,parent){
  const box=el('section',undefined,'vault-choice');
  box.append(el('h3',src.title),el('p',src.root||'未记录目录'));parent.append(box);return box
 }
 if(active){
  host.append(el('h3','待选稿件 · '+d.candidates.length));
  if(!d.candidates.length)host.append(el('p','没有需要核对的项目。'));
  for(const c of d.candidates){
   const box=card(c,host),sel=el('select'),bar=el('div',undefined,'actions');
   sel.setAttribute('aria-label',c.title+' 的关联方式');
   setOptions(sel,[['','选择关联方式'],['new','单独新建稿件'],...d.projects.filter(p=>!p.archived).map(p=>[p.id,'关联到「'+p.title+'」'])]);
   const link=button('确认关联',()=>vaultChange({op:'vault-link',key:c.key,project:sel.value==='new'?null:+sel.value}),'primary');
   link.disabled=true;sel.onchange=()=>{link.disabled=!sel.value};
   bar.append(link,button('忽略',()=>vaultChange({op:'vault-ignore',key:c.key}),'plain'));
   box.append(el('p',c.reason),sel,bar)
  }
 }
 if(d.sources.length)host.append(el('h3','已关联 · '+d.sources.length));
 for(const s of d.sources){
  const box=card(s,host),bar=el('div',undefined,'actions'),p=d.projects.find(p=>p.id===s.project);
  bar.append(button('查看稿件',async()=>{$('dialog').close();await openView('write',{project:s.project})},'plain'),
   button('解除关联',()=>vaultChange({op:'vault-unlink',key:s.key,project:s.project}),'plain'));
  box.append(el('p',(s.frozen?'保留上次进度':'同步至')+' · '+p.title),bar)
 }
 if(d.sources.length)host.append(el('p','解除关联将移除同步的进度，保留稿件、手写片段和参考证据。'));
 if(active&&d.ignored.length){
  const group=el('details',undefined,'vault-files');group.append(el('summary','已忽略 · '+d.ignored.length));
  for(const c of d.ignored)card(c,group).append(button('恢复到候选',()=>vaultChange({op:'vault-restore',key:c.key}),'plain'));
  host.append(group)
 }
}
click('vaultButton',async()=>{
 await flush();
 if(!vaultData){
  const data=await api({op:'vault-sync'});refreshProjects(data);paintVault(data)
 }
 vaultManager()
});
async function refreshVault(){
 if(document.hidden||mode!=='write'||!vaultData?.enabled||vaultBusy||pending||$('dialog').open||
    !$('projectForm').hidden||document.activeElement===$('projects'))return;
 const id=++vaultSeq;
 try{
  const data=await api({op:'vault-sync'});
  if(id!==vaultSeq||mode!=='write'||$('dialog').open||!$('projectForm').hidden)return;
  if(JSON.stringify(data)!==JSON.stringify(vaultData)){
   refreshProjects(data);paintVault(data)
  }
 }catch{val('vaultButton','ChatVault · 重试');vaultData=null}
}
setInterval(refreshVault,60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshVault()});

async function openView(view,params={},restore=false){
 await flush();
 const seq=++loadId;
 pending++;
 try{
  clearTimeout(findTimer);serial++;clearReader();
  show('loading',true);show('error',false);show('layout',false);show('projectForm',false);
  mode=view;
  for(const [k,id] of [['write','tabWrite'],['notes','tabNotes']]){
   $(id).setAttribute('aria-pressed',String(mode===k))
  }
  copyOriginal?.remove();
  $('locateOriginal').disabled=$('openOriginal').disabled=$('exportNotes').disabled=true;
  show('write',mode==='write');show('notes',mode==='notes');
  show('reader',mode==='notes');show('scope',mode==='notes');show('kind',mode==='write');
  $('layout').classList.toggle('reading',mode==='notes');
  document.title=({notes:'阅读笔记',write:'论文写作'})[mode]+' · 科研工作台';
  window.scrollTo(0,0);
  vaultSeq++;
  show('vaultPanel',false);
  const vault=view==='write'?await api({op:'vault-sync'}).catch(()=>null):null;
  if(seq!==loadId)return;
  const data=await api({op:'catalog'});if(seq!==loadId)return;
  catalog=data;
  if(mode==='write'){
   const id=+params.project||Number(sessionStorage.getItem('deskProject'));
   project=catalog.projects.find(x=>x.id===id)||catalog.projects[0];
   show('projectRow',!!project);show('newProject',!!project);
   vaultData=vault;
   if(vault)paintVault(vault);else val('vaultButton','ChatVault · 重试');
   if(!project){form();route(restore);return}
   sessionStorage.setItem('deskProject',project.id);
   projectOptions();
   val('archive',project.archived?'恢复为进行中':'归档稿件');
   $('body').placeholder='写下一个想法，或粘贴需要查证的论文段落…'
  }else{
   const byId=catalog.papers.find(x=>x.id===+params.rid);
   paper=byId||(!params.rid&&catalog.papers[0]);
   $('findPaper').value='';listPapers();show('noPaper',!paper);
   $('locateOriginal').disabled=$('openOriginal').disabled=$('exportNotes').disabled=!paper;
   if(paper){
    copyOriginal=Desk.pathButton({rid:paper.id});
    $('locateOriginal').after(copyOriginal)
   }
   if(!paper){val('noPaper',params.rid?'这篇论文暂时无法打开，请核对归档状态或另选论文。':'请先在论文库中归档一篇论文。');route(restore);return}
   paper.pages=Math.max(1,+paper.pages||paper.indexed||1);
   page=Math.min(paper.pages,Math.max(1,Math.trunc(+params.n)||1));
   asText=paper.format!=='PDF';val('paperTitle',paper.zh||paper.title);$('body').placeholder='记下阅读感受、疑问或值得引用的细节…';
   renderPage()
  }
  resetList();
  const answer=await api({...owner(),op:'entries'});if(seq!==loadId)return;
  rows=answer.entries;
  const focus=rows.find(x=>x.id===+params.item&&!x.deleted)||(mode==='write'?rows.find(x=>!x.deleted):null);
  selectItem(focus||null,false);route(restore);show('layout',true)
 }finally{pending--;if(seq===loadId)show('loading',false)}
}
click('tabWrite',()=>openView('write'));click('tabNotes',()=>openView('notes'));
function loadRoute(p){
 const view=p.has('notes')?'notes':'write';
 return openView(view,Object.fromEntries(p),true)
}
Desk.listen(run(loadRoute));
run(loadRoute)(Desk.initial);
