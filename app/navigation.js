'use strict';
// Every section uses the same header. Only a local launcher supplies a session.
const Desk=(()=>{
 const header=document.getElementById('desk-header'),view=header.dataset.view;
 const file=location.protocol==='file:',initial=new URLSearchParams(location.hash.slice(1));
 let ticket='';
 if(!file){
  ticket=initial.get('session')||sessionStorage.getItem('paperdesk')||sessionStorage.getItem('research')||sessionStorage.getItem('paperReview')||'';
  if(ticket)sessionStorage.setItem('paperdesk',ticket);
  // Don't keep the launcher token or a private model prompt in the address bar.
  if(initial.has('session')||view==='settings'&&initial.has('paper')){
   const clean=new URLSearchParams(initial);
   clean.delete('session');
   if(view==='settings'&&clean.has('paper')){clean.delete('paper');clean.set('tab','run')}
   history.replaceState(history.state,'',location.pathname+(clean.size?'#'+clean:''))
  }
 }
 const sections={
  home:['首页','./首页.html','/library#home'],
  library:['论文库','./论文库.html','/library'],
  review:['核对与查重','./待确认核对.html','/review'],
  settings:['模型设置','./模型设置.html','/'],
  find:['跨论文检索','./研究工作台.html','/research'],
  values:['参数证据库','./研究工作台.html#values','/research#values'],
  card:['论文深读','./研究工作台.html#card','/research#card'],
  writing:['论文写作','./论文写作.html','/workspace']
 };
 const url=key=>sections[key][file?1:2];
 const make=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls;if(text)e.textContent=text;return e};
 function active(key){
  for(const item of nav.querySelectorAll('[data-section]')){
   if(item.dataset.section===key)item.setAttribute('aria-current','page');
   else item.removeAttribute('aria-current')
  }
 }
 function route(hash='',replace=false){
  const next=hash?'#'+hash:'';
  if(location.hash!==next)history[replace?'replaceState':'pushState'](null,'',location.pathname+next)
 }
 function listen(fn){
  window.addEventListener('popstate',()=>fn(new URLSearchParams(location.hash.slice(1))))
 }
 async function library(payload,binary=false){
  const response=await fetch('/api/library',{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':ticket},body:JSON.stringify(payload)});
  if(response.status===403)throw Error('连接已过期，请从托盘重新打开论文库。');
  if(!response.ok){
   const reason=(await response.json()).error;
   if(payload.op==='open-original'&&response.status===400&&reason==='请检查输入内容。'){
    throw Object.assign(Error('当前后台还不支持直接打开原文。请先保存修改，右键托盘图标，选择“重新启动 PaperDesk”，再从托盘打开工作台。'),{restartRequired:true})
   }
   throw Error(reason||'无法打开，请稍后重试。')
  }
  return binary?response.blob():response.json()
 }
 function openOriginal(rid){
  return library({op:'open-original',rid})
 }
 function folder(key){
  if(file)return;
  library({op:'folder',key}).catch(e=>alert(e.message||'无法打开目录，请检查本机服务。'))
 }
 const wrap=make('div','desk-inner'),logo=make('a','desk-brand','科研工作台'),nav=make('nav','desk-nav');
 logo.href=url('home');logo.title='返回首页';
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 const path=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 32 32');svg.setAttribute('aria-hidden','true');
 path.setAttribute('d','M3 6L16 10L29 6V25L16 29L3 25Z M16 10V29 M8 2L16 5L24 2');
 svg.append(path);logo.prepend(svg);
 nav.setAttribute('aria-label','工作台主导航');
 for(const [key,[label]] of Object.entries(sections)){
  const link=make('a','desk-link',label);link.href=url(key);link.dataset.section=key;
  nav.append(link)
 }
 const directory=make(file?'a':'button','desk-link desk-folder','归档目录 ↗');
 if(file){directory.href='./论文库/';directory.target='_blank';directory.rel='noopener'}
 else{directory.type='button';directory.onclick=()=>folder('archive')}
 nav.append(directory);wrap.append(logo,nav);header.replaceChildren(wrap);
 active(view==='research'?initial.has('values')?'values':initial.has('card')||initial.has('paper')?'card':'find':view);
 return {active,route,listen,initial,ticket,file,url,library,openOriginal,folder,nav}
})();
