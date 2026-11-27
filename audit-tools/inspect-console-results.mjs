const port=Number(process.argv[2]);
const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const tab=tabs.find(t=>t.type==='page');
const ws=new WebSocket(tab.webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
const expression=`({events:window.__auditRuntime||[],results:window.__auditRunResult||[],button:{disabled:document.querySelector('#ff-runtoggle')?.disabled,title:document.querySelector('#ff-runtoggle')?.title,aria:document.querySelector('#ff-runtoggle')?.getAttribute('aria-label')},bodyText:document.body.innerText.slice(0,200)})`;
ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression,returnByValue:true}}));
const value=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===1)r(m.result?.result?.value??m.error??null)}));
console.log(JSON.stringify(value));ws.close();
