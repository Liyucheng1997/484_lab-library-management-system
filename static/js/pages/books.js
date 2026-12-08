// 图书：检索、编目、复本管理、预约队列。
import { api, qs } from '../api.js';
import { cancelReservation, reserveBook } from '../actions.js';
import { fill, h, icon, pageHead, card, listView, searchBox, table, openModal, formDialog, confirmDialog, attempt,
  toast, yuan, dot, statusDot, kv, button, smallButton, COPY_STATUS,
} from '../ui.js';

function bookFields(categories, creating) {
  const fields = [
    { name: 'title', label: '书名', required: true },
    { name: 'author', label: '作者' },
    { name: 'isbn', label: 'ISBN', maxLength: 20 },
    { name: 'publisher', label: '出版社' },
    { name: 'publish_year', label: '出版年', type: 'number', min: 1000 },
    { name: 'category_id', label: '分类', type: 'select', numeric: true, options: [['', '未分类'], ...categories.map((c) => [c.id, `${c.code}  ${c.name}`])] },
    { name: 'call_number', label: '索书号', maxLength: 40 },
    { name: 'price_cents', label: '定价（元）', type: 'money', hint: '读者遗失图书时按定价赔偿' },
  ];
  if (creating) {
    fields.push(
      { name: 'copies', label: '复本数', type: 'number', min: 0, max: 200, value: 1, hint: '入库几册；条码号自动生成' },
      { name: 'location', label: '馆藏位置', maxLength: 60, placeholder: '例如：二楼 文学区' });
  }
  fields.push({ name: 'summary', label: '简介', type: 'textarea', maxLength: 2000 });
  return fields;
}

function holdings(b) {
  if (!b.total_copies) return dot('无可流通复本', 'mute');
  if (b.available_copies) return dot(`在馆 ${b.available_copies} / ${b.total_copies}`, 'ok');
  return dot(b.waiting ? `全部借出 · ${b.waiting} 人排队` : `全部借出 / ${b.total_copies}`, 'warn');
}

