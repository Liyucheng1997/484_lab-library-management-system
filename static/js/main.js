// 入口：登录 / 首次设置 / 主界面骨架与路由。
import { api, setUnauthorizedHandler } from './api.js';
import { fill, h, icon, toast, formDialog, initial, ROLE, emptyState } from './ui.js';
import * as dashboard from './pages/dashboard.js';
import * as desk from './pages/desk.js';
import * as books from './pages/books.js';
import * as readers from './pages/readers.js';
import * as loans from './pages/loans.js';
import * as reservations from './pages/reservations.js';
import * as fines from './pages/fines.js';
import * as settings from './pages/settings.js';

const app = document.getElementById('app');
const state = { user: null, libraryName: '图书馆' };

const NAV = [
  { path: 'dashboard', label: '概览', icon: 'dashboard', page: dashboard },
  { path: 'desk', label: '借还台', icon: 'desk', page: desk },
  { title: '馆藏与读者' },
  { path: 'books', label: '图书', icon: 'book', page: books },
  { path: 'readers', label: '读者', icon: 'users', page: readers },
  { title: '流通' },
  { path: 'loans', label: '借阅记录', icon: 'loans', page: loans, badge: 'overdue' },
  { path: 'reservations', label: '预约', icon: 'bookmark', page: reservations, badge: 'holds_ready' },
  { path: 'fines', label: '罚款', icon: 'fines', page: fines },
  { title: '系统', admin: true },
  { path: 'settings', label: '设置', icon: 'settings', page: settings, admin: true },
];

// ---------- 深浅色 ----------

function toggleTheme(button) {
  const dark = document.documentElement.getAttribute('data-theme') !== 'dark';
  if (dark) document.documentElement.setAttribute('data-theme', 'dark');
  else document.documentElement.removeAttribute('data-theme');
  try { localStorage.setItem('library-theme', dark ? 'dark' : 'light'); } catch { /* 隐私模式下存不了就算了 */ }
  fill(button, icon(dark ? 'sun' : 'moon', 17));
}

function themeButton() {
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  const b = h('button', { class: 'icon-btn', type: 'button', title: '切换深色 / 浅色', 'aria-label': '切换深色或浅色' }, icon(dark ? 'sun' : 'moon', 17));
  b.addEventListener('click', () => toggleTheme(b));
  return b;
}

// ---------- 登录与首次设置 ----------

function authScreen(title, desc, fields, submitText, onSubmit) {
  const error = h('div', { class: 'form-error', role: 'alert' });
  const submit = h('button', { class: 'btn btn-primary', type: 'submit' }, submitText);
  const form = h('form', { class: 'auth-form', novalidate: true }, fields, error, submit);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    error.textContent = '';
    submit.disabled = true;
    try {
      await onSubmit(Object.fromEntries(new FormData(form)), form);
    } catch (err) {
      error.textContent = err.message || '操作失败';
    } finally {
      submit.disabled = false;
    }
  });
  fill(app, h('div', { class: 'auth' },
    h('div', { class: 'card auth-card' },
      h('div', { class: 'logo-mark' }, icon('library', 24, 2)),
      h('h1', {}, title),
      h('p', { class: 'page-desc' }, desc),
      form)));
  form.querySelector('input').focus();
}

const field = (label, props) => h('label', {}, label, h('input', { class: 'input', ...props }));

function showLogin() {
  document.title = state.libraryName + ' · 登录';
  authScreen(state.libraryName, '请使用馆员账号登录管理系统。', [
    field('用户名', { name: 'username', autocomplete: 'username', required: true }),
    field('密码', { name: 'password', type: 'password', autocomplete: 'current-password', required: true }),
  ], '登录', async (data) => {
    if (!data.username || !data.password) throw new Error('请输入用户名和密码');
    const r = await api.post('/auth/login', data);
    state.user = r.user;
    showShell();
  });
}

function showSetup() {
  document.title = '图书馆管理系统 · 初始设置';
  authScreen('欢迎使用', '第一次运行，先创建管理员账号。密码只保存在这台电脑的数据库里，请自己记好。', [
    field('图书馆名称', { name: 'library_name', value: '我的图书馆', maxLength: 40 }),
    field('你的姓名', { name: 'name', maxLength: 32, autocomplete: 'name' }),
    field('登录用户名', { name: 'username', value: 'admin', maxLength: 32, autocomplete: 'username' }),
    field('密码（至少 8 位）', { name: 'password', type: 'password', autocomplete: 'new-password' }),
    field('再输入一次密码', { name: 'password2', type: 'password', autocomplete: 'new-password' }),
    h('label', { class: 'form-check' }, h('input', { type: 'checkbox', name: 'demo', checked: true }), '同时载入一批示例图书、读者和借阅记录'),
  ], '创建并进入', async (data) => {
    if (!data.name || !data.username) throw new Error('请填写姓名和用户名');
    if (data.password.length < 8) throw new Error('密码至少 8 位');
    if (data.password !== data.password2) throw new Error('两次输入的密码不一致');
    const r = await api.post('/auth/setup', {
      library_name: data.library_name, name: data.name, username: data.username,
      password: data.password, demo: data.demo === 'on',
    });
    state.user = r.user;
    state.libraryName = data.library_name || state.libraryName;
    showShell();
  });
}

