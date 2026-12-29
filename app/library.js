'use strict';
const $=id=>document.getElementById(id),make=(t,s,c)=>{const e=document.createElement(t);if(s!==undefined)e.textContent=s;if(c)e.className=c;return e};
let demos;
if(!Desk.file){
 const tools=document.querySelector('.home-tools');
 tools?.append(fileButton('本地翻译',()=>Desk.translate()),fileButton('PDF 中英对照',()=>Desk.bilingual(0)));
}
let pageHits=null,scanID=0;
function clearPages(){pageHits=null;scanID++;$('scan').disabled=sample;$('scan').textContent='查找全文和页码'}
function sourceList(r){return r.sources?.length?r.sources:[r.source||'试跑示例']}
function link(label,url){const a=make('a',label);a.href=url;a.target='_blank';a.rel='noopener';return a}
function internal(label,key,hash=''){
 const a=make('a',label);a.href=Desk.url(key)+hash;return a
}
function original(label,r,n){
 const btn=fileButton(label.replace(/ ↗/g,''),()=>Desk.openOriginal(r.id,n||1,r.zh||r.title),'original-link');
 btn.title='在当前页面查看本地原文';
 return btn
}
function loadChunk(group){
 if(!Desk.file)return Desk.library({op:'pages',volume:group}).then(d=>d.pages);
 return new Promise((resolve,reject)=>{
  const tag=document.createElement('script');
  tag.src='./运行数据/全文/pages-'+Number(group)+'.js?r='+(window.libraryHealth?.revision||0);
  tag.onload=()=>{tag.remove();const d=window.paperPages||[];window.paperPages=null;resolve(d)};
  tag.onerror=()=>{tag.remove();reject(new Error('读取失败'))};document.head.append(tag)
 })
}
async function pageSearch(){
 if(pageHits){clearPages();draw();return}
 const q=$('query').value.toLowerCase().trim();
 if(!q){$('hits').textContent='请输入要在 PDF 原文中查找的词或短语。';$('query').focus();return}
 const serial=++scanID,rows=new Map(),chunks=[...new Set(src.map(r=>r.volume).filter(Number.isInteger))];
 $('scan').disabled=true;
 try{
  for(let i=0;i<chunks.length;i++){
   if(serial!==scanID)return;
   $('hits').textContent='正在查找本机正文　'+(i+1)+' / '+chunks.length;
   const part=await loadChunk(chunks[i]);
   let previous=null;
   for(const [rid,n,raw] of part){
    if(previous&&previous.id===rid&&previous.n===n-1&&q.includes(' ')){
      const end=previous.tail.replace(/\s*Authorized licensed use limited to:.*/i,'').replace(/\s+Fig\.\s*\d+\..{0,270}$/i,'').trim();
      const start=raw.slice(0,550).replace(/^Research Article Vol\. .{0,130}?\/ Journal of Optical Communications and Networking \w+\s+/i,'').trim();
      const joined=end+' '+start,idx=joined.toLowerCase().indexOf(q);
      if(idx>=0&&idx<end.length&&idx+q.length>end.length){
        if(!rows.has(rid))rows.set(rid,[]);
        if(rows.get(rid).length<4)rows.get(rid).push({page:n-1,next:n,pre:end.slice(Math.max(0,idx-59),idx),key:end.slice(idx)+' [跨页] '+start.slice(0,idx+q.length-end.length-1),post:start.slice(idx+q.length-end.length-1,idx+q.length-end.length+94)});
      }
    }
    previous={id:rid,n,tail:raw.slice(-950)};
    const idx=raw.toLowerCase().indexOf(q);if(idx<0)continue;
    if(!rows.has(rid))rows.set(rid,[]);
    const at=rows.get(rid);if(at.length<4)at.push({page:n,pre:raw.slice(Math.max(0,idx-59),idx),key:raw.slice(idx,idx+q.length),post:raw.slice(idx+q.length,idx+q.length+94)})
   }
  }
  if(serial!==scanID)return;
  pageHits=rows;$('scan').textContent='返回题录检索';draw()
 }catch{$('hits').textContent='索引分卷未能读取，请启动归档助手后重试。'}
 finally{if(serial===scanID)$('scan').disabled=false}
}
let sample=false,tab='全部',src=[],count=0,stamp='',path='',revision;
$('archiveSettings').href=Desk.url('settings');$('reviewList').href=Desk.url('review');
$('codexEntry').href=Desk.url('settings')+'#tab=connect';
if(!Desk.file){
 for(const key of ['inbox','duplicates']){
  const a=$(key+'Folder'),b=make('button',a.textContent,a.className||'original-link');
  b.type='button';b.onclick=()=>Desk.folder(key);a.replaceWith(b)
 }
}
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(path);$('copy').textContent='已复制'}catch{let r=document.createRange();r.selectNodeContents($('folder'));getSelection().removeAllRanges();getSelection().addRange(r);$('copy').textContent='按 Ctrl+C'}};
let toastSeen=0,toastClock;
function fileButton(label,fn,cls=''){
 const button=make('button',label,cls);button.type='button';
 button.onclick=async()=>{
  button.disabled=true;
  try{await fn()}catch(e){alert(e.message||'请刷新目录后重试。')}finally{button.disabled=false}
 };
 return button
}
function localPdf({op,...source},page=1,title=''){
 return Desk.preview({...source,source:op},page,title||source.name||'补充材料')
}
function confirmFile(title,lines,label,task,danger=false){
 const dlg=make('dialog',undefined,'file-dialog'),bar=make('div',undefined,'controls');
 const cancel=make('button','取消');cancel.onclick=()=>dlg.close();
 const accept=fileButton(label,async()=>{
  cancel.disabled=true;
  try{await task();dlg.close()}finally{cancel.disabled=false}
 },danger?'remove-copy':'pri');
 dlg.oncancel=e=>{if(accept.disabled)e.preventDefault()};
 dlg.onclose=()=>dlg.remove();
 bar.append(cancel,accept);
 dlg.append(make('h2',title),...lines.map(line=>make('p',line)),bar);
 document.body.append(dlg);dlg.showModal();cancel.focus()
}
async function checkCopy(r){
 const plan=await Desk.library({op:'copy-check',id:r.id});
 confirmFile('只删除这份下载副本？',[
  '保留文献 '+plan.keepId+'（'+plan.keepStatus+'）　'+plan.keepPath,
  '移入回收站的副本 '+plan.id+'　'+plan.path,
  '两份文件的 SHA-256 完全相同。主论文及其笔记不会改变。可在“核对与查重 → 回收站”还原副本。'
 ],'移至论文回收站',async()=>{
  const result=await Desk.library({op:'copy-trash',id:plan.id,rev:plan.rev,keepId:plan.keepId,keepRev:plan.keepRev,confirmation:'删除副本 '+plan.id});
  await catalog();updateHealth();
  fileNotice(result.warning||'已保留文献 '+plan.keepId+'，副本 '+plan.id+' 已移入论文回收站。',true)
 },true)
}
function fileNotice(message,recover=false){
 const box=$('fileNotice');box.hidden=false;box.replaceChildren(make('span',message));
 if(recover)box.append(internal('查看回收站','review','#trash'));
 box.append(fileButton('知道了',()=>{box.hidden=true},'original-link'))
}
async function attachSupplement(name){
 const plan=await Desk.library({op:'supplement-check',name});
 confirmFile('将补充材料放在这篇论文旁边？',[
  '首页原题匹配文献 '+plan.id+'　'+plan.zh,
  plan.title,
  '这份 '+plan.pages+' 页的 PDF 将从收件箱移到 '+plan.path,
  '材料关联到主论文，不单独计入文献数量。'
 ],'确认关联并移动',async()=>{
  const saved=await Desk.library({op:'supplement-attach',name,id:plan.id,rev:plan.rev,path:plan.path,digest:plan.digest,confirm:true});
  await catalog();updateHealth();
  fileNotice(saved.warning||'已关联文献 '+plan.id+'。在论文库搜索补充材料的文件名即可找到主论文。')
 })
}
let lastIssues='',lastMuted='';
const mutedInbox=make('details',undefined,'muted-inbox');
mutedInbox.hidden=true;$('errors').after(mutedInbox);
const isMuted=r=>r.status==='待确认'&&!!r.reminderKey&&window.libraryHealth?.mutedKeys?.includes(r.reminderKey);
const inTab=(r,key)=>key==='全部'||(isMuted(r)?key==='已关闭提醒':key===r.status);
function reminderButton(entry,muted,cls=''){
 const target=entry.id?{rid:entry.id}:{name:entry.name};
 const toggle=fileButton(muted?'恢复提醒':'不再提醒',async()=>{
  await Desk.library({op:'reminder',...target,key:entry.reminderKey,muted:!muted});
  window.libraryHealth=(await Desk.library({op:'health'})).health;
  updateHealth()
 },cls);
 toggle.title=muted?'重新列入待办':entry.id?'保留原件和检索状态，移出待办和后续一键审核':'文件留在收件箱，不再提醒，文件变化后会重新识别';
 return toggle
}
function inboxIssues(h){
 const box=$('errors'),issues=h?.errors||[],enabled=!!h?.fileActions&&!Desk.file;
 const quiet=h?.mutedInbox||[];
 const key=JSON.stringify([issues,quiet,enabled]);
 if(key===lastIssues)return;
 lastIssues=key;box.hidden=!issues.length;box.replaceChildren();
 mutedInbox.hidden=!quiet.length;
 mutedInbox.replaceChildren(make('summary','已关闭提醒 · '+quiet.length+' 份'));
 for(const e of [...issues,...quiet]){
  const muted=quiet.includes(e);
  const row=make('div',undefined,'inbox-issue'),body=make('div'),tools=make('div',undefined,'controls');
  body.append(make('b',muted?'已关闭提醒':e.supplement?'待关联的补充材料':'收件箱待处理'),make('div',e.name),
    make('div',muted?'原件仍在收件箱，文件变化或恢复提醒后重新检查。':e.supplement?'文件仍在收件箱，尚未关联主论文。':e.error+'。文件未入库，仍在收件箱。'));
  if(enabled){
   const source={source:'inbox-preview',name:e.name};
   tools.append(fileButton('打开文件所在位置',()=>Desk.locateFile(source)),Desk.pathButton(source));
   if(/\.pdf$/i.test(e.name))tools.append(fileButton('查看 PDF',()=>localPdf({op:'inbox-preview',name:e.name})));
   if(e.supplement)tools.append(fileButton('关联主论文',()=>attachSupplement(e.name),'pri'));
   if(e.reminderKey)tools.append(reminderButton(e,muted))
  }else if(!Desk.file)body.append(make('div','重新启动 PaperDesk 后可在此定位文件。'));
  row.append(body,tools);(muted?mutedInbox:box).append(row)
 }
}
function updateHealth(){
 const h=window.libraryHealth,ok=h?.active && Date.now()/1000-h.when<(h.inference?355:20);
 if(home)homeHealth(h,ok);
 $('archiveHint').textContent=!ok?'监测未运行时，新下载文件会保留在收件箱。':h.archiveMode==='rules'?'仅本地规则 · 保留原题和摘要，不调用模型。分类不明确时可手动核对。':h.archiveMode==='model'?'模型归档 · 使用题名和摘要片段生成中文题名、分类与概述。':'请检查模型与归档设置。';
 const t=h?.notice;if(ok&&t?.when>toastSeen&&Date.now()/1000-t.when<20){
  toastSeen=t.when;clearTimeout(toastClock);const tip=$('archiveToast');tip.textContent=t.title+'\n'+t.text;tip.hidden=false;
  toastClock=setTimeout(()=>{tip.hidden=true},6000);tip.onclick=()=>{tip.hidden=true}
 }
 $('live').className=ok?'on':'';
 $('live').textContent=ok?(h.inference?'● 模型正在分析论文':'● 正在监测 · '+h.waiting+' 个待处理'):'○ 监测未运行';
 inboxIssues(h);
 const muted=JSON.stringify(h?.mutedKeys||[]);
 if(lastMuted&&lastMuted!==muted&&stamp&&!sample){
  if(home)homePapers();else draw()
 }
 lastMuted=muted
}
function showAuthors(body,r,match){
 const names=r.authors;
 if(!names?.length)return;
 const row=make('div',undefined,'byline');
 const source=r.authorSource||'题录';
 const label=make('span','作者','author-label');
 label.title='来源：'+source+'。自动提取的署名请以原文为准。';
 row.append(label);
 const selected=names.map(name=>match(name));
 let expanded=false;
 function render(){
  row.replaceChildren(label);
  let hidden=0;
  names.forEach((name,i)=>{
   if(!expanded&&i>=3&&!selected[i]){hidden++;return}
   const b=make('button',name,selected[i]?'author-name matched':'author-name');
   b.type='button';b.title='查看该作者的文献 · '+source;
   b.onclick=()=>{
    history.pushState(null,'');
    $('scope').value='author';$('query').value=name;
    clearPages();draw();$('query').focus();$('query').select()
   };
   row.append(b)
  });
  if(hidden||expanded){
   const b=make('button',expanded?'收起':'另 '+hidden+' 人','author-more');
   b.type='button';b.setAttribute('aria-expanded',String(expanded));
   b.onclick=()=>{expanded=!expanded;render();row.lastChild.focus({preventScroll:true})};
   row.append(b)
  }
 }
 render();body.append(row)
}
const fields=['query','scope','origin','topic','venue','year'];
const defaultPrompt=$('query').placeholder,authorPrompt='输入作者姓名，如 林晓 或 Mei Lin';
function setup(saved=null){
 const data=sample?demos:src;
 clearPages();
 const from=$('origin'),old=from.value;
 from.replaceChildren(new Option('全部来源',''));
 for(const n of new Set(data.flatMap(sourceList)))from.add(new Option(n,n));
 if([...from.options].some(o=>o.value===old))from.value=old;
 from.onchange=draw;
 const main=data.filter(r=>r.status!=='重复下载');
 $('stat').textContent=sample?'正在查看试跑示例':main.length+' 份文献　·　'+main.filter(r=>r.summary).length+' 份中文概述　·　'+main.reduce((sum,r)=>sum+(r.indexedPages||0),0).toLocaleString()+' 页可检索正文';
 for(const [key,label] of [['topic','全部方向'],['venue','全部刊会'],['year','全部发表年']]){
  let sel=$(key),last=sel.value;
  sel.replaceChildren(new Option(label,''));
  const v=Array.from(new Set(data.map(d=>d[key]||'未确认'))).sort();
  if(key==='year')v.reverse();
  v.forEach(n=>sel.add(new Option(n,n)));
  if(v.includes(last))sel.value=last;
  sel.onchange=draw;
 }
 if(saved){
  tab=saved.tab;
  for(const id of fields){
   const el=$(id),value=saved.fields[id]||'';
   if(!el.options||[...el.options].some(o=>o.value===value))el.value=value
  }
 }
 draw();
 if(saved?.fulltext&&!sample)pageSearch()
}
function draw(){
 history.replaceState({tab,sample,fields:Object.fromEntries(fields.map(id=>[id,$(id).value])),fulltext:!!pageHits},'');
 let data=sample?demos:src,q=$('query').value.toLowerCase().trim();
 const tabs=$('tabs');tabs.replaceChildren();
 const groups=['全部','已归档','待确认','重复下载'];
 if(!sample&&(tab==='已关闭提醒'||data.some(isMuted)))groups.push('已关闭提醒');
 for(const key of groups){
  const n=data.filter(r=>inTab(r,key)).length;
  const btn=make('button',key+' '+n);
  btn.setAttribute('aria-pressed',String(key===tab));btn.onclick=()=>{
   if(tab===key)return;
   history.pushState(null,'');tab=key;draw()
  };tabs.append(btn);
 }
 if(tab==='待确认'&&!sample){
  const next=internal('逐篇核对与查重','review');next.className='action';tabs.append(next)
 }
 if(tab==='重复下载'&&!sample)tabs.append(internal('查看回收站','review','#trash'));
 const authorOnly=$('scope').value==='author',match=Desk.authorMatcher(q);
 $('query').placeholder=authorOnly?authorPrompt:defaultPrompt;
 $('scan').hidden=authorOnly;
 const number=pageHits||authorOnly?'':Desk.paperNumber(q,data);
 const byNumber=number?data.find(r=>String(r.id)===number):null;
 const rows=data.filter(r=>{
  if(!inTab(r,tab)||!['topic','venue','year'].every(k=>!$(k).value||$(k).value===(r[k]||'未确认')))return false;
  if($('origin').value&&!sourceList(r).includes($('origin').value))return false;
  if(pageHits)return pageHits.has(r.id);
  if(number)return r===byNumber;
  if(authorOnly)return q?!!r.authors?.some(match):!!r.authors?.length;
  if(q&&r.authors?.some(match))return true;
  return [r.zh,r.title,r.original,r.venue,r.topic,r.year,r.summary,r.doi,r.abstract,...r.tags,...(r.supplements||[]).map(s=>s.name)].join(' ').toLowerCase().includes(q)
 }).sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id);
 $('hits').textContent=authorOnly?(q?'作者匹配 ':'有署名 ')+rows.length+' 条　·　仅按已识别的署名查找，点击姓名可筛选':number?'按文献编号精确查找 · '+rows.length+' 条':
  (pageHits?'正文命中 ':'已显示 ')+rows.length+' 条　·　'+(pageHits?'每份最多展示 4 处，点击页码查看原文':'按收件日期排序');
 const list=$('list');list.replaceChildren();count=0;
 if(!rows.length){
  const el=make('div',undefined,'empty');
  const reason=byNumber?'文献 '+number+' 不在当前筛选范围内':number?'未找到文献 '+number:authorOnly?'当前范围内未找到匹配作者':'没有匹配的记录';
  el.append(make('h2',data.length?reason:'还没有归档论文'));
  if(!data.length){el.append(make('p','启动归档后，将 PDF 放进收件箱。归档完成后，论文会出现在这里。'));let b=make('button','查看演示题录','pri');b.onclick=()=> $('toggle').click();el.append(b)}
  else if(authorOnly){
   el.append(make('p','试试只输入姓氏。部分扫描件或署名不清的论文可能未识别出作者。'));
   const b=make('button','清除筛选');b.onclick=reset;el.append(b)
  }else if(byNumber){
   const b=make('button','清除筛选并查看文献 '+number);
   b.onclick=()=>{tab='全部';for(const id of fields)if(id!=='query')$(id).value='';draw()};
   el.append(b)
  }else{let b=make('button','清除筛选');b.onclick=reset;el.append(b)}
  list.append(el)
 }
 function more(){
  $('more')?.remove();
  for(const r of rows.slice(count,count+60)){
   const el=make('article'),body=make('div'),info=make('aside');
   const trail=make('div',undefined,'place');
   ['文献 '+r.id,r.topic||'方向待定',r.venue||'刊会待定',r.year||'发表年待定'].forEach((s,i)=>{if(i)trail.append(make('span','　/　'));trail.append(document.createTextNode(s))});
   body.append(trail);
   const open=!sample&&r.exists&&/^(论文库|待确认|重复下载)\//.test(r.path)&&!r.path.includes('..'+'/')&&/\.(pdf|caj)$/i.test(r.path);
   const profile=open&&r.status!=='重复下载';
   const title=profile?make('a',r.zh||r.title||r.original):open?original((r.zh||r.title)+' ↗',r):make('strong',r.zh||r.title);
   if(profile){title.href=Desk.paperUrl(r.id);title.title='打开论文主页'}
   title.classList.add('title');
   body.append(title);
   if(r.zh&&r.zh!==r.title)body.append(make('p',r.title,'original'));
   showAuthors(body,r,pageHits||number?()=>false:match);
   if(r.summary){let excerpt=make('p','','synopsis');excerpt.append(make('b',r.externalRecord?'AI 公开摘要概述':r.summaryBasis?'AI 正文概述':'AI 摘要概述'),document.createTextNode(r.summary));body.append(excerpt)}
   if(pageHits&&open){
    for(const part of pageHits.get(r.id)||[]){
     const hit=make('p','','hit');
     hit.append(original((r.kind==='CAJ'?'CAJ':'PDF')+' 第 '+part.page+' 页 ↗　',r,part.page));
     if(part.next)hit.append(original('第 '+part.next+' 页 ↗　',r,part.next));
     hit.append(document.createTextNode('…'+part.pre),make('mark',part.key),document.createTextNode(part.post+'…'));body.append(hit)
    }
   }
   const note=[r.reason,r.version,(r.keywords||[]).join('　·　'),!sample&&!r.exists?'归档路径已变更':''].filter(Boolean);
   if(note.length)body.append(make('p',note.join(' · '),'muted'));
   let d=make('details');d.append(make('summary','文件位置与识别依据'),make('p',r.path),make('p','原名　'+r.original),make('p','依据　'+r.basis));
   const group=make('div','','evidence');
   if(!Desk.file){
    if(profile)group.append(original('查看原文',r));
    if(open&&r.status!=='重复下载'&&/\.pdf$/i.test(r.path)){
     const translatePdf=fileButton('原版式翻译',()=>Desk.translatePdf(r.id),'layout-translate');
     translatePdf.title='翻译整篇 PDF，保留原版式并自动下载';
     group.append(translatePdf,fileButton('中英对照',()=>Desk.bilingual(r.id),'original-link'));
     const pdf=fileButton('查看中文 PDF',()=>Desk.preview({source:'translation',rid:r.id},1,'中文译稿 · '+(r.zh||r.title)),'original-link');
     pdf.dataset.translated=r.id;pdf.hidden=!window.libraryHealth?.translated?.includes(Number(r.id));group.append(pdf)
    }
    if(r.title)group.append(fileButton('翻译标题',()=>Desk.translate(r.title,'论文标题'),'original-link'));
    if(r.abstract)group.append(fileButton('翻译摘要'+(r.ended?'':'片段'),()=>Desk.translate(r.abstract,r.ended?'论文摘要':'摘要片段'),'original-link'))
   }
   if(!sample&&r.status==='已归档')for(const [i,s] of (r.supplements||[]).entries()){
    const label='补充材料'+(r.supplements.length>1?' '+(i+1):'')+' · '+s.pages+' 页 ↗';
    const openSupplement=fileButton(label.replace(' ↗',''),()=>localPdf({op:'supplement-open',rid:r.id,digest:s.digest},1,s.name),'original-link');
    openSupplement.title=s.name;group.append(openSupplement);d.append(make('p','补充材料　'+s.path))
   }
   if(r.abstract){
    const abs=make('details');abs.append(make('summary','展开原文摘要'+(r.ended?'':'片段')),make('p',r.abstract));
    if(r.extraction)abs.append(make('small',r.extraction));group.append(abs);
    if(r.page&&open)group.append(original((r.kind==='CAJ'?'CAJ':'PDF')+' 第 '+r.page+(r.pageEnd?'–'+r.pageEnd:'')+' 页 ↗',r,r.page))
   }
   if(r.excerpt){
     const note=make('details');note.append(make('summary',r.externalRecord?'展开公开摘要转述':'展开概述依据 · 正文首段'),make('p',r.excerpt));group.append(note);
     if(r.externalRecord&&/^https:\/\/ccj\.pku\.edu\.cn\//.test(r.externalRecord))group.append(link('北京大学期刊平台 ↗',r.externalRecord));
     else if(open)group.append(original('PDF 第 1 页 ↗',r,1))
   }
   if(r.alternate&&/^论文库\//.test(r.alternate)&&r.alternate.toLowerCase().endsWith('.pdf')){
    const other=src.find(d=>d.path===r.alternate&&d.exists);
    if(other)group.append(original('查看同题 PDF ↗',other))
   }
   if(r.same)d.append(make('p','已有文件　'+r.same));
   if(r.doi)d.append(make('p','DOI　'+r.doi+'　'+(r.verified||'原文提取，待核')));
   if(r.models?.length)d.append(make('p','模型　'+r.models.join(' · ')));
   if(r.archiveMode==='rules')d.append(make('p','分类方式　本地关键词规则 · 保留原文标题'));
   d.append(make('p','来源　'+sourceList(r).join('、')));
   if(open&&!Desk.file)group.append(fileButton('打开文件所在位置',()=>Desk.locateFile({rid:r.id}),'original-link'),Desk.pathButton({rid:r.id},'original-link'));
   group.append(d);body.append(group);
   info.append(make('span',isMuted(r)?'待确认 · 已关闭提醒':r.status,'label'+(r.status==='已归档'?'':' pending')),make('div','收件 '+r.date),make('div',sourceList(r).join(' / ')));
   if(!sample&&r.status==='重复下载'){
    const kept=src.find(x=>x.path===r.same&&x.status!=='重复下载');
    if(kept?.exists)group.prepend(original('查看保留件 · 文献 '+kept.id+' ↗',kept));
    if(!Desk.file&&window.libraryHealth?.fileActions){
     info.append(fileButton('删除副本…',()=>checkCopy(r),'remove-copy'))
    }else info.append(make('p','请启动新版工作台后处理副本。','muted'))
   }else if(!sample){
    if(r.status==='待确认'){
     const confirmLink=internal('核对或删除','review','#paper='+r.id);confirmLink.className='action';info.append(confirmLink);
     if(!Desk.file&&r.reminderKey)info.append(make('br'),reminderButton(r,!!isMuted(r),'original-link'))
    }
    const study=make('a','论文深读');study.href=Desk.paperUrl(r.id,true);if(r.status!=='待确认')study.className='action';info.append(study)
    if(r.status==='已归档')info.append(make('br'),internal('阅读与笔记','writing','#notes&rid='+r.id))
   }else if(sample)info.append(internal('用模型分析','settings','#paper='+encodeURIComponent(r.title)));
   el.append(body,info);list.append(el);count++;
  }
  if(count<rows.length){const btn=make('button','再显示 60 条');btn.id='more';btn.onclick=more;list.append(btn)}
 }
 more();$('total').textContent=(sample?'示例 · ':'本机 · ')+rows.length+' 条记录　/　收件日期取自 Windows 文件创建时间';
}
function reset(){tab='全部';for(const id of fields)$(id).value='';setup()}
async function viewExamples(yes){
 if(yes&&!demos){
  if(Desk.file){await offlineSnapshot('示例');demos=window.paperExamples}
  else demos=(await Desk.library({op:'examples'})).rows
 }
 sample=yes;$('notice').hidden=!sample;$('toggle').textContent=sample?'返回我的目录':'查看试跑示例'
}
$('toggle').onclick=async()=>{
 try{await viewExamples(!sample);reset()}catch(e){report(e)}
};
$('scope').onchange=()=>{clearPages();draw();$('query').focus()};
$('scan').onclick=pageSearch;
$('query').oninput=()=>{clearPages();draw()};
$('query').onkeydown=e=>{
 if(e.key!=='Enter'||e.isComposing||sample||$('scan').disabled)return;
 const q=$('query').value.trim(),match=Desk.authorMatcher(q);
 if(!pageHits&&($('scope').value==='author'||Desk.paperNumber(q,src)||q&&src.some(r=>r.authors?.some(match)))){
  e.preventDefault();draw();return
 }
 pageSearch()
};
function offlineSnapshot(name){
 return new Promise((resolve,reject)=>{
  const s=document.createElement('script');s.src=name==='示例'?'./library_examples.js':'./运行数据/'+name+'.js?t='+Date.now();
  s.onload=()=>{s.remove();resolve()};
  s.onerror=()=>{s.remove();reject(Error('未找到'+name+'快照，请先运行归档助手。'))};
  document.head.append(s)
 })
}
async function catalog(){
 if(Desk.file){
  path=decodeURIComponent(new URL('./00_收件箱/',location.href).pathname).replace(/^\//,'').replaceAll('/','\\');
  await offlineSnapshot('目录')
 }else{
  const value=await Desk.library({op:'catalog'});
  window.libraryRows=value.rows;window.libraryHealth=value.health;path=value.inbox
 }
 $('folder').textContent=path;
 const next=JSON.stringify(window.libraryRows);
 revision=window.libraryHealth?.revision;
 if(next!==stamp){
  const first=!stamp;stamp=next;src=window.libraryRows||[];
  if(home)homePapers();
  else if(first&&history.state?.fields)await restoreLibrary();
  else if(!sample)setup()
 }
}
async function restoreLibrary(){
 const saved=history.state;
 if(!saved?.fields)return;
 await viewExamples(saved.sample);
 setup(saved)
}

// The home and the library share the same local catalog and browser history.
let home=false,projectRequest=0;
const homeIcons={
 paper:'M6 2.5h8l5 5v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-17a1 1 0 0 1 1-1ZM14 3v5h4M9 12h6m-6 4h5',
 draft:'m14 5 4.5 4.5M4 20l4.6-1 12-12a1.8 1.8 0 0 0 0-2.5l-1.1-1.1a1.8 1.8 0 0 0-2.5 0l-12 12Z',
 arrow:'m9 6 6 6-6 6'
};
function homeIcon(key){
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
 path.setAttribute('d',homeIcons[key]);svg.append(path);return svg
}
function homeItem(kind,title,detail,href,tail=''){
 const a=make('a',undefined,'home-item'),copy=make('div');a.href=href;
 const heading=make('strong',title);heading.title=title;copy.append(heading);
 if(detail)copy.append(make('span',detail));
 a.append(homeIcon(kind),copy);
 if(tail)a.append(make('time',tail));
 a.append(homeIcon('arrow'));return a
}
function homeHealth(h,ok){
 const live=$('homeLive');
 live.classList.toggle('watching',!!ok);
 live.textContent=ok?(h.inference?'模型正在分析论文':h.waiting?'正在监测 · '+h.waiting+' 份待处理':'正在监测'):'监测未运行';
 const errors=h?.errors?.length||0;
 $('homeProblems').hidden=!errors;
 $('homeErrors').textContent=errors+' 份'
}
function homePapers(){
 const papers=src.filter(r=>r.status==='已归档').sort((a,b)=>String(b.date||'').localeCompare(String(a.date||''))||b.id-a.id);
 const count=src.filter(r=>inTab(r,'待确认')).length;
 const pages=papers.reduce((n,p)=>n+(Number(p.indexedPages)||0),0);
 $('homeStat').textContent='已归档 '+papers.length.toLocaleString('zh-CN')+' 篇文献　·　'+pages.toLocaleString('zh-CN')+' 页可检索正文';
 $('homeCount').textContent=count+' 篇';$('homeCount').classList.toggle('attention',count>0);
 const list=$('homePapers');list.replaceChildren();
 for(const r of papers.slice(0,6)){
  const title=r.zh||r.title||r.original||'未命名文献';
  const detail=['文献 '+r.id,r.venue,r.year,r.topic].filter(Boolean).join('  ·  ');
  const url=Desk.paperUrl(r.id);
  list.append(homeItem('paper',title,detail,url,r.date||''))
 }
 if(!papers.length)list.append(make('p','还没有已归档文献。将论文放入收件箱，完成归档后就会显示在这里。','home-empty'));
 $('homeIssue').hidden=true
}
async function homeProjects(){
 const host=$('homeProjects'),request=++projectRequest;
 if(Desk.file){
  host.replaceChildren(make('p','离线查看中。启动归档助手后，从首页进入在写稿件。','home-empty'));
  return
 }
 try{
  const r=await fetch('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':Desk.ticket},body:JSON.stringify({op:'catalog'}),cache:'no-store'});
  if(!r.ok)throw Error();
  const projects=(await r.json()).projects.filter(p=>!p.archived);
  if(request!==projectRequest||!home)return;
  host.replaceChildren();
  for(const p of projects.slice(0,4)){
   const updated=new Date(p.updated).toLocaleDateString('zh-CN',{month:'long',day:'numeric'});
   host.append(homeItem('draft',p.title,p.total+' 条素材  ·  '+updated+'更新',Desk.url('writing')+'#project='+p.id))
  }
  if(!projects.length)host.append(make('p','还没有在写的稿件。','home-empty'),internal('新建稿件','writing'))
 }catch{
  if(request===projectRequest)host.replaceChildren(make('p','暂时无法读取稿件，请从论文写作页重试。','home-empty'))
 }
}
function homeMode(on){
 home=on;
 document.documentElement.classList.toggle('home-dark',home);
 $('homePanel').hidden=!home;$('libraryMain').hidden=home;
 document.title=(home?'首页':'个人文献知识库')+' · 科研工作台';
 Desk.active(home?'home':'library');
 if(home){
  if(stamp)homePapers();
  homeProjects()
 }
}
$('homeAll').href=$('homeProblems').href=Desk.url('library');
$('homeWriting').href=Desk.url('writing');$('homeReview').href=Desk.url('review');
if(!Desk.file){
 const box=$('homeInbox');box.removeAttribute('target');box.href=Desk.url('library');
 box.onclick=e=>{e.preventDefault();Desk.folder('inbox')}
}
$('homeScope').onchange=()=>{
 $('homeQuery').placeholder=$('homeScope').value==='pages'?'查找原文中的词句和文件页码':$('homeScope').value==='author'?authorPrompt:defaultPrompt
};
$('homeSearch').onsubmit=e=>{
 e.preventDefault();
 const q=$('homeQuery').value.trim();if(!q){$('homeQuery').focus();return}
 const saved={tab:'全部',sample:false,fields:{query:q,scope:$('homeScope').value==='author'?'author':''},fulltext:$('homeScope').value==='pages'};
 history.pushState(saved,'',Desk.url('library'));
 openLibrary(new URLSearchParams()).catch(report)
};
async function openLibrary(params){
 const changed=home!==params.has('home');
 if(changed){clearPages();homeMode(!home);window.scrollTo(0,0)}
 if(home){updateHealth();return}
 if(history.state?.fields)await restoreLibrary();
 else if(changed){await viewExamples(false);reset()}
}
Desk.listen(params=>openLibrary(params).catch(report));
homeMode(Desk.initial.has('home'));

