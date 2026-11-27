import { createHash } from 'node:crypto';
import { appendFileSync } from 'node:fs';

const port = Number(process.argv[2]);
const output = process.argv[3];
const base = `http://127.0.0.1:${port}`;
const sockets = new Map();
const pending = new Map();
let nextId = 1;
let ready = false;

function safeUrl(raw) {
  try {
    const u = new URL(raw);
    if (u.protocol !== 'http:' && u.protocol !== 'https:' && u.protocol !== 'ws:' && u.protocol !== 'wss:') return null;
    const pathHash = createHash('sha256').update(u.pathname).digest('hex').slice(0, 12);
    const hints = u.pathname.split('/').filter(Boolean).filter(s => /^(api|public|auth|login|session|account|user|profile|game|graphql|token|play|callback|verify|cards|machine-bind|query|unbind)$/i.test(s)).slice(0, 5);
    return { origin: u.origin, pathHash, routeHints: hints, hasQuery: !!u.search };
  } catch { return null; }
}
function bodyInfo(data) {
  if (typeof data !== 'string') return { fields: [], sensitiveField: false, format: 'unknown' };
  const sensitive = /(?:password|passwd|pwd|second.?password|pin|secret|otp|2fa|two.?factor|credential)/i.test(data);
  try {
    const obj = JSON.parse(data);
    const keys = new Set();
    function visit(v, depth = 0) {
      if (depth > 5 || v == null || typeof v !== 'object') return;
      for (const [k, child] of Object.entries(v)) { keys.add(k); visit(child, depth + 1); }
    }
    visit(obj);
    return { fields: [...keys].slice(0, 40), sensitiveField: sensitive, format: 'json' };
  } catch {}
  if (data.includes('=') && !data.includes('\r\n')) {
    try { return { fields: [...new Set([...new URLSearchParams(data).keys()])].slice(0, 40), sensitiveField: sensitive, format: 'form' }; } catch {}
  }
  const fields = [...data.matchAll(/name="([A-Za-z0-9_\-]{1,50})"/g)].map(m => m[1]);
  if (fields.length) return { fields: [...new Set(fields)].slice(0, 40), sensitiveField: sensitive, format: 'multipart' };
  return { fields: [], sensitiveField: sensitive, format: 'opaque' };
}
function emit(record) {
  const line = JSON.stringify({ at: new Date().toISOString(), ...record });
  appendFileSync(output, line + '\n', 'utf8');
  console.log(line);
}
async function refreshTargets() {
  let targets;
  try {
    const response = await fetch(`${base}/json/list`, { signal: AbortSignal.timeout(1500) });
    targets = await response.json();
  } catch { return; }
  if (!ready) { ready = true; emit({ event: 'DEBUG_PORT_READY', port }); }
  for (const t of targets) {
    if (!t.webSocketDebuggerUrl || sockets.has(t.id)) continue;
    let ws;
    try { ws = new WebSocket(t.webSocketDebuggerUrl); } catch { continue; }
    sockets.set(t.id, ws);
    const target = safeUrl(t.url);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: nextId++, method: 'Network.enable', params: {} }));
      emit({ event: 'TARGET_ATTACHED', targetType: t.type, targetOrigin: target?.origin ?? null });
    });
    ws.addEventListener('message', event => {
      let msg;
      try { msg = JSON.parse(String(event.data)); } catch { return; }
      if (msg.id && pending.has(msg.id)) {
        const meta = pending.get(msg.id); pending.delete(msg.id);
        const info = bodyInfo(msg.result?.postData);
        emit({ event: 'BODY_FIELDS', ...meta, ...info });
        return;
      }
      if (msg.method === 'Network.requestWillBeSent') {
        const r = msg.params?.request;
        const dest = safeUrl(r?.url);
        if (!dest || dest.origin === 'https://ff-ui.local') return;
        const method = r.method || 'GET';
        const type = msg.params?.type || 'Other';
        if (method === 'GET' && !['Document', 'Fetch', 'XHR', 'WebSocket', 'EventSource'].includes(type) && !dest.hasQuery) return;
        const meta = { targetOrigin: target?.origin ?? null, destination: dest, method, type, hasBody: !!r.hasPostData };
        emit({ event: 'REQUEST', ...meta });
        if (r.hasPostData) {
          if (typeof r.postData === 'string') emit({ event: 'BODY_FIELDS', ...meta, ...bodyInfo(r.postData) });
          else {
            const id = nextId++;
            pending.set(id, meta);
            ws.send(JSON.stringify({ id, method: 'Network.getRequestPostData', params: { requestId: msg.params.requestId } }));
          }
        }
      } else if (msg.method === 'Network.webSocketCreated') {
        const dest = safeUrl(msg.params?.url);
        if (dest) emit({ event: 'WEBSOCKET', targetOrigin: target?.origin ?? null, destination: dest });
      }
    });
    ws.addEventListener('close', () => sockets.delete(t.id));
    ws.addEventListener('error', () => {});
  }
}
setInterval(refreshTargets, 800);
refreshTargets();
process.stdin.setEncoding('utf8');
process.stdin.on('data', data => { if (data.trim().toLowerCase() === 'q') { emit({ event: 'MONITOR_STOPPED' }); process.exit(0); } });
console.log('WAITING_FOR_DEBUG_PORT');
