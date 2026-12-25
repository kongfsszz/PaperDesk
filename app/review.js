'use strict';
const $=id=>document.getElementById(id),make=(t,s,cls)=>{const a=document.createElement(t);if(s!==undefined)a.textContent=s;if(cls)a.className=cls;return a};
const args=Desk.initial,ticket=Desk.ticket;
let data,docs=new Map(),links=new Map(),current=0,bin=false,rows=[],busy=false,previewUrls=[],viewID=0,edited=false;
function msg(s,err=false){$('alert').hidden=!err||!s;$('message').hidden=err||!s;$(err?'alert':'message').textContent=s||''}
function fail(e){if($('modal').open)$('modal').close();msg(e.message||'无法完成操作，请刷新。',true);$('alert').scrollIntoView({block:'nearest'})}
function button(s,f,c=''){const b=make('button',s,c);b.type='button';b.onclick=()=>{if(!busy)Promise.resolve().then(()=>f(b)).catch(fail)};return b}
async function request(payload,path='review'){
 const body=JSON.stringify(payload),keepalive=['assist-start','assist-batch','assist-stop'].includes(payload.op)&&body.length<60000;
 const r=await fetch('/api/'+path,{method:'POST',keepalive,headers:{'Content-Type':'application/json','X-Paperdesk':ticket},body});
 if(r.status===403)throw Object.assign(Error('服务重启或连接失效，请重新打开“待确认核对.html”。'),{expired:true});
 if(!r.ok)throw Error((await r.json()).error||'本机服务未能完成操作。');
 return path==='review'?r.json():r.blob()
}
const related=id=>links.get(id)||[],level=id=>related(id)[0]?.level??99;
function picker(items,id){
 const s=make('select');if(id)s.id=id;for(const [key,text] of items)s.add(new Option(text,key));return s
}
function badge(s,style=''){return make('span',s,'badge '+style)}
function tag(d){
 const l=level(d.id);
 if(d.deleted)return badge('已移入回收站','amber');
 if(l<=1)return badge(l===0?'完全相同':'疑似重复','amber');
 if(l===2)return badge('文字相同 · 需对图','blue');
 if(l<=4)return badge('有同题或同 DOI 版本','blue');
 return badge(d.venue==='稿件'?'稿件':'待核对')
}
function dialog(title,preview=false){
 $('modal').className=preview?'preview':'';$('dialogtitle').textContent=title;$('body').replaceChildren();
 if(!$('modal').open)$('modal').showModal();$('modal').scrollTop=0;return $('body')
}
$('close').onclick=()=>$('modal').close();
function clearPreview(){previewUrls.forEach(u=>URL.revokeObjectURL(u));previewUrls=[];viewID++}
$('modal').onclose=clearPreview;
function openPaper(d,n){
 return Desk.openOriginal(d.id,n||1,d.zh||d.title)
}
function pairView(a,b,match){
 return pageView(a,{b,match})
}
function pageView(a,{b,match,page=1,notice}){
 const v=match?.visual||{},body=dialog(b?'并排核对原文':'原文预览',true);
 const toolbar=make('div',undefined,'row'),arrows=make('div',undefined,'wrap'),hint=make('span','','sub'),sheets=make('div',undefined,'pages');
 if(!b)sheets.classList.add('single');
 let n=v.diff?.[0]||page;
 const count=Math.max(1,Number(a.pages||0),Number(b?.pages||0));
 const prev=button('上一页',()=>refresh(n-1)),next=button('下一页',()=>refresh(n+1));
 const alt=button('放大',t=>{const z=sheets.classList.toggle('zoom');t.textContent=z?'适应宽度':'放大'});
 arrows.append(prev,hint,next,alt);
 for(const num of v.diff||[])arrows.append(button('差异页 '+num,()=>refresh(num),'link'));
 toolbar.append(arrows);
 if(b||notice)toolbar.append(make('span',notice||explain(match),'sub'));
 body.append(toolbar,sheets);
 async function refresh(number){
  n=number;clearPreview();const cursor=viewID;
  hint.textContent='文件第 '+n+' 页，共 '+count+' 页';prev.disabled=n===1;next.disabled=n>=count;
  sheets.replaceChildren();
  await Promise.all((b?[a,b]:[a]).map(async d=>{
   const part=make('section'),row=make('div',undefined,'row'),area=make('div',undefined,'sheet');
   row.append(make('b',(d.id===a.id?'当前文献 ':'对照文献 ')+d.id+' · '+d.status));
   row.append(button('单独查看原文',()=>openPaper(d,n),'link'));
   part.append(row,make('p',(d.sources.join('、')||d.source)+'　·　'+(d.original||d.fileName),'sub'),area);sheets.append(part);
   if(d.kind!=='PDF'){area.textContent='CAJ 请点“单独查看原文”。';return}
   if(d.pages&&n>+d.pages){area.textContent='此版本没有这一页。';return}
   area.textContent='正在读取第 '+n+' 页…';
   try{
    const bytes=await request({id:d.id,rev:d.rev,page:n},'preview');
    if(cursor!==viewID)return;
    const img=make('img');img.alt='文献 '+d.id+' 第 '+n+' 页';img.src=URL.createObjectURL(bytes);previewUrls.push(img.src);
    area.replaceChildren(img)
   }catch(e){area.textContent=e.message}
  }))
 }
 return refresh(n)
}
function explain(p){
 const v=p.visual||{};
 if(p.level===0)return '已核对文件哈希，两个文件内容相同。';
 if(p.level===1)return '共 '+v.count+' 页。逐页提取的文字和 120 DPI 渲染画面都一致，文件哈希不同，请决定保留哪个版本。';
 if(p.level===2)return v.diff?.length?'逐页提取的文字相同，第 '+v.diff.join('、')+' 页的画面有差异，请对照图表和标注。':'规范化文字一致，版面未证实相同。';
 if(p.level===3)return '题录 DOI 相同，可能是稿件与正式版。请核实版本和发表信息。';
 return '规范化原题相同。可能有修订稿、预印本或正式版，不能只凭题目判断重复。'
}
function abandon(){return !edited||confirm('当前修改尚未保存，确定离开这份文献吗？')}
function swap(d){
 if(busy||!abandon())return;
 edited=false;current=d.id;msg('');
 if(!rows.includes(d)){$('query').value='';$('filter').value=d.muted?'muted':'all'}
 Desk.route('paper='+current,true);draw();reveal()
}
function reveal(afterSave=false){
 const active=$('queue').querySelector('[aria-current=true]');
 if(active){const q=$('queue');q.scrollTop+=active.getBoundingClientRect().top-q.getBoundingClientRect().top-6}
 const panel=$('reader');
 if(innerWidth<=860||afterSave&&panel.getBoundingClientRect().top<$('desk-header').getBoundingClientRect().bottom){
  panel.scrollIntoView({block:'start'})
 }else if(!afterSave)window.scrollTo(0,0)
}
function comparison(d){
 const matches=related(d.id);
 if(!matches.length)return null;
 const a=make('section',undefined,'box compare'),top=make('div',undefined,'row'),detail=make('div');
 top.append(make('h3','可对照的版本 · '+matches.length+' 份'));
 const sel=picker(matches.map(({other,level})=>[other,'文献 '+other+'　'+data.labels[level]]));
 sel.setAttribute('aria-label','选择对照文献');top.append(sel);a.append(top,detail);
 function show(){
  const p=matches.find(x=>x.other===Number(sel.value)),other=docs.get(p.other);
  const meta=['文献 '+other.id,other.status,other.venue||'刊会待核',other.year||'年份待核',(other.pages||'未知')+' 页'].join('　·　');
  const buttons=make('div',undefined,'wrap');
  buttons.append(button('并排看原文',()=>pairView(d,other,p)),button('打开对照原文',()=>openPaper(other),'link'));
  if(other.status==='待确认')buttons.append(button('切换到文献 '+other.id,()=>swap(other),'link'));
  const names=make('div',undefined,'versions');
  for(const row of [d,other]){
    const note=make('div'),pattern=/(tracked[_ -]?changes|final|revised|revision|修订稿|终稿|定稿)/ig;
    note.append(make('b','文献 '+row.id+' · '+(row.sources.join('、')||row.source)+'　'));
    (row.original||row.fileName).split(pattern).forEach((s,i)=>note.append(i%2?make('mark',s):s));names.append(note)
  }
  detail.replaceChildren(make('p',explain(p)),make('b',meta),names,buttons)
 }
 sel.onchange=show;show();return a
}
function tip(d){
 const a=[];
 if(d.venue==='稿件')a.push('只有模板或草稿时，选“未发表稿件”即可保留这一版，无需推测发表年份。');
 else if(!d.year||!d.venue)a.push(d.venue==='学位论文'?'核对封面和扉页的年份。':'查看首页刊头、卷期或会议页脚。下载日期不能代替发表年份。');
 if(!d.abstract)a.push('若原文直接进入引言，可选择仅保留可核实信息。');
 else if(/摘要|CAJ|OCR/.test(d.reason))a.push('核对题名、摘要首尾和所在文件页，去掉多余正文。无法确认时可先跳过。');
 return a.join(' ')
}
function input(parent,name,label,value,max=200,wide=false,lines=0){
 const l=make('label',label,wide?'wide':''),t=make(lines?'textarea':'input');t.id=name;t.maxLength=max;t.value=value||'';
 if(lines)t.rows=lines;l.append(t);parent.append(l);return t
}
// Progress belongs to each document, independent of the currently mounted form.
let jobs=new Map(),jobVersion=-1,jobTimer,polling=false,refreshReader=null;
const submitting=new Set(),submitErrors=new Map();
function jobFor(d){
 const job=jobs.get(d.id);
 return job?.rev===d.rev?job:null
}
let batch=null,batchBusy=false;
function batchCandidates(list){
 return list.filter(d=>{
  if(d.deleted||d.muted||d.status!=='待确认'||d.batchHold||submitting.has(d.id)||(edited&&d.id===current))return false;
  const j=jobFor(d);
  return !j||j.done&&!(j.mode==='ai'&&j.phase==='done')
 })
}
function paintBatch(){
 if(!data)return;
 $('bulk').hidden=bin;
 if(bin)return;
 const pending=data.rows.filter(d=>!d.deleted&&!d.muted&&d.status==='待确认'),count=batchCandidates(pending).length;
 const remaining=batch?batch.total-batch.finished-batch.stopped:0;
 if(!remaining&&$('filter').value==='muted'){$('bulk').hidden=true;return}
 const start=$('bulk-start'),stop=$('bulk-stop'),hint=$('bulk-hint'),meter=$('bulk-meter');
 start.disabled=batchBusy||!!remaining||!count||!data.reviewModel||!data.reviews?.supportsBatch;
 start.hidden=remaining>0;
 stop.hidden=!remaining;stop.disabled=batchBusy;
 $('bulk-count').textContent=count+' 篇';
 $('bulk-progress').hidden=!batch;
 if(batch){
  const waiting=[...jobs.values()].filter(j=>j.batch===batch.number&&j.phase==='queued').length;
  meter.max=batch.total;meter.value=batch.finished;
  const label=remaining?'AI 审核中':batch.stopped?'本批已停止':'本批已结束';
  $('bulk-title').textContent=label+' · '+batch.finished+' / '+batch.total;
  if(!data.reviews.supportsStopActive)stop.hidden=!waiting;
  stop.textContent=data.reviews.supportsStopActive?'停止一键审核':'停止排队';
  const parts=['完成 '+(batch.finished-batch.issues)+' 篇'];
  if(batch.issues)parts.push('需复查 '+batch.issues+' 篇');
  if(waiting)parts.push('排队 '+waiting+' 篇');
  if(batch.stopped)parts.push('已停止 '+batch.stopped+' 篇');
  if(batch.skipped)parts.push('跳过 '+batch.skipped+' 篇');
  $('bulk-detail').textContent=parts.join(' · ')
 }
 let message='';
 if(!data.reviews?.supportsBatch)message='请保存修改后重启 PaperDesk，启用批量审核。';
 else if(!data.reviewModel)message='请先在模型设置中选择问答模型。';
 else if(remaining)message=data.reviews.supportsStopActive?'停止后保留已完成的建议。已发出的请求仍可能计费。':'可切换页面。退出托盘会中断审核。';
 else if(edited)message='当前文献有未保存的修改，本批将跳过。';
 else if(!count&&pending.length)message='暂无可新增的审核任务。';
 else if(count&&pending.length!==count)message='自动跳过已完成、进行中或需手动核对的文献。';
 hint.hidden=!message;hint.textContent=message
}
async function sendBatch(payload){
 if(batchBusy)return;
 batchBusy=true;paintBatch();
 try{
  const status=await request(payload);
  acceptJobs(status);$('job-connection').hidden=true;
  if(payload.op==='assist-stop'){
   msg(payload.includeActive?'本批审核已停止，已完成的建议保留。':'已停止排队，当前文献会继续审核。')
  }else msg('已提交后台审核。请逐篇查看建议并确认归档。')
 }catch(e){
  fail(e);
  if(!e.expired)await pollJobs()
 }finally{batchBusy=false;paintBatch();schedulePoll()}
}
function confirmBatch(){
 if(bin||busy||batchBusy)return;
 const all=batchCandidates(data.rows),visible=batchCandidates(rows);
 if(!all.length)return;
 const body=dialog('AI 一键全部审核'),choices=[['all','全部待确认中可审核的 '+all.length+' 篇']];
 if(visible.length&&visible.length!==all.length)choices.push(['visible','仅当前筛选中可审核的 '+visible.length+' 篇']);
 const scope=picker(choices,'bulk-scope'),caption=make('label','审核范围','bulk-scope');
 caption.append(scope);
 const summary=make('p'),bar=make('div',undefined,'bar');
 const cancel=button('取消',()=>$('modal').close());
 const start=button('',()=>{
  const list=scope.value==='visible'?visible:all;
  const items=list.map(d=>[d.id,d.rev,jobFor(d)?.number??null]);
  $('modal').close();
  return sendBatch({op:'assist-batch',items,revision:data.revision,confirm:true})
 },'primary');
 function describe(){
  const list=scope.value==='visible'?visible:all;
  const retries=list.filter(d=>jobFor(d)?.mode==='ai').length;
  summary.textContent='使用 '+data.reviewModel+' 逐篇审核，共 '+list.length+' 篇'+(retries?'，含 '+retries+' 篇重试':'')+'。模型调用会使用相应额度。';
  start.textContent='开始审核 '+list.length+' 篇'
 }
 scope.onchange=describe;describe();
 bar.append(cancel,start);
 body.append(caption,summary,make('p','Crossref 接收论文题名或 DOI。问答模型会收到题录、首页和摘要片段及检索结果。','sub'),
  make('p','切换页面后后台继续处理。审核只生成建议，请逐篇确认。退出托盘前请保存需要保留的建议。','sub'),bar);
 cancel.focus()
}
$('bulk-start').onclick=confirmBatch;
$('bulk-stop').onclick=()=>{
 if(!batch||batchBusy)return;
 const number=batch.number;
 sendBatch({op:'assist-stop',batch:number,includeActive:data.reviews.supportsStopActive===true})
};
function jobLabel(d){
 const j=jobFor(d);
 if(submitting.has(d.id))return '正在提交';
 if(submitErrors.has(d.id))return '提交未确认';
 if(!j)return d.batchHold?'手动核对':'';
 return {starting:'检查原件',queued:j.ahead?'排队中 · 前面 '+j.ahead+' 篇':'即将开始',searching:'检索中',waiting:'等待模型',
  reviewing:'AI 审核中',done:j.mode==='ai'?'AI 已完成':'题录已查到',partial:'需复查',error:'失败 · 可重试'}[j.phase]
}
function paintJobs(){
 for(const node of $('queue').querySelectorAll('.job-label')){
  const d=docs.get(Number(node.dataset.id)),j=jobFor(d),label=jobLabel(d);
  node.hidden=!label;node.title=d.batchHold||'';
  if(node.textContent!==label)node.textContent=label;
  node.className='job-label badge '+(submitErrors.has(d.id)||['error','partial'].includes(j?.phase)?'amber':j?.done?'':'blue')
 }
 refreshReader?.();paintBatch()
}
function acceptJobs(snapshot){
 if(!snapshot?.jobs||snapshot.version<=jobVersion)return;
 for(const j of snapshot.jobs){
  if(!j.reuseResult)continue;
  const old=jobs.get(j.id);
  if(old?.number===j.number&&old.result)j.result=old.result;
  else{jobVersion=-1;setTimeout(pollJobs,0);return}
 }
 jobs=new Map(snapshot.jobs.map(j=>[j.id,j]));jobVersion=snapshot.version;batch=snapshot.batch||null;
 for(const j of jobs.values())if(!j.done)submitErrors.delete(j.id);
 paintJobs()
}
function schedulePoll(delay=1100){
 clearTimeout(jobTimer);
 if(!document.hidden&&[...jobs.values()].some(j=>!j.done))jobTimer=setTimeout(pollJobs,delay)
}
async function pollJobs(){
 if(polling||document.hidden||!data?.reviews)return;
 polling=true;
 let delay=1100;
 try{
  const snapshot=await request({op:'assist-status',version:jobVersion,compact:jobVersion>=0});
  $('job-connection').hidden=true;acceptJobs(snapshot)
 }catch(e){
  $('job-connection').hidden=false;
  $('job-connection').textContent=e.expired?e.message:'暂时连不上审核服务，正在恢复进度。请勿重复提交。';
  delay=e.expired?0:3500
 }finally{polling=false;if(delay)schedulePoll(delay)}
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)pollJobs()});
window.addEventListener('pageshow',e=>{if(e.persisted)pollJobs()});
function reviewTools(d,form,area,candidate,adopt,lastPage){
 const tools=make('div',undefined,'review-tools'),bar=make('div',undefined,'wrap');
 const ai=button('AI 一键审核',()=>run('ai'),'primary'),lookup=button('仅查题录',()=>run('lookup'));
 const help=make('div',undefined,'sub'),out=make('div',undefined,'review-results');
 out.setAttribute('role','status');
 bar.append(ai,lookup);tools.append(bar,help,out);area.append(tools);
 const fields={venue:'刊会',year:'年份',doi:'DOI',topic:'研究方向',zh:'中文题名',abstract:'原文摘要'};
 let displayed='';
 function show(){
  const job=jobFor(d),sending=submitting.has(d.id),problem=submitErrors.get(d.id);
  const running=sending||!!job&&!job.done;
  const draft=d.venue==='稿件'||$('type').value==='draft';
  lookup.disabled=draft||running;ai.disabled=draft||running||!data.reviewModel;
  ai.textContent=job?.mode==='ai'&&job.done?(job.phase==='done'?'重新审核':'重试审核'):'AI 一键审核';
  help.textContent=draft?'未发表稿件仅在本机人工核对。':'Crossref 只接收 DOI 或原题。'+
    (data.reviewModel?'AI 审核还会将本篇题录、首页及摘要片段和检索结果发给问答模型（'+data.reviewModel+'）。':'请先在模型设置中选择问答模型。')
  const key=[job?.number,job?.phase,job?.ahead,sending,problem].join('|');
  if(displayed===key)return;
  displayed=key;out.replaceChildren();candidate.replaceChildren();candidate.hidden=true;
  if(draft)return;
  if(problem)out.append(make('p',problem,'review-warn'));
  if(running){
   out.append(make('p',data.reviews?jobLabel(d)+'。可切换文献或离开本页，后台会继续处理。':'正在核对，请留在当前页面。下次启动 PaperDesk 后支持后台审核。'));return
  }
  if(!job)return;
  if(job.title!==$('originalTitle').value||job.doi!==$('doi').value||job.type!==$('type').value){
   out.append(make('p','题名、DOI 或文献类型与上次查询不同，请按当前信息重新查询。','sub'));return
  }
  if(job.error)out.append(make('p',job.error,'review-warn'));
  else render(job.result)
 }
 function invalidate(){
  displayed='';show()
 }
 for(const key of ['type','originalTitle','doi'])$(key).addEventListener('input',invalidate);
 refreshReader=show;
 function apply(values,source,span){
  const chosen=Object.entries(values).filter(([key,value])=>value&&$(key).value!==value);
  if(!chosen.length&&!span)return;
  const prior=chosen.filter(([key])=>$(key).value.trim()&&key!=='page');
  if(prior.length&&!confirm('用建议替换当前的'+prior.map(([k])=>fields[k]).join('、')+'？'))return;
  for(const [key,value] of chosen)$(key).value=value;
  if(span)adopt(span);
  const note=$('evidence'),suffix='。'+source;
  if(!note.value.includes(source)&&note.value.length+suffix.length<=note.maxLength)note.value+=suffix;
  form.dispatchEvent(new Event('input',{bubbles:true}));
  msg('已填入'+(span?'原文摘要和页码':chosen.map(([key])=>fields[key]||'摘要页').join('、'))+'，请核对后确认归档。');
  refresh()
 }
 function refresh(){
  for(const part of [out,candidate])for(const b of part.querySelectorAll('button'))if(b.refresh)b.refresh()
 }
 form.addEventListener('input',refresh);
 function render(r){
  out.replaceChildren();
  if(r.recovered)out.append(make('p','以下为更新前保留的建议。摘要已按原页重新识别，请以原文为准。','sub'));
  if(r.reason){
   const h=make('div',undefined,'row');
   h.append(make('strong','AI 核对建议'),make('small',r.model));out.append(h,make('p',r.reason))
  }
  for(const text of r.warnings)out.append(make('p',text,'review-warn'));
  for(const rec of r.records){
   const row=make('div',undefined,'review-result'),head=make('div',undefined,'row');
   const same=rec.sameTitle&&rec.doi===r.match;
   const source=make('a','DOI '+rec.doi+' ↗');
   source.href='https://doi.org/'+rec.doi.split('/').map(encodeURIComponent).join('/');
   source.target='_blank';source.rel='noopener noreferrer';
   head.append(make('strong','Crossref · '+(same?'题名一致':rec.sameTitle?'同名候选':'相关题录')),source);
   row.append(head,make('p',rec.title),make('div',[rec.authors,rec.venue,rec.year].filter(Boolean).join(' · '),'sub'));
   if(same&&$('type').value==='published'){
    const values=()=>Object.fromEntries(['venue','year','doi'].filter(k=>!$(k).value.trim()&&rec[k]&&
      rec[k].length<=$(k).maxLength&&(k!=='year'||/^(19|20)\d{2}$/.test(rec.year))).map(k=>[k,rec[k]]));
    const fill=button('',()=>apply(values(),'Crossref 题录 DOI '+rec.doi));
    const hint=make('span','','sub'),actions=make('div',undefined,'wrap');
    fill.refresh=()=>{
     const missing=Object.keys(values()),diff=['year','venue','doi'].filter(k=>$(k).value.trim()&&rec[k]&&
       $(k).value.trim().replace(/^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/i,'').toLowerCase()!==rec[k].toLowerCase());
     hint.textContent=diff.length?diff.map(k=>fields[k]).join('、')+'与表单不同，请先核对版本。':'';
     fill.disabled=!missing.length||!!diff.length;
     fill.textContent=missing.length?'填入缺失的'+missing.map(k=>fields[k]).join('、'):'没有可补全的空项'
    };
    actions.append(fill,hint);row.append(actions)
   }
   out.append(row)
  }
  for(const s of r.suggestions){
   const row=make('div',undefined,'review-result'),head=make('div',undefined,'row'),links=make('div',undefined,'wrap');
   const key=s.field,name=fields[key],src=s.page?'文件第 '+s.page+(s.pageEnd>s.page?'–'+s.pageEnd:'')+' 页':'AI 建议';
   if(!name||!s.value||s.value.length>$(key).maxLength)continue;
   head.append(make('strong',(s.source||name)+' · '+src),links);
   if(s.page&&d.kind==='PDF')links.append(button('看原页',()=>openPaper(d,s.page),'link'));
   const isAbstract=key==='abstract';
   if(isAbstract&&s.pageEnd>s.page&&d.kind==='PDF')links.append(button('看末页',()=>openPaper(d,s.pageEnd),'link'));
   const fill=button('',()=>apply(isAbstract?{abstract:s.value,page:String(s.page)}:{[key]:s.value},src+'（'+name+'）',isAbstract?s:null));
   fill.refresh=()=>{
    const equal=$(key).value.trim()===s.value&&(!isAbstract||($('page').value===String(s.page)&&(lastPage()||s.page)===(s.pageEnd||s.page)));
    fill.disabled=equal||$(key).disabled;
    if(isAbstract)row.querySelector('details').hidden=equal;
    fill.textContent=equal?(isAbstract?'已在摘要栏':'与表单一致'):$(key).disabled?'当前不可填入':'采用'+name
   };
   links.append(fill);row.append(head);
   if(key==='abstract'){
    const details=make('details');details.open=!$('abstract').value;
    details.append(make('summary','原文候选 · '+s.value.length+' 字'),make('p',s.value));
    row.append(details)
   }else row.append(make('p',s.value));
   if(s.quote)row.append(make('div',s.quote,'sub'));
   if(isAbstract){candidate.hidden=false;candidate.append(row)}else out.append(row)
  }
  if(!r.records.length&&!r.suggestions.length)out.append(make('p','暂未找到可填入的依据。请核对原题，或清空 DOI 后按原题重查。','sub'));
  refresh()
 }
 async function run(mode){
  const previous=jobFor(d);
  if(!out.isConnected||submitting.has(d.id)||(previous&&!previous.done))return;
  submitting.add(d.id);submitErrors.delete(d.id);paintJobs();
  try{
   const payload={id:d.id,rev:d.rev,revision:data.revision,mode,confirm:true,previous:previous?.number,
       title:$('originalTitle').value,doi:$('doi').value,type:$('type').value};
   if(data.reviews)acceptJobs(await request({...payload,op:'assist-start'}));
   else{
    // Updated assets may be served by a still-running previous desktop process.
    const result=await request({...payload,op:'assist'});
    jobs.set(d.id,{...payload,result,done:true,phase:'done'})
   }
  }catch(e){
   submitErrors.set(d.id,e.message);
   if(!e.expired)await pollJobs()
  }finally{
   submitting.delete(d.id);paintJobs();schedulePoll()
  }
 }
 show()
}
function reader(){
 refreshReader=null;
 const box=$('reader');box.replaceChildren();
 const d=docs.get(current);
 if(!d||!rows.includes(d)){
   const a=make('div',undefined,'empty');a.append(make('h2',bin?'没有已删除的文件':'当前筛选下没有待核对文献'),make('p',bin?'你选择删除的文件会暂存到这里。':'请更改筛选条件，或返回论文库。'));box.append(a);return
 }
 const h=make('section',undefined,'heading'),r=make('div',undefined,'row');
 const label=make('div',undefined,'wrap');label.append(badge('文献 '+d.id),tag(d),make('span',d.topic+' · '+(d.pages||'未知')+' 页','sub'));
 r.append(label);
 if(!bin)r.append(button('打开原文',()=>openPaper(d)));
 h.append(r,make('h2',d.zh),make('p',d.title,'sub'));box.append(h);
 if(bin){
  const t=make('div',undefined,'box');
  t.append(make('p','移入时间　'+d.removed.slice(0,19).replace('T',' ')),make('p','原路径　'+d.before),make('p','一并保留的快捷方式　'+d.linkCount+' 个'));
  const actions=make('div',undefined,'actions');
  actions.append(make('span',d.status==='重复下载'?'恢复后会回到“重复下载”，保留件不变。':'恢复后会回到原来的待确认状态。','sub'),button('还原文件',()=>save(d,'restore',{confirmation:'还原 '+d.id}),'primary'));
  box.append(t,actions);return
 }
 const location=make('div',undefined,'row review-path');
 location.append(make('span','已存入　'+d.path.split('/').slice(0,-1).join(' / ')),
   make('div',undefined,'wrap'));
 location.lastChild.append(button('打开文件所在位置',b=>d.status==='待确认'?request({op:'folder',id:d.id,rev:d.rev}):Desk.locateFile({rid:d.id},b),'link'),Desk.pathButton({rid:d.id},'link'));
 box.append(location);
 const source=make('details'),srcLabel=make('summary','文件名、来源和识别依据');
 source.append(srcLabel,make('p',d.path),make('p','原名　'+d.original),make('p','来源　'+(d.sources.join('、')||d.source)+'　·　SHA-256 前缀 '+d.signature),make('p',d.basis),make('p',d.verified||d.extraction||''));box.append(source);
 const compare=comparison(d);if(compare)box.append(compare);
 const section=make('div',undefined,'box'),reason=make('div',undefined,'row');
 reason.append(make('h3','待核对　'+d.reason));
 const locate=button('',()=>openPaper(d,Number(pageNum.value)),'link');
 if(d.kind==='PDF')reason.append(locate);
 section.append(reason,make('p',tip(d)));box.append(section);
 const form=make('div',undefined,'grid');box.append(form);
 const labelType=make('label','文献类型'),type=picker([['published','期刊或会议论文'],['draft','未发表稿件'],['thesis','学位论文'],['preprint','预印本']],'type');
 type.value=d.venue==='稿件'?'draft':d.venue==='学位论文'?'thesis':/arxiv|预印/i.test(d.venue)?'preprint':'published';
 labelType.append(type);form.append(labelType);
 const year=input(form,'year','发表或学位年份',d.year,4);year.inputMode='numeric';year.placeholder='核实四位年份';
 const venue=input(form,'venue','期刊、会议或预印本平台',d.venue,160);venue.setAttribute('list','venues');
 const options=make('datalist');options.id='venues';data.venues.forEach(v=>options.append(new Option(v,v)));form.append(options);
 const pageNum=input(form,'page','摘要文件页',d.page,5);pageNum.inputMode='numeric';pageNum.placeholder='可留空';
 function kind(){
  year.disabled=type.value==='draft';venue.disabled=year.disabled||type.value==='thesis';
  if(year.disabled){venue.value='稿件';year.value='';year.placeholder='不填发表年份'}
  else{
    year.placeholder='核实四位年份';
    if(type.value==='thesis')venue.value='学位论文';
    else if(['稿件','学位论文'].includes(venue.value))venue.value=''
  }
 }
 type.onchange=kind;kind();
 const topic=input(form,'topic','研究方向 · 可以直接输入新分类',d.topic==='方向待核'?'':d.topic,24,true);
 topic.setAttribute('list','topics');topic.placeholder='例如 生物学、天文学';
 const topics=make('datalist');topics.id='topics';data.topics.forEach(v=>topics.append(new Option(v,v)));form.append(topics);
 input(form,'zh','归档题名 · 用于文件名',d.zh,500,true);
 input(form,'originalTitle','原文题名',d.title,900,true);
 input(form,'doi','DOI（无法核实可留空）',d.doi,350,true);
 const abs=input(form,'abstract','原文摘要（不填 AI 概述）',d.abstract,20000,true,4);
 const candidate=make('div',undefined,'wide box');candidate.hidden=true;candidate.id='abstractCandidate';form.append(candidate);
 const no=make('input');no.type='checkbox';no.id='noAbstract';const nobox=make('div',undefined,'wide');
 const noLabel=make('label',undefined,'check');noLabel.append(no,' 本版没有可用的原文摘要，仅保留可核实信息');nobox.append(noLabel);form.append(nobox);
 let detected={abstract:d.abstract,page:d.page,pageEnd:d.pageEnd};
 const lastPage=()=>!no.checked&&abs.value===detected.abstract&&Number(pageNum.value)===detected.page&&detected.pageEnd>detected.page?detected.pageEnd:undefined;
 function updateLocation(){
  const n=Number(pageNum.value),end=lastPage();
  locate.hidden=no.checked||!Number.isInteger(n)||n<1||n>d.pages;
  locate.textContent='查看摘要原页 '+n+(end?'–'+end:'');
 }
 no.onchange=()=>{abs.disabled=no.checked;pageNum.disabled=no.checked;updateLocation()};
 form.addEventListener('input',updateLocation);updateLocation();
 const reread=button('重新识别摘要',async b=>{
  b.disabled=true;
  try{
   const result=await request({op:'extract-abstract',id:d.id,rev:d.rev});
   if(!form.isConnected||current!==d.id)return;
   if((no.checked||(abs.value.trim()&&abs.value!==result.abstract))&&!confirm('用这次识别的原文替换当前摘要和页码？确认归档前不会写入文献库。'))return;
   detected=result;no.checked=false;no.onchange();
   abs.value=result.abstract;pageNum.value=String(result.page);
   form.dispatchEvent(new Event('input',{bubbles:true}));
   msg('已按原文填入摘要，请对照文件第 '+result.page+(result.pageEnd?'–'+result.pageEnd:'')+' 页核实，尚未保存。');
   abs.focus()
  }finally{b.disabled=false}
 },'link');
 reread.title='只读取本地原件，不调用模型或联网';
 reason.append(reread);
 const evidence=input(form,'evidence','核对依据',type.value==='draft'?'本人核对稿件版本，未作为正式发表记录。':type.value==='thesis'?'原文件封面或扉页':'原文件首页及题录信息',500,true);
 type.addEventListener('change',()=>{evidence.value=type.value==='draft'?'本人核对稿件版本，未作为正式发表记录。':type.value==='thesis'?'原文件封面或扉页':'原文件首页及题录信息'});
 const check=make('input');check.type='checkbox';check.id='checked';const checked=make('label',undefined,'check');
 checked.append(check,'我已核对当前版本和所填信息，确认保留这份文献。');
 const note=make('p','点击“确认归档并下一篇”即确认已核对原文和题录。暂不确认也可检索。','sub');
 function protection(){
  const extra=level(d.id)<99||type.value==='draft'||no.checked;
  note.hidden=extra;
  if(extra)box.insertBefore(checked,note);
  else checked.remove()
 }
 box.append(note);protection();
 form.oninput=()=>{edited=true;check.checked=false;protection();paintBatch()};
 reviewTools(d,form,section,candidate,s=>{detected={...s,abstract:s.value}},lastPage);
 const controls=make('div',undefined,'actions'),right=make('div',undefined,'wrap');
 if(d.reminderKey){
  const toggle=button(d.muted?'恢复提醒':'不再提醒',()=>toggleReminder(d),'link');
  toggle.title=d.muted?'重新列入待确认':'从待办和后续一键审核中移除，保留原件、建议和检索状态';
  right.append(toggle)
 }
 const skip=button('先跳过',()=>swap(rows[(rows.indexOf(d)+1)%rows.length]));skip.disabled=rows.length<2;
 right.append(skip,button('确认归档并下一篇',async b=>{
   if(checked.isConnected&&!check.checked){check.focus();throw Error('请先对照原件，勾选页面下方的确认框后再保存。')}
   const choice={type:type.value,venue:venue.value,year:year.value,topic:topic.value,title:$('originalTitle').value,zh:$('zh').value,
    abstract:no.checked?'':abs.value,noAbstract:no.checked,page:no.checked?'':pageNum.value,pageEnd:lastPage(),doi:$('doi').value,evidence:evidence.value,checked:!checked.isConnected||check.checked};
   b.disabled=true;b.textContent='正在归档…';
   try{await save(d,'save',{choice})}
   finally{b.disabled=false;b.textContent='确认归档并下一篇'}
 },'primary'));
 controls.append(button('删除这份文件…',()=>prepare(d),'remove'),right);box.append(controls)
}

