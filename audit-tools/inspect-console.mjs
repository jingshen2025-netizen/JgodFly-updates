const port=Number(process.argv[2]);
const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const tab=tabs.find(t=>t.type==='page');
const ws=new WebSocket(tab.webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
const expression=`({title:document.title,buttons:[...document.querySelectorAll('button')].map((b,i)=>({i,id:b.id,cls:b.className,label:b.getAttribute('aria-label'),title:b.title,text:b.textContent.trim().slice(0,30),disabled:b.disabled})).filter(b=>b.text==='▶'||b.text==='▶️'||b.text==='►'||b.title||b.label||b.cls.includes('start')||b.cls.includes('play')),apiMethods:Object.keys(window.pywebview?.api||{})})`;
ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression,returnByValue:true}}));
const value=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===1)r(m.result?.result?.value??m.error??null)}));
console.log(JSON.stringify(value));ws.close();
