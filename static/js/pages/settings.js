// 设置（仅管理员）：借阅规则、分类、系统参数、馆员账号、操作日志、数据导入导出。
import { api } from '../api.js';
import { fill, h, icon, pageHead, card, listView, searchBox, segmented, table, formDialog, confirmDialog, attempt, toast,
  dot, button, smallButton, buildForm, minute, notice, ROLE,
} from '../ui.js';

const TABS = [['rules', '借阅规则'], ['categories', '图书分类'], ['params', '系统参数'], ['users', '馆员账号'], ['logs', '操作日志'], ['data', '数据']];

// 一类「表格 + 新增 / 修改 / 删除」的设置页
function crudSection({ title, sub, addLabel, url, columns, fields, describe }) {
  const host = h('div', {}, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
  async function load() {
    const { items } = await api.get(url);
    fill(host, table({
      rows: items,
      columns: [...columns, {
        title: '', cls: 'actions', render: (row) => [
          smallButton('修改', () => edit(row)),
          smallButton('删除', () => remove(row), 'btn-danger'),
        ],
      }],
    }));
  }
  async function edit(row) {
    const ok = await formDialog({
      title: row ? `修改${title}` : addLabel, fields, values: row || {},
      onSubmit: (v) => (row ? api.put(`${url}/${row.id}`, v) : api.post(url, v)),
    });
    if (ok) { toast('已保存', 'success'); load(); }
  }
  async function remove(row) {
    const yes = await confirmDialog({ title: `删除${title}`, message: `「${describe(row)}」将被删除。`, okText: '删除', danger: true });
    if (yes && await attempt(() => api.del(`${url}/${row.id}`), '已删除')) load();
  }
  load().catch((e) => fill(host, notice('bad', e.message)));
  return card(title, host, { sub, action: button(addLabel, () => edit(null), 'btn-sm btn-primary') });
}

function rulesTab() {
  return crudSection({
    title: '读者类型', sub: '不同类型的读者可借册数、借期和续借次数不同。续借在原应还日期上顺延一个借期。',
    addLabel: '新增类型', url: '/reader-types', describe: (t) => t.name,
    columns: [
      { title: '类型', render: (t) => h('span', { class: 'cell-main' }, t.name) },
      { title: '最多可借', cls: 'num', render: (t) => `${t.max_books} 册` },
      { title: '借期', cls: 'num', render: (t) => `${t.loan_days} 天` },
      { title: '可续借', cls: 'num', render: (t) => `${t.max_renewals} 次` },
      { title: '读者数', cls: 'num', render: (t) => t.reader_count },
    ],
    fields: [
      { name: 'name', label: '类型名称', required: true, maxLength: 20 },
      { name: 'max_books', label: '最多可借（册）', type: 'number', min: 0, required: true },
      { name: 'loan_days', label: '借期（天）', type: 'number', min: 1, required: true },
      { name: 'max_renewals', label: '可续借（次）', type: 'number', min: 0, required: true },
    ],
  });
}

function categoriesTab() {
  return crudSection({
    title: '图书分类', sub: '默认是《中国图书馆分类法》的 22 个基本大类，可以按需要增删。',
    addLabel: '新增分类', url: '/categories', describe: (c) => `${c.code} ${c.name}`,
    columns: [
      { title: '分类号', cls: 'mono', render: (c) => c.code },
      { title: '名称', render: (c) => c.name },
      { title: '图书种数', cls: 'num', render: (c) => c.book_count },
    ],
    fields: [
      { name: 'code', label: '分类号', required: true, maxLength: 20 },
      { name: 'name', label: '名称', required: true, maxLength: 60 },
    ],
  });
}

function paramsTab(ctx) {
  const host = h('div', {}, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
  api.get('/settings').then((values) => {
    const { form, error, read } = buildForm([
      { name: 'library_name', label: '图书馆名称', required: true, maxLength: 40 },
      { name: 'fine_per_day_cents', label: '逾期罚款（元/天）', type: 'money', required: true, hint: '每册每逾期一天的罚款' },
      { name: 'fine_cap_cents', label: '单册罚款上限（元）', type: 'money', required: true, hint: '填 0 表示不封顶' },
      { name: 'hold_days', label: '预约保留（天）', type: 'number', min: 1, max: 60, required: true, hint: '到书后为预约读者保留的天数，过期自动让给下一位' },
      { name: 'max_unpaid_cents', label: '欠款限额（元）', type: 'money', required: true, hint: '未缴罚款超过这个金额时不能借书、续借；填 0 表示有欠款就不能借' },
    ], values);
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, '保存');
    form.append(h('div', { class: 'form-row' }, h('span', { class: 'form-label' }), save));
    form.style.maxWidth = '560px';
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      error.textContent = '';
      let data;
      try { data = read(); } catch (err) { error.textContent = err.message; return; }
      save.disabled = true;
      try {
        await api.put('/settings', data);
        ctx.setLibraryName(data.library_name);
        toast('设置已保存', 'success');
      } catch (err) {
        error.textContent = err.message;
      } finally {
        save.disabled = false;
      }
    });
    fill(host, form);
  }).catch((e) => fill(host, notice('bad', e.message)));
  return card('系统参数', host, { sub: '修改后立即生效，只影响之后产生的罚款和预约。' });
}

