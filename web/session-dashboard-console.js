(() => {
  'use strict';
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  let firstRegistration = true;
  let bridgeConfig;
  let commandBusy = false;

  async function bridge() {
    if (bridgeConfig) return bridgeConfig;
    for (let attempt = 0; attempt < 20; attempt++) {
      if (window.__flyffSafetyBridge?.port && window.__flyffSafetyBridge?.token) {
        bridgeConfig = window.__flyffSafetyBridge;
        return bridgeConfig;
      }
      await new Promise(resolve => {
        const script = document.createElement('script');
        script.src = './safety-bridge-config.js?t=' + Date.now();
        script.onload = script.onerror = () => { script.remove(); resolve(); };
        document.head.append(script);
      });
      await wait(300);
    }
    throw new Error('dashboard bridge unavailable');
  }

  async function register() {
    const session = String(window.__FF_SESSION__ || '');
    const role = String(window.__FF_ROLE__ || document.querySelector('#ff-role')?.textContent || '');
    const mode = String(window.__FF_MODE__ || '');
    const queryRealm = new URLSearchParams(window.location.search).get('realm');
    const realm = String(window.__FF_REALM__ || queryRealm ||
      (session.startsWith('intl_') ? 'intl' : 'cn'));
    if (!session || !role || !['support', 'combat', 'craft'].includes(mode)) return;
    const status = (document.querySelector('#ff-native-status')?.textContent || '').trim().slice(0, 160);
    let runState;
    try { runState = await window.pywebview?.api?.get_run_state?.(session); }
    catch { runState = null; }
    const local = await bridge();
    const response = await fetch(`http://127.0.0.1:${local.port}/dashboard/register`, {
      method: 'POST', cache: 'no-store',
      headers: {'Content-Type': 'application/json', 'X-Flyff-Safety-Token': local.token},
      body: JSON.stringify({session, role, mode, realm, status,
        running: Boolean(runState?.running), elapsed: Number(runState?.elapsed) || 0})
    });
    if (!response.ok) throw new Error('dashboard registration failed');
    const result = await response.json();
    if (firstRegistration) {
      firstRegistration = false;
      // Keep the console process alive for its existing capture and safety logic.
      // A fresh launch opens the compact dashboard; Settings restores this window.
      if (result.new && window.pywebview?.api?.minimize_window) {
        await wait(1000);
        await window.pywebview.api.minimize_window();
      }
    }
  }

  async function commands() {
    if (commandBusy || !window.__FF_SESSION__) return;
    commandBusy = true;
    try {
      const session = String(window.__FF_SESSION__);
      const local = await bridge();
      const headers = {'Content-Type': 'application/json', 'X-Flyff-Safety-Token': local.token};
      const response = await fetch(`http://127.0.0.1:${local.port}/dashboard/commands?session=${encodeURIComponent(session)}`,
        {headers, cache:'no-store'});
      if (!response.ok) return;
      const result = await response.json();
      for (const command of result.commands || []) {
        let success = false, message = '', running = false;
        try {
          let current = await window.pywebview.api.get_run_state(session);
          running = Boolean(current?.running);
          if (running !== command.running) {
            const button = document.querySelector('#ff-runtoggle');
            if (!button) throw new Error('设置窗口尚未就绪');
            button.click();
            for (let attempt = 0; attempt < 15; attempt++) {
              await wait(300);
              current = await window.pywebview.api.get_run_state(session);
              running = Boolean(current?.running);
              if (running === command.running) break;
            }
          }
          success = running === command.running;
          message = success ? (running ? '正在运行' : '已停止运行') : '操作未生效，请打开设置检查';
        } catch (error) { message = String(error.message || error).slice(0,160); }
        await fetch(`http://127.0.0.1:${local.port}/dashboard/ack`, {
          method:'POST', headers, body:JSON.stringify({id:command.id,session,success,message,running})
        });
      }
    } catch (error) { console.warn('[dashboard] command poll failed', error); }
    finally { commandBusy = false; }
  }

  function addCollapseButton() {
    const head = document.querySelector('#ff-head');
    if (!head || head.querySelector('#jg-collapse-settings')) return;
    const button = document.createElement('button');
    button.id = 'jg-collapse-settings';
    button.type = 'button';
    button.title = '收起设置，继续在首页总控运行';
    button.textContent = '收起设置';
    button.addEventListener('click', async event => {
      event.stopPropagation();
      try { await window.pywebview?.api?.minimize_window?.(); }
      catch (error) { console.warn('[dashboard] minimize failed', error); }
    });
    head.querySelector('#ff-close')?.before(button);
  }

  async function tick() {
    addCollapseButton();
    try { await register(); }
    catch (error) { console.warn('[dashboard] registration pending', error); }
  }
  let attempts = 0;
  const ready = setInterval(() => {
    if (window.__FF_SESSION__ && document.querySelector('#ff-head')) {
      clearInterval(ready);
      tick();
      setInterval(tick, 5000);
      setInterval(commands, 800);
    } else if (++attempts > 240) clearInterval(ready);
  }, 250);
})();
