const port=Number(process.argv[2]);
const pages=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const page=pages.find(x=>x.type==='page'&&x.url.startsWith('https://ffcli.ruiwoo.cn'));
const ws=new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression:'fetch("https://api-receiver.detailroi.com/__privacy_block_test__",{method:"HEAD",mode:"no-cors"}).then(()=>"request-resolved",e=>"request-failed")',awaitPromise:true,returnByValue:true}}));
const result=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===1)r(m.result?.result?.value??m.error?.message??'unknown')}));
console.log(JSON.stringify({event:'BLOCK_PROBE',result}));
ws.close();
