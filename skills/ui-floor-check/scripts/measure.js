// One function for page.evaluate / browser_evaluate. Returns only what is wrong at the present window size.
() => {
  const MAX = 15;
  const vw = document.documentElement.clientWidth;
  const vh = window.innerHeight;
  const out = { width: vw, overflow: [], contrast: [], overImage: [], targets: [], wrapped: [], clipped: [], images: [], focus: [] };
  const name = (el) => {
    const cls = typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '';
    const text = (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 40);
    return `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}${cls}${text ? ` "${text}"` : ''}`;
  };
  const add = (key, el, note) => { if (out[key].length < MAX) out[key].push(note ? `${name(el)}: ${note}` : name(el)); };
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  };

  // Colours: a canvas turns every CSS form (oklch, color-mix, names) into the four bytes that are painted.
  const ctx = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
  const rgba = (css) => {
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = css;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const lum = (c) => {
    const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const ground = (el) => { // painted background behind el, or null when a picture or gradient is involved
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.backgroundImage !== 'none') return null;
      const c = rgba(s.backgroundColor);
      if (c[3] > 0) layers.push(c);
      if (c[3] === 1) break;
      if (s.position === 'fixed' || s.position === 'absolute') return null; // lies over something else than its parent
    }
    return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1]);
  };

  const all = [...document.body.querySelectorAll('*')].filter(visible);
  for (const el of all) {
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if ((r.right > vw + 1 || r.left < -1) && s.position !== 'fixed') {
      let scrolls = false; // inside a scroll area or a clipped carousel it is wanted
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible') { scrolls = true; break; }
      if (!scrolls) add('overflow', el, `${Math.round(r.left)} to ${Math.round(r.right)} of ${vw}px`);
    }
    const ownText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!ownText || r.width <= 2) continue; // 1 px wide: text for screen readers only
    if (/hidden|clip/.test(s.overflow) && s.textOverflow !== 'ellipsis' && (el.scrollHeight > el.clientHeight + 3 || el.scrollWidth > el.clientWidth + 3)) add('clipped', el);
    if (el.closest('[disabled], [aria-disabled="true"]')) continue;
    const bg = ground(el);
    if (!bg) { add('overImage', el); continue; }
    const size = parseFloat(s.fontSize);
    const need = size >= 24 || (size >= 18.66 && +s.fontWeight >= 700) ? 3 : 4.5;
    const got = ratio(over(rgba(s.color), bg), bg);
    if (got < need) add('contrast', el, `${got.toFixed(2)}:1, needs ${need}`);
  }

  const controls = all.filter((e) => e.matches('a[href], button, input:not([type=hidden]), select, textarea, [role=button], [tabindex]:not([tabindex="-1"])'));
  const active = document.hasFocus(); // in a window that is not active :focus never matches
  if (!active) out.note = 'focus not checked: the window is not active';
  const before = document.activeElement;
  for (const el of controls) {
    const r = el.getBoundingClientRect();
    const inText = el.matches('a') && getComputedStyle(el).display === 'inline' && el.parentElement.innerText.trim() !== el.innerText.trim();
    if (!inText && (r.width < 24 || r.height < 24)) add('targets', el, `${Math.round(r.width)} x ${Math.round(r.height)} px`);
    if (el.matches('button, [role=button], a[class*=btn], a[class*=button]') && el.innerText.trim().length < 40) {
      const range = document.createRange();
      range.selectNodeContents(el);
      const lines = new Set([...range.getClientRects()].filter((q) => q.width > 1).map((q) => Math.round(q.top / 6)));
      const line = parseFloat(getComputedStyle(el).lineHeight) || parseFloat(getComputedStyle(el).fontSize) * 1.3;
      if (lines.size > 1 && range.getBoundingClientRect().height > line * 1.7) add('wrapped', el);
    }
    if (active && out.focus.length < MAX && !el.disabled) {
      const look = () => { const s = getComputedStyle(el); return [s.outlineStyle, s.outlineWidth, s.boxShadow, s.borderColor, s.backgroundColor, s.textDecorationLine].join(); };
      const plain = look();
      el.focus({ preventScroll: true, focusVisible: true });
      if (document.activeElement === el && look() === plain) add('focus', el);
      el.blur();
    }
  }
  if (before && before !== document.body) before.focus({ preventScroll: true });

  for (const img of document.images) {
    if (img.complete && !img.naturalWidth && img.currentSrc) add('images', img, `not loaded: ${img.currentSrc.slice(-60)}`);
    else if (!img.hasAttribute('alt')) add('images', img, `no alt: ${img.currentSrc.slice(-60)}`);
  }
  const bar = all.find((e) => /fixed|sticky/.test(getComputedStyle(e).position) && e.getBoundingClientRect().top <= 1 && e.getBoundingClientRect().width > vw * 0.8 && e.getBoundingClientRect().height < vh * 0.95);
  if (bar && bar.getBoundingClientRect().height > vh * 0.2) out.header = `${name(bar)}: ${Math.round((bar.getBoundingClientRect().height / vh) * 100)} % of the first screen`;

  return Object.fromEntries(Object.entries(out).filter(([, v]) => !Array.isArray(v) || v.length));
}
