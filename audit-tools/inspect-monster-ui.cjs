const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const profile=path.resolve(__dirname,'build-cache','monster-inspect');
fs.mkdirSync(profile,{recursive:true});
fs.rmSync(path.join(profile,'DevToolsActivePort'),{force:true});
const chrome='C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const target=pathToFileURL(path.resolve(__dirname,'..','web','console.html')).href;
const child=spawn(chrome,['--headless=new','--no-first-run','--disable-background-networking','--disable-extensions','--window-size=480,860',`--user-data-dir=${profile}`,'--remote-debugging-port=0',target],{windowsHide:true,stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let socket;
async function main(){
  let port;
  for(let i=0;i<100;i++){try{port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);if(port)break;}catch{}await delay(100);}
  if(!port)throw Error('Chrome did not start');
  const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const tab=tabs.find(t=>t.type==='page'&&t.url.startsWith('file:'));
  socket=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((r,j)=>{socket.addEventListener('open',r,{once:true});socket.addEventListener('error',j,{once:true});});
  let id=0;const pending=new Map();
  socket.addEventListener('message',event=>{const m=JSON.parse(String(event.data));const p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);}});
  const call=(method,params={})=>new Promise((resolve,reject)=>{const key=++id;pending.set(key,{resolve,reject});socket.send(JSON.stringify({id:key,method,params}));});
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.text);return r.result.value;};
  await call('Runtime.enable');
  const info=await evaluate(`(async()=>{
    window.__FF_MODE__='${process.env.MODE==='support'?'support':'combat'}';window.__FF_SESSION__='qa-session';window.__FF_ROLE__='qa-role';
    window.__flyffSafetyBridge={port:38743,token:'test'};
    window.__running=false;window.__dashboardAcks=[];window.__commandDelivered=false;
    window.__meta={'60食人鱼01':{group:'60-90',alias:'食人鱼'},'山刀01':{group:'ungrouped',alias:''}};
    window.__dashboardRegistrations=[];
    window.fetch=async(url,options)=>{if(String(url).includes('/dashboard/register')){window.__dashboardRegistrations.push(JSON.parse(options.body));return {ok:true,json:async()=>({ok:true,new:${process.env.DASH_PROBE==='1'?'true':'false'}})};}if(String(url).includes('/dashboard/commands')){const commands=${process.env.DASH_COMMAND_PROBE==='1'?'!window.__commandDelivered? [{id:"qa-cmd",running:true}]:[]':'[]'};window.__commandDelivered=true;return {ok:true,json:async()=>({ok:true,commands})};}if(String(url).includes('/dashboard/ack')){window.__dashboardAcks.push(JSON.parse(options.body));return {ok:true,json:async()=>({ok:true})};}if(String(url).includes('/monster-library')){if(options?.body){const body=JSON.parse(options.body);window.__meta[body.name]={group:body.group,alias:body.alias};return {ok:true,json:async()=>({ok:true,entry:window.__meta[body.name]})};}return {ok:true,json:async()=>({ok:true,entries:window.__meta,groups:['ungrouped','1-60','60-90','90-120']})};}return {ok:true,json:async()=>({ok:true,enabled:true,roles:[],sampleSaved:false,templateMode:'white-box',visualPortAvailable:true})};};
    const baseFetch=window.fetch;
    window.fetch=async(url,options)=>{
      if(!String(url).includes('/monster-templates'))return baseFetch(url,options);
      const body=options?.body?JSON.parse(options.body):null;
      if(body?.action==='apply')window.__templateSaved=body;
      return {ok:true,status:200,json:async()=>({ok:true,entries:{},changed:[],errors:[]})};
    };
    window.__monsters=[{name:'60食人鱼01',file:'60食人鱼01.png'},{name:'山刀01',file:'山刀01.png'},{name:'1·红',file:'1·红.png'}];
    window.pywebview={api:new Proxy({}, {get:(target,name)=>target[name] || (async(...args)=>{window.__calls.push({name,args});if(name==='list_monsters')return {ok:true,monsters:window.__monsters};if(name==='load_config')return {attackNormal:[encodeURIComponent('60食人鱼01')]};if(name==='get_run_state')return {running:window.__running};if(name==='run_combat')window.__running=true;if(name==='stop_combat')window.__running=false;return {ok:true};})})};
    window.close=()=>{window.__calls.push({name:'window.close',args:[]});};
    if (!${process.env.LATE_WRAP==='1'}) window.dispatchEvent(new Event('pywebviewready'));
    window.__calls=[];
    const script=document.createElement('script');script.src='overlay.js';document.head.append(script);
    await new Promise(r=>setTimeout(r,800));
    document.querySelector('[data-tab=target]')?.click();
    await new Promise(r=>setTimeout(r,500));
    if (${process.env.TEMPLATE_PROBE==='1'}) {
      // Isolated console component preview; native host normally opens this drawer.
      document.querySelector('#ff-drawer').style.setProperty('transform','none','important');
      for(const node of document.querySelectorAll('body div')) {
        if(!node.closest('#ff-panel-root') && node.textContent.trim().startsWith('注意:')) node.remove();
      }
      document.querySelector('.fp-libdd').open=true;
      document.querySelector('.monster-template-button').click();
      await new Promise(r=>setTimeout(r,100));
      const editor=document.querySelector('.monster-template-editor');
      editor.scrollIntoView({block:'center'});
      editor.querySelector('select').value='prefix2';
      editor.querySelector('input').value='皇家小丑术士';
      editor.querySelector('button').click();
      await new Promise(r=>setTimeout(r,100));
      return {buttons:document.querySelectorAll('.monster-template-button').length,saved:window.__templateSaved,
        status:editor.querySelector('[role=status]').textContent,overflow:document.documentElement.scrollWidth>innerWidth};
    }
    if (${process.env.DASH_PROBE==='1'}) {
      await new Promise(r=>setTimeout(r,1500));
      return {registrations:window.__dashboardRegistrations,calls:window.__calls.filter(c=>c.name==='minimize_window'),collapse:!!document.querySelector('#jg-collapse-settings')};
    }
    if (${process.env.DASH_COMMAND_PROBE==='1'}) {
      await new Promise(r=>setTimeout(r,1700));
      return {registrations:window.__dashboardRegistrations,acks:window.__dashboardAcks,calls:window.__calls.filter(c=>['run_combat','stop_combat'].includes(c.name)).map(c=>({name:c.name,session:c.args.at(-1)}))};
    }
    if (${process.env.RUN_PROBE==='1'}) {
      const button=document.querySelector('#ff-runtoggle');
      const before={text:button?.textContent,title:button?.title,html:button?.outerHTML};
      button?.click();
      await new Promise(r=>setTimeout(r,350));
      const after={text:button?.textContent,title:button?.title,html:button?.outerHTML};
      if (${process.env.DO_STOP==='1'}) {button?.click();await new Promise(r=>setTimeout(r,250));}
      return {before,after,calls:window.__calls.map(c=>({name:c.name,args:c.args}))};
    }
    if (${process.env.CLOSE_PROBE==='1'}) {
      const before={drawer:document.querySelector('#ff-drawer')?.outerHTML.slice(0,300),drawerClass:document.querySelector('#ff-drawer')?.className,rootClass:document.querySelector('#ff-panel-root')?.className,style:document.querySelector('#ff-drawer')?.getAttribute('style'),rootStyle:document.querySelector('#ff-panel-root')?.getAttribute('style'),bodyClass:document.body.className,body:document.body.outerHTML.slice(0,200)};
      document.querySelector('#ff-close')?.click();
      await new Promise(r=>setTimeout(r,100));
      return {calls:window.__calls.slice(-8),before,after:{drawer:document.querySelector('#ff-drawer')?.outerHTML.slice(0,300),drawerClass:document.querySelector('#ff-drawer')?.className,rootClass:document.querySelector('#ff-panel-root')?.className,style:document.querySelector('#ff-drawer')?.getAttribute('style'),rootStyle:document.querySelector('#ff-panel-root')?.getAttribute('style'),bodyClass:document.body.className,body:document.body.outerHTML.slice(0,200)},body:document.body.outerHTML.slice(0,1000)};
    }
    if (${process.env.REFRESH_PROBE==='1'}) {
      const before=window.__calls.filter(call=>call.name==='list_monsters').length;
      window.__monsters=[...window.__monsters,{name:'新怪物',file:'新怪物.png'}];
      document.querySelector('.monster-refresh').click();
      await new Promise(r=>setTimeout(r,300));
      const picker=document.querySelector('[data-pick=attackNormal]');
      picker.closest('.fp-picker').querySelector('[data-group="60-90"]').click();
      const filtered=[...picker.options].map(o=>({value:o.value,label:o.textContent}));
      return {before,after:window.__calls.filter(call=>call.name==='list_monsters').length,names:[...document.querySelectorAll('.fp-libitem')].map(row=>row.querySelector('.nm')?.textContent),filtered,body:document.body.outerHTML.slice(0,30000)};
    }
    if (${process.env.PREVIEW_ONLY==='1'}) return {body:document.body.outerHTML.slice(0,30000),calls:window.__calls.slice(0,35),err:window.__ffPopupError||''};
    const filter=document.querySelector('.monster-group-filter');
    filter.value='60-90';filter.dispatchEvent(new Event('change',{bubbles:true}));
    await new Promise(r=>setTimeout(r,50));
    const filtered=[...document.querySelectorAll('.fp-libitem')].map(r=>({name:r.querySelector('.nm')?.textContent,hidden:r.hidden}));
    const normalChoices=[...document.querySelector('[data-pick=attackNormal]').options].map(o=>({value:o.value,label:o.textContent}));
    document.querySelector('.fp-libitem .monster-rename').click();
    const input=document.querySelector('.monster-name-input');input.value='新版食人鱼';input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
    await new Promise(r=>setTimeout(r,60));
    const renamed=window.__meta['60食人鱼01'];
    filter.value='90-120';filter.dispatchEvent(new Event('change',{bubbles:true}));
    document.querySelector('[data-shot]').click();
    const list=document.querySelector('.fp-liblist');
    const row=document.createElement('div');row.className='fp-libitem';row.innerHTML='<span class="nm">新怪物</span><button data-delmon="'+encodeURIComponent('新怪物')+'">×</button>';list.append(row);
    await new Promise(r=>setTimeout(r,80));
    const captured=window.__meta['新怪物'];
    return {body:document.body.outerHTML.slice(0,30000),calls:window.__calls.slice(0,35),filtered,normalChoices,renamed,captured,err:window.__ffPopupError||''};
  })()`);
  console.log(JSON.stringify(info,null,2));
  if(process.env.TEMPLATE_PROBE==='1') {
    const assert=require('node:assert/strict');
    assert.equal(info.buttons,3); assert.equal(info.saved?.mode,'prefix2');
    assert.equal(info.saved?.text,'皇家小丑术士'); assert.equal(info.overflow,false);
    assert.match(info.status,/已保存/);
  }
  const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});
  fs.mkdirSync(path.resolve(__dirname,'reports','qa'),{recursive:true});
  fs.writeFileSync(path.resolve(__dirname,'reports','qa','monster-groups-preview.png'),Buffer.from(shot.data,'base64'));
  await call('Browser.close').catch(()=>{});
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>{if(socket)socket.close();if(child.exitCode===null)child.kill();});