export async function render(ctx) {
  const categories = (await api.get('/categories')).items;
  const filters = { q: ctx.query.get('q') || '', category_id: '', available: '' };

  const list = listView({
    fetchPage: (page, size) => api.get('/books', { ...filters, page, size }),
    empty: '没有找到图书',
    onRowClick: (b) => openBook(b.id),
    columns: [
      { title: '书名', render: (b) => [h('div', { class: 'cell-main' }, b.title), h('div', { class: 'cell-sub' }, [b.author, b.publisher, b.publish_year].filter(Boolean).join(' · ') || '—')] },
      { title: 'ISBN', cls: 'mono', render: (b) => b.isbn || '—' },
      { title: '分类', render: (b) => (b.category_code ? `${b.category_code} ${b.category_name.split('、')[0]}` : '—') },
      { title: '索书号', cls: 'mono', render: (b) => b.call_number || '—' },
      { title: '馆藏', render: holdings },
    ],
  });

  // ----- 图书详情 -----
  function openBook(id) {
    const body = h('div', {}, h('div', { class: 'empty' }, h('div', { class: 'spinner' })));
    const modal = openModal({ title: '图书详情', body, width: 780 });
    const changed = () => { load(); list.reload(); ctx.refreshBadges(); };

    async function load() {
      let b;
      try { b = await api.get(`/books/${id}`); } catch (e) { toast(e.message, 'error'); modal.close(); return; }
      const copyTable = table({
        rows: b.copies,
        empty: '还没有复本，点击「添加复本」入库',
        columns: [
          { title: '条码号', cls: 'mono', render: (c) => c.barcode },
          { title: '馆藏位置', render: (c) => c.location || '—' },
          { title: '状态', render: (c) => statusDot(COPY_STATUS, c.status) },
          { title: '借阅人 / 应还', render: (c) => (c.reader_name ? `${c.reader_name} · ${c.due_date}` : '—') },
          { title: '', cls: 'actions', render: (c) => [
            smallButton('修改', () => editCopy(c)),
            ['loaned', 'reserved'].includes(c.status) ? null : smallButton('删除', () => deleteCopy(c), 'btn-danger'),
          ] },
        ],
      });
      const queue = b.reservations.length ? [
        h('div', { class: 'section-title' }, `预约队列（${b.reservations.length}）`),
        table({
          rows: b.reservations,
          columns: [
            { title: '读者', render: (v) => `${v.reader_name} · ${v.card_no}` },
            { title: '预约时间', render: (v) => v.created_at.slice(0, 16) },
            { title: '状态', render: (v) => (v.status === 'ready' ? dot(`到书待取，保留至 ${v.expires_at}`, 'ok') : dot('排队中', 'info')) },
            { title: '', cls: 'actions', render: (v) => smallButton('取消', async () => { if (await cancelReservation({ ...v, title: b.title })) changed(); }, 'btn-danger') },
          ],
        }),
      ] : null;

      fill(body, 
        h('div', { style: { marginBottom: '16px' } },
          h('div', { style: { fontSize: '22px', fontWeight: 600, letterSpacing: '-0.02em' } }, b.title),
          h('div', { class: 'cell-sub', style: { fontSize: '14px' } }, b.author || '作者不详')),
        kv([
          ['ISBN', b.isbn], ['出版社', b.publisher], ['出版年', b.publish_year],
          ['分类', b.category_code ? `${b.category_code} ${b.category_name}` : ''], ['索书号', b.call_number], ['定价', yuan(b.price_cents)],
          ['馆藏', holdings(b)], ['累计借阅', `${b.loan_count} 次`],
        ]),
        b.summary ? h('p', { class: 'summary-text' }, b.summary) : null,
        h('div', { class: 'row-gap', style: { margin: '22px 0 8px' } },
          h('div', { class: 'section-title', style: { margin: 0 } }, `复本（${b.copies.length}）`),
          h('span', { class: 'spacer' }),
          smallButton('添加复本', () => addCopies(b))),
        copyTable,
        queue,
        h('div', { class: 'row-gap', style: { marginTop: '22px' } },
          button('删除图书', () => removeBook(b), 'btn-danger'),
          h('span', { class: 'spacer' }),
          h('a', { class: 'btn', href: `#/loans?q=${encodeURIComponent(b.title)}`, onclick: () => modal.close() }, '借阅记录'),
          b.total_copies && !b.available_copies ? button('预约', async () => { if (await reserveBook(b)) changed(); }) : null,
          button('编辑', () => editBook(b), 'btn-primary')));
    }

    async function editBook(b) {
      const ok = await formDialog({
        title: '编辑图书', width: 520, fields: bookFields(categories, false), values: b,
        onSubmit: (v) => api.put(`/books/${b.id}`, v),
      });
      if (ok) { toast('已保存', 'success'); changed(); }
    }

    async function removeBook(b) {
      const yes = await confirmDialog({ title: '删除图书', message: `《${b.title}》及其全部复本将被删除，不能恢复。`, okText: '删除', danger: true });
      if (yes && await attempt(() => api.del(`/books/${b.id}`), '图书已删除')) { modal.close(); list.reload(); }
    }

    async function addCopies(b) {
      const r = await formDialog({
        title: '添加复本',
        submitText: '入库',
        fields: [
          { name: 'count', label: '册数', type: 'number', min: 1, max: 200, value: 1 },
          { name: 'barcode', label: '条码号', maxLength: 40, hint: '留空则自动生成；填写时只入库这一册' },
          { name: 'location', label: '馆藏位置', maxLength: 60, value: b.copies[0]?.location || '' },
        ],
        onSubmit: (v) => api.post(`/books/${b.id}/copies`, v),
      });
      if (r) { toast(`已入库 ${r.barcodes.length} 册：${r.barcodes.join('、')}`, 'success'); changed(); }
    }

    async function editCopy(c) {
      const locked = ['loaned', 'reserved'].includes(c.status);
      const options = locked
        ? [[c.status, COPY_STATUS[c.status][0]]]
        : [['available', '在馆'], ['damaged', '损坏'], ['lost', '遗失'], ['withdrawn', '下架']];
      const ok = await formDialog({
        title: `复本 ${c.barcode}`,
        fields: [
          { name: 'location', label: '馆藏位置', maxLength: 60 },
          { name: 'status', label: '状态', type: 'select', options, disabled: locked, hint: locked ? '借出或预约保留中的复本不能直接改状态' : '下架、损坏、遗失的复本不参与流通' },
        ],
        values: c,
        onSubmit: (v) => api.put(`/copies/${c.id}`, v),
      });
      if (ok) { toast('已保存', 'success'); changed(); }
    }

    async function deleteCopy(c) {
      const yes = await confirmDialog({ title: '删除复本', message: `条码 ${c.barcode} 将被删除。`, okText: '删除', danger: true });
      if (yes && await attempt(() => api.del(`/copies/${c.id}`), '复本已删除')) changed();
    }

    load();
  }

  async function createBook() {
    const r = await formDialog({
      title: '新增图书', width: 520, submitText: '入库', fields: bookFields(categories, true),
      onSubmit: (v) => api.post('/books', v),
    });
    if (r) {
      toast(r.barcodes.length ? `已入库 ${r.barcodes.length} 册：${r.barcodes.join('、')}` : '图书已添加', 'success');
      list.reload(true);
    }
  }

  const search = searchBox('搜索书名、作者、ISBN、条码', (q) => { filters.q = q; list.reload(true); });
  search.querySelector('input').value = filters.q;
  const category = h('select', { class: 'input', 'aria-label': '按分类筛选' },
    h('option', { value: '' }, '全部分类'),
    categories.filter((c) => c.book_count).map((c) => h('option', { value: c.id }, `${c.code}  ${c.name.split('、')[0]}`)));
  category.addEventListener('change', () => { filters.category_id = category.value; list.reload(true); });
  const onlyAvailable = h('button', { class: 'chip', type: 'button', 'aria-pressed': 'false' }, '只看在馆');
  onlyAvailable.addEventListener('click', () => {
    filters.available = filters.available ? '' : '1';
    onlyAvailable.classList.toggle('active', !!filters.available);
    onlyAvailable.setAttribute('aria-pressed', String(!!filters.available));
    list.reload(true);
  });

  list.reload();
  const open = Number(ctx.query.get('open'));
  if (open) openBook(open);

  return h('div', { class: 'page' },
    pageHead('图书', '检索馆藏、编目入库、管理每一册复本。',
      h('a', { class: 'btn', href: '/api/export/books.csv' + qs({}), download: '' }, icon('download', 15), '导出'),
      h('button', { class: 'btn btn-primary', type: 'button', onclick: createBook }, icon('plus', 15, 2.2), '新增图书')),
    card(null, [h('div', { class: 'toolbar' }, search, category, onlyAvailable), list.el]));
}
