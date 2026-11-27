const port=Number(process.argv[2]);
const pages=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const page=pages.find(x=>x.type==='page'&&x.url.startsWith('https://ffcli.ruiwoo.cn'));
const ws=new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
let n=1;
for(const [method,params] of [['Network.enable',{}],['Network.setBlockedURLs',{urls:[]}]]) {
  const id=n++; ws.send(JSON.stringify({id,method,params}));
  const result=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===id)r(m)}));
  if(result.error) throw new Error(result.error.message);
}
console.log('BLOCK_RULES_CLEARED');
ws.close();