function usersTab(ctx) {
  const host = h('div', {}, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
  const roleOptions = Object.entries(ROLE);
  async function load() {
    const { items } = await api.get('/users');
    fill(host, table({
      rows: items,
      columns: [
        { title: '姓名', render: (u) => [h('span', { class: 'cell-main' }, u.name), u.id === ctx.user.id ? h('span', { class: 'cell-sub' }, '  （我）') : null] },
        { title: '用户名', cls: 'mono', render: (u) => u.username },
        { title: '角色', render: (u) => ROLE[u.role] },
        { title: '状态', render: (u) => (u.active ? dot('可用', 'ok') : dot('已停用', 'mute')) },
        { title: '创建时间', render: (u) => minute(u.created_at) },
        { title: '', cls: 'actions', render: (u) => smallButton('修改', () => edit(u)) },
      ],
    }));
  }
  async function create() {
    const ok = await formDialog({
      title: '新增账号', submitText: '创建',
      fields: [
        { name: 'name', label: '姓名', required: true, maxLength: 32 },
        { name: 'username', label: '用户名', required: true, maxLength: 32 },
        { name: 'role', label: '角色', type: 'select', options: roleOptions, value: 'librarian', hint: '馆员可以办理借还、管理图书和读者；管理员还能改设置、管账号、减免罚款' },
        { name: 'password', label: '初始密码', type: 'password', required: true, hint: '至少 8 位，请告知本人后让其自行修改', autocomplete: 'new-password' },
      ],
      onSubmit: (v) => api.post('/users', v),
    });
    if (ok) { toast('账号已创建', 'success'); load(); }
  }
  async function edit(u) {
    const ok = await formDialog({
      title: `修改账号 ${u.username}`,
      fields: [
        { name: 'name', label: '姓名', required: true, maxLength: 32 },
        { name: 'role', label: '角色', type: 'select', options: roleOptions },
        { name: 'active', label: '账号可用（取消勾选即停用，停用后无法登录）', type: 'checkbox' },
        { name: 'password', label: '重置密码', type: 'password', hint: '留空表示不修改；至少 8 位', autocomplete: 'new-password' },
      ],
      values: { ...u, active: !!u.active },
      onSubmit: (v) => api.put(`/users/${u.id}`, v),
    });
    if (ok) { toast('已保存', 'success'); load(); }
  }
  load().catch((e) => fill(host, notice('bad', e.message)));
  return card('馆员账号', host, { sub: '每位馆员用自己的账号登录，操作日志会记下是谁办理的。', action: button('新增账号', create, 'btn-sm btn-primary') });
}

function logsTab() {
  let q = '';
  const list = listView({
    size: 30,
    fetchPage: (page, size) => api.get('/logs', { q, page, size }),
    empty: '没有日志',
    columns: [
      { title: '时间', cls: 'nowrap mono', render: (l) => l.created_at },
      { title: '经办人', cls: 'nowrap', render: (l) => l.operator || '—' },
      { title: '操作', cls: 'nowrap', render: (l) => h('span', { class: 'cell-main' }, l.action) },
      { title: '详情', render: (l) => l.detail },
    ],
  });
  list.reload();
  return card('操作日志', [h('div', { class: 'toolbar' }, searchBox('搜索操作、详情、经办人', (v) => { q = v; list.reload(true); })), list.el],
    { sub: '借还、修改、收款等操作都会留痕，不能删除。' });
}

// 读取用户选择的 CSV：优先按 UTF-8，解不出来再按 GBK（Excel 中文版另存的 CSV 常是 GBK）
async function readCsvFile(file) {
  const buffer = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    return new TextDecoder('gbk').decode(buffer);
  }
}

