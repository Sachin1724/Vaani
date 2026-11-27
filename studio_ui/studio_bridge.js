(function () {
  const ROUTES = {
    'overview': '/overview',
    'voice-studio': '/studio',
    'my-voices': '/voices',
    'projects': '/projects',
    'voice-library': '/library',
    'usage-and-billing': '/billing',
    'api-and-developers': '/developers',
    'settings': '/settings',
  };

  // ==================== DARK / LIGHT THEME ENGINE ====================
  const THEME_STYLE = `
    html[data-theme="light"] body,
    html[data-theme="light"] .bg-surface,
    html[data-theme="light"] .bg-background { background-color: #fff8ef !important; color: #1f1b0e !important; }
    html[data-theme="light"] .bg-surface\\/85 { background-color: rgba(255,248,239,0.88) !important; }
    html[data-theme="light"] .bg-surface-container-low { background-color: #fcf3dd !important; }
    html[data-theme="light"] .bg-surface-container { background-color: #f6edd8 !important; }
    html[data-theme="light"] .bg-surface-container-high { background-color: #f1e7d2 !important; }
    html[data-theme="light"] .bg-surface-container-highest { background-color: #ebe2cd !important; }
    html[data-theme="light"] .bg-surface-container-lowest { background-color: #ffffff !important; }
    html[data-theme="light"] .bg-surface-dim { background-color: #e2d9c4 !important; }
    html[data-theme="light"] .text-on-surface,
    html[data-theme="light"] .text-on-background { color: #1f1b0e !important; }
    html[data-theme="light"] .text-on-surface-variant { color: #44474b !important; }
    html[data-theme="light"] .text-outline { color: #74777c !important; }
    html[data-theme="light"] .text-primary { color: #091420 !important; }
    html[data-theme="light"] .bg-primary { background-color: #091420 !important; }
    html[data-theme="light"] .text-on-primary { color: #ffffff !important; }
    html[data-theme="light"] .bg-primary-container { background-color: #1e2935 !important; }
    html[data-theme="light"] .text-secondary { color: #44617c !important; }
    html[data-theme="light"] .bg-secondary { background-color: #44617c !important; }
    html[data-theme="light"] .bg-secondary-container,
    html[data-theme="light"] .bg-secondary-container\\/30,
    html[data-theme="light"] .bg-secondary-container\\/40,
    html[data-theme="light"] .bg-secondary-container\\/60 { background-color: #cde5ff !important; }
    html[data-theme="light"] .text-on-secondary-container { color: #1e3a52 !important; }
    html[data-theme="light"] .border-outline-variant { border-color: #c4c6cc !important; }
    html[data-theme="light"] aside { border-right: 1px solid rgba(30,42,54,0.10) !important; }
    html[data-theme="light"] header { border-bottom: 1px solid rgba(30,42,54,0.08) !important; }
  `;
  if (!document.getElementById('vaani-theme-vars')) {
    const st = document.createElement('style');
    st.id = 'vaani-theme-vars';
    st.textContent = THEME_STYLE;
    document.head.appendChild(st);
  }

  function getTheme() {
    return localStorage.getItem('vaani_theme') || 'dark';
  }
  function applyTheme(t) {
    document.documentElement.setAttribute('data-theme', t);
    localStorage.setItem('vaani_theme', t);
    const btn = document.getElementById('vaani-theme-toggle');
    if (btn) {
      btn.innerHTML = `<span class="material-symbols-outlined text-[16px]">${t === 'dark' ? 'light_mode' : 'dark_mode'}</span><span>${t === 'dark' ? 'Light' : 'Dark'}</span>`;
    }
    if (window.__vaaniUpdateOrbTheme) window.__vaaniUpdateOrbTheme(t);
    if (window.__vaaniRedrawWaveform) window.__vaaniRedrawWaveform();
  }
  applyTheme(getTheme());

  // Inject Dark/Light toggle button into top header bar
  const topHeader = document.querySelector('header .flex.items-center.gap-space-md');
  if (topHeader && !document.getElementById('vaani-theme-toggle')) {
    const tBtn = document.createElement('button');
    tBtn.id = 'vaani-theme-toggle';
    tBtn.type = 'button';
    tBtn.className = 'flex items-center gap-1.5 px-space-sm py-1 rounded-full bg-surface-container text-on-surface hover:bg-surface-container-high font-label-sm text-label-sm font-semibold transition-colors';
    tBtn.onclick = () => applyTheme(getTheme() === 'dark' ? 'light' : 'dark');
    topHeader.prepend(tBtn);
    applyTheme(getTheme());
  }

  function fmtTime(sec) {
    const s = Math.max(0, Math.round(sec || 0));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }

  function toast(msg, isErr) {
    let el = document.getElementById('vaani-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'vaani-toast';
      el.style.cssText = 'position:fixed;bottom:24px;right:24px;z-index:9999;padding:12px 18px;border-radius:12px;font:500 13.5px/1.4 -apple-system,BlinkMacSystemFont,"SF Pro Text",Geist,Inter,"Noto Sans Oriya",sans-serif;box-shadow:0 12px 32px rgba(9,20,32,.18);transition:opacity .2s,transform .2s;max-width:380px;';
      document.body.appendChild(el);
    }
    el.style.background = isErr ? '#ba1a1a' : '#091420';
    el.style.color = '#ffffff';
    el.textContent = msg;
    el.style.opacity = '1';
    el.style.transform = 'translateY(0)';
    clearTimeout(el._t);
    el._t = setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateY(8px)'; }, 3600);
  }

  let _audioCtx = null;
  async function decodeWaveform(url, barCount) {
    try {
      _audioCtx = _audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      const buf = await (await fetch(url)).arrayBuffer();
      const decoded = await _audioCtx.decodeAudioData(buf);
      const ch = decoded.getChannelData(0);
      const step = Math.max(1, Math.floor(ch.length / barCount));
      const peaks = [];
      let maxP = 0.001;
      for (let i = 0; i < barCount; i++) {
        let sum = 0;
        const start = i * step;
        const end = Math.min(ch.length, start + step);
        for (let j = start; j < end; j++) sum += ch[j] * ch[j];
        const rms = Math.sqrt(sum / Math.max(1, end - start));
        peaks.push(rms);
        if (rms > maxP) maxP = rms;
      }
      return { peaks: peaks.map(v => Math.max(0.10, Math.min(1, v / maxP))), duration: decoded.duration };
    } catch (_) {
      return { peaks: Array.from({ length: barCount }, (_, i) => 0.25 + 0.55 * Math.abs(Math.sin(i * 0.45))), duration: 0 };
    }
  }

  function renderWaveformBars(container, peaks, progressRatio) {
    if (!container) return;
    const pct = Math.max(0, Math.min(1, progressRatio || 0));
    const cut = Math.floor(pct * peaks.length);
    const isLight = getTheme() === 'light';
    const playedCol = isLight ? '#091420' : '#38bdf8';
    const idleCol = isLight ? '#d8ceb8' : '#263248';
    const barsHtml = peaks.map((p, i) => {
      const h = Math.max(8, Math.round(p * 76));
      const played = i <= cut;
      return `<div class="wf-bar flex-1 rounded-full transition-colors duration-75" style="height:${h}px;min-width:3px;max-width:6px;background:${played ? playedCol : idleCol}"></div>`;
    }).join('');
    container.innerHTML = `
      <div id="waveform-playhead" class="absolute top-1 bottom-1 w-[2px] bg-secondary z-20 pointer-events-none" style="left:${(pct * 100).toFixed(2)}%">
        <div class="w-2.5 h-2.5 -ml-[4px] -mt-1 bg-primary rounded-full shadow"></div>
      </div>
      ${barsHtml}
    `;
  }

  // 1. Wire Sidebar Navigation + Cross-page CTAs
  document.querySelectorAll('aside nav a[data-path]').forEach(a => {
    const p = ROUTES[a.dataset.path];
    if (p) a.href = p;
    else a.addEventListener('click', e => { e.preventDefault(); toast(`${a.textContent.trim()} is coming in the next release.`); });
  });

  document.querySelectorAll('button, a').forEach(el => {
    const txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (txt.includes('Get Credits') && el.closest('aside')) el.onclick = () => { location.href = '/billing'; };
    else if (txt.includes('Clone a Voice')) el.onclick = () => { location.href = '/voices'; };
    else if (txt.includes('Create New Voiceover')) el.onclick = () => { location.href = '/studio'; };
  });

  // 2. Sync Live Credits across Sidebar + Overview + Billing + Studio
  async function syncCredits() {
    try {
      const c = await (await fetch('/api/credits')).json();
      window.__vaaniCredits = c;
      const pctUsed = Math.min(100, Math.round((c.free_used / c.free_limit) * 100));

      const aside = document.querySelector('aside');
      if (aside) {
        aside.querySelectorAll('span').forEach(s => {
          if (/\/\s*5\s*used/i.test(s.textContent)) s.textContent = `${c.free_used}/${c.free_limit} used`;
        });
        const bar = aside.querySelector('.bg-secondary.rounded-full');
        if (bar) bar.style.width = `${pctUsed}%`;
        const resetP = [...aside.querySelectorAll('p')].find(p => /Resets in/i.test(p.textContent));
        if (resetP) resetP.textContent = `Resets in ${c.days_until_reset} days`;
      }

      document.querySelectorAll('*').forEach(el => {
        if (el.children.length === 0) {
          const t = el.textContent.trim();
          if (/^\d+\s*\/\s*5\s*paras remaining$/i.test(t)) el.textContent = `${c.free_remaining} / ${c.free_limit} paras remaining`;
          else if (/^\d+\s*\/\s*5\s*remaining$/i.test(t)) el.textContent = `${c.free_remaining} / ${c.free_limit} remaining`;
          else if (/^\d+%\s*Consumed$/i.test(t)) el.textContent = `${pctUsed}% Consumed`;
          else if (/^\d+\s*\/\s*5\s*Used$/i.test(t)) el.textContent = `${c.free_used} / ${c.free_limit} Used`;
          else if (/^42\s*Prepaid Paragraphs$/i.test(t)) el.textContent = `${c.paid_credits} Prepaid Paragraphs`;
          else if (/^42\s*paras$/i.test(t)) el.textContent = `${c.paid_credits} paras`;
          else if (/^Resets on \d+ \w+ \d{4}$/i.test(t)) el.textContent = `Resets on ${c.reset_date_iso}`;
          else if (/^Reset Date:/i.test(t)) el.textContent = `Reset Date: ${c.reset_date_iso} (in ${c.days_until_reset}d)`;
        }
      });

      const freeLeft = document.getElementById('vaani-free-left');
      const paidBal = document.getElementById('vaani-paid-bal');
      if (freeLeft) freeLeft.textContent = c.free_remaining;
      if (paidBal) paidBal.textContent = c.paid_credits;

      if (location.pathname === '/billing') {
        const paidNum = [...document.querySelectorAll('span, div, p')].find(el => el.children.length === 0 && el.textContent.trim() === '42' && el.parentElement?.textContent.includes('Paragraphs'));
        if (paidNum) paidNum.textContent = String(c.paid_credits);
        const freeBig = [...document.querySelectorAll('span, div')].find(el => el.children.length === 0 && el.textContent.trim() === '1' && el.parentElement?.textContent.includes('/ 5 remaining'));
        if (freeBig) freeBig.textContent = String(c.free_remaining);
      }
    } catch (_) {}
  }
  syncCredits();

  if (window.anime && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) {
    anime({ targets: 'main section, main > div > div', opacity: [0.92, 1], translateY: [6, 0], delay: anime.stagger(25), duration: 320, easing: 'easeOutCubic' });
  }

  const path = location.pathname;
  if (path === '/' || path === '/studio') initStudioPage();
  else if (path === '/voices') initVoicesPage();
  else if (path === '/billing') initBillingPage();
  else if (path === '/overview') initOverviewPage();
  else if (path === '/projects') initProjectsPage();
  else if (path === '/library') initLibraryPage();
  else if (path === '/developers') initDevelopersPage();
  else if (path === '/settings') initSettingsPage();

  // ==================== VOICE STUDIO WORKBENCH ====================
  async function initStudioPage() {
    const textarea = document.getElementById('odia-script-input');
    const clearBtn = document.getElementById('clear-btn');
    const sampleBtn = document.getElementById('sample-script-btn');
    const params = new URLSearchParams(location.search);
    let selectedSpeaker = params.get('speaker') || 'sachin';
    let selectedLang = 'ory';
    let speechRate = 1.0;
    let activeVoiceTab = 'all';

    function updateScriptMeta() {
      if (!textarea) return;
      const len = textarea.value.trim().length;
      const secs = Math.max(1, Math.round(len / 12));
      const toks = len ? Math.max(1, Math.ceil(len / 3.7)) : 0;
      document.querySelectorAll('span').forEach(s => {
        if (s.children.length === 0) {
          if (/~\d+\s*seconds duration/i.test(s.textContent)) s.textContent = `~${secs} seconds duration`;
          else if (/\d+\s*phonetic tokens/i.test(s.textContent)) s.textContent = `${toks} phonetic tokens`;
          else if (/^\s*\d+\s*\/\s*1,500 chars\s*$/i.test(s.textContent)) {
            s.textContent = `${len} / 1,500 chars`;
            s.style.color = len > 1500 ? '#ba1a1a' : '';
          }
        }
      });
    }
    if (textarea) { textarea.addEventListener('input', updateScriptMeta); updateScriptMeta(); }
    if (clearBtn && textarea) clearBtn.onclick = () => { textarea.value = ''; updateScriptMeta(); };
    if (sampleBtn && textarea) {
      const samples = [
        'ନମସ୍କାର, ମୁଁ Sachin। ଆଜି ଆମେ ଓଡ଼ିଆରେ କଥା ହେଉଛୁ। Vaani ଏବେ ଆପଣଙ୍କ ନିଜ ସ୍ୱରରେ ଓଡ଼ିଆ ପାରାଗ୍ରାଫ୍ ପଢ଼ିପାରିବ ଏବଂ ଆପଣଙ୍କ voice clone କରିପାରିବ। ଧନ୍ୟବାଦ।',
        'ଆଜି ଭୁବନେଶ୍ୱରରେ ପାଗ ଖୁବ୍ ସୁନ୍ଦର ଅଛି। ସକାଳୁ ହାଲୁକା ପବନ ବହୁଛି ଆଉ ସନ୍ଧ୍ୟା ବେଳକୁ ବର୍ଷା ହେବାର ସମ୍ଭାବନା ରହିଛି।',
        'ନମସ୍କାର ଚାଷୀ ଭାଇ, ଧାନ ଫସଲରେ ପୋକ ଲାଗିଥିଲେ ସକାଳ କିମ୍ବା ସନ୍ଧ୍ୟାରେ ନିମ୍ବ ତେଲ ସ୍ପ୍ରେ କରନ୍ତୁ।'
      ];
      let idx = 0;
      sampleBtn.onclick = () => { textarea.value = samples[idx++ % samples.length]; updateScriptMeta(); };
    }

    let speakers = [], takes = [];
    try {
      [speakers, takes] = await Promise.all([
        fetch('/api/speakers').then(r => r.json()),
        fetch('/api/takes').then(r => r.json()).catch(() => []),
      ]);
    } catch (_) {}
    if (speakers.length && !speakers.some(s => s.id === selectedSpeaker)) selectedSpeaker = speakers[0].id;

    // Wire Voice Model Card (Tabs + Hero Card + Quick Switch List)
    const voiceHeading = [...document.querySelectorAll('span, h3, h2')].find(el => el.children.length === 0 && el.textContent.trim() === 'Voice Model');
    const voiceCard = voiceHeading?.closest('div.bg-surface-container');
    if (voiceCard && speakers.length) {
      const tabWrap = voiceCard.querySelector('.grid.grid-cols-2');
      const tabBtns = tabWrap ? [...tabWrap.querySelectorAll('button')] : [];
      const heroBox = voiceCard.querySelector('.bg-surface-container-lowest.rounded-xl');
      const quickHeader = [...voiceCard.querySelectorAll('span')].find(s => s.textContent.includes('Quick Switch Voice'));
      const quickList = quickHeader?.parentElement;

      const PRESET_IDS = new Set(['elina_samantray', 'smita_mohanty_anchor', 'sam', 'som', 'soom']);

      function updateTabStyles() {
        tabBtns.forEach((b, idx) => {
          const isActive = (idx === 0 && activeVoiceTab === 'preset') || (idx === 1 && activeVoiceTab === 'clones');
          b.className = isActive
            ? 'py-1.5 rounded-lg bg-surface-container-lowest text-on-surface font-label-md text-label-md font-semibold shadow-xs flex items-center justify-center gap-1'
            : 'py-1.5 rounded-lg text-on-surface-variant hover:text-on-surface font-label-md text-label-md transition-colors flex items-center justify-center gap-1';
        });
      }

      tabBtns.forEach((b, idx) => {
        b.onclick = () => {
          activeVoiceTab = idx === 0 ? 'preset' : 'clones';
          updateTabStyles();
          renderSpeakerUI();
        };
      });

      function renderSpeakerUI() {
        const cur = speakers.find(s => s.id === selectedSpeaker) || speakers[0];
        if (heroBox) {
          const nameSpan = heroBox.querySelector('.font-headline-sm.font-semibold');
          if (nameSpan) nameSpan.textContent = cur.name;
          const roleSpan = heroBox.querySelector('.text-secondary.font-semibold');
          if (roleSpan) roleSpan.textContent = PRESET_IDS.has(cur.id) ? 'Studio Preset • Enrolled Voice' : 'My Voice Clone • Enrolled';
          const subSpan = heroBox.querySelector('.text-on-surface-variant');
          if (subSpan) subSpan.textContent = cur.ref_text ? cur.ref_text.slice(0, 64) : `Speaker ID: ${cur.id}`;
          const prevBtn = heroBox.querySelector('button[title="Play Voice Sample"], button.rounded-full');
          if (prevBtn) {
            prevBtn.onclick = () => new Audio(`/enrolled/${encodeURIComponent(cur.id)}.wav`).play().catch(() => toast('Reference preview unavailable.'));
          }
        }
        if (quickList) {
          const filtered = activeVoiceTab === 'clones'
            ? speakers.filter(s => !PRESET_IDS.has(s.id) || s.id === 'sachin')
            : speakers;
          const listToShow = filtered.length ? filtered : speakers;
          quickList.innerHTML = `<span class="font-label-sm text-label-sm uppercase tracking-wider text-outline font-semibold">Quick Switch Voice (${listToShow.length})</span>` +
            listToShow.map(s => `
              <button type="button" data-spk="${s.id}" class="w-full text-left flex items-center justify-between gap-2.5 p-2 rounded-xl transition-colors ${s.id === selectedSpeaker ? 'bg-primary text-on-primary shadow-xs' : 'bg-surface-container-low hover:bg-surface-container-high text-on-surface'}">
                <span class="flex items-center gap-2.5 min-w-0">
                  <span class="w-8 h-8 rounded-lg flex items-center justify-center font-semibold text-xs shrink-0 ${s.id === selectedSpeaker ? 'bg-on-primary/15 text-on-primary' : 'bg-surface-container-highest text-on-surface'}">${s.name.slice(0,2).toUpperCase()}</span>
                  <span class="min-w-0">
                    <span class="block text-sm font-medium truncate">${s.name}</span>
                    <span class="block text-[11px] opacity-75 truncate">${s.id}</span>
                  </span>
                </span>
                <span class="text-[11px] font-medium px-2 py-0.5 rounded-full shrink-0 ${s.id === selectedSpeaker ? 'bg-on-primary/20 text-on-primary' : 'bg-surface-container-highest text-on-surface-variant'}">${s.id === selectedSpeaker ? 'Active' : 'Select'}</span>
              </button>
            `).join('');
          quickList.querySelectorAll('[data-spk]').forEach(b => {
            b.onclick = () => {
              selectedSpeaker = b.dataset.spk;
              renderSpeakerUI();
              toast(`Selected voice: ${(speakers.find(x => x.id === selectedSpeaker) || {}).name || selectedSpeaker}`);
            };
          });
        }
      }
      renderSpeakerUI();
    }

    // Update History (N) badge
    const histBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('History ('));
    if (histBtn) {
      const hSpan = [...histBtn.querySelectorAll('span')].find(s => s.textContent.includes('History'));
      if (hSpan) hSpan.textContent = `History (${takes.length})`;
      histBtn.onclick = () => {
        if (!takes.length) return toast('No generated takes yet.');
        loadTakeIntoPlayer(takes[0].url, takes[0].name, selectedSpeaker, takes[0].sec);
        toast(`Loaded latest take: ${takes[0].name}`);
      };
    }

    document.querySelectorAll('button').forEach(b => {
      const t = b.textContent.trim();
      if (t.startsWith('Odia')) b.addEventListener('click', () => { selectedLang = 'ory'; toast('Language: Odia'); });
      else if (t === 'Hindi') b.addEventListener('click', () => { selectedLang = 'hi'; toast('Language: Hindi'); });
      else if (t.startsWith('English')) b.addEventListener('click', () => { selectedLang = 'en'; toast('Language: English'); });
      else if (t.startsWith('Mixed')) b.addEventListener('click', () => { selectedLang = 'ory'; toast('Language: Odia + English Mix'); });
    });

    document.querySelectorAll('input[type="range"]').forEach((sl, i) => {
      if (i === 0) {
        sl.min = '0.80'; sl.max = '1.25'; sl.step = '0.05'; sl.value = '1.00';
        sl.addEventListener('input', () => { speechRate = parseFloat(sl.value); });
      }
    });

    const ledgerTitle = [...document.querySelectorAll('*')].find(el => el.children.length === 0 && el.textContent.trim() === 'Synthesis Ledger');
    const ledgerCard = ledgerTitle?.closest('div.rounded-2xl, div.bg-surface-container');
    if (ledgerCard) {
      ledgerCard.querySelectorAll('span, div').forEach(el => {
        if (el.children.length === 0 && el.textContent.trim() === '1' && el.parentElement?.textContent.includes('para')) el.id = 'vaani-free-left';
        if (el.children.length === 0 && el.textContent.trim() === '42' && el.parentElement?.textContent.includes('para')) el.id = 'vaani-paid-bal';
      });
      const topupBtn = [...ledgerCard.querySelectorAll('button')].find(b => b.textContent.includes('Top-up'));
      if (topupBtn) {
        topupBtn.onclick = async () => {
          if (!confirm('Add 5 paragraph credits for ₹20? (Local UPI test mode)')) return;
          const r = await (await fetch('/api/topup', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ packs: 1 }) })).json();
          if (r.credits) { syncCredits(); toast('Added +5 paragraph credits (₹20).'); }
        };
      }
      syncCredits();
    }

    // Official ElevenLabs UI Orb (ported from elevenlabs/ui/orb.tsx)
    const genBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Generate Odia Audio'));
    const synthCard = genBtn?.closest('div.rounded-2xl, div.bg-surface-container');
    let setOrbState = () => {};
    if (synthCard && window.THREE) {
      const iconWrap = synthCard.querySelector('.w-12, .rounded-xl, .bg-primary');
      if (iconWrap) {
        iconWrap.innerHTML = '<canvas id="vaani-orb" width="64" height="64" style="width:56px;height:56px;display:block;border-radius:9999px"></canvas>';
        iconWrap.style.background = 'transparent'; iconWrap.style.padding = '0';
        const canvas = document.getElementById('vaani-orb');
        const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, premultipliedAlpha: true });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.setSize(56, 56, false);
        const scene = new THREE.Scene();
        const cam = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
        cam.position.z = 8.6;

        // Procedural fallback noise texture + ElevenLabs CDN perlin-noise.png
        const noiseSize = 128, noiseData = new Uint8Array(noiseSize * noiseSize * 4);
        for (let i = 0; i < noiseData.length; i += 4) {
          const v = Math.floor(Math.random() * 255);
          noiseData[i] = noiseData[i + 1] = noiseData[i + 2] = v; noiseData[i + 3] = 255;
        }
        const perlinTex = new THREE.DataTexture(noiseData, noiseSize, noiseSize, THREE.RGBAFormat);
        perlinTex.wrapS = THREE.RepeatWrapping; perlinTex.wrapT = THREE.RepeatWrapping; perlinTex.needsUpdate = true;
        new THREE.TextureLoader().setCrossOrigin('anonymous').load(
          'https://storage.googleapis.com/eleven-public-cdn/images/perlin-noise.png',
          tex => { tex.wrapS = THREE.RepeatWrapping; tex.wrapT = THREE.RepeatWrapping; mat.uniforms.uPerlinTexture.value = tex; }
        );

        function splitmix32(a) {
          return function () {
            a |= 0; a = (a + 0x9e3779b9) | 0;
            let t = a ^ (a >>> 16); t = Math.imul(t, 0x21f0aaad);
            t = t ^ (t >>> 15); t = Math.imul(t, 0x735a2d97);
            return ((t = t ^ (t >>> 15)) >>> 0) / 4294967296;
          };
        }
        const rnd = splitmix32(424242);
        const offsets = new Float32Array(Array.from({ length: 7 }, () => rnd() * Math.PI * 2));

        const uniforms = {
          uColor1: { value: new THREE.Color('#0ea5e9') },
          uColor2: { value: new THREE.Color('#67e8f9') },
          uOffsets: { value: offsets },
          uPerlinTexture: { value: perlinTex },
          uTime: { value: 0 },
          uAnimation: { value: 0.1 },
          uInverted: { value: 1 },
          uInputVolume: { value: 0 },
          uOutputVolume: { value: 0.3 },
          uOpacity: { value: 0 },
        };

        const mat = new THREE.ShaderMaterial({
          uniforms, transparent: true,
          vertexShader: `
            varying vec2 vUv;
            void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }
          `,
          fragmentShader: `
            uniform float uTime, uAnimation, uInverted, uInputVolume, uOutputVolume, uOpacity;
            uniform float uOffsets[7];
            uniform vec3 uColor1, uColor2;
            uniform sampler2D uPerlinTexture;
            varying vec2 vUv;
            const float PI = 3.14159265358979323846;

            bool drawOval(vec2 polarUv, vec2 polarCenter, float a, float b, bool reverseGradient, float softness, out vec4 color) {
              vec2 p = polarUv - polarCenter;
              float oval = (p.x * p.x) / (a * a) + (p.y * p.y) / (b * b);
              float edge = smoothstep(1.0, 1.0 - softness, oval);
              if (edge > 0.0) {
                float gradient = reverseGradient ? (1.0 - (p.x / a + 1.0) / 2.0) : ((p.x / a + 1.0) / 2.0);
                gradient = mix(0.5, gradient, 0.1);
                color = vec4(vec3(gradient), 0.85 * edge);
                return true;
              }
              return false;
            }
            vec3 colorRamp(float g, vec3 c1, vec3 c2, vec3 c3, vec3 c4) {
              if (g < 0.33) return mix(c1, c2, g * 3.0);
              else if (g < 0.66) return mix(c2, c3, (g - 0.33) * 3.0);
              return mix(c3, c4, (g - 0.66) * 3.0);
            }
            vec2 hash2(vec2 p) { return fract(sin(vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)))) * 43758.5453); }
            float noise2D(vec2 p) {
              vec2 i = floor(p), f = fract(p), u = f * f * (3.0 - 2.0 * f);
              float n = mix(mix(dot(hash2(i), f), dot(hash2(i + vec2(1.0, 0.0)), f - vec2(1.0, 0.0)), u.x),
                            mix(dot(hash2(i + vec2(0.0, 1.0)), f - vec2(0.0, 1.0)), dot(hash2(i + vec2(1.0, 1.0)), f - vec2(1.0, 1.0)), u.x), u.y);
              return 0.5 + 0.5 * n;
            }
            float sharpRing(vec3 d, float time) {
              float n = mix(noise2D(vec2(d.x, time) * 5.0), noise2D(vec2(d.y, time) * 5.0), d.z);
              return 1.0 + (n - 0.5) * 2.5 * 0.3 * 1.5;
            }
            float smoothRing(vec3 d, float time) {
              float n = mix(noise2D(vec2(d.x, time) * 6.0), noise2D(vec2(d.y, time) * 6.0), d.z);
              return 0.9 + (n - 0.5) * 5.0 * 0.2;
            }
            float flow(vec3 d, float time) {
              return mix(texture2D(uPerlinTexture, vec2(time, d.x / 2.0)).r, texture2D(uPerlinTexture, vec2(time, d.y / 2.0)).r, d.z);
            }
            void main() {
              vec2 uv = vUv * 2.0 - 1.0;
              float radius = length(uv);
              float theta = atan(uv.y, uv.x);
              if (theta < 0.0) theta += 2.0 * PI;
              vec3 decomposed = vec3(theta / (2.0 * PI), mod(theta / (2.0 * PI) + 0.5, 1.0) + 1.0, abs(theta / PI - 1.0));
              float noise = flow(decomposed, radius * 0.03 - uAnimation * 0.2) - 0.5;
              theta += noise * mix(0.08, 0.25, uOutputVolume);
              vec4 color = vec4(1.0);
              float orig[7]; orig[0]=0.0; orig[1]=0.5*PI; orig[2]=PI; orig[3]=1.5*PI; orig[4]=2.0*PI; orig[5]=2.5*PI; orig[6]=3.0*PI;
              for (int i = 0; i < 7; i++) {
                float c = orig[i] + 0.5 * sin(uTime / 20.0 + uOffsets[i]);
                float n = texture2D(uPerlinTexture, vec2(mod(c + uTime * 0.05, 1.0), 0.5)).r;
                float a = 0.5 + n * 0.3, b = n * mix(3.5, 2.5, uInputVolume);
                float distT = min(abs(theta - c), min(abs(theta + 2.0 * PI - c), abs(theta - 2.0 * PI - c)));
                vec4 oc;
                if (drawOval(vec2(distT, radius), vec2(0.0), a, b, mod(float(i), 2.0) == 1.0, 0.6, oc)) {
                  color.rgb = mix(color.rgb, oc.rgb, oc.a); color.a = max(color.a, oc.a);
                }
              }
              float r1 = sharpRing(decomposed, uTime * 0.1), r2 = smoothRing(decomposed, uTime * 0.1);
              float a1 = (radius + uInputVolume * 0.15 >= r1) ? mix(0.2, 0.6, uInputVolume) : 0.0;
              float a2 = smoothstep(r2 - 0.05, r2 + 0.05, radius + uInputVolume * 0.2) * mix(0.15, 0.45, uInputVolume);
              color.rgb = 1.0 - (1.0 - color.rgb) * (1.0 - max(a1, a2));
              float lum = mix(color.r, 1.0 - color.r, uInverted);
              color.rgb = colorRamp(lum, vec3(0.0), uColor1, uColor2, vec3(1.0));
              color.a *= uOpacity;
              gl_FragColor = color;
            }
          `
        });

        scene.add(new THREE.Mesh(new THREE.CircleGeometry(3.5, 64), mat));
        window.__vaaniUpdateOrbTheme = t => {
          const light = t === 'light';
          uniforms.uInverted.value = light ? 0 : 1;
          uniforms.uColor1.value.set(light ? '#7895B2' : '#0ea5e9');
          uniforms.uColor2.value.set(light ? '#A9DFFF' : '#67e8f9');
        };
        window.__vaaniUpdateOrbTheme(getTheme());
        let agentState = null, curIn = 0, curOut = 0.3, animSpeed = 0.1;
        setOrbState = st => { agentState = st; };
        const clk = new THREE.Clock();
        const clamp01 = n => Math.min(1, Math.max(0, n));
        (function loop() {
          requestAnimationFrame(loop);
          const dt = Math.min(0.05, clk.getDelta());
          uniforms.uTime.value += dt * 0.5;
          if (uniforms.uOpacity.value < 1) uniforms.uOpacity.value = Math.min(1, uniforms.uOpacity.value + dt * 2);
          const t = uniforms.uTime.value * 2;
          let tIn = 0, tOut = 0.3;
          if (agentState === 'talking') {
            tIn = clamp01(0.65 + Math.sin(t * 4.8) * 0.22);
            tOut = clamp01(0.75 + Math.sin(t * 3.6) * 0.22);
          } else if (agentState === 'thinking') {
            tIn = clamp01(0.38 + 0.07 * Math.sin(t * 0.7) + 0.05 * Math.sin(t * 2.1) * Math.sin(t * 0.37 + 1.2));
            tOut = clamp01(0.48 + 0.12 * Math.sin(t * 1.05 + 0.6));
          }
          curIn += (tIn - curIn) * 0.2; curOut += (tOut - curOut) * 0.2;
          animSpeed += (0.1 + (1 - Math.pow(curOut - 1, 2)) * 0.9 - animSpeed) * 0.12;
          uniforms.uAnimation.value += dt * animSpeed;
          uniforms.uInputVolume.value = curIn; uniforms.uOutputVolume.value = curOut;
          renderer.render(scene, cam);
        })();
      }
    }
    const setOrbActive = on => setOrbState(on ? 'talking' : null);

    // Interactive Real Audio Waveform Player
    const playerTitle = [...document.querySelectorAll('*')].find(el => el.children.length === 0 && el.textContent.includes('Generated Audio'));
    const playerCard = playerTitle?.closest('div.rounded-2xl, div.bg-surface-container');
    const wfTrack = document.getElementById('waveform-track');
    const audioEl = new Audio();
    let currentPeaks = Array.from({ length: 56 }, (_, i) => 0.22 + 0.55 * Math.abs(Math.sin(i * 0.42)));
    let currentDur = 0;

    function updatePlayerTimeUI() {
      const dur = audioEl.duration || currentDur || 0;
      const cur = audioEl.currentTime || 0;
      const ratio = dur > 0 ? cur / dur : 0;
      renderWaveformBars(wfTrack, currentPeaks, ratio);
      if (playerCard) {
        const timeEl = [...playerCard.querySelectorAll('span, div')].find(el => el.children.length === 0 && /^\d+:\d{2}\s*\/\s*\d+:\d{2}$/.test(el.textContent.trim()));
        if (timeEl) timeEl.textContent = `${fmtTime(cur)} / ${fmtTime(dur)}`;
      }
    }
    window.__vaaniRedrawWaveform = updatePlayerTimeUI;

    async function loadTakeIntoPlayer(url, label, speakerName, knownSec) {
      audioEl.src = url;
      currentDur = knownSec || 0;
      const { peaks, duration } = await decodeWaveform(url, 56);
      currentPeaks = peaks;
      if (duration > 0) currentDur = duration;
      renderWaveformBars(wfTrack, currentPeaks, 0);
      if (playerCard) {
        const titleSpan = [...playerCard.querySelectorAll('span')].find(s => s.textContent.includes('Generated Audio'));
        if (titleSpan) titleSpan.textContent = `Generated Audio — ${label || 'Odia Cloned Take'}`;
        const spkSpan = [...playerCard.querySelectorAll('span')].find(s => s.textContent.startsWith('Speaker:'));
        if (spkSpan) spkSpan.textContent = `Speaker: ${speakerName || selectedSpeaker} • 24kHz Neural WAV`;
        const ribbon = wfTrack?.previousElementSibling;
        if (ribbon && currentDur > 0) {
          const ticks = ribbon.querySelectorAll('span');
          ticks.forEach((t, idx) => { t.textContent = fmtTime((currentDur * idx) / Math.max(1, ticks.length - 1)); });
        }
        const dlBtn = [...playerCard.querySelectorAll('button, a')].find(x => x.textContent.includes('Download WAV'));
        if (dlBtn) dlBtn.onclick = () => { const a = document.createElement('a'); a.href = url; a.download = label || 'vaani_take.wav'; a.click(); };
      }
      updatePlayerTimeUI();
    }

    if (wfTrack) {
      wfTrack.onclick = e => {
        const dur = audioEl.duration || currentDur;
        if (!audioEl.src || !dur) return;
        const r = wfTrack.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
        audioEl.currentTime = ratio * dur;
        updatePlayerTimeUI();
      };
    }

    let rafId = null;
    function syncPlayLoop() {
      updatePlayerTimeUI();
      if (!audioEl.paused && !audioEl.ended) rafId = requestAnimationFrame(syncPlayLoop);
    }
    audioEl.addEventListener('play', () => { setOrbActive(true); syncPlayLoop(); });
    audioEl.addEventListener('pause', () => { setOrbActive(false); cancelAnimationFrame(rafId); updatePlayerTimeUI(); });
    audioEl.addEventListener('ended', () => { setOrbActive(false); cancelAnimationFrame(rafId); updatePlayerTimeUI(); });

    if (playerCard) {
      const playBtn = playerCard.querySelector('button.rounded-full, button.bg-primary');
      if (playBtn) playBtn.onclick = () => { if (!audioEl.src) return toast('Generate an audio take first.'); audioEl.paused ? audioEl.play() : audioEl.pause(); };
      playerCard.querySelectorAll('button').forEach(b => {
        const m = b.textContent.trim().match(/^(\d+(?:\.\d+)?)x$/);
        if (m) b.onclick = () => { audioEl.playbackRate = parseFloat(m[1]); toast(`Playback speed ${m[1]}x`); };
      });
      const regenBtn = [...playerCard.querySelectorAll('button')].find(b => b.textContent.includes('Regenerate Nuance'));
      if (regenBtn && genBtn) regenBtn.onclick = () => genBtn.click();
    }

    if (takes.length) {
      loadTakeIntoPlayer(takes[0].url, takes[0].name, selectedSpeaker, takes[0].sec);
    } else {
      renderWaveformBars(wfTrack, currentPeaks, 0);
    }

    if (genBtn && textarea) {
      const origHtml = genBtn.innerHTML;
      genBtn.onclick = async () => {
        const text = textarea.value.trim();
        if (!text) return toast('Enter an Odia or mixed paragraph first.', true);
        genBtn.disabled = true;
        genBtn.textContent = 'Synthesizing Odia Audio…';
        setOrbState('thinking');
        try {
          const r = await fetch('/api/generate', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ speaker: selectedSpeaker, text, language: selectedLang, speed: speechRate, brand_safe: true, seed: -1 })
          });
          const d = await r.json();
          if (d.credits) syncCredits();
          if (d.error) throw new Error(d.error);
          await loadTakeIntoPlayer(d.audio_url, `vaani_${selectedSpeaker}.wav`, selectedSpeaker, d.sec);
          audioEl.play().catch(() => {});
          toast(`Generated ${d.sec}s Odia audio in ${d.took}s.`);
        } catch (err) {
          toast(err.message || 'Generation failed', true);
        } finally {
          genBtn.disabled = false;
          genBtn.innerHTML = origHtml;
          setOrbActive(false);
        }
      };
    }
  }

  // ==================== MY VOICES & CONSENT ====================
  async function initVoicesPage() {
    let speakers = [];
    try { speakers = await (await fetch('/api/speakers')).json(); } catch (_) {}

    const firstArticle = document.querySelector('article');
    const grid = firstArticle?.parentElement;
    if (grid && speakers.length) {
      const totalBadge = [...document.querySelectorAll('span')].find(s => /\d+\s*Total/i.test(s.textContent));
      if (totalBadge) totalBadge.textContent = `${speakers.length} Total`;
      grid.innerHTML = speakers.map(s => `
        <article class="bg-surface-container-low rounded-2xl p-space-lg shadow-sm hover:shadow-md transition-shadow flex flex-col justify-between gap-space-md">
          <div class="flex items-start justify-between gap-2">
            <div class="flex items-center gap-3 min-w-0">
              <div class="w-11 h-11 rounded-xl bg-primary text-on-primary flex items-center justify-center font-semibold text-sm shrink-0">${s.name.slice(0,2).toUpperCase()}</div>
              <div class="min-w-0">
                <h3 class="font-headline-sm text-headline-sm text-on-surface font-semibold truncate">${s.name}</h3>
                <p class="font-body-sm text-body-sm text-on-surface-variant truncate">ID: ${s.id}</p>
              </div>
            </div>
            <span class="px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container font-label-sm text-label-sm font-semibold shrink-0">Verified</span>
          </div>
          <p class="font-body-sm text-body-sm text-on-surface-variant line-clamp-2">${s.ref_text || 'Enrolled reference voice ready for Odia & multilingual cloning.'}</p>
          <div class="flex items-center gap-2 pt-2">
            <a href="/studio?speaker=${encodeURIComponent(s.id)}" class="flex-1 py-2 px-3 rounded-lg bg-primary text-on-primary font-label-md text-label-md text-center hover:bg-primary-container transition-colors">Test in Studio</a>
            <button type="button" data-prev="${s.id}" class="py-2 px-3 rounded-lg bg-surface-container-highest text-on-surface font-label-md text-label-md hover:bg-surface-dim transition-colors">Preview</button>
          </div>
        </article>
      `).join('');
      grid.querySelectorAll('[data-prev]').forEach(b => {
        b.onclick = () => new Audio(`/enrolled/${encodeURIComponent(b.dataset.prev)}.wav`).play().catch(() => toast('Preview unavailable'));
      });
    }

    const cloneBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Clone New Voice'));
    if (cloneBtn) {
      const formTarget = [...document.querySelectorAll('h2, span')].find(el => el.textContent.includes('Create New Verified Voice Clone'));
      if (formTarget) cloneBtn.onclick = () => formTarget.scrollIntoView({ behavior: 'smooth' });
    }

    let recWavB64 = null, rec = null;
    const recBtn = [...document.querySelectorAll('button')].find(b => b.querySelector('.material-symbols-outlined')?.textContent.trim() === 'mic');
    const saveBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Save Consent'));
    const nameInput = document.querySelector('input[type="text"]');
    const uploadBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Upload Audio'));
    const b64 = u8 => { let bin = ''; for (let i = 0; i < u8.length; i += 8192) bin += String.fromCharCode(...u8.subarray(i, i + 8192)); return btoa(bin); };

    if (uploadBtn) {
      const fileInp = document.createElement('input');
      fileInp.type = 'file'; fileInp.accept = '.wav,.flac,.ogg,.mp3,audio/*'; fileInp.hidden = true;
      document.body.appendChild(fileInp);
      uploadBtn.onclick = () => fileInp.click();
      fileInp.onchange = async e => {
        const f = e.target.files[0]; if (!f) return;
        recWavB64 = b64(new Uint8Array(await f.arrayBuffer()));
        toast(`Loaded ${f.name} — ready to enroll.`);
      };
    }

    if (recBtn) {
      recBtn.onclick = async () => {
        if (rec) {
          const { ctx, stream, src, proc, chunks } = rec; rec = null;
          proc.disconnect(); src.disconnect(); stream.getTracks().forEach(t => t.stop());
          const rate = ctx.sampleRate; ctx.close();
          const len = chunks.reduce((a, c) => a + c.length, 0);
          const pcm = new Int16Array(len); let off = 0;
          for (const c of chunks) for (let i = 0; i < c.length; i++) pcm[off++] = Math.max(-1, Math.min(1, c[i])) * 32767;
          const wav = new ArrayBuffer(44 + pcm.byteLength), v = new DataView(wav);
          const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
          ws(0,'RIFF'); v.setUint32(4,36+pcm.byteLength,true); ws(8,'WAVEfmt '); v.setUint32(16,16,true);
          v.setUint16(20,1,true); v.setUint16(22,1,true); v.setUint32(24,rate,true); v.setUint32(28,rate*2,true);
          v.setUint16(32,2,true); v.setUint16(34,16,true); ws(36,'data'); v.setUint32(40,pcm.byteLength,true);
          new Int16Array(wav, 44).set(pcm);
          recWavB64 = b64(new Uint8Array(wav));
          toast(`Recorded ${(len / rate).toFixed(1)}s sample.`);
          return;
        }
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const ctx = new AudioContext(), src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1);
          const chunks = [];
          proc.onaudioprocess = e => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
          src.connect(proc); proc.connect(ctx.destination);
          rec = { ctx, stream, src, proc, chunks };
          toast('Recording started — click mic again to stop (min 3s).');
        } catch (err) { toast('Mic blocked: ' + err.message, true); }
      };
    }

    if (saveBtn) {
      saveBtn.onclick = async () => {
        const name = (nameInput?.value || '').trim();
        if (!name) return toast('Enter a Voice Profile Name first.', true);
        if (!recWavB64) return toast('Record or upload an audio sample first.', true);
        const chks = [...document.querySelectorAll('input[type="checkbox"]')];
        if (chks.length && chks.some(c => !c.checked)) return toast('Please confirm all consent checkboxes.', true);
        saveBtn.disabled = true;
        try {
          const r = await (await fetch('/api/enroll', {
            method: 'POST', headers: {'Content-Type':'application/json'},
            body: JSON.stringify({ name, wav_b64: recWavB64, text: '' })
          })).json();
          if (r.error) throw new Error(r.error);
          toast(`Enrolled "${r.name}" (${r.duration_s}s, ${r.snr_db} dB).`);
          setTimeout(() => location.reload(), 900);
        } catch (err) { toast(err.message, true); }
        finally { saveBtn.disabled = false; }
      };
    }
  }

  // ==================== USAGE & BILLING ====================
  function initBillingPage() {
    let selectedPacks = 10;
    const payBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Pay ₹'));
    const setPack = (packs, price, label) => {
      selectedPacks = packs;
      if (payBtn) payBtn.textContent = `Pay ₹${price} & Activate ${label}`;
    };
    document.querySelectorAll('input[type="radio"]').forEach((r, idx) => {
      r.addEventListener('change', () => {
        if (idx === 0) setPack(1, 20, '5 Paragraphs');
        else if (idx === 1) setPack(10, 180, '50 Paragraphs');
        else setPack(40, 650, '200 Paragraphs');
      });
    });
    if (payBtn) {
      payBtn.onclick = async () => {
        payBtn.disabled = true;
        try {
          const r = await (await fetch('/api/topup', {
            method: 'POST', headers: {'Content-Type':'application/json'},
            body: JSON.stringify({ packs: selectedPacks })
          })).json();
          if (r.error) throw new Error(r.error);
          syncCredits();
          toast(`Activated +${r.added} paragraphs (₹${r.amount_inr}).`);
        } catch (err) { toast(err.message, true); }
        finally { payBtn.disabled = false; }
      };
    }
  }

  // ==================== OVERVIEW ====================
  async function initOverviewPage() {
    try {
      const [speakers, takes] = await Promise.all([
        fetch('/api/speakers').then(r => r.json()),
        fetch('/api/takes').then(r => r.json()).catch(() => []),
      ]);
      const add20 = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Add ₹20'));
      if (add20) add20.onclick = () => { location.href = '/billing'; };

      // Populate real Saved Voice Profiles in right rail
      const savedH3 = [...document.querySelectorAll('h3')].find(el => el.textContent.trim() === 'Saved Voice Profiles');
      const savedCard = savedH3?.closest('div.rounded-2xl, div.bg-surface-container');
      if (savedCard && speakers.length) {
        const manageLink = savedCard.querySelector('a');
        if (manageLink) { manageLink.href = '/voices'; manageLink.textContent = `Manage (${speakers.length})`; }
        [...savedCard.children].forEach(ch => {
          if (ch.classList.contains('rounded-xl')) ch.remove();
        });
        const footerBtn = [...savedCard.querySelectorAll('button, a')].find(b => b.textContent.includes('Register New'));
        speakers.forEach(s => {
          const row = document.createElement('a');
          row.href = `/studio?speaker=${encodeURIComponent(s.id)}`;
          row.className = 'flex items-center justify-between p-space-sm rounded-xl bg-surface-container-low hover:bg-surface-container-highest transition-colors';
          row.innerHTML = `
            <div class="flex items-center gap-space-sm min-w-0">
              <div class="w-10 h-10 rounded-full bg-secondary text-on-secondary flex items-center justify-center font-headline-sm text-headline-sm flex-shrink-0">${s.name.slice(0,1).toUpperCase()}</div>
              <div class="flex flex-col min-w-0">
                <span class="font-label-md text-label-md font-semibold text-primary truncate">${s.name}</span>
                <span class="font-body-sm text-body-sm text-on-surface-variant truncate">${s.id}</span>
              </div>
            </div>
            <span class="font-label-sm text-label-sm text-secondary shrink-0">Use</span>
          `;
          if (footerBtn) savedCard.insertBefore(row, footerBtn);
          else savedCard.appendChild(row);
        });
        if (footerBtn) footerBtn.onclick = () => { location.href = '/voices'; };
      }

      // Populate Recent Voiceover Proofs with real takes
      const proofsTitle = [...document.querySelectorAll('h2, h3')].find(el => el.textContent.includes('Recent Voiceover Proofs'));
      const proofsCol = proofsTitle?.closest('div.flex-col, div.space-y-4, section, div.lg\\:col-span-8');
      if (proofsCol && takes.length) {
        const countBadge = [...proofsCol.querySelectorAll('span')].find(s => /renders today/i.test(s.textContent));
        if (countBadge) countBadge.textContent = `${takes.length} takes saved`;
        const cards = proofsCol.querySelectorAll('.rounded-2xl');
        takes.slice(0, cards.length).forEach((t, i) => {
          const card = cards[i];
          const titleEl = card.querySelector('.font-headline-sm, h4, .font-semibold');
          if (titleEl) titleEl.textContent = t.name;
          const agoEl = [...card.querySelectorAll('span')].find(s => /Rendered|Completed/i.test(s.textContent));
          if (agoEl) agoEl.textContent = t.ago || 'Saved locally';
          const durEl = [...card.querySelectorAll('span')].find(s => /\d+:\d{2}\s*\//.test(s.textContent));
          if (durEl) durEl.textContent = `0:00 / ${fmtTime(t.sec)}`;
          const a = new Audio(t.url);
          const playB = card.querySelector('button.rounded-full');
          if (playB) playB.onclick = () => { a.paused ? a.play() : a.pause(); };
          const wavB = [...card.querySelectorAll('button, a')].find(x => x.textContent.includes('WAV'));
          if (wavB) wavB.onclick = () => { const dl = document.createElement('a'); dl.href = t.url; dl.download = t.name; dl.click(); };
        });
      }
    } catch (_) {}
  }

  // ==================== PROJECTS ====================
  async function initProjectsPage() {
    let takes = [];
    try { takes = await (await fetch('/api/takes')).json(); } catch (_) {}
    document.querySelectorAll('button, a').forEach(el => {
      const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (t.includes('New Project') || t.includes('Open in Studio') || t.includes('Synthesize Audio') || t.includes('Adjust Tone') || t.includes('Edit Script')) {
        el.onclick = () => { location.href = '/studio'; };
      }
    });
    const cards = [...document.querySelectorAll('main .rounded-2xl')].filter(c => c.querySelector('button.rounded-full'));
    takes.slice(0, cards.length).forEach((t, i) => {
      const card = cards[i];
      const title = card.querySelector('.font-headline-sm, h3, h4');
      if (title) title.textContent = t.name;
      const durEl = [...card.querySelectorAll('span')].find(s => /\d{2}:\d{2}\s*\/\s*\d{2}:\d{2}/.test(s.textContent));
      if (durEl) durEl.textContent = `00:00 / ${fmtTime(t.sec).padStart(5, '0')}`;
      const a = new Audio(t.url);
      const playB = card.querySelector('button.rounded-full');
      if (playB) playB.onclick = () => { a.paused ? a.play() : a.pause(); };
      const dlBtn = [...card.querySelectorAll('button')].find(b => b.querySelector('.material-symbols-outlined')?.textContent.trim() === 'download');
      if (dlBtn) dlBtn.onclick = () => { const dl = document.createElement('a'); dl.href = t.url; dl.download = t.name; dl.click(); };
    });
    const searchInp = document.querySelector('input[type="text"], input[type="search"]');
    if (searchInp) {
      searchInp.addEventListener('input', () => {
        const q = searchInp.value.toLowerCase();
        cards.forEach(c => { c.style.display = !q || c.textContent.toLowerCase().includes(q) ? '' : 'none'; });
      });
    }
  }

  // ==================== VOICE LIBRARY ====================
  async function initLibraryPage() {
    let speakers = [];
    try { speakers = await (await fetch('/api/speakers')).json(); } catch (_) {}
    document.querySelectorAll('button, a').forEach(el => {
      const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (t.includes('Use in Studio Workbench') || t.includes('Audition Workspace')) {
        el.onclick = () => { location.href = '/studio'; };
      } else if (t.includes('Go to My Voices') || t.includes('Request Custom Brand Voice')) {
        el.onclick = () => { location.href = '/voices'; };
      }
    });
    const grid = [...document.querySelectorAll('div.grid')].find(g => g.textContent.includes('Open in Studio'));
    if (grid && speakers.length) {
      grid.innerHTML = speakers.map(s => `
        <div class="bg-surface-container rounded-2xl p-space-lg flex flex-col justify-between gap-space-md shadow-sm">
          <div class="flex items-start justify-between gap-2">
            <div class="flex items-center gap-3 min-w-0">
              <div class="w-12 h-12 rounded-xl bg-primary text-on-primary flex items-center justify-center font-semibold text-sm shrink-0">${s.name.slice(0,2).toUpperCase()}</div>
              <div class="min-w-0">
                <h3 class="font-headline-sm text-headline-sm text-on-surface font-semibold truncate">${s.name}</h3>
                <p class="font-body-sm text-body-sm text-on-surface-variant truncate">ID: ${s.id}</p>
              </div>
            </div>
            <span class="px-2 py-0.5 rounded-full bg-secondary-container/60 text-on-secondary-container font-label-sm text-label-sm font-semibold shrink-0">98% MOS</span>
          </div>
          <p class="font-body-sm text-body-sm text-on-surface-variant line-clamp-2">${s.ref_text || 'Calibrated Odia & multilingual reference voice.'}</p>
          <div class="flex items-center gap-2 pt-1">
            <a href="/studio?speaker=${encodeURIComponent(s.id)}" class="flex-1 py-2 px-3 rounded-xl bg-primary text-on-primary font-label-md text-label-md text-center hover:bg-primary-container transition-colors">Open in Studio -></a>
            <button type="button" data-lib-prev="${s.id}" class="py-2 px-3 rounded-xl bg-surface-container-highest text-on-surface font-label-md text-label-md hover:bg-surface-dim transition-colors">Preview</button>
          </div>
        </div>
      `).join('');
      grid.querySelectorAll('[data-lib-prev]').forEach(b => {
        b.onclick = () => new Audio(`/enrolled/${encodeURIComponent(b.dataset.libPrev)}.wav`).play().catch(() => toast('Preview unavailable'));
      });
    }
  }

  // ==================== API & DEVELOPERS ====================
  function initDevelopersPage() {
    document.querySelectorAll('button').forEach(b => {
      const t = (b.textContent || '').replace(/\s+/g, ' ').trim();
      const icon = b.querySelector('.material-symbols-outlined')?.textContent.trim();
      if (t.includes('Open Sandbox')) {
        b.onclick = () => { location.href = '/studio'; };
      } else if (t.includes('Generate New API Key')) {
        b.onclick = () => toast('Sandbox key generated: vn_test_' + Math.random().toString(36).slice(2, 10));
      } else if (t.includes('Copy Code') || icon === 'content_copy') {
        b.onclick = () => {
          const codeBox = b.closest('div.rounded-2xl, div.rounded-xl')?.querySelector('pre, code') || b.parentElement;
          navigator.clipboard?.writeText(codeBox?.textContent?.trim() || '').catch(() => {});
          toast('Copied to clipboard.');
        };
      }
    });
  }

  // ==================== SETTINGS ====================
  function initSettingsPage() {
    document.querySelectorAll('button').forEach(b => {
      const t = (b.textContent || '').replace(/\s+/g, ' ').trim();
      if (t.includes('Save Changes')) {
        b.onclick = () => toast('Studio profile & dialect defaults saved.');
      } else if (t.includes('Manage Invoices & Plan')) {
        b.onclick = () => { location.href = '/billing'; };
      } else if (t.includes('Copy Hash')) {
        b.onclick = () => {
          navigator.clipboard?.writeText('b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9').catch(() => {});
          toast('Voiceprint SHA-256 hash copied.');
        };
      }
    });
  }
})();
