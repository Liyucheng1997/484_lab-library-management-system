// 多个页面共用的流通操作：续借、还书、登记遗失、收罚款、预约。成功返回 true。
import { api } from './api.js';
import { attempt, confirmDialog, formDialog, toast, yuan } from './ui.js';

export async function renewLoan(loan) {
  const r = await attempt(() => api.post(`/loans/${loan.id}/renew`));
  if (!r) return false;
  toast(`已续借，新的应还日期是 ${r.due_date}`, 'success');
  return true;
}

export function returnSummary(r) {
  const parts = [`《${r.title}》已归还`];
  if (r.overdue_days) parts.push(`逾期 ${r.overdue_days} 天`);
  if (r.fine_cents) parts.push(`产生罚款 ${yuan(r.fine_cents)}`);
  return parts.join('，');
}

export async function returnLoan(loan) {
  const r = await attempt(() => api.post('/loans/return', { barcode: loan.barcode }));
  if (!r) return false;
  toast(returnSummary(r), 'success');
  if (r.hold) toast(`这册书已为预约读者 ${r.hold.reader_name} 保留`, 'info');
  return true;
}

export async function lostLoan(loan) {
  const yes = await confirmDialog({
    title: '登记遗失',
    message: `《${loan.title}》（${loan.barcode}）将标记为遗失，并按定价向读者收取赔偿。\n登记后不能撤销。`,
    okText: '登记遗失',
    danger: true,
  });
  if (!yes) return false;
  const r = await attempt(() => api.post(`/loans/${loan.id}/lost`));
  if (!r) return false;
  toast(r.fine_cents ? `已登记遗失，应赔 ${yuan(r.fine_cents)}` : '已登记遗失', 'success');
  return true;
}

export async function payFine(fine) {
  const yes = await confirmDialog({
    title: `收款 ${yuan(fine.amount_cents)}`,
    message: `确认已向${fine.reader_name ? ' ' + fine.reader_name + ' ' : '读者'}收到这笔罚款？\n${fine.note}`,
    okText: '确认收款',
  });
  if (!yes) return false;
  return !!(await attempt(() => api.post(`/fines/${fine.id}/pay`), '已收款'));
}

export async function waiveFine(fine) {
  const yes = await confirmDialog({
    title: `减免 ${yuan(fine.amount_cents)}`,
    message: `这笔罚款将不再向读者收取。\n${fine.note}`,
    okText: '减免',
    danger: true,
  });
  if (!yes) return false;
  return !!(await attempt(() => api.post(`/fines/${fine.id}/waive`), '已减免'));
}

export async function cancelReservation(res) {
  const yes = await confirmDialog({
    title: '取消预约',
    message: `取消 ${res.reader_name} 对《${res.title}》的预约？`,
    okText: '取消预约',
    danger: true,
  });
  if (!yes) return false;
  return !!(await attempt(() => api.post(`/reservations/${res.id}/cancel`), '预约已取消'));
}

// 已经知道是哪本书时，只需要问读者证号
export async function reserveBook(book) {
  const r = await formDialog({
    title: '预约图书',
    intro: `《${book.title}》目前没有在馆复本。预约后，有书归还时会按排队顺序为读者保留。`,
    submitText: '预约',
    fields: [{ name: 'card_no', label: '读者证号', required: true, placeholder: '扫描或输入读者证号' }],
    onSubmit: (v) => api.post('/reservations', { card_no: v.card_no, book_id: book.id }),
  });
  if (!r) return false;
  toast(`已为 ${r.reader_name} 预约，排在第 ${r.position} 位`, 'success');
  return true;
}
