// 借还台：扫码枪或键盘输入读者证号、图书条码，回车办理。
import { api } from '../api.js';
import { renewLoan, returnSummary } from '../actions.js';
import { fill, h, icon, card, pageHead, segmented, emptyState, notice, table, toast, yuan, initial,
  statusDot, loanStatus, smallButton, READER_STATUS,
} from '../ui.js';

function sessionLog(emptyText) {
  const list = h('div', {}, emptyState(emptyText));
  let empty = true;
  return {
    el: list,
    add(ok, title, ...lines) {
      if (empty) { fill(list); empty = false; }
      list.prepend(h('div', { class: 'session-item' },
        h('div', { class: 'session-mark' + (ok ? '' : ' bad') }, icon(ok ? 'check' : 'x', 14, 2.4)),
        h('div', {}, h('div', { class: 'cell-main' }, title), lines.map((l) => l && h('div', { class: 'cell-sub' }, l)))));
    },
  };
}

function bigInput(placeholder, label) {
  return h('input', { class: 'input input-lg', placeholder, 'aria-label': label, autocomplete: 'off', spellcheck: false });
}

// ---------- 借书 ----------

function borrowView(ctx) {
  let reader = null;
  const log = sessionLog('借出的图书会列在这里');
  const readerInput = bigInput('读者证号、姓名或电话', '读者');
  const barcodeInput = bigInput('图书条码', '图书条码');
  const readerHost = h('div');
  const error = h('div');
  const borrowBtn = h('button', { class: 'btn btn-primary', type: 'submit' }, '借出');

  function setEnabled() {
    barcodeInput.disabled = borrowBtn.disabled = !reader;
  }

  function drawReader() {
    if (!reader) { fill(readerHost); setEnabled(); return; }
    const r = reader;
    const warnings = [];
    if (r.status !== 'active') warnings.push(notice('bad', `读者证状态为「${READER_STATUS[r.status][0]}」，不能借书。`));
    if (r.expired) warnings.push(notice('bad', `读者证已于 ${r.expire_date} 过期，不能借书。`));
    if (r.overdue_loans) warnings.push(notice('bad', `有 ${r.overdue_loans} 册图书逾期未还，归还前不能再借。`));
    if (r.unpaid_cents) warnings.push(notice('warn', `有未缴罚款 ${yuan(r.unpaid_cents)}。`, ' ', h('a', { href: `#/fines?q=${encodeURIComponent(r.card_no)}` }, '去收款')));
    for (const v of r.reservations.filter((x) => x.status === 'ready')) {
      warnings.push(notice('info', `预约的《${v.title}》已到馆，条码 ${v.barcode}，保留至 ${v.expires_at}。`));
    }
    fill(readerHost, h('div', { class: 'reader-card' },
      h('div', { class: 'reader-top' },
        h('div', { class: 'avatar' }, initial(r.name)),
        h('div', { style: { flex: 1, minWidth: 0 } },
          h('div', { class: 'reader-name' }, r.name),
          h('div', { class: 'cell-sub' }, `${r.card_no} · ${r.type_name}`)),
        statusDot(READER_STATUS, r.status),
        h('button', { class: 'icon-btn', type: 'button', title: '换一位读者', 'aria-label': '换一位读者', onclick: () => { reader = null; drawReader(); readerInput.value = ''; readerInput.focus(); } }, icon('x', 15, 2))),
      h('div', { class: 'reader-facts' },
        fact('已借 / 可借', `${r.active_loans} / ${r.max_books}`, r.active_loans >= r.max_books),
        fact('借期', `${r.loan_days} 天`),
        fact('逾期', `${r.overdue_loans} 册`, r.overdue_loans > 0),
        fact('未缴罚款', yuan(r.unpaid_cents), r.unpaid_cents > 0),
        fact('有效期至', r.expire_date, r.expired)),
      warnings),
      r.loans.length ? h('div', {}, h('div', { class: 'section-title', style: { marginTop: '18px' } }, `在借图书（${r.loans.length}）`),
        table({
          rows: r.loans,
          columns: [
            { title: '书名', render: (l) => [h('div', { class: 'cell-main' }, l.title), h('div', { class: 'cell-sub mono' }, l.barcode)] },
            { title: '应还', cls: 'nowrap', render: (l) => l.due_date },
            { title: '状态', render: loanStatus },
            { title: '', cls: 'actions', render: (l) => smallButton('续借', async () => { if (await renewLoan(l)) loadReader(r.card_no); }) },
          ],
        })) : null);
    setEnabled();
  }

  function fact(label, value, bad) {
    return h('div', {}, h('div', { class: 'fact-label' }, label), h('div', { class: 'fact-value' + (bad ? ' bad' : '') }, value));
  }

  async function loadReader(q) {
    fill(error);
    try {
      const r = await api.get('/readers/lookup', { q });
      if (r.reader) {
        reader = r.reader;
        readerInput.value = reader.card_no;
        drawReader();
        barcodeInput.focus();
        return;
      }
      reader = null;
      drawReader();
      fill(readerHost, h('div', { class: 'reader-card' },
        h('div', { class: 'cell-sub', style: { marginBottom: '6px' } }, '找到多位读者，请选择：'),
        h('div', { class: 'pick-list' }, r.candidates.map((c) =>
          h('button', { class: 'pick', type: 'button', onclick: () => loadReader(c.card_no) },
            h('div', {}, h('div', { class: 'cell-main' }, c.name), h('div', { class: 'cell-sub' }, `${c.card_no} · ${c.type_name}${c.phone ? ' · ' + c.phone : ''}`)))))));
    } catch (e) {
      reader = null;
      drawReader();
      fill(error, notice('bad', e.message));
      readerInput.select();
    }
  }

  const readerForm = h('form', { class: 'desk-step' },
    h('div', { class: 'desk-label' }, '1  读者'),
    h('div', { class: 'desk-input' }, readerInput, h('button', { class: 'btn', type: 'submit' }, '查找')));
  readerForm.addEventListener('submit', (e) => {
    e.preventDefault();
    if (readerInput.value.trim()) loadReader(readerInput.value.trim());
  });

  const bookForm = h('form', { class: 'desk-step' },
    h('div', { class: 'desk-label' }, '2  图书'),
    h('div', { class: 'desk-input' }, barcodeInput, borrowBtn));
  bookForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const barcode = barcodeInput.value.trim();
    if (!reader || !barcode) return;
    fill(error);
    borrowBtn.disabled = true;
    try {
      const r = await api.post('/loans/borrow', { card_no: reader.card_no, barcode });
      log.add(true, `《${r.title}》`, `${r.reader_name} 借出 · 条码 ${r.barcode}`, `应还日期 ${r.due_date}`);
      toast(`借出成功，应还日期 ${r.due_date}`, 'success');
      barcodeInput.value = '';
      await loadReader(reader.card_no);
      ctx.refreshBadges();
    } catch (err) {
      fill(error, notice('bad', err.message));
      barcodeInput.select();
    } finally {
      setEnabled();
    }
  });

  setEnabled();
  const preset = ctx.query.get('card');
  if (preset) loadReader(preset);
  setTimeout(() => readerInput.focus());
  return h('div', { class: 'grid-desk' },
    card(null, [readerForm, readerHost, bookForm, error]),
    card('本次借出', log.el));
}

