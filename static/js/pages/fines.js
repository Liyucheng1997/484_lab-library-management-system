// 罚款：逾期、遗失、损坏产生的应收款；收款或减免。
import { api } from '../api.js';
import { payFine, waiveFine } from '../actions.js';
import { h, pageHead, card, listView, searchBox, segmented, yuan, statusDot, smallButton, minute, FINE_TYPE, FINE_STATUS } from '../ui.js';

const SUM_LABEL = { unpaid: '待收合计', paid: '已收合计', waived: '已减免合计', all: '合计' };

export async function render(ctx) {
  const filters = { status: 'unpaid', q: ctx.query.get('q') || '' };
  const isAdmin = ctx.user.role === 'admin';
  const total = h('div', { class: 'cell-sub', style: { fontSize: '13.5px' } });
  const act = (fn, row) => async () => { if (await fn(row)) { list.reload(); ctx.refreshBadges(); } };

  const list = listView({
    fetchPage: (page, size) => api.get('/fines', { ...filters, page, size }),
    empty: '没有符合条件的罚款记录',
    onData: (d) => { total.textContent = `${SUM_LABEL[filters.status]} ${yuan(d.sum_cents)}`; },
    columns: [
      { title: '读者', render: (f) => [h('div', { class: 'cell-main' }, f.reader_name), h('div', { class: 'cell-sub mono' }, f.card_no)] },
      { title: '说明', render: (f) => [h('div', {}, f.note), h('div', { class: 'cell-sub' }, FINE_TYPE[f.type])] },
      { title: '金额', cls: 'num', render: (f) => h('span', { class: 'cell-main' }, yuan(f.amount_cents)) },
      { title: '产生时间', cls: 'nowrap', render: (f) => minute(f.created_at) },
      { title: '状态', render: (f) => [statusDot(FINE_STATUS, f.status), f.settled_at ? h('div', { class: 'cell-sub' }, `${minute(f.settled_at)} · ${f.operator}`) : null] },
      { title: '', cls: 'actions', render: (f) => (f.status === 'unpaid' ? [
        smallButton('收款', act(payFine, f)),
        isAdmin ? smallButton('减免', act(waiveFine, f), 'btn-danger') : null,
      ] : null) },
    ],
  });

  const search = searchBox('搜索读者、证号、书名', (q) => { filters.q = q; list.reload(true); });
  search.querySelector('input').value = filters.q;
  list.reload();

  return h('div', { class: 'page' },
    pageHead('罚款', '逾期按天计罚，遗失按定价赔偿。未缴清罚款的读者不能借书。'),
    card(null, [
      h('div', { class: 'toolbar' },
        segmented([['unpaid', '未缴'], ['paid', '已缴'], ['waived', '已减免'], ['all', '全部']], 'unpaid', (s) => { filters.status = s; list.reload(true); }),
        search, h('span', { class: 'spacer' }), total),
      list.el,
    ]));
}
