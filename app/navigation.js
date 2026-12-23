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
    throw Error(reason||'无法打开，请稍后重试。')
  }
  return binary?response.blob():response.json()
 }
 function openOriginal(rid,page=1,title=''){
  return preview({rid},page,title||'文献 '+rid)
 }
 function preview(source,page=1,title='原文'){
  const launch=document.activeElement,previous=[window.scrollX,window.scrollY];
  const dlg=make('dialog','pd-reader',''),bar=make('div','pd-reader-bar','');
  dlg.setAttribute('aria-label','原文预览');
  const name=make('strong','',title),nav=make('div','pd-reader-nav','');
  name.title=title;
  const stage=make('div','pd-reader-page',''),status=make('p','pd-reader-state','');
  status.setAttribute('role','status');stage.tabIndex=0;
  const img=new Image(),words=make('pre','pd-reader-text','');
  const field=make('input','','');field.type='number';field.min='1';field.setAttribute('aria-label','文件页码');
  const total=make('span','','');
  let n=Number(page)||1,count=0,reading=false,textMode=false,data=null,closed=false;
  function action(text,fn){
   const b=make('button','',text);b.type='button';b.onclick=fn;return b
  }
  const prev=action('上一页',()=>load(n-1)),next=action('下一页',()=>load(n+1));
  const zoom=action('放大',()=>{
   const big=stage.classList.toggle('pd-expanded');zoom.textContent=big?'适应宽度':'放大'
  });
  const mode=action('查看文字',()=>{textMode=!textMode;paint()});
  const close=action('关闭',()=>dlg.close());
  close.autofocus=true;
  function paint(){
   const text=!data.image||textMode&&!!data.text.trim();
   img.hidden=text;words.hidden=!text;
   mode.hidden=!data.image||!data.text.trim();mode.textContent=text?'查看原页':'查看文字';
   zoom.hidden=text;
   status.textContent=data.image?'':'此页仅支持文字预览，排版和字符可能有误。';
   status.hidden=!!data.image;
   stage.scrollTo(0,0)
  }
  function controls(){
   field.value=n;field.disabled=reading||!count;field.max=count;
   total.textContent=count?'/ '+count+' 页':'';
   prev.disabled=reading||n<=1;next.disabled=reading||n>=count
  }
  async function load(number){
   if(reading||closed||!Number.isInteger(number)||number<1||count&&number>count){controls();return}
   reading=true;controls();stage.setAttribute('aria-busy','true');
   status.hidden=false;status.textContent='正在读取第 '+number+' 页…';
   try{
    const value=await library({...source,op:'open-original',page:number});
    if(closed)return;
    if(!value.pages||value.page!==number)throw Error('后台版本已变化，请重启 PaperDesk 后重新打开工作台。');
    data=value;n=value.page;count=value.pages;
    if(value.image)img.src='data:image/png;base64,'+value.image;
    else img.removeAttribute('src');
    img.alt=title+' · 文件第 '+n+' 页';
    words.textContent=value.text;paint()
   }catch(e){status.textContent=e.message||'无法读取原文。'}
   finally{reading=false;controls();stage.removeAttribute('aria-busy')}
  }
  field.onchange=()=>load(Number(field.value));
  field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();field.blur()}};
  dlg.onkeydown=e=>{
   if(e.target===field||e.ctrlKey||e.altKey||e.metaKey)return;
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault();load(n+(e.key==='ArrowLeft'?-1:1))
   }
  };
  dlg.onclose=()=>{
   closed=true;img.removeAttribute('src');data=null;dlg.remove();
   document.documentElement.classList.remove('pd-reading');
   if(launch?.isConnected)launch.focus({preventScroll:true});
   window.scrollTo(...previous)
  };
  img.hidden=words.hidden=zoom.hidden=mode.hidden=true;
  nav.append(prev,field,total,next,zoom,mode);bar.append(name,nav,close);
  stage.append(status,img,words);dlg.append(bar,stage);
  document.body.append(dlg);document.documentElement.classList.add('pd-reading');dlg.showModal();
  if(file){
   controls();status.textContent='请从 PaperDesk 托盘打开论文库，以便在浏览器内查看原文。';return
  }
  return load(n)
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
 return {active,route,listen,initial,ticket,file,url,library,openOriginal,preview,folder,nav}
})();
