// 概览：关键数字、借阅趋势、热门图书、馆藏分类、逾期与即将到期。
import { api } from '../api.js';
import { fill, h, svg, card, pageHead, segmented, emptyState, yuan, dot } from '../ui.js';

function stat(label, value, note, href) {
  return h('a', { class: 'card stat', href }, h('div', { class: 'stat-label' }, label),
    h('div', { class: 'stat-value' }, value), h('div', { class: 'stat-note' }, note));
}

// 把最大值向上取到好读的刻度（1、2、5 的倍数）
function niceMax(v) {
  if (v <= 4) return 4;
  const pow = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 4, 5, 8, 10]) if (v <= m * pow) return m * pow;
  return 10 * pow;
}

// 单序列折线图：细线 + 极淡面积，悬停 / 方向键显示十字线和数值
function trendChart(points, label) {
  const W = 720, H = 270, L = 30, R = 10, T = 12, B = 26;
  const max = niceMax(Math.max(...points.map((p) => p.value)));
  const x = (i) => L + (i * (W - L - R)) / Math.max(1, points.length - 1);
  const y = (v) => T + (1 - v / max) * (H - T - B);
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ');

  const root = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', tabindex: 0,
    'aria-label': `最近 ${points.length} 天每日${label}册数，合计 ${points.reduce((s, p) => s + p.value, 0)} 册。可用左右方向键逐日查看。` });
  for (let i = 0; i <= 4; i++) {
    const v = (max / 4) * i;
    root.append(svg('line', { class: 'grid', x1: L, x2: W - R, y1: y(v), y2: y(v) }));
    const t = svg('text', { class: 'axis', x: L - 8, y: y(v) + 4, 'text-anchor': 'end' });
    t.textContent = Number.isInteger(v) ? v : '';
    root.append(t);
  }
  const step = Math.ceil(points.length / 6);
  points.forEach((p, i) => {
    if ((points.length - 1 - i) % step) return;
    const t = svg('text', { class: 'axis', x: x(i), y: H - 6, 'text-anchor': i === points.length - 1 ? 'end' : 'middle' });
    t.textContent = p.date.slice(5);
    root.append(t);
  });
  root.append(
    svg('path', { class: 'area', d: `${line} L${x(points.length - 1)},${y(0)} L${x(0)},${y(0)} Z` }),
    svg('path', { class: 'line', d: line }));
  const cross = svg('line', { class: 'cross', y1: T, y2: y(0), visibility: 'hidden' });
  const marker = svg('circle', { class: 'pt', r: 4.5, visibility: 'hidden' });
  root.append(cross, marker);

  const tipValue = h('b');
  const tipLabel = h('span');
  const tip = h('div', { class: 'chart-tip' }, tipValue, tipLabel);
  const wrap = h('div', { class: 'chart' }, root, tip);

  let current = -1;
  function show(i) {
    current = Math.max(0, Math.min(points.length - 1, i));
    const p = points[current];
    const scale = root.clientWidth / W;
    cross.setAttribute('x1', x(current)); cross.setAttribute('x2', x(current));
    marker.setAttribute('cx', x(current)); marker.setAttribute('cy', y(p.value));
    cross.setAttribute('visibility', 'visible'); marker.setAttribute('visibility', 'visible');
    tipValue.textContent = `${p.value} 册`;
    tipLabel.textContent = `${p.date} ${label}`;
    const px = x(current) * scale;
    const left = px > root.clientWidth - 150 ? px - tip.offsetWidth - 12 : px + 12;
    tip.style.transform = `translate(${left}px, ${Math.max(0, y(p.value) * scale - 54)}px)`;
    tip.classList.add('show');
  }
  function hide() {
    current = -1;
    cross.setAttribute('visibility', 'hidden'); marker.setAttribute('visibility', 'hidden');
    tip.classList.remove('show');
  }
  root.addEventListener('pointermove', (e) => {
    const box = root.getBoundingClientRect();
    const vx = ((e.clientX - box.left) / box.width) * W;
    show(Math.round(((vx - L) / (W - L - R)) * (points.length - 1)));
  });
  root.addEventListener('pointerleave', hide);
  root.addEventListener('blur', hide);
  root.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    show(current < 0 ? points.length - 1 : current + (e.key === 'ArrowLeft' ? -1 : 1));
  });
  return wrap;
}

