const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'web', 'overlay.js'), 'utf8');
const marker = '/* JgodFly support safety-line visibility */';
assert.equal(source.split(marker).length, 2);
// Keep the hook on the first line for native loaders that read one line.
const nativeLine = source.split(/\r?\n/, 1)[0];
assert.ok(nativeLine.includes(marker), 'visibility hook must be on the native-loaded line');
const hook = marker + nativeLine.split(marker)[1];
const hp = {style: {left: '704px'}};
const red = {style: {left: '390px'}};
const root = {
  children: [hp, red],
  style: {setProperty(name, value) { this[name] = value; }},
};
let wanted = false;
let tick;
let requestedUrl;
const context = {
  window: {__FF_MODE__: 'support', __FF_SESSION__: 'qa-session', __FF_ROLE__: 'qa-role'},
  document: {
    body: {classList: {contains: () => false}},
    getElementById: id => id === 'ff-party-window-marker-overlay' ? root : null,
  },
  fetch: async url => { requestedUrl = url; return {ok: true, json: async () => ({visible: wanted})}; },
  setInterval: callback => { tick = callback; },
  encodeURIComponent,
};
vm.runInNewContext(hook, context);
const settle = () => new Promise(resolve => setTimeout(resolve, 0));
(async () => {
  await settle();
  assert.equal(root.style.visibility, 'hidden');
  assert.ok(requestedUrl.includes('session=qa-session&role=qa-role'));
  assert.ok(requestedUrl.includes('applied='));
  assert.equal(hp.style.left, '704px');
  assert.equal(red.style.left, '390px');
  wanted = true;
  await tick();
  assert.equal(root.style.visibility, 'visible');
  assert.ok(requestedUrl.includes('applied=hidden'));
  assert.equal(hp.style.left, '704px');
  assert.equal(red.style.left, '390px');
  console.log('SAFETY_LINE_VISUAL_ONLY_OK');
})().catch(error => { console.error(error); process.exitCode = 1; });
