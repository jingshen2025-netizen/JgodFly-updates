(() => {
  'use strict';
  let entries = {}, editor = null;
  async function request(body) {
    for (let attempt = 0; attempt < 2; attempt++) {
      const bridge = window.__flyffSafetyBridge;
      if (!bridge) throw new Error('本地监测器未连接');
      const response = await fetch(`http://127.0.0.1:${bridge.port}/monster-templates`, {
        method: body ? 'POST' : 'GET',
        headers: {'Content-Type': 'application/json', 'X-Flyff-Safety-Token': bridge.token},
        body: body ? JSON.stringify(body) : undefined,
        signal: AbortSignal.timeout(10000)
      });
      if (response.status === 403 && attempt === 0) {
        await new Promise((resolve, reject) => {
          const script = document.createElement('script');
          script.src = `safety-bridge-config.js?t=${Date.now()}`;
          script.onload = () => { script.remove(); resolve(); };
          script.onerror = () => { script.remove(); reject(new Error('连接刷新失败')); };
          document.head.append(script);
        });
        continue;
      }
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || '模板处理失败');
      return result;
    }
  }
  function notice(message) {
    let node = document.getElementById('monster-template-notice');
    if (!node) {
      node = document.createElement('div'); node.id = 'monster-template-notice';
      node.setAttribute('role', 'status');
      (document.querySelector('.monster-group-toolbar')?.parentElement || document.body).append(node);
    }
    node.textContent = message;
  }
  async function sync(capture) {
    const result = await request({action: 'sync', capture});
    if (result.errors.length) {
      const details = result.errors.map(item => `${item.name}：${item.error}`).join('；');
      notice(`截图已保留，未能优化：${details}`);
      // A changed configured Boss template must not silently start with an invalid crop.
      if (!capture) throw new Error(`请先检查怪物模板：${details}`);
    } else if (result.changed.length) {
      notice(`已自动处理 ${result.changed.length} 组名称边距；停止后重新开始生效。`);
    }
  }
  function wrap() {
    const api = window.pywebview?.api;
    if (!api) return;
    for (const method of ['save_monster_shot', 'run_combat']) {
      const original = api[method];
      if (typeof original !== 'function' || original.__monsterTemplates) continue;
      const wrapped = async function(...args) {
        if (method === 'run_combat') await sync(false);
        const result = await original.apply(api, args);
        if (method === 'save_monster_shot' && result?.ok !== false) {
          try { await sync(true); }
          catch (error) { notice(`截图已保存；自动裁边失败：${error.message}`); }
        }
        return result;
      };
      wrapped.__monsterTemplates = true;
      api[method] = wrapped;
    }
  }
  async function openEditor(name, row) {
    editor?.remove();
    const panel = document.createElement('div');
    editor = panel; panel.className = 'monster-template-editor';
    // The library names are user input; always insert them through textContent/value.
    const title = document.createElement('strong'); title.textContent = `${name} · 识别模板`;
    const select = document.createElement('select');
    select.setAttribute('aria-label', '名称识别范围');
    select.add(new Option('完整名称 · 自动裁边', 'full'));
    select.add(new Option('前两个字 · 用于区别同类 BOSS', 'prefix2'));
    select.add(new Option('原始截图 · 不处理', 'original'));
    const input = document.createElement('input'); input.placeholder = '完整游戏名称，例如：皇家小丑术士';
    input.setAttribute('aria-label', '完整游戏名称'); input.maxLength = 20;
    const hint = document.createElement('p');
    hint.textContent = '边距可以不同，但请截全一行名字。前两字模式只用于屏蔽模板，会同时处理红名版本。原图自动备份；停止后重新开始生效。';
    const status = document.createElement('p'); status.setAttribute('role', 'status');
    const save = document.createElement('button'); save.textContent = '保存识别设置'; save.disabled = true;
    const close = document.createElement('button'); close.textContent = '关闭';
    close.onclick = () => { panel.remove(); if (editor === panel) editor = null; };
    panel.append(title, select, input, hint, save, close, status);
    row.after(panel);
    try {
      entries = (await request()).entries;
      const entry = entries[name] || {};
      select.value = entry.mode || 'full'; input.value = entry.text || '';
      save.disabled = false;
    } catch (error) { status.textContent = error.message; }
    save.onclick = async () => {
      save.disabled = true;
      try {
        const result = await request({action: 'apply', name, mode: select.value, text: input.value.trim()});
        Object.assign(entries, result.entries);
        status.textContent = select.value === 'original' ? '已恢复原图并停用自动处理；停止后重新开始生效。' : '已保存，红名版本同步处理；停止后重新开始生效。';
      } catch (error) { status.textContent = error.message; }
      finally { save.disabled = false; }
    };
  }
  function decorate() {
    wrap();
    for (const row of document.querySelectorAll('.fp-libitem')) {
      if (row.querySelector('.monster-template-button')) continue;
      const raw = row.querySelector('[data-delmon]')?.dataset.delmon;
      if (!raw) continue;
      let name;
      try { name = decodeURIComponent(raw); } catch { continue; }
      const button = document.createElement('button'); button.type = 'button';
      button.className = 'monster-template-button'; button.textContent = '识别';
      button.title = '自动裁边、区别字与恢复原图';
      button.onclick = event => { event.stopPropagation(); openEditor(name, row); };
      row.querySelector('[data-delmon]').before(button);
    }
  }
  new MutationObserver(decorate).observe(document.documentElement, {childList: true, subtree: true});
  window.addEventListener('pywebviewready', wrap);
  decorate();
})();
