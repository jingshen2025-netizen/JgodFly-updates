const port = Number(process.argv[2]);
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const target = targets.find(t => t.type === 'page' && t.url.startsWith('https://ffcli.ruiwoo.cn'));
if (!target) throw new Error('Game page not found');
const blocked = [
  'api-receiver.detailroi.com',
  'rule.detailroi.com',
  'h5data.3edc.cn',
  's4.cnzz.com',
  'z3.cnzz.com',
  'c.cnzz.com',
  'jic.talkingdata.com',
];
const ws = new WebSocket(target.webSocketDebuggerUrl);
let sequence = 1;
const pending = new Map();
function command(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = sequence++;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
ws.addEventListener('message', event => {
  let msg;
  try { msg = JSON.parse(String(event.data)); } catch { return; }
  if (msg.id && pending.has(msg.id)) {
    const task = pending.get(msg.id);
    pending.delete(msg.id);
    msg.error ? task.reject(new Error(msg.error.message)) : task.resolve(msg.result);
  }
  if (msg.method === 'Network.loadingFailed' && msg.params?.blockedReason) {
    console.log(JSON.stringify({ event: 'BLOCKED', reason: msg.params.blockedReason }));
  }
});
await new Promise((resolve, reject) => {
  ws.addEventListener('open', resolve, { once: true });
  ws.addEventListener('error', reject, { once: true });
});
await command('Network.enable');
await command('Network.setBlockedURLs', { urls: blocked.flatMap(host => [`https://${host}/*`, `http://${host}/*`]) });
console.log(JSON.stringify({ event: 'BLOCK_READY', blocked }));
process.on('SIGINT', () => {
  command('Network.setBlockedURLs', { urls: [] }).finally(() => ws.close());
});
