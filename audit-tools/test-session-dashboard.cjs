const {spawn} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const profile = path.resolve(__dirname, 'build-cache', 'dashboard-inspect');
fs.mkdirSync(profile, {recursive:true});
fs.rmSync(path.join(profile, 'DevToolsActivePort'), {force:true});
const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const child = spawn(chrome, ['--headless=new','--no-first-run','--disable-background-networking',
  '--disable-extensions','--allow-file-access-from-files','--window-size=900,470',
  `--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],
  {windowsHide:true,stdio:'ignore'});
const delay = ms => new Promise(resolve => setTimeout(resolve,ms));
let socket;

async function main() {
  let port;
  for(let i=0;i<100;i++) {try {port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);if(port)break;}catch{}await delay(100);}
  if(!port)throw Error('Chrome did not start');
  const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const tab=tabs.find(item=>item.type==='page');
  socket=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});});
  let id=0;const pending=new Map();
  socket.addEventListener('message',event=>{const value=JSON.parse(String(event.data));const waiter=pending.get(value.id);if(waiter){pending.delete(value.id);value.error?waiter.reject(Error(value.error.message)):waiter.resolve(value.result);}});
  const call=(method,params={})=>new Promise((resolve,reject)=>{const key=++id;pending.set(key,{resolve,reject});socket.send(JSON.stringify({id:key,method,params}));});
  const evaluate=async expression=>{const response=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(response.exceptionDetails)throw Error(response.exceptionDetails.text);return response.result.value;};
  await call('Runtime.enable');await call('Page.enable');
  await call('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.__flyffSafetyBridge={port:38743,token:'qa'};
    window.__calls=[]; window.__states={'cn-a':false,'intl-b':true}; window.__results={}; window.__intents=[];
    window.pywebview={api:new Proxy({}, {get:(_,name)=>async(...args)=>{
      window.__calls.push({name,args});
      if(name==='load_roles')return {roles:{support:['甲'],combat:['乙'],craft:[]}};
      if(name==='get_run_state')return ${process.env.DIRECT_PROBE==='1'?'':'{ok:true}; // '} {ok:true,running:window.__states[args[0]],elapsed:window.__states[args[0]]?45:0};
      if(name==='load_config')return {priorityRed:true,attackNormal:[]};
      if(name==='run_combat'){window.__states[args[1]]=true;return {ok:true};}
      if(name==='stop_combat'){window.__states[args[0]]=false;return {ok:true};}
      return {ok:true};
    }})};
    window.fetch=async(url,options)=>{
      if(String(url).includes('/dashboard/sessions'))return {ok:true,json:async()=>({ok:true,sessions:[
        {session:'cn-a',role:'甲',realm:'cn',mode:'support',status:'待命',running:window.__states['cn-a'],updatedAt:Date.now()/1000},
        {session:'intl-b',role:'乙',realm:'intl',mode:'combat',status:'运行中',running:window.__states['intl-b'],updatedAt:Date.now()/1000}]})};
      if(String(url).includes('/dashboard/command-result')){const id=new URL(String(url)).searchParams.get('id');return {ok:true,json:async()=>({ok:true,done:!!window.__results[id],result:window.__results[id]})};}
      if(String(url).includes('/dashboard/command')){const body=JSON.parse(options.body);window.__calls.push({name:'queued',args:[body]});window.__states[body.session]=body.running;window.__results[body.id]={success:true,running:body.running,message:'已执行'};return {ok:true,json:async()=>({ok:true,queued:true})};}
      if(String(url).includes('/dashboard/launch-intent')){window.__intents.push(JSON.parse(options.body));return {ok:true,json:async()=>({ok:true})};}
      return {ok:true,json:async()=>({ok:true})};
    };
  `});
  const target=pathToFileURL(path.resolve(__dirname,'..','web','index.html')).href;
  await call('Page.navigate',{url:target});
  await delay(1800);
  const before=await evaluate(`({rows:[...document.querySelectorAll('.jg-session-row')].map(row=>({role:row.querySelector('strong')?.textContent,tags:row.querySelector('.jg-session-tags')?.textContent,button:row.querySelector('.jg-session-toggle')?.title})),open:document.querySelector('.manager-content')?.classList.contains('jg-dashboard-open'),errors:document.body.textContent.includes('原生桥接未启动')})`);
  await evaluate(`document.querySelector('[data-session="cn-a"] .jg-session-toggle').click()`);
  await delay(1100);
  await evaluate(`document.querySelector('[data-session="intl-b"] .jg-session-toggle').click()`);
  await delay(1100);
  await evaluate(`document.querySelector('[data-session="cn-a"] .jg-session-settings').click()`);
  await delay(250);
  await evaluate(`import('./src/infrastructure/window-runtime.js?v=20261127-dashboard2').then(module=>module.launchModeWindows('combat','overseas','intl'))`);
  const intents=await evaluate(`window.__intents`);
  const calls=await evaluate(`window.__calls.filter(call=>['queued','open_console','run_combat','stop_combat'].includes(call.name)).map(call=>({name:call.name,session:call.name==='queued'?call.args[0].session:call.args.at(-1),running:call.name==='queued'?call.args[0].running:null}))`);
  const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});
  const picture=path.resolve(__dirname,'reports','qa','session-dashboard.png');
  fs.mkdirSync(path.dirname(picture),{recursive:true});fs.writeFileSync(picture,Buffer.from(shot.data,'base64'));
  const expectedCalls=process.env.DIRECT_PROBE==='1'
    ? 'run_combat:cn-a:null|stop_combat:intl-b:null|open_console:cn-a:null'
    : 'queued:cn-a:true|queued:intl-b:false|open_console:cn-a:null';
  if(before.rows.length!==2 || !before.open || before.errors ||
     before.rows[0].tags!=='国内服 · 辅助模式' || before.rows[1].tags!=='国际服 · 战斗模式' ||
     calls.map(item=>`${item.name}:${item.session}:${item.running}`).join('|')!==expectedCalls ||
     !intents.some(item=>item.role==='overseas'&&item.realm==='intl'&&item.mode==='combat'))
    throw Error(JSON.stringify({before,calls,intents}));
  console.log(JSON.stringify({ok:true,before,calls,intents,picture},null,2));
  await call('Browser.close').catch(()=>{});
}
main().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>{if(socket)socket.close();if(child.exitCode===null)child.kill();});
