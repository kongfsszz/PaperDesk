'use strict';
/* Run before the first paint. Keep the preference when navigating or opening another tab. */
const PaperAppearance=(()=>{
 const key='paperdesk.appearance',system=matchMedia('(prefers-color-scheme: dark)');
 const valid=value=>['dark','light','system'].includes(value)?value:'system';
 let choice='system';
 function read(){try{return valid(localStorage.getItem(key))}catch{return choice}}
 function apply(value){
  choice=valid(value);
  document.documentElement.dataset.appearance=choice==='system'?(system.matches?'dark':'light'):choice;
  document.querySelectorAll('[name="pd-appearance"]').forEach(input=>{input.checked=input.value===choice})
 }
 function set(value){
  apply(value);
  try{localStorage.setItem(key,choice);return true}catch{return false}
 }
 apply(read());
 system.addEventListener('change',()=>{if(choice==='system')apply(choice)});
 window.addEventListener('storage',e=>{if(e.key===key||e.key===null)apply(read())});
 window.addEventListener('pageshow',e=>{if(e.persisted)apply(read())});
 return {set,get:()=>choice}
})();

/* Shared controls stay available while the user is reading, searching or editing. */
function attachPreferences(desk){
 const trigger=document.createElement('button');
 trigger.type='button';trigger.className='desk-link desk-preferences';
 trigger.setAttribute('aria-label','工作台设置');trigger.title='工作台设置 · 外观和启动';
 trigger.setAttribute('aria-haspopup','dialog');
 trigger.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 6h3m5 0h10M3 18h10m5 0h3M11 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Zm7 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z"/></svg>设置';
 desk.nav.append(trigger);
 const panel=document.createElement('dialog');
 panel.id='pd-preferences';panel.setAttribute('aria-labelledby','pd-prefs-title');
 panel.innerHTML=[
  '<div class="pd-title"><h2 id="pd-prefs-title">工作台设置</h2><button type="button" class="pd-close" aria-label="关闭工作台设置"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg></button></div>',
  '<div class="pd-fields"><fieldset><legend>界面外观</legend><div class="pd-options">',
  '<label><input type="radio" name="pd-appearance" value="system"><span>跟随系统</span></label>',
  '<label><input type="radio" name="pd-appearance" value="light"><span>浅色</span></label>',
  '<label><input type="radio" name="pd-appearance" value="dark"><span>深色</span></label>',
  '</div><p class="pd-hint" id="pd-theme-note">所有工作台页面立即生效。偏好保存在此浏览器中。</p></fieldset>',
  '<div class="pd-option"><div><h3 id="pd-startup-label">登录 Windows 后自动启动</h3><p id="pd-startup-note">后台监测收件箱，不自动打开浏览器。</p></div>',
  '<button type="button" role="switch" id="pd-startup" aria-labelledby="pd-startup-label" aria-describedby="pd-startup-note" aria-checked="false" disabled></button></div>',
  '<div class="pd-option"><div><h3 id="pd-desktop-label">桌面快捷方式</h3><p id="pd-desktop-note">双击桌面上的 PaperDesk 打开首页。</p></div>',
  '<button type="button" role="switch" id="pd-desktop" aria-labelledby="pd-desktop-label" aria-describedby="pd-desktop-note" aria-checked="false" disabled></button></div>',
  '<p id="pd-pref-status" role="status"></p></div>'
 ].join('');
 document.body.append(panel);
 const field=id=>panel.querySelector('#pd-'+id);
 const status=field('pref-status'),names=['startup','desktop'];
 const help=Object.fromEntries(names.map(key=>[key,field(key+'-note').textContent]));
 panel.querySelector('.pd-close').onclick=()=>panel.close();
 const themeChoices=panel.querySelectorAll('input[name="pd-appearance"]');
 for(const input of themeChoices)input.onchange=()=>{
  if(input.checked){
   const saved=PaperAppearance.set(input.value);
   field('theme-note').textContent=saved?'外观已保存，所有工作台页面立即生效。':'浏览器禁止本地存储，外观仅在本页生效。'
  }
 };
 let requestId=0;
 async function sync(name){
  const id=++requestId;
  for(const key of names)field(key).disabled=true;
  if(desk.file||!desk.ticket){
   status.textContent='当前为离线页面。请从正在运行的托盘打开首页，再修改启动选项。';
   return
  }
  status.textContent=name?'正在保存…':'正在读取 Windows 设置…';
  const body=name?{op:'set',name,enabled:field(name).getAttribute('aria-checked')!=='true'}:{op:'status'};
  try{
   const response=await fetch('/api/desktop',{method:'POST',headers:{'Content-Type':'application/json','X-Paperdesk':desk.ticket},body:JSON.stringify(body)});
   const result=await response.json();
   if(id!==requestId)return;
   if(!response.ok)throw Error(result.error||'未能读取设置，请从托盘重新打开。');
   for(const key of names){
    const state=result[key],control=field(key);
    control.setAttribute('aria-checked',String(state==='on'));
    control.disabled=state!=='on'&&state!=='off';
    field(key+'-note').textContent=state==='other'?'同名快捷方式属于其他安装，已保留。':
     state==='unavailable'?'无法读取当前用户目录或安装环境。':help[key]
   }
   status.textContent=name?(name==='startup'?'已更新下次登录时的启动设置。当前监测不受影响。':'桌面快捷方式已更新。'):'启动设置只影响当前 Windows 用户。'
  }catch(error){
   if(id===requestId)status.textContent=(error.message||'设置未完成。')+' 关闭后重新打开设置可重试。'
  }
 }
 for(const name of names)field(name).onclick=()=>sync(name);
 trigger.onclick=()=>{
  for(const input of themeChoices)input.checked=PaperAppearance.get()===input.value;
  panel.showModal();sync()
 };
 panel.addEventListener('close',()=>{requestId++;trigger.focus()});
}

document.addEventListener('DOMContentLoaded',()=>{if(typeof Desk!=='undefined')attachPreferences(Desk)},{once:true});
