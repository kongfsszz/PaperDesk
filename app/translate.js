'use strict';
const $=id=>document.getElementById(id);
const src=$('source'), out=$('output'), model=$('model'), from=$('from'), to=$('to');
const paper=location.pathname==='/translate';
const key=paper?'translate.paper':'translate.instant';
const historyList=[];
const savedKey='translate.saved';
function stored(k,fallback=''){
 try{return localStorage.getItem(k)??fallback}catch{return fallback}
}
function store(k,v){
 try{localStorage.setItem(k,v);return true}catch{return false}
}
let saved=[];
try{const items=JSON.parse(stored(savedKey,'[]'));if(Array.isArray(items))saved=items}catch{}
let timer,toastTimer,version=0,active=false,queued=false,current=null,models={},ready=false,initial=null;
function toast(text){
 clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;
 toastTimer=setTimeout(()=>$('toast').hidden=true,2450)
}
function notify(text='',error=false){
 $('notice').textContent=text;$('notice').hidden=!text;$('notice').classList.toggle('error',error)
}
function sourceLang(){
 if(from.value!=='auto')return from.value;
 const han=(src.value.match(/\p{Script=Han}/gu)||[]).length;
 const latin=(src.value.match(/[a-z]/gi)||[]).length;
 return han>0&&han*5>=latin?'zh':'en'
}
const other=v=>v==='en'?'zh':'en';
const same=(a,b)=>a&&b&&a.text===b.text&&a.result===b.result&&a.target===b.target;
function actions(){
 $('star').disabled=$('copy').disabled=!current;
 const starred=current&&saved.some(r=>same(r,current));
 $('star').setAttribute('aria-pressed',String(!!starred));
 $('star').title=starred?'取消收藏':'收藏到本机'
}
function update(){
 const n=src.value.length;
 $('count').textContent=n.toLocaleString('en-US')+' / 12,000';
 $('count').classList.toggle('error',n>12000);
 $('clear').hidden=!n;
 from.options[0].textContent=from.value==='auto'&&src.value.trim()?'检测到'+(sourceLang()==='zh'?'中文':'英语'):'自动检测';
 to.value=other(sourceLang());
 $('translate').disabled=!ready||!src.value.trim()||n>12000||$('translate').classList.contains('working')
}
async function api(data){
 const headers={'Content-Type':'application/json'};
 if(paper)headers['X-Paperdesk']=sessionStorage.getItem('paperdesk')||'';
 else headers['X-Local-Translate']='1';
 const res=await fetch('/api/translate',{method:'POST',headers,body:JSON.stringify(data)});
 const obj=await res.json();
 if(!res.ok)throw Error(obj.error||'本机模型暂时不可用。');
 return obj
}
function reset(){
 version++;clearTimeout(timer);queued=false;current=null;out.textContent='';
 $('status').textContent='';out.parentNode.classList.remove('busy');
 $('translate').classList.remove('working');
 if(ready)notify();
 actions();update()
}
function change(now=false){
 reset();
 if(src.value.length>12000){notify('已保留全部原文。请分段输入，每次最多 12,000 个字符。',true);return}
 if(!ready||!src.value.trim())return;
 if(now)run();
 else if($('auto').checked)timer=setTimeout(run,550)
}
async function run(){
 clearTimeout(timer);
 if(!ready||!src.value.trim()||src.value.length>12000||$('translate').classList.contains('working'))return;
 if(active){queued=true;notify('正在等待上一次翻译完成…');return}
 const id=++version,text=src.value.trim(),target=to.value,name=model.value;
 active=true;current=null;actions();
 $('translate').classList.add('working');update();
 out.textContent='';out.parentNode.classList.add('busy');$('status').textContent=models[name];
 notify('正在翻译…');
 const wait=setTimeout(()=>{if(id===version)notify(name==='vox'?'正在处理，首次加载 VoxNexus 可能需要半分钟，长文会更久…':'正在本机处理，首次加载模型或翻译长文需要一些时间…')},2700);
 const t=performance.now();
 try{
  const {translation}=await api({model:name,text,target});
  if(id!==version)return;
  if(!translation)throw Error('模型未返回译文，请重试。');
  current={text,target,result:translation,name};
  out.textContent=translation;out.scrollTop=0;notify();
  $('status').textContent=models[name]+'  ·  '+((performance.now()-t)/1000).toFixed(1)+' 秒';
  if(!same(historyList[0],current))historyList.unshift(current);
  historyList.splice(30);actions()
 }catch(err){
  if(id===version)notify(err instanceof TypeError?'连接中断，请重新打开翻译窗口。':err.message,true)
 }finally{
  clearTimeout(wait);active=false;
  if(id===version){out.parentNode.classList.remove('busy');$('translate').classList.remove('working');update()}
  if(queued){queued=false;run()}
 }
}
src.addEventListener('input',e=>e.isComposing?reset():change());
src.addEventListener('compositionend',()=>change());
src.onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();run()}};
from.onchange=()=>change();
to.onchange=()=>{from.value=other(to.value);change()};
$('swap').onclick=()=>{
 const dest=to.value;
 if(current)src.value=current.result;
 from.value=dest;change();src.focus()
};
model.onchange=()=>{store(key,model.value);change()};
$('auto').onchange=()=>{
 clearTimeout(timer);
 if($('auto').checked&&!current)run()
};
$('translate').onclick=run;
$('clear').onclick=()=>{src.value='';change();src.focus()};
$('paste').onclick=async()=>{
 try{const text=await navigator.clipboard.readText();if(text){src.value=text;change()}else toast('剪贴板没有文字')}
 catch{toast('请按 Ctrl + V 粘贴')}
 src.focus()
};
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText(out.textContent);toast('译文已复制')}
 catch{const sel=window.getSelection();sel.selectAllChildren(out);toast('请按 Ctrl + C 复制')}
};
$('star').onclick=()=>{
 const exists=saved.some(r=>same(r,current));
 const next=exists?saved.filter(r=>!same(r,current)):[current,...saved];
 if(!store(savedKey,JSON.stringify(next))){toast('浏览器无法保存收藏');return}
 saved=next;actions();toast(exists?'已取消收藏':'已收藏到本机')
};
function list(favorites){
 const d=$('dialog'),items=favorites?saved:historyList;
 $('listTitle').textContent=favorites?'收藏':'本次记录';
 $('hint').textContent=favorites?'仅保存在当前浏览器的本机存储中。':'最近 30 条，关闭窗口后清空。';
 const entries=$('entries');entries.replaceChildren();
 if(!items.length)entries.textContent=favorites?'还没有收藏的译文。':'还没有翻译记录。';
 for(const r of items){
  const row=document.createElement('div'),b=document.createElement('button'),del=document.createElement('button');
  row.className='entry';
  for(const text of [r.text,r.result]){
   const s=document.createElement('span');s.textContent=text;b.append(s)
  }
  b.onclick=()=>{
   d.close();reset();src.value=r.text;from.value=other(r.target);
   if(Object.hasOwn(models,r.name))model.value=r.name;
   out.textContent=r.result;current=r;$('status').textContent=models[r.name]||'已保存的译文';actions();update();src.scrollTop=0
  };
  del.textContent='移除';del.onclick=()=>{
   const next=items.filter(x=>x!==r);
   if(favorites&&!store(savedKey,JSON.stringify(next))){toast('无法更新本地收藏');return}
   items.splice(items.indexOf(r),1);actions();list(favorites)
  };
  row.append(b,del);entries.append(row)
 }
 if(!d.open)d.showModal()
}
$('history').onclick=()=>list(false);$('saved').onclick=()=>list(true);$('close').onclick=()=>$('dialog').close();
function fill(text){
 src.value=text;from.value='auto';src.scrollTop=0;change(true)
}
const samples=[
 ['学术论文','We study the trade-off between energy efficiency and latency in optical networks.'],
 ['技术交流','在 100 Gbps 的链路上，测得的往返时延为 5 毫秒。'],
 ['日常表达','Could we move our meeting to tomorrow afternoon?']
];
for(const [label,text] of samples){
 const b=document.createElement('button'),title=document.createElement('b');
 b.className='sample';title.textContent=label;title.append($('translate').querySelector('svg').cloneNode(true));
 b.append(title,document.createTextNode(text));b.onclick=()=>fill(text);$('samples').append(b)
}
function receive(e){
 if(!paper||!opener||e.origin!==location.origin||e.source!==opener||e.data?.type!=='paper-translation'||typeof e.data.text!=='string')return;
 window.removeEventListener('message',receive);
 window.opener=null;
 $('context').textContent=e.data.label||'论文翻译';
 initial=e.data.text;fill(initial)
}
if(paper){
 $('context').textContent='论文翻译';document.title='本地翻译 · PaperDesk';
 if(opener){window.addEventListener('message',receive);opener.postMessage('translation-ready',location.origin)}
}
async function init(){
 update();
 try{
  models=(await api({op:'models'})).models;
  model.replaceChildren();
  for(const [id,name] of Object.entries(models))model.add(new Option(name,id));
  if(!model.length)throw Error('未配置本机翻译模型。请按 README 的“本地翻译”说明连接模型服务。');
  const preferred=stored(key,paper?'hunyuan':'vox');
  if(Object.hasOwn(models,preferred))model.value=preferred;
  ready=true;change(initial!==null)
 }catch(e){
  model.replaceChildren(new Option('未连接模型',''));model.disabled=true;
  notify(e instanceof TypeError?'本机连接失败，请重新打开窗口。':e.message,true)
 }
}
init();
