// 预约：排队、到书待取、取消。
import { api } from '../api.js';
import { cancelReservation } from '../actions.js';
import { fill, h, icon, pageHead, card, listView, searchBox, segmented, openModal, toast, dot, smallButton, debounce, emptyState,
} from '../ui.js';

const CLOSED = { fulfilled: '已取书', cancelled: '已取消', expired: '过期未取' };

function status(v) {
  if (v.status === 'ready') return dot(`到书待取，保留至 ${v.expires_at}`, 'ok');
  if (v.status === 'waiting') return dot(`排队第 ${v.position} 位`, 'info');
  return dot(CLOSED[v.status] || v.status, 'mute');
}

// 新增预约：先搜书（只有全部借出的书才需要预约），再填读者证号
function newReservation(onDone) {
  let chosen = null;
  const results = h('div', { class: 'pick-list' }, h('div', { class: 'form-hint' }, '输入书名、作者或 ISBN 查找图书。'));
  const bookInput = h('input', { class: 'input', placeholder: '搜索图书', 'aria-label': '搜索图书', style: { width: '100%' } });
  const cardInput = h('input', { class: 'input', placeholder: '扫描或输入读者证号', 'aria-label': '读者证号', style: { width: '100%' } });
  const error = h('div', { class: 'form-error', role: 'alert' });
  const submit = h('button', { class: 'btn btn-primary', type: 'button' }, '预约');

  const search = debounce(async () => {
    const q = bookInput.value.trim();
    chosen = null;
    if (!q) { fill(results, h('div', { class: 'form-hint' }, '输入书名、作者或 ISBN 查找图书。')); return; }
    try {
      const data = await api.get('/books', { q, size: 8 });
      if (!data.items.length) { fill(results, emptyState('没有找到图书')); return; }
      const buttons = data.items.map((b) => {
        const canReserve = b.total_copies > 0 && b.available_copies === 0;
        const el = h('button', { class: 'pick', type: 'button', disabled: !canReserve },
          h('div', {}, h('div', { class: 'cell-main' }, b.title), h('div', { class: 'cell-sub' }, b.author || '—')),
          !b.total_copies ? dot('无可流通复本', 'mute') : b.available_copies ? dot('有在馆复本，可直接借', 'ok') : dot(`全部借出 · ${b.waiting} 人排队`, 'warn'));
        el.addEventListener('click', () => {
          chosen = b;
          buttons.forEach((x) => x.classList.toggle('active', x === el));
          cardInput.focus();
        });
        return el;
      });
      fill(results, ...buttons);
    } catch (e) {
      fill(results, emptyState(e.message, 'alert'));
    }
  });
  bookInput.addEventListener('input', search);

  async function send() {
    error.textContent = '';
    if (!chosen) { error.textContent = '请先选择要预约的图书'; return; }
    if (!cardInput.value.trim()) { error.textContent = '请填写读者证号'; cardInput.focus(); return; }
    submit.disabled = true;
    try {
      const r = await api.post('/reservations', { card_no: cardInput.value.trim(), book_id: chosen.id });
      modal.close();
      toast(`已为 ${r.reader_name} 预约《${r.title}》，排在第 ${r.position} 位`, 'success');
      onDone();
    } catch (e) {
      error.textContent = e.message;
    } finally {
      submit.disabled = false;
    }
  }
  submit.addEventListener('click', send);
  cardInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });

  const modal = openModal({
    title: '新增预约', width: 520,
    body: h('div', { class: 'form' },
      h('div', {}, h('div', { class: 'form-label', style: { marginBottom: '6px' } }, '图书'), bookInput),
      results,
      h('div', {}, h('div', { class: 'form-label', style: { marginBottom: '6px' } }, '读者证号'), cardInput),
      error),
    footer: [h('button', { class: 'btn', type: 'button', onclick: () => modal.close() }, '取消'), submit],
  });
}

export async function render(ctx) {
  const filters = { status: 'open', q: '' };
  const list = listView({
    fetchPage: (page, size) => api.get('/reservations', { ...filters, page, size }),
    empty: '没有预约记录',
    columns: [
      { title: '图书', render: (v) => [h('div', { class: 'cell-main' }, v.title), h('div', { class: 'cell-sub' }, v.author || '—')] },
      { title: '读者', render: (v) => [h('div', {}, v.reader_name), h('div', { class: 'cell-sub mono' }, v.card_no)] },
      { title: '预约时间', cls: 'nowrap', render: (v) => v.created_at.slice(0, 16) },
      { title: '状态', render: status },
      { title: '保留复本', cls: 'mono', render: (v) => (v.status === 'ready' ? v.barcode : '—') },
      { title: '', cls: 'actions', render: (v) => (['waiting', 'ready'].includes(v.status)
        ? smallButton('取消', async () => { if (await cancelReservation(v)) { list.reload(); ctx.refreshBadges(); } }, 'btn-danger') : null) },
    ],
  });
  list.reload();

  return h('div', { class: 'page' },
    pageHead('预约', '图书全部借出时，读者可以预约排队。有书归还会自动为排在最前的读者保留。',
      h('button', { class: 'btn btn-primary', type: 'button', onclick: () => newReservation(() => { list.reload(true); ctx.refreshBadges(); }) }, icon('plus', 15, 2.2), '新增预约')),
    card(null, [
      h('div', { class: 'toolbar' },
        segmented([['open', '进行中'], ['ready', '到书待取'], ['closed', '已结束']], 'open', (s) => { filters.status = s; list.reload(true); }),
        searchBox('搜索书名、读者、证号', (q) => { filters.q = q; list.reload(true); })),
      list.el,
    ]));
}
