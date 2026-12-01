const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../web/monster-templates.js'), 'utf8');
const calls = [];
let errorList = [];
const notice = {};
const api = {
  save_monster_shot: async () => { calls.push('capture'); return {ok:true}; },
  run_combat: async () => { calls.push('run'); return {ok:true}; }
};
const context = {
  window: {pywebview:{api}, __flyffSafetyBridge:{port:38743, token:'test'}, addEventListener(){}},
  document: {documentElement:{}, querySelectorAll:()=>[], getElementById:()=>notice},
  MutationObserver: class {observe(){}}, AbortSignal,
  fetch: async (url, options) => {
    const body = JSON.parse(options.body);
    calls.push(body.capture ? 'sync-capture' : 'sync-run');
    return {ok:true, status:200, json:async()=>({ok:true, changed:[], errors:errorList})};
  }
};
vm.runInNewContext(source, context);
(async()=>{
  await api.save_monster_shot();
  assert.deepEqual(calls.splice(0), ['capture','sync-capture']);
  await api.run_combat();
  assert.deepEqual(calls.splice(0), ['sync-run','run']);
  errorList = [{name:'boss',error:'截图不完整'}];
  await assert.rejects(api.run_combat(), /截图不完整/);
  assert.deepEqual(calls.splice(0), ['sync-run']);
  assert.equal((await api.save_monster_shot()).ok, true);
  assert.deepEqual(calls, ['capture','sync-capture']);
  console.log('PASS: capture order, start order, invalid recapture blocks start, original capture result preserved');
})().catch(error=>{console.error(error);process.exitCode=1;});
