(function () {
  const ROUTES = {
    'overview': '/overview',
    'voice-studio': '/studio',
    'my-voices': '/voices',
    'usage-and-billing': '/billing',
  };

  function toast(msg, isErr) {
    let el = document.getElementById('vaani-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'vaani-toast';
      el.style.cssText = 'position:fixed;bottom:24px;right:24px;z-index:9999;padding:12px 18px;border-radius:12px;font:500 13.5px/1.4 Geist,sans-serif;box-shadow:0 12px 32px rgba(9,20,32,.18);transition:opacity .2s,transform .2s;max-width:380px;';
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

  // 1. Wire Sidebar Navigation + Cross-page CTAs
  document.querySelectorAll('aside nav a[data-path]').forEach(a => {
    const p = ROUTES[a.dataset.path];
    if (p) {
      a.href = p;
    } else {
      a.addEventListener('click', e => {
        e.preventDefault();
        toast(`${a.textContent.trim()} is coming in the next release.`);
      });
    }
  });

  document.querySelectorAll('button, a').forEach(el => {
    const txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (txt.includes('Get Credits') && el.closest('aside')) {
      el.addEventListener('click', () => { location.href = '/billing'; });
    } else if (txt.includes('Clone a Voice')) {
      el.addEventListener('click', () => { location.href = '/voices'; });
    } else if (txt.includes('Create New Voiceover')) {
      el.addEventListener('click', () => { location.href = '/studio'; });
    }
  });

  // 2. Sync Live Credits across Sidebar + Overview + Billing + Studio
  async function syncCredits() {
    try {
      const c = await (await fetch('/api/credits')).json();
      window.__vaaniCredits = c;

      // Sidebar Free Quota card
      const aside = document.querySelector('aside');
      if (aside) {
        const spans = aside.querySelectorAll('span');
        spans.forEach(s => {
          if (/\/\s*5\s*used/i.test(s.textContent)) s.textContent = `${c.free_used}/${c.free_limit} used`;
        });
        const bar = aside.querySelector('.bg-secondary.rounded-full');
        if (bar) bar.style.width = `${Math.min(100, Math.round((c.free_used / c.free_limit) * 100))}%`;
        const resetP = [...aside.querySelectorAll('p')].find(p => /Resets in/i.test(p.textContent));
        if (resetP) resetP.textContent = `Resets in ${c.days_until_reset} days`;
      }

      // Overview / Billing KPI cards
      document.querySelectorAll('*').forEach(el => {
        if (el.children.length === 0) {
          if (/^\s*\d+\s*\/\s*5\s*paras remaining\s*$/i.test(el.textContent)) {
            el.textContent = `${c.free_remaining} / ${c.free_limit} paras remaining`;
          } else if (/^\s*\d+\s*\/\s*5\s*remaining\s*$/i.test(el.textContent)) {
            el.textContent = `${c.free_remaining} / ${c.free_limit} remaining`;
          } else if (/^\s*42\s*Prepaid Paragraphs\s*$/i.test(el.textContent)) {
            el.textContent = `${c.paid_credits} Prepaid Paragraphs`;
          } else if (/^\s*42\s*paras\s*$/i.test(el.textContent)) {
            el.textContent = `${c.paid_credits} paras`;
          }
        }
      });

      // Studio right-rail Synthesis Ledger
      const freeLeft = document.getElementById('vaani-free-left');
      const paidBal = document.getElementById('vaani-paid-bal');
      if (freeLeft) freeLeft.textContent = c.free_remaining;
      if (paidBal) paidBal.textContent = c.paid_credits;

      // Billing specific counters
      if (location.pathname === '/billing') {
        const paidNum = [...document.querySelectorAll('span, div, p')].find(el => el.children.length === 0 && el.textContent.trim() === '42' && el.parentElement?.textContent.includes('Paragraphs'));
        if (paidNum) paidNum.textContent = String(c.paid_credits);
        const freeBig = [...document.querySelectorAll('span, div')].find(el => el.children.length === 0 && el.textContent.trim() === '1' && el.parentElement?.textContent.includes('/ 5 remaining'));
        if (freeBig) freeBig.textContent = String(c.free_remaining);
      }
    } catch (_) {}
  }
  syncCredits();

  // Subtle Anime.js entrance on cards
  if (window.anime && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) {
    anime({
      targets: 'main section, main > div > div',
      opacity: [0.85, 1],
      translateY: [8, 0],
      delay: anime.stagger(35),
      duration: 420,
      easing: 'easeOutCubic'
    });
  }

  // 3. Page-Specific Wiring
  const path = location.pathname;
  if (path === '/' || path === '/studio') initStudioPage();
  else if (path === '/voices') initVoicesPage();
  else if (path === '/billing') initBillingPage();
  else if (path === '/overview') initOverviewPage();

  // ==================== VOICE STUDIO WORKBENCH ====================
  async function initStudioPage() {
    const textarea = document.getElementById('odia-script-input');
    const clearBtn = document.getElementById('clear-btn');
    const sampleBtn = document.getElementById('sample-script-btn');
    const params = new URLSearchParams(location.search);
    let selectedSpeaker = params.get('speaker') || 'sachin';
    let selectedLang = 'ory';
    let speechRate = 1.0;

    // Update char / duration / token counter live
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
    if (textarea) {
      textarea.addEventListener('input', updateScriptMeta);
      updateScriptMeta();
    }
    if (clearBtn && textarea) {
      clearBtn.addEventListener('click', () => { textarea.value = ''; updateScriptMeta(); });
    }
    if (sampleBtn && textarea) {
      const samples = [
        'ନମସ୍କାର, ମୁଁ Sachin। ଆଜି ଆମେ ଓଡ଼ିଆରେ କଥା ହେଉଛୁ। Vaani ଏବେ ଆପଣଙ୍କ ନିଜ ସ୍ୱରରେ ଓଡ଼ିଆ ପାରାଗ୍ରାଫ୍ ପଢ଼ିପାରିବ ଏବଂ ଆପଣଙ୍କ voice clone କରିପାରିବ। ଧନ୍ୟବାଦ।',
        'ଆଜି ଭୁବନେଶ୍ୱରରେ ପାଗ ଖୁବ୍ ସୁନ୍ଦର ଅଛି। ସକାଳୁ ହାଲୁକା ପବନ ବହୁଛି ଆଉ ସନ୍ଧ୍ୟା ବେଳକୁ ବର୍ଷା ହେବାର ସମ୍ଭାବନା ରହିଛି।',
        'ନମସ୍କାର ଚାଷୀ ଭାଇ, ଧାନ ଫସଲରେ ପୋକ ଲାଗିଥିଲେ ସକାଳ କିମ୍ବା ସନ୍ଧ୍ୟାରେ ନିମ୍ବ ତେଲ ସ୍ପ୍ରେ କରନ୍ତୁ।'
      ];
      let idx = 0;
      sampleBtn.addEventListener('click', () => {
        textarea.value = samples[idx++ % samples.length];
        updateScriptMeta();
      });
    }

    // Load real enrolled speakers
    let speakers = [];
    try { speakers = await (await fetch('/api/speakers')).json(); } catch (_) {}
    if (speakers.length && !speakers.some(s => s.id === selectedSpeaker)) {
      selectedSpeaker = speakers[0].id;
    }

    // Wire right-rail Voice Model card with real enrolled speakers
    const voiceHeading = [...document.querySelectorAll('h3, h2, span, div')].find(el => el.children.length === 0 && el.textContent.trim() === 'Voice Model');
    const voiceCard = voiceHeading?.closest('div.rounded-2xl, div.bg-surface-container');
    if (voiceCard && speakers.length) {
      const activeBox = voiceCard.querySelector('.rounded-xl');
      const quickList = voiceCard.querySelector('.flex.flex-col.gap-2, .space-y-2');
      const renderSpeakerUI = () => {
        const cur = speakers.find(s => s.id === selectedSpeaker) || speakers[0];
        if (activeBox) {
          const nameEl = activeBox.querySelector('h4, .font-semibold');
          if (nameEl) nameEl.textContent = cur.name;
          const descEl = activeBox.querySelector('p, .text-on-surface-variant');
          if (descEl) descEl.textContent = `Enrolled Voice ID: ${cur.id}`;
          const prevBtn = activeBox.querySelector('button');
          if (prevBtn) {
            prevBtn.onclick = () => {
              const a = new Audio(`/enrolled/${encodeURIComponent(cur.id)}.wav`);
              a.play().catch(() => toast('Reference preview unavailable.'));
            };
          }
        }
        if (quickList) {
          quickList.innerHTML = speakers.map(s => `
            <button type="button" data-spk="${s.id}" class="w-full text-left flex items-center gap-3 p-2.5 rounded-xl transition-colors ${s.id === selectedSpeaker ? 'bg-primary text-on-primary' : 'bg-surface-container-low hover:bg-surface-container-high text-on-surface'}">
              <span class="w-8 h-8 rounded-lg flex items-center justify-center font-semibold text-xs ${s.id === selectedSpeaker ? 'bg-on-primary/15 text-on-primary' : 'bg-surface-container-highest text-on-surface'}">${s.name.slice(0,2).toUpperCase()}</span>
              <span class="min-w-0 flex-1"><span class="block text-sm font-medium truncate">${s.name}</span><span class="block text-xs opacity-75 truncate">${s.id}</span></span>
            </button>
          `).join('');
          quickList.querySelectorAll('[data-spk]').forEach(b => {
            b.onclick = () => { selectedSpeaker = b.dataset.spk; renderSpeakerUI(); };
          });
        }
      };
      renderSpeakerUI();
    }

    // Wire Language Mode pills
    document.querySelectorAll('button').forEach(b => {
      const t = b.textContent.trim();
      if (t.startsWith('Odia')) b.addEventListener('click', () => { selectedLang = 'ory'; toast('Language: Odia'); });
      else if (t === 'Hindi') b.addEventListener('click', () => { selectedLang = 'hi'; toast('Language: Hindi'); });
      else if (t.startsWith('English')) b.addEventListener('click', () => { selectedLang = 'en'; toast('Language: English'); });
      else if (t.startsWith('Mixed')) b.addEventListener('click', () => { selectedLang = 'ory'; toast('Language: Odia + English Mix'); });
    });

    // Wire Speech Rate range slider
    document.querySelectorAll('input[type="range"]').forEach((sl, i) => {
      if (i === 0) {
        sl.min = '0.80'; sl.max = '1.25'; sl.step = '0.05'; sl.value = '1.00';
        sl.addEventListener('input', () => { speechRate = parseFloat(sl.value); });
      }
    });

    // Tag Synthesis Ledger numbers so syncCredits updates them cleanly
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

    // Wire Generate Odia Audio + Inject 3D GLSL Shader Orb into Neural Voice Synthesis card
    const genBtn = [...document.querySelectorAll('button')].find(b => b.textContent.includes('Generate Odia Audio'));
    const synthCard = genBtn?.closest('div.rounded-2xl, div.bg-surface-container');
    let setOrbActive = () => {};
    if (synthCard && window.THREE) {
      const iconWrap = synthCard.querySelector('.w-12, .rounded-xl, .bg-primary');
      if (iconWrap) {
        iconWrap.innerHTML = '<canvas id="vaani-orb" width="56" height="56" style="width:52px;height:52px;display:block"></canvas>';
        iconWrap.style.background = 'transparent';
        iconWrap.style.padding = '0';
        const canvas = document.getElementById('vaani-orb');
        const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
        renderer.setSize(56, 56, false);
        const scene = new THREE.Scene();
        const cam = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
        cam.position.z = 3.0;
        const uniforms = {
          uTime: { value: 0 }, uEnergy: { value: 0.18 },
          uA: { value: new THREE.Color('#1e2935') }, uB: { value: new THREE.Color('#7895b2') }, uC: { value: new THREE.Color('#a9dfff') }
        };
        const mat = new THREE.ShaderMaterial({
          uniforms, transparent: true,
          vertexShader: `uniform float uTime, uEnergy; varying vec3 vN, vP; varying float vD;
            void main(){ vec3 p=position; float w=sin(p.x*3.5+uTime*(1.4+uEnergy*3.0))*cos(p.y*3.2-uTime*1.6);
            float d=w*(0.05+uEnergy*0.14); p+=normal*d; vN=normalize(normalMatrix*normal); vP=(modelViewMatrix*vec4(p,1.)).xyz; vD=d;
            gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.); }`,
          fragmentShader: `uniform vec3 uA, uB, uC; uniform float uTime, uEnergy; varying vec3 vN, vP; varying float vD;
            void main(){ float f=pow(1.-max(dot(normalize(-vP),normalize(vN)),0.),2.2);
            vec3 c=mix(mix(uA,uB,.5+.5*sin(vD*16.+uTime)),uC,f*(.55+uEnergy*.4)); gl_FragColor=vec4(c,.96); }`
        });
        const orb = new THREE.Mesh(new THREE.IcosahedronGeometry(1, 4), mat);
        scene.add(orb);
        let targetE = 0.18, curE = 0.18;
        setOrbActive = on => { targetE = on ? 1.0 : 0.18; };
        const clk = new THREE.Clock();
        (function loop() {
          requestAnimationFrame(loop);
          const dt = clk.getDelta();
          uniforms.uTime.value += dt;
          curE += (targetE - curE) * 0.1;
          uniforms.uEnergy.value = curE;
          orb.rotation.y += dt * (0.4 + curE * 1.8);
          orb.rotation.x += dt * 0.2;
          renderer.render(scene, cam);
        })();
      }
    }

    // Wire Generated Audio Player Card
    const playerTitle = [...document.querySelectorAll('*')].find(el => el.children.length === 0 && el.textContent.includes('Generated Audio'));
    const playerCard = playerTitle?.closest('div.rounded-2xl, div.bg-surface-container');
    const audioEl = new Audio();
    audioEl.addEventListener('play', () => setOrbActive(true));
    audioEl.addEventListener('pause', () => setOrbActive(false));
    audioEl.addEventListener('ended', () => setOrbActive(false));

    if (playerCard) {
      const playBtn = playerCard.querySelector('button.rounded-full, button.bg-primary');
      if (playBtn) {
        playBtn.onclick = () => {
          if (!audioEl.src) return toast('Generate an audio take first.');
          audioEl.paused ? audioEl.play() : audioEl.pause();
        };
      }
      playerCard.querySelectorAll('button').forEach(b => {
        const m = b.textContent.trim().match(/^(\d+(?:\.\d+)?)x$/);
        if (m) b.onclick = () => { audioEl.playbackRate = parseFloat(m[1]); toast(`Playback speed ${m[1]}x`); };
      });
    }

    if (genBtn && textarea) {
      const origHtml = genBtn.innerHTML;
      genBtn.onclick = async () => {
        const text = textarea.value.trim();
        if (!text) return toast('Enter an Odia or mixed paragraph first.', true);
        genBtn.disabled = true;
        genBtn.textContent = 'Synthesizing Odia Audio…';
        setOrbActive(true);
        try {
          const r = await fetch('/api/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              speaker: selectedSpeaker,
              text,
              language: selectedLang,
              speed: speechRate,
              brand_safe: true,
            })
          });
          const d = await r.json();
          if (d.credits) syncCredits();
          if (d.error) throw new Error(d.error);
          audioEl.src = d.audio_url;
          audioEl.play().catch(() => {});
          if (playerCard) {
            const dlBtn = [...playerCard.querySelectorAll('button, a')].find(x => x.textContent.includes('Download WAV'));
            if (dlBtn) {
              dlBtn.onclick = () => {
                const a = document.createElement('a');
                a.href = d.audio_url; a.download = `vaani_${selectedSpeaker}.wav`; a.click();
              };
            }
          }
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

    // Wire Test in Studio + preview on existing cards or render enrolled speakers
    const grid = [...document.querySelectorAll('div')].find(d => d.className.includes('grid') && d.textContent.includes('Jogesh') && d.textContent.includes('Debashis'));
    if (grid && speakers.length) {
      grid.innerHTML = speakers.map(s => `
        <div class="bg-surface-container rounded-2xl p-space-md flex flex-col justify-between gap-space-md shadow-sm">
          <div class="flex items-start justify-between gap-2">
            <div>
              <h3 class="font-headline-sm text-headline-sm text-on-surface font-semibold">${s.name}</h3>
              <p class="font-body-sm text-body-sm text-on-surface-variant">ID: ${s.id}</p>
            </div>
            <span class="px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container font-label-sm text-label-sm font-semibold">Verified</span>
          </div>
          <p class="font-body-sm text-body-sm text-on-surface-variant line-clamp-2">${s.ref_text || 'Enrolled reference voice ready for Odia & multilingual cloning.'}</p>
          <div class="flex items-center gap-2 pt-2">
            <a href="/studio?speaker=${encodeURIComponent(s.id)}" class="flex-1 py-2 px-3 rounded-lg bg-primary text-on-primary font-label-md text-label-md text-center hover:bg-primary-container transition-colors">Test in Studio</a>
            <button type="button" data-prev="${s.id}" class="py-2 px-3 rounded-lg bg-surface-container-highest text-on-surface font-label-md text-label-md hover:bg-surface-dim transition-colors">Preview</button>
          </div>
        </div>
      `).join('');
      grid.querySelectorAll('[data-prev]').forEach(b => {
        b.onclick = () => new Audio(`/enrolled/${encodeURIComponent(b.dataset.prev)}.wav`).play().catch(() => toast('Preview unavailable'));
      });
    }

    // Wire Mic Recording + Upload + Consent + Enroll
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
      if (takes.length) {
        const listWrap = [...document.querySelectorAll('*')].find(el => el.children.length === 0 && el.textContent.includes('Recent Voiceover Proofs'))?.closest('div.flex-col, div.space-y-4');
        if (listWrap) {
          const rows = listWrap.querySelectorAll('.rounded-2xl');
          takes.slice(0, rows.length).forEach((t, i) => {
            const titleEl = rows[i].querySelector('h4, .font-semibold');
            if (titleEl) titleEl.textContent = t.name;
            const playB = rows[i].querySelector('button.rounded-full');
            if (playB) playB.onclick = () => new Audio(t.url).play();
            const wavB = [...rows[i].querySelectorAll('button, a')].find(x => x.textContent.includes('WAV'));
            if (wavB) wavB.onclick = () => { const a = document.createElement('a'); a.href = t.url; a.download = t.name; a.click(); };
          });
        }
      }
    } catch (_) {}
  }
})();