async function toggleReminder(d){
 if(!abandon())return;
 busy=true;$('reader').inert=true;
 const index=rows.indexOf(d),next=rows[index+1]?.id||rows[index-1]?.id||0;
 try{
  await Desk.library({op:'reminder',rid:d.id,key:d.reminderKey,muted:!d.muted});
  edited=false;await update(false,next,true);
  msg(d.muted?'已恢复提醒。':'已关闭提醒。可从左侧筛选的“已关闭提醒”恢复，原件仍可检索。');
  reveal(true)
 }finally{busy=false;$('reader').inert=false}
}
function applyFilter(){
 const key=$('filter').value,q=$('query').value.toLowerCase().trim();
 const number=Desk.paperNumber(q,data.rows),match=Desk.authorMatcher(q);
 rows=data.rows.filter(d=>(bin?d.deleted:!d.deleted&&d.status==='待确认'&&!!d.muted===(key==='muted'))&&
  (number?String(d.id)===number:!q||d.authors?.some(match)||[d.title,d.zh,d.fileName,d.original,d.venue,d.reason].join(' ').toLowerCase().includes(q))&&
  (bin||key==='all'||key==='muted'||key==='dup'&&level(d.id)<=1||key==='linked'&&level(d.id)<99||
   key==='draft'&&d.venue==='稿件'||key==='text'&&/摘要|CAJ|OCR/.test(d.reason)||
   key==='publication'&&/刊会|年份|冲突/.test(d.reason)))
   .sort((a,b)=>bin?b.removed.localeCompare(a.removed):level(a.id)-level(b.id)||a.id-b.id)
}
function draw(){
 applyFilter();
 if(!rows.some(d=>d.id===current))current=rows[0]?.id||0;
 $('total').textContent='共 '+rows.length+' 份'+(bin?'':'　·　疑似重复优先');
 const list=$('queue');list.replaceChildren();
 for(const d of rows){
   const b=button('',()=>{if(d.id!==current)swap(d)},'item'),title=make('span',undefined,'row');
   title.append(make('span','文献 '+d.id,'sub'),tag(d));b.append(title,make('b',d.zh),make('span',bin?'已移入回收站':d.reason,'sub'));
   if(!bin){
    const mark=badge('','job-label');mark.dataset.id=d.id;mark.hidden=true;
    title.insertBefore(mark,title.lastChild)
   }
   b.setAttribute('aria-current',String(d.id===current));b.dataset.id=d.id;list.append(b)
 }
 reader();paintJobs()
}
function mode(trash,id=0,restore=false){
 Desk.route(trash?'trash':id?'paper='+id:'',restore);
 bin=trash;current=id;edited=false;$('query').value='';$('filter').value=(!bin&&docs.get(id)?.muted)?'muted':'all';$('filter').hidden=bin;$('rescan').hidden=bin;
 $('title').textContent=bin?'论文回收站':'逐篇核对';
 $('backlog').setAttribute('aria-pressed',String(!bin));$('trash').setAttribute('aria-pressed',String(bin));draw()
}
async function update(full=false,id=0,keep=false){
 const value=await request({op:full?'rescan':'list'});
 acceptJobs(value.reviews);schedulePoll();
 data=value;docs=new Map(data.rows.map(x=>[x.id,x]));links=new Map();
 for(const p of data.pairs)for(const [a,b] of [[p.a,p.b],[p.b,p.a]]){
   if(!links.has(a))links.set(a,[]);
   links.get(a).push({...p,other:b})
 }
 for(const rel of links.values())rel.sort((x,y)=>x.level-y.level||x.other-y.other);
 const pending=data.rows.filter(d=>!d.deleted&&!d.muted&&d.status==='待确认'),recycled=data.rows.filter(d=>d.deleted);
 const mutedCount=data.rows.filter(d=>d.muted).length;
 const n=f=>pending.filter(f).length,likely=n(d=>level(d.id)<=1),pairs=data.pairs.filter(p=>p.level<=1).length;
 $('backlog').textContent='待确认 '+pending.length;$('trash').textContent='回收站 '+recycled.length;
 $('counts').textContent='比对 '+data.checked+' 份原件　·　疑似重复 '+pairs+' 对　·　'+n(d=>level(d.id)<99)+' 份待确认有相关版本'+(data.unavailable.length?'　·　'+data.unavailable.length+' 份需检查文件':'');
 const before=$('filter').value;
 $('filter').replaceChildren(new Option('全部待确认 · '+pending.length,'all'),new Option('疑似重复 · '+likely,'dup'),
   new Option('有相关版本 · '+n(d=>level(d.id)<99),'linked'),new Option('刊会或年份 · '+n(d=>/刊会|年份|冲突/.test(d.reason)),'publication'),
   new Option('摘要或文字 · '+n(d=>/摘要|OCR|CAJ/.test(d.reason)),'text'),new Option('稿件 · '+n(d=>d.venue==='稿件'),'draft'),new Option('已关闭提醒 · '+mutedCount,'muted'));
 if(keep){$('filter').value=before;current=id;edited=false;draw();Desk.route(bin?'trash':'',true)}
 else mode(args.has('trash'),id,true)
}
async function prepare(d){
 const meta=await request({op:'prepare',id:d.id,rev:d.rev});
 if(d.id!==current)return;
 const a=dialog('删除文献 '+d.id+' 这份文件？');
 a.append(make('h3',meta.name),make('p',d.path,'sub'),make('p','原文件将从论文库和检索结果中移出，暂存在本机论文回收站。其他版本保留，之后可以还原。'));
 if(meta.count)a.append(make('p','同时移入回收站的来源快捷方式有 '+meta.count+' 个。还原时会放回原位置。'));
 if(meta.skipped)a.append(make('p','另有 '+meta.skipped+' 个原快捷方式已变动，将保持原状。'));
 const another=related(d.id).filter(x=>x.level<=1);
 if(another.length)a.append(make('p','仍保留的疑似重复文献　'+another.map(x=>x.other).join('、'),'reviewNote'));
 const bar=make('div',undefined,'bar');bar.append(button('取消',()=>$('modal').close()),button('删除第 '+d.id+' 号 · 可还原',()=>save(d,'trash',{confirmation:'删除 '+d.id,links:meta.count}),'danger'));a.append(bar);
 bar.firstChild.focus()
}
async function save(d,op,payload){
 busy=true;$('modal').close();
 const index=rows.indexOf(d),next=rows[index+1]?.id||rows[index-1]?.id||0;
 $('reader').inert=true;
 try{
  msg(op==='save'?'':'正在核对文件并更新目录…');
  const result=await request({op,id:d.id,rev:d.rev,...payload});
  submitErrors.delete(d.id);
  edited=false;await update(false,next,true);
  if(op==='save'&&!result.skipped&&!result.warning){
   $('total').textContent='共 '+rows.length+' 份　·　文献 '+d.id+' 已归档'+(result.links?'，已同步 '+result.links+' 个快捷方式':'');
   reveal(true);return
  }
  msg('文献 '+d.id+' '+({save:'已归档',trash:'已移至回收站，可还原',restore:'已还原到'+d.status}[op])+
      (result.links?'。已同步 '+result.links+' 个快捷方式':'')+(result.skipped?'。已变动的快捷方式保持原状':'')+'。'+result.warning);
  reveal();$('message').scrollIntoView({block:'nearest'})
 }finally{busy=false;$('reader').inert=false}
}
function moveTab(trash,id=0,restore=false){
 if(!data)return;
 if(busy||!abandon()){
  if(restore)Desk.route(bin?'trash':'');
  return
 }
 msg('');mode(trash,id,restore);window.scrollTo(0,0)
}
$('backlog').onclick=()=>moveTab(false);
$('trash').onclick=()=>moveTab(true);
Desk.listen(params=>moveTab(params.has('trash'),Number(params.get('paper'))||0,true));
$('rescan').onclick=async()=>{
 if(busy||!abandon())return;
 try{busy=true;$('rescan').disabled=true;msg('正在读取原文件并逐页比对疑似重复的 PDF…');await update(true,current,true);msg('已按原文件重新查重。未改动论文。')}
 catch(e){fail(e)}finally{busy=false;$('rescan').disabled=false}
};
$('query').oninput=()=>{if(!busy&&abandon()){edited=false;draw()}};
$('filter').onchange=()=>{if(!busy&&abandon()){edited=false;draw()}};
window.addEventListener('beforeunload',e=>{if(edited||busy){e.preventDefault();e.returnValue=''}});
update(false,Number(args.get('paper'))||0).then(reveal).catch(fail);
