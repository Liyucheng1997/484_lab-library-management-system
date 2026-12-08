// 界面基础件：建元素、图标、提示、对话框、表单、表格、分页。
// 所有来自数据库的文字都走 textContent，不拼 HTML。

const SVG_NS = 'http://www.w3.org/2000/svg';

// 图标路径取自 lucide（ISC 许可），只在这里以常量形式出现
const ICONS = {
  library: '<path d="m16 6 4 14"/><path d="M12 6v14"/><path d="M8 8v12"/><path d="M4 4v16"/>',
  dashboard: '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
  desk: '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>',
  book: '<path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  loans: '<rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/>',
  bookmark: '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>',
  fines: '<rect width="20" height="12" x="2" y="6" rx="2"/><circle cx="12" cy="12" r="2"/><path d="M6 12h.01M18 12h.01"/>',
  settings: '<line x1="21" x2="14" y1="4" y2="4"/><line x1="10" x2="3" y1="4" y2="4"/><line x1="21" x2="12" y1="12" y2="12"/><line x1="8" x2="3" y1="12" y2="12"/><line x1="21" x2="16" y1="20" y2="20"/><line x1="12" x2="3" y1="20" y2="20"/><line x1="14" x2="14" y1="2" y2="6"/><line x1="8" x2="8" y1="10" y2="14"/><line x1="16" x2="16" y1="18" y2="22"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
  alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  inbox: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
};

export function icon(name, size = 18, strokeWidth = 1.75) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  const attrs = {
    viewBox: '0 0 24 24', width: size, height: size, fill: 'none', stroke: 'currentColor',
    'stroke-width': strokeWidth, 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
    class: 'ico', 'aria-hidden': 'true',
  };
  for (const [k, v] of Object.entries(attrs)) svg.setAttribute(k, v);
  svg.innerHTML = ICONS[name] || '';
  return svg;
}

export function svg(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) el.setAttribute(k, v);
  for (const c of children.flat()) if (c != null) el.append(c);
  return el;
}

function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false || c === '') continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

// 清空 el 再放入 children。和 h() 一样会展开数组、跳过 null / false
// （原生 replaceChildren 会把 null 渲染成文字 "null"）
export function fill(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

// h('button', {class: 'btn', onclick: fn}, '保存')
export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k in el && k !== 'list' && k !== 'form') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  append(el, children);
  return el;
}

// ---------- 格式化 ----------

export const yuan = (cents) => '¥' + ((cents || 0) / 100).toFixed(2);
export const day = (s) => (s ? String(s).slice(0, 10) : '—');
export const minute = (s) => (s ? String(s).slice(0, 16) : '—');
export const initial = (name) => (name || '?').trim().slice(0, 1).toUpperCase();

export function debounce(fn, ms = 250) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

// ---------- 文案 ----------

export const COPY_STATUS = {
  available: ['在馆', 'ok'], loaned: ['借出', 'info'], reserved: ['预约保留', 'warn'],
  lost: ['遗失', 'bad'], damaged: ['损坏', 'bad'], withdrawn: ['下架', 'mute'],
};
export const READER_STATUS = {
  active: ['正常', 'ok'], suspended: ['停用', 'warn'], lost: ['挂失', 'bad'], closed: ['已注销', 'mute'],
};
export const FINE_TYPE = { overdue: '逾期', lost: '遗失赔偿', damaged: '损坏赔偿' };
export const FINE_STATUS = { unpaid: ['未缴', 'bad'], paid: ['已缴', 'ok'], waived: ['已减免', 'mute'] };
export const ROLE = { admin: '管理员', librarian: '馆员' };

export const dot = (text, kind = 'mute') => h('span', { class: 'dot ' + kind }, text);
export const statusDot = (map, key) => dot(...(map[key] || [key, 'mute']));

export function loanStatus(loan) {
  if (loan.status === 'returned') return dot('已还', 'mute');
  if (loan.status === 'lost') return dot('遗失', 'bad');
  if (loan.overdue_days > 0) return dot(`逾期 ${loan.overdue_days} 天`, 'bad');
  return dot('在借', 'info');
}

// ---------- 提示 ----------

