/* ==========================================================================
   Terabox Sync — front-end logic (vanilla JS, talks to Python through pywebview)
   ========================================================================== */
(() => {
  'use strict';

  const ICONS = {
    cloudUpload: '<path d="M12 13v8"/><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="m8 17 4-4 4 4"/>',
    cloud: '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
    settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    folder: '<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/>',
    folderPlus: '<path d="M12 10v6"/><path d="M9 13h6"/><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    monitor: '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    checkCircle: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    alertTriangle: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" x2="12" y1="9" y2="13"/><line x1="12" x2="12.01" y1="17" y2="17"/>',
    alertCircle: '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    inbox: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    play: '<polygon points="6 3 20 12 6 21 6 3"/>',
    refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
    copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    move: '<path d="M5 9l-3 3 3 3"/><path d="M2 12h14"/><path d="M19 9l3 3-3 3"/><path d="M22 12H8"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    chevronLeft: '<path d="m15 18-6-6 6-6"/>',
    chevronRight: '<path d="m9 18 6-6-6-6"/>',
    arrowUp: '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" x2="8.12" y1="4" y2="15.88"/><line x1="14.47" x2="20" y1="14.48" y2="20"/><line x1="8.12" x2="12" y1="8.12" y2="12"/>',
    clipboard: '<rect width="8" height="4" x="8" y="2" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>',
    pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
  };

  const $ = (id) => document.getElementById(id);

  let S = null;            // latest state snapshot from Python
  let started = false;
  let demoMode = null;
  let pendingAction = null;   // optimistic feedback until the engine's state catches up
  let pendingRev = 0;
  let pendingTimer = 0;
  let logSig = '';
  let logClearSeq = 0;
  let lastFocusBeforeModal = null;
  let lastMode = null;     // previous view mode (drives one-off celebration)
  let settingsKeyPending = false;  // session key submitted from Settings, waiting for engine state
  let settingsKeyStartRev = 0;
  let settingsKeyFailed = false;
  let activeView = 'sync';   // 'sync' | 'files' | 'logs'
  let lastFilesSig = '';

  // ------------------------------------------------------------------ helpers
  const esc = (value) => String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  function icon(name, cls) {
    return `<svg${cls ? ` class="${cls}"` : ''} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
  }

  function fmtBytes(n) {
    n = Number(n) || 0;
    if (n <= 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    let v = n;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
    return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
  }

  function fmtTime(ts) {
    try { return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }
    catch (e) { return ''; }
  }

  function fmtRelative(ts) {
    if (!ts) return '';
    const diff = Math.max(0, Date.now() / 1000 - ts);
    if (diff < 45) return 'just now';
    const m = Math.floor(diff / 60);
    if (m < 60) return `${m} minute${m === 1 ? '' : 's'} ago`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h} hour${h === 1 ? '' : 's'} ago`;
    const d = Math.floor(h / 24);
    if (d === 1) return 'yesterday';
    if (d < 7) return `${d} days ago`;
    try { return new Date(ts * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' }); }
    catch (e) { return ''; }
  }

  function fmtDate(ts) {
    if (!ts) return '—';
    try { return new Date(Number(ts) * 1000).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' }); }
    catch (e) { return '—'; }
  }

  function normPath(p) {
    const parts = String(p || '').replace(/\\/g, '/').split('/').filter((x) => x && x !== '.' && x !== '..');
    return '/' + parts.join('/');
  }

  function parentPath(p) {
    const clean = normPath(p);
    const i = clean.lastIndexOf('/');
    return i <= 0 ? '/' : clean.slice(0, i);
  }

  function baseName(p) {
    const parts = normPath(p).split('/').filter(Boolean);
    return parts.length ? parts[parts.length - 1] : '/';
  }

  function errText(err) {
    if (!err) return 'Something went wrong.';
    let m = (err && err.message) ? err.message : String(err);
    m = m.replace(/^Error invoking Python:\s*/i, '').replace(/^Error:\s*/i, '');
    return m || 'Something went wrong.';
  }

  // Mirror the Python redactor: copied text must never contain a cookie/token.
  function redactText(value) {
    return String(value == null ? '' : value)
      .replace(/\bcookie[ \t]*:[ \t]*[^\r\n"']{1,4000}/gi, 'cookie: <redacted>')
      .replace(/\b(ndus|bdusstoken|bdstoken|csrftoken|stoken|ptoken|bduss|jstoken|ndut_fmt|afuserid)=[^\s;,'")]+/gi, '$1=<redacted>');
  }

  async function copyToClipboard(text) {
    const clean = redactText(text).trim();
    if (!clean) return false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(clean);
        return true;
      }
    } catch (e) {}
    try {
      const ta = document.createElement('textarea');
      ta.value = clean;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      if (ok) return true;
    } catch (e) {}
    try {
      const res = await callApi('copy_text', clean);
      return !!(res && res.ok);
    } catch (e) {
      return false;
    }
  }

  async function copyActivity() {
    const logs = ((S && S.logs) || []).filter((l) => l.id > logClearSeq);
    if (!logs.length) { showToast('There is no activity to copy yet.', 'info'); return; }
    const lines = logs.slice().reverse().map((l) => `[${fmtTime(l.ts)}] ${(l.level || 'info').toUpperCase()}: ${l.message || ''}`);
    const ok = await copyToClipboard(lines.join('\n'));
    showToast(ok ? `Copied ${lines.length} activity entries (sensitive values removed).` : 'Could not copy to the clipboard.', ok ? 'success' : 'error');
  }

  async function copyErrors() {
    const logs = ((S && S.logs) || []).filter((l) => l.id > logClearSeq && (l.level === 'error' || l.level === 'warn'));
    const lastError = S && S.stats && S.stats.last_error;
    const lines = [];
    if (lastError) lines.push(`Status: ${lastError}`);
    for (const l of logs.slice().reverse()) lines.push(`[${fmtTime(l.ts)}] ${(l.level || 'warn').toUpperCase()}: ${l.message || ''}`);
    if (!lines.length) { showToast('There are no errors to copy.', 'info'); return; }
    const ok = await copyToClipboard(lines.join('\n'));
    showToast(ok ? 'Copied error details (sensitive values removed).' : 'Could not copy to the clipboard.', ok ? 'success' : 'error');
  }

  async function callApi(name, ...args) {
    if (demoMode) return demoApi(name, ...args);
    if (!window.pywebview || !window.pywebview.api || typeof window.pywebview.api[name] !== 'function') {
      throw new Error('The app bridge is not ready yet. Please try again in a moment.');
    }
    return window.pywebview.api[name](...args);
  }

  // ------------------------------------------------------------------ PHI motion core
  // One shared, sleeping frame clock: it starts with the first subscriber and stops with the last.
  const reduceMotion = () => {
    try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; }
    catch (e) { return false; }
  };

  const Clock = (() => {
    const subs = new Set();
    let raf = 0;
    let last = 0;

    function frame(now) {
      raf = 0;
      const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
      last = now;
      for (const fn of Array.from(subs)) {
        let keep = false;
        try { keep = fn(dt) === true; } catch (e) { keep = false; }
        if (!keep) subs.delete(fn);
      }
      if (subs.size && !document.hidden) raf = requestAnimationFrame(frame);
    }

    function wake() {
      if (raf || document.hidden) return;
      last = performance.now();
      raf = requestAnimationFrame(frame);
    }

    function add(fn) {
      if (reduceMotion()) return;
      subs.add(fn);
      wake();
    }

    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) wake();
    });
    return { add };
  })();

  const cssColor = (() => {
    const cache = {};
    return (name) => {
      if (cache[name]) return cache[name];
      let value = '';
      try { value = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); } catch (e) {}
      cache[name] = value || '#171717';
      return cache[name];
    };
  })();

  // Click-through pixel sparks (PHI ParticleLayer): pops on decisive presses, confetti when sync lands.
  const Sparks = (() => {
    const parts = [];
    const MAX = 160;
    let ticking = false;

    function tick(dt) {
      for (let i = parts.length - 1; i >= 0; i--) {
        const p = parts[i];
        p.age += dt;
        const k = p.age / p.life;
        if (k >= 1) {
          if (p.el && p.el.parentNode) p.el.parentNode.removeChild(p.el);
          parts.splice(i, 1);
          continue;
        }
        const damp = Math.exp(-p.drag * dt);
        p.vx *= damp;
        p.vy = p.vy * damp + p.g * dt;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.rot += p.spin * dt;
        const alpha = k < 0.55 ? 1 : Math.max(0, (1 - k) / 0.45);
        const scale = 1 - 0.45 * k;
        p.el.style.opacity = alpha.toFixed(2);
        p.el.style.transform = `translate3d(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px, 0) rotate(${p.rot.toFixed(2)}rad) scale(${scale.toFixed(3)})`;
      }
      if (!parts.length) { ticking = false; return false; }
      return true;
    }

    function addPart(p) {
      const layer = $('sparkLayer');
      if (!layer || parts.length >= MAX) return;
      const el = document.createElement('i');
      el.className = 'spark' + (p.plus ? ' plus' : '');
      el.style.width = p.size.toFixed(1) + 'px';
      el.style.height = p.size.toFixed(1) + 'px';
      if (p.plus) el.style.color = p.color; else el.style.background = p.color;
      layer.appendChild(el);
      p.el = el;
      p.age = 0;
      p.rot = Math.random() * Math.PI;
      p.spin = p.spin || 0;
      p.x = p.x - p.size / 2;
      p.y = p.y - p.size / 2;
      parts.push(p);
      if (!ticking) { ticking = true; Clock.add(tick); }
    }

    function pop(x, y, colors, scale) {
      if (reduceMotion() || !colors || !colors.length) return;
      const s = scale || 1;
      for (let i = 0; i < 9; i++) {
        const a = -Math.PI / 2 + (Math.random() - 0.5) * Math.PI * 1.5;
        const sp = (90 + Math.random() * 110) * s;
        addPart({
          x, y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp - 30,
          life: 0.42 + Math.random() * 0.22, size: 3 + Math.random() * 1.2,
          color: colors[i % colors.length], g: 320, drag: 2.2,
        });
      }
    }

    function confetti(x, y) {
      if (reduceMotion()) return;
      const palette = [cssColor('--phi-ink'), cssColor('--phi-red'), cssColor('--phi-orange'), cssColor('--phi-orange'), cssColor('--phi-bar')];
      for (let i = 0; i < 34; i++) {
        const a = -Math.PI / 2 + (Math.random() - 0.5) * 2.3;
        const sp = 240 + Math.random() * 340;
        const plus = i % 9 === 8;
        addPart({
          x, y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp,
          life: 1.1 + Math.random() * 0.9, size: plus ? 6 : 4 + Math.random() * 2,
          color: palette[i % palette.length], g: 980, drag: 1.4, plus,
          spin: (Math.random() - 0.5) * 8,
        });
      }
    }

    return { pop, confetti };
  })();

  // Stat numbers tween in place (OutCubic, 420ms); a freshly revealed row snaps instead.
  function setStat(el, value, cls, snap) {
    const target = Number(value) || 0;
    if (!el) return;
    const had = Object.prototype.hasOwnProperty.call(el.dataset, 'shown');
    const prev = had ? Number(el.dataset.shown) : target;
    el.dataset.shown = String(target);
    el.className = `stat-value${cls ? ' ' + cls : ''}`;
    if (prev === target || snap || !had || reduceMotion()) {
      el._tw = null;
      el.textContent = String(target);
      return;
    }
    const tw = { t: 0 };
    el._tw = tw;
    Clock.add((dt) => {
      if (el._tw !== tw) return false;
      tw.t = Math.min(1, tw.t + dt / 0.42);
      const k = 1 - Math.pow(1 - tw.t, 3);
      el.textContent = String(Math.round(prev + (target - prev) * k));
      if (tw.t >= 1) { el._tw = null; return false; }
      return true;
    });
  }

  // Dot-matrix wordmark "TERABOX SYNC": dots cascade in once, then a single red
  // signal pixel walks the word left to right and rests between sweeps (PHI WordMark).
  const WORDMARK_GLYPHS = {
    T: ['11111', '00100', '00100', '00100', '00100', '00100', '00100'],
    E: ['11111', '10000', '10000', '11110', '10000', '10000', '11111'],
    R: ['11110', '10001', '10001', '11110', '10100', '10010', '10001'],
    A: ['01110', '10001', '10001', '11111', '10001', '10001', '10001'],
    B: ['11110', '10001', '10001', '11110', '10001', '10001', '11110'],
    O: ['01110', '10001', '10001', '10001', '10001', '10001', '01110'],
    X: ['10001', '10001', '01010', '00100', '01010', '10001', '10001'],
    S: ['01111', '10000', '10000', '01111', '00001', '00001', '11110'],
    Y: ['10001', '10001', '01010', '00100', '00100', '00100', '00100'],
    N: ['10001', '11001', '10101', '10101', '10101', '10011', '10001'],
    C: ['01110', '10001', '10000', '10000', '10000', '10001', '01110'],
  };
  let wordmarkTimer = 0;

  function renderWordmark(text) {
    const host = $('brandMark');
    if (!host) return;
    clearInterval(wordmarkTimer);
    wordmarkTimer = 0;
    host.classList.remove('wm-anim');

    const step = 3.25;
    const r = 1.22;
    const pad = 1.6;
    const wordGap = 3;
    const placed = [];
    let col = 0;
    let maxCol = 0;
    for (const ch of String(text).toUpperCase()) {
      const rows = WORDMARK_GLYPHS[ch];
      if (!rows) { col += wordGap; continue; }
      for (let row = 0; row < 7; row++) {
        for (let c = 0; c < 5; c++) {
          if (rows[row][c] !== '1') continue;
          placed.push({ col: col + c, row, delay: Math.round((col + c) * 11 + row * 15) });
          if (col + c > maxCol) maxCol = col + c;
        }
      }
      col += 6;
    }
    const width = maxCol * step + pad * 2;
    const height = 6 * step + pad * 2;
    placed.forEach((d) => {
      d.cx = pad + d.col * step;
      d.cy = pad + d.row * step;
    });
    const dotsSvg = placed.map((d) =>
      `<circle class="wm-dot" cx="${d.cx.toFixed(2)}" cy="${d.cy.toFixed(2)}" r="${r}" style="fill:var(--phi-ink);--d:${d.delay}"/>`
    ).join('');
    host.innerHTML = `<svg width="${width.toFixed(1)}" height="${height.toFixed(1)}" viewBox="0 0 ${width.toFixed(1)} ${height.toFixed(1)}" role="img" aria-label="${esc(text)}"><title>${esc(text)}</title>${dotsSvg}</svg>`;
    if (reduceMotion() || !placed.length) return;

    // One-time dot cascade (CSS handles the stagger through --d).
    void host.offsetWidth;
    host.classList.add('wm-anim');

    const dots = Array.from(host.querySelectorAll('.wm-dot'));
    const ink = cssColor('--phi-ink');
    const red = cssColor('--phi-red');
    const span = maxCol + 1 + 20; // sweep + a quiet rest before it loops
    let phase = 0;
    let lit = [];
    const clearLit = () => {
      for (const item of lit) {
        item.el.setAttribute('r', String(r));
        if (item.wasRed) item.el.style.fill = ink;
      }
      lit = [];
    };
    const paint = () => {
      clearLit();
      const head = phase - 10;
      if (head < 0 || head > maxCol) return;
      const crestRow = phase % 7;
      for (let i = 0; i < placed.length; i++) {
        const d = placed[i];
        if (d.col !== head && d.col !== head - 1) continue;
        const el = dots[i];
        const isCrest = d.col === head && d.row === crestRow;
        const scale = isCrest ? 1.6 : d.col === head ? 1.22 : 1.08;
        el.setAttribute('r', (r * scale).toFixed(2));
        if (isCrest) el.style.fill = red;
        lit.push({ el, wasRed: isCrest });
      }
    };
    wordmarkTimer = setInterval(() => {
      if (document.hidden) return;
      phase = (phase + 1) % span;
      paint();
    }, 180);
  }

  // ------------------------------------------------------------------ view model
  function computeView(st) {
    const setup = st.setup;
    const conn = st.connection;
    const sync = st.sync;
    const p = st.progress || {};
    const stats = st.stats;
    const phase = p.phase || 'idle';
    const busy = !!sync.busy;
    const paused = !!sync.paused;
    const btn = (label, action, opts = {}) => ({
      label, action, variant: opts.variant || 'primary', disabled: !!opts.disabled, spinner: !!opts.spinner,
    });

    let mode;
    if (!setup.has_folder) mode = setup.folder_missing ? 'folder_missing' : 'onboarding';
    else if (conn.login_active) mode = 'login';
    else if (!conn.connected) mode = conn.has_saved_session ? 'reconnect' : 'needs_connect';
    else if (paused && busy) mode = 'pausing';
    else if (paused) mode = 'paused';
    else if (busy) mode = 'syncing';
    else if (stats.last_result === 'offline') mode = 'offline';
    else if (stats.last_result === 'partial' || stats.last_result === 'error' || stats.last_result === 'auth') mode = 'attention';
    else if (stats.last_result === 'ok') mode = 'in_sync';
    else mode = 'ready';

    const v = {
      mode, eyebrow: 'SYNC STATUS', title: '', sub: '', tone: 'idle',
      primary: null, secondary: null, progress: null, showStats: !!setup.has_folder, last: '',
    };

    switch (mode) {
      case 'onboarding':
        v.eyebrow = 'GET STARTED';
        v.title = 'Mirror a folder to Terabox';
        v.sub = 'Pick a folder on this PC. Every file and subfolder inside it will appear in your Terabox account with the same structure — automatically kept up to date.';
        v.primary = btn('Choose folder', 'choose');
        v.tone = 'idle';
        v.showStats = false;
        break;
      case 'folder_missing':
        v.eyebrow = 'FOLDER NOT FOUND';
        v.title = 'We can’t find your sync folder';
        v.sub = `The folder ${setup.local_root} is no longer available. Reconnect the drive, or choose a folder again.`;
        v.primary = btn('Choose folder', 'choose');
        v.tone = 'warn';
        v.showStats = false;
        break;
      case 'needs_connect':
        v.eyebrow = 'ONE MORE STEP';
        v.title = 'Connect your Terabox account';
        v.sub = 'Sign in once in the Chrome window that opens. Your session is remembered on this PC and reused in the background.';
        v.primary = btn('Connect Terabox', 'connect');
        v.tone = 'busy';
        break;
      case 'reconnect':
        v.eyebrow = 'ACCOUNT';
        v.title = 'Reconnect your Terabox account';
        v.sub = 'Your saved Terabox session has expired. Sign in again to continue mirroring your folder.';
        v.primary = btn('Reconnect Terabox', 'connect');
        v.tone = 'warn';
        break;
      case 'login':
        if (conn.login_method === 'key') {
          v.eyebrow = 'CHECKING KEY';
          v.title = 'Checking your session key…';
          v.sub = 'Terabox is confirming the key with your account. This takes a few seconds.';
          v.progress = { indeterminate: true, value: 0, label: 'Connecting to Terabox…', pct: '' };
          v.tone = 'busy';
          v.showStats = false;
          break;
        }
        v.eyebrow = 'SIGNING IN';
        v.title = 'Finish signing in to Terabox';
        v.sub = 'A Chrome window is open. Sign in there — this screen updates by itself as soon as you’re done.';
        v.primary = btn('Cancel sign-in', 'cancel_login', { variant: 'ghost' });
        v.progress = { indeterminate: true, value: 0, label: 'Waiting for you to finish signing in…', pct: '' };
        v.tone = 'busy';
        v.showStats = false;
        break;
      case 'paused':
        v.eyebrow = 'PAUSED';
        v.title = 'Sync is paused';
        v.sub = 'New and changed files will be uploaded as soon as you resume.';
        v.primary = btn('Resume sync', 'resume');
        v.secondary = btn('Sync now', 'sync_now', { variant: 'ghost' });
        v.tone = 'warn';
        break;
      case 'pausing':
        v.eyebrow = 'PAUSING';
        v.title = 'Pausing after this file…';
        v.sub = 'Terabox Sync is finishing the current step, then it will stop until you resume.';
        v.primary = btn('Pausing…', '', { disabled: true, spinner: true });
        v.progress = progressFor(st);
        v.tone = 'busy';
        break;
      case 'syncing': {
        v.eyebrow = 'SYNCING';
        v.tone = 'busy';
        const pv = progressFor(st);
        if (phase === 'uploading') {
          v.title = 'Uploading to Terabox…';
          const cur = p.current || '';
          const filePart = p.file_total ? `file ${Math.min(p.file_index || 1, p.file_total)} of ${p.file_total}` : '';
          const pct = pv.value != null ? `${Math.round(pv.value * 100)}%` : '';
          v.sub = cur
            ? `Uploading ${cur}${filePart ? ' · ' + filePart : ''}${pct ? ' · ' + pct : ''}`
            : 'Sending your files to Terabox…';
        } else if (phase === 'deleting') {
          v.title = 'Updating Terabox…';
          v.sub = 'Removing items you deleted on this PC.';
        } else if (phase === 'creating') {
          v.title = 'Preparing folders on Terabox…';
          v.sub = 'Making sure every folder in your mirror exists.';
        } else if (phase === 'scanning') {
          v.title = 'Checking your folder…';
          v.sub = 'Comparing local files with your Terabox mirror.';
        } else if (phase === 'resting') {
          v.title = 'Taking a short break…';
          v.sub = 'Pausing between uploads to keep a natural pace. The next file starts automatically.';
        } else {
          v.title = 'Syncing with Terabox…';
          v.sub = 'Finishing up.';
        }
        v.primary = btn('Syncing…', '', { disabled: true, spinner: true });
        v.secondary = btn('Pause', 'pause', { variant: 'ghost' });
        v.progress = pv;
        break;
      }
      case 'offline':
        v.eyebrow = 'WAITING FOR INTERNET';
        v.title = 'Terabox is temporarily unreachable';
        v.sub = 'Your sign-in is still saved on this PC. Sync will resume automatically once the connection is back.';
        v.primary = btn('Retry now', 'sync_now');
        v.secondary = btn('Pause', 'pause', { variant: 'ghost' });
        v.tone = 'warn';
        break;
      case 'attention':
        v.eyebrow = 'NEEDS ATTENTION';
        v.title = 'Some items couldn’t be synced';
        v.sub = stats.last_error || 'Terabox Sync will retry automatically. Check Activity below for details.';
        v.primary = btn('Sync Now', 'sync_now');
        v.secondary = btn('Pause', 'pause', { variant: 'ghost' });
        v.tone = 'warn';
        break;
      case 'in_sync':
        v.eyebrow = 'ALL CAUGHT UP';
        v.title = 'Everything is in sync';
        v.sub = 'Your folder and its Terabox mirror match.';
        v.primary = btn('Sync Now', 'sync_now');
        v.secondary = btn('Pause', 'pause', { variant: 'ghost' });
        v.tone = 'success';
        break;
      case 'ready':
      default:
        v.eyebrow = 'READY';
        v.title = 'Ready to sync';
        v.sub = 'Your folder is connected. Run the first sync, or simply let changes upload automatically.';
        v.primary = btn('Sync Now', 'sync_now');
        v.secondary = btn('Pause', 'pause', { variant: 'ghost' });
        v.tone = 'idle';
    }

    // Show the click immediately instead of waiting for the engine's next state push.
    if (pendingAction && v.primary && !v.primary.spinner) {
      const labels = {
        choose: 'Opening folder picker…', connect: 'Opening Chrome…',
        sync_now: 'Starting sync…', pause: 'Pausing…',
        resume: 'Resuming…', cancel_login: 'Cancelling…',
      };
      const label = labels[pendingAction];
      if (label) v.primary = btn(label, '', { disabled: true, spinner: true });
    }

    v.last = buildLastLine(st, mode);
    return v;
  }

  function progressFor(st) {
    const p = st.progress || {};
    const phase = p.phase;
    const total = Number(p.total) || 0;
    const done = Number(p.done) || 0;
    if (phase === 'uploading') {
      const value = total > 0 ? Math.min(1, Math.max(0, (done + (Number(p.file_progress) || 0)) / total)) : 0;
      const bytesTotal = Number(p.bytes_total) || 0;
      const bytesDone = Number(p.bytes_uploaded) || 0;
      const bytesPart = bytesTotal > 0 ? `${fmtBytes(Math.min(bytesTotal, bytesDone))} of ${fmtBytes(bytesTotal)} uploaded` : '';
      const countPart = total > 0 ? `${Math.min(total, done + 1)} of ${total} changes` : '';
      return {
        indeterminate: false,
        value,
        label: [bytesPart, countPart].filter(Boolean).join(' · ') || 'Uploading your files…',
        pct: `${Math.round(value * 100)}%`,
      };
    }
    if (phase === 'deleting' || phase === 'creating') {
      const value = total > 0 ? Math.min(1, done / total) : 0;
      return {
        indeterminate: total === 0,
        value,
        label: phase === 'deleting' ? 'Removing deleted items on Terabox…' : 'Creating folders on Terabox…',
        pct: total > 0 ? `${Math.round(value * 100)}%` : '',
      };
    }
    if (phase === 'scanning') return { indeterminate: true, value: 0, label: 'Scanning your folder…', pct: '' };
    if (phase === 'resting') return { indeterminate: true, value: 0, label: 'Resting between uploads…', pct: '' };
    return { indeterminate: true, value: 0, label: 'Working…', pct: '' };
  }

  function buildLastLine(st, mode) {
    const stats = st.stats;
    if (mode === 'onboarding') return 'Your files stay on this PC — nothing is moved.';
    if (mode === 'folder_missing') return 'Nothing is uploaded while the folder is unavailable.';
    if (mode === 'paused' || mode === 'pausing') return 'Auto-sync is paused';
    if (mode === 'login' || mode === 'needs_connect' || mode === 'reconnect') return 'Your sign-in is stored on this PC only';
    if (mode === 'syncing') return stats.last_sync_at ? `Last synced ${fmtRelative(stats.last_sync_at)}` : 'First sync in progress';
    if (mode === 'attention') return stats.last_sync_at ? `Last successful sync ${fmtRelative(stats.last_sync_at)}` : 'No successful sync yet';
    if (stats.last_sync_at) return `Last synced ${fmtRelative(stats.last_sync_at)}`;
    return 'Not synced yet';
  }

  // ------------------------------------------------------------------ rendering
  function render() {
    if (!S) return;
    const v = computeView(S);
    renderPill(S, v);
    renderHero(S, v);
    renderFolder(S);
    renderAccount(S);
    renderSettingsSessionState();
    renderLogs(S);
    $('footerLeft').textContent = `Terabox Sync v${S.version || '1.0.0'}`;

    // One-off celebration when a sync run lands in "all caught up".
    if (v.mode !== lastMode) {
      if (v.mode === 'in_sync' && lastMode && ['syncing', 'pausing', 'attention', 'ready'].includes(lastMode) && !document.hidden) {
        const r = $('hero').getBoundingClientRect();
        Sparks.confetti(r.left + r.width * 0.5, r.top + 10);
      }
      lastMode = v.mode;
    }

    if (activeView === 'files') {
      const sig = `${S.stats.files}:${S.stats.last_sync_at}:${S.sync.busy}`;
      if (sig !== lastFilesSig) {
        lastFilesSig = sig;
        FileManager.invalidate();
      }
      FileManager.places();
      document.title = 'Terabox Files · Terabox Sync';
      return;
    }
    if (activeView === 'logs') {
      renderLogsPage();
      document.title = 'Logs · Terabox Sync';
      return;
    }

    // Live taskbar / title text while uploading.
    if (v.mode === 'syncing' && v.progress && !v.progress.indeterminate) {
      document.title = `${Math.round(v.progress.value * 100)}% — Uploading · Terabox Sync`;
    } else if (v.mode === 'in_sync') {
      document.title = 'In sync · Terabox Sync';
    } else {
      document.title = 'Terabox Sync';
    }
  }

  function renderPill(st, v) {
    const pill = $('connPill');
    const conn = st.connection;
    const sync = st.sync;
    let cls = '';
    let text = 'Not connected';
    if (conn.login_active) { cls = 'warn'; text = 'Signing in…'; }
    else if (conn.connected) {
      if (sync.busy && !sync.paused) { cls = 'busy'; text = 'Syncing…'; }
      else if (sync.paused) { cls = 'warn'; text = 'Paused'; }
      else if (st.stats && st.stats.last_result === 'offline') { cls = 'warn'; text = 'Reconnecting…'; }
      else { cls = 'ok'; text = 'Connected'; }
    }
    pill.className = `pill${cls ? ' ' + cls : ''}`;
    $('connPillText').textContent = text;
  }

  function renderHero(st, v) {
    const hero = $('hero');
    const animated = v.mode === 'syncing';
    const resting = animated && v.title === 'Taking a short break…';
    hero.className = `hero tone-${v.tone}${animated ? ' is-syncing' : ''}${resting ? ' is-resting' : ''}`;
    $('syncFlight').hidden = !animated;
    $('heroTitle').textContent = v.title;
    $('heroSub').textContent = v.sub;

    // progress
    const area = $('progressArea');
    if (v.progress) {
      area.hidden = false;
      const track = $('progressTrack');
      track.classList.toggle('indeterminate', !!v.progress.indeterminate);
      track.classList.toggle('success', !!v.progress.success);
      $('progressFill').style.width = v.progress.indeterminate ? '36%' : `${Math.round(Math.max(0, Math.min(1, v.progress.value || 0)) * 100)}%`;
      $('progressLabel').textContent = v.progress.label || '';
      $('progressPct').textContent = v.progress.pct || '';
    } else {
      area.hidden = true;
    }

    // stats
    const statsRow = $('statsRow');
    const wasHidden = statsRow.hidden;
    statsRow.hidden = !v.showStats;
    if (v.showStats) {
      const p = st.progress || {};
      const busy = !!st.sync.busy;
      const total = Number(p.total) || 0;
      const done = Number(p.done) || 0;
      const uploaded = Number(p.uploaded) || 0;
      const deleted = Number(p.deleted) || 0;
      const failed = Number(p.failed) || 0;
      const remaining = busy ? Math.max(0, total - done) : 0;
      const synced = Number(st.stats.files) || 0;
      const snap = wasHidden; // first reveal (or return from a hidden state) snaps; in-place updates tween
      setStat($('statUploaded'), uploaded, uploaded > 0 ? 'accent' : 'dim', snap);
      setStat($('statDeleted'), deleted, deleted > 0 ? '' : 'dim', snap);
      setStat($('statRemaining'), remaining, remaining > 0 ? '' : 'dim', snap);
      setStat($('statFailed'), failed, failed > 0 ? 'bad' : 'dim', snap);
      setStat($('statSynced'), synced, synced > 0 ? 'good' : 'dim', snap);
    }

    applyButton($('btnPrimary'), v.primary);
    applyButton($('btnSecondary'), v.secondary);

    const hasErrors = (st.logs || []).some((l) => l.id > logClearSeq && (l.level === 'error' || l.level === 'warn'))
      || (!!(st.stats && st.stats.last_error) && (v.mode === 'attention' || v.mode === 'offline'));
    $('btnCopyErrors').hidden = !hasErrors;

    const last = $('heroLast');
    last.innerHTML = v.last ? `${icon('clock')}<span>${esc(v.last)}</span>` : '';
  }

  function applyButton(el, def) {
    if (!def) {
      el.hidden = true;
      el.dataset.action = '';
      el.disabled = true;
      delete el.dataset.renderKey;
      return;
    }
    el.hidden = false;
    el.disabled = !!def.disabled;
    el.dataset.action = def.action || '';
    const variant = def.variant === 'ghost' ? 'btn-ghost' : def.variant === 'secondary' ? 'btn-secondary' : 'btn-primary';
    // Only replace innerHTML when the button actually changes: rewriting it on every
    // state tick restarts the spinner's CSS animation and makes it look frozen.
    const key = `${variant}|${def.label}|${def.spinner ? 1 : 0}`;
    if (el.dataset.renderKey === key) return;
    el.dataset.renderKey = key;
    el.className = `btn btn-lg ${variant}`;
    el.innerHTML = `${def.spinner ? '<span class="spinner"></span>' : ''}<span>${esc(def.label)}</span>`;
  }

  function renderFolder(st) {
    const setup = st.setup;

    const empty = $('folderEmpty');
    const info = $('folderInfo');
    const choose = $('btnChooseFolder');

    if (!setup.has_folder) {
      info.hidden = true;
      empty.hidden = false;
      const missing = !!setup.folder_missing;
      $('folderEmptyArt').className = `empty-art${missing ? ' warn' : ''}`;
      $('folderEmptyArt').innerHTML = icon(missing ? 'alertTriangle' : 'folderPlus');
      $('folderEmptyTitle').textContent = missing ? 'Sync folder not found' : 'Choose a folder on this PC';
      $('folderEmptySub').textContent = missing
        ? `We couldn’t open ${setup.local_root}. Reconnect the drive, or choose a different folder.`
        : 'Its files and subfolders are mirrored to Terabox.';
      choose.innerHTML = `${icon('folder')}<span>Choose folder</span>`;
    } else {
      empty.hidden = true;
      info.hidden = false;
      choose.innerHTML = `${icon('folder')}<span>Change folder</span>`;
      const lp = $('localPath');
      lp.textContent = setup.local_root;
      lp.title = setup.local_root;
      const rp = $('remotePath');
      rp.textContent = setup.remote_root;
      rp.title = setup.remote_root;
    }
  }

  function renderAccount(st) {
    const conn = st.connection;
    const badge = $('accountBadge');
    const text = $('accountText');
    const btnC = $('btnConnect');
    const btnKey = $('btnSessionKey');
    const btnOut = $('btnSignOut');

    if (conn.connected) {
      badge.className = 'badge ok';
      badge.textContent = 'Connected';
      text.textContent = 'Signed in on this PC. Your session is reused automatically.';
      btnC.hidden = true;
      btnKey.hidden = true;
      btnOut.hidden = false;
      if (btnOut.dataset.armed !== '1') btnOut.textContent = 'Sign out';
    } else if (conn.login_active) {
      const byKey = conn.login_method === 'key';
      badge.className = 'badge warn';
      badge.textContent = byKey ? 'Checking key…' : 'Signing in…';
      text.textContent = byKey
        ? 'Confirming your session key with Terabox.'
        : 'Finish signing in in the Chrome window that opened.';
      btnC.hidden = byKey;
      if (!byKey) btnC.innerHTML = `${icon('x')}<span>Cancel</span>`;
      btnKey.hidden = true;
      btnOut.hidden = true;
    } else {
      const saved = !!conn.has_saved_session;
      badge.className = 'badge off';
      badge.textContent = 'Not connected';
      text.textContent = saved
        ? 'Your saved session needs a refresh.'
        : 'Sign in once. Your session stays on this PC.';
      btnC.hidden = false;
      btnC.innerHTML = `${icon('cloud')}<span>${saved ? 'Reconnect Terabox' : 'Connect Terabox'}</span>`;
      btnKey.hidden = false;
      btnOut.hidden = true;
      if (btnOut.dataset.armed === '1') {
        btnOut.dataset.armed = '';
        btnOut.classList.remove('armed');
        btnOut.textContent = 'Sign out';
      }
    }
  }

  function renderLogs(st) {
    const logs = (st.logs || []).filter((l) => l.id > logClearSeq);
    const lastId = logs.length ? logs[logs.length - 1].id : 0;
    const firstId = logs.length ? logs[0].id : 0;
    const sig = `${logs.length}:${firstId}:${lastId}:${logClearSeq}`;
    if (sig === logSig) return;
    logSig = sig;

    const list = $('activityList');
    if (!logs.length) {
      list.innerHTML = `<div class="activity-empty"><div class="ae-art">${icon('inbox')}</div>Nothing here yet.<br>Uploads, replacements, folders and deletions will show up here.</div>`;
      return;
    }
    const iconFor = (level) => ({
      upload: 'upload', delete: 'trash', folder: 'folderPlus', success: 'checkCircle',
      warn: 'alertTriangle', error: 'alertCircle', info: 'info',
    }[level] || 'info');

    list.innerHTML = logs.slice().reverse().map((l) => {
      const level = ['upload', 'delete', 'folder', 'success', 'warn', 'error', 'info'].includes(l.level) ? l.level : 'info';
      return `<div class="log-item ${level}">
        <div class="log-icon">${icon(iconFor(level))}</div>
        <div class="log-body">
          <div class="log-msg">${esc(l.message)}</div>
          <div class="log-time">${esc(fmtTime(l.ts))}</div>
        </div>
      </div>`;
    }).join('');
  }

  function visibleLogs() {
    return ((S && S.logs) || []).filter((l) => l.id > logClearSeq);
  }

  function renderLogsPage() {
    const logs = visibleLogs().slice().reverse();
    $('logsEmpty').hidden = logs.length > 0;
    $('logsList').innerHTML = logs.map((l) => {
      const level = ['upload', 'delete', 'folder', 'success', 'warn', 'error', 'info'].includes(l.level) ? l.level : 'info';
      return `<div class="log-row ${level}">
        <span class="log-row-time">${esc(fmtTime(l.ts))}</span>
        <span class="log-row-level">${esc(level)}</span>
        <span class="log-row-msg">${esc(l.message)}</span>
      </div>`;
    }).join('');
  }

  function clearActivity() {
    const logs = visibleLogs();
    if (!logs.length) return;
    logClearSeq = logs[logs.length - 1].id || Date.now();
    logSig = '';
    renderLogs(S);
    if (activeView === 'logs') renderLogsPage();
  }

  async function exportLogsCsv() {
    const rows = visibleLogs().map((l) => ({ time: fmtDate(l.ts) + ' ' + fmtTime(l.ts), level: l.level, message: l.message }));
    if (!rows.length) { showToast('Nothing to export yet.', 'info'); return; }
    try {
      const r = await callApi('export_logs_csv', rows);
      if (r && r.ok) showToast(`Exported ${rows.length} entries to CSV.`, 'success');
      else showToast((r && r.error) || 'Could not export the CSV.', 'error');
    } catch (e) { showToast(errText(e), 'error'); }
  }

  function refreshRelativeTimes() {
    if (!S) return;
    const v = computeView(S);
    const last = $('heroLast');
    last.innerHTML = v.last ? `${icon('clock')}<span>${esc(v.last)}</span>` : '';
  }

  // ------------------------------------------------------------------ toasts
  function showToast(message, kind = 'info', ms = 4600) {
    if (!message) return;
    const stack = $('toastStack');
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    const ic = kind === 'success' ? 'checkCircle' : kind === 'error' ? 'alertCircle' : kind === 'warn' ? 'alertTriangle' : 'info';
    const canCopy = kind === 'error' || kind === 'warn';
    el.innerHTML = `<div class="t-icon">${icon(ic)}</div><div class="t-msg">${esc(message)}</div>${canCopy ? '<button class="t-copy" type="button" title="Copy details (sensitive values removed)">' + icon('copy') + '<span>Copy</span></button>' : ''}<button class="t-close" aria-label="Dismiss">${icon('x')}</button>`;
    let removed = false;
    const remove = () => {
      if (removed) return;
      removed = true;
      el.classList.add('out');
      setTimeout(() => el.remove(), 260);
    };
    const copyBtn = el.querySelector('.t-copy');
    if (copyBtn) {
      copyBtn.addEventListener('click', async () => {
        const ok = await copyToClipboard(message);
        copyBtn.querySelector('span').textContent = ok ? 'Copied' : 'Copy failed';
        setTimeout(() => { if (copyBtn.isConnected) copyBtn.querySelector('span').textContent = 'Copy'; }, 1200);
      });
    }
    el.querySelector('.t-close').addEventListener('click', remove);
    stack.appendChild(el);
    while (stack.children.length > 4) stack.firstElementChild.remove();
    setTimeout(remove, ms);
  }

  // ------------------------------------------------------------------ actions
  function clearPending() {
    pendingAction = null;
    clearTimeout(pendingTimer);
    pendingTimer = 0;
  }

  async function runAction(action) {
    if (!action) return;
    pendingAction = action;
    pendingRev = (S && S.revision) || 0;
    clearTimeout(pendingTimer);
    pendingTimer = setTimeout(clearPending, 8000);
    render();
    try {
      switch (action) {
        case 'choose': await chooseFolder(); break;
        case 'connect': await callApi('connect_terabox'); break;
        case 'cancel_login': await callApi('cancel_login'); break;
        case 'pause': await callApi('pause_sync'); break;
        case 'resume': await callApi('resume_sync'); break;
        case 'sync_now': await callApi('sync_now'); break;
        default: break;
      }
    } catch (err) {
      clearPending();
      showToast(errText(err), 'error');
    }
  }

  async function refreshState() {
    try {
      const st = await callApi('get_state');
      if (st && (!S || (st.revision || 0) >= (S.revision || 0))) {
        S = st;
        if (pendingAction && (st.revision || 0) > pendingRev) clearPending();
        render();
      }
    } catch (err) {
      // Not fatal: the engine will push the next state event anyway.
    }
  }

  async function chooseFolder() {
    try {
      const res = await callApi('choose_folder');
      if (!res) return;
      if (res.error) { showToast(res.error, 'error'); return; }
      if (res.ok) {
        if (res.unchanged) showToast('That folder is already selected. Starting a sync…', 'info');
        else showToast('Folder selected. Your mirror is being prepared.', 'success');
        await refreshState();
      }
    } catch (err) {
      showToast(errText(err), 'error');
    }
  }

  async function connectAction() {
    if (S && S.connection && S.connection.login_active) {
      await runAction('cancel_login');
    } else {
      await runAction('connect');
      await refreshState();
    }
  }

  function armButton(btn, confirmLabel, fn) {
    if (btn.dataset.armed === '1') {
      clearTimeout(Number(btn.dataset.timer || 0));
      btn.dataset.armed = '';
      btn.classList.remove('armed');
      btn.textContent = btn.dataset.orig || btn.textContent;
      fn();
      return;
    }
    btn.dataset.orig = btn.textContent;
    btn.dataset.armed = '1';
    btn.textContent = confirmLabel;
    btn.classList.add('armed');
    clearTimeout(Number(btn.dataset.timer || 0));
    btn.dataset.timer = String(setTimeout(() => {
      if (btn.dataset.armed === '1') {
        btn.dataset.armed = '';
        btn.classList.remove('armed');
        btn.textContent = btn.dataset.orig || btn.textContent;
      }
    }, 3600));
  }

  function resetArmed(btn) {
    clearTimeout(Number(btn.dataset.timer || 0));
    btn.dataset.armed = '';
    btn.classList.remove('armed');
    if (btn.dataset.orig) btn.textContent = btn.dataset.orig;
  }

  async function doSignOut() {
    try {
      await callApi('sign_out');
      closeSettings();
      showToast('Signed out of Terabox. You can reconnect at any time.', 'info');
      setTimeout(refreshState, 350);
    } catch (err) {
      showToast(errText(err), 'error');
    }
  }

  // ------------------------------------------------------------------ session key modal (last-resort sign-in)
  function setSessionError(message) {
    const el = $('sessionKeyError');
    const input = $('sessionKeyInput');
    if (!el || !input) return;
    el.textContent = message || '';
    el.hidden = !message;
    input.classList.toggle('invalid', !!message);
  }

  function openSessionModal() {
    const modal = $('sessionModal');
    if (!modal) return;
    $('sessionKeyInput').value = '';
    setSessionError('');
    const btn = $('btnSessionConnect');
    btn.disabled = false;
    btn.textContent = 'Connect with key';
    modal.hidden = false;
    setTimeout(() => { try { $('sessionKeyInput').focus(); } catch (e) {} }, 70);
  }

  function closeSessionModal() {
    const modal = $('sessionModal');
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    setSessionError('');
    const btn = $('btnSessionConnect');
    btn.disabled = false;
    btn.textContent = 'Connect with key';
  }

  async function submitSessionKey() {
    const input = $('sessionKeyInput');
    const raw = String(input.value || '').trim();
    if (!raw) {
      setSessionError('Paste your Terabox session key first.');
      try { input.focus(); } catch (e) {}
      return;
    }
    const btn = $('btnSessionConnect');
    if (btn.disabled) return;
    btn.disabled = true;
    btn.textContent = 'Connecting…';
    try {
      const res = await callApi('import_session', raw);
      if (!res || !res.ok) {
        setSessionError((res && res.error) || 'That session key could not be used.');
        btn.disabled = false;
        btn.textContent = 'Connect with key';
        return;
      }
      closeSessionModal();
      showToast('Checking your session key with Terabox…', 'info');
      await refreshState();
    } catch (err) {
      setSessionError(errText(err));
      btn.disabled = false;
      btn.textContent = 'Connect with key';
    }
  }

  // ------------------------------------------------------------------ manual session key (Settings)
  function setSettingsSessionError(message) {
    const el = $('setSessionKeyError');
    const input = $('setSessionKey');
    if (!el || !input) return;
    el.textContent = message || '';
    el.hidden = !message;
    input.classList.toggle('invalid', !!message);
  }

  function renderSettingsSessionState() {
    const status = $('settingsSessionStatus');
    const btn = $('btnSettingsSessionConnect');
    const input = $('setSessionKey');
    if (!status || !btn || !input) return;
    const conn = (S && S.connection) || {};
    const rev = (S && S.revision) || 0;
    const checkingByState = !!(conn.login_active && conn.login_method === 'key');
    if (checkingByState) {
      settingsKeyPending = true;
      settingsKeyFailed = false;
    } else if (settingsKeyPending && rev > settingsKeyStartRev) {
      // The engine settled the import (connected or rejected); the new state is authoritative.
      settingsKeyPending = false;
      settingsKeyFailed = !conn.connected && !conn.login_active;
    }
    if (!settingsKeyPending && conn.connected) settingsKeyFailed = false;

    const busy = checkingByState || settingsKeyPending;
    status.classList.toggle('checking', busy);
    status.classList.toggle('ok', !busy && !!conn.connected);
    status.classList.toggle('bad', !busy && settingsKeyFailed);
    input.disabled = busy;
    if (busy) {
      status.hidden = false;
      status.textContent = 'Checking your session key with Terabox…';
      btn.disabled = true;
      btn.textContent = 'Checking…';
    } else {
      btn.disabled = false;
      btn.textContent = 'Connect with key';
      if (conn.connected) {
        status.hidden = false;
        status.textContent = 'Connected — pasting a new key replaces the current session.';
      } else if (settingsKeyFailed) {
        status.hidden = false;
        status.textContent = 'That key wasn’t accepted. Copy a fresh ndus cookie and try again.';
      } else {
        status.hidden = true;
        status.textContent = '';
      }
    }
  }

  async function submitSettingsSessionKey() {
    const input = $('setSessionKey');
    const raw = String(input.value || '').trim();
    if (!raw) {
      setSettingsSessionError('Paste your Terabox session key first.');
      try { input.focus(); } catch (e) {}
      return;
    }
    const btn = $('btnSettingsSessionConnect');
    if (btn.disabled) return;
    setSettingsSessionError('');
    settingsKeyPending = true;
    settingsKeyStartRev = (S && S.revision) || 0;
    settingsKeyFailed = false;
    btn.disabled = true;
    btn.textContent = 'Connecting…';
    try {
      const res = await callApi('import_session', raw);
      if (!res || !res.ok) {
        settingsKeyPending = false;
        setSettingsSessionError((res && res.error) || 'That session key could not be used.');
        return;
      }
      input.value = '';
      showToast('Checking your session key with Terabox…', 'info');
      await refreshState();
    } catch (err) {
      settingsKeyPending = false;
      setSettingsSessionError(errText(err));
    } finally {
      renderSettingsSessionState();
    }
  }

  // ------------------------------------------------------------------ settings modal
  // Mirrors PACE_PRESETS in terabox_sync/config.py.
  const PACE_PRESETS = {
    gentle: { upload_gap_min: 6, upload_gap_max: 15, op_delay_min: 1.5, op_delay_max: 4, batch_size: 5, batch_break_min: 90, batch_break_max: 240, startup_delay: 45 },
    balanced: { upload_gap_min: 2, upload_gap_max: 6, op_delay_min: 0.6, op_delay_max: 1.8, batch_size: 8, batch_break_min: 45, batch_break_max: 120, startup_delay: 20 },
    brisk: { upload_gap_min: 0.3, upload_gap_max: 1.2, op_delay_min: 0.15, op_delay_max: 0.5, batch_size: 20, batch_break_min: 15, batch_break_max: 40, startup_delay: 5 },
  };
  // [input id, config key, fallback]
  const PACE_FIELDS = [
    ['setUploadGapMin', 'upload_gap_min', 2],
    ['setUploadGapMax', 'upload_gap_max', 6],
    ['setOpDelayMin', 'op_delay_min', 0.6],
    ['setOpDelayMax', 'op_delay_max', 1.8],
    ['setBatchSize', 'batch_size', 8],
    ['setBatchBreakMin', 'batch_break_min', 45],
    ['setBatchBreakMax', 'batch_break_max', 120],
    ['setStartupDelay', 'startup_delay', 20],
  ];
  const EXTRA_NUM_FIELDS = [
    ['setWatchDebounce', 'watch_debounce_seconds', 1.6],
    ['setRetryBase', 'retry_base_seconds', 20],
    ['setRetryMax', 'retry_max_seconds', 300],
    ['setLoginWait', 'login_wait_minutes', 30],
  ];

  function cfgNumber(cfg, key, fallback) {
    const v = cfg ? cfg[key] : undefined;
    if (v === undefined || v === null || v === '') return fallback;
    const num = Number(v);
    return Number.isFinite(num) ? num : fallback;
  }

  function numValue(id, fallback) {
    const v = parseFloat(String($(id).value ?? '').trim());
    return Number.isFinite(v) ? v : fallback;
  }

  function currentPacePreset() {
    const el = document.querySelector('input[name="pacePreset"]:checked');
    return el ? el.value : 'balanced';
  }

  function selectPacePreset(name) {
    document.querySelectorAll('input[name="pacePreset"]').forEach((r) => { r.checked = r.value === name; });
  }

  function fmtSeconds(n) {
    const v = Math.max(0, Number(n) || 0);
    if (v >= 60) {
      const m = Math.floor(v / 60);
      const s = Math.round(v - m * 60);
      return s ? `${m}m ${s}s` : `${m}m`;
    }
    return `${Number.isInteger(v) ? v : v.toFixed(1)}s`;
  }

  function fmtRange(lo, hi) {
    const a = Math.max(0, Number(lo) || 0);
    const b = Math.max(a, Number(hi) || 0);
    return a === b ? fmtSeconds(a) : `${fmtSeconds(a)}–${fmtSeconds(b)}`;
  }

  function updatePaceSummary() {
    const el = $('paceSummary');
    if (!el) return;
    const val = (id, fb) => Math.max(0, numValue(id, fb));
    const gapLo = val('setUploadGapMin', 2), gapHi = val('setUploadGapMax', 6);
    const opLo = val('setOpDelayMin', 0.6), opHi = val('setOpDelayMax', 1.8);
    const batch = Math.round(val('setBatchSize', 8));
    const brkLo = val('setBatchBreakMin', 45), brkHi = val('setBatchBreakMax', 120);
    const start = val('setStartupDelay', 20);
    const parts = [];
    if (gapHi <= 0 && opHi <= 0 && brkHi <= 0) {
      parts.push('Pacing is <b>off</b> — uploads run back-to-back as fast as Terabox allows.');
    } else {
      let line = `Uploads run <b>one file at a time</b>, resting <b>${fmtRange(gapLo, gapHi)}</b> between files`;
      if (batch > 0 && brkHi > 0) line += `, with a <b>${fmtRange(brkLo, brkHi)}</b> breather after every <b>${batch}</b> files`;
      parts.push(line + '.');
      if (opHi > 0) parts.push(`Small extra pauses of <b>${fmtRange(opLo, opHi)}</b> come before folders, deletes and replacements.`);
    }
    if (start > 0) parts.push(`The first automatic sync waits <b>${fmtSeconds(start)}</b> after launch.`);
    el.innerHTML = parts.join(' ');
  }

  function applyPacePreset(name) {
    const preset = PACE_PRESETS[name];
    if (!preset) { updatePaceSummary(); return; }
    PACE_FIELDS.forEach(([id, key]) => { if ($(id) && key in preset) $(id).value = String(preset[key]); });
    updatePaceSummary();
  }

  function settingsBaseClean() {
    const raw = ($('setRemoteBase').value || '').trim().replace(/\\/g, '/');
    return raw.replace(/^\/+|\/+$/g, '') || 'TeraboxSync';
  }

  function updateRemotePreview() {
    const base = settingsBaseClean();
    const name = (S && S.setup && S.setup.local_name) ? S.setup.local_name : 'Folder';
    $('remotePreview').textContent = `/${base}/${name}`;
  }

  function openSettings() {
    if (!S) return;
    const cfg = S.config;
    $('setRemoteBase').value = String(cfg.remote_base || '/TeraboxSync').replace(/^\/+/, '') || 'TeraboxSync';
    $('setIgnorePatterns').value = String(cfg.ignore_patterns || '');
    $('setMirrorDeletes').checked = !!cfg.mirror_deletes;
    $('setTray').checked = !!cfg.minimize_to_tray;
    $('setAutostart').checked = !!cfg.start_with_windows;
    $('setVisible').checked = !!cfg.visible_browser;
    const preset = ['gentle', 'balanced', 'brisk', 'custom'].includes(cfg.pace_preset) ? cfg.pace_preset : 'balanced';
    selectPacePreset(preset);
    PACE_FIELDS.concat(EXTRA_NUM_FIELDS).forEach(([id, key, fallback]) => {
      if ($(id)) $(id).value = String(cfgNumber(cfg, key, fallback));
    });
    updatePaceSummary();
    updateRemotePreview();
    const outBtn = $('btnSignOut2');
    resetArmed(outBtn);
    outBtn.hidden = !(S.connection.connected || S.connection.has_saved_session);
    // Manual session key: never keep a previously pasted key around.
    $('setSessionKey').value = '';
    setSettingsSessionError('');
    settingsKeyPending = false;
    settingsKeyFailed = false;
    renderSettingsSessionState();
    lastFocusBeforeModal = document.activeElement;
    $('settingsModal').hidden = false;
    setTimeout(() => { try { $('setRemoteBase').focus(); $('setRemoteBase').select(); } catch (e) {} }, 70);
  }

  function closeSettings() {
    const modal = $('settingsModal');
    if (modal.hidden) return;
    modal.hidden = true;
    resetArmed($('btnSignOut2'));
    $('setSessionKey').value = '';
    setSettingsSessionError('');
    settingsKeyPending = false;
    settingsKeyFailed = false;
    renderSettingsSessionState();
    if (lastFocusBeforeModal && typeof lastFocusBeforeModal.focus === 'function') {
      try { lastFocusBeforeModal.focus(); } catch (e) {}
    }
  }

  async function saveSettings() {
    const btn = $('btnSaveSettings');
    if (btn.disabled) return;
    const raw = settingsBaseClean();
    const values = {
      remote_base: '/' + raw,
      ignore_patterns: $('setIgnorePatterns').value.trim(),
      mirror_deletes: $('setMirrorDeletes').checked,
      minimize_to_tray: $('setTray').checked,
      start_with_windows: $('setAutostart').checked,
      visible_browser: $('setVisible').checked,
      pace_preset: currentPacePreset(),
    };
    PACE_FIELDS.concat(EXTRA_NUM_FIELDS).forEach(([id, key, fallback]) => {
      const n = numValue(id, fallback);
      values[key] = key === 'batch_size' || key === 'login_wait_minutes' ? Math.round(n) : n;
    });
    btn.disabled = true;
    const oldLabel = btn.textContent;
    btn.textContent = 'Saving…';
    try {
      const res = await callApi('save_settings', values);
      if (!res || !res.ok) {
        showToast((res && res.error) || 'Could not save settings.', 'error');
        return;
      }
      closeSettings();
      await refreshState();
      if (res.changed_remote && S && S.setup.has_folder) {
        showToast('Destination changed. Your folder will be uploaded to the new location.', 'info', 6000);
      } else if (res.autostart_failed) {
        showToast('Settings saved, but Windows startup could not be updated.', 'warn', 6000);
      } else {
        showToast('Settings saved', 'success');
      }
    } catch (err) {
      showToast(errText(err), 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = oldLabel;
    }
  }

  // ------------------------------------------------------------------ Terabox Files page
  const FileManager = (() => {
    const fm = {
      initialized: false,
      path: '/',
      entries: [],
      selected: new Set(),
      lastSelected: '',
      loading: false,
      error: '',
      notConnected: false,
      filter: '',
      busy: false,
      loadSeq: 0,
      history: [],
      historyIndex: -1,
      clipboard: null, // { mode: 'copy'|'cut', paths: [], base: '' }
      dest: { path: '/', entries: [], loading: false, error: '', mode: 'copy', sources: [], seq: 0 },
      folderParent: '/',
      folderTarget: 'main',
      renamePath: '',
      cache: new Map(), // path -> { entries, ts }; keeps back/forward instant
    };
    const CACHE_TTL_MS = 30000;

    function places() {
      const setup = (S && S.setup) || {};
      const base = normPath(setup.remote_base || '/TeraboxSync');
      const mirror = normPath(setup.remote_root || base);
      $('fmBaseLabel').textContent = base;
      $('fmMirrorLabel').textContent = setup.has_folder ? mirror : '—';
      $('fmPlaceBase').dataset.path = base;
      $('fmPlaceMirror').dataset.path = setup.has_folder ? mirror : '';
      $('fmPlaceMirror').disabled = !setup.has_folder;
      for (const id of ['fmPlaceRoot', 'fmPlaceBase', 'fmPlaceMirror']) {
        const el = $(id);
        el.classList.toggle('active', !!el.dataset.path && normPath(el.dataset.path) === fm.path);
      }
    }

    function crumbs(path, host, onPick) {
      const parts = normPath(path).split('/').filter(Boolean);
      const steps = [{ label: '/', path: '/' }];
      let cur = '';
      for (const p of parts) { cur += '/' + p; steps.push({ label: p, path: cur }); }
      host.innerHTML = steps.map((s, i) =>
        `${i ? '<span class="fm-crumb-sep">/</span>' : ''}<button type="button" class="fm-crumb${i === steps.length - 1 ? ' current' : ''}" data-path="${esc(s.path)}" title="${esc(s.path)}">${esc(s.label)}</button>`
      ).join('');
      host.onclick = (e) => {
        const btn = e.target && e.target.closest ? e.target.closest('.fm-crumb') : null;
        if (btn) onPick(btn.dataset.path);
      };
    }

    function sortEntries(list) {
      return list.slice().sort((a, b) => {
        if (!!a.is_dir !== !!b.is_dir) return a.is_dir ? -1 : 1;
        return String(a.name || '').localeCompare(String(b.name || ''), undefined, { numeric: true, sensitivity: 'base' });
      });
    }

    function visibleEntries() {
      const q = String(fm.filter || '').trim().toLowerCase();
      if (!q) return fm.entries;
      return fm.entries.filter((e) => String(e.name || '').toLowerCase().includes(q));
    }

    function clipLabel() {
      const c = fm.clipboard;
      if (!c || !c.paths.length) return '';
      const n = c.paths.length;
      return `${c.mode === 'cut' ? 'Cut' : 'Copied'} ${n} item${n === 1 ? '' : 's'}`;
    }

    function enter() {
      places();
      if (!fm.initialized) {
        fm.initialized = true;
        const start = (S && S.setup && S.setup.remote_root) || '/';
        load(start, { push: true });
      } else {
        renderMain();
      }
    }

    async function load(path, opts = {}) {
      const token = ++fm.loadSeq;
      fm.path = normPath(path);
      fm.selected.clear();
      fm.lastSelected = '';
      fm.error = '';
      fm.notConnected = false;
      if (opts.refresh) fm.cache.clear();
      const hit = !opts.refresh ? fm.cache.get(fm.path) : null;
      const fresh = hit && Date.now() - hit.ts < CACHE_TTL_MS;
      if (hit) {
        fm.entries = hit.entries;
        fm.loading = false;
      } else {
        fm.entries = [];
        fm.loading = true;
      }
      renderMain();
      const recordHistory = () => {
        if (opts.push !== false && !opts.fromHistory) {
          fm.history = fm.history.slice(0, fm.historyIndex + 1);
          if (fm.history[fm.historyIndex] !== fm.path) {
            fm.history.push(fm.path);
            fm.historyIndex = fm.history.length - 1;
          }
        } else if (opts.fromHistory && fm.history.length === 0) {
          fm.history = [fm.path];
          fm.historyIndex = 0;
        }
      };
      if (fresh) { recordHistory(); return; }
      try {
        const res = await callApi('fm_list', fm.path);
        if (token !== fm.loadSeq) return;
        if (!res || !res.ok) {
          if (!hit) fm.entries = [];
          fm.notConnected = !!(res && res.auth);
          fm.error = (res && res.error) || 'Could not load this folder.';
        } else {
          fm.path = normPath(res.path || fm.path);
          fm.entries = sortEntries(Array.isArray(res.entries) ? res.entries : []);
          fm.cache.set(fm.path, { entries: fm.entries, ts: Date.now() });
          recordHistory();
        }
      } catch (err) {
        if (token !== fm.loadSeq) return;
        if (!hit) fm.entries = [];
        fm.error = errText(err);
      }
      fm.loading = false;
      renderMain();
    }

    function goBack() {
      if (fm.historyIndex <= 0 || fm.loading) return;
      fm.historyIndex -= 1;
      load(fm.history[fm.historyIndex], { fromHistory: true, push: false });
    }
    function goForward() {
      if (fm.historyIndex >= fm.history.length - 1 || fm.loading) return;
      fm.historyIndex += 1;
      load(fm.history[fm.historyIndex], { fromHistory: true, push: false });
    }
    function goUp() {
      if (fm.path === '/' || fm.loading) return;
      load(parentPath(fm.path));
    }

    function renderTools() {
      if (!activeView || activeView !== 'files') return;
      places();
      crumbs(fm.path, $('fmCrumbs'), (p) => load(p));
      $('fmFootPath').textContent = fm.path;
      $('fmFilter').value = fm.filter;

      const count = fm.selected.size;
      const canAct = count > 0 && !fm.busy && !fm.loading && !fm.error;
      const setTool = (id, ico, label, disabled) => {
        const el = $(id);
        el.disabled = disabled;
        el.innerHTML = `${icon(ico)}<span>${label}</span>`;
      };
      setTool('btnFmCopy', 'copy', count ? `Copy (${count})` : 'Copy', !canAct);
      setTool('btnFmCut', 'scissors', count ? `Cut (${count})` : 'Cut', !canAct);
      setTool('btnFmMove', 'move', count ? `Move (${count})` : 'Move', !canAct);
      setTool('btnFmRename', 'pencil', 'Rename', count !== 1 || !canAct);
      const onlyFile = count === 1 && !(fm.entries.find((e) => (e.path || (fm.path === '/' ? '/' + e.name : fm.path + '/' + e.name)) === Array.from(fm.selected)[0]) || {}).is_dir;
      setTool('btnFmDownload', 'download', 'Download', !onlyFile || !canAct);
      setTool('btnFmDelete', 'trash', count ? `Delete (${count})` : 'Delete', !canAct);
      setTool('btnFmPaste', 'clipboard', fm.clipboard ? `Paste (${fm.clipboard.paths.length})` : 'Paste', !fm.clipboard || fm.busy || fm.loading || !!fm.error);
      $('btnFmPaste').title = fm.clipboard ? `${clipLabel()} — paste into ${fm.path} (Ctrl+V)` : 'Copy or cut items first';
      $('btnFmNewFolder').disabled = fm.busy || fm.notConnected;
      $('btnFmRefresh').disabled = fm.busy || fm.loading;
      $('btnFmBack').disabled = fm.historyIndex <= 0 || fm.loading || fm.busy;
      $('btnFmForward').disabled = fm.historyIndex >= fm.history.length - 1 || fm.loading || fm.busy;
      $('btnFmUp').disabled = fm.path === '/' || fm.loading || fm.busy;

      const dirs = fm.entries.filter((e) => e.is_dir).length;
      const files = fm.entries.length - dirs;
      let summary = `${dirs} folder${dirs === 1 ? '' : 's'} · ${files} file${files === 1 ? '' : 's'}`;
      if (fm.loading) summary = 'Loading folder…';
      else if (count) summary += ` · <b>${count} selected</b>`;
      const clip = clipLabel();
      if (clip) summary += `<span class="fm-clip">${esc(clip)} · Ctrl+V to paste</span>`;
      $('fmSummary').innerHTML = summary;
    }

    function renderSelection() {
      renderTools();
      const list = $('fmList');
      if (list.hidden) return;
      for (const row of list.querySelectorAll('.fm-row')) {
        const sel = fm.selected.has(row.dataset.path);
        row.classList.toggle('selected', sel);
        row.setAttribute('aria-selected', sel ? 'true' : 'false');
        const check = row.querySelector('.fm-check');
        if (check) check.checked = sel;
      }
    }

    function renderMain() {
      if (!activeView || activeView !== 'files') return;
      renderTools();
      const list = $('fmList');
      const state = $('fmState');
      if (fm.loading) {
        list.hidden = true;
        state.hidden = false;
        state.innerHTML = '<div class="fm-skeleton"><i></i><i></i><i></i><i></i><i></i><i></i></div>';
        return;
      }
      if (fm.error) {
        list.hidden = true;
        state.hidden = false;
        state.innerHTML = `<div class="fm-state-art">${icon(fm.notConnected ? 'cloud' : 'alertTriangle')}</div>
          <div class="fm-state-title">${fm.notConnected ? 'Connect your Terabox account' : 'Could not open this folder'}</div>
          <div class="fm-state-sub">${esc(fm.error)}</div>
          ${fm.notConnected
            ? '<button class="btn btn-secondary btn-small" id="btnFmStateConnect" type="button">Connect Terabox</button>'
            : '<button class="btn btn-secondary btn-small" id="btnFmStateRetry" type="button">Try again</button>'}`;
        return;
      }
      const rows = visibleEntries();
      if (!rows.length) {
        list.hidden = true;
        state.hidden = false;
        state.innerHTML = `<div class="fm-state-art">${icon(fm.filter ? 'search' : 'folderPlus')}</div>
          <div class="fm-state-title">${fm.filter ? 'No matching items' : 'This folder is empty'}</div>
          <div class="fm-state-sub">${fm.filter ? 'Try a different filter, or clear the search box.' : 'Create a folder here, or copy and move items into it.'}</div>
          ${fm.filter ? '' : '<button class="btn btn-secondary btn-small" id="btnFmStateNewFolder" type="button">New folder</button>'}`;
        return;
      }
      list.hidden = false;
      state.hidden = true;
      list.innerHTML = rows.map((e, i) => {
        const path = e.path || (fm.path === '/' ? '/' + e.name : fm.path + '/' + e.name);
        const sel = fm.selected.has(path);
        return `<div class="fm-row${e.is_dir ? ' is-dir' : ''}${sel ? ' selected' : ''}" data-path="${esc(path)}" data-dir="${e.is_dir ? '1' : '0'}" role="option" aria-selected="${sel}" tabindex="0" style="animation-delay:${Math.min(i, 12) * 18}ms">
          <input class="fm-check" type="checkbox" ${sel ? 'checked' : ''} aria-label="Select ${esc(e.name)}">
          <div class="fm-name"><span class="fm-type">${icon(e.is_dir ? 'folder' : 'file')}</span><span class="fm-name-text" title="${esc(e.name)}">${esc(e.name)}</span></div>
          <span class="fm-size">${e.is_dir ? '—' : fmtBytes(e.size)}</span>
          <span class="fm-mtime">${fmtDate(e.mtime)}</span>
          <span class="fm-row-actions">
            <button class="fm-row-btn" type="button" data-row-action="copy" title="Copy this item">Copy</button>
            <button class="fm-row-btn" type="button" data-row-action="cut" title="Cut this item">Cut</button>
            <button class="fm-row-btn" type="button" data-row-action="move" title="Move this item">Move</button>
            <button class="fm-row-btn" type="button" data-row-action="rename" title="Rename this item">Rename</button>
            <button class="fm-row-btn" type="button" data-row-action="delete" title="Delete this item">Delete</button>
          </span>
        </div>`;
      }).join('');
    }

    function toggle(path, on) {
      if (on) fm.selected.add(path);
      else fm.selected.delete(path);
      fm.lastSelected = path;
    }

    // ------------------------------------------------------------------ clipboard / paste
    function setClipboard(mode, paths) {
      const clean = (paths || []).filter(Boolean).map(normPath);
      if (!clean.length) return;
      fm.clipboard = { mode, paths: clean, base: fm.path };
      showToast(`${mode === 'cut' ? 'Cut' : 'Copied'} ${clean.length} item${clean.length === 1 ? '' : 's'} — press Ctrl+V to paste.`, 'info', 2600);
      renderMain();
    }

    async function pasteClipboard() {
      const clip = fm.clipboard;
      if (!clip || !clip.paths.length || fm.busy || fm.loading || fm.error) return;
      fm.busy = true;
      renderMain();
      try {
        const api = clip.mode === 'cut' ? 'fm_move' : 'fm_copy';
        const res = await callApi(api, clip.paths.slice(), fm.path);
        if (!res || !res.ok) {
          showToast((res && res.error) || 'Terabox could not complete that action.', 'error', 6500);
          return;
        }
        const n = clip.paths.length;
        if (clip.mode === 'cut') fm.clipboard = null;
        showToast(`${clip.mode === 'cut' ? 'Moved' : 'Copied'} ${n} item${n === 1 ? '' : 's'} here.`, 'success');
        fm.cache.delete(fm.path);
        if (clip.mode === 'cut') fm.cache.delete(clip.base);
        await load(fm.path, { push: false });
      } catch (err) {
        showToast(errText(err), 'error', 6500);
      } finally {
        fm.busy = false;
        renderMain();
      }
    }

    // ------------------------------------------------------------------ rename
    function setRenameError(msg) {
      const el = $('fmRenameError');
      const input = $('fmRenameInput');
      el.textContent = msg || '';
      el.hidden = !msg;
      input.classList.toggle('invalid', !!msg);
    }

    function openRenameModal(path) {
      if (fm.busy || !path) return;
      fm.renamePath = normPath(path);
      $('fmRenameSub').textContent = `In ${parentPath(fm.renamePath)}`;
      const current = baseName(fm.renamePath);
      $('fmRenameInput').value = current;
      setRenameError('');
      $('btnFmRenameConfirm').disabled = false;
      $('btnFmRenameConfirm').textContent = 'Rename';
      $('fmRenameModal').hidden = false;
      setTimeout(() => { try { const el = $('fmRenameInput'); el.focus(); el.select(); } catch (e) {} }, 60);
    }

    function closeRenameModal() {
      if ($('fmRenameModal').hidden) return;
      $('fmRenameModal').hidden = true;
      setRenameError('');
      try { $('fmList').focus(); } catch (e) {}
    }

    async function submitRename() {
      const input = $('fmRenameInput');
      const name = String(input.value || '').trim();
      if (!name || /[/\\]/.test(name) || name === '.' || name === '..') {
        setRenameError('Enter a valid name without slashes.');
        try { input.focus(); } catch (e) {}
        return;
      }
      if (name === baseName(fm.renamePath)) { closeRenameModal(); return; }
      const btn = $('btnFmRenameConfirm');
      if (btn.disabled) return;
      setRenameError('');
      btn.disabled = true;
      btn.textContent = 'Renaming…';
      fm.busy = true;
      renderMain();
      try {
        const res = await callApi('fm_rename', fm.renamePath, name);
        if (!res || !res.ok) {
          setRenameError((res && res.error) || 'Could not rename that item.');
          return;
        }
        const renamed = parentPath(fm.renamePath) + '/' + name;
        if (fm.clipboard) {
          fm.clipboard.paths = fm.clipboard.paths.map((p) => (p === fm.renamePath ? renamed : p));
        }
        fm.selected.clear();
        fm.selected.add(renamed);
        closeRenameModal();
        showToast(`Renamed to “${name}”.`, 'success');
        fm.cache.delete(fm.path);
        await load(fm.path, { push: false });
      } catch (err) {
        setRenameError(errText(err));
      } finally {
        fm.busy = false;
        btn.disabled = false;
        btn.textContent = 'Rename';
        renderMain();
      }
    }

    // ------------------------------------------------------------------ delete
    function openDeleteModal(paths) {
      const clean = (paths || []).filter(Boolean).map(normPath).filter((p) => p !== '/');
      if (!clean.length || fm.busy) return;
      const n = clean.length;
      $('fmDeleteSub').textContent = n === 1
        ? 'This item moves to the Terabox recycle bin. You can restore it there.'
        : `These ${n} items move to the Terabox recycle bin. You can restore them there.`;
      $('fmDeleteList').innerHTML = clean.map((p) => `<div class="fm-delete-item">${esc(p)}</div>`).join('');
      $('btnFmDeleteConfirm').disabled = false;
      $('btnFmDeleteConfirm').textContent = n === 1 ? 'Delete' : `Delete ${n} items`;
      $('fmDeleteModal').hidden = false;
    }

    function closeDeleteModal() {
      if ($('fmDeleteModal').hidden) return;
      $('fmDeleteModal').hidden = true;
      try { $('fmList').focus(); } catch (e) {}
    }

    async function submitDelete() {
      const btn = $('btnFmDeleteConfirm');
      if (btn.disabled) return;
      const paths = Array.from($('fmDeleteList').children).map((el) => el.textContent);
      if (!paths.length) return;
      btn.disabled = true;
      btn.textContent = 'Deleting…';
      fm.busy = true;
      renderMain();
      try {
        const res = await callApi('fm_delete', paths);
        if (!res || !res.ok) {
          showToast((res && res.error) || 'Terabox could not delete those items.', 'error', 6500);
          return;
        }
        const removed = new Set(paths);
        if (fm.clipboard) {
          fm.clipboard.paths = fm.clipboard.paths.filter((p) => !removed.has(p));
          if (!fm.clipboard.paths.length) fm.clipboard = null;
        }
        for (const p of removed) fm.selected.delete(p);
        closeDeleteModal();
        showToast(`Deleted ${paths.length} item${paths.length === 1 ? '' : 's'} on Terabox.`, 'success');
        fm.cache.delete(fm.path);
        await load(fm.path, { push: false });
      } catch (err) {
        showToast(errText(err), 'error', 6500);
      } finally {
        fm.busy = false;
        btn.disabled = false;
        btn.textContent = 'Delete';
        renderMain();
      }
    }

    async function downloadSelected() {
      const paths = Array.from(fm.selected);
      if (paths.length !== 1 || fm.busy) return;
      fm.busy = true;
      renderMain();
      try {
        const res = await callApi('fm_download', paths[0]);
        if (!res || !res.ok) {
          showToast((res && res.error) || 'Terabox could not download that file.', 'error', 6500);
          return;
        }
        showToast(`Downloaded to ${res.path || 'Downloads'}.`, 'success');
      } catch (err) {
        showToast(errText(err), 'error', 6500);
      } finally {
        fm.busy = false;
        renderMain();
      }
    }

    // ------------------------------------------------------------------ destination picker
    async function loadDest(path) {
      const token = ++fm.dest.seq;
      fm.dest.path = normPath(path);
      fm.dest.loading = true;
      fm.dest.error = '';
      renderDest();
      try {
        const res = await callApi('fm_list', fm.dest.path);
        if (token !== fm.dest.seq) return;
        if (!res || !res.ok) {
          fm.dest.entries = [];
          fm.dest.error = (res && res.error) || 'Could not load this folder.';
        } else {
          fm.dest.entries = sortEntries((Array.isArray(res.entries) ? res.entries : []).filter((e) => e.is_dir));
        }
      } catch (err) {
        if (token !== fm.dest.seq) return;
        fm.dest.entries = [];
        fm.dest.error = errText(err);
      }
      fm.dest.loading = false;
      renderDest();
    }

    function renderDest() {
      const d = fm.dest;
      $('fmDestPath').textContent = d.path;
      $('fmDestUp').disabled = d.path === '/' || d.loading;
      crumbs(d.path, $('fmDestCrumbs'), (p) => loadDest(p));
      const list = $('fmDestList');
      if (d.loading) {
        list.innerHTML = '<div class="fm-skeleton"><i></i><i></i><i></i><i></i></div>';
      } else if (d.error) {
        list.innerHTML = `<div class="fm-state"><div class="fm-state-title">Could not open this folder</div><div class="fm-state-sub">${esc(d.error)}</div><button class="btn btn-secondary btn-small" id="btnFmDestRetry" type="button">Try again</button></div>`;
      } else if (!d.entries.length) {
        list.innerHTML = '<div class="fm-state"><div class="fm-state-title">No subfolders here</div><div class="fm-state-sub">You can still choose this folder, or create a new one.</div></div>';
      } else {
        list.innerHTML = d.entries.map((e) => {
          const path = e.path || (d.path === '/' ? '/' + e.name : d.path + '/' + e.name);
          return `<div class="fm-dest-row" data-path="${esc(path)}" role="button" tabindex="0">${icon('folder')}<span title="${esc(path)}">${esc(e.name)}</span></div>`;
        }).join('');
      }
      const invalid = !d.sources.length || d.sources.some((s) =>
        d.path === s || d.path.startsWith(s + '/') || parentPath(s) === d.path);
      const btn = $('btnFmDestChoose');
      btn.disabled = d.loading || !!d.error || fm.busy || invalid;
      btn.textContent = d.mode === 'copy' ? 'Copy here' : 'Move here';
      btn.title = invalid ? 'Choose a different folder' : '';
    }

    function openDest(mode, sources) {
      if (!sources || !sources.length || fm.busy) return;
      fm.dest = { path: '/', entries: [], loading: false, error: '', mode, sources: sources.slice(), seq: 0 };
      const n = sources.length;
      $('fmDestTitle').textContent = mode === 'copy' ? 'Copy to folder' : 'Move to folder';
      $('fmDestSub').textContent = `${n} item${n === 1 ? '' : 's'} — choose a folder on Terabox.`;
      $('fmDestModal').hidden = false;
      loadDest(parentPath(sources[0]));
    }

    function closeDest() {
      if ($('fmDestModal').hidden) return;
      $('fmDestModal').hidden = true;
      fm.dest.seq += 1;
    }

    async function submitDest() {
      const d = fm.dest;
      if (fm.busy || d.loading || d.error || !d.sources.length) return;
      fm.busy = true;
      const btn = $('btnFmDestChoose');
      const verb = d.mode === 'copy' ? 'Copying…' : 'Moving…';
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span><span>${verb}</span>`;
      renderMain();
      try {
        const res = await callApi(d.mode === 'copy' ? 'fm_copy' : 'fm_move', d.sources.slice(), d.path);
        if (!res || !res.ok) {
          showToast((res && res.error) || 'Terabox could not complete that action.', 'error', 6500);
          return;
        }
        const n = d.sources.length;
        closeDest();
        showToast(`${d.mode === 'copy' ? 'Copied' : 'Moved'} ${n} item${n === 1 ? '' : 's'} to ${baseName(d.path)}.`, 'success');
        await load(fm.path);
      } catch (err) {
        showToast(errText(err), 'error', 6500);
      } finally {
        fm.busy = false;
        btn.disabled = false;
        btn.textContent = d.mode === 'copy' ? 'Copy here' : 'Move here';
        renderMain();
        renderDest();
      }
    }

    // ------------------------------------------------------------------ new folder dialog
    function setFolderError(msg) {
      const el = $('fmFolderError');
      const input = $('fmFolderName');
      el.textContent = msg || '';
      el.hidden = !msg;
      input.classList.toggle('invalid', !!msg);
    }

    function openFolderModal(parent, target) {
      if (fm.busy) return;
      fm.folderParent = normPath(parent);
      fm.folderTarget = target === 'dest' ? 'dest' : 'main';
      $('fmFolderParent').textContent = fm.folderParent;
      $('fmFolderName').value = '';
      setFolderError('');
      $('btnFmFolderCreate').disabled = false;
      $('btnFmFolderCreate').textContent = 'Create folder';
      $('fmFolderModal').hidden = false;
      setTimeout(() => { try { $('fmFolderName').focus(); } catch (e) {} }, 60);
    }

    function closeFolderModal() {
      if ($('fmFolderModal').hidden) return;
      $('fmFolderModal').hidden = true;
      setFolderError('');
      $('btnFmFolderCreate').disabled = false;
      $('btnFmFolderCreate').textContent = 'Create folder';
      if (fm.folderTarget === 'main' && activeView === 'files') {
        try { $('btnFmNewFolder').focus(); } catch (e) {}
      } else {
        try { $('btnFmDestNewFolder').focus(); } catch (e) {}
      }
    }

    async function submitFolder() {
      const input = $('fmFolderName');
      const name = String(input.value || '').trim();
      if (!name) {
        setFolderError('Enter a folder name first.');
        try { input.focus(); } catch (e) {}
        return;
      }
      if (/[/\\]/.test(name) || name === '.' || name === '..') {
        setFolderError('Folder names cannot contain slashes.');
        try { input.focus(); } catch (e) {}
        return;
      }
      const btn = $('btnFmFolderCreate');
      if (btn.disabled) return;
      setFolderError('');
      btn.disabled = true;
      btn.textContent = 'Creating…';
      try {
        const res = await callApi('fm_mkdir', fm.folderParent, name);
        if (!res || !res.ok) {
          setFolderError((res && res.error) || 'Could not create that folder.');
          return;
        }
        closeFolderModal();
        showToast(`Created folder “${name}” on Terabox.`, 'success');
        if (fm.folderTarget === 'dest') await loadDest(fm.folderParent);
        else { fm.cache.delete(fm.folderParent); await load(fm.folderParent); }
      } catch (err) {
        setFolderError(errText(err));
      } finally {
        btn.disabled = false;
        btn.textContent = 'Create folder';
      }
    }

    // ------------------------------------------------------------------ bindings
    function bind() {
      $('btnFmBack').addEventListener('click', goBack);
      $('btnFmForward').addEventListener('click', goForward);
      $('btnFmUp').addEventListener('click', goUp);
      $('btnFmRefresh').addEventListener('click', () => load(fm.path, { push: false, refresh: true }));
      $('btnFmNewFolder').addEventListener('click', () => openFolderModal(fm.path, 'main'));
      $('btnFmCopy').addEventListener('click', () => openDest('copy', Array.from(fm.selected)));
      $('btnFmCut').addEventListener('click', () => setClipboard('cut', Array.from(fm.selected)));
      $('btnFmPaste').addEventListener('click', pasteClipboard);
      $('btnFmMove').addEventListener('click', () => openDest('move', Array.from(fm.selected)));
      $('btnFmRename').addEventListener('click', () => { if (fm.selected.size === 1) openRenameModal(Array.from(fm.selected)[0]); });
      $('btnFmDownload').addEventListener('click', downloadSelected);
      $('btnFmDelete').addEventListener('click', () => openDeleteModal(Array.from(fm.selected)));
      $('fmFilter').addEventListener('input', (e) => { fm.filter = e.target.value || ''; renderMain(); });
      $('btnFmOpenBrowser').addEventListener('click', async () => {
        try { const r = await callApi('open_terabox_path', fm.path); if (r && r.error) showToast(r.error, 'error'); }
        catch (e) { showToast(errText(e), 'error'); }
      });
      for (const id of ['fmPlaceRoot', 'fmPlaceBase', 'fmPlaceMirror']) {
        $(id).addEventListener('click', (e) => {
          const p = e.currentTarget.dataset.path;
          if (p) load(p);
        });
      }

      $('fmList').addEventListener('click', (e) => {
        const row = e.target && e.target.closest ? e.target.closest('.fm-row') : null;
        if (!row) return;
        const path = row.dataset.path;
        const action = e.target.closest('[data-row-action]');
        if (action) {
          const act = action.dataset.rowAction;
          fm.selected.clear();
          toggle(path, true);
          if (act === 'copy' || act === 'cut') setClipboard(act, [path]);
          else if (act === 'move') openDest('move', [path]);
          else if (act === 'rename') openRenameModal(path);
          else if (act === 'delete') openDeleteModal([path]);
          renderSelection();
          return;
        }
        if (e.target.closest('.fm-check')) return;
        const rows = visibleEntries();
        const idx = rows.findIndex((x) => (x.path || (fm.path === '/' ? '/' + x.name : fm.path + '/' + x.name)) === path);
        if (e.shiftKey && fm.lastSelected && idx >= 0) {
          const anchor = rows.findIndex((x) => (x.path || (fm.path === '/' ? '/' + x.name : fm.path + '/' + x.name)) === fm.lastSelected);
          if (anchor >= 0) {
            fm.selected.clear();
            const from = Math.min(anchor, idx);
            const to = Math.max(anchor, idx);
            for (let i = from; i <= to; i++) {
              const p = rows[i].path || (fm.path === '/' ? '/' + rows[i].name : fm.path + '/' + rows[i].name);
              fm.selected.add(p);
            }
            renderSelection();
            return;
          }
        }
        if (e.ctrlKey || e.metaKey) toggle(path, !fm.selected.has(path));
        else {
          const wasOnly = fm.selected.size === 1 && fm.selected.has(path);
          fm.selected.clear();
          if (wasOnly) toggle(path, false);
          else toggle(path, true);
        }
        renderSelection();
      });
      $('fmList').addEventListener('change', (e) => {
        if (!e.target.classList || !e.target.classList.contains('fm-check')) return;
        const row = e.target.closest('.fm-row');
        if (row) { toggle(row.dataset.path, e.target.checked); renderSelection(); }
      });
      $('fmList').addEventListener('dblclick', (e) => {
        const row = e.target && e.target.closest ? e.target.closest('.fm-row') : null;
        if (!row || e.target.closest('.fm-check, .fm-row-btn')) return;
        if (row.dataset.dir === '1') load(row.dataset.path);
        else {
          callApi('open_terabox_path', parentPath(row.dataset.path)).catch(() => {});
          showToast('Opening this folder on terabox.com…', 'info');
        }
      });
      $('fmList').addEventListener('keydown', (e) => {
        const row = e.target && e.target.closest ? e.target.closest('.fm-row') : null;
        if (!row) return;
        if (e.key === 'Enter') { e.preventDefault(); if (row.dataset.dir === '1') load(row.dataset.path); }
        else if (e.key === ' ') { e.preventDefault(); toggle(row.dataset.path, !fm.selected.has(row.dataset.path)); renderSelection(); }
        else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          e.preventDefault();
          const rows = Array.from($('fmList').querySelectorAll('.fm-row'));
          const i = rows.indexOf(row);
          const next = rows[e.key === 'ArrowDown' ? Math.min(rows.length - 1, i + 1) : Math.max(0, i - 1)];
          if (next) next.focus();
        }
      });

      $('fmState').addEventListener('click', (e) => {
        if (e.target.closest('#btnFmStateConnect')) {
          callApi('connect_terabox').then(() => {
            showToast('Opening Chrome — sign in to Terabox to browse your files.', 'info');
            setTimeout(() => load(fm.path), 4000);
          }).catch((err) => showToast(errText(err), 'error'));
        } else if (e.target.closest('#btnFmStateRetry')) load(fm.path);
        else if (e.target.closest('#btnFmStateNewFolder')) openFolderModal(fm.path, 'main');
      });

      $('fmDestUp').addEventListener('click', () => loadDest(parentPath(fm.dest.path)));
      $('btnFmDestNewFolder').addEventListener('click', () => openFolderModal(fm.dest.path, 'dest'));
      $('btnFmDestClose').addEventListener('click', closeDest);
      $('btnFmDestCancel').addEventListener('click', closeDest);
      $('btnFmDestChoose').addEventListener('click', submitDest);
      $('fmDestModal').addEventListener('mousedown', (e) => { if (e.target === $('fmDestModal')) closeDest(); });
      $('fmDestList').addEventListener('click', (e) => {
        if (e.target.closest('#btnFmDestRetry')) { loadDest(fm.dest.path); return; }
        const row = e.target.closest('.fm-dest-row');
        if (row) loadDest(row.dataset.path);
      });
      $('fmDestList').addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        const row = e.target.closest('.fm-dest-row');
        if (row) loadDest(row.dataset.path);
      });

      $('btnFmFolderCreate').addEventListener('click', submitFolder);
      $('btnFmFolderClose').addEventListener('click', closeFolderModal);
      $('btnFmFolderCancel').addEventListener('click', closeFolderModal);
      $('fmFolderModal').addEventListener('mousedown', (e) => { if (e.target === $('fmFolderModal')) closeFolderModal(); });
      $('fmFolderName').addEventListener('input', () => setFolderError(''));
      $('fmFolderName').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); submitFolder(); }
      });

      $('btnFmRenameConfirm').addEventListener('click', submitRename);
      $('btnFmRenameClose').addEventListener('click', closeRenameModal);
      $('btnFmRenameCancel').addEventListener('click', closeRenameModal);
      $('fmRenameModal').addEventListener('mousedown', (e) => { if (e.target === $('fmRenameModal')) closeRenameModal(); });
      $('fmRenameInput').addEventListener('input', () => setRenameError(''));
      $('fmRenameInput').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); submitRename(); }
      });

      $('btnFmDeleteConfirm').addEventListener('click', submitDelete);
      $('btnFmDeleteClose').addEventListener('click', closeDeleteModal);
      $('btnFmDeleteCancel').addEventListener('click', closeDeleteModal);
      $('fmDeleteModal').addEventListener('mousedown', (e) => { if (e.target === $('fmDeleteModal')) closeDeleteModal(); });

      // File-manager keyboard shortcuts (only while the Files page is frontmost).
      document.addEventListener('keydown', (e) => {
        if (activeView !== 'files' || fm.busy) return;
        if (document.querySelector('.modal-backdrop:not([hidden])')) return;
        const tag = (e.target && e.target.tagName || '').toLowerCase();
        const typing = tag === 'input' || tag === 'textarea' || (e.target && e.target.isContentEditable);
        const mod = e.ctrlKey || e.metaKey;
        if (e.altKey && e.key === 'ArrowLeft') { e.preventDefault(); goBack(); return; }
        if (e.altKey && e.key === 'ArrowRight') { e.preventDefault(); goForward(); return; }
        if (typing) return;
        const k = String(e.key || '').toLowerCase();
        if (mod && k === 'c') { e.preventDefault(); setClipboard('copy', Array.from(fm.selected)); }
        else if (mod && k === 'x') { e.preventDefault(); setClipboard('cut', Array.from(fm.selected)); }
        else if (mod && k === 'v') { e.preventDefault(); pasteClipboard(); }
        else if (mod && k === 'a') {
          e.preventDefault();
          fm.selected = new Set(visibleEntries().map((x) => x.path || (fm.path === '/' ? '/' + x.name : fm.path + '/' + x.name)));
          renderSelection();
        } else if (e.key === 'Delete') {
          if (fm.selected.size) { e.preventDefault(); openDeleteModal(Array.from(fm.selected)); }
        } else if (e.key === 'F2') {
          if (fm.selected.size === 1) { e.preventDefault(); openRenameModal(Array.from(fm.selected)[0]); }
        } else if (e.key === 'Backspace' && fm.path !== '/') {
          e.preventDefault(); goUp();
        }
      });
    }

    return { bind, enter, load, renderMain, places, invalidate: () => fm.cache.clear(), closeDest, closeFolderModal, closeRenameModal, closeDeleteModal };
  })();

  function setView(view) {
    activeView = view;
    $('content').hidden = view !== 'sync';
    $('filesView').hidden = view !== 'files';
    $('logsView').hidden = view !== 'logs';
    for (const [id, name] of [['tabSync', 'sync'], ['tabFiles', 'files'], ['tabLogs', 'logs']]) {
      const el = $(id);
      el.classList.toggle('active', name === view);
      if (name === view) el.setAttribute('aria-current', 'page');
      else el.removeAttribute('aria-current');
    }
    if (view === 'files') FileManager.enter();
    else if (view === 'logs') renderLogsPage();
    else render();
  }

  // ------------------------------------------------------------------ events from Python
  window.__tsEvent = function (type, payload) {

    if (type === 'state') {
      if (!payload) return;
      if (!S || (payload.revision || 0) >= (S.revision || 0)) {
        S = payload;
        if (pendingAction && (payload.revision || 0) > pendingRev) clearPending();
        render();
      }
    } else if (type === 'toast') {
      showToast(payload.message, payload.kind || 'info');
    }
  };

  // ------------------------------------------------------------------ static icons & bindings
  function injectStaticIcons() {
    renderWordmark('TERABOX SYNC');
    $('btnSettings').innerHTML = icon('settings');
    $('btnCloseSettings').innerHTML = icon('x');
    $('btnCloseSession').innerHTML = icon('x');
    $('iconLocal').innerHTML = icon('monitor');
    $('iconRemote').innerHTML = icon('cloud');
    document.querySelectorAll('[data-icon]').forEach((el) => { el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)); });
  }

  function burstFrom(el, colors, scale) {
    if (!el || reduceMotion()) return;
    const r = el.getBoundingClientRect();
    Sparks.pop(r.left + r.width / 2, r.top + r.height / 2, colors, scale);
  }

  function bindSparkPresses() {
    const ink = () => cssColor('--phi-ink');
    const orange = () => cssColor('--phi-orange');
    const bar = () => cssColor('--phi-bar');
    document.addEventListener('click', (e) => {
      const target = e.target && e.target.closest ? e.target : null;
      const btn = target && target.closest('.btn, .mini-btn');
      if (!btn || btn.disabled) return;
      if (btn.classList.contains('btn-primary')) burstFrom(btn, [ink(), orange()], 1);
      else burstFrom(btn, [ink(), bar()], 0.7);
    }, true);
    document.querySelectorAll('.switch input').forEach((input) => {
      input.addEventListener('change', () => {
        if (input.checked) burstFrom(input, [ink(), orange()], 0.55);
      });
    });
  }

  function bindEvents() {
    $('btnSettings').addEventListener('click', openSettings);
    $('btnCloseSettings').addEventListener('click', closeSettings);
    $('btnCancelSettings').addEventListener('click', closeSettings);
    $('settingsModal').addEventListener('mousedown', (e) => { if (e.target === $('settingsModal')) closeSettings(); });
    $('setRemoteBase').addEventListener('input', updateRemotePreview);
    $('btnSaveSettings').addEventListener('click', saveSettings);

    // Human-like pace: picking a preset fills the numbers; typing a number switches to Custom.
    document.querySelectorAll('input[name="pacePreset"]').forEach((radio) => {
      radio.addEventListener('change', () => {
        if (radio.checked && radio.value !== 'custom') applyPacePreset(radio.value);
        updatePaceSummary();
      });
    });
    document.querySelectorAll('.pace-group .num-input').forEach((input) => {
      input.addEventListener('input', () => {
        selectPacePreset('custom');
        updatePaceSummary();
      });
    });


    $('btnChooseFolder').addEventListener('click', () => runAction('choose'));
    $('btnPrimary').addEventListener('click', () => runAction($('btnPrimary').dataset.action));
    $('btnSecondary').addEventListener('click', () => runAction($('btnSecondary').dataset.action));
    $('btnConnect').addEventListener('click', connectAction);

    // Session key (last-resort sign-in)
    $('btnSessionKey').addEventListener('click', openSessionModal);

    // Manual session key inside Settings
    $('btnSettingsSessionConnect').addEventListener('click', submitSettingsSessionKey);
    $('setSessionKey').addEventListener('input', () => {
      setSettingsSessionError('');
      if (settingsKeyFailed) { settingsKeyFailed = false; renderSettingsSessionState(); }
    });
    $('setSessionKey').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submitSettingsSessionKey(); }
    });

    $('btnCloseSession').addEventListener('click', closeSessionModal);
    $('btnSessionCancel').addEventListener('click', closeSessionModal);
    $('btnSessionConnect').addEventListener('click', submitSessionKey);
    $('sessionModal').addEventListener('mousedown', (e) => { if (e.target === $('sessionModal')) closeSessionModal(); });
    $('sessionKeyInput').addEventListener('input', () => setSessionError(''));
    $('sessionKeyInput').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submitSessionKey(); }
    });

    $('btnSignOut').addEventListener('click', () => armButton($('btnSignOut'), 'Confirm sign out?', doSignOut));
    $('btnSignOut2').addEventListener('click', () => armButton($('btnSignOut2'), 'Click again to confirm', doSignOut));

    $('btnOpenLocal').addEventListener('click', async () => {
      try { const r = await callApi('open_local_folder'); if (r && r.error) showToast(r.error, 'error'); }
      catch (e) { showToast(errText(e), 'error'); }
    });
    $('btnOpenRemote').addEventListener('click', async () => {
      try { const r = await callApi('open_remote_folder'); if (r && r.error) showToast(r.error, 'error'); }
      catch (e) { showToast(errText(e), 'error'); }
    });
    for (const [id, view] of [['tabSync', 'sync'], ['tabFiles', 'files'], ['tabLogs', 'logs']]) {
      $(id).addEventListener('click', () => setView(view));
    }
    $('btnExportLogsCsv').addEventListener('click', exportLogsCsv);
    $('btnCopyLogsPage').addEventListener('click', copyActivity);
    $('btnClearLogsPage').addEventListener('click', clearActivity);
    $('btnCopyLog').addEventListener('click', copyActivity);
    $('btnCopyErrors').addEventListener('click', copyErrors);
    $('btnClearLog').addEventListener('click', clearActivity);

    FileManager.bind();

    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if (!$('fmDeleteModal').hidden) FileManager.closeDeleteModal();
      else if (!$('fmRenameModal').hidden) FileManager.closeRenameModal();
      else if (!$('fmFolderModal').hidden) FileManager.closeFolderModal();
      else if (!$('fmDestModal').hidden) FileManager.closeDest();
      else if (!$('sessionModal').hidden) closeSessionModal();
      else if (!$('settingsModal').hidden) closeSettings();
    });

    bindSparkPresses();
  }

  // ------------------------------------------------------------------ init
  async function init() {
    if (started || demoMode) return;
    if (!window.pywebview || !window.pywebview.api) return;
    started = true;
    try {
      const st = await window.pywebview.api.ui_ready();
      if (st) { S = st; render(); }
    } catch (err) {
      console.error(err);
      showToast('Could not load the app state: ' + errText(err), 'error', 8000);
    }
    setInterval(refreshRelativeTimes, 20000);
  }

  function boot() {
    if (started) return;
    if (window.pywebview && window.pywebview.api) { init(); return; }
    const params = new URLSearchParams(location.search);
    const demo = params.get('demo');
    if (demo) startDemo(demo);
  }

  document.addEventListener('DOMContentLoaded', () => {
    injectStaticIcons();
    bindEvents();
    if (window.pywebview && window.pywebview.api) init();
    else setTimeout(boot, 450);
  });
  window.addEventListener('pywebviewready', () => { if (document.readyState !== 'loading') init(); });

  // ==========================================================================
  // Demo mode (?demo=syncing|insync|onboarding|connect|login|paused|attention|settings|reconnect)
  // Only used for local UI previews / screenshots in a normal browser.
  // ==========================================================================
  function buildDemoState(kind) {
    const now = Date.now() / 1000;
    const emptyProgress = (over = {}) => Object.assign({
      phase: 'idle', current: '', file_index: 0, file_total: 0, file_progress: 0,
      done: 0, total: 0, uploaded: 0, deleted: 0, skipped: 0, failed: 0, created_dirs: 0,
      bytes_uploaded: 0, bytes_total: 0, trigger: '',
    }, over);
    const L = (id, level, message, ago) => ({ id, ts: now - ago, level, message });
    const root = 'C:\\Users\\Alex\\Documents\\Projects';
    const base = {
      revision: 1, version: '1.0.0',
      config: {
        local_root: root, remote_base: '/TeraboxSync', mirror_deletes: true, minimize_to_tray: true, start_with_windows: true, visible_browser: false, auto_sync: true,
        pace_preset: 'balanced', upload_gap_min: 2, upload_gap_max: 6, op_delay_min: 0.6, op_delay_max: 1.8, batch_size: 8, batch_break_min: 45, batch_break_max: 120, startup_delay: 20,
        watch_debounce_seconds: 1.6, retry_base_seconds: 20, retry_max_seconds: 300, login_wait_minutes: 30,
      },
      setup: { has_folder: true, folder_missing: false, local_root: root, local_name: 'Projects', remote_root: '/TeraboxSync/Projects', remote_base: '/TeraboxSync' },
      connection: { connected: true, login_active: false, has_saved_session: true, visible_browser: false },
      sync: { paused: false, busy: false, phase: 'idle', current: '' },
      progress: emptyProgress(),
      stats: { files: 128, bytes: 4812345678, dirs: 14, last_sync_at: now - 180, last_result: 'ok', last_error: '' },
      logs: [
        L(1, 'folder', 'Created folder on Terabox: design', 212),
        L(2, 'delete', 'Deleted from Terabox: archive/old-draft.docx', 208),
        L(3, 'upload', 'Uploaded: notes/roadmap.md', 202),
        L(4, 'info', "Replacing previous version of 'notes/roadmap.md' on Terabox…", 200),
        L(5, 'upload', 'Uploaded: reports/Q3-summary.pdf', 196),
        L(6, 'success', 'Sync complete (4 uploaded, 1 deleted, 121 unchanged).', 185),
      ],
    };

    if (kind === 'onboarding') {
      return Object.assign(base, {
        revision: 2,
        config: Object.assign({}, base.config, { local_root: '', mirror_deletes: true, start_with_windows: false }),
        setup: { has_folder: false, folder_missing: false, local_root: '', local_name: '', remote_root: '', remote_base: '/TeraboxSync' },
        connection: { connected: false, login_active: false, has_saved_session: false, visible_browser: false },
        stats: { files: 0, bytes: 0, dirs: 0, last_sync_at: null, last_result: 'idle', last_error: '' },
        logs: [L(1, 'info', 'Terabox Sync is ready.', 2)],
      });
    }
    if (kind === 'connect') {
      return Object.assign(base, {
        connection: { connected: false, login_active: false, has_saved_session: false, visible_browser: false },
        stats: { files: 0, bytes: 0, dirs: 0, last_sync_at: null, last_result: 'idle', last_error: '' },
        logs: [L(1, 'info', 'Terabox Sync is ready.', 9), L(2, 'info', 'Folder selected. Your mirror is being prepared.', 4)],
      });
    }
    if (kind === 'reconnect') {
      return Object.assign(base, {
        connection: { connected: false, login_active: false, has_saved_session: true, visible_browser: false },
        logs: [L(1, 'success', 'Connected to Terabox.', 4000), L(2, 'warn', "Your Terabox session has expired. Click 'Connect Terabox' to sign in again.", 40)],
      });
    }
    if (kind === 'login') {
      return Object.assign(base, {
        connection: { connected: false, login_active: true, has_saved_session: true, visible_browser: false },
        logs: [L(1, 'info', 'Terabox Sync is ready.', 12), L(2, 'info', 'Opening Chrome — please sign in to Terabox in the window that appears.', 3)],
        stats: Object.assign({}, base.stats, { files: 0, bytes: 0, dirs: 0, last_sync_at: null, last_result: 'idle' }),
      });
    }
    if (kind === 'paused') {
      return Object.assign(base, {
        sync: { paused: true, busy: false, phase: 'idle', current: '' },
        logs: [L(1, 'success', 'Sync complete (2 uploaded, 124 unchanged).', 120), L(2, 'info', 'Auto-sync paused. New changes will sync when you resume.', 30)],
      });
    }
    if (kind === 'syncing') {
      return Object.assign(base, {
        sync: { paused: false, busy: true, phase: 'uploading', current: 'design/logo-refresh.png' },
        progress: emptyProgress({
          phase: 'uploading', current: 'design/logo-refresh.png', file_index: 3, file_total: 7, file_progress: 0.58,
          done: 4, total: 7, uploaded: 3, deleted: 1, skipped: 121, failed: 0, created_dirs: 1,
          bytes_uploaded: 182452224, bytes_total: 310378496, trigger: 'manual',
        }),
        stats: Object.assign({}, base.stats, { files: 124, last_result: 'syncing' }),
        logs: [
          L(5, 'info', 'Scanning your folder…', 26),
          L(6, 'success', 'Connected to Terabox.', 25),
          L(7, 'upload', 'Uploaded: assets/banner.png', 21),
          L(8, 'folder', 'Created folder on Terabox: design', 18),
          L(9, 'delete', 'Deleted from Terabox: archive/old-draft.docx', 15),
          L(10, 'upload', 'Uploaded: notes/roadmap.md', 11),
          L(11, 'info', "Replacing previous version of 'notes/roadmap.md' on Terabox…", 9),
          L(12, 'upload', 'Uploaded: reports/Q3-summary.pdf', 6),
        ],
      });
    }
    if (kind === 'attention') {
      return Object.assign(base, {
        progress: emptyProgress({ phase: 'idle', current: '', file_total: 6, file_index: 6, done: 6, total: 6, uploaded: 5, deleted: 0, skipped: 121, failed: 1, bytes_uploaded: 231424000, bytes_total: 231424000, trigger: 'manual' }),
        stats: Object.assign({}, base.stats, { files: 124, last_result: 'partial', last_error: '' }),
        logs: [
          L(1, 'folder', 'Created folder on Terabox: design', 24),
          L(2, 'upload', 'Uploaded: design/logo-refresh.png', 20),
          L(3, 'error', "Could not upload 'videos/demo-reel.mp4': Timed out waiting for 'demo-reel.mp4' to finish uploading.", 13),
          L(4, 'warn', 'Sync finished with 1 issue. It will retry automatically.', 12),
        ],
      });
    }
    if (kind === 'settings') {
      const st = buildDemoState('insync');
      return st;
    }
    return base;
  }

  function startDemo(kind) {
    demoMode = kind || 'insync';
    S = buildDemoState(demoMode);
    render();
    if (demoMode === 'settings') setTimeout(openSettings, 80);
    setInterval(refreshRelativeTimes, 20000);
  }

  function demoApi(name, ...args) {
    return new Promise((resolve) => {
      setTimeout(() => {
        if (name === 'get_state') return resolve(S);
        if (name === 'save_settings') {
          const values = args[0] || {};
          S = Object.assign({}, S, { config: Object.assign({}, S.config, values), revision: (S.revision || 0) + 1 });
          const name2 = S.setup.local_name || 'Folder';
          S.setup = Object.assign({}, S.setup, { remote_base: values.remote_base || '/TeraboxSync', remote_root: `${(values.remote_base || '/TeraboxSync').replace(/\/+$/, '')}/${name2}` });
          return resolve({ ok: true, settings: S.config, changed_remote: false, autostart_failed: false });
        }
        if (name === 'choose_folder' || name === 'connect_terabox' || name === 'cancel_login' || name === 'import_session') {
          showToast('This is a preview — actions are disabled in demo mode.', 'info');
          return resolve({ ok: false });
        }
        if (name === 'sign_out') {
          showToast('This is a preview — actions are disabled in demo mode.', 'info');
          return resolve({ ok: true });
        }
        if (name === 'fm_list') {
          const p = normPath(args[0] || '/');
          const now = Date.now() / 1000;
          const entries = p === '/'
            ? [
                { name: 'TeraboxSync', path: '/TeraboxSync', is_dir: true, size: 0, mtime: now - 86400 },
                { name: 'Documents', path: '/Documents', is_dir: true, size: 0, mtime: now - 172800 },
                { name: 'welcome.txt', path: '/welcome.txt', is_dir: false, size: 1240, mtime: now - 7200 },
              ]
            : p === '/TeraboxSync'
              ? [
                  { name: 'Projects', path: '/TeraboxSync/Projects', is_dir: true, size: 0, mtime: now - 3600 },
                  { name: 'Archive', path: '/TeraboxSync/Archive', is_dir: true, size: 0, mtime: now - 604800 },
                  { name: 'notes.md', path: '/TeraboxSync/notes.md', is_dir: false, size: 4820, mtime: now - 180 },
                ]
              : [
                  { name: 'design', path: p + '/design', is_dir: true, size: 0, mtime: now - 1800 },
                  { name: 'reports', path: p + '/reports', is_dir: true, size: 0, mtime: now - 3600 },
                  { name: 'roadmap.md', path: p + '/roadmap.md', is_dir: false, size: 8192, mtime: now - 120 },
                  { name: 'Q3-summary.pdf', path: p + '/Q3-summary.pdf', is_dir: false, size: 241152, mtime: now - 2400 },
                ];
          return resolve({ ok: true, path: p, entries });
        }
        if (name === 'fm_mkdir') {
          const parent = normPath(args[0] || '/');
          const target = (parent === '/' ? '' : parent) + '/' + String(args[1] || 'New folder');
          showToast('This is a preview — actions are disabled in demo mode.', 'info');
          return resolve({ ok: false, error: 'Preview only.', path: target });
        }
        if (name === 'fm_copy' || name === 'fm_move' || name === 'fm_delete' || name === 'fm_rename' || name === 'fm_download' || name === 'open_terabox_path') {
          showToast('This is a preview — actions are disabled in demo mode.', 'info');
          return resolve({ ok: false, error: 'Preview only.' });
        }
        resolve({ ok: true });
      }, 60);
    });
  }
})();