function report(e){
 lastIssues='';
 if(home){$('homeIssue').hidden=false;$('homeIssue').textContent=e.message||'请重新打开工作台。';$('homeLive').textContent='连接不可用';$('homeStat').textContent='论文库暂时不可用'}
 $('live').textContent='○ 连接不可用';
 $('errors').hidden=false;$('errors').textContent=e.message||'无法读取本机论文库。'
}
let polling=false;
async function refresh(first=false){
 if(polling)return;
 polling=true;
 try{
  if(Desk.file){
   await offlineSnapshot('状态').catch(()=>{window.libraryHealth=null});
   if(first&&!location.hash&&window.libraryHealth?.active){
    location.replace('./首页.html#library');return
   }
  }
  else if(!first)window.libraryHealth=(await Desk.library({op:'health'})).health;
  if(first||!stamp||window.libraryHealth?.revision!==revision)await catalog();
  const pdfs=new Set(window.libraryHealth?.translated||[]);
  for(const b of document.querySelectorAll('[data-translated]'))b.hidden=!pdfs.has(Number(b.dataset.translated));
  updateHealth()
 }catch(e){report(e)}finally{polling=false}
}
refresh(true);
setInterval(()=>{if(!document.hidden)refresh()},3200);
window.addEventListener('pageshow',e=>{if(e.persisted){refresh();if(home)homeProjects()}});
