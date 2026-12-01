(() => {
  'use strict';
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  function limit(promise, ms, message = '操作超时') {
    let timer;
    return Promise.race([
      promise,
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(message)), ms); })
    ]).finally(() => clearTimeout(timer));
  }
  const labels = {cn: '国内服', intl: '国际服', support: '辅助模式', combat: '战斗模式', craft: '锻造模式'};
  const state = {sessions: [], running: new Map(), busy: new Set(), open: false, autoOpened: false};
  let bridgeConfig;

  async function bridge() {
    if (bridgeConfig) return bridgeConfig;
    for (let attempt = 0; attempt < 16; attempt++) {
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
      await sleep(350);
    }
    throw new Error('本地总控服务未启动');
  }

  async function request(path, body) {
    for (let attempt = 0; attempt < 2; attempt++) {
      const local = await limit(bridge(), 2500, '本地总控连接超时');
      const response = await limit(fetch(`http://127.0.0.1:${local.port}${path}`, {
        method: body === undefined ? 'GET' : 'POST', cache: 'no-store',
        headers: {'Content-Type': 'application/json', 'X-Flyff-Safety-Token': local.token},
        body: body === undefined ? undefined : JSON.stringify(body)
      }), path === '/dashboard/stop' ? 12000 : 3000, '本地总控请求超时');
      if (response.status === 403 && attempt === 0) {
        bridgeConfig = null;
        window.__flyffSafetyBridge = null;
        continue;
      }
      const result = await limit(response.json(), 2000, '本地总控响应超时');
      if (!response.ok || !result.ok) throw new Error(result.error || '本地总控请求失败');
      return result;
    }
  }

  function native() { return window.pywebview?.api; }
  window.__jgodflyRecordLaunchIntent = async (mode, role, realm) => {
    try {
      await Promise.race([
        request('/dashboard/launch-intent', {mode, role, realm}),
        sleep(1500)
      ]);
    } catch (error) { console.warn('[dashboard] launch intent unavailable', error); }
  };
  function hms(seconds) {
    seconds = Math.max(0, Math.floor(Number(seconds) || 0));
    return [Math.floor(seconds / 3600), Math.floor(seconds % 3600 / 60), seconds % 60]
      .map(number => String(number).padStart(2, '0')).join(':');
  }

  function ensureUi() {
    const content = document.querySelector('.manager-content');
    const right = content?.querySelector('.head-right');
    const realm = content?.querySelector('.realm-row');
    if (!content || !right || !realm) return;
    if (!right.querySelector('#jg-dashboard-toggle')) {
      const button = document.createElement('button');
      button.id = 'jg-dashboard-toggle';
      button.type = 'button';
      button.textContent = '多角色总控';
      button.addEventListener('click', () => { state.open = !state.open; render(); });
      right.prepend(button);
    }
    if (!content.querySelector('#jg-dashboard')) {
      const panel = document.createElement('section');
      panel.id = 'jg-dashboard';
      panel.innerHTML = '<div class="jg-dashboard-head"><strong>多角色总控</strong><span>国内服与国际服的当前会话</span></div><div class="jg-dashboard-list"></div>';
      realm.after(panel);
    }
    content.classList.toggle('jg-dashboard-open', state.open);
    const button = right.querySelector('#jg-dashboard-toggle');
    button.classList.toggle('active', state.open);
    button.textContent = state.open ? '返回首页' : '多角色总控';
  }

  function row(entry) {
    const session = entry.session;
    const data = state.running.get(session) || {};
    const running = Boolean(data.running);
    const item = document.createElement('article');
    item.className = 'jg-session-row';
    item.dataset.session = session;
    const identity = document.createElement('div');
    identity.className = 'jg-session-identity';
    const name = document.createElement('strong');
    name.textContent = entry.role;
    const tags = document.createElement('span');
    tags.className = 'jg-session-tags';
    tags.textContent = `${labels[entry.realm] || entry.realm} · ${labels[entry.mode] || entry.mode}`;
    identity.append(name, tags);
    const timer = document.createElement('span');
    timer.className = 'jg-session-timer';
    timer.textContent = hms(Number(data.elapsed || 0) + (running ? Math.max(0, (Date.now() - Number(data.syncedAt || Date.now())) / 1000) : 0));
    const toggle = document.createElement('button');
    toggle.className = 'jg-session-toggle';
    toggle.type = 'button';
    toggle.dataset.action = 'toggle';
    toggle.title = running ? '停止运行' : '开始运行';
    toggle.setAttribute('aria-label', toggle.title);
    toggle.textContent = running ? '■' : '▶';
    toggle.classList.toggle('running', running);
    toggle.disabled = state.busy.has(session) || data.disconnected;
    const settings = document.createElement('button');
    settings.className = 'jg-session-settings';
    settings.type = 'button';
    settings.dataset.action = 'settings';
    settings.textContent = '设置';
    settings.disabled = state.busy.has(session) || data.disconnected;
    const status = document.createElement('div');
    status.className = 'jg-session-status';
    status.setAttribute('role', 'status');
    status.textContent = data.message || (data.disconnected ? '设置窗口未响应' :
      `${running ? '运行中' : '已停止'} · ${entry.status || '原生后台已连接'}`);
    item.append(identity, timer, toggle, settings, status);
    return item;
  }

  function render() {
    ensureUi();
    const list = document.querySelector('#jg-dashboard .jg-dashboard-list');
    if (!list) return;
    list.replaceChildren();
    if (!state.sessions.length) {
      const empty = document.createElement('p');
      empty.className = 'jg-dashboard-empty';
      empty.textContent = '暂无已打开的角色。从首页启动辅助或战斗角色后会显示在这里。';
      list.append(empty);
    } else {
      for (const entry of state.sessions) list.append(row(entry));
    }
  }

  async function refresh() {
    ensureUi();
    try {
      const result = await request('/dashboard/sessions');
      state.sessions = result.sessions || [];
      if (state.sessions.length && !state.autoOpened) {
        state.open = true;
        state.autoOpened = true;
      }
      for (const entry of state.sessions) {
        const previous = state.running.get(entry.session) || {};
        let actual;
        try {
          actual = await limit(native()?.get_run_state?.(entry.session), 2000);
          if (actual?.ok === false || typeof actual?.running !== 'boolean') actual = null;
        } catch { actual = null; }
        if (actual) {
          entry.running = actual.running;
          entry.elapsed = Number(actual.elapsed) || 0;
          entry.updatedAt = Date.now() / 1000;
          request('/dashboard/register', {
            session:entry.session, role:entry.role, mode:entry.mode, realm:entry.realm,
            status:entry.status || '', running:entry.running, elapsed:entry.elapsed
          }).catch(() => {});
        }
        state.running.set(entry.session, {
          running: Boolean(entry.running),
          elapsed: Number(entry.elapsed) || 0,
          syncedAt: Number(entry.updatedAt || 0) * 1000,
          message: previous.transientMessage || '',
          disconnected: Date.now() / 1000 - Number(entry.updatedAt || 0) > 20
        });
      }
      render();
    } catch (error) {
      const panel = document.querySelector('#jg-dashboard .jg-dashboard-list');
      if (panel && state.open) panel.textContent = error.message;
    }
  }

  async function directSetRunning(session, desired) {
    const api = native();
    if (!api?.get_run_state || !api?.run_combat || !api?.stop_combat) return false;
    try {
      const initial = await limit(api.get_run_state(session), 2500);
      if (initial?.ok === false || typeof initial?.running !== 'boolean') return false;
      if (initial.running === desired) return true;
      let result;
      if (desired) {
        const loaded = await limit(api.load_config(session), 2500);
        const config = loaded?.config || loaded;
        if (!config || typeof config !== 'object' || config.ok === false) return false;
        result = await limit(api.run_combat(config, session), 7000);
      } else result = await limit(api.stop_combat(session), 7000);
      if (result?.ok === false) return false;
      for (let attempt = 0; attempt < 8; attempt++) {
        await sleep(250);
        const current = await limit(api.get_run_state(session), 2000);
        if (current?.ok !== false && current?.running === desired) return true;
      }
    } catch (error) { console.warn('[dashboard] native control fallback', error); }
    return false;
  }

  async function stopViaMonitor(session) {
    try {
      return Boolean((await request('/dashboard/stop', {session})).stopped);
    } catch (error) {
      console.warn('[dashboard] monitor stop unavailable', error);
      return false;
    }
  }

  async function act(entry, action) {
    const session = entry.session;
    const api = native();
    if (!api || state.busy.has(session)) return;
    state.busy.add(session);
    render();
    try {
      if (action === 'settings') {
        let focused = false;
        try { focused = Boolean((await request('/dashboard/focus-console', {session})).focused); }
        catch (error) { console.warn('[dashboard] focus console fallback', error); }
        if (!focused) {
          const result = await limit(api.open_console(session), 5000, '打开设置超时');
          if (result?.ok === false) throw new Error(result.message || '打开设置失败');
          await request('/dashboard/focus-console', {session}).catch(() => {});
        }
      } else {
        const currentlyRunning = Boolean(state.running.get(session)?.running);
        const desired = !currentlyRunning;
        const applied = desired ? await directSetRunning(session, desired)
          : (await stopViaMonitor(session) || await directSetRunning(session, desired));
        if (applied) {
          state.running.set(session, {...state.running.get(session), running:desired,
            transientMessage:desired ? '正在运行' : '已停止运行'});
          request('/dashboard/register', {
            session, role:entry.role, mode:entry.mode, realm:entry.realm,
            status:desired ? '正在运行' : '已停止运行', running:desired, elapsed:0
          }).catch(() => {});
        } else {
          const id = crypto.randomUUID();
          await request('/dashboard/command', {id, session, running:desired});
          let acknowledgement;
          for (let attempt = 0; attempt < 24; attempt++) {
            await sleep(350);
            const result = await request('/dashboard/command-result?id=' + encodeURIComponent(id));
            if (result.done) { acknowledgement = result.result; break; }
          }
          if (!acknowledgement) throw new Error('设置窗口未响应，请打开设置检查');
          if (!acknowledgement.success) throw new Error(acknowledgement.message || '操作未生效');
          state.running.set(session, {...state.running.get(session), running:acknowledgement.running,
            transientMessage:acknowledgement.message});
        }
      }
    } catch (error) {
      state.running.set(session, {...state.running.get(session), transientMessage: error.message});
    } finally {
      state.busy.delete(session);
      render();
      setTimeout(() => {
        const current = state.running.get(session);
        if (current) delete current.transientMessage;
        refresh();
      }, 900);
    }
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('#jg-dashboard [data-action]');
    if (!button) return;
    const entry = state.sessions.find(item => item.session === button.closest('[data-session]')?.dataset.session);
    if (entry) act(entry, button.dataset.action);
  });
  new MutationObserver(() => ensureUi()).observe(document.getElementById('app'), {childList: true});
  ensureUi();
  refresh();
  setInterval(refresh, 3000);
  setInterval(() => {
    for (const entry of state.sessions) {
      const cell = document.querySelector(`#jg-dashboard [data-session="${CSS.escape(entry.session)}"] .jg-session-timer`);
      const data = state.running.get(entry.session);
      if (cell && data) cell.textContent = hms(Number(data.elapsed || 0) +
        (data.running ? Math.max(0, (Date.now() - Number(data.syncedAt || Date.now())) / 1000) : 0));
    }
  }, 1000);
})();
