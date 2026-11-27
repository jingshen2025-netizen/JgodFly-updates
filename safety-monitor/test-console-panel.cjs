const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
const testMode=process.env.JGOD_TEST_MODE==='combat'?'combat':'support';
const profile=path.resolve(__dirname,'..','audit-tools','build-cache','monitor','.qa-console');
fs.mkdirSync(profile,{recursive:true});
fs.rmSync(path.join(profile,'DevToolsActivePort'),{force:true});
const chrome='C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const target=pathToFileURL(path.join(__dirname,'..','web','console.html')).href;
const child=spawn(chrome,['--headless=new','--no-first-run','--disable-background-networking',
  '--disable-extensions',`--user-data-dir=${profile}`,'--remote-debugging-port=0',target],
  {windowsHide:true,stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let socket;
async function main(){
  let port;
  for(let i=0;i<100;i++){try{port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);if(port)break;}catch{}await delay(100);}
  assert.ok(port,'Chrome debugging port');
  let tab;
  for(let i=0;i<50;i++){const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();tab=tabs.find(t=>t.type==='page'&&t.url.startsWith('file:'));if(tab)break;await delay(100);}
  assert.ok(tab,'console page');
  socket=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((ok,fail)=>{socket.addEventListener('open',ok,{once:true});socket.addEventListener('error',fail,{once:true});});
  let next=0;const pending=new Map();
  socket.addEventListener('message',event=>{const msg=JSON.parse(String(event.data));const p=pending.get(msg.id);if(p){pending.delete(msg.id);msg.error?p.reject(new Error(msg.error.message)):p.resolve(msg.result);}});
  function call(method,params={}){return new Promise((resolve,reject)=>{const id=++next;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});}
  async function evalJs(expression){const result=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(result.exceptionDetails)throw new Error(result.exceptionDetails.text);return result.result.value;}
  await call('Runtime.enable');
  await evalJs("window.__FF_MODE__="+JSON.stringify(testMode)+";window.__FF_SESSION__='qa-session';window.__FF_ROLE__='qa-role';window.__flyffSafetyBridge={port:38743,token:'test'};window.__qaRequests=[];window.__qaAuto={enabled:false,hours:2,startedAt:null};window.fetch=async(u,o)=>{window.__qaRequests.push({url:u,body:o?.body});const b=o?.body?JSON.parse(o.body):null;if(u.includes('/auto-close')&&b)window.__qaAuto={enabled:b.enabled,hours:b.hours,startedAt:b.enabled?(window.__qaAuto.startedAt||100):null};return {ok:true,json:async()=>u.includes('/auto-close')?{ok:true,...window.__qaAuto,running:window.__qaAuto.enabled,remainingSeconds:window.__qaAuto.hours*3600}:u.includes('/visual-line')?{ok:true,visible:true,gameConnected:false,gameApplied:false}:{ok:true,enabled:true,roles:[],sampleSaved:false,templateMode:'white-box',visualPortAvailable:true}}};document.body.className='ff-popup';document.body.innerHTML='<div id=ff-drawer><div id=ff-head><span id=ff-role>qa-role</span></div><div id=ff-body><section class=fp-sec><div class=fp-stitle><h3>运行方式</h3></div></section></div></div>'");
  let result;
  for(let i=0;i<60;i++){result=await evalJs("({panel:!!document.querySelector('.safety-panel'),toggle:!!document.querySelector('.safety-panel .sw'),status:document.querySelector('.safety-status')?.textContent||''})");if(result.panel&&result.status.includes('已连接'))break;await delay(250);}
  assert.equal(result.panel,true);
  assert.equal(result.toggle,true);
  assert.ok(result.status.includes('已连接'),result.status);
  let visual;
  for(let i=0;i<40;i++){
    visual=await evalJs("({line:!!document.querySelector('.safety-line-panel .fp-sw'),lineStatus:document.querySelector('.safety-line-status')?.textContent||'',title:getComputedStyle(document.querySelector('.fp-stitle h3')).color})");
    if(visual.lineStatus && !visual.lineStatus.includes('正在读取'))break;
    await delay(250);
  }
  assert.equal(visual.line,testMode==='support');
  if(testMode==='support') assert.ok(!visual.lineStatus.includes('正在读取'),visual.lineStatus);
  assert.equal(visual.title,'rgb(184, 210, 255)');
  const timer=await evalJs("({panel:!!document.querySelector('.auto-close-panel'),last:document.querySelector('#ff-body')?.lastElementChild?.classList.contains('auto-close-panel'),options:[...document.querySelectorAll('.auto-close-hours option')].map(o=>o.value),status:document.querySelector('.auto-close-status')?.textContent||''})");
  assert.equal(timer.panel,true);
  assert.equal(timer.last,true);
  assert.deepEqual(timer.options,['1','2','3','4','5']);
  assert.ok(timer.status.includes('已停用'),timer.status);
  await evalJs("document.querySelector('.auto-close-panel .fp-sw').click()");
  await delay(100);
  const banner=await evalJs("({text:document.querySelector('.auto-close-banner')?.textContent||'',hidden:document.querySelector('.auto-close-banner')?.hidden})");
  assert.equal(banner.hidden,false);
  assert.ok(banner.text.includes('倒计时'),banner.text);
  await evalJs("document.querySelector('.auto-close-hours').value='5';document.querySelector('.auto-close-hours').dispatchEvent(new Event('change',{bubbles:true}))");
  await delay(100);
  const saved=await evalJs("window.__qaRequests.filter(r=>r.url.includes('/auto-close')&&r.body).map(r=>JSON.parse(r.body))");
  assert.ok(saved.some(value=>value.role==='qa-role'&&value.hours===5&&value.enabled===true));
  console.log('CONSOLE_PANEL_OK '+testMode+' '+JSON.stringify(result));
  await call('Browser.close').catch(()=>{});
}
main().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>{if(socket)socket.close();if(child.exitCode===null)child.kill();});
