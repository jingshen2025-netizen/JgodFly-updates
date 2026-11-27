const port=Number(process.argv[2]);
const tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const tab=tabs.find(t=>t.type==='page');
const ws=new WebSocket(tab.webSocketDebuggerUrl);
await new Promise(r=>ws.addEventListener('open',r,{once:true}));
const expression=`(async()=>{const events=[];const handler=e=>{const d=e.data||{};if(d.id!=null){const v=d.result;events.push({id:d.id,type:d.type,resultType:typeof v,resultKeys:v&&typeof v==='object'?Object.keys(v):[],ok:v?.ok??null,status:v?.status??null,reason:typeof v?.reason==='string'?v.reason.slice(0,100):null,message:typeof v?.message==='string'?v.message.slice(0,100):null,error:typeof d.error==='string'?d.error.slice(0,100):null,scalar:typeof v==='string'||typeof v==='boolean'||typeof v==='number'?v:null})}};chrome.webview.addEventListener('message',handler);document.querySelector('#ff-runtoggle').click();await new Promise(r=>setTimeout(r,1200));chrome.webview.removeEventListener('message',handler);return{events,button:{title:document.querySelector('#ff-runtoggle').title,aria:document.querySelector('#ff-runtoggle').getAttribute('aria-label')},timer:document.body.innerText.match(/\\d\\d:\\d\\d:\\d\\d/)?.[0]??null}})()`;
ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression,awaitPromise:true,returnByValue:true}}));
const value=await new Promise(r=>ws.addEventListener('message',e=>{const m=JSON.parse(String(e.data));if(m.id===1)r(m.result?.result?.value??m.error??null)}));
console.log(JSON.stringify(value));ws.close();
