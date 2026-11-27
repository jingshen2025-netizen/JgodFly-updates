const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
const root=__dirname;
const reportRoot=path.resolve(root,'..','audit-tools','reports','qa');
fs.mkdirSync(reportRoot,{recursive:true});
const profile=fs.mkdtempSync(path.join(root,'.qa-browser-'));
const browser='C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const child=spawn(browser,['--headless=new','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--disable-extensions','--window-size=1100,1200',`--user-data-dir=${profile}`,'--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',pathToFileURL(path.join(root,'index.html')).href],{windowsHide:true,stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let socket;
async function main(){
  let port;
  for(let i=0;i<100;i++){try{port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);if(port)break;}catch{}await delay(100);}
  if(!port)throw new Error('Headless browser did not start');
  let page;
  for(let i=0;i<50;i++){const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();page=tabs.find(t=>t.type==='page'&&t.url.startsWith('file:'));if(page)break;await delay(100);}
  if(!page)throw new Error('Test page missing');
  socket=new WebSocket(page.webSocketDebuggerUrl);await new Promise((r,j)=>{socket.addEventListener('open',r,{once:true});socket.addEventListener('error',j,{once:true});});
  let sequence=0;const pending=new Map();const failures=[];
  socket.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.method==='Runtime.exceptionThrown')failures.push(m.params.exceptionDetails.text);if(m.id&&pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id);clearTimeout(p.timer);m.error?p.reject(new Error(m.error.message)):p.resolve(m.result);}});
  function command(method,params={}){return new Promise((resolve,reject)=>{const id=++sequence;const timer=setTimeout(()=>{pending.delete(id);reject(new Error('CDP timeout: '+method));},10000);pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params}));});}
  async function evaluate(expression){const r=await command('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.text);return r.result.value;}
  await command('Runtime.enable');await command('Page.enable');
  let ready=false;for(let i=0;i<50;i++){ready=await evaluate("document.getElementById('template-status').textContent.includes('白图占位样本')");if(ready)break;await delay(100);}assert.ok(ready,'placeholder rendered');
  const positive=await evaluate("document.getElementById('positive-demo').click();document.getElementById('detect').click();document.getElementById('result').textContent");assert.ok(positive.startsWith('匹配到模板'),positive);
  await evaluate("document.getElementById('simulate').click()");const events=await evaluate("document.getElementById('events').textContent");assert.ok(events.includes('match-confirmed')&&events.includes('match-persistent'));
  await evaluate("document.getElementById('events').scrollIntoView({block:'end'})");
  const preview=await command('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync(path.join(reportRoot,'qa-preview.png'),Buffer.from(preview.data,'base64'));
  const negative=await evaluate("document.getElementById('negative-demo').click();document.getElementById('detect').click();document.getElementById('result').textContent");assert.ok(negative.startsWith('未匹配'),negative);
  const documentNode=await command('DOM.getDocument');
  for(const selector of ['#template-file','#frame-file']){
    const input=await command('DOM.querySelector',{nodeId:documentNode.root.nodeId,selector});
    await command('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[path.join(root,'templates','placeholder-white.png')]});
    await delay(150);
  }
  const imported=await evaluate("document.getElementById('detect').click();({template:document.getElementById('template-status').textContent,result:document.getElementById('result').textContent})");
  assert.ok(imported.template.includes('placeholder-white.png'));assert.ok(imported.result.startsWith('匹配到模板'));
  const invalidated=await evaluate("document.getElementById('threshold').value='0.97';document.getElementById('threshold').dispatchEvent(new Event('input'));document.getElementById('simulate').disabled");assert.equal(invalidated,true);
  assert.deepEqual(failures,[]);
  const report={placeholderRendered:true,positive,negative,fileImportVerified:true,settingsInvalidateOldResult:true,persistenceEvents:events.split('\n').map(JSON.parse),runtimeErrors:failures,usesHeadlessBrowser:true};
  fs.writeFileSync(path.join(reportRoot,'qa-browser-result.json'),JSON.stringify(report,null,2));
  console.log('BROWSER_TEST_OK: placeholder, positive/negative detection, persistence events, no runtime exception');
  await command('Browser.close').catch(()=>{});
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{
  if(socket)socket.close();
  if(child.exitCode===null){child.kill();await delay(1000);}
  const resolved=path.resolve(profile),parent=path.resolve(root)+path.sep;
  if(resolved.startsWith(parent)&&path.basename(resolved).startsWith('.qa-browser-')){
    try{fs.rmSync(resolved,{recursive:true,force:true,maxRetries:5,retryDelay:200});}catch{console.log('QA profile retained for cleanup:',resolved);}
  }
});
