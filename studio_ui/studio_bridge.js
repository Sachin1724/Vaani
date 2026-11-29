(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Each page view gets its own scope: listeners added with on() and work registered with onLeave()
  // end when the router swaps to another page, so nothing from the old page keeps running.
  let scope = new AbortController();
  let leaving = [];
  const on = (target, type, fn, opts = {}) => target.addEventListener(type, fn, { ...opts, signal: scope.signal });
  const onLeave = fn => leaving.push(fn);
  function endPage() {
    listAudio.pause(); // whatever a list was playing stops when you change page
    leaving.forEach(fn => { try { fn(); } catch (_) {} });
    leaving = [];
    scope.abort();
    scope = new AbortController();
  }

  // Lists the app has already loaded, shown instantly on the next visit while a fresh copy loads
  const cache = {};
  const shellEl = $('.v-shell'), mainEl = $('.v-main');
  if (shellEl && mainEl) {
    const syncScrollFade = () => shellEl.classList.toggle('is-scrolled', mainEl.scrollTop > 6);
    mainEl.addEventListener('scroll', syncScrollFade, { passive: true });
    syncScrollFade();
  }

  // ---------- helpers ----------
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const initials = name => (String(name || '').trim().split(/\s+/).map(w => [...w][0] || '').join('').slice(0, 2) || '?').toUpperCase();
  const fmtTime = sec => { const s = Math.max(0, Math.round(sec || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
  const fmtDate = iso => { try { return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(iso + 'T00:00:00')); } catch (_) { return iso; } };
  const nf = n => new Intl.NumberFormat().format(n);
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (_) {} },
  };

  async function api(path, body) {
    const opts = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    let r;
    try { r = await fetch(path, opts); }
    catch (_) { throw new Error('The Studio server isn’t answering. Check that it’s still running, then try again.'); }
    if (r.status === 401) { location.replace('/login'); throw new Error('Signed out'); }
    const d = r.status === 204 ? {} : await r.json().catch(() => ({}));
    if (!r.ok || d.error) { const e = new Error(d.error || `Request failed (${r.status}). Try again.`); e.data = d; throw e; }
    return d;
  }

  function toast(msg, isErr) {
    let el = $('#v-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'v-toast'; el.className = 'v-toast out';
      el.setAttribute('role', 'status'); el.setAttribute('aria-live', 'polite');
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.toggle('err', !!isErr);
    el.classList.remove('out');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add('out'), 4000);
  }

  function bind(name, value) {
    $$(`[data-bind="${name}"]`).forEach(el => { el.textContent = value; });
    $$(`[data-bind-value="${name}"]`).forEach(el => { el.value = value; });
  }

  // One shared player for every play button in a list
  const listAudio = new Audio();
  let listBtn = null;
  function setPlayIcon(btn, playing) {
    if (!btn) return;
    btn.firstElementChild.textContent = playing ? 'pause' : 'play_arrow';
    if (btn.classList.contains('v-icon-btn')) btn.setAttribute('aria-label', (playing ? 'Pause ' : 'Play ') + (btn.dataset.label || ''));
    else btn.setAttribute('aria-pressed', String(playing));
  }
  function togglePlay(btn, url) {
    if (listBtn === btn && !listAudio.paused) { listAudio.pause(); return; }
    setPlayIcon(listBtn, false);
    listBtn = btn;
    if (listAudio.dataset.src !== url) { listAudio.src = url; listAudio.dataset.src = url; }
    listAudio.play().then(() => setPlayIcon(btn, true)).catch(() => toast('That recording could not be played.', true));
  }
  listAudio.addEventListener('pause', () => setPlayIcon(listBtn, false));
  listAudio.addEventListener('ended', () => setPlayIcon(listBtn, false));
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-play]');
    if (b) togglePlay(b, b.dataset.play);
  });

  const voiceUrl = id => `/enrolled/${encodeURIComponent(id)}.wav`;
  function playBtn(url, label) {
    return `<button class="v-icon-btn" type="button" data-play="${esc(url)}" data-label="${esc(label)}" aria-label="Play ${esc(label)}"><span class="ms" aria-hidden="true">play_arrow</span></button>`;
  }
  // A take is titled by what it says; takes made before text was saved fall back to the file name
  const takeTitle = t => t.text || t.name;
  const takeMeta = t => [t.speaker, fmtTime(t.sec), t.ago].filter(Boolean).join(' · ');
  function takeRow(t) {
    return `<div class="v-row" data-search="${esc([t.text, t.speaker, t.name].join(' ').toLowerCase())}">
      ${playBtn(t.url, takeTitle(t))}
      <div class="v-row-main"><b ${t.text ? 'lang="or"' : ''}>${esc(takeTitle(t))}</b><span class="tnum">${esc(takeMeta(t))}</span></div>
      <div class="v-row-actions"><a class="v-icon-btn" href="${esc(t.url)}" download="${esc(t.name)}" aria-label="Download ${esc(t.name)}"><span class="ms" aria-hidden="true">download</span></a></div>
    </div>`;
  }
  function voiceRow(s) {
    return `<div class="v-row" data-search="${esc((s.name + ' ' + s.id).toLowerCase())}">
      ${printHtml(s)}
      <div class="v-row-main"><b>${esc(s.name)}</b><span>${esc(voiceLabels(s).join(' • ') || s.ref_text || s.id)}</span></div>
      <div class="v-row-actions">
        ${playBtn(voiceUrl(s.id), s.name)}
        <a class="v-btn" href="/studio?speaker=${encodeURIComponent(s.id)}">Use</a>
      </div>
    </div>`;
  }
  function empty(el, text, actionHtml) {
    el.innerHTML = `<div class="v-empty"><span>${esc(text)}</span>${actionHtml || ''}</div>`;
  }

  // ---------- shell: notch nav (desktop), island + drawer (below 1280px), account menu ----------
  const notchNav = $('#v-notch-nav'), pill = notchNav && $('.v-notch-pill', notchNav);
  // Marks the current page in both navs, moves the pill, and names the page on the island
  function markNav() {
    const here = location.pathname === '/' ? '/studio' : location.pathname;
    $$('#v-notch-nav a, .v-drawer-list a').forEach(a => {
      if (a.getAttribute('href') === here) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    syncPill();
    const cur = $('.v-drawer-list a[aria-current="page"]'), icon = $('#v-island-icon'), label = $('#v-island-label');
    if (icon) {
      icon.textContent = cur ? cur.querySelector('.ms').textContent : 'menu';
      label.textContent = cur ? cur.textContent.replace(cur.querySelector('.ms').textContent, '').trim() : 'Menu';
    }
  }

  // The active pill sits behind the current link
  function syncPill() {
    const cur = notchNav && $('a[aria-current="page"]', notchNav);
    if (!pill) return;
    if (!cur || !cur.offsetWidth) { pill.style.opacity = '0'; return; }
    pill.style.width = `${cur.offsetWidth}px`;
    pill.style.transform = `translateX(${cur.offsetLeft}px)`;
    pill.style.opacity = '1';
  }
  if (notchNav) {
    document.fonts?.ready.then(syncPill); // label widths change once Inter and the icon font load
    addEventListener('resize', syncPill);
  }

  // Island: shows the current page, opens a drawer with every page
  const island = $('#v-island'), drawer = $('#v-drawer'), trigger = $('#v-island-trigger'), scrim = $('#v-scrim');
  let setDrawer = () => {};
  if (island) {
    drawer.inert = true;
    setDrawer = (open, refocus) => {
      island.classList.toggle('open', open);
      trigger.setAttribute('aria-expanded', String(open));
      drawer.inert = !open;
      scrim.hidden = !open;
      if (open) $('.v-drawer-list a', drawer).focus();
      else if (refocus) trigger.focus();
    };
    trigger.addEventListener('click', () => setDrawer(!island.classList.contains('open'), false));
    scrim.addEventListener('click', () => setDrawer(false, false));
    document.addEventListener('pointerdown', e => { if (island.classList.contains('open') && !island.contains(e.target)) setDrawer(false, false); });
    document.addEventListener('keydown', e => {
      if (!island.classList.contains('open')) return;
      if (e.key === 'Escape') { e.preventDefault(); setDrawer(false, true); return; }
      const links = $$('.v-drawer-list a', drawer), i = links.indexOf(document.activeElement);
      const d = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (d && i > -1) { e.preventDefault(); links[(i + d + links.length) % links.length].focus(); }
    });
    // Leaving the compact layout with the drawer open must not strand the scrim
    matchMedia('(min-width: 1280px)').addEventListener('change', ev => { if (ev.matches) setDrawer(false, false); });
  }

  // Account menu, opened from the avatar in the right notch or the island
  const accMenu = $('#v-account-menu');
  let accOpener = null;
  function closeMenu(refocus) {
    if (!accMenu || accMenu.hidden) return;
    accMenu.hidden = true;
    accOpener?.setAttribute('aria-expanded', 'false');
    if (refocus) accOpener?.focus();
  }
  $$('[data-account]').forEach(b => b.addEventListener('click', e => {
    e.stopPropagation();
    if (!accMenu.hidden && accOpener === b) return closeMenu(false);
    closeMenu(false);
    accOpener = b;
    accMenu.hidden = false;
    b.setAttribute('aria-expanded', 'true');
    accMenu.querySelector('[role="menuitem"]').focus();
  }));
  if (accMenu) {
    document.addEventListener('click', e => { if (!accMenu.contains(e.target)) closeMenu(false); });
    document.addEventListener('keydown', e => {
      if (accMenu.hidden) return;
      if (e.key === 'Escape') { closeMenu(true); return; }
      const items = $$('[role="menuitem"]', accMenu), i = items.indexOf(document.activeElement);
      const d = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (d) { e.preventDefault(); items[(i + d + items.length) % items.length].focus(); }
    });
  }
  document.addEventListener('click', async e => {
    if (!e.target.closest('[data-action="logout"]')) return;
    try { await api('/api/logout', {}); } catch (_) {}
    location.replace('/login');
  });

  let me = null;
  function applyMe() {
    if (!me) return;
    bind('user-name', me.name); bind('user-email', me.email);
    bind('initials', initials(me.name)); bind('user-created', fmtDate(me.created));
  }
  const meReady = api('/api/me').then(d => { me = d.user; applyMe(); return me; }).catch(() => null);

  function applyCredits(c) {
      bind('free-left', `${c.free_remaining} / ${c.free_limit}`);
      $$('[data-bind="free-meter"]').forEach(i => { i.style.width = `${Math.round(100 * c.free_remaining / c.free_limit)}%`; });
      bind('reset-note', `Refills ${fmtDate(c.reset_date_iso)}`);
      bind('paid', nf(c.paid_credits));
      bind('paid-note', c.paid_credits ? `+${nf(c.paid_credits)} paid` : '');
      bind('total-generated', nf(c.total_generated));
      bind('free-used-of', `${c.free_used} of ${c.free_limit}`);
      $$('[data-bind="used-meter"]').forEach(i => { i.style.width = `${Math.round(100 * c.free_used / c.free_limit)}%`; });
      bind('reset-long', `Refills to ${c.free_limit} on ${fmtDate(c.reset_date_iso)}, in ${c.days_until_reset} ${c.days_until_reset === 1 ? 'day' : 'days'}`);
      bind('total-available', nf(c.total_available));
      bind('free-remaining', String(c.free_remaining));
      bind('free-limit', String(c.free_limit));
      bind('used-pct', `${Math.round(100 * c.free_used / c.free_limit)}% used (${c.free_used} of ${c.free_limit})`);
      bind('left-words', `${c.free_remaining} ${c.free_remaining === 1 ? 'paragraph' : 'paragraphs'} left`);
      bind('cycle-ends', `Cycle ends ${fmtDate(c.reset_date_iso)}`);
      bind('plan-quota', `${c.free_limit} paragraphs every 30 days`);
      bind('generated-long', `${nf(c.total_generated)} ${c.total_generated === 1 ? 'take' : 'takes'} generated on this computer`);
      bind('generated-note', `· ${nf(c.total_generated)} ${c.total_generated === 1 ? 'take' : 'takes'} generated all time`);
      bind('available-split', `${c.free_remaining} free + ${nf(c.paid_credits)} paid`);
  }
  async function loadCredits() {
    try {
      const c = await api('/api/credits');
      window.__vaaniCredits = c;
      applyCredits(c);
      document.dispatchEvent(new CustomEvent('vaani:credits', { detail: c }));
      return c;
    } catch (_) { return null; }
  }
  loadCredits();

  const getSpeakers = () => api('/api/speakers').then(d => (cache.speakers = d));
  const getTakes = () => api('/api/takes').then(d => (cache.takes = d));

  // Loading, error (with retry) and empty states for any list the page fetches
  // Skeletons (port of shadcn/ui Skeleton): placeholders shaped like what is coming, so the layout
  // does not jump when data lands. Hidden from screen readers, which hear the visually hidden status instead.
  const SK = (cls, style = '') => `<span class="v-skel ${cls}" style="${style}"></span>`;
  function skeleton(el, what) {
    let shape;
    if (el.classList.contains('v-grid')) {
      shape = Array.from({ length: 4 }, () => `<div class="v-card v-voice-card v-skel-card">
        <div class="v-voice-head">${SK('circle', 'width:44px;height:44px')}<div class="v-skel-lines">${SK('', 'width:70%')}${SK('', 'width:45%')}</div></div>
        <div class="v-row-actions">${SK('pill', 'width:96px')}${SK('pill', 'width:96px')}</div></div>`).join('');
    } else if (el.id === 'voice-picker') {
      shape = SK('', 'display:block;height:44px;border-radius:8px');
    } else {
      shape = Array.from({ length: 4 }, (_, i) => `<div class="v-row">${SK('circle', 'width:36px;height:36px')}
        <div class="v-skel-lines" style="flex:1">${SK('', `width:${[62, 48, 70, 54][i]}%`)}${SK('', 'width:28%')}</div>${SK('circle', 'width:28px;height:28px')}</div>`).join('');
    }
    el.innerHTML = `<span class="v-sr" role="status">Loading ${esc(what)}…</span><div aria-hidden="true" style="display:contents">${shape}</div>`;
  }

  // With a cache key, a list seen before renders at once from memory, then quietly updates if the
  // server's copy differs. Only a first visit shows the skeleton.
  async function loadList(el, opts) {
    const { what, key, fetch: fetcher, render, emptyText, emptyAction } = opts;
    const show = data => { if (!data.length) empty(el, emptyText, emptyAction); else { render(data); fillPrints(el); } };
    const cached = key && cache[key];
    if (cached) show(cached);
    else { el.setAttribute('aria-busy', 'true'); skeleton(el, what); }
    try {
      const data = await fetcher();
      el.removeAttribute('aria-busy');
      if (!el.isConnected) return data; // the page changed while this was loading
      if (!cached || JSON.stringify(cached) !== JSON.stringify(data)) show(data);
      return data;
    } catch (err) {
      el.removeAttribute('aria-busy');
      if (cached) return cached; // keep what is on screen; the next visit tries again
      el.innerHTML = `<div class="v-empty" role="alert"><span>Couldn’t load ${esc(what)}. ${esc(err.message)}</span><button class="v-btn" type="button">Try again</button></div>`;
      el.querySelector('button').onclick = () => loadList(el, opts);
      return null;
    }
  }

  // ---------- pages ----------
  const pages = {
    async overview() {
      meReady.then(u => {
        if (!u) return;
        const h = new Date().getHours();
        $('#greeting').textContent = `${h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'}, ${u.name.split(' ')[0]}`;
      });
      const quota = c => {
        $('#quota-line').textContent = `${c.free_remaining} of ${c.free_limit} free paragraphs left, refills ${fmtDate(c.reset_date_iso)}` +
          (c.paid_credits ? `. ${nf(c.paid_credits)} paid paragraphs in reserve.` : '.');
      };
      if (window.__vaaniCredits) quota(window.__vaaniCredits);
      on(document, 'vaani:credits', e => quota(e.detail));

      const takesP = getTakes();
      const seenTakes = cache.takes;
      const resume = $('#resume');
      const draft = (store.get('vaani.draft') || '').trim();
      const showResume = takes => {
        resume.removeAttribute('aria-busy');
        if (draft) {
          resume.innerHTML = `<div class="v-resume-body">
            <h2 class="v-h2" id="resume-h">Your draft</h2>
            <p class="v-resume-text" lang="or">${esc(draft)}</p>
            <span class="faint tnum">${nf(draft.length)} characters, about ${Math.max(1, Math.round(draft.length / 12))}s of speech</span>
          </div>
          <a class="v-btn primary" href="/studio">Continue in Text to Speech</a>`;
        } else if (takes && takes[0]) {
          const t = takes[0];
          resume.innerHTML = `<div class="v-resume-body">
            <h2 class="v-h2" id="resume-h">Latest take</h2>
            <div class="v-resume-take">${playBtn(t.url, t.name).replace('v-icon-btn', 'v-icon-btn filled')}
              <span class="v-row-main"><b ${t.text ? 'lang="or"' : ''}>${esc(takeTitle(t))}</b><span class="tnum">${esc(takeMeta(t))}</span></span></div>
          </div>
          <div class="v-row-actions"><a class="v-btn" href="${esc(t.url)}" download="${esc(t.name)}">Download WAV</a></div>`;
        } else {
          resume.innerHTML = `<div class="v-resume-body">
            <h2 class="v-h2" id="resume-h">Start with one paragraph</h2>
            <p class="muted">Write or paste Odia text, pick a voice, and Vaani reads it aloud as a WAV you can download.</p>
          </div>
          <a class="v-btn primary" href="/studio">Write your first paragraph</a>`;
        }
      };
      if (seenTakes) showResume(seenTakes);
      takesP.then(t => { if (resume.isConnected && JSON.stringify(t) !== JSON.stringify(seenTakes)) showResume(t); }, () => { if (!seenTakes) showResume(null); });

      loadList($('#recent-takes'), {
        what: 'your takes', key: 'takes', fetch: () => takesP, render: d => { $('#recent-takes').innerHTML = d.slice(0, 5).map(takeRow).join(''); },
        emptyText: 'No takes yet. Each paragraph you generate is saved here.', emptyAction: '<a class="v-btn" href="/studio">Open Text to Speech</a>',
      });
      loadList($('#voice-list'), {
        what: 'your voices', key: 'speakers', fetch: getSpeakers, render: d => { $('#voice-list').innerHTML = d.slice(0, 5).map(voiceRow).join(''); },
        emptyText: 'No voices yet. Record 10 to 30 seconds of speech to add one.', emptyAction: '<a class="v-btn" href="/voices#add">Add a voice</a>',
      });
    },

    async history() {
      const list = $('#take-list');
      await loadList(list, {
        what: 'your takes', key: 'takes', fetch: getTakes,
        render: d => { list.innerHTML = d.map(takeRow).join(''); wireSearch($('#search'), list, '.v-row', 'No takes match that search.'); },
        emptyText: 'No takes yet. Each paragraph you generate in Text to Speech is saved here.',
        emptyAction: '<a class="v-btn primary" href="/studio">Open Text to Speech</a>',
      });
    },

    async library() {
      const grid = $('#voice-grid');
      await loadList(grid, {
        what: 'voices', key: 'speakers', fetch: getSpeakers,
        emptyText: 'No voices yet. Record 10 to 30 seconds of speech to add the first one.',
        emptyAction: '<a class="v-btn primary" href="/voices#add">Add a voice</a>',
        render: d => {
          grid.innerHTML = d.map(s => `
            <article class="v-card v-voice-card" data-search="${esc([s.name, s.id, ...voiceLabels(s)].join(' ').toLowerCase())}">
              <div class="v-voice-head">
                ${printHtml(s, 'lg')}
                <div class="v-row-main"><b>${esc(s.name)}</b><span>${esc(voiceLabels(s).join(' • ') || s.id)}</span></div>
              </div>
              ${s.ref_text ? `<p class="v-voice-quote" lang="or">${esc(s.ref_text)}</p>` : ''}
              <div class="v-row-actions">
                <button class="v-btn" type="button" data-play="${esc(voiceUrl(s.id))}" data-label="${esc(s.name)}"><span class="ms sm" aria-hidden="true">play_arrow</span>Preview</button>
                <a class="v-btn primary" href="/studio?speaker=${encodeURIComponent(s.id)}">Use voice</a>
              </div>
            </article>`).join('');
          wireSearch($('#search'), grid, 'article', 'No voices match that search.');
        },
      });
    },

    async voices() {
      const list = $('#voice-list');
      initEnrollForm();
      const d = await loadList(list, {
        what: 'your voices', key: 'speakers', fetch: getSpeakers, render: v => { list.innerHTML = v.map(voiceRow).join(''); },
        emptyText: 'No voices yet. Add your first one below.',
      });
      if (d) $('#voice-count').textContent = `(${d.length})`;
    },

    async billing() {
      const buy = $('#buy-btn'), radios = $$('#packs [role="radio"]');
      let sel = radios.find(r => r.getAttribute('aria-checked') === 'true') || radios[0];
      const summary = () => {
        const n = +sel.dataset.n, c = window.__vaaniCredits;
        $('#order-chip').textContent = `${nf(n)} paragraphs`;
        $('#order-amount').textContent = `₹${nf(+sel.dataset.price)}`;
        $('#order-after').textContent = c ? `You’ll have ${nf(c.total_available + n)} paragraphs available` : ' ';
        buy.lastElementChild.textContent = `Add ${nf(n)} paragraphs`;
      };
      const pick = b => {
        sel = b;
        radios.forEach(x => { x.setAttribute('aria-checked', String(x === b)); x.tabIndex = x === b ? 0 : -1; });
        summary();
      };
      radios.forEach((b, i) => {
        b.onclick = () => pick(b);
        b.onkeydown = e => {
          const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
          if (d) { e.preventDefault(); const n = radios[(i + d + radios.length) % radios.length]; pick(n); n.focus(); }
        };
      });
      pick(sel);
      on(document, 'vaani:credits', summary);
      buy.onclick = async () => {
        buy.disabled = true;
        buy.lastElementChild.textContent = 'Adding…';
        try {
          const r = await api('/api/topup', { pack: sel.dataset.pack });
          await loadCredits();
          toast(`Added ${nf(r.added)} paragraphs. You now have ${nf(r.credits.total_available)} available.`);
        } catch (err) { toast(err.message, true); }
        finally { buy.disabled = false; summary(); }
      };

      const list = $('#usage-list');
      loadList(list, {
        what: 'recent usage', key: 'takes', fetch: getTakes,
        emptyText: 'No paragraphs used yet.', emptyAction: '<a class="v-btn primary" href="/studio">Write a paragraph</a>',
        render: takes => { list.innerHTML = takes.slice(0, 8).map(t => `<div class="v-row">
        <span class="v-initials" aria-hidden="true"><span class="ms sm">graphic_eq</span></span>
        <div class="v-row-main"><b ${t.text ? 'lang="or"' : ''}>${esc(takeTitle(t))}</b><span class="tnum">${esc(takeMeta(t))}</span></div>
        <span class="faint tnum">1 paragraph</span>
      </div>`).join(''); },
      });
    },

    async developers() {
      getSpeakers().then(s => { if (s[0]) bind('first-voice', s[0].id); }, () => {});
      on(document, 'click', async e => {
        const copy = e.target.closest('[data-copy]');
        if (copy) {
          try { await navigator.clipboard.writeText(copy.parentElement.querySelector('pre').textContent); toast('Copied.'); }
          catch (_) { toast('Copy failed. Select the code and copy it by hand.', true); }
        }
        const tryB = e.target.closest('[data-try]');
        if (tryB) {
          const out = $('#try-out');
          out.hidden = false;
          out.querySelector('pre').textContent = 'Loading…';
          try { out.querySelector('pre').textContent = JSON.stringify(await api(tryB.dataset.try), null, 2); }
          catch (err) { out.querySelector('pre').textContent = err.message; }
        }
      });
    },

    async settings() {
      const voiceSel = $('#default-voice'), langSel = $('#default-lang'), saved = $('#defaults-saved');
      let speakers = cache.speakers;
      if (!speakers) {
        voiceSel.innerHTML = '<option value="">Loading voices…</option>';
        voiceSel.disabled = true;
        try { speakers = await getSpeakers(); }
        catch (e) { voiceSel.innerHTML = '<option value="">Couldn’t load voices. Reload the page to try again.</option>'; }
      }
      if (speakers) {
        voiceSel.innerHTML = speakers.length
          ? speakers.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')
          : '<option value="">No voices enrolled yet</option>';
        voiceSel.disabled = !speakers.length;
      }
      if (store.get('vaani.voice')) voiceSel.value = store.get('vaani.voice');
      langSel.value = store.get('vaani.lang') || 'ory';
      const save = () => { store.set('vaani.voice', voiceSel.value); store.set('vaani.lang', langSel.value); saved.textContent = 'Saved.'; };
      voiceSel.onchange = save; langSel.onchange = save;

      const form = $('#pw-form'), err = $('#pw-error'), btn = $('#pw-btn');
      form.onsubmit = async e => {
        e.preventDefault();
        err.hidden = true;
        const cur = $('#pw-current'), nw = $('#pw-new');
        if (!cur.value) { err.textContent = 'Enter your current password.'; err.hidden = false; return cur.focus(); }
        if (nw.value.length < 8) { err.textContent = 'Use a new password of at least 8 characters.'; err.hidden = false; return nw.focus(); }
        btn.disabled = true; btn.textContent = 'Updating…';
        try {
          await api('/api/password', { current: cur.value, new: nw.value });
          form.reset(); toast('Password updated.');
        } catch (ex) { err.textContent = ex.message; err.hidden = false; }
        finally { btn.disabled = false; btn.textContent = 'Update password'; }
      };
    },

    studio: initStudio,
  };

  function wireSearch(input, container, itemSel, emptyText) {
    if (!input) return;
    let note = null;
    input.addEventListener('input', () => {
      const q = input.value.trim().toLowerCase();
      let shown = 0;
      $$(itemSel, container).forEach(el => { const ok = !q || el.dataset.search.includes(q); el.hidden = !ok; shown += ok; });
      if (!note) { note = document.createElement('div'); note.className = 'v-empty'; note.textContent = emptyText; container.appendChild(note); }
      note.hidden = shown > 0;
    });
  }

  // ---------- My Voices: record or upload, then enroll ----------
  function initEnrollForm() {
    const form = $('#enroll-form');
    const recBtn = $('#rec-btn'), upBtn = $('#upload-btn'), fileInp = $('#file-input');
    const status = $('#rec-status'), preview = $('#rec-preview'), saveBtn = $('#save-btn');
    const nameInp = $('#voice-name'), textInp = $('#voice-text'), consent = $('#consent');
    let wavB64 = null, rec = null, tick = null;
    onLeave(() => { // leaving mid-recording releases the microphone
      clearInterval(tick);
      if (rec) { rec.proc.disconnect(); rec.src.disconnect(); rec.stream.getTracks().forEach(t => t.stop()); rec.ctx.close(); rec = null; }
    });

    const b64 = u8 => { let bin = ''; for (let i = 0; i < u8.length; i += 8192) bin += String.fromCharCode(...u8.subarray(i, i + 8192)); return btoa(bin); };
    const fieldErr = (id, msg) => { const el = $('#' + id); el.textContent = msg || ''; el.hidden = !msg; };
    const setAudio = (blob, label) => {
      preview.src = URL.createObjectURL(blob); preview.hidden = false;
      status.textContent = label; fieldErr('audio-error');
    };

    upBtn.onclick = () => fileInp.click();
    fileInp.onchange = async () => {
      const f = fileInp.files[0]; if (!f) return;
      wavB64 = b64(new Uint8Array(await f.arrayBuffer()));
      setAudio(f, f.name);
    };

    recBtn.onclick = async () => {
      if (rec) {
        const { ctx, stream, src, proc, chunks, started } = rec; rec = null; clearInterval(tick);
        proc.disconnect(); src.disconnect(); stream.getTracks().forEach(t => t.stop());
        const rate = ctx.sampleRate; ctx.close();
        const len = chunks.reduce((a, c) => a + c.length, 0);
        const pcm = new Int16Array(len); let off = 0;
        for (const c of chunks) for (let i = 0; i < c.length; i++) pcm[off++] = Math.max(-1, Math.min(1, c[i])) * 32767;
        const wav = new ArrayBuffer(44 + pcm.byteLength), v = new DataView(wav);
        const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
        ws(0, 'RIFF'); v.setUint32(4, 36 + pcm.byteLength, true); ws(8, 'WAVEfmt '); v.setUint32(16, 16, true);
        v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
        v.setUint16(32, 2, true); v.setUint16(34, 16, true); ws(36, 'data'); v.setUint32(40, pcm.byteLength, true);
        new Int16Array(wav, 44).set(pcm);
        wavB64 = b64(new Uint8Array(wav));
        recBtn.lastElementChild.textContent = 'Record again';
        recBtn.firstElementChild.textContent = 'mic';
        setAudio(new Blob([wav], { type: 'audio/wav' }), `Recorded ${fmtTime((Date.now() - started) / 1000)}`);
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const ctx = new AudioContext(), src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1);
        const chunks = [];
        proc.onaudioprocess = e => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
        src.connect(proc); proc.connect(ctx.destination);
        rec = { ctx, stream, src, proc, chunks, started: Date.now() };
        recBtn.lastElementChild.textContent = 'Stop';
        recBtn.firstElementChild.textContent = 'stop_circle';
        tick = setInterval(() => { status.textContent = `Recording ${fmtTime((Date.now() - rec.started) / 1000)}`; }, 250);
      } catch (err) {
        fieldErr('audio-error', 'The microphone is blocked. Allow it in the browser’s address bar, or upload a file instead.');
      }
    };

    form.onsubmit = async e => {
      e.preventDefault();
      fieldErr('name-error'); fieldErr('audio-error'); fieldErr('consent-error');
      if (!nameInp.value.trim()) { fieldErr('name-error', 'Give the voice a name.'); return nameInp.focus(); }
      if (!wavB64) { fieldErr('audio-error', 'Record or upload a sample first.'); return recBtn.focus(); }
      if (!consent.checked) { fieldErr('consent-error', 'Confirm you have the right to clone this voice.'); return consent.focus(); }
      saveBtn.disabled = true; saveBtn.textContent = 'Enrolling… this can take a minute';
      try {
        const r = await api('/api/enroll', { name: nameInp.value.trim(), wav_b64: wavB64, text: textInp.value.trim() });
        toast(`Enrolled ${r.name}: ${r.duration_s}s of audio, ${r.snr_db} dB signal-to-noise.`);
        setTimeout(() => location.assign('/voices'), 1200);
      } catch (err) {
        fieldErr('audio-error', err.message);
        saveBtn.disabled = false; saveBtn.textContent = 'Enroll voice';
      }
    };
  }

  // ---------- Text to Speech ----------
  async function initStudio() {
    const ta = $('#script'), meta = $('#script-meta'), genBtn = $('#generate-btn');
    const MAX = 1500;
    const params = new URLSearchParams(location.search);
    let lang = store.get('vaani.lang') || 'ory';
    let speakers = [], voice = null;
    const meter = createMeter($('#level'));

    const draft = store.get('vaani.draft');
    if (draft) ta.value = draft;
    function updateMeta() {
      const n = ta.value.trim().length;
      meta.textContent = `${nf(n)} / ${nf(MAX)} characters${n ? ` · about ${Math.max(1, Math.round(n / 12))}s of speech` : ''}`;
      meta.style.color = n > MAX ? 'var(--danger)' : '';
      store.set('vaani.draft', ta.value);
    }
    ta.addEventListener('input', updateMeta);
    updateMeta();

    const samples = [
      'ନମସ୍କାର, ମୁଁ Vaani। ଆଜି ଆମେ ଓଡ଼ିଆରେ କଥା ହେଉଛୁ। ଆପଣଙ୍କ ନିଜ ସ୍ୱରରେ ଯେକୌଣସି ପାରାଗ୍ରାଫ୍ ପଢ଼ିବା ଏବେ ସହଜ।',
      'ଆଜି ଭୁବନେଶ୍ୱରରେ ପାଗ ଖୁବ୍ ସୁନ୍ଦର ଅଛି। ସକାଳୁ ହାଲୁକା ପବନ ବହୁଛି ଆଉ ସନ୍ଧ୍ୟା ବେଳକୁ ବର୍ଷା ହେବାର ସମ୍ଭାବନା ରହିଛି।',
      'ପ୍ରାଚୀନ ଉତ୍କଳର ଏକ ଗ୍ରାମରେ ଜଣେ ବୁଦ୍ଧିମାନ କୁମ୍ଭାର ବାସ କରୁଥିଲେ। ତାଙ୍କ ଗଢ଼ା ମାଟି କଳସୀ ଦେଖିବାକୁ ଦୂର ଦିଗନ୍ତରୁ ଲୋକେ ଆସୁଥିଲେ।',
    ];
    let si = 0;
    $('#sample-btn').onclick = () => { ta.value = samples[si++ % samples.length]; updateMeta(); ta.focus(); };
    $('#clear-btn').onclick = () => { ta.value = ''; updateMeta(); ta.focus(); };
    $$('[data-insert]').forEach(b => b.onclick = () => {
      const s = ta.selectionStart, e = ta.selectionEnd;
      ta.setRangeText(b.dataset.insert, s, e, 'end'); ta.focus(); updateMeta();
    });

    // Settings
    const seg = (sel, attr, value, onPick) => {
      const btns = $$(sel + ' button');
      const pick = v => btns.forEach(b => b.setAttribute('aria-pressed', String(b.dataset[attr] === String(v))));
      btns.forEach(b => b.onclick = () => { pick(b.dataset[attr]); onPick(b.dataset[attr]); });
      pick(value);
    };
    seg('#lang-seg', 'lang', lang, v => { lang = v; });
    const range = (id, fmt) => { const r = $('#' + id), o = $('#' + id + '-out'); const up = () => { o.textContent = fmt(+r.value); }; r.oninput = up; up(); return r; };
    const speed = range('speed', v => v.toFixed(2) + '×');
    const sim = range('similarity', v => v.toFixed(1));
    const steps = range('steps', v => `${v} steps`);
    const seedRandom = $('#seed-random'), seedInp = $('#seed');
    seedRandom.onchange = () => { seedInp.hidden = seedRandom.checked; };

    // Player
    const player = $('#player'), wave = $('#wave'), pBtn = $('#play-btn'), pTime = $('#play-time');
    const audio = new Audio();
    onLeave(() => audio.pause());
    const BARS = 96;
    let bars = [], dur = 0;
    async function peaksOf(url) {
      try {
        const r = await decodePeaks(url, BARS);
        return { peaks: r.peaks.map(v => Math.max(0.08, v)), duration: r.duration };
      } catch (_) {
        return { peaks: Array(BARS).fill(0.08), duration: 0 }; // unreadable file: a flat line, not invented bars
      }
    }
    function paint() {
      const d = audio.duration || dur, t = audio.currentTime || 0, ratio = d ? t / d : 0, cut = Math.floor(ratio * BARS);
      bars.forEach((b, i) => b.classList.toggle('on', i < cut));
      pTime.textContent = `${fmtTime(t)} / ${fmtTime(d)}`;
      wave.setAttribute('aria-valuenow', String(Math.round(ratio * 100)));
      wave.setAttribute('aria-valuetext', `${fmtTime(t)} of ${fmtTime(d)}`);
    }
    async function loadTake(t, autoplay) {
      player.hidden = false;
      audio.src = t.url; dur = t.sec || 0;
      $('#take-title').textContent = takeTitle(t);
      $('#take-meta').textContent = t.meta || takeMeta(t);
      const dl = $('#take-download'); dl.href = t.url; dl.download = t.name;
      const { peaks, duration } = await peaksOf(t.url);
      if (duration) dur = duration;
      wave.innerHTML = peaks.map(p => `<i style="height:${Math.round(8 + p * 52)}px"></i>`).join('');
      bars = [...wave.children];
      paint();
      if (autoplay) audio.play().catch(() => {});
    }
    let raf = 0;
    const loop = () => { paint(); if (!audio.paused) raf = requestAnimationFrame(loop); };
    // Route the player through an analyser so the meter follows the real voice
    let analyser = null;
    audio.addEventListener('play', () => {
      try {
        const ctx = audioCtx();
        if (!analyser) {
          analyser = ctx.createAnalyser(); analyser.fftSize = 1024; analyser.smoothingTimeConstant = 0.7;
          ctx.createMediaElementSource(audio).connect(analyser); analyser.connect(ctx.destination);
        }
        ctx.resume();
      } catch (_) { analyser = null; }
      pBtn.firstElementChild.textContent = 'pause'; pBtn.setAttribute('aria-label', 'Pause'); meter.set('talking', analyser); loop();
    });
    const stopped = () => { pBtn.firstElementChild.textContent = 'play_arrow'; pBtn.setAttribute('aria-label', 'Play'); meter.set(null); cancelAnimationFrame(raf); paint(); };
    audio.addEventListener('pause', stopped);
    audio.addEventListener('ended', stopped);
    pBtn.onclick = () => (audio.paused ? audio.play() : audio.pause());
    const seekTo = ratio => { const d = audio.duration || dur; if (d) { audio.currentTime = Math.max(0, Math.min(1, ratio)) * d; paint(); } };
    wave.addEventListener('pointerdown', e => {
      const r = wave.getBoundingClientRect();
      seekTo((e.clientX - r.left) / r.width);
    });
    wave.addEventListener('keydown', e => {
      const d = audio.duration || dur; if (!d) return;
      const step = { ArrowRight: 5, ArrowLeft: -5 }[e.key];
      if (step) { e.preventDefault(); seekTo((audio.currentTime + step) / d); }
      if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); pBtn.click(); }
    });
    $$('#rate-seg button').forEach(b => b.onclick = () => {
      audio.playbackRate = +b.dataset.rate;
      $$('#rate-seg button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    });

    const takeList = $('#take-list');
    function renderTakes(takes) {
      if (!takes.length) return empty(takeList, 'Your takes will appear here.');
      takeList.innerHTML = takes.slice(0, 6).map((t, i) => `<div class="v-row">
        <button class="v-icon-btn" type="button" data-load="${i}" aria-label="Open ${esc(takeTitle(t))} in the player"><span class="ms" aria-hidden="true">play_arrow</span></button>
        <div class="v-row-main"><b ${t.text ? 'lang="or"' : ''}>${esc(takeTitle(t))}</b><span class="tnum">${esc(takeMeta(t))}</span></div>
        <div class="v-row-actions"><a class="v-icon-btn" href="${esc(t.url)}" download="${esc(t.name)}" aria-label="Download ${esc(t.name)}"><span class="ms" aria-hidden="true">download</span></a></div>
      </div>`).join('');
      takeList.querySelectorAll('[data-load]').forEach(b => b.onclick = () => { loadTake(takes[+b.dataset.load], true); player.scrollIntoView({ block: 'nearest', behavior: reduceMotion ? 'auto' : 'smooth' }); });
    }

    // Generate
    genBtn.onclick = async () => {
      const text = ta.value.trim();
      if (!text) { toast('Write or paste a paragraph first.', true); return ta.focus(); }
      if (text.length > MAX) { toast(`Shorten the paragraph to ${nf(MAX)} characters. It has ${nf(text.length)}.`, true); return ta.focus(); }
      if (!voice) { toast('Add a voice first, in My Voices.', true); return; }
      const label = genBtn.innerHTML;
      genBtn.disabled = true; genBtn.textContent = 'Generating…';
      meter.set('thinking');
      try {
        const d = await api('/api/generate', {
          text, speaker: voice, language: lang, speed: +speed.value, brand_safe: true,
          num_step: +steps.value, guidance_scale: +sim.value,
          seed: seedRandom.checked ? -1 : Math.max(0, +seedInp.value || 0),
        });
        loadCredits();
        const name = d.audio_url.split('/').pop();
        const vName = (speakers.find(s => s.id === voice) || {}).name || voice;
        await loadTake({ url: d.audio_url, name, sec: d.sec, text: d.spoken_text, meta: `${vName} · ${fmtTime(d.sec)} · made in ${d.took}s · seed ${d.seed}` }, true);
        getTakes().then(renderTakes, () => {});
      } catch (err) {
        if (err.data?.credits) loadCredits();
        toast(err.message, true);
      } finally {
        if (audio.paused) meter.set(null);
        genBtn.disabled = false; genBtn.innerHTML = label;
      }
    };

    const want = params.get('speaker') || store.get('vaani.voice');
    const vp = await loadList($('#voice-picker'), {
      what: 'voices', key: 'speakers', fetch: getSpeakers,
      emptyText: 'No voices yet. Add one to start generating.', emptyAction: '<a class="v-btn" href="/voices#add">Add a voice</a>',
      render: sp => {
        speakers = sp;
        voice = (sp.find(s => s.id === want) || sp[0]).id;
        voicePicker($('#voice-picker'), { voices: sp, value: voice, onChange: id => { voice = id; } });
      },
    });
    if (!vp) speakers = [];
    const takes = await loadList(takeList, {
      what: 'recent takes', key: 'takes', fetch: getTakes, render: renderTakes,
      emptyText: 'Your takes will appear here after you generate one.',
    });
    if (takes && takes[0]) loadTake(takes[0], false);
  }

  // ---------- Voiceprints and the level meter ----------
  // Everything drawn here comes from real audio: a voice's print is the loudness shape of its own
  // reference recording, and the meter follows the spectrum of the take that is playing.
  let actx = null;
  const audioCtx = () => actx || (actx = new (window.AudioContext || window.webkitAudioContext)());
  // RMS loudness of n equal slices of a recording, scaled so the loudest slice is 1
  async function decodePeaks(url, n) {
    const buf = await audioCtx().decodeAudioData(await (await fetch(url)).arrayBuffer());
    const ch = buf.getChannelData(0), step = Math.max(1, Math.floor(ch.length / n)), out = [];
    for (let i = 0; i < n; i++) {
      let sum = 0; const a = i * step, b = Math.min(ch.length, a + step);
      for (let j = a; j < b; j++) sum += ch[j] * ch[j];
      out.push(Math.sqrt(sum / Math.max(1, b - a)));
    }
    const max = Math.max(...out, 1e-4);
    return { peaks: out.map(v => v / max), duration: buf.duration };
  }

  const PRINT_BARS = 14;
  const prints = new Map();
  // Decoded once per recording, then kept in the browser. The key includes the sample length, so
  // re-recording a voice under the same name draws a fresh print.
  function voicePeaks(id, ver) {
    const key = `vaani.print.${id}.${ver}`;
    if (!prints.has(key)) {
      let saved = null;
      try { saved = JSON.parse(store.get(key)); } catch (_) {}
      prints.set(key, saved ? Promise.resolve(saved) : decodePeaks(voiceUrl(id), PRINT_BARS).then(r => {
        const p = r.peaks.map(v => Math.round(v * 100) / 100);
        store.set(key, JSON.stringify(p));
        return p;
      }));
    }
    return prints.get(key);
  }
  const printHtml = (v, size = '') =>
    `<span class="v-print ${size}" data-voice="${esc(v.id)}" data-ver="${esc(v.duration_s || '')}" aria-hidden="true">${'<i></i>'.repeat(PRINT_BARS)}</span>`;
  function fillPrints(root) {
    $$('.v-print[data-voice]:not(.ready)', root).forEach(el => {
      const want = el.dataset.voice + el.dataset.ver;
      voicePeaks(el.dataset.voice, el.dataset.ver).then(p => {
        if (el.dataset.voice + el.dataset.ver !== want) return; // the element was reused for another voice
        [...el.children].forEach((b, i) => { b.style.height = `${Math.round(16 + (p[i] || 0) * 84)}%`; });
        el.classList.add('ready');
      }, () => {}); // no recording to read: the print stays as quiet dots
    });
  }
  // Colours a print's bars up to ratio (0..1), so a playing preview shows its progress
  const paintPrint = (el, ratio) => [...el.children].forEach((b, i) => b.classList.toggle('on', ratio > 0 && i < Math.ceil(ratio * PRINT_BARS)));

  // Seven bars beside Generate: still at rest, a sweep while a take is being made,
  // and the real spectrum (speech bands, about 100 Hz to 3 kHz) while a take plays
  function createMeter(host) {
    if (!host) return { set() {} };
    host.innerHTML = Array.from({ length: 7 }, (_, i) => `<i style="--i:${i}"></i>`).join('');
    const bars = [...host.children], edges = [2, 4, 7, 11, 17, 26, 40, 64];
    let raf = 0, analyser = null, data = null;
    function frame() {
      analyser.getByteFrequencyData(data);
      bars.forEach((b, i) => {
        let s = 0; for (let j = edges[i]; j < edges[i + 1]; j++) s += data[j];
        const v = s / (edges[i + 1] - edges[i]) / 255;
        b.style.transform = `scaleY(${(0.18 + Math.min(1, v * 1.4) * 0.82).toFixed(3)})`;
      });
      raf = requestAnimationFrame(frame);
    }
    const ctl = {
      set(state, an) {
        cancelAnimationFrame(raf);
        host.dataset.state = state || '';
        bars.forEach(b => { b.style.transform = ''; });
        if (state === 'talking' && an && !reduceMotion) { analyser = an; data = new Uint8Array(an.frequencyBinCount); frame(); }
      },
    };
    onLeave(() => cancelAnimationFrame(raf));
    return ctl;
  }

  // ---------- Voice picker (vanilla port of elevenlabs/ui voice-picker.tsx) ----------
  const voiceLabels = v => [
    v.gender && v.gender[0].toUpperCase() + v.gender.slice(1),
    v.duration_s && `${(+v.duration_s).toFixed(1)}s sample`,
    v.snr_db && `${Math.round(v.snr_db)} dB clean`,
  ].filter(Boolean);
  let vpCount = 0;

  function voicePicker(mount, { voices, value, onChange, placeholder = 'Select a voice…' }) {
    const uid = 'vp' + (++vpCount);
    const preview = new Audio();
    onLeave(() => preview.pause());
    let open = false, active = -1, playingId = null, rowsBuilt = false;
    const cur = voices.find(x => x.id === value) || { id: '', duration_s: '' };
    mount.innerHTML = `<div class="v-vp">
      <button type="button" class="v-vp-trigger" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-controls="${uid}-pop">
        ${printHtml(cur, 'sm')}<span class="v-vp-name"></span><span class="ms sm faint" aria-hidden="true">unfold_more</span>
      </button>
      <div class="v-vp-pop" id="${uid}-pop" hidden>
        <div class="v-vp-search"><span class="ms sm faint" aria-hidden="true">search</span>
          <input type="text" role="combobox" aria-expanded="true" aria-controls="${uid}-list" aria-autocomplete="list" aria-label="Search voices" placeholder="Search voices…" autocomplete="off" spellcheck="false"></div>
        <div class="v-vp-list" role="listbox" id="${uid}-list" aria-label="Voices"></div>
        <div class="v-vp-empty" hidden>No voice found.</div>
      </div>
    </div>`;
    const trig = $('.v-vp-trigger', mount), pop = $('.v-vp-pop', mount), input = $('input', pop), list = $('.v-vp-list', pop), emptyEl = $('.v-vp-empty', pop);
    fillPrints(trig);

    function paintTrigger() {
      const v = voices.find(x => x.id === value);
      const name = $('.v-vp-name', trig);
      name.textContent = v ? v.name : placeholder;
      name.classList.toggle('faint', !v);
    }
    function buildRows() {
      list.innerHTML = voices.map((v, i) => `<div class="v-vp-item" role="option" id="${uid}-o${i}" data-i="${i}" aria-selected="${v.id === value}"
          data-search="${esc([v.name, v.id, ...voiceLabels(v)].join(' ').toLowerCase())}">
        <button type="button" class="v-vp-orb" tabindex="-1" data-preview="${i}" aria-label="Preview ${esc(v.name)}">
          ${printHtml(v)}<span class="v-vp-play ms sm" aria-hidden="true">play_arrow</span></button>
        <span class="v-vp-text"><b>${esc(v.name)}</b><span>${esc(voiceLabels(v).join(' • ') || v.id)}</span></span>
        <span class="ms sm v-vp-check" aria-hidden="true">check</span>
      </div>`).join('');
      fillPrints(list);
      rowsBuilt = true;
    }
    const visibleRows = () => $$('.v-vp-item', list).filter(r => !r.hidden);
    function setActive(row) {
      $$('.v-vp-item.active', list).forEach(r => r.classList.remove('active'));
      active = row ? +row.dataset.i : -1;
      if (row) { row.classList.add('active'); row.scrollIntoView({ block: 'nearest' }); input.setAttribute('aria-activedescendant', row.id); }
      else input.removeAttribute('aria-activedescendant');
    }
    function filter() {
      const q = input.value.trim().toLowerCase();
      $$('.v-vp-item', list).forEach(r => { r.hidden = !!q && !r.dataset.search.includes(q); });
      const vis = visibleRows();
      emptyEl.hidden = vis.length > 0;
      setActive(vis.find(r => voices[+r.dataset.i].id === value) || vis[0]);
    }
    function show(on) {
      if (on === open) return;
      open = on;
      trig.setAttribute('aria-expanded', String(on));
      pop.hidden = !on;
      if (on) { if (!rowsBuilt) buildRows(); input.value = ''; filter(); input.focus(); }
      else preview.pause();
    }
    function choose(i) {
      const v = voices[i]; if (!v) return;
      value = v.id;
      $$('.v-vp-item', list).forEach((r, j) => r.setAttribute('aria-selected', String(j === i)));
      const tp = $('.v-print', trig);
      tp.outerHTML = printHtml(v, 'sm');
      fillPrints(trig);
      paintTrigger();
      show(false); trig.focus();
      onChange?.(v.id);
    }
    const rowPrint = id => $(`[data-preview="${voices.findIndex(v => v.id === id)}"] .v-print`, list);
    function setPlaying(id) {
      if (playingId) { const p = rowPrint(playingId); if (p) paintPrint(p, 0); }
      $$('.v-vp-orb.playing', list).forEach(b => { b.classList.remove('playing'); b.lastElementChild.textContent = 'play_arrow'; });
      playingId = id;
      if (!id) return;
      const b = $(`[data-preview="${voices.findIndex(v => v.id === id)}"]`, list);
      if (b) { b.classList.add('playing'); b.lastElementChild.textContent = 'pause'; }
    }
    // While a preview plays, its print fills in from the left: the progress through the real recording
    preview.addEventListener('timeupdate', () => {
      const p = playingId && rowPrint(playingId);
      if (p && preview.duration) paintPrint(p, preview.currentTime / preview.duration);
    });
    preview.addEventListener('play', () => setPlaying(preview.dataset.id));
    preview.addEventListener('pause', () => setPlaying(null));
    preview.addEventListener('ended', () => setPlaying(null));

    trig.addEventListener('click', () => show(!open));
    trig.addEventListener('keydown', e => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); show(true); } });
    input.addEventListener('input', filter);
    input.addEventListener('keydown', e => {
      const vis = visibleRows(), pos = vis.findIndex(r => +r.dataset.i === active);
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (vis.length) setActive(vis[(pos + (e.key === 'ArrowDown' ? 1 : -1) + vis.length) % vis.length]);
      } else if (e.key === 'Enter') { e.preventDefault(); if (active > -1) choose(active); }
      else if (e.key === 'Escape') { e.preventDefault(); show(false); trig.focus(); }
      else if (e.key === 'Tab') show(false);
    });
    list.addEventListener('pointermove', e => { const r = e.target.closest('.v-vp-item'); if (r && +r.dataset.i !== active) setActive(r); });
    list.addEventListener('click', e => {
      const pb = e.target.closest('[data-preview]');
      if (pb) {
        const v = voices[+pb.dataset.preview];
        if (playingId === v.id && !preview.paused) preview.pause();
        else { preview.dataset.id = v.id; preview.src = voiceUrl(v.id); preview.play().catch(() => toast('That preview could not be played.', true)); }
        input.focus();
        return;
      }
      const row = e.target.closest('.v-vp-item');
      if (row) choose(+row.dataset.i);
    });
    on(document, 'pointerdown', e => { if (open && !mount.contains(e.target)) show(false); });
    paintTrigger();
    return { get value() { return value; } };
  }

  // ---------- In-app navigation ----------
  // As in the ElevenLabs app: the frame never reloads, only the page inside it swaps. A page's HTML is
  // fetched once (when the pointer reaches its link) and kept, and lists render from the cache at once.
  // Anything unexpected (a redirect to sign-in, an error) falls back to an ordinary page load.
  const main = $('main.v-main');
  const ROUTES = new Set(['/', '/overview', '/studio', '/projects', '/voices', '/library', '/billing', '/developers', '/settings']);
  const pageDocs = new Map();
  const routable = a => !!a && a.origin === location.origin && ROUTES.has(a.pathname) && !a.hasAttribute('download') && (!a.target || a.target === '_self');
  function fetchPage(path) {
    if (!pageDocs.has(path)) {
      pageDocs.set(path, fetch(path).then(r => {
        if (!r.ok || r.redirected || !(r.headers.get('content-type') || '').includes('text/html')) throw new Error('not a Studio page');
        return r.text();
      }).then(t => new DOMParser().parseFromString(t, 'text/html')).catch(e => { pageDocs.delete(path); throw e; }));
    }
    return pageDocs.get(path);
  }
  function runPage() { pages[main.dataset.page]?.(); }

  let navToken = 0;
  async function go(href, push) {
    const u = new URL(href, location.href), token = ++navToken;
    let doc;
    try { doc = await fetchPage(u.pathname); } catch (_) { location.href = u.href; return; }
    if (token !== navToken) return; // a later click already won
    const nextMain = doc.querySelector('main.v-main'), nextPage = nextMain?.querySelector('.v-page');
    if (!nextPage) { location.href = u.href; return; }
    const swap = () => {
      endPage();
      if (push) history.pushState(null, '', u.href);
      main.dataset.page = nextMain.dataset.page;
      main.querySelector('.v-page').replaceWith(document.importNode(nextPage, true));
      document.title = doc.title;
      main.scrollTop = 0;
      setDrawer(false, false);
      closeMenu(false);
      markNav();
      applyMe();
      if (window.__vaaniCredits) applyCredits(window.__vaaniCredits);
      runPage();
      if (u.hash) document.getElementById(decodeURIComponent(u.hash.slice(1)))?.scrollIntoView();
    };
    if (document.startViewTransition && !reduceMotion) await document.startViewTransition(swap).updateCallbackDone.catch(() => {});
    else swap();
    // Keyboard and screen-reader users land on the new page's heading, as after a real page load
    const h1 = main.querySelector('h1');
    if (h1) { h1.tabIndex = -1; h1.focus({ preventScroll: true }); }
    loadCredits();
  }
  document.addEventListener('click', e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest('a[href]');
    if (!routable(a)) return;
    if (a.pathname === location.pathname && a.search === location.search && a.hash) return; // a link within this page
    e.preventDefault();
    go(a.href, true);
  });
  const warm = e => { const a = e.target.closest?.('a[href]'); if (routable(a)) fetchPage(a.pathname).catch(() => {}); };
  document.addEventListener('pointerover', warm, { passive: true });
  document.addEventListener('focusin', warm);
  addEventListener('popstate', () => go(location.href, false));

  markNav();
  runPage();
})();