// ---------- 还书 ----------

function returnView(ctx) {
  let condition = 'normal';
  const log = sessionLog('归还的图书会列在这里');
  const barcodeInput = bigInput('图书条码', '图书条码');
  const feeInput = h('input', { class: 'input', type: 'number', min: 0, step: '0.01', placeholder: '0.00', 'aria-label': '赔偿金额（元）', style: { width: '120px' } });
  const feeRow = h('div', { class: 'row-gap', hidden: true }, h('span', { class: 'cell-sub' }, '赔偿金额（元）'), feeInput);
  const error = h('div');
  const submit = h('button', { class: 'btn btn-primary', type: 'submit' }, '归还');

  const form = h('form', { class: 'desk-step' },
    h('div', { class: 'desk-label' }, '图书条码'),
    h('div', { class: 'desk-input' }, barcodeInput, submit),
    h('div', { class: 'row-gap', style: { marginTop: '8px' } },
      h('span', { class: 'cell-sub' }, '图书状况'),
      segmented([['normal', '完好'], ['damaged', '损坏']], condition, (v) => { condition = v; feeRow.hidden = v !== 'damaged'; }),
      feeRow));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const barcode = barcodeInput.value.trim();
    if (!barcode) return;
    fill(error);
    const fee = condition === 'damaged' ? Math.round(Number(feeInput.value || 0) * 100) : 0;
    if (!Number.isFinite(fee) || fee < 0) { fill(error, notice('bad', '赔偿金额不正确')); return; }
    submit.disabled = true;
    try {
      const r = await api.post('/loans/return', { barcode, condition, damage_fee_cents: fee });
      log.add(true, `《${r.title}》`, `${r.reader_name}（${r.card_no}）归还 · 条码 ${r.barcode}`,
        r.overdue_days ? `逾期 ${r.overdue_days} 天` : null,
        r.fine_cents ? `产生罚款 ${yuan(r.fine_cents)}，可在「罚款」里收取` : null,
        condition === 'damaged' ? '已标记为损坏，不再流通' : null,
        r.hold ? `已为预约读者 ${r.hold.reader_name}（${r.hold.card_no}）保留至 ${r.hold.expires_at}，请放到预约架` : null);
      toast(returnSummary(r), 'success');
      if (r.hold) toast(`请放到预约架：${r.hold.reader_name} 已预约`, 'info');
      barcodeInput.value = '';
      feeInput.value = '';
      ctx.refreshBadges();
    } catch (err) {
      fill(error, notice('bad', err.message));
      barcodeInput.select();
    } finally {
      submit.disabled = false;
      barcodeInput.focus();
    }
  });
  setTimeout(() => barcodeInput.focus());
  return h('div', { class: 'grid-desk' }, card(null, [form, error]), card('本次归还', log.el));
}

export async function render(ctx) {
  let mode = ctx.query.get('mode') === 'return' ? 'return' : 'borrow';
  const body = h('div');
  const draw = () => fill(body, mode === 'borrow' ? borrowView(ctx) : returnView(ctx));
  draw();
  return h('div', { class: 'page' },
    pageHead('借还台', '用扫码枪或键盘输入，回车即可办理。',
      segmented([['borrow', '借书'], ['return', '还书']], mode, (m) => { mode = m; draw(); })),
    body);
}
