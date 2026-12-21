'use strict';
const $=id=>document.getElementById(id),el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
const ticket=Desk.ticket;
let all,mode='find',scope=0,current=0,older=false,seq=0,hits=[],payload=null,aiBusy=false;
const pretty=n=>Number(n).toLocaleString('zh-CN');
const message=s=>{$('alert').hidden=!s;$('alert').textContent=s||''};
function fail(e){message(e.message||'读取失败，请重试。');$('alert').scrollIntoView({block:'nearest'})}
function button(t,f,c){const b=el('button',t,c);b.type='button';b.onclick=()=>Promise.resolve().then(()=>f(b)).catch(fail);return b}
async function api(d,binary=false){
 const r=await fetch(binary?'/api/paper':'/api/research',{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':ticket},body:JSON.stringify(d)});
 if(r.status===403)throw Error('连接已过期，请重新打开本机的「研究工作台.html」。');
 if(binary&&r.ok)return await r.blob();
 const v=await r.json();if(!r.ok)throw Error(v.error||'连接失败');return v
}
function options(id,label,arr){
 const s=$(id);s.replaceChildren(new Option(label,''));
 for(const x of arr)s.add(new Option(x,x))
}
function show(t){$('dlgtitle').textContent=t;$('dlg').replaceChildren();if(!$('dialog').open)$('dialog').showModal();$('dialog').scrollTop=0;return $('dlg')}
$('close').onclick=()=>$('dialog').close();
function highlight(s,t,cls=''){
 const a=el('blockquote',undefined,cls),i=t?s.indexOf(t):-1;
 if(i<0)a.textContent=s;else a.append(s.slice(0,i),el('mark',t),s.slice(i+t.length));return a
}
function docTitle(doc){
 const a=el('div'),meta=el('div',undefined,'meta');
 meta.append(el('b','文献 '+doc.id),[doc.topic,doc.venue||'刊会待核',doc.year||'年份待核'].join('　/　'));
 a.append(meta,button(doc.zh||doc.title,()=>read(doc.id),'title'));
 if(doc.zh&&doc.zh!==doc.title)a.append(el('p',doc.title,'original'));
 return a
}
async function openPDF(p,n){
 const b=await api({rid:p.id},true),url=URL.createObjectURL(b);
 const a=el('a');a.href=url+(p.format==='PDF'?'#page='+n:'');a.target='_blank';a.rel='noopener';
 if(p.format!=='PDF')a.download=p.file.split('/').pop();
 a.click();setTimeout(()=>URL.revokeObjectURL(url),180000)
}
function sourceText(h){
 const p=h.paper||all.list.find(x=>x.id===h.rid);
 return [p.title,[p.venue,p.year].filter(Boolean).join(' · '),p.format+' 文件第 '+h.page+' 页','“'+h.quote+'”',p.file,p.note?'题录提示　'+p.note:''].filter(Boolean).join('\n')
}
async function page(h){
 const v=await api({op:'page',rid:h.rid,page:h.page,sid:h.sid});
 const a=show('文献 '+v.paper.id+'　/　文件第 '+v.page+' 页');
 a.append(el('h3',v.paper.zh),el('p',v.paper.title,'small'),button(v.paper.format==='PDF'?'打开原 PDF ↗':'获取 CAJ 原文',()=>openPDF(v.paper,v.page)));
 const t=el('div',undefined,'page'),mark=el('mark',v.quote);
 t.append(v.text.slice(0,v.offset),mark,v.text.slice(v.offset+v.quote.length));a.append(t);
 requestAnimationFrame(()=>mark.scrollIntoView({block:'center'}))
}
function refs(h){
 const p=h.paper||all.list.find(d=>d.id===h.rid),a=el('div',undefined,'refrow');
 const b=el('div',undefined,'actions');
 b.append(button('本页笔记',()=>{location.href=Desk.url('writing')+'#notes&rid='+p.id+'&n='+h.page}));
 b.append(button('第 '+h.page+' 页上下文',()=>page(h)),button(p.format==='PDF'?'打开 PDF ↗':'获取 CAJ',()=>openPDF(p,h.page)),button('复制引文与出处',async t=>{
   try{await navigator.clipboard.writeText(sourceText(h));t.textContent='已复制'}catch{const x=el('textarea');x.value=sourceText(h);show('复制引文').append(x);x.select()}
 }));
 a.append(el('span',(h.ref?'['+h.ref+']　':'')+h.tag+' · '+p.format+' 第 '+h.page+' 页','small'),b);return a
}
function renderAI(v,card=false){
 const host=$('ai');host.replaceChildren();if(!v)return;
 const a=el('section',undefined,'ai'),labels={question:'研究问题',novelty:'创新点',method:'实验与方法',finding:'关键结论',limit:'局限性'};
 a.append(el('h2',card?'AI 中文深读':'AI 归纳'),el('div',v.model+'　·　基于 '+v.source_count+' 段精选文本，点击证据编号对照原文。分析内容仍需判断。','small'));
 const from=v.sources||hits;
 for(const c of v.claims){
  const p=el('p');if(card)p.append(el('b',labels[c.field]+'　'));p.append(c.text);
  for(const ref of c.refs){
   const h=from.find(s=>s.ref===ref);
   if(h)p.append(button(ref+' · 第 '+h.page+' 页',()=>page(h)))
  }a.append(p)
 }
 if(card)for(const [f,label] of Object.entries(labels))if(!v.claims.some(c=>c.field===f))a.append(el('p',label+'　精选材料未给出可核实依据。','small'));
 host.append(a)
}
function check(h,m){
 const a=show('复核参数 · '+m.literal);
 a.append(el('h3',h.paper.zh),highlight(h.quote,m.literal),el('p','文件第 '+h.page+' 页。请对照原件，写明条件、参数用途或排除原因。','small'),button(h.paper.format==='PDF'?'查看 PDF 原件 ↗':'获取 CAJ',()=>openPDF(h.paper,h.page)));
 const input=el('textarea');input.maxLength=450;input.value=m.note;input.rows=3;input.placeholder='填写适用条件或修正说明';
 const buttons=el('div',undefined,'actions');
 for(const label of ['已核','待核','排除'])buttons.append(button(label,async()=>{
   await api({op:'review',mid:m.mid,key:m.key,verdict:label,note:input.value});
   $('dialog').close();await load()
 },label==='已核'?'primary':''));
 a.append(input,buttons)
}
function renderHit(h){
 const a=el('article');a.append(docTitle(h.paper));
 if(mode==='values'){
   const m=h.measures[0],row=el('div',undefined,'measure');
   row.append(el('strong',m.literal),el('b',m.name),el('span',m.role,'small'),el('span',m.verdict,m.verdict==='已核'?'pill':'pill warn'),button('复核与备注',()=>check(h,m),'minor'));
   a.append(row,highlight(h.quote,m.literal));
   a.append(el('p',!m.context?'适用条件待核，请查看本页上下文。':m.context===h.quote?'场景线索见上方原句，参数名称和用途由程序初判。':'同页场景线索　'+m.context,'small'));
   if(m.note)a.append(el('p',m.note,m.verdict==='已核'?'review yes':'review'))
 }else{
   a.append(highlight(h.quote,''));
   const t=el('div',undefined,'tokens');
   for(const m of h.measures)t.append(button(m.name+'　'+m.literal,()=>check(h,m),'tag'));
   if(t.childNodes.length)a.append(t);
   for(const m of h.measures)if(m.note)a.append(el('p',m.literal+'　'+m.note,m.verdict==='已核'?'review yes':'review'))
 }
 a.append(refs(h));return a
}
function blank(title,detail){const a=el('section',undefined,'panel empty');a.append(el('h2',title),el('p',detail));$('result').append(a)}
function clear(){
 seq++;hits=[];payload=null;current=0;
 $('more').hidden=$('versions').hidden=$('model').hidden=true;
 $('ai').replaceChildren();$('result').replaceChildren();$('status').textContent='';message('')
}
function readList(loadMore=false){
 Desk.route('card');
 rememberFilters();
 const q=$('query').value.trim().toLowerCase();
 const topic=$('topic').value;
 const list=all.list.filter(d=>(!topic||d.topic===topic)&&(!q||String(d.id)===q||[d.zh,d.title,d.doi,d.topic,d.venue].join(' ').toLowerCase().includes(q)));
 if(!q)list.sort((a,b)=>b.id-a.id);
 const k=loadMore?hits.length:0;
 if(!loadMore)clear();
 $('status').textContent=pretty(list.length)+' 份文献　·　选择标题查看摘录和中文分析';
 for(const p of list.slice(k,k+25)){
   const a=el('article');a.append(docTitle(p),el('p','可检索 '+p.indexed+' 页　·　'+p.sections+' / 5 项有匹配原句　·　'+p.n+' 个参数候选','small'));
   $('result').append(a);hits.push(p)
 }
 if(!list.length)blank('未匹配到论文','请缩短题目，或者更换研究方向。');
 $('more').hidden=hits.length>=list.length
}
async function read(id){
 Desk.route('paper='+id);
 if(mode!=='card')switchMode('card',false);
 clear();current=id;const n=seq;
 $('status').textContent='正在读取本机原文…';
 const v=await api({op:'card',rid:id});if(seq!==n)return;
 const p=v.paper;
 $('status').replaceChildren(button('← 论文列表',()=>readList(),'minor'),button('阅读与笔记',()=>{location.href=Desk.url('writing')+'#notes&rid='+p.id}),document.createTextNode('　已索引 '+p.indexed+' 个文件页'));
 $('model').hidden=p.indexed<2;$('model').textContent=v.analysis?'重新生成中文深读':'生成 AI 中文深读';
 const a=el('section',undefined,'panel');a.append(docTitle(p));
 if(v.summary)a.append(el('p',(v.basis?'AI 概述 · '+v.basis+'　':'AI 摘要概述　')+v.summary,'review'));
 const note=[p.note,v.extraction,(p.pages&&p.indexed<p.pages)?'部分页面无可读文本':'',p.doi?'DOI '+p.doi+'　'+(p.doiNote||'题录待核'):''].filter(Boolean).join(' · ');
 if(note)a.append(el('p',note,'small'));
 const foot=el('div',undefined,'refrow');foot.append(el('span',v.keywords?v.keywords.join('　'):'','small'),button('查看本篇参数　'+v.params,()=>{switchMode('values',false);scope=p.id;Desk.route('values&rid='+scope);return load()}));a.append(foot);
 $('result').append(a);
 renderAI(v.analysis,true);if(v.analysis)$('result').append($('ai').firstElementChild);
 const intro=el('p','按原文信号提取的候选句，需核对语境。未识别到的项目不代表论文没有讨论。','hint');$('result').append(intro);
 for(const [key,label] of Object.entries(v.labels)){
   const s=el('section',undefined,'panel read'),content=el('div');s.append(el('h3',label),content);
   if(!v.fields[key].length)content.append(el('p',p.indexed?'未定位到明确原句，请查原文。':'缺少可读正文，仅有题录或摘要。','small'));
   for(const h of v.fields[key]){
     const row=el('div',undefined,'source');row.append(highlight(h.quote,''),refs(h));content.append(row)
   }$('result').append(s)
 }
 window.scrollTo({top:0,behavior:'instant'})
}

async function load(more=false){
 if(mode==='card'){readList(more);return}
 if(!more)rememberFilters();
 const q=$('query').value.trim();
 if(!more)clear();
 if(mode==='find'&&!q){
   $('status').textContent='本机检索 · 输入中英文问题，或点击示例';
   blank('可以直接问论文里的实验条件','系统会给出原句、页码和出处，默认每个同题组只展示一条结果。');return
 }
 const n=++seq;
 $('status').textContent='正在检索本机证据…';$('more').hidden=true;
 $('scope').hidden=!scope;$('scope').textContent='文献 '+scope+' ×';
 const p={op:mode,q,topic:$('topic').value,limit:mode==='values'?16:10,skip:hits.length,rid:scope,versions:older};
 if(mode==='values')for(const key of ['kind','unit','role','verdict'])p[key]=$(key).value.trim();
 const v=await api(p);if(n!==seq)return;
 if(!more)payload=p;
 for(const h of v.hits){hits.push(h);$('result').append(renderHit(h))}
 $('more').hidden=!v.more;$('versions').hidden=mode!=='find';
 $('model').hidden=mode!=='find'||!hits.length;$('model').textContent='用模型归纳前 '+Math.min(10,hits.length)+' 条';
 if(!hits.length)blank('没有可引用的匹配结果','换一个关键词、单位或筛选范围。未找到证据时不会调用模型。');
 $('status').textContent='已展示 '+hits.length+' 条'+(v.more?'，可加载更多':'')+'　·　'+(mode==='find'?(older?'同题版本并列，请勿重复计数':'同题版本合并显示'):'自动识别的候选值，引用前请核对原件');
}
const filters=['query','topic','kind','unit','role','verdict'];
function rememberFilters(){
 const values=Object.fromEntries(filters.map(k=>[k,$(k).value]));
 history.replaceState({mode,values,older},'')
}
async function restoreView(params){
 const id=Number(params.get('paper'));
 if(id>0){Desk.route('paper='+id,true);return read(id)}
 const next=params.has('values')?'values':params.has('card')?'card':'find';
 const saved=history.state;
 switchMode(next,false);
 if(next==='values')scope=Number(params.get('rid'))||0;
 Desk.route(scope?'values&rid='+scope:next==='find'?'':next,true);
 if(saved?.mode===next&&saved.values){
  for(const key of filters)$(key).value=saved.values[key]||'';
  older=!!saved.older;
  if(older)$('versions').textContent='合并同题版本'
 }
 await load()
}
function switchMode(next,go=true){
 clear();mode=next;scope=0;older=false;$('scope').hidden=true;
 $('auto').hidden=next!=='card';
 for(const k of filters)$(k).value='';
 Desk.active(mode);
 if(go){Desk.route(mode==='find'?'':mode);window.scrollTo(0,0)}
 for(const k of ['kind','unit','role','verdict','csv'])$(k).hidden=mode!=='values';
 const info={find:['跨论文检索','输入研究问题，例如论文采用了哪些实验方法？','检索证据',
    pretty(all.papers)+' 份文献　·　'+pretty(all.pages)+' 页正文　·　中英文关键词与领域同义词匹配'],
  values:['科研参数证据库','搜参数名称、原文关键词或数值','查找参数',pretty(all.params)+' 条候选　·　来自 '+all.paramPapers+' 份文献　·　同一数值可在多处出现'],
  card:['论文深读','输入原题、中文题名、DOI 或文献编号','找论文',all.cards+' 份有分项摘录　·　'+(all.papers-all.cards)+' 份证据不足　·　中文深读按需生成']};
 const [h,ph,b,s]=info[mode];
 $('heading').textContent=h;$('sub').textContent=s;$('query').placeholder=ph;$('submit').textContent=b;
 $('versions').textContent='包含同题版本';
 const bar=$('samples');bar.replaceChildren();
 if(mode==='find'){
  bar.append(el('span','试着问'));
  for(const q of ['采用了哪些实验方法？','仿真参数如何设置？','研究有哪些局限性？'])bar.append(button(q,()=>{$('query').value=q;return load()}))
 }else if(mode==='values'){
   bar.append(button('只看已核对',()=>{$('verdict').value='已核';return load()}),button('查看时间参数',()=>{$('kind').value='时间';return load()}))
 }
 if(go)load().catch(fail)
}
function confirmModel(){
 const selected=mode==='card',id=current,snapshot=seq;
 const a=show(selected?'生成中文深读':'归纳已有证据');
 a.append(el('p','使用 '+all.routes[selected?'read':'ask']+'。'),
  el('p',selected?'将这篇论文的题名和最多 36 段精选原文提交给模型。模型分析会保存在本机，重新生成会更新当前分析。':'将问题、前 10 条匹配的原句及题名提交给模型。模型只能引用本次提供的证据。'),
  el('p','原文件不会发送。请确认所选材料可以交给该模型处理。','small'));
 a.append(button('确认并生成',async()=>{
  if(aiBusy||snapshot!==seq)return;
  aiBusy=true;$('dialog').close();$('model').disabled=true;$('model').textContent='模型正在分析…';
  const data=selected?{op:'analyze',rid:id}:{...payload,op:'answer',skip:0,limit:10};
  try{
    const v=await api({...data,revision:all.routes.revision});
    if(seq!==snapshot)return;
    if(selected)await read(id);
    else{
      if(!v.analysis)throw Error('没有匹配证据，未生成结论。');
      if(v.hits.some((x,i)=>x.sid!==hits[i]?.sid))throw Error('结果已经更新，请重新检索。');
      renderAI(v.analysis)
    }
  }finally{
    aiBusy=false;$('model').disabled=false;if(seq===snapshot)$('model').textContent=selected?'生成 AI 中文深读':'重新归纳证据'
  }
 },'primary'))
}
async function start(){
 all=await api({op:'overview'});
 const autoLabel=()=>$('auto').textContent='新论文自动 AI 深读　'+(all.automatic?'已开启':'已关闭');
 autoLabel();
 if(all.routes.archiveMode==='rules'){
   $('auto').textContent='仅本地规则 · 自动 AI 深读已关';
   $('auto').disabled=true
 }
 $('auto').onclick=()=>{
  const next=!all.automatic;
  const a=show(next?'开启新论文自动 AI 深读':'关闭自动 AI 深读');
  a.append(el('p',next?'开启后，仅对今后从收件箱新入库且正文可读的论文，将题名和最多 36 段精选原文提交给 '+all.routes.read+'。含未公开稿件时请谨慎开启。更改模型配置后需重新开启。':'不再提交后续新论文的正文。已开始的请求会继续完成，已生成的分析保留。'),
   el('p','本机分项摘录和参数提取始终自动运行，历史论文不会批量提交。','small'),
   button(next?'确认开启':'确认关闭',async()=>{
    const v=await api({op:'auto',enabled:next,revision:all.routes.revision});all.automatic=v.automatic;autoLabel();$('dialog').close()
   },'primary'))
 };
 $('local').textContent='● 本机索引已连接';
 $('route').textContent='日常检索在本机完成。手动生成时，深读使用 '+all.routes.read+'，跨论文归纳使用 '+all.routes.ask+'。';
 options('topic','全部方向',[...new Set(all.list.map(x=>x.topic))].sort());
 options('kind','全部量纲',all.kinds.map(x=>x.kind));
 options('role','全部用途',['设置或约束','结果或测量','对照或多值','图表或多值','含文献引用','用途待核','编码待核']);
 options('verdict','全部复核状态',['已核','待核','排除']);
 for(const a of Desk.nav.querySelectorAll('a[data-section]')){
  if(!['find','values','card'].includes(a.dataset.section))continue;
  a.onclick=e=>{
   if(e.button!==0||e.ctrlKey||e.shiftKey||e.altKey||e.metaKey)return;
   e.preventDefault();switchMode(a.dataset.section)
  }
 }
 Desk.listen(params=>restoreView(params).catch(fail));
 $('form').onsubmit=e=>{e.preventDefault();load().catch(fail)};
 for(const s of document.querySelectorAll('select'))s.onchange=()=>load().catch(fail);
 $('more').onclick=()=>load(true).catch(fail);
 $('reset').onclick=()=>switchMode(mode);
 $('versions').onclick=()=>{older=!older;$('versions').textContent=older?'合并同题版本':'包含同题版本';load().catch(fail)};
 $('scope').onclick=()=>{scope=0;Desk.route('values');load().catch(fail)};
 $('model').onclick=confirmModel;
 $('csv').onclick=async()=>{try{const v=await api({op:'export'});$('status').textContent='已保存 '+pretty(v.records)+' 条至「运行数据 / 科研参数证据.csv」。'}catch(e){fail(e)}};
 await restoreView(new URLSearchParams(location.hash.slice(1)))
}
start().catch(e=>{$('local').textContent='连接失败';fail(e)});
