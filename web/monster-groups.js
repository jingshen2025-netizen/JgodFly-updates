(() => {
  'use strict';
  const groups = [
    ['all', '全部怪物'], ['ungrouped', '未分类'],
    ['1-60', '1–60 级'], ['60-90', '60–90 级'], ['90-120', '90–120 级']
  ];
  const labels = new Map(groups);
  const fullOptions = new WeakMap();
  const pickerGroups = new Map();
  const nativeLists = new Set();
  let originalListMonsters = null;
  let entries = {}, activeGroup = 'all', loaded = false, loading = false;
  let pendingCapture = null, lastError = '', version = 0, lastLoadAt = 0;
  let latestMonsters = null;
  let scheduled = false;

  function section() {
    return [...document.querySelectorAll('#ff-body > .fp-sec')]
      .find(item => item.querySelector('.fp-stitle h3')?.textContent.trim() === '怪物库');
  }

  function nameOf(row) {
    const encoded = row.querySelector('[data-delmon]')?.getAttribute('data-delmon');
    if (!encoded) return '';
    try { return decodeURIComponent(encoded); } catch { return ''; }
  }

  function groupOf(name) { return entries[name]?.group || 'ungrouped'; }
  function aliasOf(name) { return entries[name]?.alias || name; }
  function visible(name) { return activeGroup === 'all' || groupOf(name) === activeGroup; }
  function visibleIn(name, group) { return group === 'all' || groupOf(name) === group; }

  function wrapNativeList() {
    const api = window.pywebview?.api;
    if (!api?.list_monsters || api.list_monsters.__jgodflyGrouped) return;
    const original = api.list_monsters.bind(api);
    const wrapped = async (...args) => {
      const result = await original(...args);
      if (Array.isArray(result?.monsters)) nativeLists.add(result.monsters);
      return result;
    };
    wrapped.__jgodflyGrouped = true;
    api.list_monsters = wrapped;
    originalListMonsters = original;
  }

  function monsterName(item) {
    return typeof item === 'string' ? item : typeof item?.name === 'string' ? item.name : '';
  }

  function syncNativeDom(monsters) {
    const names = monsters.map(monsterName).filter(Boolean);
    const root = section();
    if (!root) return;
    let list = root.querySelector('.fp-liblist');
    if (!list && names.length) {
      root.querySelector('.fp-empty')?.remove();
      const details = document.createElement('details');
      details.className = 'fp-libdd';
      const summary = document.createElement('summary');
      summary.className = 'fp-libsum';
      list = document.createElement('div');
      list.className = 'fp-liblist';
      details.append(summary, list);
      root.append(details);
    }
    if (!list) return;
    const summary = root.querySelector('.fp-libsum');
    const summaryText = `已保存 ${names.length} 只怪 · 点开管理`;
    if (summary && summary.textContent !== summaryText) summary.textContent = summaryText;
    const wanted = new Set(names);
    const existing = new Map([...list.querySelectorAll('.fp-libitem')].map(row => [nameOf(row), row]));
    for (const [name, row] of existing) if (!wanted.has(name)) row.remove();
    for (const name of names) {
      if (existing.has(name)) continue;
      const row = document.createElement('div');
      row.className = 'fp-libitem';
      const label = document.createElement('span');
      label.className = 'nm'; label.textContent = name;
      const remove = document.createElement('button');
      remove.className = 'fp-del'; remove.textContent = '×';
      remove.title = '从库中删除';
      remove.dataset.delmon = encodeURIComponent(name);
      row.append(label, remove);
      list.append(row);
    }
    for (const select of document.querySelectorAll('#ff-body .fp-picker select[data-pick]')) {
      const red = select.dataset.pick === 'attackRed';
      const previous = fullOptions.get(select) || [...select.options]
        .map(option => ({value:option.value, text:option.textContent}));
      const source = previous.filter(option => {
        if (!option.value) return true;
        try { return wanted.has(decodeURIComponent(option.value)); } catch { return true; }
      });
      for (const name of names.filter(name => /·红$/.test(name) === red)) {
        const value = encodeURIComponent(name);
        if (!source.some(option => option.value === value)) source.push({value, text:name});
      }
      if (JSON.stringify(previous) === JSON.stringify(source)) continue;
      fullOptions.set(select, source);
      select.dataset.monsterGroupKey = '';
    }
  }

  async function refreshNative() {
    const button = section()?.querySelector('.monster-refresh');
    if (button) button.disabled = true;
    status('正在重新读取怪物截图…');
    try {
      wrapNativeList();
      const loadList = originalListMonsters || window.pywebview?.api?.list_monsters;
      if (!loadList) throw new Error('原生选怪接口尚未就绪');
      const result = await loadList();
      if (result?.ok === false || !Array.isArray(result?.monsters)) throw new Error(result?.error || '怪物列表读取失败');
      pendingCapture = null;
      for (const list of nativeLists) {
        if (list !== result.monsters) list.splice(0, list.length, ...result.monsters);
      }
      nativeLists.add(result.monsters);
      await load();
      const tab = document.querySelector('#ff-tabs [data-tab="target"]');
      if (!tab) throw new Error('选怪页面未就绪');
      tab.click();
      await new Promise(resolve => setTimeout(resolve, 200));
      const shown = new Set([...(section()?.querySelectorAll('.fp-libitem') || [])].map(nameOf));
      const expected = result.monsters.map(monsterName).filter(Boolean);
      latestMonsters = shown.size === expected.length && expected.every(name => shown.has(name))
        ? null : result.monsters;
      if (latestMonsters) syncNativeDom(latestMonsters);
      schedule();
      status(`已刷新，共 ${result.monsters.length} 张怪物截图。`);
    } catch (error) {
      status('刷新失败：' + String(error.message || error));
    } finally {
      if (button?.isConnected) button.disabled = false;
    }
  }

  async function request(body) {
    if (!window.__flyffSafetyBridge) {
      await new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'safety-bridge-config.js?t=' + Date.now();
        script.onload = () => { script.remove(); resolve(); };
        script.onerror = () => { script.remove(); reject(new Error('本地监测器未启动')); };
        document.head.append(script);
      });
    }
    const bridge = window.__flyffSafetyBridge;
    const response = await fetch(`http://127.0.0.1:${bridge.port}/monster-library`, {
      method: body ? 'POST' : 'GET',
      headers: {'X-Flyff-Safety-Token': bridge.token, 'Content-Type': 'application/json'},
      body: body ? JSON.stringify(body) : undefined,
      cache: 'no-store'
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || '分类服务未响应');
    return result;
  }

  function status(text) {
    const output = section()?.querySelector('.monster-group-status');
    if (output && output.textContent !== text) output.textContent = text;
  }

  async function load() {
    if (loading || !section()) return;
    loading = true;
    lastLoadAt = Date.now();
    try {
      const result = await request();
      const next = result.entries || {};
      if (JSON.stringify(next) !== JSON.stringify(entries)) {
        entries = next; version++;
      }
      loaded = true; lastError = '';
      schedule();
    } catch (error) {
      loaded = false; lastError = String(error.message || error);
      schedule();
    } finally { loading = false; }
  }

  async function save(name, group, alias) {
    const result = await request({name, group, alias});
    entries[name] = result.entry;
    version++;
    schedule();
  }

  function makeSelector(value, className) {
    const select = document.createElement('select');
    select.className = className;
    for (const [key, label] of groups) {
      if (className === 'monster-item-group' && key === 'all') continue;
      select.add(new Option(label, key));
    }
    select.value = value;
    return select;
  }

  function ensureToolbar(root) {
    if (root.querySelector('.monster-group-toolbar')) return;
    const toolbar = document.createElement('div');
    toolbar.className = 'monster-group-toolbar';
    const title = document.createElement('span');
    title.textContent = '查看分类';
    const select = makeSelector(activeGroup, 'monster-group-filter');
    select.setAttribute('aria-label', '怪物分类');
    select.addEventListener('change', () => { activeGroup = select.value; version++; schedule(); });
    toolbar.append(title, select);
    const note = document.createElement('p');
    note.className = 'monster-group-status';
    root.querySelector('.fp-hint')?.after(toolbar, note);
    const shot = root.querySelector('[data-shot]');
    const refresh = document.createElement('button');
    refresh.className = 'monster-refresh fp-shot';
    refresh.type = 'button';
    refresh.textContent = '⟳ 刷新';
    refresh.title = '重新读取其他角色新添加的怪物截图';
    refresh.addEventListener('click', event => { event.stopPropagation(); refreshNative(); });
    shot?.before(refresh);
    shot?.addEventListener('click', () => {
      pendingCapture = {
        group: activeGroup === 'all' ? 'ungrouped' : activeGroup,
        before: new Set([...root.querySelectorAll('.fp-libitem')].map(nameOf)),
        until: Date.now() + 120000
      };
      status(`正在截图；保存后归入「${labels.get(pendingCapture.group)}」。`);
    }, true);
  }

  function editName(row, name) {
    const label = row.querySelector('.nm');
    if (!label) return;
    const input = document.createElement('input');
    input.className = 'monster-name-input';
    input.value = entries[name]?.alias || name;
    input.maxLength = 80;
    input.setAttribute('aria-label', '怪物显示名称');
    label.replaceWith(input);
    input.focus(); input.select();
    let done = false;
    const finish = async commit => {
      if (done) return;
      done = true;
      const alias = input.value.trim() === name ? '' : input.value.trim();
      if (commit) {
        try { await save(name, groupOf(name), alias); status('名称已保存；原截图文件名保持不变。'); }
        catch (error) { status('改名未保存：' + String(error.message || error)); }
      }
      const replacement = document.createElement('span');
      replacement.className = 'nm';
      replacement.textContent = aliasOf(name);
      input.replaceWith(replacement);
      schedule();
    };
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter') { event.preventDefault(); finish(true); }
      if (event.key === 'Escape') { event.preventDefault(); finish(false); }
    });
    input.addEventListener('blur', () => finish(true), {once:true});
  }

  function decorateRow(row) {
    const name = nameOf(row);
    if (!name) return;
    if (pendingCapture && Date.now() < pendingCapture.until && !pendingCapture.before.has(name)) {
      pendingCapture.before.add(name);
      const group = pendingCapture.group;
      pendingCapture = null;
      save(name, group, '').then(() => status(`新截图已归入「${labels.get(group)}」。`))
        .catch(error => status('截图已保存，分类未保存：' + String(error.message || error)));
    }
    row.hidden = loaded && !visible(name);
    const label = row.querySelector('.nm');
    if (label) {
      const alias = aliasOf(name);
      if (label.textContent !== alias) label.textContent = alias;
      label.title = alias === name ? name : `原截图：${name}.png`;
    }
    let select = row.querySelector('.monster-item-group');
    if (!select) {
      select = makeSelector(groupOf(name), 'monster-item-group');
      select.setAttribute('aria-label', `${name} 的分类`);
      select.addEventListener('change', async () => {
        try { await save(name, select.value, entries[name]?.alias || ''); status('分类已保存，所有角色共用。'); }
        catch (error) { select.value = groupOf(name); status('分类未保存：' + String(error.message || error)); }
      });
      const rename = document.createElement('button');
      rename.className = 'monster-rename';
      rename.type = 'button'; rename.textContent = '改名';
      rename.setAttribute('aria-label', `修改 ${name} 的显示名称`);
      rename.addEventListener('click', event => { event.stopPropagation(); editName(row, name); });
      row.querySelector('[data-delmon]')?.before(select, rename);
    }
    if (select.value !== groupOf(name)) select.value = groupOf(name);
  }

  function ensurePickerButtons() {
    for (const picker of document.querySelectorAll('#ff-body .fp-picker')) {
      const select = picker.querySelector('select[data-pick]');
      if (!select || picker.querySelector('.monster-picker-groups')) continue;
      const key = select.dataset.pick;
      const bar = document.createElement('div');
      bar.className = 'monster-picker-groups';
      bar.setAttribute('aria-label', `${picker.querySelector('.fp-picklbl')?.textContent || '怪物'}分类`);
      for (const [group, title] of groups) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'monster-picker-group';
        button.dataset.group = group;
        button.textContent = group === 'all' ? '全部' : group === 'ungrouped' ? '未分' : group.replace('-', '–');
        button.title = title;
        button.addEventListener('click', event => {
          event.stopPropagation();
          pickerGroups.set(key, group);
          version++;
          filterPickers();
          select.focus();
          try { select.showPicker(); } catch { select.click(); }
        });
        bar.append(button);
      }
      picker.prepend(bar);
    }
  }

  function filterPickers() {
    for (const select of document.querySelectorAll('#ff-body .fp-picker select[data-pick]')) {
      const group = pickerGroups.get(select.dataset.pick) || 'all';
      for (const button of select.closest('.fp-picker')?.querySelectorAll('.monster-picker-group') || []) {
        button.classList.toggle('on', button.dataset.group === group);
      }
      const current = [...select.options];
      let source = fullOptions.get(select);
      if (!source || current.some(option => option.value && !source.some(saved => saved.value === option.value))) {
        source = current.map(option => ({value: option.value, text: option.textContent}));
        fullOptions.set(select, source);
        select.dataset.monsterGroupKey = '';
      }
      const key = `${group}:${version}:${source.length}`;
      if (select.dataset.monsterGroupKey === key) continue;
      select.dataset.monsterGroupKey = key;
      const selected = select.value;
      const choices = source.filter(option => {
        if (!option.value || !loaded || group === 'all') return true;
        try { return visibleIn(decodeURIComponent(option.value), group); } catch { return true; }
      });
      select.replaceChildren(...choices.map(option => {
        const node = new Option(option.value ? aliasOf(decodeURIComponent(option.value)) : option.text,
                                option.value);
        return node;
      }));
      select.value = choices.some(option => option.value === selected) ? selected : '';
    }
  }

  function render() {
    const root = section();
    if (!root) return;
    if (!loaded && !loading && Date.now() - lastLoadAt > 2500) load();
    ensureToolbar(root);
    if (latestMonsters) syncNativeDom(latestMonsters);
    for (const row of root.querySelectorAll('.fp-libitem')) decorateRow(row);
    ensurePickerButtons();
    filterPickers();
    const count = [...root.querySelectorAll('.fp-libitem')].filter(row => !row.hidden).length;
    if (lastError) status(`分类服务未连接：${lastError}；原生选怪仍可使用。`);
    else if (!pendingCapture) status(`当前分类：${labels.get(activeGroup)}，${count} 张截图。截图时沿用此分类；各账号共用。`);
  }

  function schedule() {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(() => { scheduled = false; render(); });
  }

  new MutationObserver(schedule).observe(document.documentElement, {childList:true, subtree:true});
  window.addEventListener('pywebviewready', wrapNativeList);
  wrapNativeList();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', schedule);
  else schedule();
  setInterval(load, 4000);
  load();
})();