export function toast(message, type = 'info') {
  const host = document.getElementById('toasts');
  const el = h('div', { class: `toast toast-${type}` }, message);
  host.append(el);
  requestAnimationFrame(() => el.classList.add('show'));
  setTimeout(() => {
    el.classList.remove('show');
    setTimeout(() => el.remove(), 400);
  }, type === 'error' ? 4200 : 2600);
}

// 包一层：出错时弹提示，不让异常冒到控制台
export async function attempt(fn, successMessage) {
  try {
    const result = await fn();
    if (successMessage) toast(successMessage, 'success');
    return result === undefined ? true : result;
  } catch (e) {
    toast(e.message || '操作失败', 'error');
    return null;
  }
}

// ---------- 对话框 ----------

const modalStack = [];
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && modalStack.length) {
    e.preventDefault();
    modalStack[modalStack.length - 1].close();
  }
});

export function openModal({ title, body, footer, width = 520, onClose }) {
  const previous = document.activeElement;
  const overlay = h('div', { class: 'modal-overlay' });
  const handle = {
    el: overlay,
    close(result) {
      const i = modalStack.indexOf(handle);
      if (i < 0) return;
      modalStack.splice(i, 1);
      overlay.remove();
      if (previous && previous.focus && document.contains(previous)) previous.focus();
      if (onClose) onClose(result);
    },
  };
  const modal = h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', style: { maxWidth: `min(${width}px, calc(100vw - 32px))` } });
  if (title) {
    modal.append(h('div', { class: 'modal-header' },
      h('span', {}, title),
      h('button', { class: 'modal-x', type: 'button', 'aria-label': '关闭', onclick: () => handle.close() }, icon('x', 14, 2.2))));
  }
  handle.body = h('div', { class: 'modal-body' }, body);
  modal.append(handle.body);
  if (footer) modal.append(h('div', { class: 'modal-footer' }, footer));
  overlay.append(modal);
  overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) handle.close(); });
  document.body.append(overlay);
  modalStack.push(handle);
  const first = modal.querySelector('input:not([type=hidden]):not(:disabled), select, textarea');
  if (first) first.focus();
  return handle;
}

export function confirmDialog({ title, message, okText = '确定', danger = false }) {
  return new Promise((resolve) => {
    let answered = false;
    const answer = (value) => { answered = true; modal.close(); resolve(value); };
    const ok = h('button', { class: 'btn ' + (danger ? 'btn-danger-solid' : 'btn-primary'), type: 'button', onclick: () => answer(true) }, okText);
    const body = h('div', {},
      h('div', { class: 'confirm' },
        h('div', { class: 'confirm-icon' + (danger ? ' bad' : '') }, icon(danger ? 'alert' : 'info', 24)),
        h('h3', {}, title),
        message && h('p', {}, message)),
      h('div', { class: 'confirm-foot' },
        h('button', { class: 'btn', type: 'button', onclick: () => answer(false) }, '取消'), ok));
    const modal = openModal({ body, width: 380, onClose: () => { if (!answered) resolve(false); } });
    modal.body.style.padding = '0';
    ok.focus();
  });
}

// ---------- 表单 ----------
// fields: [{name, label, type, required, options, hint, placeholder, min, max, disabled}]
// type: text | number | money（输入元，交出分）| select | date | textarea | password | checkbox

function makeInput(f, value) {
  const common = { name: f.name, placeholder: f.placeholder, disabled: f.disabled, autocomplete: f.autocomplete || 'off' };
  if (f.type === 'select') {
    const el = h('select', { class: 'input', ...common },
      f.options.map(([v, label]) => h('option', { value: String(v) }, label)));
    el.value = value == null ? String(f.options[0]?.[0] ?? '') : String(value);
    return el;
  }
  if (f.type === 'textarea') return h('textarea', { class: 'input', rows: f.rows || 3, ...common, value: value || '' });
  if (f.type === 'checkbox') return h('input', { type: 'checkbox', name: f.name, checked: !!value, disabled: f.disabled });
  if (f.type === 'money') {
    return h('input', { class: 'input', type: 'number', min: 0, step: '0.01', inputMode: 'decimal', ...common, value: value == null ? '' : (value / 100).toFixed(2) });
  }
  if (f.type === 'number') {
    return h('input', { class: 'input', type: 'number', min: f.min, max: f.max, step: 1, inputMode: 'numeric', ...common, value: value == null ? '' : value });
  }
  return h('input', { class: 'input', type: f.type || 'text', maxLength: f.maxLength || 200, ...common, value: value == null ? '' : value });
}

