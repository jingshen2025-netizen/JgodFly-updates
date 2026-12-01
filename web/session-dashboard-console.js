(() => {
  'use strict';
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  function limit(promise, ms) {
    let timer;
    return Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('dashboard request timed out')), ms);
    })]).finally(() => clearTimeout(timer));
  }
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

  async function request(path, body) {
    for (let attempt = 0; attempt < 2; attempt++) {
      const local = await limit(bridge(), 2500);
      const response = await limit(fetch(`http://127.0.0.1:${local.port}${path}`, {
        method: body === undefined ? 'GET' : 'POST', cache: 'no-store',
        headers: {'Content-Type': 'application/json', 'X-Flyff-Safety-Token': local.token},
        body: body === undefined ? undefined : JSON.stringify(body)
      }), 3000);
      if (response.status === 403 && attempt === 0) {
        bridgeConfig = null;
        window.__flyffSafetyBridge = null;
        continue;
      }
      if (!response.ok) throw new Error('dashboard request failed');
      return limit(response.json(), 2000);
    }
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
    try { runState = await limit(window.pywebview?.api?.get_run_state?.(session), 2000); }
    catch { runState = null; }
    const result = await request('/dashboard/register', {session, role, mode, realm, status,
      running: typeof runState?.running === 'boolean' ? runState.running : undefined,
      elapsed: typeof runState?.running === 'boolean' ? Number(runState.elapsed) || 0 : undefined});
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
      const result = await request(`/dashboard/commands?session=${encodeURIComponent(session)}`);
      for (const command of result.commands || []) {
        let success = false, message = '', running = false;
        try {
          let current = await limit(window.pywebview.api.get_run_state(session), 2500);
          running = Boolean(current?.running);
          if (running !== command.running) {
            const button = document.querySelector('#ff-runtoggle');
            if (!button) throw new Error('设置窗口尚未就绪');
            button.click();
            for (let attempt = 0; attempt < 15; attempt++) {
              await wait(300);
              current = await limit(window.pywebview.api.get_run_state(session), 2500);
              running = Boolean(current?.running);
              if (running === command.running) break;
            }
          }
          success = running === command.running;
          message = success ? (running ? '正在运行' : '已停止运行') : '操作未生效，请打开设置检查';
        } catch (error) { message = String(error.message || error).slice(0,160); }
        await request('/dashboard/ack', {id:command.id,session,success,message,running});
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
