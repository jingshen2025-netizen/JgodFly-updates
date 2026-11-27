(() => {
  'use strict';
  let button, popover, text, installButton;
  let available = false, latest = '', checking = false, installing = false;

  function ensureUi() {
    const controls = document.querySelector('.manager-shell .titlebar .win-ctl');
    if (!controls) return;
    if (!controls.querySelector('#jg-update-button')) {
      button = document.createElement('button');
      button.id = 'jg-update-button';
      button.type = 'button';
      button.textContent = '更新';
      button.title = '检查软件更新';
      controls.prepend(button);
      button.addEventListener('click', onClick);
    } else button = controls.querySelector('#jg-update-button');
    if (!document.querySelector('#jg-update-popover')) {
      popover = document.createElement('div');
      popover.id = 'jg-update-popover';
      popover.hidden = true;
      popover.innerHTML = '<p class="jg-update-message" role="status"></p><button type="button" class="jg-update-install" hidden>立即更新</button>';
      document.body.append(popover);
      text = popover.querySelector('.jg-update-message');
      installButton = popover.querySelector('.jg-update-install');
      installButton.addEventListener('click', startUpdate);
    } else {
      popover = document.querySelector('#jg-update-popover');
      text = popover.querySelector('.jg-update-message');
      installButton = popover.querySelector('.jg-update-install');
    }
    button.classList.toggle('available', available);
    const label = available ? '有更新' : '更新';
    if (button.textContent !== label) button.textContent = label;
  }

  async function bridge() {
    for (let attempt = 0; attempt < 12; attempt++) {
      const current = window.__flyffSafetyBridge;
      if (current?.port && current?.token) return current;
      await new Promise(resolve => {
        const script = document.createElement('script');
        script.src = './safety-bridge-config.js?t=' + Date.now();
        script.onload = script.onerror = () => { script.remove(); resolve(); };
        document.head.append(script);
      });
      if (window.__flyffSafetyBridge?.port && window.__flyffSafetyBridge?.token)
        return window.__flyffSafetyBridge;
      await new Promise(resolve => setTimeout(resolve, 500));
    }
    throw new Error('本地更新服务尚未启动');
  }

  async function request(path, body) {
    const local = await bridge();
    const response = await fetch(`http://127.0.0.1:${local.port}${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: {'X-Flyff-Safety-Token': local.token, 'Content-Type': 'application/json'},
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store'
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || '更新服务未响应');
    return result;
  }

  function show(message, canInstall = false) {
    ensureUi();
    if (!popover) return;
    text.textContent = message;
    installButton.hidden = !canInstall;
    popover.hidden = false;
  }

  async function check(silent = false) {
    if (checking || installing) return;
    checking = true;
    if (!silent) show('正在检查新版本…');
    try {
      const result = await request('/update/check');
      available = result.available;
      latest = result.latestVersion || '';
      ensureUi();
      if (!silent) {
        show(!result.configured ? '尚未配置发布仓库；本地更新功能已就绪。'
          : available ? `发现新版 ${latest}（约 ${Math.ceil(result.size / 1048576)} MB）。\n请先关闭游戏和角色控制台，再安装。`
          : `当前 ${result.currentVersion}，已经是最新版本。`, available);
      }
    } catch (error) {
      if (!silent) show('检查失败：' + error.message);
    } finally { checking = false; }
  }

  async function onClick() {
    ensureUi();
    if (!popover.hidden) { popover.hidden = true; return; }
    await check();
  }

  async function startUpdate() {
    if (!available || installing) return;
    installing = true;
    installButton.disabled = true;
    show('正在准备更新；下载完成后会关闭并重新打开助手…');
    try {
      await request('/update/start', {});
      const poll = setInterval(async () => {
        try {
          const state = await request('/update/status');
          show(state.message || '正在更新…');
          if (state.state === 'error' || state.state === 'complete') {
            clearInterval(poll);
            installing = false;
            installButton.disabled = false;
          }
        } catch { clearInterval(poll); }
      }, 1200);
    } catch (error) {
      installing = false;
      installButton.disabled = false;
      show('无法开始更新：' + error.message, true);
    }
  }

  const observer = new MutationObserver(ensureUi);
  observer.observe(document.documentElement, {childList: true, subtree: true});
  ensureUi();
  setTimeout(() => check(true), 4500);
  setInterval(() => check(true), 30 * 60 * 1000);
})();
