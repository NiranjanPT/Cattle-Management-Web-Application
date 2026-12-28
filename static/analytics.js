/* The admin's Analytics page (templates/analytics.html). One JSON request gives every number for the chosen period;
   the tiles, Needs attention and Top 5 are drawn at once, then Chart.js is loaded (only here) for the four charts.
   Texts come translated from the page; money in the Indian style (₹1,23,456). */
(() => {
  const root = document.getElementById('an');
  if (!root) return;
  const T = JSON.parse(document.getElementById('an-text').textContent);
  const $ = (sel, el = root) => el.querySelector(sel);
  const $$ = (sel, el = root) => [...el.querySelectorAll(sel)];
  const fill = (tpl, v) => tpl.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
  const nf0 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  const nf1 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 });
  const rupees = n => (n < 0 ? '-' : '') + '₹' + nf0.format(Math.abs(n));
  const litres = n => nf1.format(n) + ' L';
  const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const PERIODS = ['today', '7d', '30d', 'month', 'fy', 'year', 'custom'];
  const STAGES = ['milking', 'pregnant', 'dry', 'heifer', 'calf'];
  const KEY = 'analytics-period';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---- the chosen period, remembered in this browser (a private window may refuse: then the default)
  const saved = () => { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } };
  const remember = s => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { /* not kept: fine */ } };
  let state = saved();
  if (!state || !PERIODS.includes(state.period) || (state.period === 'custom' && !(state.from && state.to))) {
    state = { period: root.dataset.default };
  }

  let data = null, slice = null, herdMode = 'stage', seq = 0, chartLib = null;
  const charts = {};

  // the page fills the window under the header on a desktop (style.css .an-page)
  // everything above it counts: the menu, Back and the path, a message
  const fit = () => root.style.setProperty('--an-head', Math.ceil(root.getBoundingClientRect().top + window.scrollY) + 'px');
  fit();
  window.addEventListener('resize', fit);
  new ResizeObserver(fit).observe(document.body);
  if (document.fonts) document.fonts.ready.then(fit);

  // ---- period chips and the custom range
  const custom = $('.an-custom');
  const form = $('[data-custom]');
  function showChips() {
    $$('.an-chip[data-period]').forEach(c => {
      const on = c.dataset.period === state.period;
      if (c.tagName === 'BUTTON') c.setAttribute('aria-pressed', String(on));
      c.classList.toggle('on', on);
    });
    if (state.period === 'custom') { form.from.value = state.from; form.to.value = state.to; }
  }
  $$('button.an-chip[data-period]').forEach(b => b.addEventListener('click', () => {
    state = { period: b.dataset.period };
    remember(state);
    custom.open = false;
    load();
  }));
  form.addEventListener('submit', e => {
    e.preventDefault();
    if (!form.from.value || !form.to.value) { alertError(T.custom_bad); return; }
    state = { period: 'custom', from: form.from.value, to: form.to.value };
    remember(state);
    custom.open = false;
    load();
  });

  const errorBox = $('[data-error]');
  function alertError(text) { errorBox.textContent = text; errorBox.hidden = !text; }

  // ---- one request for everything
  async function load() {
    showChips();
    const mine = ++seq;
    root.classList.add('is-loading');
    const params = new URLSearchParams({ period: state.period });
    if (state.period === 'custom') { params.set('from', state.from); params.set('to', state.to); }
    try {
      const r = await fetch(root.dataset.url + '?' + params, { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      if (!r.ok || !(r.headers.get('Content-Type') || '').includes('json')) throw new Error(String(r.status));
      const d = await r.json();
      if (mine !== seq) return;  // another chip was chosen meanwhile
      data = d;
      slice = null;
      alertError('');
      render();
    } catch (e) {
      if (mine === seq) alertError(T.error);
    } finally {
      if (mine === seq) root.classList.remove('is-loading');
    }
  }

  // ---- tiles
  function sparkline(svg, values) {
    svg.innerHTML = '';
    if (!values || values.length < 2 || values.every(v => v === values[0] && v === 0)) return;
    const lo = Math.min(...values), hi = Math.max(...values), span = hi - lo || 1;
    const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${22 - ((v - lo) / span) * 20}`).join(' ');
    svg.innerHTML = `<polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round"/>`;
  }

  function changeText(el, c, prevText) {
    el.className = 'an-c';
    el.removeAttribute('title');
    if (!c) { el.textContent = ''; return; }
    if (c.dir === 'partial') {  // Today: the day isn't over, so no arrow and no colour
      el.classList.add('an-neutral');
      el.textContent = fill(T.yesterday, { x: prevText });
      return;
    }
    el.title = fill(T.prev, { range: data.prev_text, x: prevText });
    if (c.dir === 'new' || c.dir === 'flat') {
      el.classList.add('an-neutral');
      el.textContent = c.dir === 'new' ? T.new : T.no_change;
      return;
    }
    el.classList.add(c.good ? 'an-good' : 'an-bad');
    el.textContent = (c.dir === 'up' ? '▲ ' : '▼ ') + nf1.format(Math.abs(c.pct)) + '%';
  }

  function renderTiles() {
    const k = data.kpis;
    const text = {
      sales: [k.sales.fmt, fill(T.sales_sub, { m: k.sales.milk_fmt, s: k.sales.shop_fmt }), k.sales.prev_fmt],
      milk_sold: [k.milk_sold.fmt + ' L', fill(T.billed, { x: k.milk_sold.amount_fmt }), k.milk_sold.prev_fmt + ' L'],
      outstanding: [k.outstanding.fmt, '', k.outstanding.prev_fmt],
      // a sign only on a count above 0: "+2 new · 0 stopped", never "−0 stopped"
      customers: [k.customers.fmt, fill(T.customers_sub, { n: k.customers.started ? `+${k.customers.started}` : '0',
                                                           s: k.customers.stopped ? `−${k.customers.stopped}` : '0' }), k.customers.prev_fmt],
      produced: [k.produced.fmt + ' L', fill(T.per_cow, { x: k.produced.per_cow_fmt }), k.produced.prev_fmt + ' L'],
      herd: [k.herd.fmt, fill(T.herd_sub, { m: k.herd.milking, p: k.herd.pregnant, d: k.herd.dry, h: k.herd.heifer, c: k.herd.calf }), ''],
    };
    $$('.an-tile').forEach(tile => {
      const key = tile.dataset.kpi, kpi = k[key], [value, sub, prev] = text[key];
      tile.href = kpi.href;
      const v = $('[data-v]', tile);
      v.textContent = value;
      v.classList.remove('an-skel');
      const s = $('[data-s]', tile);
      s.textContent = sub;
      s.title = sub;  // the whole line when the tile is too narrow for it
      const c = $('[data-c]', tile);
      if (key === 'herd') {  // a count of today's herd: no history to compare with
        c.className = 'an-c an-neutral';
        c.textContent = kpi.added ? fill(T.added, { n: kpi.added }) : '';
      } else {
        changeText(c, kpi.change, prev);
      }
      sparkline($('[data-spark]', tile), kpi.spark);
    });
  }

  // ---- Needs attention: every kind with something waiting, never cut off
  function renderAttention() {
    const list = $('[data-attention]');
    list.innerHTML = '';
    data.attention.forEach(a => {
      const li = document.createElement('li');
      const link = document.createElement('a');
      link.href = a.href;
      link.className = 'an-att-' + a.key;
      const n = document.createElement('b');
      n.className = 'an-n';
      n.textContent = nf0.format(a.n);
      const label = document.createElement('span');
      label.textContent = T['att_' + a.key] + (a.amount_fmt ? ' · ' + a.amount_fmt : '');
      const go = document.createElement('span');
      go.setAttribute('aria-hidden', 'true');
      go.textContent = '›';
      link.append(n, label, go);
      li.append(link);
      list.append(li);
    });
    $('[data-clear]').hidden = data.attention.length > 0;
  }

  // ---- Top 5 strips (customers follow the product filter)
  function renderTop() {
    const fillList = (ol, rows, value, empty) => {
      ol.innerHTML = '';
      if (!rows.length) {
        const li = document.createElement('li');
        li.className = 'an-none';
        li.textContent = empty;
        ol.append(li);
        return;
      }
      rows.forEach(r => {
        const li = document.createElement('li');
        const a = document.createElement('a');
        a.href = r.href;
        const name = document.createElement('span');
        name.textContent = r.tag ? r.tag + (r.name ? ' ' + r.name : '') : r.name;
        const b = document.createElement('b');
        b.textContent = value(r);
        a.append(name, b);
        li.append(a);
        ol.append(li);
      });
    };
    const custs = slice ? (data.top.by_slice[slice] || []) : data.top.customers;
    fillList($('[data-top=customers]'), custs, r => rupees(r.amount), T.no_sales);
    fillList($('[data-top=cows]'), data.top.cows, r => litres(r.litres), T.no_milk);
  }

  function render() {
    renderTiles();
    renderAttention();
    renderTop();
    renderLegend();
    $('[data-range]').textContent = data.range_text;
    $('[data-updated]').textContent = fill(T.updated, {
      time: new Date().toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) });
    const unpriced = $('[data-unpriced]');
    unpriced.hidden = !data.unpriced;
    unpriced.textContent = data.unpriced ? fill(T.unpriced, { n: data.unpriced }) : '';
    if (!chartLib) {
      chartLib = new Promise((resolve, reject) => {
        if (window.Chart) { resolve(window.Chart); return; }
        const s = document.createElement('script');
        s.src = root.dataset.chartjs;
        s.integrity = root.dataset.sri;
        s.crossOrigin = 'anonymous';
        s.onload = () => (window.Chart ? resolve(window.Chart) : reject(new Error('no Chart')));
        s.onerror = reject;
        document.head.append(s);
      });
    }
    chartLib.then(drawCharts).catch(() => {
      chartLib = null;  // try again next time
      $$('[data-wait]').forEach(w => w.classList.remove('is-wait'));
      alertError(T.charts_failed);
    });
  }

  // ---- colours: the page's tokens (style.css --an-s1 ... --an-s6), in a fixed order; a slice keeps its colour
  const series = () => [1, 2, 3, 4, 5, 6].map(i => css('--an-s' + i));
  const sliceColour = key => series()[Math.max(0, data.charts.slices.findIndex(s => s.key === key)) % 6];

  function renderLegend() {
    const ul = $('[data-legend]');
    ul.innerHTML = '';
    const total = data.charts.slices.reduce((t, s) => t + s.amount, 0);
    data.charts.slices.filter(s => s.amount > 0).forEach(s => {
      const li = document.createElement('li');
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'an-leg';
      b.setAttribute('aria-pressed', String(slice === s.key));
      const sw = document.createElement('i');
      sw.style.background = sliceColour(s.key);
      const name = document.createElement('span');
      name.textContent = s.label;
      const v = document.createElement('b');
      v.textContent = rupees(s.amount) + (total ? ` · ${nf0.format((s.amount / total) * 100)}%` : '');
      b.append(sw, name, v);
      b.addEventListener('click', () => choose(s.key));
      li.append(b);
      ul.append(li);
    });
    const clear = $('[data-clear-filter]');
    const chosen = data.charts.slices.find(s => s.key === slice);
    clear.hidden = !chosen;
    $('[data-showing]').textContent = chosen ? fill(T.showing, { name: chosen.label }) : '';
  }
  $('[data-clear-filter]').addEventListener('click', () => choose(slice));

  function choose(key) {  // a slice filters the sales trend and the top customers; the same again shows all
    slice = slice === key ? null : key;
    renderLegend();
    renderTop();
    if (window.Chart && data) { drawTrend(); drawDonut(); }
  }

  // ---- the charts
  function base(Chart) {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 12;
    Chart.defaults.color = css('--muted');
    Chart.defaults.borderColor = css('--border');
    if (reduced) Chart.defaults.animation = false;
    else Chart.defaults.animation.duration = 250;  // only the length: the object also holds the easing
    Chart.defaults.maintainAspectRatio = false;
  }

  function place(name, cfg, empty) {
    const canvas = $(`canvas[data-chart=${name}]`);
    const box = canvas.parentElement;
    box.classList.remove('is-wait');
    $('.an-empty', box).hidden = !empty;
    canvas.hidden = empty;
    if (charts[name]) { charts[name].destroy(); delete charts[name]; }
    if (!empty) charts[name] = new window.Chart(canvas, cfg);
  }

  const money = { callback: v => rupees(v) };
  const tipMoney = ctx => `${ctx.dataset.label}: ${rupees(ctx.parsed.y)}`;

  function drawTrend() {
    const c = data.charts, labels = data.labels;
    const sum = keys => labels.map((_, i) => keys.reduce((t, k) => t + (c.trend[k] ? c.trend[k][i] : 0), 0));
    const keysOf = kind => c.slices.filter(s => s.kind === kind).map(s => s.key);
    const chosen = c.slices.find(s => s.key === slice);
    const bars = chosen
      ? [{ label: chosen.label, data: sum([chosen.key]), backgroundColor: sliceColour(chosen.key) }]
      : [{ label: T.milk, data: sum(keysOf('milk')), backgroundColor: css('--an-s1') },
         { label: T.shop, data: sum(keysOf('shop')), backgroundColor: css('--an-s2') }];
    bars.forEach(b => Object.assign(b, { type: 'bar', stack: 's', borderRadius: 3, borderSkipped: 'start',
                                         borderColor: css('--surface'), borderWidth: { top: 2 } }));
    const empty = bars.every(b => b.data.every(v => !v));
    const canvas = $('canvas[data-chart=trend]');
    canvas.setAttribute('aria-label', `${T.trend_label}. ${data.kpis.sales.fmt}`);
    place('trend', {
      type: 'bar',
      data: { labels, datasets: bars },
      options: {
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10 } },
          tooltip: { callbacks: { label: tipMoney } },
        },
        scales: {  // one axis, rupees: litres sold are in the Milk sold tile and in Milk produced vs sold
          x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 8 } },
          y: { stacked: true, beginAtZero: true, ticks: { ...money, maxTicksLimit: 5 } },
        },
      },
    }, empty);
  }

  function drawDonut() {
    const slices = data.charts.slices.filter(s => s.amount > 0);
    const canvas = $('canvas[data-chart=donut]');
    canvas.setAttribute('aria-label', `${T.donut_label}: ` + slices.map(s => `${s.label} ${rupees(s.amount)}`).join(', '));
    place('donut', {
      type: 'doughnut',
      data: {
        labels: slices.map(s => s.label),
        datasets: [{ data: slices.map(s => s.amount), borderColor: css('--surface'), borderWidth: 2,
                     backgroundColor: slices.map(s => sliceColour(s.key) + (slice && slice !== s.key ? '55' : '')),
                     hoverOffset: 4 }],
      },
      options: {
        cutout: '62%',
        plugins: { legend: { display: false },
                   tooltip: { callbacks: { label: ctx => `${ctx.label}: ${rupees(ctx.parsed)}` } } },
        onClick: (e, els) => { if (els.length) choose(slices[els[0].index].key); },
        onHover: (e, els) => { e.native.target.style.cursor = els.length ? 'pointer' : 'default'; },
      },
    }, !slices.length);
  }

  function drawHerd() {
    const h = data.charts.herd, labels = STAGES.map(k => T['stage_' + k]);
    const datasets = herdMode === 'stage'
      ? [{ label: T.stage_milking, data: STAGES.map(k => h.stages[k]), backgroundColor: css('--an-s1') }]
      : h.breeds.map((b, i) => ({ label: b.breed, data: STAGES.map(k => b[k]), backgroundColor: series()[i % 6] }));
    datasets.forEach(d => Object.assign(d, { borderRadius: 3, borderSkipped: 'start', borderColor: css('--surface'),
                                             borderWidth: herdMode === 'breed' ? { right: 2 } : 0, maxBarThickness: 26 }));
    const canvas = $('canvas[data-chart=herd]');
    // by breed the legend takes room, so the six stage names never overlap: on a wide chart (the one-screen
    // desktop) it goes to the right; on a narrow one it stays below and the box, and its card, grow with it
    const sideLegend = canvas.parentElement.clientWidth > 520;
    const grow = herdMode === 'breed' && !sideLegend;
    canvas.parentElement.style.minHeight = grow
      ? `${Math.max(190, STAGES.length * 34 + Math.ceil(h.breeds.length / 3) * 24 + 30)}px` : '';
    canvas.closest('.an-chart').classList.toggle('is-breed', grow);
    canvas.setAttribute('aria-label', `${T.herd_label}: ` + STAGES.map(k => `${T['stage_' + k]} ${h.stages[k]}`).join(', '));
    place('herd', {
      type: 'bar',
      data: { labels, datasets },
      options: {
        indexAxis: 'y',
        plugins: {
          legend: { display: herdMode === 'breed', position: sideLegend ? 'right' : 'bottom', labels: { boxWidth: 10, boxHeight: 10, padding: 10 } },
          tooltip: { callbacks: { label: ctx => `${herdMode === 'breed' ? ctx.dataset.label + ': ' : ''}${nf0.format(ctx.parsed.x)}` } },
        },
        scales: { x: { stacked: herdMode === 'breed', beginAtZero: true, ticks: { precision: 0, maxTicksLimit: 6 } },
                  y: { stacked: herdMode === 'breed', grid: { display: false }, ticks: { autoSkip: false } } },
        onClick: (e, els, chart) => {  // a bar (or its row) opens the cattle list filtered to that stage
          const hit = els.length ? els[0].index : chart.scales.y.getValueForPixel(e.y);
          if (hit != null && STAGES[hit]) window.location.href = h.links[STAGES[hit]];
        },
        onHover: (e, els) => { e.native.target.style.cursor = els.length ? 'pointer' : 'default'; },
      },
    }, data.kpis.herd.value === 0);
  }
  $$('[data-herd]').forEach(b => b.addEventListener('click', () => {
    herdMode = b.dataset.herd;
    $$('[data-herd]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    if (window.Chart && data) drawHerd();
  }));

  function drawGap() {
    const c = data.charts, labels = data.labels;
    const surplus = c.produced.map((p, i) => Math.round((p - c.sold[i]) * 10) / 10);
    const canvas = $('canvas[data-chart=gap]');
    canvas.setAttribute('aria-label', `${T.gap_label}. ${T.produced} ${data.kpis.produced.fmt} L, ${T.sold} ${data.kpis.milk_sold.fmt} L`);
    const bar = { type: 'bar', borderRadius: 3, borderSkipped: 'start', borderColor: css('--surface'), borderWidth: { left: 1, right: 1 } };
    place('gap', {
      data: {
        labels,
        datasets: [
          { ...bar, label: T.produced, data: c.produced, backgroundColor: css('--an-s3') },
          { ...bar, label: T.sold, data: c.sold, backgroundColor: css('--an-s1') },
          { type: 'line', label: T.surplus, data: surplus, borderColor: css('--text'), backgroundColor: css('--text'),
            borderDash: [4, 3], borderWidth: 2, pointRadius: labels.length > 31 ? 0 : 2, tension: 0.25 },
        ],
      },
      options: {
        interaction: { mode: 'index', intersect: false },
        plugins: { legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10 } },
                   tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${litres(ctx.parsed.y)}` } } },
        scales: { x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 8 } },
                  y: { ticks: { callback: v => nf1.format(v) + ' L', maxTicksLimit: 5 } } },
      },
    }, c.produced.every(v => !v) && c.sold.every(v => !v));
  }

  function drawCharts(Chart) {
    if (!data) return;
    base(Chart);
    drawTrend();
    drawDonut();
    drawHerd();
    drawGap();
  }

  // ---- phones: the charts scroll sideways, the dots show which one is in view and jump to one
  const strip = $('[data-charts]'), dots = $('[data-dots]');
  const cards = $$('.an-chart', strip);
  cards.forEach((card, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.tabIndex = -1;  // a visual aid: keyboard and screen reader users reach each chart in order
    b.setAttribute('aria-label', fill(T.chart, { n: i + 1, total: cards.length }));
    b.addEventListener('click', () => strip.scrollTo({ left: card.offsetLeft - strip.offsetLeft, behavior: reduced ? 'auto' : 'smooth' }));
    dots.append(b);
  });
  const markDot = () => {
    const i = Math.round(strip.scrollLeft / Math.max(1, strip.scrollWidth / cards.length));
    [...dots.children].forEach((d, n) => d.classList.toggle('on', n === Math.min(i, cards.length - 1)));
  };
  strip.addEventListener('scroll', markDot, { passive: true });
  markDot();

  $$('[data-wait]').forEach(w => w.classList.add('is-wait'));
  load();
})();