function barList(items, emptyText) {
  if (!items.length) return emptyState(emptyText);
  const max = Math.max(...items.map((i) => i.value));
  return h('div', { class: 'bars' }, items.map((item) =>
    h(item.href ? 'a' : 'div', { class: 'bar-row', href: item.href, title: `${item.label}：${item.value} ${item.unit}` },
      h('div', { class: 'bar-label' }, item.label, item.sub && h('small', {}, item.sub)),
      h('div', { class: 'bar-value' }, item.value),
      h('div', { class: 'bar-track' }, h('div', { class: 'bar-fill', style: { width: `${(item.value / max) * 100}%` } })))));
}

function loanList(items, emptyText, today) {
  if (!items.length) return emptyState(emptyText, 'check');
  return h('div', { class: 'mini-list' }, items.map((l) => {
    const days = Math.round((new Date(l.due_date) - new Date(today)) / 86400000);
    const status = days < 0 ? dot(`逾期 ${-days} 天`, 'bad') : dot(days === 0 ? '今天到期' : `${days} 天后到期`, 'warn');
    return h('div', { class: 'mini-row' },
      h('div', {}, h('div', { class: 'cell-main' }, l.title), h('div', { class: 'cell-sub' }, `${l.reader_name} · ${l.card_no}`)),
      status);
  }));
}

export async function render() {
  const d = await api.get('/dashboard');
  const c = d.counts;

  let metric = 'borrowed';
  const chartHost = h('div');
  const drawChart = () => fill(chartHost, trendChart(
    d.trend.map((t) => ({ date: t.date, value: t[metric] })), metric === 'borrowed' ? '借出' : '归还'));
  drawChart();

  const top6 = d.categories.slice(0, 6);
  const rest = d.categories.slice(6).reduce((s, x) => s + x.copies, 0);
  const cats = top6.map((x) => ({ label: x.name, sub: x.code, value: x.copies, unit: '册' }));
  if (rest) cats.push({ label: '其他分类', value: rest, unit: '册' });

  const weekday = '日一二三四五六'[new Date(d.today).getDay()];
  return h('div', { class: 'page' },
    pageHead('概览', `${d.today} 星期${weekday}，今天借出 ${c.today_borrowed} 册、归还 ${c.today_returned} 册。`,
      h('a', { class: 'btn btn-primary', href: '#/desk' }, '去借还台')),
    h('div', { class: 'stack' },
      h('div', { class: 'stat-grid' },
        stat('馆藏', c.copies, `${c.titles} 种图书`, '#/books'),
        stat('在借', c.loaned, `在馆可借 ${c.available} 册`, '#/loans?status=active'),
        stat('逾期未还', c.overdue, c.overdue ? '需要催还' : '没有逾期', '#/loans?status=overdue'),
        stat('待收罚款', yuan(c.unpaid_cents), '未缴合计', '#/fines'),
        stat('读者', c.readers, `预约排队 ${c.holds_waiting} · 待取 ${c.holds_ready}`, '#/readers')),
      h('div', { class: 'dash-grid' },
        card('借阅趋势', chartHost, {
          sub: `最近 ${d.trend.length} 天，每日${metric === 'borrowed' ? '借出' : '归还'}册数`,
          action: segmented([['borrowed', '借出'], ['returned', '归还']], metric, (m) => {
            metric = m;
            drawChart();
            chartHost.closest('.card').querySelector('.card-sub').textContent =
              `最近 ${d.trend.length} 天，每日${m === 'borrowed' ? '借出' : '归还'}册数`;
          }),
        }),
        card('热门图书', barList(d.popular.map((b) => ({
          label: b.title, sub: b.author, value: b.loans, unit: '次', href: `#/books?open=${b.id}`,
        })), '最近还没有借阅记录'), { sub: '最近 90 天借阅次数' })),
      h('div', { class: 'dash-grid' },
        h('div', { class: 'grid-2' },
          card('逾期未还', loanList(d.overdue, '没有逾期图书', d.today), {
            action: d.overdue.length ? h('a', { class: 'btn btn-sm btn-ghost', href: '#/loans?status=overdue' }, '查看全部') : null,
          }),
          card('即将到期', loanList(d.due_soon, '未来 3 天没有到期图书', d.today), { sub: '未来 3 天' })),
        card('馆藏分类', barList(cats, '还没有馆藏'), { sub: '可流通复本册数' }))));
}