function readInput(f, el) {
  if (f.type === 'checkbox') return el.checked;
  const raw = el.value.trim ? el.value.trim() : el.value;
  if (f.type === 'money') {
    if (raw === '') return null;
    const n = Number(raw);
    if (!Number.isFinite(n) || n < 0) throw new Error(`${f.label}请填写不小于 0 的金额`);
    return Math.round(n * 100);
  }
  if (f.type === 'number') {
    if (raw === '') return null;
    const n = Number(raw);
    if (!Number.isInteger(n)) throw new Error(`${f.label}请填写整数`);
    return n;
  }
  if (f.type === 'select' && f.numeric) return raw === '' ? null : Number(raw);
  return f.type === 'password' ? el.value : raw;
}

export function buildForm(fields, values = {}) {
  const inputs = {};
  const form = h('form', { class: 'form', novalidate: true });
  for (const f of fields) {
    const input = (inputs[f.name] = makeInput(f, values[f.name] ?? f.value));
    if (f.type === 'checkbox') {
      form.append(h('div', { class: 'form-row' }, h('span', { class: 'form-label' }),
        h('label', { class: 'form-check' }, input, f.label)));
      continue;
    }
    form.append(h('label', { class: 'form-row' },
      h('span', { class: 'form-label' }, f.label, f.required && h('i', { class: 'req' }, ' *')),
      h('span', { class: 'field' }, input, f.hint && h('span', { class: 'form-hint' }, f.hint))));
  }
  const error = h('div', { class: 'form-error', role: 'alert' });
  // 隐藏的提交按钮：让多个输入框的表单也能按回车提交
  form.append(error, h('button', { type: 'submit', hidden: true, tabIndex: -1 }));
  function read() {
    const out = {};
    for (const f of fields) {
      const v = readInput(f, inputs[f.name]);
      if (f.required && (v === '' || v == null)) {
        inputs[f.name].focus();
        throw new Error(`请填写${f.label}`);
      }
      out[f.name] = v;
    }
    return out;
  }
  return { form, inputs, error, read };
}

// 弹出表单；onSubmit 抛错时把错误显示在表单里，不关窗
export function formDialog({ title, fields, values, submitText = '保存', width = 480, onSubmit, intro }) {
  return new Promise((resolve) => {
    let done = false;
    const { form, error, read } = buildForm(fields, values);
    const submit = h('button', { class: 'btn btn-primary', type: 'submit' }, submitText);
    const modal = openModal({
      title, width,
      body: h('div', {}, intro && h('p', { class: 'form-hint', style: { marginBottom: '14px', fontSize: '13px' } }, intro), form),
      footer: [h('button', { class: 'btn', type: 'button', onclick: () => modal.close() }, '取消'), submit],
      onClose: () => { if (!done) resolve(null); },
    });
    submit.addEventListener('click', () => form.requestSubmit());
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      error.textContent = '';
      let data;
      try { data = read(); } catch (err) { error.textContent = err.message; return; }
      submit.disabled = true;
      try {
        const result = await onSubmit(data);
        done = true;
        modal.close();
        resolve(result === undefined ? true : result);
      } catch (err) {
        error.textContent = err.message || '保存失败';
      } finally {
        submit.disabled = false;
      }
    });
  });
}

// ---------- 表格与分页 ----------

export function emptyState(message, iconName = 'inbox') {
  return h('div', { class: 'empty' }, icon(iconName, 34, 1.4), h('div', {}, message));
}

// columns: [{title, render(row), cls, width}]
export function table({ columns, rows, onRowClick, empty = '暂无数据' }) {
  if (!rows.length) return emptyState(empty);
  const body = rows.map((row) => {
    const tr = h('tr', { class: onRowClick ? 'clickable' : '', tabIndex: onRowClick ? 0 : null },
      columns.map((c) => h('td', { class: c.cls || '' }, c.render(row))));
    if (onRowClick) {
      const interactive = 'button, a, select, input';
      tr.addEventListener('click', (e) => { if (!e.target.closest(interactive)) onRowClick(row); });
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target === tr) onRowClick(row); });
    }
    return tr;
  });
  return h('div', { class: 'table-wrap' },
    h('table', { class: 'table' },
      h('thead', {}, h('tr', {}, columns.map((c) =>
        h('th', { class: (c.cls || '').includes('num') ? 'num' : '', style: c.width ? { width: c.width } : null }, c.title)))),
      h('tbody', {}, body)));
}

