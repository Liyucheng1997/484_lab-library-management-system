// 读者：办证、修改、挂失 / 停用、注销，以及每位读者的借阅与罚款。
import { api } from '../api.js';
import { cancelReservation, lostLoan, payFine, renewLoan, returnLoan } from '../actions.js';
import { fill, h, icon, pageHead, card, listView, searchBox, segmented, table, openModal, formDialog, confirmDialog,
  attempt, toast, yuan, dot, statusDot, loanStatus, kv, button, smallButton, notice, day,
  READER_STATUS, FINE_TYPE, FINE_STATUS,
} from '../ui.js';

function localDate(offsetDays = 0) {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function readerFields(types, creating) {
  const fields = [
    { name: 'name', label: '姓名', required: true, maxLength: 40 },
    { name: 'card_no', label: '读者证号', maxLength: 30, required: !creating, hint: creating ? '留空则自动生成' : '补办新证时改成新证号' },
    { name: 'type_id', label: '读者类型', type: 'select', numeric: true, required: true, options: types.map((t) => [t.id, `${t.name}（${t.max_books} 册 / ${t.loan_days} 天）`]) },
    { name: 'gender', label: '性别', type: 'select', options: [['', '不填'], ['男', '男'], ['女', '女']] },
    { name: 'phone', label: '电话', maxLength: 30 },
    { name: 'email', label: '邮箱', maxLength: 80 },
    { name: 'expire_date', label: '有效期至', type: 'date', required: true },
  ];
  if (!creating) {
    fields.push({ name: 'status', label: '状态', type: 'select', options: Object.entries(READER_STATUS).map(([k, v]) => [k, v[0]]), hint: '挂失、停用、已注销的读者证不能借书' });
  }
  fields.push({ name: 'note', label: '备注', type: 'textarea', maxLength: 500, rows: 2 });
  return fields;
}

export async function render(ctx) {
  const types = (await api.get('/reader-types')).items;
  const filters = { q: ctx.query.get('q') || '', status: '', type_id: '' };

  const list = listView({
    fetchPage: (page, size) => api.get('/readers', { ...filters, page, size }),
    empty: '没有找到读者',
    onRowClick: (r) => openReader(r.id),
    columns: [
      { title: '姓名', render: (r) => [h('div', { class: 'cell-main' }, r.name), h('div', { class: 'cell-sub mono' }, r.card_no)] },
      { title: '类型', render: (r) => r.type_name },
      { title: '电话', cls: 'mono', render: (r) => r.phone || '—' },
      { title: '在借', cls: 'num', render: (r) => `${r.active_loans} / ${r.max_books}` },
      { title: '提醒', render: (r) => (r.overdue_loans ? dot(`逾期 ${r.overdue_loans} 册`, 'bad') : r.unpaid_cents ? dot(`欠款 ${yuan(r.unpaid_cents)}`, 'warn') : '—') },
      { title: '有效期至', cls: 'nowrap', render: (r) => r.expire_date },
      { title: '状态', render: (r) => statusDot(READER_STATUS, r.status) },
    ],
  });

  function openReader(id) {
    const body = h('div', {}, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
    const modal = openModal({ title: '读者详情', body, width: 800 });
    const changed = () => { load(); list.reload(); ctx.refreshBadges(); };

    async function load() {
      let r;
      try { r = await api.get(`/readers/${id}`); } catch (e) { toast(e.message, 'error'); modal.close(); return; }
      const act = (fn, row) => async () => { if (await fn(row)) changed(); };
      const sections = [];
      if (r.expired && r.status === 'active') sections.push(notice('bad', `读者证已于 ${r.expire_date} 过期。编辑有效期后即可继续借书。`));

      sections.push(h('div', { class: 'section-title' }, `在借图书（${r.loans.length}）`), table({
        rows: r.loans, empty: '当前没有在借图书',
        columns: [
          { title: '书名', render: (l) => [h('div', { class: 'cell-main' }, l.title), h('div', { class: 'cell-sub mono' }, l.barcode)] },
          { title: '借出', cls: 'nowrap', render: (l) => day(l.borrowed_at) },
          { title: '应还', cls: 'nowrap', render: (l) => l.due_date },
          { title: '状态', render: loanStatus },
          { title: '', cls: 'actions', render: (l) => [
            smallButton('续借', act(renewLoan, l)), smallButton('还书', act(returnLoan, l)),
            smallButton('遗失', act(lostLoan, l), 'btn-danger'),
          ] },
        ],
      }));

      if (r.reservations.length) {
        sections.push(h('div', { class: 'section-title' }, `预约（${r.reservations.length}）`), table({
          rows: r.reservations,
          columns: [
            { title: '书名', render: (v) => h('div', { class: 'cell-main' }, v.title) },
            { title: '预约时间', render: (v) => v.created_at.slice(0, 16) },
            { title: '状态', render: (v) => (v.status === 'ready' ? dot(`到书待取 ${v.barcode}，保留至 ${v.expires_at}`, 'ok') : dot('排队中', 'info')) },
            { title: '', cls: 'actions', render: (v) => smallButton('取消', act(cancelReservation, { ...v, reader_name: r.name }), 'btn-danger') },
          ],
        }));
      }
      if (r.fines.length) {
        sections.push(h('div', { class: 'section-title' }, '罚款'), table({
          rows: r.fines,
          columns: [
            { title: '说明', render: (f) => [h('div', { class: 'cell-main' }, f.note), h('div', { class: 'cell-sub' }, `${FINE_TYPE[f.type]} · ${day(f.created_at)}`)] },
            { title: '金额', cls: 'num', render: (f) => yuan(f.amount_cents) },
            { title: '状态', render: (f) => statusDot(FINE_STATUS, f.status) },
            { title: '', cls: 'actions', render: (f) => (f.status === 'unpaid' ? smallButton('收款', act(payFine, { ...f, reader_name: r.name })) : null) },
          ],
        }));
      }
      if (r.history.length) {
        sections.push(h('div', { class: 'section-title' }, '最近归还'), table({
          rows: r.history,
          columns: [
            { title: '书名', render: (l) => l.title },
            { title: '借出', cls: 'nowrap', render: (l) => day(l.borrowed_at) },
            { title: '归还', cls: 'nowrap', render: (l) => day(l.returned_at) },
            { title: '状态', render: loanStatus },
          ],
        }));
      }

      fill(body, 
        h('div', { class: 'row-gap', style: { marginBottom: '16px' } },
          h('div', { style: { fontSize: '22px', fontWeight: 600, letterSpacing: '-0.02em' } }, r.name),
          statusDot(READER_STATUS, r.status)),
        kv([
          ['读者证号', r.card_no], ['类型', r.type_name], ['性别', r.gender],
          ['电话', r.phone], ['邮箱', r.email], ['办证日期', r.registered_at],
          ['有效期至', r.expire_date], ['已借 / 可借', `${r.active_loans} / ${r.max_books}`], ['未缴罚款', yuan(r.unpaid_cents)],
        ]),
        r.note ? h('p', { class: 'summary-text' }, r.note) : null,
        h('div', { style: { marginTop: '20px' } }, sections),
        h('div', { class: 'row-gap', style: { marginTop: '22px' } },
          r.status !== 'closed' ? button('注销读者证', () => closeReader(r), 'btn-danger') : null,
          h('span', { class: 'spacer' }),
          r.status === 'active' ? h('a', { class: 'btn', href: `#/desk?card=${encodeURIComponent(r.card_no)}`, onclick: () => modal.close() }, '去借书') : null,
          button('编辑', () => editReader(r), 'btn-primary')));
    }

    async function editReader(r) {
      const ok = await formDialog({
        title: '编辑读者', width: 520, fields: readerFields(types, false), values: r,
        onSubmit: (v) => api.put(`/readers/${r.id}`, v),
      });
      if (ok) { toast('已保存', 'success'); changed(); }
    }

    async function closeReader(r) {
      const yes = await confirmDialog({
        title: '注销读者证',
        message: `${r.name}（${r.card_no}）注销后不能再借书。\n有借阅历史的读者会保留档案，从未借过书的会直接删除。`,
        okText: '注销', danger: true,
      });
      if (!yes) return;
      const res = await attempt(() => api.del(`/readers/${r.id}`), '读者证已注销');
      if (!res) return;
      if (res.removed) { modal.close(); list.reload(); } else changed();
    }

    load();
  }

  async function createReader() {
    const r = await formDialog({
      title: '办理读者证', width: 520, submitText: '办证', fields: readerFields(types, true),
      values: { expire_date: localDate(365) },
      onSubmit: (v) => api.post('/readers', v),
    });
    if (r) { toast(`办证成功，读者证号 ${r.card_no}`, 'success'); list.reload(true); }
  }

  const search = searchBox('搜索姓名、证号、电话', (q) => { filters.q = q; list.reload(true); });
  search.querySelector('input').value = filters.q;
  const type = h('select', { class: 'input', 'aria-label': '按读者类型筛选' },
    h('option', { value: '' }, '全部类型'), types.map((t) => h('option', { value: t.id }, t.name)));
  type.addEventListener('change', () => { filters.type_id = type.value; list.reload(true); });

  list.reload();
  return h('div', { class: 'page' },
    pageHead('读者', '办理读者证，查看每位读者的借阅、预约和罚款。',
      h('a', { class: 'btn', href: '/api/export/readers.csv', download: '' }, icon('download', 15), '导出'),
      h('button', { class: 'btn btn-primary', type: 'button', onclick: createReader }, icon('plus', 15, 2.2), '办理读者证')),
    card(null, [
      h('div', { class: 'toolbar' }, search, type,
        segmented([['', '全部'], ['active', '正常'], ['suspended', '停用'], ['lost', '挂失'], ['closed', '已注销']], '', (s) => { filters.status = s; list.reload(true); })),
      list.el,
    ]));
}
