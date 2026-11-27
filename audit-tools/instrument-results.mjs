const port=Number(process.argv[2]);
const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();const tab=tabs.find(t=>t.type==='page');
const ws=new WebSocket(tab.webSocketDebuggerUrl);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
const expression=`(()=>{window.__auditRunResult=[];chrome.webview.addEventListener('message',e=>{const d=e.data||{};if(d.id!=null){const v=d.result;window.__auditRunResult.push({id:d.id,ok:v?.ok??null,keys:v&&typeof v==='object'?Object.keys(v):[],message:typeof v?.message==='string'?v.message.slice(0,100):null,error:typeof d.error==='string'?d.error.slice(0,100):null})}});return 'ready'})()`;
ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression,returnByValue:true}}));const v=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===1)r(m.result?.result?.value??m.error)}));console.log(v);ws.close();
