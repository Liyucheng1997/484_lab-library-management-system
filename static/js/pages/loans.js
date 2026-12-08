// 借阅记录：在借、逾期、已还、遗失；可续借、还书、登记遗失。
import { api, qs } from '../api.js';
import { lostLoan, renewLoan, returnLoan } from '../actions.js';
import { h, icon, pageHead, card, listView, searchBox, segmented, yuan, loanStatus, smallButton, day } from '../ui.js';

const TABS = [['active', '在借'], ['overdue', '逾期'], ['returned', '已还'], ['lost', '遗失'], ['all', '全部']];

export async function render(ctx) {
  const wanted = ctx.query.get('status');
  const filters = { status: TABS.some((t) => t[0] === wanted) ? wanted : 'active', q: ctx.query.get('q') || '' };
  if (filters.q && !wanted) filters.status = 'all';
  const exportLink = h('a', { class: 'btn', download: '' }, icon('download', 15), '导出');
  const syncExport = () => { exportLink.href = '/api/export/loans.csv' + qs(filters); };

  const act = (fn, row) => async () => { if (await fn(row)) { list.reload(); ctx.refreshBadges(); } };
  const list = listView({
    fetchPage: (page, size) => api.get('/loans', { ...filters, page, size }),
    empty: '没有符合条件的借阅记录',
    columns: [
      { title: '图书', render: (l) => [h('div', { class: 'cell-main' }, l.title), h('div', { class: 'cell-sub mono' }, l.barcode)] },
      { title: '读者', render: (l) => [h('div', {}, l.reader_name), h('div', { class: 'cell-sub mono' }, l.card_no)] },
      { title: '借出', cls: 'nowrap', render: (l) => day(l.borrowed_at) },
      { title: '应还', cls: 'nowrap', render: (l) => l.due_date },
      { title: '归还', cls: 'nowrap', render: (l) => day(l.returned_at) },
      { title: '状态', render: (l) => [loanStatus(l), l.est_fine_cents ? h('div', { class: 'cell-sub' }, `预计罚款 ${yuan(l.est_fine_cents)}`) : null] },
      { title: '续借', cls: 'num', render: (l) => (l.renew_count ? `${l.renew_count} 次` : '—') },
      { title: '', cls: 'actions', render: (l) => (l.status === 'active' ? [
        smallButton('续借', act(renewLoan, l)), smallButton('还书', act(returnLoan, l)),
        smallButton('遗失', act(lostLoan, l), 'btn-danger'),
      ] : null) },
    ],
  });

  const search = searchBox('搜索书名、读者、证号、条码', (q) => { filters.q = q; syncExport(); list.reload(true); });
  search.querySelector('input').value = filters.q;
  syncExport();
  list.reload();

  return h('div', { class: 'page' },
    pageHead('借阅记录', '所有借出与归还的流水。逾期罚款在还书时自动计算。', exportLink,
      h('a', { class: 'btn btn-primary', href: '#/desk' }, '去借还台')),
    card(null, [
      h('div', { class: 'toolbar' },
        segmented(TABS, filters.status, (s) => { filters.status = s; syncExport(); list.reload(true); }), search),
      list.el,
    ]));
}
