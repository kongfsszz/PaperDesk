'use strict';
const $=id=>document.getElementById(id),elem=(tag,text,cls)=>{const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n};
const fragment=Desk.initial,session=Desk.ticket;
const labels={codex:'CX',openai:'AI',deepseek:'D',gemini:'G',qwen:'Q',anthropic:'A',ollama:'O'};
const tasks={classify:['研究方向与中文题名','按研究问题归类，生成题名和关键词。'],read:['摘要与深读','归档时生成摘要概述，研究工作台按需深读。'],ask:['提问与 AI 核对','用于逐篇和批量审核、跨论文提问与论述核查。']};
const pages={connect:['模型服务','管理本机 Codex 登录与外部 API 连接。'],tasks:['自动归档','选择新论文的处理方式、分类规则和桌面提醒。'],run:['试用模型','只发送下方确认的文字。不会读取或上传 PDF 文件。']};
const efforts={none:'关闭推理',minimal:'极低',low:'低',medium:'中',high:'高',xhigh:'很高',max:'极高',ultra:'最高'};
let state, selected, page='', catalog=[], check=null, changed=false, routeDirty=false,busy=false, loading=false;
const byId=id=>state.providers.find(p=>p.id===id);
const current=()=>byId(selected)||{id:'new',name:'自定义服务商',base:'',model:'',protocol:'chat'};
const show=(id,on)=>$(id).hidden=!on;
const option=(sel,label,v)=>sel.add(new Option(label,v));
function notice(id,t='',style=''){
 const n=$(id);n.className=style;n.textContent=t;n.hidden=!t;
}
async function post(op,data={}){
 const r=await fetch('/api/'+op,{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':session},body:JSON.stringify(data),cache:'no-store'}).catch(()=>{throw new Error('本机服务未连接，请运行“02_启动工作台.cmd”并刷新页面。')});
 const info=await r.json();
 if(!r.ok||info.error)throw new Error(info.error||'操作未完成。');
 return info
}
function freeze(lock){
 busy=lock;
 for(const d of ['connect','tasks','run','quick'])$(d).inert=lock;
 for(const b of document.querySelectorAll('.desk-sub nav button'))b.disabled=lock;
}
async function act(id,msg,fn){
 if(busy)return;
 freeze(true);notice(id,msg);
 try{await fn()}catch(err){notice(id,err.message,'error')}finally{freeze(false)}
}
function discard(){
 if(busy)return false;
 if((changed||routeDirty)&&!confirm('还有未保存的更改，确定放弃这次修改吗？'))return false;
 changed=routeDirty=false;
 $('key').value='';
 return true
}
function tabHash(key){return key==='tasks'?'':'tab='+key}
function restoreTab(params){
 const next=params.has('paper')?'run':params.get('tab');
 nav(Object.hasOwn(pages,next)?next:'tasks',true)
}
function nav(key,restore=false){
 if(!state||page===key)return;
 if(!discard()){
  if(restore)Desk.route(tabHash(page));
  return
 }
 page=key;
 Desk.route(tabHash(page),restore);
 for(const k of Object.keys(pages)){
  $('n-'+k).setAttribute('aria-pressed',String(k===page));
  show(k,k===page)
 }
 $('heading').textContent=pages[key][0];$('subtitle').textContent=pages[key][1];show('quick',page!=='run');
 if(key==='connect'){edit(selected==='new'?'codex':selected);if(selected==='codex'&&!check)refresh()}
 if(key==='tasks')routes();
 if(key==='run')trial();
 window.scrollTo(0,0)
}
function providers(){
 const side=$('side');side.replaceChildren();
 for(const p of state.providers){
  const btn=elem('button','');btn.setAttribute('aria-pressed',String(selected===p.id));btn.title=p.name;
  btn.dataset.pid=p.id;
  btn.append(elem('span',labels[p.id]||p.name[0].toUpperCase(),'logo '+p.id),elem('span',p.name,'text'));
  if((p.id==='codex'?check?.connected:p.saved))btn.append(elem('i','','lamp'));
  btn.onclick=()=>{if(selected!==p.id&&discard())edit(p.id)};
  side.append(btn)
 }
}
function tag(text,cls=''){
 $('providerState').textContent=text;$('providerState').className='tag '+cls;
}
function strength(list,protocol,model,want='',inherited=''){
 const codex=protocol==='codex',found=codex&&catalog.find(p=>model?p.id===model:p.default);
 list.replaceChildren();
 if(!state.effortChoices&&list.id!=='effort'){
  option(list,'重启后可设置','');list.disabled=true;return
 }
 const valid=state.effortChoices?.[protocol]||Object.keys(efforts);
 const allowed=codex?(found?.efforts||[]).filter(e=>valid.includes(e)):valid;
 const label=found?.normal&&efforts[found.normal]?'模型默认 · '+efforts[found.normal]:'模型默认';
 if(inherited||want==='default'){
  option(list,'跟随服务 · '+(efforts[inherited]||'默认'),'');
  option(list,label,'default')
 }else option(list,codex&&!found&&loading?'正在读取…':label,'');
 for(const e of allowed)option(list,(efforts[e]||e)+' · '+e,e);
 // Keep a saved level visible when the local model list is temporarily unavailable.
 if(want&&want!=='default'&&!allowed.includes(want))option(list,(efforts[want]||want)+' · 待核实',want);
 list.value=want||'';
 list.disabled=list.options.length===1||(loading&&list.id==='effort');
 list.title=codex?(found?'仅显示当前模型支持的强度。':'读取本机 Codex 模型后可选择强度。'):'外部接口支持的强度以服务商为准。';
 return found
}
function taskStrength(list,id,want){
 const pinned=id.startsWith('codex::'),p=byId(pinned?'codex':id);
 strength(list,p.protocol,pinned?id.slice(7):p.model,want,pinned?'':p.effort)
}
function renderStrength(want){
 const found=strength($('effort'),'codex',$('codexModel').value,want);
 $('which').textContent=found?'模型 ID　'+found.id+'　·　账户提供 '+catalog.length+' 个可选模型':'由本机 Codex 选择模型。';
}
function accountUI(){
 if(selected!=='codex')return;
 const p=current(),active=check?.connected;
 $('account').textContent=active?'已使用 ChatGPT 登录'+(check.plan&&check.plan!=='UNKNOWN'?' · '+check.plan:''):loading?'正在读取登录状态':'未能连接本机 Codex';
 $('accountNote').textContent=active?'使用此电脑上的官方登录，无需填写 API 密钥。':check?.error||'正在向本机 Codex 获取账户和可用模型。';
 $('refresh').disabled=loading;$('refresh').textContent=loading?'读取中…':'刷新账户';
 tag(active?'已连接':loading?'正在连接':'未连接',active?'ok':loading?'':'bad');
 const sel=$('codexModel');sel.replaceChildren();
 let id=changed?check?.wanted:p.model;
 option(sel,'跟随 Codex 默认模型','');
 for(const m of catalog)option(sel,m.name+(m.default?' · 默认':''),m.id);
 if(id&&!catalog.some(m=>m.id===id))option(sel,id+' · 未核实',id);
 sel.value=id||'';
 sel.disabled=loading;
 renderStrength(changed?check?.effort:p.effort);
 $('test').disabled=!active;$('save').disabled=loading;
}
async function refresh(quiet=false){
 if(loading)return;
 const wanted=$('codexModel').value,effort=$('effort').value;
 loading=true;check={wanted,effort};accountUI();
 try{
  let r=await post('models',{id:'codex'});catalog=r.models;check={...r,wanted,effort}
 }catch(e){catalog=[];check={error:e.message,wanted,effort}}
 finally{loading=false;providers();accountUI();
  if(page==='tasks')for(const k of Object.keys(tasks)){
   const model=$('route-'+k),level=$('route-effort-'+k);
   options(model,model.value);taskStrength(level,model.value,level.value)
  }
  if(page==='run'){
   options($('use'),$('use').value);
   taskStrength($('useEffort'),$('use').value,$('useEffort').value)
  }
  if(page==='tasks'&&!quiet)notice('routeMsg',check?.connected?'已载入本机 Codex 模型，可在任务下拉框中选择。':check?.error||'未获取到可用模型。',check?.connected?'success':'error')
 }
}
let libraryChecked=false;
async function checkCodexLibrary(){
 const button=$('checkLibrary'),status=$('libraryStatus');
 if(button.disabled)return;
 button.disabled=true;delete status.dataset.ready;
 status.textContent='正在检查 Codex 配置和只读索引…';
 try{
  const v=await post('codex-library');
  status.dataset.ready='true';
  status.textContent='已注册 '+v.tools+' 个只读工具　·　'+v.papers+' 份文献　·　'+v.pages.toLocaleString('zh-CN')+' 页正文';
  libraryChecked=true
 }catch(e){status.dataset.ready='false';status.textContent=e.message;libraryChecked=false}
 finally{button.disabled=false}
}
async function copyLibraryExample(){
 const node=$('libraryExample'),button=$('copyLibraryExample');
 try{await navigator.clipboard.writeText(node.textContent);button.textContent='已复制'}
 catch{const r=document.createRange();r.selectNodeContents(node);getSelection().removeAllRanges();getSelection().addRange(r);button.textContent='按 Ctrl+C'}
 setTimeout(()=>{button.textContent='复制提问'},3000)
}
function urlPreview(){
 const u=$('url').value.trim().replace(/\/+$/,'').replace(/\/(responses|chat\/completions|messages|models)$/,'');
 const path={responses:'/responses',chat:'/chat/completions',messages:'/messages'}[$('proto').value];
 $('urlHint').textContent=u?'请求地址　'+u+path:selected==='qwen'?'请粘贴阿里云百炼工作空间提供的兼容地址，通常以 /compatible-mode/v1 结尾。':'填写 API 基础地址和服务商要求的版本路径。本机服务可用 HTTP。';
 $('scopeNote').textContent=/^http:\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(u)?'请求将交给本机服务。请确认它已启动，并已准备好模型。':'请求通过你填写的接口发出，费用和数据处理由该服务商决定。请先检查目标地址。';
}
function edit(id){
 selected=id;changed=false;const p=current(),cx=id==='codex';
 providers();show('codex',cx);show('external',!cx);show('codexFields',cx);show('apiFields',!cx);show('remove',!cx&&!!p.saved);
 $('provider').textContent=p.name;$('type').textContent=cx?'本机 Codex 客户端':p.id==='ollama'?'本机推理服务':'独立 API 连接';
 $('logo').textContent=labels[id]||p.name[0].toUpperCase();$('logo').className='logo big '+id;
 $('save').disabled=false;$('test').disabled=false;$('key').value='';notice('feedback');
 $('scopeTitle').textContent=cx?'使用 ChatGPT 账户':'调用前确认';
 if(cx){
  $('scopeNote').textContent='跟随 Codex 默认模型仍会使用额度。若要仅在本地分类，可点左侧“不使用大模型 · 设置本地规则”并保存。';
  accountUI();
  if(!libraryChecked)checkCodexLibrary();
 }else{
  tag(p.saved?'已保存':'待配置',p.saved?'ok':'');
  show('nameField',!p.builtin);
  $('customName').value=id==='new'?'':p.name;$('proto').value=p.protocol;
  $('url').value=p.base;$('model').value=p.model;
  strength($('apiEffort'),p.protocol,p.model,p.effort);
  $('keyLabel').textContent=p.hasKey?'已加密保存，留空沿用':p.id==='ollama'||p.id==='new'?'本机接口可留空':'';
  $('key').placeholder=p.hasKey?'输入新密钥可替换当前密钥':'只在这里输入，不要发到对话里';
  $('apiList').replaceChildren();show('apiListField',false);
  $('which').textContent='可手动输入模型 ID。外部接口支持的档位以服务商为准，选择“模型默认”不发送强度参数。';
  urlPreview()
 }
}
function draft(){
 if(selected==='codex')return {id:selected,model:$('codexModel').value,effort:$('effort').value,revision:state.revision};
 return {id:selected,name:$('customName').value,base:$('url').value,protocol:$('proto').value,key:$('key').value,model:$('model').value,effort:$('apiEffort').value,revision:state.revision}
}
function loadAPI(){
 act('feedback','正在获取服务商的模型列表…',async()=>{
  const res=await post('models',draft()),sel=$('apiList');sel.replaceChildren();option(sel,'选择模型填入上方','');
  for(const m of res.models)option(sel,m.name,m.id);
  show('apiListField',true);sel.value=res.models.some(m=>m.id===$('model').value)?$('model').value:'';
  notice('feedback','已获取 '+res.models.length+' 个模型。请选择支持对话的模型。','success')
 })
}
function save(){
 act('feedback','正在保存…',async()=>{
 const r=await post('save',draft());state=r;edit(r.selected);
 notice('feedback','已保存。可在“自动归档”中分配给具体任务。','success')
 })
}
function remove(){
 if(!confirm('移除此连接的本机配置和保存的密钥？此操作不会注销服务商账户。'))return;
 act('feedback','正在移除…',async()=>{
  state=await post('remove',{id:selected,revision:state.revision});edit('codex');notice('feedback','已移除这项配置。','success')
 })
}
function test(){
 act('feedback','正在向选定模型发送固定短语并等待回复…',async()=>{
  const r=await post('test',draft());
  notice('feedback','已收到真实模型回复　·　'+r.model+'　·　'+r.seconds+' 秒'+(changed?'。当前修改尚未保存。':''),'success')
 })
}
function options(sel,key){
 sel.replaceChildren();
 for(const p of state.providers.filter(p=>p.saved))option(sel,p.name+'  /  '+(p.model||'跟随默认设置'),p.id);
 if(catalog.length){
  const group=elem('optgroup','');group.label='此 ChatGPT 账户 · 指定模型';
  for(const m of catalog)group.append(new Option('Codex  /  '+m.name,'codex::'+m.id));
  sel.append(group)
 }
 if(key.startsWith('codex::')&&![...sel.options].some(o=>o.value===key))option(sel,'Codex  /  '+key.slice(7)+' · 待核实',key);
 sel.value=key;
}
function useProvider(){const id=$('use').value;return byId(id.startsWith('codex::')?'codex':id)}
// Keep one source of truth in the existing multi-line format used by local classification.
function syncRuleText(){
 const lines=[];
 for(const row of $('ruleRows').children){
  const name=row.querySelector('.ruleName').value.trim(),keys=row.querySelector('.ruleKeys').value.trim();
  if(name||keys)lines.push(name+' = '+keys);
 }
 $('ruleText').value=lines.join('\n');
 notice('tryResult');policyChanged()
}
function addRuleRow(name='',keys=''){
 const row=elem('div','','ruleRow');
 function field(title,css,value,hint){
  const label=elem('label',title),entry=elem('input','',css);
  entry.value=value;entry.placeholder=hint;entry.autocomplete='off';
  entry.oninput=syncRuleText;
  label.append(entry);row.append(label);return entry
 }
 const topic=field('研究方向','ruleName',name,'选择方向或输入新方向');
 topic.setAttribute('list','builtInTopics');topic.maxLength=24;
 field('补充关键词','ruleKeys',keys,'例如，星系、恒星、galaxy');
 const remove=elem('button','移除','danger');remove.type='button';
 remove.onclick=()=>{
  const next=row.nextElementSibling||row.previousElementSibling;
  row.remove();
  (next?next.querySelector('.ruleName'):addRuleRow()).focus();
  syncRuleText()
 };
 row.append(remove);$('ruleRows').append(row);return topic
}
function ruleEditor(batch){
 show('ruleGrid',!batch);show('ruleBatch',batch);
 $('toggleBatch').textContent=batch?'逐条编辑':'批量编辑';
 if(batch)return;
 $('ruleRows').replaceChildren();
 for(const line of $('ruleText').value.split(/\r?\n/)){
  if(!line.trim())continue;
  const i=line.search(/[=:：＝]/);
  addRuleRow((i<0?line:line.slice(0,i)).trim(),i<0?'':line.slice(i+1).trim())
 }
 if(!$('ruleRows').children.length)addRuleRow()
}
function policyUI(){
 const offline=$('rulesMode').checked;
 show('modelRoutes',!offline);show('editRules',offline);
 $('modeBadge').textContent=routeDirty?'有未保存的更改':offline?'当前 · 仅本地规则':'当前 · 模型归档';
 $('modeHint').textContent=offline?'收件箱不调用模型，也不会自动深读。无法确定方向的论文会进入待确认清单。':'下方选择按任务生效。归档失败会保留原文件，不会自动换到其他接口。';
}
function ensureCatalog(){
 if(!check&&!loading&&state.effortChoices)refresh(true)
}
function policyChanged(){
 routeDirty=true;policyUI();notice('routeMsg');
 if($('modelMode').checked)ensureCatalog()
}
function routes(){
 notice('routeMsg');const host=$('routing');host.replaceChildren();
 $('rulesMode').checked=state.archive.mode==='rules';$('modelMode').checked=!$('rulesMode').checked;
 $('ruleText').value=state.archive.rules;$('notify').checked=state.archive.notify;
 $('builtInTopics').replaceChildren(...(state.builtInTopics||[]).map(name=>new Option(name,name)));
 ruleEditor(false);notice('tryResult');
 policyUI();
 for(const [k,[title,info]] of Object.entries(tasks)){
  const row=elem('div','','route'),text=elem('div',''),sel=elem('select','');
  text.append(elem('h3',title),elem('p',info));sel.id='route-'+k;sel.setAttribute('aria-label',title);
  const level=elem('select',''),modelLabel=elem('label','模型'),effortLabel=elem('label','推理强度');
  level.id='route-effort-'+k;level.setAttribute('aria-label',title+'的推理强度');
  const update=()=>taskStrength(level,sel.value,sel.value===state.routes[k]?state.routeEfforts?.[k]:'');
  options(sel,state.routes[k]);update();
  sel.onchange=()=>{update();policyChanged()};level.onchange=policyChanged;
  modelLabel.append(sel);effortLabel.append(level);
  row.append(text,modelLabel,effortLabel);host.append(row)
 }
 if($('modelMode').checked)ensureCatalog()
}
function saveTasks(){
 const r=Object.fromEntries(Object.keys(tasks).map(k=>[k,$('route-'+k).value]));
 act('routeMsg','正在保存…',async()=>{
  const archive={mode:$('rulesMode').checked?'rules':'model',rules:$('ruleText').value,notify:$('notify').checked};
  const routeEfforts=Object.fromEntries(Object.keys(tasks).map(k=>[k,$('route-effort-'+k).value]));
  try{state=await post('routes',{routes:r,routeEfforts,archive,revision:state.revision})}
  catch(e){
   if(archive.mode==='model'&&archive.rules!==state.archive.rules&&/规则|分类|第 \d+ 行/.test(e.message))
    throw new Error(e.message+' 请选择“不使用大模型”检查刚才修改的规则。');
   throw e
  }
  routeDirty=false;policyUI();
  notice('routeMsg','已保存。下一份新论文将使用'+(archive.mode==='rules'?'本地规则':'已选模型')+'，桌面提醒已'+(archive.notify?'开启。':'关闭。'),'success')
 })
}
function target(){
 const p=useProvider(),task=$('task').value,id=$('use').value;
 taskStrength($('useEffort'),id,id===state.routes[task]?state.routeEfforts?.[task]:'');
 if(p.id==='codex')ensureCatalog();
 $('target').textContent=p.id==='codex'?'将通过本机 Codex 客户端发送到 ChatGPT。':'将发送至 '+p.base+'，按该服务商的用量规则执行。';
 $('promptHint').textContent=$('task').value==='ask'?'仅发送输入框中的文字。每次都是独立请求。':'发送输入内容和任务说明，结果仅供参考，不自动移动或修改论文。';
 notice('runMsg');show('answerArea',false)
}
function taskChange(){options($('use'),state.routes[$('task').value]);target()}
function trial(){
 if(!$('task').value)for(const [k,[n]] of Object.entries(tasks))option($('task'),n,k);
 taskChange()
}
function count(){
 $('size').textContent=$('prompt').value.length.toLocaleString()+' / 24,000'
}
function send(){
 const text=$('prompt').value.trim();
 if(!text){notice('runMsg','请先输入题名、摘要或问题。','error');return}
 const spec={id:$('use').value,task:$('task').value,effort:$('useEffort').value,text,revision:state.revision};
 show('answerArea',false);
 act('runMsg','正在等待 '+useProvider().name+' 回复…',async()=>{
  const res=await post('ask',spec);notice('runMsg');show('answerArea',true);
  $('responseTitle').textContent='回复  /  '+res.model;$('answer').textContent=res.reply;
  $('copy').textContent='复制结果';$('answerArea').scrollIntoView({behavior:'smooth',block:'nearest'})
 })
}
async function main(){
 if(!session){notice('boot','请从程序目录的「模型设置.html」或「02_启动工作台.cmd」进入。','error');return}
 try{state=await post('state')}catch(e){notice('boot',e.message,'error');return}
 show('boot',false);show('connect',true);
 if(!state.effortChoices)notice('boot','后台尚未更新。请等正在进行的审核完成，再从托盘重启 PaperDesk，启用分任务推理强度。');
 for(const k of Object.keys(pages))$('n-'+k).onclick=()=>nav(k);
 $('quick').onclick=()=>nav('run');$('back').onclick=()=>nav('connect');
 $('add').onclick=()=>{if(discard()){edit('new');$('customName').focus()}};
 $('refresh').onclick=()=>refresh();$('save').onclick=save;$('remove').onclick=remove;
 $('checkLibrary').onclick=checkCodexLibrary;$('copyLibraryExample').onclick=copyLibraryExample;
 $('test').onclick=test;$('load').onclick=loadAPI;$('saveTasks').onclick=saveTasks;
 $('connect').addEventListener('input',e=>{
  if(!['INPUT','SELECT'].includes(e.target.tagName))return;
  changed=true;notice('feedback');
  if(['url','proto','key'].includes(e.target.id)){
   show('apiListField',false);urlPreview()
  }
  if(e.target.id==='codexModel')renderStrength('');
  if(['model','proto','url'].includes(e.target.id))strength($('apiEffort'),$('proto').value,$('model').value);
 });
 $('apiList').onchange=()=>{if($('apiList').value){$('model').value=$('apiList').value;strength($('apiEffort'),$('proto').value,$('model').value);changed=true}};
 $('useEffort').onchange=()=>{notice('runMsg');show('answerArea',false)};
 $('task').onchange=taskChange;$('use').onchange=target;$('send').onclick=send;$('prompt').oninput=count;
 $('example').onclick=()=>{
  if($('prompt').value&&!confirm('替换输入框当前内容？'))return;
  $('prompt').value=$('task').value==='ask'?'请用一句话解释论文的发表年份和文件下载年份有什么区别。':'A Sample Study of Reading Time Across Page Layouts';
  count()
 };
 $('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText($('answer').textContent);$('copy').textContent='已复制'}
  catch{let r=document.createRange();r.selectNodeContents($('answer'));getSelection().removeAllRanges();getSelection().addRange(r);$('copy').textContent='请按 Ctrl+C'}
 };
 window.addEventListener('beforeunload',e=>{if(changed||routeDirty||busy){e.preventDefault();e.returnValue=''}});
 selected='codex';
 for(const id of ['rulesMode','modelMode','notify'])$(id).onchange=policyChanged;
 $('localSettings').onclick=()=>{
   nav('tasks');
   if(page!=='tasks')return;
   if(!$('rulesMode').checked){$('rulesMode').checked=true;policyChanged()}
   $('ruleRows').querySelector('.ruleName').focus()
 };
 $('ruleText').oninput=()=>{notice('tryResult');policyChanged()};
 $('tryTitle').oninput=()=>notice('tryResult');
 $('toggleBatch').onclick=()=>ruleEditor($('ruleBatch').hidden);
 $('addRule').onclick=()=>{
   const empty=[...$('ruleRows').children].find(row=>!row.querySelector('.ruleName').value.trim()&&!row.querySelector('.ruleKeys').value.trim());
   if(empty){empty.querySelector('.ruleName').focus();return}
   if($('ruleRows').children.length>=50){notice('routeMsg','最多自定义 50 个方向。','error');return}
   addRuleRow().focus()
 };
 $('loadChoices').onclick=()=>{notice('routeMsg','正在读取本机 Codex 可用模型…');refresh()};
 $('tryRules').onclick=()=>act('tryResult','正在匹配本地规则…',async()=>{
  const t=$('tryTitle').value.trim();if(!t)throw Error('请先输入论文题名。');
  const v=await post('preview-rules',{rules:$('ruleText').value,text:t});
  notice('tryResult','预览目录　论文库 / '+v.topic+' / 期刊或会议 / 年份　·　'+(v.ruleEvidence.length?'命中 '+v.ruleEvidence.join('、'):'未找到可靠匹配，可增加关键词。'),'success')
 });
 $('notifyTest').onclick=()=>act('routeMsg','正在测试…',async()=>{
  const v=await post('notice');
  notice('routeMsg',v.sent?'通知已送至托盘。若未显示，请检查 Windows 通知或勿扰设置。':'请先启动归档助手，使任务栏托盘图标可用。',v.sent?'success':'error')
 });
 Desk.listen(restoreTab);
 restoreTab(fragment);
 if(fragment.has('paper')){
  const title=fragment.get('paper')||'';
  $('task').value='classify';taskChange();
  $('prompt').value=title.slice(0,1000);count()
 }
}
main();