const TEMPLATE = 'ISBN,书名,作者,出版社,出版年,分类号,索书号,定价,复本数,馆藏位置\n9787000000000,示例书名,示例作者,示例出版社,2024,I,I247.5/1,39.80,2,二楼 文学区\n';

function dataTab() {
  const result = h('div');
  const fileInput = h('input', { type: 'file', accept: '.csv,text/csv', hidden: true });
  fileInput.addEventListener('change', async () => {
    const file = fileInput.files[0];
    fileInput.value = '';
    if (!file) return;
    fill(result, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
    try {
      const r = await api.post('/import/books', { text: await readCsvFile(file) });
      fill(result, 
        notice('info', `导入完成：新增 ${r.created} 种图书，入库 ${r.copies} 册。`),
        r.error_count ? notice('warn', `有 ${r.error_count} 行没有导入：`, r.errors.map((e) => h('div', {}, e))) : null);
    } catch (e) {
      fill(result, notice('bad', e.message));
    }
  });
  const templateUrl = URL.createObjectURL(new Blob(['﻿' + TEMPLATE], { type: 'text/csv' }));
  const link = (label, href, download) => h('a', { class: 'btn', href, download }, icon('download', 15), label);

  return h('div', { class: 'stack' },
    card('批量导入图书', [
      h('div', { class: 'row-gap' },
        h('button', { class: 'btn btn-primary', type: 'button', onclick: () => fileInput.click() }, icon('upload', 15), '选择 CSV 文件'),
        link('下载模板', templateUrl, '图书导入模板.csv'), fileInput),
      result,
    ], { sub: '第一行是表头，必须有「书名」列。ISBN 相同的行视为同一种书，只增加复本。' }),
    card('导出', h('div', { class: 'row-gap' },
      link('图书目录', '/api/export/books.csv', ''),
      link('读者名单', '/api/export/readers.csv', ''),
      link('全部借阅记录', '/api/export/loans.csv?status=all', '')),
    { sub: 'CSV 格式，可以直接用 Excel 打开。' }),
    card('备份', h('p', { class: 'summary-text', style: { marginTop: 0 } },
      '全部数据保存在程序目录下的 data/library.db 这一个文件里。停止程序后复制这个文件就是完整备份；换电脑时把它拷过去即可。')));
}

export async function render(ctx) {
  let tab = TABS.some((t) => t[0] === ctx.query.get('tab')) ? ctx.query.get('tab') : 'rules';
  const body = h('div');
  const views = { rules: rulesTab, categories: categoriesTab, params: paramsTab, users: usersTab, logs: logsTab, data: dataTab };
  const draw = () => fill(body, views[tab](ctx));
  draw();
  return h('div', { class: 'page' },
    pageHead('设置', '借阅规则、分类、账号和数据。'),
    h('div', { class: 'toolbar', style: { marginBottom: '16px' } }, segmented(TABS, tab, (t) => { tab = t; draw(); })),
    body);
}
