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
 const paperUrl=(id,deep=false)=>file?url('find')+'#'+(deep?'paper':'profile')+'='+id:'/library/paper/'+id+(deep?'#deep':'');
 const make=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls;if(text)e.textContent=text;return e};
 // An explicit number is always exact. Keep unmatched bare numbers searchable as text (e.g. years).
 function paperNumber(input,items){
  const text=input.normalize('NFKC').trim();
  const marked=/^(?:(?:文献|论文|文章)\s*(?:编号|序号)?|编号|序号|id|#)\s*[:#]?\s*(\d+)$/i.exec(text)
    || /^第\s*(\d+)\s*篇$/.exec(text);
  if(!marked&&!/^\d+$/.test(text))return '';
  const id=(marked?marked[1]:text).replace(/^0+(?=\d)/,'');
  return marked||items.some(item=>String(item.id)===id)?id:''
 }
 // Match the words of a single byline name, independent of surname order and punctuation.
 const nameTokens=value=>String(value).normalize('NFKD').toLowerCase().replace(/\p{M}/gu,'').match(/[\p{L}\p{N}]+/gu)||[];
 function authorMatcher(query){
  const words=nameTokens(query),han=/\p{Script=Han}/u.test(query),compact=words.join('');
  return name=>{
   if(!compact)return false;
   const tokens=nameTokens(name);
   if(han)return tokens.join('').includes(compact);
   for(const word of words){
    const index=tokens.indexOf(word);
    if(index<0)return false;
    tokens.splice(index,1)
   }
   return true
  }
 }
 function active(key){
  const parent=!file&&['card','paper'].includes(key)?'library':key;
  sub.hidden=file||!['library','card'].includes(key);
  for(const item of [...nav.children,...sub.children]){
   if(item.dataset.section===(item.parentNode===sub?key:parent))item.setAttribute('aria-current','page');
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
 async function library(payload,binary=false,signal){
  const response=await fetch('/api/library',{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':ticket},body:JSON.stringify(payload),signal});
  if(response.status===403)throw Error('连接已过期，请从托盘重新打开论文库。');
  if(!response.ok){
   const reason=(await response.json()).error;
    throw Error(reason||'无法打开，请稍后重试。')
  }
  return binary?response.blob():response.json()
 }
 function fileAction({rid,source='original',name,digest},copy=false){
  if(file)throw Error('请从 PaperDesk 托盘打开工作台后再定位文件。');
  if(source==='inbox-preview')return library({op:copy?'inbox-path':'inbox-show',name});
  if(source==='translation')return library({op:copy?'translation-path':'translation-show',rid});
  if(source==='supplement-open')return library({op:copy?'supplement-path':'supplement-show',rid,digest});
  if(source!=='original')throw Error('无法定位此来源的文件。');
  return library({op:copy?'original-path':'show-original',rid})
 }
 async function locateFile(source,button){
  if(button?.disabled)return;
  if(button)button.disabled=true;
  try{return await fileAction(source)}finally{if(button)button.disabled=false}
 }
 function pathMessage(message,path){
  const dialog=make('dialog','pd-path-message',''),close=make('button','','关闭');
  dialog.setAttribute('aria-label','复制文件路径');
  dialog.append(make('p','',message));
  if(path){
   const field=make('input','','');field.readOnly=true;field.value=path;
   field.setAttribute('aria-label','文件完整路径');dialog.append(field)
  }
  close.type='button';close.onclick=()=>dialog.close();
  dialog.append(close);dialog.onclose=()=>dialog.remove();
  document.body.append(dialog);dialog.showModal();dialog.querySelector('input')?.select()
 }
 function pathButton(source,cls=''){
  const label='复制文件路径',b=make('button',cls,label);
  b.type='button';b.hidden=file;b.title='复制包含文件名的本机完整路径，可直接粘贴给 Codex';
  b.setAttribute('aria-live','polite');
  let timer;
  b.onclick=async()=>{
   clearTimeout(timer);b.textContent=label;b.disabled=true;
   try{
    const {path}=await fileAction(source,true);
    if(!b.isConnected)return;
    if(!path)throw Error('当前文件路径不可用，请刷新后再试。');
    try{await navigator.clipboard.writeText(path)}
    catch{pathMessage('浏览器未允许自动复制，按 Ctrl+C 复制选中的路径。',path);return}
    b.textContent='路径已复制';
    timer=setTimeout(()=>{b.textContent=label},1600)
   }catch(e){if(b.isConnected)pathMessage(e.message||'无法读取文件路径，请刷新后再试。')}
   finally{b.disabled=false}
  };
  return b
 }
 // Only deliver the excerpt to the new same-origin window. Keep it out of URLs and storage.
 function translate(text='',label='论文翻译'){
  if(file||!ticket){alert('请从托盘打开工作台后使用本地翻译。');return}
  const popup=window.open('/translate','_blank','popup,width=1150,height=790,resizable=yes,scrollbars=yes');
  if(!popup){alert('请允许本机工作台打开翻译窗口。');return}
  const clear=()=>window.removeEventListener('message',send);
  const send=event=>{
   if(event.source!==popup||event.origin!==location.origin||event.data!=='translation-ready')return;
   popup.postMessage({type:'paper-translation',text,label},location.origin);
   clear();clearTimeout(timer)
  };
  window.addEventListener('message',send);
  const timer=setTimeout(clear,15000)
 }
 function bilingual(rid,page=1,layout=false){
  if(file||!ticket){alert('请从托盘重新打开工作台后查看中英对照。');return}
  const params=new URLSearchParams({rid:String(rid),n:String(page)});
  // A popup gets its own initial copy of sessionStorage. A link or reload must
  // never be enough to start an inference job or download a PDF.
  let popup;
  try{
   if(layout)sessionStorage.setItem('paperdesk.layoutOnce',String(rid));
   popup=window.open('/bilingual#'+params,'_blank','popup,width=1290,height=920,resizable=yes,scrollbars=yes')
  }finally{if(layout)sessionStorage.removeItem('paperdesk.layoutOnce')}
  if(!popup)alert('请允许本机工作台打开中英对照窗口。')
 }
 function translatePdf(rid,page=1){bilingual(rid,page,true)}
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
  status.setAttribute('role','status');stage.tabIndex=0;stage.setAttribute('aria-label','原文 · 上下滚动连续阅读');
  const field=make('input','','');field.type='number';field.min='1';field.setAttribute('aria-label','文件页码');
  const total=make('span','',''),controller=new AbortController();
  const sheets=[],loaded=new Map();
  let n=Number(page)||1,count=0,reading=false,textMode=false,closed=false,frame=0;
  function action(text,fn){
   const b=make('button','',text);b.type='button';b.onclick=fn;return b
  }
  const prev=action('上一页',()=>jump(n-1)),next=action('下一页',()=>jump(n+1));
  const zoom=action('放大',()=>preserve(()=>{
   const big=stage.classList.toggle('pd-expanded');zoom.textContent=big?'适应宽度':'放大';
   if(!big)stage.scrollLeft=0
  }));
  const mode=action('查看文字',()=>preserve(()=>{
   textMode=!textMode;stage.classList.toggle('pd-words',textMode);
   stage.scrollLeft=0;
   for(const [i,data] of loaded)paint(i,data)
  }));
  const trans=action('翻译本页',()=>{
   const selection=window.getSelection();
   const chosen=selection&&stage.contains(selection.anchorNode)&&stage.contains(selection.focusNode)
    ?selection.toString().trim():'';
   const text=chosen||loaded.get(n)?.text?.trim();
   if(!text){problem.textContent='本页没有可提取的文字，请切换到有文字的页面。';problem.hidden=false;return}
   translate(text,chosen?'原文选段':'原文 · 第 '+n+' 页')
  });
  trans.hidden=file||source.source==='translation';
  const parallel=action('中英对照',()=>bilingual(source.rid,n));
  const layout=action('原版式翻译',()=>translatePdf(source.rid,n));
  layout.title='翻译整篇 PDF，保留原版式并自动下载';
  parallel.hidden=layout.hidden=true;
  trans.title='切换到“查看文字”后可选中一段翻译，未选择时翻译当前页';
  trans.onmousedown=e=>e.preventDefault();
  const selectionChanged=()=>{
   const s=window.getSelection();
   trans.textContent=s&&!s.isCollapsed&&stage.contains(s.anchorNode)&&stage.contains(s.focusNode)?'翻译选段':'翻译本页'
  };
  document.addEventListener('selectionchange',selectionChanged,{signal:controller.signal});
  const problem=make('div','pd-reader-problem','');
  problem.setAttribute('role','alert');problem.hidden=true;
  const locate=action('打开文件所在位置',async()=>{
   problem.hidden=true;
   try{await locateFile(source,locate)}
   catch(e){problem.textContent=e.message||'无法定位文件，请刷新后再试。';problem.hidden=false}
  });
  locate.hidden=file;
  const close=action('关闭',()=>dlg.close());
  close.autofocus=true;
  function controls(){
   if(document.activeElement!==field)field.value=n;
   field.disabled=!count;field.max=count;
   total.textContent=count?'/ '+count+' 页':'';
   prev.disabled=!count||n<=1;next.disabled=n>=count;
   const data=loaded.get(n);
   trans.disabled=!data;
   parallel.hidden=layout.hidden=file||!source.rid||!!source.source||data?.kind!=='PDF';
   mode.hidden=!textMode&&(!data?.image||!data?.text.trim());
   mode.textContent=textMode?'查看原页':'查看文字';
   zoom.hidden=textMode||!data?.image
  }
  function jump(number){
   if(!Number.isInteger(number)||number<1||number>count){field.value=n;return}
   n=number;field.value=n;
   stage.scrollTop=sheets[n].offsetTop-sheets[1].offsetTop;
   controls();schedule()
  }
  // Keep the same place within the visible page while its neighbours change height.
  function preserve(change){
   const anchor=sheets[n],top=anchor.offsetTop,height=anchor.offsetHeight;
   const offset=stage.scrollTop-top;
   change();
   stage.scrollTop=anchor.offsetTop+(offset<=0?offset:offset*anchor.offsetHeight/height);
   controls();schedule()
  }
  function paint(i,data){
   const sheet=sheets[i];
   sheet.replaceChildren();
   if(data.error){
    sheet.append(make('p','pd-reader-state',data.error),action('重新加载',()=>{
     loaded.delete(i);sheet.replaceChildren();schedule()
    }));
    return
   }
   if(!data.image||textMode){
    const words=make('pre','pd-reader-text',data.text||'此页没有可提取的文字，请切换至原页。');
    if(!data.image)sheet.append(make('p','pd-reader-state','此页仅支持文字预览，排版和字符可能有误。'));
    sheet.append(words)
   }else sheet.append(data.image)
  }
  // Empty sheets retain their size so the native scrollbar can span the entire document.
  function pageAt(y){
   let lo=1,hi=count;
   while(lo<hi){
    const mid=Math.ceil((lo+hi)/2);
    if(sheets[mid].offsetTop<=y)lo=mid;else hi=mid-1
   }
   return lo
  }
  function schedule(){
   if(!closed&&count&&!frame)frame=requestAnimationFrame(update)
  }
  function update(){
   frame=0;
   if(closed)return;
   const y=stage.scrollTop,h=stage.clientHeight,first=pageAt(y),last=pageAt(y+h-1);
   const current=y<=1?1:y+h>=stage.scrollHeight-1?count:pageAt(y+h*.48);
   if(current!==n){n=current;controls()}
   for(const [i,data] of loaded){
    if(i>=first-1&&i<=last+1)continue;
    const sheet=sheets[i];
    if(sheet.querySelector('pre'))sheet.style.setProperty('--text-height',sheet.offsetHeight+'px');
    if(data.image)data.image.removeAttribute('src');
    sheet.replaceChildren();loaded.delete(i)
   }
   if(reading)return;
   // Prefer what is visible, then warm just one page in each direction.
   const order=[n];
   for(let i=first;i<=last;i++)order.push(i);
   order.push(last+1,first-1);
   const needed=order.find(i=>i>=1&&i<=count&&!loaded.has(i));
   if(needed)load(needed)
  }
  function prepare(data){
   count=data.pages;
   const fragment=document.createDocumentFragment();
   if(data.image)stage.style.setProperty('--sheet-ratio',data.image.naturalWidth+'/'+data.image.naturalHeight);
   for(let i=1;i<=count;i++){
    const sheet=make('div','pd-reader-sheet','');
    if(!data.image)sheet.classList.add('pd-text-only');
    sheet.dataset.page=i;sheet.setAttribute('role','group');sheet.setAttribute('aria-label','文件第 '+i+' 页');
    fragment.append(sheet);sheets[i]=sheet
   }
   stage.replaceChildren(fragment)
  }
  async function load(number){
   reading=true;
   try{
    const value=await library({...source,op:'open-original',page:number},false,controller.signal);
    if(closed)return;
    if(!Number.isInteger(value.pages)||value.pages<number||value.page!==number||count&&value.pages!==count)
     throw Error('原文页数已变化，请关闭预览后重新打开。');
    const img=value.image?new Image():null;
    if(img){
     img.alt=title+' · 文件第 '+number+' 页';
     img.src='data:image/png;base64,'+value.image;
     await img.decode();
     if(closed)return
    }
    const data={image:img,text:value.text||'',pages:value.pages,kind:value.kind};
    const initial=!count;
    if(initial)prepare(data);
    loaded.set(number,data);
    preserve(()=>{
     const sheet=sheets[number];
     if(img)sheet.style.setProperty('--sheet-ratio',img.naturalWidth+'/'+img.naturalHeight);
     sheet.classList.toggle('pd-text-only',!img);
     paint(number,data)
    });
    if(initial)jump(number)
   }catch(e){
    if(closed)return;
    const error=e.message||'无法读取原文。';
    if(!count){
     status.textContent=error;
     stage.append(action('重新加载',()=>{stage.replaceChildren(status);status.textContent='正在读取…';load(number)}))
    }else{
     loaded.set(number,{error});
     preserve(()=>paint(number,{error}))
    }
   }finally{reading=false;schedule()}
  }
  field.onchange=()=>jump(Number(field.value));
  field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();stage.focus({preventScroll:true})}};
  field.onblur=()=>{field.value=n};
  dlg.onkeydown=e=>{
   if(e.target===field||e.ctrlKey||e.altKey||e.metaKey||!count)return;
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault();jump(n+(e.key==='ArrowLeft'?-1:1))
   }else if(['ArrowUp','ArrowDown','PageUp','PageDown'].includes(e.key)){
    e.preventDefault();
    stage.scrollBy(0,(e.key.endsWith('Up')?-1:1)*(e.key.startsWith('Page')?stage.clientHeight*.9:72))
   }
  };
  const resize=new ResizeObserver(schedule);
  dlg.onclose=()=>{
   closed=true;controller.abort();cancelAnimationFrame(frame);resize.disconnect();
   for(const data of loaded.values())data.image?.removeAttribute('src');
   loaded.clear();dlg.remove();
   document.documentElement.classList.remove('pd-reading');
   if(launch?.isConnected)launch.focus({preventScroll:true});
   window.scrollTo(...previous)
  };
  controls();nav.append(prev,field,total,next,zoom,mode,trans,parallel,layout,locate,pathButton(source));bar.append(name,nav,close);
  stage.append(status);dlg.append(bar,problem,stage);
  document.body.append(dlg);document.documentElement.classList.add('pd-reading');dlg.showModal();
  if(file){status.textContent='请从 PaperDesk 托盘打开论文库，以便在浏览器内查看原文。';return}
  stage.addEventListener('scroll',schedule,{passive:true});resize.observe(stage);
  status.textContent='正在读取第 '+n+' 页…';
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
  if(!file&&key==='card')continue;
  const link=make('a','desk-link',label);link.href=url(key);link.dataset.section=key;
  nav.append(link)
 }
 const directory=make(file?'a':'button','desk-link desk-folder','归档目录 ↗');
 if(file){directory.href='./论文库/';directory.target='_blank';directory.rel='noopener'}
 else{directory.type='button';directory.onclick=()=>folder('archive')}
 nav.append(directory);wrap.append(logo,nav);header.replaceChildren(wrap);
 const sub=make('nav','desk-sub');
 sub.id='pd-library-nav';sub.setAttribute('aria-label','论文库子菜单');
 for(const [key,label] of [['library','论文列表'],['card','论文深读']]){
  const a=make('a','',label);a.href=url(key);a.dataset.section=key;sub.append(a)
 }
 if(!file&&['home','library','research'].includes(view))header.after(sub);
 active(view==='research'?initial.has('values')?'values':initial.has('card')||initial.has('paper')?'card':'find':view);
 return {active,route,listen,paperNumber,authorMatcher,initial,ticket,file,url,paperUrl,library,openOriginal,preview,locateFile,pathButton,folder,nav,translate,bilingual,translatePdf}
})();
