(() => {
  'use strict';
  let panel, toggle, roleSelect, saveButton, applyButton, status;
  let linePanel, lineToggle, lineStatus, lineBusy = false;
  let timerPanel, timerToggle, timerHours, timerStatus, timerBanner;
  let timerBusy = false, timerLoading = false;
  let busy = false;
  let applyPendingUntil = 0;

  function message(value) { if (status) status.textContent = value; }

  function visualSession() {
    const value = window.__FF_SESSION__ || window.__FF_ROLE__;
    return value == null ? '' : String(value).trim();
  }

  function visualRole() {
    return String(window.__FF_ROLE__ || '').trim();
  }

  function isCnRealm() {
    const session = String(window.__FF_SESSION__ || '');
    return String(window.__FF_REALM__ || new URLSearchParams(location.search).get('realm') ||
      (session.startsWith('intl_') ? 'intl' : 'cn')) === 'cn';
  }

  function timerRole() {
    return String(document.querySelector('#ff-role')?.textContent || window.__FF_ROLE__ || '').trim();
  }

  function formatTime(seconds) {
    const value = Math.max(0, Math.floor(seconds));
    return [Math.floor(value / 3600), Math.floor(value % 3600 / 60), value % 60]
      .map(part => String(part).padStart(2, '0')).join(':');
  }

  function showTimer(state) {
    if (!timerBanner) return;
    timerBanner.hidden = !state.enabled;
    timerBanner.textContent = state.remainingSeconds > 0
      ? `定时关闭倒计时 ${formatTime(state.remainingSeconds)}`
      : '定时关闭时间已到，等待关闭游戏';
  }

  function ensureTimerBanner() {
    const head = document.querySelector('#ff-head');
    if (!head || !timerPanel?.isConnected) return;
    const existing = document.querySelector('#ff-drawer .auto-close-banner');
    if (existing) { timerBanner = existing; return; }
    timerBanner = document.createElement('div');
    timerBanner.className = 'auto-close-banner';
    timerBanner.hidden = true;
    timerBanner.setAttribute('role', 'timer');
    timerBanner.setAttribute('aria-label', '定时自动关闭剩余时间');
    head.after(timerBanner);
  }

  function ensureTimerPanel() {
    const container = document.querySelector('#ff-body');
    const mode = window.__FF_MODE__;
    const enabledMode = mode === 'support' || mode === 'combat' ||
      /辅助模式|战斗模式/.test(document.querySelector('#ff-pill')?.textContent || '');
    if (!container || !enabledMode) return;
    const existing = container.querySelector('.auto-close-panel');
    if (existing) {
      if (existing !== container.lastElementChild) container.append(existing);
      ensureTimerBanner();
      return;
    }
    timerPanel = document.createElement('section');
    timerPanel.className = 'fp-sec auto-close-panel';
    timerPanel.innerHTML = `
      <div class="fp-stitle"><h3>定时自动关闭</h3></div>
      <div class="row"><span><b>启用定时关闭</b><small>打开开关即开始倒计时；绿色按钮停止不影响计时</small></span><input class="fp-sw" type="checkbox" aria-label="启用定时关闭"></div>
      <div class="row"><span><b>定时时长</b><small>到点先确认挂机停止，再关闭当前游戏窗口</small></span><select class="auto-close-hours" aria-label="自动关闭时间"><option value="1">1 小时</option><option value="2" selected>2 小时</option><option value="3">3 小时</option><option value="4">4 小时</option><option value="5">5 小时</option></select></div>
      <p class="auto-close-status" role="status">正在读取定时设置…</p>`;
    container.append(timerPanel);
    timerToggle = timerPanel.querySelector('.fp-sw');
    timerHours = timerPanel.querySelector('.auto-close-hours');
    timerStatus = timerPanel.querySelector('.auto-close-status');
    ensureTimerBanner();
    const save = async () => {
      if (timerBusy) return;
      const role = timerRole();
      if (!role) { timerStatus.textContent = '等待角色窗口连接…'; return; }
      timerBusy = true;
      timerStatus.textContent = '正在保存定时设置…';
      try {
        const result = await request('/auto-close', {
          role, enabled: timerToggle.checked, hours: Number(timerHours.value)
        });
        timerToggle.checked = result.enabled;
        timerHours.value = String(result.hours);
        timerStatus.textContent = result.enabled
          ? `已设为 ${result.hours} 小时；倒计时持续到时间结束。`
          : '定时关闭已停用。';
      } catch (error) {
        timerStatus.textContent = '保存失败：' + error.message;
      } finally { timerBusy = false; refreshTimer(); }
    };
    timerToggle.addEventListener('change', save);
    timerHours.addEventListener('change', save);
  }

  async function refreshTimer() {
    ensureTimerPanel();
    if (!timerPanel?.isConnected || timerBusy || timerLoading) return;
    const role = timerRole();
    if (!role) { timerStatus.textContent = '等待角色窗口连接…'; return; }
    timerLoading = true;
    try {
      const state = await request('/auto-close?role=' + encodeURIComponent(role));
      timerToggle.checked = state.enabled;
      timerHours.value = String(state.hours);
      timerToggle.disabled = false;
      timerHours.disabled = false;
      showTimer(state);
      timerStatus.textContent = !state.enabled ? '定时关闭已停用。'
        : state.remainingSeconds > 0 ? `倒计时剩余 ${formatTime(state.remainingSeconds)}；关闭开关可取消。`
        : '计时已到；正在等待当前游戏窗口安全关闭。';
    } catch (error) {
      timerToggle.disabled = true;
      timerHours.disabled = true;
      timerStatus.textContent = '定时关闭未连接：' + error.message;
    } finally { timerLoading = false; }
  }

  function ensureLinePanel() {
    const container = document.querySelector('#ff-body');
    const support = window.__FF_MODE__ === 'support' ||
      (document.querySelector('#ff-pill')?.textContent || '').includes('辅助模式');
    if (!container || !support || container.querySelector('.safety-line-panel')) return;
    linePanel = document.createElement('section');
    linePanel.className = 'fp-sec safety-line-panel';
    linePanel.innerHTML = `
      <div class="fp-stitle"><h3>安全线显示</h3></div>
      <div class="safety-line-row"><span><b>显示辅助标记</b><small>同时显示红框和蓝色队伍标记；不改变组队操作</small></span><input class="fp-sw" type="checkbox" checked aria-label="显示辅助标记"></div>
      <p class="safety-line-status" role="status">正在读取显示状态…</p>`;
    container.prepend(linePanel);
    lineToggle = linePanel.querySelector('.fp-sw');
    lineStatus = linePanel.querySelector('.safety-line-status');
    lineToggle.addEventListener('change', async () => {
      if (lineBusy) return;
      const session = visualSession();
      if (!session) { lineToggle.checked = !lineToggle.checked; return; }
      lineBusy = true;
      const wanted = lineToggle.checked;
      try {
        const result = await request('/visual-line', {session, role: visualRole(), visible: wanted});
        lineToggle.checked = result.visible;
        lineStatus.textContent = '显示设置已保存，等待游戏窗口应用…';
      } catch (error) {
        lineToggle.checked = !wanted;
        lineStatus.textContent = '切换失败：' + error.message;
      } finally { lineBusy = false; }
    });
  }

  async function refreshLine(portAvailable) {
    if (!linePanel || !linePanel.isConnected || lineBusy) return;
    if (!portAvailable) {
      lineToggle.disabled = true;
      lineStatus.textContent = '本地安全线端口被占用；辅助标记保持显示，组队功能照常运行。';
      return;
    }
    const session = visualSession();
    if (!session) {
      lineToggle.disabled = true;
      lineStatus.textContent = '等待角色窗口连接…';
      return;
    }
    try {
      const state = await request('/visual-line?session=' + encodeURIComponent(session) +
        '&role=' + encodeURIComponent(visualRole()));
      lineToggle.checked = state.visible;
      lineToggle.disabled = false;
      lineStatus.textContent = state.gameApplied
        ? (state.visible ? '游戏窗口已显示红框与蓝色标记。' : '游戏窗口已隐藏红框与蓝色标记；组队功能继续运行。')
        : (state.gameConnected
          ? (state.visible ? '显示命令已发送；请以游戏画面为准。' : '隐藏命令已发送；请以游戏画面为准。')
          : '等待游戏窗口连接；请确认辅助游戏窗口已打开。');
    } catch {
      lineToggle.disabled = true;
      lineStatus.textContent = '安全线控制未连接；请用新版 JgodFly 重启助手。';
    }
  }

  function ensurePanel() {
    const mark = document.querySelector('#ff-mark');
    if (mark && mark.textContent !== 'J') mark.textContent = 'J';
    const container = document.querySelector('#ff-body');
    if (!container || container.querySelector('.safety-panel')) return;
    panel = document.createElement('section');
    panel.className = 'fp-sec safety-panel';
    panel.innerHTML = `
      <div class="fp-stitle"><h3>验证码弹窗监测</h3></div>
      <div class="row"><span><b>启用监测</b><small>对本助手的所有角色生效</small></span><input class="sw" type="checkbox" aria-label="启用验证码弹窗监测"></div>
      <div class="safety-viewport" aria-label="当前游戏视口的中央识别区域"></div>
      <p class="hint">按游戏窗口比例识别弹窗。命中后持续播放警报并暂停；在对应游戏窗口操作即可静音，30 秒未处理才请求关闭。</p>
      <select class="safety-select" aria-label="选择截图角色"></select>
      <div class="safety-actions"><button type="button" data-action="save">保存中央区域截图</button><button type="button" data-action="apply">设为共用模板</button></div>
      <p class="safety-status" role="status">正在连接本地监测器…</p>`;
    container.prepend(panel);
    toggle = panel.querySelector('.sw');
    roleSelect = panel.querySelector('.safety-select');
    saveButton = panel.querySelector('[data-action="save"]');
    applyButton = panel.querySelector('[data-action="apply"]');
    status = panel.querySelector('.safety-status');
    if (isCnRealm()) {
      panel.classList.add('safety-panel-cn');
      panel.querySelector('.safety-viewport').innerHTML =
        '<div class="cn-game-preview"><div class="cn-dialog-preview"><div class="cn-notice-preview"></div><div class="cn-slider-preview"></div></div></div>';
      panel.querySelector('.hint').textContent =
        '国服按游戏视口比例识别中央深色说明框和白色滑块条；下方绿色文字不参与判断。连续命中后报警并暂停。';
      applyButton.hidden = true;
    } else {
      panel.classList.add('safety-panel-intl');
      panel.querySelector('.safety-viewport').innerHTML =
        '<div class="intl-game-preview"><div class="intl-dialog-preview"><div class="intl-notice-preview"></div><div class="intl-challenge-preview"></div></div></div>';
      panel.querySelector('.hint').textContent =
        '国际服按游戏视口比例识别中央黑色说明框和下方白色验证区；弹窗外的活动文字不参与判断。连续命中后报警并暂停。';
    }
    toggle.addEventListener('change', async () => {
      if (busy) return;
      busy = true;
      try {
        const result = await request('/toggle', {enabled: toggle.checked});
        toggle.checked = result.enabled;
        message(result.enabled ? '已启用，所有角色共用。' : '已停用，所有角色暂停监测。');
      } catch (error) {
        toggle.checked = !toggle.checked;
        message('切换失败：' + error.message);
      } finally { busy = false; }
    });
    saveButton.addEventListener('click', async () => {
      if (!roleSelect.value) return;
      saveButton.disabled = true;
      try {
        const result = await request('/capture', {role: roleSelect.value});
        message(isCnRealm()
          ? `已在本机保存 ${result.width}×${result.height} 中央截图；国服仍使用内置弹窗结构识别。`
          : `已在本机保存 ${result.width}×${result.height} 中央截图；全部角色可沿用。当前识别模板尚未改变。`);
        applyButton.disabled = false;
        applyPendingUntil = 0;
        applyButton.textContent = '设为共用模板';
      } catch (error) { message('截图失败：' + error.message); }
      finally { saveButton.disabled = false; }
    });
    applyButton.addEventListener('click', async () => {
      if (Date.now() > applyPendingUntil) {
        applyPendingUntil = Date.now() + 10000;
        applyButton.textContent = '再次点击确认';
        message('请确认截图中确实是要识别的弹窗。普通游戏画面作为模板可能导致误暂停。');
        return;
      }
      applyPendingUntil = 0;
      applyButton.textContent = '设为共用模板';
      try {
        await request('/apply', {});
        message('共用识别模板已更新，所有角色会自动加载。');
      } catch (error) { message('应用失败：' + error.message); }
    });
  }

  function loadBridgeConfig() {
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'safety-bridge-config.js?t=' + Date.now();
      script.onload = () => {script.remove(); resolve();};
      script.onerror = () => {script.remove(); reject(new Error('监测器尚未启动'));};
      document.head.append(script);
    });
  }

  async function request(path, body) {
    if (!window.__flyffSafetyBridge) await loadBridgeConfig();
    const bridge = window.__flyffSafetyBridge;
    const response = await fetch(`http://127.0.0.1:${bridge.port}${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: {'X-Flyff-Safety-Token': bridge.token, 'Content-Type': 'application/json'},
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store'
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || '本地监测器未响应');
    return result;
  }

  async function refresh() {
    ensurePanel();
    ensureLinePanel();
    if (!panel || busy) return;
    let bridgeState;
    try {
      bridgeState = await request('/state');
      toggle.checked = bridgeState.enabled;
      const previous = roleSelect.value;
      const roles = bridgeState.roles || [];
      roleSelect.replaceChildren(...roles.map(role => {
        const option = document.createElement('option');
        option.value = role;
        option.textContent = role + ' · 游戏窗口';
        return option;
      }));
      if (roles.includes(previous)) roleSelect.value = previous;
      saveButton.disabled = !roles.length;
      applyButton.disabled = !bridgeState.sampleSaved;
      if (!status.textContent || status.textContent.includes('正在连接') || status.textContent.includes('未连接')) {
        message(`本地监测器已连接；${bridgeState.enabled ? '监测开启' : '监测关闭'}；识别方式：${isCnRealm() ? '国服弹窗结构' : '国际服弹窗结构'}`);
      }
    } catch (error) {
      window.__flyffSafetyBridge = null;
      toggle.disabled = true;
      saveButton.disabled = true;
      applyButton.disabled = true;
      message('本地监测器未连接；请通过 JgodFly.exe 打开助手。');
      return;
    }
    toggle.disabled = false;
    await refreshLine(bridgeState.visualPortAvailable !== false);
  }

  const observer = new MutationObserver(() => { ensurePanel(); ensureLinePanel(); ensureTimerPanel(); });
  observer.observe(document.documentElement, {childList: true, subtree: true});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => { ensurePanel(); ensureLinePanel(); ensureTimerPanel(); });
  else { ensurePanel(); ensureLinePanel(); ensureTimerPanel(); }
  setInterval(refresh, 3000);
  setInterval(refreshTimer, 1000);
  refresh();
  refreshTimer();
})();
