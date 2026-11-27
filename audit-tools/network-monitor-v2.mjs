import { createHash, createHmac, randomBytes } from 'node:crypto';
import { appendFileSync } from 'node:fs';

const port = Number(process.argv[2]);
const output = process.argv[3];
const base = `http://127.0.0.1:${port}`;
const sockets = new Map();
const pending = new Map();
const wsDestinations = new Map();
const identifiers = new Map();
const identifierKey = randomBytes(32);
const seenIdentifierFields = new Set();
let nextId = 1;
let ready = false;
let loggedFrames = 0;

const sensitiveName = /(?:password|passwd|pwd|second.?password|pin|secret|otp|2fa|two.?factor|credential)/i;
const identifierNames = new Set(['account', 'accountid', 'accountuid', 'user', 'username', 'userid', 'role', 'roleid', 'character', 'characterid', 'player', 'playerid', 'uid', 'distinctid', 'visitorid']);
const routeHint = /^(api|public|auth|login|session|account|user|profile|game|graphql|token|play|callback|verify|cards|machine-bind|query|unbind)$/i;

function safeUrl(raw) {
  try {
    const u = new URL(raw);
    if (!['http:', 'https:', 'ws:', 'wss:'].includes(u.protocol)) return null;
    return {
      origin: u.origin,
      pathHash: createHash('sha256').update(u.pathname).digest('hex').slice(0, 12),
      routeHints: u.pathname.split('/').filter(s => routeHint.test(s)).slice(0, 6),
      queryKeys: [...new Set(u.searchParams.keys())].slice(0, 40),
      hasQuery: !!u.search,
    };
  } catch { return null; }
}
function emit(record) {
  const line = JSON.stringify({ at: new Date().toISOString(), ...record });
  appendFileSync(output, line + '\n', 'utf8');
  console.log(line);
}
function maybeIdentifier(origin, key, value) {
  if (!origin || !identifierNames.has(key.replace(/[^a-z0-9]/gi, '').toLowerCase())) return;
  const valueType = value === null ? 'null' : typeof value;
  const present = (valueType === 'string' && value.length > 0) || (valueType === 'number' && Number.isFinite(value));
  const seenKey = `${origin}|${key}`;
  if (!seenIdentifierFields.has(seenKey)) {
    seenIdentifierFields.add(seenKey);
    emit({ event: 'IDENTIFIER_FIELD', origin, field: key, valueType, present });
  }
  if (!present || !['string', 'number'].includes(valueType)) return;
  const plain = String(value);
  if (plain.length < 4 || plain.length > 128) return;
  const digest = createHmac('sha256', identifierKey).update(plain).digest('hex');
  const prior = identifiers.get(digest) || [];
  if (!prior.some(p => p.origin === origin) && prior.length) {
    for (const p of prior) {
      if (p.origin !== origin) emit({ event: 'CROSS_ORIGIN_IDENTIFIER_MATCH', originA: p.origin, fieldA: p.key, originB: origin, fieldB: key });
    }
  }
  prior.push({ origin, key });
  identifiers.set(digest, prior);
}
function bodyInfo(data, origin) {
  if (typeof data !== 'string') return { fields: [], sensitiveFieldNames: [], bytes: 0, format: 'unknown' };
  const bytes = Buffer.byteLength(data);
  try {
    const obj = JSON.parse(data);
    const fields = new Set();
    function visit(v, depth = 0) {
      if (depth > 7 || v == null || typeof v !== 'object') return;
      for (const [key, value] of Object.entries(v)) {
        if (!/^\d+$/.test(key)) fields.add(key);
        maybeIdentifier(origin, key, value);
        visit(value, depth + 1);
      }
    }
    visit(obj);
    const names = [...fields].slice(0, 80);
    return { fields: names, sensitiveFieldNames: names.filter(n => sensitiveName.test(n)), bytes, format: 'json' };
  } catch {}
  if (data.includes('=') && !data.includes('\r\n')) {
    try {
      const params = new URLSearchParams(data);
      const names = [...new Set(params.keys())].slice(0, 80);
      for (const [key, value] of params) maybeIdentifier(origin, key, value);
      return { fields: names, sensitiveFieldNames: names.filter(n => sensitiveName.test(n)), bytes, format: 'form' };
    } catch {}
  }
  const names = [...new Set([...data.matchAll(/name="([A-Za-z0-9_\-]{1,50})"/g)].map(m => m[1]))].slice(0, 80);
  if (names.length) return { fields: names, sensitiveFieldNames: names.filter(n => sensitiveName.test(n)), bytes, format: 'multipart' };
  return { fields: [], sensitiveFieldNames: [], bytes, format: 'opaque' };
}
function watchQuery(raw, origin) {
  try {
    const u = new URL(raw);
    for (const [key, value] of u.searchParams) maybeIdentifier(origin, key, value);
  } catch {}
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
        emit({ event: 'BODY_FIELDS', ...meta, ...bodyInfo(msg.result?.postData, meta.destination?.origin) });
        return;
      }
      if (msg.method === 'Network.requestWillBeSent') {
        const req = msg.params?.request;
        const dest = safeUrl(req?.url);
        if (!dest || dest.origin === 'https://ff-ui.local') return;
        watchQuery(req.url, dest.origin);
        const method = req.method || 'GET';
        const type = msg.params?.type || 'Other';
        if (method === 'GET' && type === 'Fetch' && dest.origin === target?.origin && dest.queryKeys.length && dest.queryKeys.every(k => /^[0-9A-F]{6,12}$/i.test(k))) return;
        if (method === 'GET' && !['Document', 'Fetch', 'XHR', 'WebSocket', 'EventSource'].includes(type) && !dest.hasQuery) return;
        const meta = { targetOrigin: target?.origin ?? null, destination: dest, method, type, hasBody: !!req.hasPostData };
        emit({ event: 'REQUEST', ...meta });
        if (req.hasPostData) {
          if (typeof req.postData === 'string') emit({ event: 'BODY_FIELDS', ...meta, ...bodyInfo(req.postData, dest.origin) });
          else {
            const id = nextId++;
            pending.set(id, meta);
            ws.send(JSON.stringify({ id, method: 'Network.getRequestPostData', params: { requestId: msg.params.requestId } }));
          }
        }
      } else if (msg.method === 'Network.webSocketCreated') {
        const dest = safeUrl(msg.params?.url);
        if (!dest) return;
        watchQuery(msg.params.url, dest.origin);
        wsDestinations.set(msg.params.requestId, dest);
        emit({ event: 'WEBSOCKET', targetOrigin: target?.origin ?? null, destination: dest });
      } else if (msg.method === 'Network.webSocketFrameSent') {
        const dest = wsDestinations.get(msg.params?.requestId) ?? { origin: 'existing-websocket', pathHash: null, routeHints: [], queryKeys: [], hasQuery: false };
        const frame = msg.params?.response;
        if (!frame) return;
        const textFrame = frame.opcode === 1;
        const info = textFrame ? bodyInfo(frame.payloadData, dest.origin) : { fields: [], sensitiveFieldNames: [], bytes: Math.floor((frame.payloadData?.length || 0) * 0.75), format: 'binary' };
        if (loggedFrames++ < 3000 || info.sensitiveFieldNames.length || info.bytes > 50000)
          emit({ event: 'WEBSOCKET_SENT', targetOrigin: target?.origin ?? null, destination: dest, ...info });
      }
    });
    ws.addEventListener('close', () => sockets.delete(t.id));
    ws.addEventListener('error', () => {});
  }
}
setInterval(refreshTargets, 800);
refreshTargets();
console.log('WAITING_FOR_DEBUG_PORT');