async function changePassword() {
  const ok = await formDialog({
    title: '修改密码',
    submitText: '修改',
    fields: [
      { name: 'old_password', label: '原密码', type: 'password', required: true, autocomplete: 'current-password' },
      { name: 'new_password', label: '新密码', type: 'password', required: true, hint: '至少 8 位', autocomplete: 'new-password' },
      { name: 'confirm', label: '再输一次', type: 'password', required: true, autocomplete: 'new-password' },
    ],
    onSubmit: async (v) => {
      if (v.new_password !== v.confirm) throw new Error('两次输入的新密码不一致');
      await api.post('/auth/password', { old_password: v.old_password, new_password: v.new_password });
    },
  });
  if (ok) toast('密码已修改', 'success');
}

// ---------- 主界面 ----------

let navLinks = {};
let badgeEls = {};
let mainEl = null;
let renderSeq = 0;

async function refreshBadges() {
  try {
    const counts = await api.get('/badges');
    for (const [key, el] of Object.entries(badgeEls)) {
      el.textContent = counts[key] > 99 ? '99+' : counts[key];
      el.hidden = !counts[key];
    }
  } catch { /* 徽标只是提示，取不到不影响使用 */ }
}

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  return { path: path || 'dashboard', query: new URLSearchParams(query) };
}

async function renderRoute() {
  const { path, query } = parseHash();
  const route = NAV.find((n) => n.path === path && (!n.admin || state.user.role === 'admin')) || NAV[0];
  for (const [p, el] of Object.entries(navLinks)) {
    el.classList.toggle('active', p === route.path);
    if (p === route.path) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current');
  }
  document.title = `${route.label} · ${state.libraryName}`;
  const mine = ++renderSeq;
  try {
    const node = await route.page.render({ user: state.user, query, refreshBadges, libraryName: state.libraryName, setLibraryName });
    if (mine !== renderSeq) return;
    fill(mainEl, node);
  } catch (e) {
    if (mine !== renderSeq) return;
    fill(mainEl, h('div', { class: 'page' }, emptyState(e.message || '页面加载失败', 'alert')));
  }
  mainEl.scrollTop = 0;
  refreshBadges();
}

let brandNameEl = null;
function setLibraryName(name) {
  state.libraryName = name;
  if (brandNameEl) brandNameEl.textContent = name;
}

function showShell() {
  navLinks = {};
  badgeEls = {};
  const isAdmin = state.user.role === 'admin';
  const nav = NAV.filter((n) => !n.admin || isAdmin).map((n) => {
    if (n.title) return h('div', { class: 'nav-title' }, n.title);
    const badge = n.badge ? (badgeEls[n.badge] = h('i', { class: 'badge', hidden: true, style: { fontStyle: 'normal' } })) : null;
    return (navLinks[n.path] = h('a', { class: 'nav-item', href: '#/' + n.path }, icon(n.icon), h('span', {}, n.label), badge));
  });
  brandNameEl = h('div', { class: 'brand-name' }, state.libraryName);
  mainEl = h('main', { class: 'main', id: 'main' });
  const logout = h('button', { class: 'icon-btn', type: 'button', title: '退出登录', 'aria-label': '退出登录' }, icon('logout', 17));
  logout.addEventListener('click', async () => {
    try { await api.post('/auth/logout'); } catch { /* 无论如何都回到登录页 */ }
    state.user = null;
    showLogin();
  });
  fill(app, h('div', { class: 'shell' },
    h('nav', { class: 'sidebar', 'aria-label': '主导航' },
      h('div', { class: 'brand' },
        h('div', { class: 'logo-mark' }, icon('library', 18, 2)),
        h('div', { style: { minWidth: 0 } }, brandNameEl, h('div', { class: 'brand-sub' }, '图书馆管理系统'))),
      nav,
      h('div', { class: 'sidebar-foot' },
        h('button', { class: 'me', type: 'button', title: '修改密码', onclick: changePassword },
          h('div', { class: 'avatar' }, initial(state.user.name)),
          h('div', { style: { minWidth: 0 } },
            h('div', { class: 'me-name' }, state.user.name),
            h('div', { class: 'me-role' }, ROLE[state.user.role]))),
        themeButton(), logout)),
    mainEl));
  renderRoute();
}

window.addEventListener('hashchange', () => { if (state.user) renderRoute(); });

setUnauthorizedHandler(() => {
  if (!state.user) return;
  state.user = null;
  document.querySelectorAll('.modal-overlay').forEach((el) => el.remove());
  toast('登录已过期，请重新登录', 'error');
  showLogin();
});

async function boot() {
  try {
    const s = await api.get('/auth/status');
    state.libraryName = s.library_name;
    if (!s.initialized) return showSetup();
    if (!s.user) return showLogin();
    state.user = s.user;
    showShell();
  } catch (e) {
    fill(app, h('div', { class: 'auth' }, emptyState(e.message, 'alert')));
  }
}

boot();
