'use strict';
const $=id=>document.getElementById(id);
const create=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls;e.textContent=text;return e};
const view=$('viewport'),model=$('model'),params=new URLSearchParams(location.hash.slice(1));
const ticket=sessionStorage.getItem('paperdesk')||'';
const launchLayout=!!opener&&!!params.get('rid')&&sessionStorage.getItem('paperdesk.layoutOnce')===params.get('rid');
sessionStorage.removeItem('paperdesk.layoutOnce');
window.opener=null;
let doc=null,parts=[],sheets=[],page=1,translated=0,busy=false,loading=false,stopping=false,frame=0,jumpTop=null;
let archived=0,auto=null,poll;
let localFile=null,layoutJob=null,layoutPaused=false,waitingForLayout=false;
function error(msg=''){$('error').textContent=msg;$('error').hidden=!msg}
async function api(data,path='bilingual'){
 const pdf=data instanceof Blob;
 const headers={'Content-Type':pdf?'application/pdf':'application/json','X-Paperdesk':ticket};
 if(pdf&&path==='layout-pdf')headers['X-Layout-Model']=encodeURIComponent(model.value);
 const res=await fetch('/api/'+path,{method:'POST',headers,body:pdf?data:JSON.stringify(data),cache:'no-store'});
 if(res.status===403)throw Error('连接已过期，请从托盘重新打开工作台。');
 if(res.ok&&path==='layout-pdf'&&data.op==='pdf'){
  if(!res.headers.get('Content-Type')?.startsWith('application/pdf'))throw Error('未能获取原版式 PDF，请重试。');
  const count=key=>{const value=res.headers.get(key);return value!==null&&/^\d+$/.test(value)?Number(value):null};
  const kept=(res.headers.get('X-Layout-Fallback-Pages')||'').split(',').filter(n=>/^\d+$/.test(n));
  return {blob:await res.blob(),replaced:count('X-Layout-Replaced'),fallback:count('X-Layout-Fallback'),kept}
 }
 const obj=await res.json();
 if(!res.ok)throw Error(obj.error||'处理失败，请重试。');
 return obj
}
function run(fn){return async()=>{error();try{await fn()}catch(e){error(e.message||'请检查工作台连接。')}}}
function controls(){
 const blocked=busy||loading||auto?.active&&model.value===auto.model;
 $('open').disabled=$('pick').disabled=busy||loading;
 model.disabled=busy||loading||!model.value;
 $('locate').hidden=!auto?.pdf;
 $('pause').hidden=!busy||!!layoutJob?.rendering;$('pause').disabled=stopping;
 $('pause').textContent=stopping?'正在暂停…':'暂停';
 $('layoutPdf').disabled=blocked||!model.value||!doc||(!archived&&!localFile);
 $('layoutPdf').textContent=layoutJob?'生成中…':layoutPaused?'继续原版式 PDF':'原版式 PDF';
 $('clear').disabled=blocked||!translated;
 $('one').disabled=blocked||!model.value||!doc?.pages[page-1]?.blocks.some(b=>!parts[b.id].result);
 $('all').disabled=blocked||!model.value||translated===parts.length;
 $('all').textContent=busy&&!layoutJob?'翻译中…':translated===parts.length&&parts.length?'已完成':translated?'继续全文':'翻译全文';
 $('back').disabled=page<=1;$('next').disabled=page>=sheets.length;
 $('export').disabled=$('print').disabled=busy||loading||!translated;
 const done=layoutJob?.done??translated,total=layoutJob?.total??parts.length;
 $('count').textContent=(layoutJob||doc?.layout?'已识别段落 ':'')+done+' / '+total+(layoutJob||doc?.layout?'':' 段');
 $('progress').max=total||1;
 if(layoutJob&&!total)$('progress').removeAttribute('value');else $('progress').value=done
}
function setPage(n){
 sheets[page-1]?.classList.remove('current');
 page=n;sheets[n-1]?.classList.add('current');
 if(document.activeElement!==$('num'))$('num').value=page;
 controls()
}
function jump(n){
 if(!Number.isInteger(n)||n<1||n>sheets.length){$('num').value=page;return}
 const bounds=view.getBoundingClientRect(),row=sheets[n-1].getBoundingClientRect();
 const top=bounds.top+document.querySelector('.columns').offsetHeight;
 if(n===1)view.scrollTop=0;
 else if(row.top<top||row.bottom>bounds.bottom)view.scrollTop+=row.top-top;
 // Several short pages may fit together. Keep the explicitly chosen page until the user scrolls.
 jumpTop=view.scrollTop;setPage(n);$('num').value=n
}
function schedule(){
 if(frame)return;
 frame=requestAnimationFrame(()=>{
  frame=0;if(!sheets.length||view.scrollTop===jumpTop)return;
  jumpTop=null;
  const y=view.getBoundingClientRect().top+document.querySelector('.columns').offsetHeight+6;
  let a=0,b=sheets.length;
  while(a+1<b){const mid=Math.floor((a+b)/2);if(sheets[mid].getBoundingClientRect().top<=y)a=mid;else b=mid}
  if(view.scrollHeight-view.clientHeight-view.scrollTop<2&&view.scrollTop>1)a=sheets.length-1;
  if(a+1!==page)setPage(a+1)
 })
}
view.addEventListener('scroll',schedule,{passive:true});
$('back').onclick=()=>jump(page-1);$('next').onclick=()=>jump(page+1);
$('num').onchange=()=>jump(Number($('num').value));
$('num').onkeydown=e=>{if(e.key==='Enter')$('num').blur()};
function display(data,n){
 doc=data;parts=[];sheets=[];translated=0;layoutPaused=false;
 $('layoutHint').textContent=data.layout?'含公式的正文按段对照。译文中的 ⟦ ⟧ 标出公式位置，准确符号和上下标请看原版式 PDF。':
  '原版式 PDF 按版面重新分段，与普通对照分开缓存。图表、公式和复杂区域保留原文。';
 $('title').textContent=data.title;$('title').title=data.title;document.title=data.title+' · 中英对照';
 $('total').textContent=$('num').max=data.pages.length;
 const buffer=document.createDocumentFragment();
 for(const item of data.pages){
  const section=document.createElement('section');section.className='page';section.dataset.page=item.page;
  section.append(create('h2','','第 '+item.page+' 页'+(item.ocr?'  ·  OCR 识别':'')+(data.layout?'  ·  版面正文摘段':'')));
  if(!item.blocks.length)section.append(create('p','empty',data.layout?'本页没有可安全替换的文字，请查看原版式 PDF。':'本页没有可提取的文字，已保留页码。扫描页请先做 OCR。'));
  for(const b of item.blocks){
   const row=document.createElement('div');row.className='pair';
   const en=create('p','en',b.text),zh=create('p','zh pending','待翻译');
   en.lang='en';row.append(en,zh);section.append(row);
   parts.push({row,zh,id:b.id,page:item.page,result:''})
  }
  sheets.push(section);buffer.append(section)
 }
 $('pages').replaceChildren(buffer);
 $('intro').hidden=true;
 for(const id of ['book','actions','footer'])$(id).hidden=false;
 const missing=data.pages.filter(p=>!p.blocks.length).length;
 $('source').textContent='已转换 '+data.pages.length+' 页'+(missing?'，其中 '+missing+(data.layout?' 页保留原文':' 页无文字'):'')+' · 左右按段对照';
 view.scrollTop=0;
 jump(Math.min(data.pages.length,Math.max(1,Number.isInteger(n)?n:1)))
}
function fill(part,text){
 if(text&&!part.result)translated++;
 part.result=text;part.zh.textContent=text||'待翻译';part.zh.classList.toggle('pending',!text);
 part.row.classList.remove('busy')
}
function progress(){
 if(auto?.active&&model.value===auto.model)$('state').textContent='后台自动翻译中，关闭窗口后仍会继续。';
 else if(auto?.phase==='error'&&model.value===auto.model)$('state').textContent='自动翻译中断，可从设置重试。'
}
async function track(){
 clearTimeout(poll);
 if(!archived||!auto?.active)return;
 poll=setTimeout(async()=>{
  if(loading||busy||document.hidden){track();return}
  const previous=auto,handle=doc.doc,rid=archived,name=model.value;
  try{
   const next=await api({op:'paper',rid,doc:handle},'auto-translate');
   if(previous!==auto||loading||busy)return;
   if(previous.model===name&&(next.done!==previous.done||!next.active)){
    const {results}=await api({op:'cache',doc:handle,model:name});
    if(previous!==auto||loading||busy||model.value!==name)return;
    for(const [i,text] of Object.entries(results))if(parts[i]&&!parts[i].result)fill(parts[i],text);
    if(!next.active)$('state').textContent=next.phase==='done'?'后台翻译已完成。':'后台翻译已暂停。'
   }
   auto=next;progress();controls();
   if(waitingForLayout&&!next.active){
    waitingForLayout=false;
    if(next.phase==='done'&&next.model===name)await layoutPdf()
   }
  }catch(e){error(e.message)}finally{track()}
 },4000)
}
async function restore(){
 if(!doc)return;
 const n=page;translated=0;
 for(const p of parts)fill(p,'');
 $('state').textContent='正在读取已保存的译文…';
 if(!model.value){$('state').textContent='请先按 README 配置本机翻译模型。';return}
 const data=await api({op:'cache',doc:doc.doc,model:model.value});
 for(const [i,text] of Object.entries(data.results))if(parts[i])fill(parts[i],text);
 $('state').textContent=translated?'已恢复当前模型的译文':'转换完成，检查原文后即可翻译。';
 progress();jump(n)
}
async function prepare(file=null,shortcut=false){
 if(busy||loading)return;
 if(file&&file.size>64*1024*1024)throw Error('直接选择的 PDF 最大为 64 MB，较大的文献请先归档。');
 loading=true;controls();
 $('state').textContent='正在转换…';
 $('welcome').textContent=shortcut?'正在分析 PDF 版面…':file?'正在逐页转换 PDF…':'正在读取归档的转换结果…';
 $('description').textContent='完成前不会调用翻译模型。';
 let plan=null;
 try{
  const rid=file?0:Number(params.get('rid'));
  if(shortcut&&model.value)plan=await api({op:'prepare',rid,model:model.value,preview:true},'layout-pdf');
  const data=plan?.reading||(file?await api(file,'bilingual-pdf'):await api({op:'prepare',rid}));
  auto=rid?await api({op:'paper',rid,doc:data.doc},'auto-translate'):null;
  archived=rid;localFile=file;
  waitingForLayout=!!plan&&auto?.active&&model.value===auto.model;
  if(file){data.title=data.title||file.name;history.replaceState(null,'',location.pathname)}
  display(data,file?1:Number(params.get('n')));
  await restore();track()
 }catch(e){
  $('welcome').textContent='未能完成转换';$('description').textContent='请选择其他 PDF，或在检查文件后重试。';
  $('state').textContent=doc?'请核对当前文献后再继续。':'';
  throw e
 }finally{loading=false;controls()}
 if(plan&&!waitingForLayout)await layoutPdf(plan)
}
async function translate(onlyPage){
 if(!doc||busy||loading||!model.value)return;
 const queue=parts.filter(p=>!p.result&&(!onlyPage||p.page===onlyPage));
 if(!queue.length)return;
 busy=true;stopping=false;controls();
 let active;
 try{
  for(const p of queue){
   if(stopping)break;
   active=p;p.row.classList.add('busy');p.zh.textContent='正在翻译…';
   $('state').textContent='正在翻译第 '+p.page+' 页，完成后自动保存。';
   const {translation}=await api({op:'part',doc:doc.doc,model:model.value,part:p.id});
   const above=p.row.getBoundingClientRect().bottom<view.getBoundingClientRect().top+48;
   const h=p.row.offsetHeight;
   fill(p,translation);
   if(above)view.scrollTop+=p.row.offsetHeight-h;
   controls()
  }
  $('state').textContent=translated===parts.length?'可提取的正文已全部翻译。':stopping?'已暂停，完成的译文已保存。':'第 '+onlyPage+' 页已翻译。'
 }catch(e){
  if(active&&!active.result)fill(active,'');
  $('state').textContent='翻译已停，已完成的段落可继续使用。';throw e
 }finally{busy=stopping=false;controls()}
}
function download(blob,suffix){
 const link=document.createElement('a'),url=URL.createObjectURL(blob);
 link.href=url;link.download=doc.title.replace(/\.pdf$/i,'').replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').slice(0,85)+suffix;
 link.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
}
async function layoutPdf(prepared=null){
 if($('layoutPdf').disabled)return;
 const name=model.value;
 layoutJob={done:0,total:0};busy=true;stopping=layoutPaused=false;controls();
 $('state').textContent='正在分析原始版面。图表、公式和复杂区域保留原文。';
 try{
  // Re-prepare on resume so a changed file or model cannot reuse stale progress.
  const plan=prepared||await api(localFile||{op:'prepare',rid:archived,model:name},'layout-pdf');
  const completed=new Set(plan.completed);
  if(!plan.count){$('state').textContent='没有可安全替换的文字，请核对原件。';return}
  const request={doc:plan.doc,model:name};
  layoutJob.total=plan.count;layoutJob.done=completed.size;controls();
  for(let part=0;part<plan.count&&!stopping;part++){
   if(completed.has(part))continue;
   $('state').textContent='正在翻译原版式 PDF，完成后自动下载。';
   const {translation}=await api({...request,op:'part',part},'layout-pdf');
   if(doc.doc===plan.doc&&translation)fill(parts[part],translation);
   layoutJob.done++;controls()
  }
  if(stopping){
   layoutPaused=true;
   $('state').textContent='原版式 PDF 已暂停，已保存 '+layoutJob.done+' / '+plan.count+' 段。';
   return
  }
  layoutJob.rendering=true;controls();$('state').textContent='正在将译文放回原始版面…';
  const {blob,replaced,fallback,kept}=await api({...request,op:'pdf'},'layout-pdf');
  download(blob,'-原版式中文译稿.pdf');
  const counts=[];
  if(replaced!==null)counts.push('已替换 '+replaced+' 段');
  if(fallback){
   const pages=kept.length?'（第 '+kept.join('、')+' 页'+(kept.length===12?'等':'')+'）':'';
   counts.push(fallback+' 段为保护版面保留原文'+pages+(doc.doc===plan.doc?'，可在对照栏查看译文':''))
  }
  $('state').textContent='原版式 PDF 已生成'+(counts.length?'，'+counts.join('，'):'')+'。未纳入翻译的图表、公式和复杂区域会保留原文。'
 }catch(e){
  layoutPaused=layoutJob.done>0;
  $('state').textContent=layoutPaused?'生成中断，已保存的原版式译文可以继续使用。':'原版式 PDF 未生成。';
  throw e
 }finally{
  if(doc.layout&&layoutJob.done){
   try{
    const {results}=await api({op:'cache',doc:doc.doc,model:name});
    for(const [i,text] of Object.entries(results))if(parts[i])fill(parts[i],text)
   }catch{error('未能更新对照内容，请重新打开窗口查看。')}
  }
  layoutJob=null;busy=stopping=false;controls()
 }
}
$('layoutPdf').onclick=run(()=>layoutPdf());
$('one').onclick=run(()=>translate(page));$('all').onclick=run(()=>translate(0));
$('pause').onclick=()=>{stopping=true;$('state').textContent=layoutJob&&!layoutJob.total?'完成版面分析后暂停。':'完成当前段落后暂停。';controls()};
$('open').onclick=$('pick').onclick=()=>$('file').click();
$('locate').onclick=run(()=>api({op:'translation-show',rid:archived},'library'));
$('file').onchange=run(async()=>{
 const f=$('file').files[0];$('file').value='';if(f)await prepare(f)
});
model.onchange=run(async()=>{
 if(busy||loading)return;
 loading=true;layoutPaused=false;waitingForLayout=false;controls();
 try{await restore()}
 finally{loading=false;controls()}
});
$('clear').onclick=run(async()=>{
 if(!confirm('清除当前模型下的'+(doc.layout?'版面摘段':'普通对照')+'译文？原文、笔记和已下载的 PDF 都会保留。'))return;
 loading=true;controls();
 try{await api({op:'clear',doc:doc.doc,model:model.value});await restore()}finally{loading=false;controls()}
});
function exportText(){
 const target=document.implementation.createHTMLDocument(doc.title+' · 中英对照');
 target.documentElement.lang='zh-CN';
 const meta=target.createElement('meta');meta.setAttribute('charset','utf-8');target.head.prepend(meta);
 const style=target.createElement('style');
 style.textContent='body{color:#1c303c;font:16px/1.75 system-ui,sans-serif;max-width:1200px;margin:3% auto;padding:0 3%}h1{font-size:23px}h2{font-size:15px;margin:0;padding:6px 14px;background:#edf4f4;color:#146953;break-after:avoid}.columns,.pair{display:grid;grid-template-columns:1fr 1fr;break-inside:avoid}.columns{padding:12px;font-weight:bold}.pair{border-top:1px solid #ddd}.pair p{margin:0;padding:13px;overflow-wrap:anywhere;white-space:pre-wrap}.en{font:18px/1.65 Georgia,serif}.zh{border-left:1px solid #ddd}.pending{color:#737e8b}@page{size:A4 landscape;margin:14mm}@media print{body{margin:0;padding:0;font-size:11pt}.en{font-size:12pt}}@media screen and (max-width:650px){.pair{display:block}.columns{display:none}}';
 target.head.append(style);
 const sub=model.selectedOptions[0].textContent+' · '+$('source').textContent+' · 已译 '+translated+' / '+parts.length+' 段 · 机器翻译，请对照原文核实。';
 target.body.append(create('h1','',doc.title),create('p','',sub),$('book').cloneNode(true));
 download(new Blob(['<!doctype html>\n',target.documentElement.outerHTML],{type:'text/html;charset=utf-8'}),'-中英对照.html')
}
$('export').onclick=run(exportText);$('print').onclick=()=>window.print();
window.addEventListener('beforeunload',e=>{if(busy){e.preventDefault();e.returnValue=''}});
run(async()=>{
 if(!ticket)throw Error('请从 PaperDesk 首页或论文库进入。');
 const {models}=await api({op:'models'},'translate');
 for(const [id,name] of Object.entries(models))model.add(new Option(name,id));
 if(Object.hasOwn(models,'vox'))model.value='vox';
 if(!model.length)model.add(new Option('未配置本机翻译模型',''));
 if(Number(params.get('rid')))await prepare(null,launchLayout)
})();
