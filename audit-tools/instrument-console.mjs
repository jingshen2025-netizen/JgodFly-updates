const port=Number(process.argv[2]);
const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const tab=tabs.find(t=>t.type==='page');
const ws=new WebSocket(tab.webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
const expression=`(()=>{if(window.__auditRuntime)return 'already-installed';window.__auditRuntime=[];const push=(e)=>{window.__auditRuntime.push({at:Date.now(),...e});if(window.__auditRuntime.length>100)window.__auditRuntime.shift()};document.addEventListener('click',e=>{if(e.target?.closest?.('#ff-runtoggle'))push({event:'BUTTON_CLICK'})},true);const bridge=chrome?.webview;if(bridge?.postMessage){const original=bridge.postMessage.bind(bridge);bridge.postMessage=(data)=>{push({event:'RPC_SEND',method:data?.method??null,id:data?.id??null});return original(data)};bridge.addEventListener('message',e=>{const d=e.data||{};if(d.id!=null||d.type==='run_state')push({event:'RPC_REPLY',id:d.id??null,type:d.type??null,hasError:!!d.error,error:typeof d.error==='string'?d.error.slice(0,160):null,keys:Object.keys(d).filter(k=>!['result','data','args'].includes(k))})})}return 'installed'})()`;
ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression,returnByValue:true}}));
const value=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===1)r(m.result?.result?.value??m.error??null)}));
console.log(JSON.stringify({instrumentation:value}));ws.close();