export function pager({ page, size, total, onChange }) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (total <= size && page === 1) {
    return h('div', { class: 'pager' }, h('span', {}, total ? `共 ${total} 条` : ''));
  }
  const btn = (name, label, target, disabled) =>
    h('button', { class: 'icon-btn', type: 'button', 'aria-label': label, disabled, onclick: () => onChange(target) }, icon(name, 16, 2));
  return h('div', { class: 'pager' },
    h('span', {}, `共 ${total} 条`),
    h('div', { class: 'pager-btns' },
      btn('left', '上一页', page - 1, page <= 1),
      h('span', {}, `${page} / ${pages}`),
      btn('right', '下一页', page + 1, page >= pages)));
}

// 列表控制器：负责取数、分页、加载中保持上一次画面
export function listView({ fetchPage, columns, onRowClick, empty, size = 20, onData }) {
  const el = h('div', { class: 'list-body' }, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
  let page = 1;
  let seq = 0;
  async function reload(reset = false) {
    if (reset) page = 1;
    const mine = ++seq;
    el.classList.add('loading');
    try {
      const data = await fetchPage(page, size);
      if (mine !== seq) return;
      if (!data.items.length && page > 1) { page -= 1; return reload(); }
      fill(el, 
        table({ columns, rows: data.items, onRowClick, empty }),
        pager({ page: data.page, size: data.size, total: data.total, onChange: (p) => { page = p; reload(); } }));
      if (onData) onData(data);
    } catch (e) {
      if (mine === seq) fill(el, emptyState(e.message || '加载失败', 'alert'));
    } finally {
      if (mine === seq) el.classList.remove('loading');
    }
  }
  return { el, reload };
}

// ---------- 小组件 ----------

export function segmented(options, value, onChange) {
  const el = h('div', { class: 'seg', role: 'tablist' });
  const buttons = options.map(([v, label]) => {
    const b = h('button', { type: 'button', role: 'tab', class: v === value ? 'active' : '', 'aria-selected': String(v === value) }, label);
    b.addEventListener('click', () => {
      buttons.forEach((x) => { x.classList.toggle('active', x === b); x.setAttribute('aria-selected', String(x === b)); });
      onChange(v);
    });
    return b;
  });
  el.append(...buttons);
  return el;
}

export function searchBox(placeholder, onInput) {
  const input = h('input', { class: 'input', type: 'search', placeholder, 'aria-label': placeholder });
  input.addEventListener('input', debounce(() => onInput(input.value.trim())));
  return h('div', { class: 'search' }, icon('search', 15), input);
}

export function pageHead(title, desc, ...actions) {
  return h('div', { class: 'page-head' },
    h('div', {}, h('h1', {}, title), desc && h('p', { class: 'page-desc' }, desc)),
    actions.length ? h('div', { class: 'head-actions' }, actions) : null);
}

export function card(title, body, { sub, action, pad = true } = {}) {
  return h('section', { class: 'card' },
    title && h('div', { class: 'card-header' },
      h('div', {}, h('h2', { class: 'card-title' }, title), sub && h('div', { class: 'card-sub' }, sub)),
      action),
    h('div', { class: title ? 'card-body' : pad ? 'card-pad' : '' }, body));
}

export function notice(kind, ...content) {
  return h('div', { class: 'notice ' + kind }, icon(kind === 'info' ? 'info' : 'alert', 16), h('div', {}, content));
}

export function kv(pairs) {
  return h('dl', { class: 'kv' }, pairs.map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, v == null || v === '' ? '—' : v))));
}

export const button = (label, onclick, cls = '') => h('button', { class: 'btn ' + cls, type: 'button', onclick }, label);
export const smallButton = (label, onclick, cls = 'btn-ghost') => button(label, onclick, 'btn-sm ' + cls);
