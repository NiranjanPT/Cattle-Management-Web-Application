/* Small helpers for every page. Plain JavaScript; each page works without it too. */
document.addEventListener('DOMContentLoaded', () => {
  // ---- the menu: a ☰ button on phones opens and closes it
  const toggle = document.querySelector('.nav-toggle');
  const menu = document.getElementById('menu');
  if (toggle && menu) {
    const close = () => { menu.classList.remove('open'); toggle.setAttribute('aria-expanded', 'false'); };
    toggle.addEventListener('click', () => {
      const open = menu.classList.toggle('open');
      toggle.setAttribute('aria-expanded', String(open));
      if (open) { const first = menu.querySelector('a, summary'); if (first) first.focus(); }
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && menu.classList.contains('open')) { close(); toggle.focus(); }
    });
  }

  // ---- drop-down menus (Records, Shop, Add record, Reports): one open at a time; Escape or a click outside closes
  const menus = [...document.querySelectorAll('details.menu')];
  menus.forEach(d => d.addEventListener('toggle', () => {
    if (d.open) menus.forEach(o => { if (o !== d) o.open = false; });
  }));
  document.addEventListener('click', e => menus.forEach(d => { if (d.open && !d.contains(e.target)) d.open = false; }));
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    menus.forEach(d => { if (d.open) { d.open = false; d.querySelector('summary').focus(); } });
  });

  // ---- "← Back": the page above this one; for a page the app doesn't place, the browser's history
  document.querySelectorAll('a.back[data-history]').forEach(a => a.addEventListener('click', e => {
    if (history.length > 1 && document.referrer.startsWith(location.origin)) { e.preventDefault(); history.back(); }
  }));

  // ---- an order's status: Confirmed needs an expected delivery date, unless delivery is unavailable
  document.querySelectorAll('select[data-delivery]').forEach(status => {
    const box = document.getElementById(status.dataset.delivery);
    const date = box.querySelector('input[type=date]');
    const none = box.querySelector('input[type=checkbox]');
    const save = status.form.querySelector('.row-save');  // in the list: shown once the row has been changed
    const now = () => [status.value, date.value, none.checked].join();
    const saved = now();
    const sync = () => {
      const confirmed = status.value === 'Confirmed';
      box.hidden = !confirmed;
      date.closest('label').hidden = none.checked;
      date.required = confirmed && !none.checked;
      if (status.dataset.status) status.dataset.status = status.value;  // its colour
      if (save) save.classList.toggle('idle', now() === saved);
    };
    status.addEventListener('change', sync);
    none.addEventListener('change', sync);
    date.addEventListener('input', sync);
    sync();
  });

  // ---- the cattle form: a birth date picks its nakshatra (the moon at 6:00 AM IST, worked out by the server).
  // The drop-down follows the date while it is blank or still holds the date's own nakshatra; a choice made by hand stays.
  document.querySelectorAll('select[data-nakshatra-url]').forEach(sel => {
    const dob = sel.form.querySelector('input[name=dob]');
    const note = document.getElementById(sel.dataset.note);
    let calc = sel.dataset.calc || '';
    let asked = 0;
    const showNote = () => { note.hidden = !calc || sel.value !== calc; };
    sel.addEventListener('change', showNote);
    if (!dob) return;
    dob.addEventListener('change', async () => {
      const byHand = sel.value !== '' && sel.value !== calc;
      const mine = ++asked;
      let key = '';
      if (dob.value) {
        try {
          const r = await fetch(sel.dataset.nakshatraUrl + '?dob=' + encodeURIComponent(dob.value),
                                { headers: { Accept: 'application/json' } });
          if (r.ok) key = (await r.json()).key || '';
        } catch (e) { /* offline: the server works it out on Save if the box is left blank */ }
      }
      if (mine !== asked) return;  // the date changed again meanwhile
      calc = key;
      if (!byHand) sel.value = key;
      showNote();
    });
  });

  // ---- "Download PDF" / "Print" on the milk bill and the delivery list: the browser's print dialog, which can save
  // a PDF. The print style leaves out the menu and the buttons. Hidden without JavaScript.
  document.querySelectorAll('[data-print]').forEach(b => {
    b.hidden = false;
    b.addEventListener('click', () => window.print());
  });

  // ---- litres with − / +: half a litre a tap, kept within the box's min and max
  document.querySelectorAll('[data-stepper]').forEach(box => {
    const input = box.querySelector('input');
    box.querySelectorAll('[data-step]').forEach(b => b.addEventListener('click', () => {
      const step = parseFloat(input.step) || 0.5;
      const min = input.min === '' ? -Infinity : parseFloat(input.min);
      const max = input.max === '' ? Infinity : parseFloat(input.max);
      const next = Math.round(((parseFloat(input.value) || 0) + step * Number(b.dataset.step)) / step) * step;
      input.value = String(Math.min(max, Math.max(min, next)));
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }));
  });

  // milk: money as the server writes it (₹1,050.00), litres as 0.5 / 1 / 1.5, and {placeholders} in the
  // translated texts the pages hand over in data-t-* attributes
  const rupees = n => '₹' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const litres = n => String(n);
  const fill = (tpl, values) => tpl.replace(/\{(\w+)\}/g, (m, k) => (k in values ? values[k] : m));
  const cents = n => Math.round(n * 100) / 100;

  // ---- the milk subscribe form: each milk's price on the chosen first day (a milk with none can't be chosen),
  // the weekday boxes only for "Chosen weekdays", and the estimate: litres × price, per day and per month
  document.querySelectorAll('form[data-subscribe]').forEach(form => {
    const t = form.dataset, perMonth = JSON.parse(t.perMonth);
    const { qty, frequency, start_date: start } = form.elements;
    const radios = [...form.querySelectorAll('input[name=product_id]')];
    const weekdays = form.querySelector('[data-weekdays]');
    const out = form.querySelector('[data-estimate]');
    const button = form.querySelector('.actions button');
    const priceOn = (history, day) => history.reduce((p, [from, price]) => (from <= day ? parseFloat(price) : p), null);
    const sync = () => {
      const day = start.value || start.min;
      radios.forEach(r => {
        const p = priceOn(JSON.parse(r.dataset.prices), day);
        r.disabled = p === null;
        r.dataset.price = p === null ? '' : p;
        if (r.disabled) r.checked = false;
        r.closest('label').querySelector('[data-price-text]').textContent =
          p === null ? t.tNoprice : fill(t.tPrice, { price: rupees(p) });
      });
      if (!radios.some(r => r.checked)) { const first = radios.find(r => !r.disabled); if (first) first.checked = true; }
      weekdays.hidden = frequency.value !== 'weekdays';
      const chosen = radios.find(r => r.checked);
      button.disabled = !chosen;
      if (!chosen) { out.textContent = t.tChoose; return; }
      const price = parseFloat(chosen.dataset.price), q = parseFloat(qty.value) || 0;
      const n = frequency.value === 'weekdays'
        ? form.querySelectorAll('input[name=weekdays]:checked').length * 30 / 7 : perMonth[frequency.value] || 0;
      const each = cents(q * price);
      out.textContent = fill(frequency.value === 'daily' ? t.tDaily : t.tOther,
                             { qty: litres(q), price: rupees(price), amount: rupees(each), month: rupees(cents(each * n)) });
    };
    form.addEventListener('input', sync);
    form.addEventListener('change', sync);
    sync();
  });

  // ---- a milk month calendar, drawn from month.json into a [data-milk-cal] box: seven columns of day buttons, each
  // with its litres, icon and (wide screens) word; ‹ › load the next month. onDay(day, button): a day was tapped.
  // Used by My milk (the day dialog) and by the owner's customer sheet (read only: one line about the day).
  const span = (cls, text, hidden) => {
    const s = document.createElement('span');
    s.className = cls;
    s.textContent = text;
    if (hidden) s.setAttribute('aria-hidden', 'true');
    return s;
  };
  const drawMonth = (cal, { onDay, onRender } = {}) => {
    const grid = cal.querySelector('[data-cal-grid]');
    const status = cal.querySelector('[data-cal-status]');
    const title = cal.querySelector('[data-cal-title]');
    const moves = [...cal.querySelectorAll('[data-cal-move]')];
    const L = n => fill(cal.dataset.tLitres, { qty: litres(n) });
    const state = { month: null };
    const render = data => {
      state.month = data;
      title.textContent = data.title;
      grid.replaceChildren();
      for (let i = 0; i < data.lead; i++) grid.appendChild(span('mc blank', '', true));
      data.days.forEach(day => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = `mc st-${day.state}` + (day.today ? ' today' : '');
        b.setAttribute('aria-label', fill(cal.dataset.tCell, { day: day.title, qty: litres(day.qty), state: day.label }));
        if (day.today) b.setAttribute('aria-current', 'date');
        const word = day.state === 'normal' || day.state === 'none' ? '' : day.label;
        b.append(span('mc-d', day.day, true), span('mc-q', day.qty > 0 ? L(day.qty) : '', true),
                 span('mc-i', day.icon, true), span('mc-w', word, true));
        if (onDay) b.addEventListener('click', () => onDay(day, b));
        grid.appendChild(b);
      });
      moves.forEach(b => { b.hidden = !data[b.dataset.calMove]; });
      status.hidden = true;
      if (onRender) onRender(data);
    };
    const load = key => fetch(cal.dataset.milkCal + '?month=' + encodeURIComponent(key),
                              { headers: { Accept: 'application/json' } })
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(render)
      .catch(() => { status.hidden = false; status.textContent = cal.dataset.tError; });
    moves.forEach(b => b.addEventListener('click', () => {
      const key = state.month && state.month[b.dataset.calMove];
      if (key) load(key);
    }));
    // the first month may come with the page (My milk): drawn at once, no request; other months from month.json
    const first = cal.querySelector('script[data-cal-first]');
    let loaded;
    try {
      loaded = first ? Promise.resolve(render(JSON.parse(first.textContent))) : load(cal.dataset.month);
    } catch (err) {
      loaded = load(cal.dataset.month);
    }
    return { state, loaded, L };
  };

  // ---- My milk: the calendar, and a tapped day opens the day dialog, which shows the parts that apply: change
  // litres, pause, resume (coming days the customer can still change), report (the last days), or why the day is
  // fixed. Its forms are ordinary forms; the server checks every rule again.
  const cal = document.querySelector('[data-milk-cal]:not([data-readonly])');
  const dialog = document.getElementById('mday');
  if (cal && dialog && typeof dialog.showModal === 'function') {
    const T = dialog.dataset;
    const field = name => dialog.querySelector(`[data-f="${name}"]`);
    const show = (sel, on) => { const el = dialog.querySelector(sel); el.hidden = !on; return el; };
    const qtyBox = document.getElementById('mday-qty');
    let lastCell = null;

    const updateAmount = () => {
      const q = parseFloat(qtyBox.value) || 0;
      const rate = qtyBox.dataset.rate === '' ? null : parseFloat(qtyBox.dataset.rate);
      const regular = parseFloat(qtyBox.dataset.regular) || 0;
      field('amount').textContent = rate === null ? (q > 0 ? T.tNoprice : '')
        : fill(T.tAmount, { qty: litres(q), price: rupees(rate), amount: rupees(cents(q * rate)) });
      field('hint').textContent = q > regular ? (regular > 0 ? fill(T.tMore, { qty: litres(regular) }) : T.tOneoff)
        : (regular > 0 ? fill(T.tRegular, { qty: litres(regular) }) : '');
    };
    qtyBox.addEventListener('input', updateAmount);

    const openDay = (day, button) => {
      if (button) lastCell = button;
      document.getElementById('mday-title').textContent = day.title;
      dialog.querySelectorAll('[data-date]').forEach(i => { i.value = day.date; });
      dialog.querySelectorAll('[data-date-min]').forEach(i => { i.min = day.date; i.value = day.date; });
      const paused = day.pauses.length > 0;
      const farm = remark => (remark ? ' · ' + fill(T.tFarm, { remark }) : '');
      field('info').textContent = paused ? day.pauses.map(p => fill(T.tPaused, { dates: p.text })).join(' · ')
        : day.qty > 0 ? (day.amount_text ? fill(T.tGot, { qty: litres(day.qty), amount: day.amount_text })
                                         : fill(cal.dataset.tLitres, { qty: litres(day.qty) })) + ' · ' + day.label
        : day.label;
      show('[data-f="locked"]', !!day.locked).textContent = day.locked || '';
      const req = day.request, comp = day.complaint;
      show('[data-f="request"]', !!req).textContent =
        req ? fill(T.tAsked, { qty: litres(req.qty), status: req.status_label }) + farm(req.remark) : '';
      show('[data-f="complaint"]', !!comp).textContent =
        comp ? fill(T.tReport, { qty: litres(comp.qty), status: comp.label }) + farm(comp.remark) : '';
      const withdraw = show('[data-sec="withdraw"]', !!comp && comp.status === 'Open');
      if (comp) withdraw.action = withdraw.dataset.action.replace('/0/', '/' + comp.id + '/');
      const changing = day.editable && !paused;
      show('[data-sec="change"]', changing);
      show('[data-sec="pause"]', changing);
      if (changing) {
        qtyBox.value = req && req.status !== 'Declined' ? req.qty : day.qty;
        qtyBox.dataset.rate = day.rate === null ? '' : day.rate;
        qtyBox.dataset.regular = day.regular;
        field('regular-btn').hidden = !req;
        updateAmount();
      }
      show('[data-sec="resume"]', day.editable && paused);
      const report = show('[data-sec="report"]', day.reportable && !comp);
      if (day.reportable && !comp) {
        report.elements.day.value = report.elements.day.dataset.sid + ':' + day.date;
        report.elements.qty.max = Math.max(0, day.qty - 0.5);
        report.elements.qty.value = 0;
      }
      dialog.showModal();
    };
    dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });  // a tap outside the box
    dialog.addEventListener('close', () => { if (lastCell) lastCell.focus(); });

    const { state, loaded } = drawMonth(cal, {
      onDay: openDay,
      onRender: data => {  // forms come back to this month; the address keeps it (and drops ?day=)
        const here = cal.dataset.page + '&month=' + data.month;
        dialog.querySelectorAll('[data-back]').forEach(i => { i.value = here; });
        history.replaceState(null, '', here);
      },
    });
    loaded.then(() => {  // ?day=…: open that day (from the shop's "Tomorrow" line or the bill)
      const day = state.month && cal.dataset.open && state.month.days.find(d => d.date === cal.dataset.open);
      if (day) openDay(day);
    });
  }

  // ---- the farm's Milk page -------------------------------------------------------------------------------
  // a message for the inline buttons, read out by screen readers
  const toast = (() => {
    let box = null, timer = 0;
    return (text, ok) => {
      if (!box) {
        box = document.createElement('div');
        box.className = 'toast';
        box.setAttribute('role', 'status');
        box.setAttribute('aria-live', 'polite');
        document.body.appendChild(box);
      }
      box.textContent = text;
      box.classList.toggle('bad', !ok);
      box.hidden = false;
      clearTimeout(timer);
      timer = setTimeout(() => { box.hidden = true; }, 5000);
    };
  })();
  // the menu's red count (requests and reports waiting for the owner), after an answer; its screen-reader text too
  const setWaiting = (n, text) => {
    document.querySelectorAll('[data-milk-badge]').forEach(b => {
      if (!n) { b.remove(); return; }
      b.querySelector('[aria-hidden]').textContent = n;
      const said = b.querySelector('.sr-only');
      if (said && text) said.textContent = text;
    });
  };

  // ---- forms that ask first (form[data-confirm]). In the question {from} is the form's from_date and {last} the
  // day before it, written like the page's dates (data-months: the month names in the visitor's language). Runs
  // before the inline forms' own handler, so Cancel sends nothing. Without JavaScript the form is sent as it is.
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.dataset.confirm) return;
    let question = form.dataset.confirm;
    const day = form.elements.from_date && form.elements.from_date.value;
    if (day && form.dataset.months) {
      const months = JSON.parse(form.dataset.months);
      const from = new Date(day + 'T00:00:00');
      const last = new Date(from);
      last.setDate(from.getDate() - 1);
      const write = d => `${String(d.getDate()).padStart(2, '0')} ${months[d.getMonth()]} ${d.getFullYear()}`;
      question = question.replace('{from}', write(from)).replace('{last}', write(last));
    }
    if (!window.confirm(question)) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  }, true);

  // ---- forms that save (form[data-once], POST only): while one press is being sent, another is ignored, so a
  // double click can't send it twice. The form works again when the page comes back from the browser's Back
  // button, and an inline form when its answer has come (or failed, or took longer than 20 s). Registered after
  // the confirm question: a cancelled question stops the event before it gets here, so nothing is held.
  const sending = new WeakSet();
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute('data-once')) return;
    if (sending.has(form)) {
      e.preventDefault();
      e.stopImmediatePropagation();
      return;
    }
    sending.add(form);
  }, true);
  window.addEventListener('pageshow', e => {
    if (e.persisted) document.querySelectorAll('form[data-once]').forEach(f => sending.delete(f));
  });

  // ---- inline forms (form[data-inline]): sent without leaving the page; the server answers with JSON. Then the
  // row goes (data-inline-remove), shows a word (data-inline-done) or gets its new values ([data-cell] by name).
  // Without JavaScript they are ordinary forms that come back to the page.
  // Bound once per form: a sheet the server drew on the page (?open=) is bound with the page, then again when it
  // moves into the side sheet; two handlers would send the form twice (a payment recorded twice).
  const inline = form => !form.dataset.inlineBound && (form.dataset.inlineBound = '1') && form.addEventListener('submit', async e => {
    e.preventDefault();
    const body = new FormData(form);
    if (e.submitter && e.submitter.name) body.append(e.submitter.name, e.submitter.value);
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach(b => { b.disabled = true; });
    let answer;
    const stop = new AbortController();
    const slow = setTimeout(() => stop.abort(), 20000);  // the server gives up sooner (15 s): this is a last resort
    try {
      // getAttribute: buttons named "action" would hide the form's own .action property
      const r = await fetch(form.getAttribute('action'), { method: 'POST', body, headers: { Accept: 'application/json' },
                                                           signal: stop.signal });
      answer = await r.json();
    } catch (err) {
      answer = { ok: false, message: document.body.dataset.tNet };  // offline, too slow, or the session ended
    } finally {
      clearTimeout(slow);
      sending.delete(form);
    }
    buttons.forEach(b => { b.disabled = false; });
    toast(answer.message, answer.ok);
    // a form saved once (a payment): the next payment from it is a new one, whatever this answer was
    const newId = () => { if (answer.request_id && form.elements.request_id) form.elements.request_id.value = answer.request_id; };
    newId();
    if (!answer.ok) return;
    if ('waiting' in answer) setWaiting(answer.waiting, answer.waiting_text);
    const row = form.closest('[data-row]') || form.closest('.sheet, .sheet-inline') || document;
    Object.entries(answer.cells || {}).forEach(([name, text]) => {
      row.querySelectorAll(`[data-cell="${name}"]`).forEach(c => { c.textContent = text; });
    });
    Object.entries(answer.page_cells || {}).forEach(([name, text]) => {  // e.g. the Bills tab's totals
      document.querySelectorAll(`[data-cell="${name}"]`).forEach(c => { c.textContent = text; });
    });
    Object.entries(answer.page_html || {}).forEach(([name, html]) => {  // a line drawn by the server's template
      document.querySelectorAll(`[data-html="${name}"]`).forEach(c => { c.innerHTML = html; });
    });
    if ('exception' in answer && row.classList) {
      row.classList.toggle('exception', answer.exception);
      const undo = form.querySelector('[data-undo]');
      if (undo) undo.hidden = !answer.exception;
    }
    const box = form.closest('details');
    if (box) box.open = false;
    if (form.hasAttribute('data-inline-remove') && row !== document) {
      const list = row.closest('[data-answer-box]');
      row.remove();
      if (list) {
        const left = list.querySelectorAll('[data-row]').length;
        if (left) list.querySelector('[data-answer-count]').textContent = left; else list.remove();
      }
    } else if (form.dataset.inlineDone) {
      form.replaceWith(span('done', form.dataset.inlineDone));
    } else if (form.elements.amount) {
      form.reset();
      newId();  // reset() must not bring back the id already used
    }
  });
  document.querySelectorAll('form[data-inline]').forEach(inline);

  // ---- Customers: the search box hides the rows that don't match as you type
  document.querySelectorAll('input[data-filter]').forEach(input => {
    const table = document.getElementById(input.dataset.filter);
    const rows = [...table.querySelectorAll('tbody tr[data-search]')];
    const empty = table.parentElement.querySelector('[data-filter-empty]');
    input.addEventListener('input', () => {
      const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      let shown = 0;
      rows.forEach(r => {
        const on = words.every(w => r.dataset.search.includes(w));
        r.hidden = !on;
        shown += on ? 1 : 0;
      });
      if (empty) empty.hidden = shown > 0;
    });
  });

  // ---- Customers: a name opens the customer's sheet beside the table (loaded from its /panel address); its
  // calendar is the customer's own, read only: a tapped day is told in one line
  const sheet = document.getElementById('cust-sheet');
  if (sheet && typeof sheet.showModal === 'function') {
    const body = sheet.querySelector('[data-sheet-body]');
    let opener = null;
    const fillSheet = () => {
      body.querySelectorAll('form[data-inline]').forEach(inline);
      body.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => sheet.close()));
      const box = body.querySelector('[data-milk-cal][data-readonly]');
      if (box) {
        const line = box.querySelector('[data-cal-day]');
        const tools = drawMonth(box, {
          onDay: day => {
            const parts = [day.title, day.qty > 0 ? tools.L(day.qty) : '', day.label, day.amount_text || '',
                           day.request ? day.request.kind_label + ' ' + tools.L(day.request.qty) + ': ' + day.request.status_label : '',
                           day.complaint && day.complaint.label !== day.label ? day.complaint.label : ''];
            line.textContent = parts.filter(Boolean).join(' · ');
          },
        });
      }
      sheet.showModal();
    };
    const open = async (url, link) => {
      opener = link;
      try {
        const r = await fetch(url, { headers: { Accept: 'text/html' } });
        if (!r.ok) throw new Error(String(r.status));
        body.innerHTML = await r.text();
      } catch (e) {
        if (link) window.location = link.href;  // the page with the sheet on it instead
        return;
      }
      fillSheet();
    };
    document.querySelectorAll('a[data-panel]').forEach(a => a.addEventListener('click', e => {
      e.preventDefault();
      open(a.dataset.panel, a);
    }));
    sheet.addEventListener('click', e => { if (e.target === sheet) sheet.close(); });
    sheet.addEventListener('close', () => { if (opener) opener.focus(); });
    const inlined = document.querySelector('[data-sheet-inline]');  // ?open=: move the sheet the server drew aside
    if (inlined) {
      body.replaceChildren(...inlined.childNodes);
      inlined.remove();
      fillSheet();
    }
  }

  // ---- messages: put in again after loading, so screen readers announce them
  document.querySelectorAll('.flashes').forEach(box => {
    const html = box.innerHTML.trim();
    if (!html) return;
    box.innerHTML = '';
    setTimeout(() => { box.innerHTML = html; }, 150);
  });

  // ---- "Back to top", once the page has been scrolled a screen down
  const top = document.querySelector('.to-top');
  if (top) {
    const show = () => { top.hidden = window.scrollY < window.innerHeight * 0.8; };
    window.addEventListener('scroll', show, { passive: true });
    show();
    top.addEventListener('click', e => {
      e.preventDefault();
      window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      const skip = document.querySelector('.skip');
      if (skip) skip.focus({ preventScroll: true });
    });
  }

  // ---- tabs (the animal profile): one panel at a time; arrow keys move between tabs; the address keeps the tab
  document.querySelectorAll('[role=tablist]').forEach(list => {
    const tabs = [...list.querySelectorAll('[role=tab]')];
    const panel = t => document.getElementById(t.getAttribute('aria-controls'));
    const select = (tab, focus) => {
      tabs.forEach(t => {
        const on = t === tab;
        t.setAttribute('aria-selected', String(on));
        t.tabIndex = on ? 0 : -1;
        panel(t).hidden = !on;
      });
      if (focus) tab.focus();
    };
    list.classList.add('ready');
    tabs.forEach((t, i) => {
      t.addEventListener('click', e => {
        e.preventDefault();
        select(t, false);
        history.replaceState(null, '', '#' + t.getAttribute('aria-controls'));
      });
      t.addEventListener('keydown', e => {
        const moves = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 };
        if (!(e.key in moves)) return;
        e.preventDefault();
        const next = tabs[(moves[e.key] + tabs.length) % tabs.length];
        select(next, true);
        history.replaceState(null, '', '#' + next.getAttribute('aria-controls'));
      });
    });
    const fromHash = () => tabs.find(t => '#' + t.getAttribute('aria-controls') === location.hash);
    select(fromHash() || tabs[0], false);
    window.addEventListener('hashchange', () => { const t = fromHash(); if (t) select(t, false); });
  });
});
