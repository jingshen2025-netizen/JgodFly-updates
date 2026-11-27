const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');
const web=path.resolve(__dirname,'..','web');
const profile=path.resolve(__dirname,'..','audit-tools','build-cache','monitor','.qa-manager-dark');
fs.mkdirSync(profile,{recursive:true});
fs.rmSync(path.join(profile,'DevToolsActivePort'),{force:true});
const server=http.createServer((request,response)=>{
  const pathname=new URL(request.url,'http://localhost').pathname;
  const file=path.resolve(web,'.'+pathname);
  if(!file.startsWith(web+path.sep)){response.writeHead(403).end();return;}
  try{
    const data=fs.readFileSync(file);
    const ext=path.extname(file);
    response.setHeader('Content-Type',({'.html':'text/html','.css':'text/css','.js':'text/javascript','.ico':'image/x-icon'})[ext]||'application/octet-stream');
    response.end(data);
  }catch{response.writeHead(404).end();}
});
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let child,socket;
async function main(){
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const url=`http://127.0.0.1:${server.address().port}/index.html`;
  child=spawn('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    ['--headless=new','--no-first-run','--disable-background-networking','--disable-extensions',
     '--window-size=960,720',`--user-data-dir=${profile}`,'--remote-debugging-port=0',url],
    {windowsHide:true,stdio:'ignore'});
  let port;
  for(let i=0;i<100;i++){try{port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);if(port)break;}catch{}await delay(100);}
  assert.ok(port,'Chrome debugging port');
  const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const tab=tabs.find(t=>t.type==='page'&&t.url.includes('/index.html'));
  assert.ok(tab,'manager page');
  socket=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});});
  let id=0;const pending=new Map();
  socket.addEventListener('message',event=>{const msg=JSON.parse(String(event.data));const p=pending.get(msg.id);if(p){pending.delete(msg.id);msg.error?p.reject(new Error(msg.error.message)):p.resolve(msg.result);}});
  const call=(method,params={})=>new Promise((resolve,reject)=>{const key=++id;pending.set(key,{resolve,reject});socket.send(JSON.stringify({id:key,method,params}));});
  await call('Runtime.enable');await call('Page.enable');
  let label;
  for(let i=0;i<40;i++){const result=await call('Runtime.evaluate',{expression:"document.querySelector('.page-head h1')?.textContent||''",returnByValue:true});label=result.result.value;if(label)break;await delay(200);}
  assert.equal(label,'JgodFly');
  const updateButton=(await call('Runtime.evaluate',{
    expression:"({present:!!document.querySelector('.manager-shell .titlebar #jg-update-button'),label:document.querySelector('#jg-update-button')?.textContent||''})",
    returnByValue:true,
  })).result.value;
  assert.equal(updateButton.present,true,'update button should be in the main titlebar');
  await call('Runtime.evaluate',{expression:"window.__flyffSafetyBridge={port:38743,token:'test'};window.fetch=async()=>({ok:true,json:async()=>({ok:true,configured:true,currentVersion:'2.0.5.1',latestVersion:'2.0.5.2',available:true,size:75000000})});document.querySelector('#jg-update-button').click()"});
  await delay(150);
  const updatePanel=(await call('Runtime.evaluate',{
    expression:"({visible:!document.querySelector('#jg-update-popover').hidden,install:!document.querySelector('.jg-update-install').hidden,text:document.querySelector('.jg-update-message').textContent})",
    returnByValue:true,
  })).result.value;
  assert.ok(updatePanel.visible&&updatePanel.install&&updatePanel.text.includes('2.0.5.2'),JSON.stringify(updatePanel));
  await call('Runtime.evaluate',{expression:"document.querySelector('#realmSelect').value='intl';document.querySelector('#realmSelect').dispatchEvent(new Event('change',{bubbles:true}));"});
  await call('Page.reload',{ignoreCache:true});
  let realm;
  for(let i=0;i<40;i++){const result=await call('Runtime.evaluate',{expression:"document.querySelector('#realmSelect')?.value||''",returnByValue:true});realm=result.result.value;if(realm)break;await delay(200);}
  assert.equal(realm,'intl','last selected server should survive reload');
  // The desktop release omits the free coordinate-marker card.
  await call('Runtime.evaluate',{expression:"document.querySelector('.tool-row')?.remove()"});
  await call('Emulation.setDeviceMetricsOverride',{
    width:860,height:400,deviceScaleFactor:1,mobile:false,
  });
  await delay(250);
  const layout=(await call('Runtime.evaluate',{
    expression:"({height:innerHeight,scroll:document.documentElement.scrollHeight,cards:[...document.querySelectorAll('.mode-card')].map(e=>({top:e.getBoundingClientRect().top,bottom:e.getBoundingClientRect().bottom})),footer:document.querySelector('.manager-footer')?.getBoundingClientRect().top})",
    returnByValue:true,
  })).result.value;
  assert.equal(layout.cards.length,3);
  assert.ok(layout.scroll<=layout.height+2,`compact home overflow: ${JSON.stringify(layout)}`);
  const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
  const reportRoot=path.resolve(__dirname,'..','audit-tools','reports','qa');
  fs.mkdirSync(reportRoot,{recursive:true});
  const output=path.join(reportRoot,'dark-home-preview.png');
  fs.writeFileSync(output,Buffer.from(shot.data,'base64'));
  console.log('DARK_HOME_OK '+output);
  await call('Browser.close').catch(()=>{});
}
main().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>{if(socket)socket.close();if(child&&child.exitCode===null)child.kill();server.close();});
