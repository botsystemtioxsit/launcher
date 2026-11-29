// «Студия обоев»: сцена из слоёв. Лежит в параметре ?layout=<json>; в редакторе (?edit=1) слои двигаются мышью, а изменения уходят окну плагина GS.send({t:'layout'}).
(function () {
'use strict';
const q = new URLSearchParams(location.search);
const EDIT = q.get('edit') === '1';
const FPS = Math.max(10, Math.min(60, parseInt(q.get('fps') || '60', 10) || 60));
const FONTS = ['Segoe UI', 'Cascadia Mono', 'Consolas', 'Georgia', 'Impact', 'Bahnschrift', 'Arial Black', 'Courier New', 'Trebuchet MS'];
const uid = () => 'l' + Math.random().toString(36).slice(2, 8);
const clone = (o) => JSON.parse(JSON.stringify(o));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// ---------- сцены ----------
function mk(type, o) { return Object.assign({ id: uid(), type, name: NAMES[type] || type, x: 0.3, y: 0.3, w: 0.4, h: 0.2, rot: 0, op: 1, vis: true, lock: false }, DEF[type] || {}, o || {}); }
const NAMES = { text: 'Текст', clock: 'Часы', image: 'Картинка', video: 'Видео', shape: 'Фигура', particles: 'Частицы', eq: 'Эквалайзер' };
const DEF = {
  text: { t: 'Привет, мир', font: 'Segoe UI', size: 9, color: '#ffffff', weight: 700, align: 'center', glow: 0.5, spacing: 0, italic: false },
  clock: { fmt: '24', sec: false, date: true, font: 'Segoe UI', size: 18, color: '#00f0ff', glow: 0.8 },
  image: { src: '', fit: 'cover', radius: 0 },
  video: { src: '', fit: 'cover' },
  shape: { kind: 'rect', c1: '#6c4dff', c2: '#ff2a9d', ang: 135, radius: 0.1, bw: 0, bc: '#ffffff', blur: 0 },
  particles: { kind: 'snow', count: 120, speed: 1, size: 1, color: '#ffffff', wind: 0.2 },
  eq: { bars: 32, c1: '#00f0ff', c2: '#ff2a9d', mirror: false, gap: 0.3 },
};
function defaultScene() {
  return { v: 1, bg: { t: 'gradient', c1: '#070314', c2: '#2a0a4a', ang: 160, src: '', fit: 'cover' }, fx: { vignette: 0.3, grain: 0, scan: 0, blur: 0 }, layers: [
    mk('particles', { name: 'Звёзды', x: 0, y: 0, w: 1, h: 1, kind: 'stars', count: 140, color: '#ffffff', speed: 0.4 }),
    mk('clock', { x: 0.25, y: 0.34, w: 0.5, h: 0.32 }),
  ] };
}
const PRESETS = {
  'Неоновые часы': () => ({ v: 1, bg: { t: 'gradient', c1: '#06050d', c2: '#1a0a3a', ang: 180, src: '', fit: 'cover' }, fx: { vignette: 0.4, grain: 0, scan: 0.1, blur: 0 }, layers: [
    mk('shape', { name: 'Свечение', x: 0.2, y: 0.2, w: 0.6, h: 0.6, kind: 'circle', c1: '#ff2a9d', c2: '#00f0ff', op: 0.18, blur: 0 }),
    mk('clock', { x: 0.2, y: 0.33, w: 0.6, h: 0.34, size: 22, color: '#00f0ff' })] }),
  'Звёздная ночь': () => ({ v: 1, bg: { t: 'gradient', c1: '#02030a', c2: '#101a46', ang: 180, src: '', fit: 'cover' }, fx: { vignette: 0.35, grain: 0, scan: 0, blur: 0 }, layers: [
    mk('particles', { name: 'Звёзды', x: 0, y: 0, w: 1, h: 1, kind: 'stars', count: 220, speed: 0.3 }),
    mk('particles', { name: 'Светлячки', x: 0, y: 0.4, w: 1, h: 0.6, kind: 'fireflies', count: 30, color: '#ffe38a', speed: 0.6 }),
    mk('clock', { x: 0.3, y: 0.08, w: 0.4, h: 0.2, size: 12, color: '#cfe0ff', glow: 0.4 })] }),
  'Дождливый вечер': () => ({ v: 1, bg: { t: 'gradient', c1: '#10141c', c2: '#2b3342', ang: 180, src: '', fit: 'cover' }, fx: { vignette: 0.5, grain: 0.1, scan: 0, blur: 0 }, layers: [
    mk('particles', { name: 'Дождь', x: 0, y: 0, w: 1, h: 1, kind: 'rain', count: 220, speed: 1.2, color: '#a9c4ff', wind: 0.25 }),
    mk('clock', { x: 0.3, y: 0.4, w: 0.4, h: 0.2, size: 14, color: '#dfe8ff', glow: 0.2, date: true })] }),
  'Эквалайзер': () => ({ v: 1, bg: { t: 'gradient', c1: '#0a0618', c2: '#240a3a', ang: 160, src: '', fit: 'cover' }, fx: { vignette: 0.3, grain: 0, scan: 0, blur: 0 }, layers: [
    mk('eq', { name: 'Звук', x: 0.1, y: 0.45, w: 0.8, h: 0.45, bars: 48, c1: '#00f0ff', c2: '#ff2a9d' }),
    mk('clock', { x: 0.3, y: 0.1, w: 0.4, h: 0.2, size: 12, date: false })] }),
  'Метель': () => ({ v: 1, bg: { t: 'gradient', c1: '#0b1730', c2: '#3a5b86', ang: 180, src: '', fit: 'cover' }, fx: { vignette: 0.25, grain: 0, scan: 0, blur: 0 }, layers: [
    mk('particles', { name: 'Снег', x: 0, y: 0, w: 1, h: 1, kind: 'snow', count: 260, speed: 1.2, color: '#ffffff', wind: 0.4 }),
    mk('text', { x: 0.2, y: 0.4, w: 0.6, h: 0.2, t: 'С Новым годом!', size: 9, color: '#ffffff' })] }),
};

let scene;
try { scene = JSON.parse(q.get('layout') || ''); if (!scene || !Array.isArray(scene.layers)) throw 0; } catch (e) { scene = defaultScene(); }
scene.bg = Object.assign({ t: 'gradient', c1: '#070314', c2: '#2a0a4a', ang: 160, src: '', fit: 'cover' }, scene.bg || {});
scene.fx = Object.assign({ vignette: 0, grain: 0, scan: 0, blur: 0 }, scene.fx || {});

// ---------- аудио ----------
let audio = null;
if (window.GS) GS.on('audio', (d) => { audio = d; });
function bandsNow(n, t) {
  const b = audio && audio.bands && audio.bands.length ? audio.bands : null;
  const out = new Array(n);
  const active = b && audio.level > 0.005;
  for (let i = 0; i < n; i++) {
    if (active) { const k = (i / n) * b.length; out[i] = clamp(b[Math.floor(k)] || 0, 0, 1); }
    else out[i] = EDIT ? 0.25 + 0.2 * Math.sin(t * 2 + i * 0.5) + 0.15 * Math.sin(t * 3.1 + i * 1.3) : 0;
  }
  return out;
}

// ---------- слои: показ ----------
const css = (el, o) => Object.assign(el.style, o);
const glow = (c, g) => g > 0 ? `0 0 ${0.08 * g}em ${c}, 0 0 ${0.35 * g}em ${c}99` : 'none';
function two(n) { return String(n).padStart(2, '0'); }

const R = {
  text(l, el) { const d = document.createElement('div'); css(d, { width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: l.align === 'left' ? 'flex-start' : l.align === 'right' ? 'flex-end' : 'center', textAlign: l.align, whiteSpace: 'pre-wrap', fontFamily: `'${l.font}',sans-serif`, fontSize: `calc(var(--u)*${l.size})`, fontWeight: l.weight, fontStyle: l.italic ? 'italic' : 'normal', color: l.color, letterSpacing: l.spacing + 'em', textShadow: glow(l.color, l.glow), lineHeight: 1.1 }); d.textContent = l.t; el.append(d); return null; },
  clock(l, el) {
    const d = document.createElement('div'); css(d, { width: '100%', height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', fontFamily: `'${l.font}',sans-serif`, color: l.color, textShadow: glow(l.color, l.glow), lineHeight: 1 });
    const t = document.createElement('div'); css(t, { fontSize: `calc(var(--u)*${l.size})`, fontWeight: 700, letterSpacing: '.04em' });
    const dt = document.createElement('div'); css(dt, { fontSize: `calc(var(--u)*${l.size * 0.16})`, letterSpacing: '.3em', textTransform: 'uppercase', marginTop: `calc(var(--u)*${l.size * 0.1})`, opacity: 0.85 });
    d.append(t, dt); el.append(d);
    let last = '';
    return { tick() {
      const n = new Date(); let h = n.getHours(); let suf = '';
      if (l.fmt === '12') { suf = h >= 12 ? ' PM' : ' AM'; h = h % 12 || 12; }
      const s = (l.fmt === '12' ? String(h) : two(h)) + ':' + two(n.getMinutes()) + (l.sec ? ':' + two(n.getSeconds()) : '') + suf;
      if (s !== last) { last = s; t.textContent = s; dt.textContent = l.date ? n.toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' }) : ''; }
    } };
  },
  image(l, el) { if (!l.src) { const d = document.createElement('div'); css(d, { width: '100%', height: '100%', border: '2px dashed #8a8f9c', boxSizing: 'border-box', display: EDIT ? 'flex' : 'none', alignItems: 'center', justifyContent: 'center', color: '#b4bbc8', font: '13px Segoe UI' }); d.textContent = 'Выберите картинку'; el.append(d); return null; } const i = document.createElement('img'); i.src = l.src; css(i, { objectFit: l.fit, borderRadius: `calc(var(--u)*${l.radius})` }); i.draggable = false; el.append(i); return null; },
  video(l, el) { if (!l.src) { const d = document.createElement('div'); css(d, { width: '100%', height: '100%', border: '2px dashed #8a8f9c', boxSizing: 'border-box', display: EDIT ? 'flex' : 'none', alignItems: 'center', justifyContent: 'center', color: '#b4bbc8', font: '13px Segoe UI' }); d.textContent = 'Выберите видео'; el.append(d); return null; } const v = document.createElement('video'); v.src = l.src; v.autoplay = true; v.loop = true; v.muted = true; v.playsInline = true; css(v, { objectFit: l.fit }); el.append(v); v.play && v.play().catch(() => {}); return null; },
  shape(l, el) { const d = document.createElement('div'); css(d, { width: '100%', height: '100%', background: `linear-gradient(${l.ang}deg,${l.c1},${l.c2})`, borderRadius: l.kind === 'circle' ? '50%' : `calc(var(--u)*${l.radius * 10})`, border: l.bw > 0 ? `${l.bw}px solid ${l.bc}` : 'none', boxSizing: 'border-box', backdropFilter: l.blur > 0 ? `blur(${l.blur}px)` : 'none' }); el.append(d); return null; },
  particles(l, el) { const c = document.createElement('canvas'); el.append(c); return particles(l, c); },
  eq(l, el) { const c = document.createElement('canvas'); el.append(c); return eqDraw(l, c); },
};

function sizeCanvas(c) { const w = Math.max(2, Math.round(c.clientWidth)), h = Math.max(2, Math.round(c.clientHeight)); if (c.width !== w || c.height !== h) { c.width = w; c.height = h; return true; } return false; }
function particles(l, c) {
  const ctx = c.getContext('2d'); let ps = [], W = 0, H = 0;
  const n = clamp(l.count | 0, 1, 600), rnd = Math.random;
  const spawn = (p, init) => {
    p.x = rnd() * W; p.y = init ? rnd() * H : (l.kind === 'bubbles' || l.kind === 'sparks' ? H + 10 : -10); p.ph = rnd() * 6.28;
    const s = l.size;
    if (l.kind === 'snow') { p.r = (1 + rnd() * 2.5) * s; p.vy = (20 + rnd() * 40) * l.speed; p.vx = 0; }
    else if (l.kind === 'rain') { p.r = 1; p.len = (10 + rnd() * 14) * s; p.vy = (500 + rnd() * 300) * l.speed; p.vx = 0; }
    else if (l.kind === 'bubbles') { p.r = (3 + rnd() * 10) * s; p.vy = -(15 + rnd() * 35) * l.speed; p.vx = 0; }
    else if (l.kind === 'sparks') { p.r = (1 + rnd() * 2) * s; p.vy = -(40 + rnd() * 100) * l.speed; p.vx = (rnd() - 0.5) * 40; p.life = 1; }
    else { p.r = (0.6 + rnd() * 1.6) * s; p.vy = 0; p.vx = 0; p.vx2 = (rnd() - 0.5) * 6 * l.speed; p.vy2 = (rnd() - 0.5) * 6 * l.speed; }
    if (l.kind === 'sparks') p.y = init ? rnd() * H : H + 5;
  };
  return { tick(dt, t) {
    if (sizeCanvas(c) || !ps.length) { W = c.width; H = c.height; ps = []; for (let i = 0; i < n; i++) { const p = {}; spawn(p, true); ps.push(p); } }
    ctx.clearRect(0, 0, W, H); const wind = l.wind * 80;
    for (const p of ps) {
      if (l.kind === 'snow') { p.y += p.vy * dt; p.x += (Math.sin(t + p.ph) * 14 + wind) * dt; if (p.y > H + 5 || p.x > W + 10 || p.x < -10) spawn(p, false); ctx.fillStyle = l.color; ctx.globalAlpha = 0.85; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.fill(); }
      else if (l.kind === 'rain') { p.y += p.vy * dt; p.x += wind * 2 * dt; if (p.y > H + 20) spawn(p, false); ctx.strokeStyle = l.color; ctx.globalAlpha = 0.5; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x + wind * 0.04 * p.len / 10, p.y - p.len); ctx.stroke(); }
      else if (l.kind === 'bubbles') { p.y += p.vy * dt; p.x += (Math.sin(t * 0.8 + p.ph) * 10 + wind * 0.3) * dt; if (p.y < -20) spawn(p, false); ctx.strokeStyle = l.color; ctx.globalAlpha = 0.55; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.stroke(); }
      else if (l.kind === 'sparks') { p.y += p.vy * dt; p.x += (p.vx + wind) * dt; p.life -= dt * 0.5 * l.speed; if (p.life <= 0 || p.y < -10) { spawn(p, false); p.life = 1; } ctx.fillStyle = l.color === '#ffffff' ? '#ffb347' : l.color; ctx.globalAlpha = clamp(p.life, 0, 1); ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.fill(); }
      else if (l.kind === 'fireflies') { p.x += (p.vx2 + Math.sin(t * 0.7 + p.ph) * 8) * dt; p.y += (p.vy2 + Math.cos(t * 0.6 + p.ph) * 8) * dt; if (p.x < 0) p.x = W; if (p.x > W) p.x = 0; if (p.y < 0) p.y = H; if (p.y > H) p.y = 0; const a = 0.3 + 0.7 * Math.abs(Math.sin(t * 1.3 + p.ph)); const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 8); g.addColorStop(0, l.color); g.addColorStop(1, 'rgba(0,0,0,0)'); ctx.globalAlpha = a * 0.7; ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 8, 0, 6.28); ctx.fill(); ctx.globalAlpha = a; ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.fill(); }
      else { p.x += p.vx2 * dt * 0.3; if (p.x > W) p.x = 0; if (p.x < 0) p.x = W; ctx.fillStyle = l.color; ctx.globalAlpha = 0.35 + 0.65 * Math.abs(Math.sin(t * (0.5 + l.speed) + p.ph)); ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.fill(); }
    }
    ctx.globalAlpha = 1;
  } };
}
function eqDraw(l, c) {
  const ctx = c.getContext('2d');
  return { tick(dt, t) {
    sizeCanvas(c); const W = c.width, H = c.height; ctx.clearRect(0, 0, W, H);
    const n = clamp(l.bars | 0, 4, 128), b = bandsNow(n, t), bw = W / n, gw = bw * l.gap;
    const g = ctx.createLinearGradient(0, H, 0, 0); g.addColorStop(0, l.c1); g.addColorStop(1, l.c2); ctx.fillStyle = g;
    for (let i = 0; i < n; i++) {
      const h = Math.max(2, b[i] * H * (l.mirror ? 0.5 : 1)), x = i * bw + gw / 2, w = Math.max(1, bw - gw);
      if (l.mirror) ctx.fillRect(x, H / 2 - h, w, h * 2); else ctx.fillRect(x, H - h, w, h);
    }
  } };
}

// ---------- сцена ----------
let stage, ticks = new Map(), fxEls = {}, bgVideo = null;
function geom(l, el) { css(el, { left: l.x * 100 + '%', top: l.y * 100 + '%', width: l.w * 100 + '%', height: l.h * 100 + '%', transform: `rotate(${l.rot}deg)`, opacity: l.op, display: l.vis ? '' : 'none' }); }
function buildLayer(l) {
  const el = document.createElement('div'); el.className = 'lay'; el.dataset.id = l.id; geom(l, el);
  const r = R[l.type] ? R[l.type](l, el) : null;
  if (r && r.tick) ticks.set(l.id, r); else ticks.delete(l.id);
  return el;
}
function applyBg() {
  const b = scene.bg; stage.style.background = b.t === 'color' ? b.c1 : `linear-gradient(${b.ang}deg,${b.c1},${b.c2})`;
  const old = stage.querySelector('.bgmedia'); if (old) old.remove();
  if ((b.t === 'image' || b.t === 'video') && b.src) {
    const m = document.createElement(b.t === 'image' ? 'img' : 'video'); m.className = 'bgmedia'; m.src = b.src; css(m, { position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: b.fit, pointerEvents: 'none' });
    if (b.t === 'video') { m.autoplay = true; m.loop = true; m.muted = true; m.playsInline = true; }
    stage.prepend(m);
  }
}
function applyFx() {
  const f = scene.fx;
  fxEls.vig.style.background = f.vignette > 0 ? `radial-gradient(ellipse at center,rgba(0,0,0,0) 45%,rgba(0,0,0,${f.vignette}) 100%)` : 'none';
  fxEls.scan.style.background = f.scan > 0 ? `repeating-linear-gradient(0deg,rgba(0,0,0,${f.scan}) 0,rgba(0,0,0,${f.scan}) 1px,transparent 1px,transparent 3px)` : 'none';
  fxEls.grain.style.opacity = f.grain; fxEls.grain.style.display = f.grain > 0 ? '' : 'none';
  stage.style.filter = f.blur > 0 ? `blur(${f.blur}px)` : 'none';
}
function rebuild() {
  ticks.clear();
  [...stage.querySelectorAll('.lay')].forEach((e) => e.remove());
  for (const l of scene.layers) stage.insertBefore(buildLayer(l), fxEls.vig);
  applyBg(); applyFx();
}
function rebuildLayer(l) { const old = stage.querySelector(`.lay[data-id="${l.id}"]`); const el = buildLayer(l); if (old) old.replaceWith(el); else stage.insertBefore(el, fxEls.vig); }
function setU() { const h = stage.parentElement === document.body ? innerHeight : stage.clientHeight; stage.style.setProperty('--u', h / 100 + 'px'); }

function makeStage(parent) {
  stage = document.createElement('div'); stage.id = 'stage';
  fxEls.vig = document.createElement('div'); fxEls.scan = document.createElement('div'); fxEls.grain = document.createElement('div');
  for (const e of [fxEls.vig, fxEls.scan, fxEls.grain]) css(e, { position: 'absolute', inset: 0, pointerEvents: 'none' });
  css(fxEls.grain, { backgroundImage: 'url("data:image/svg+xml;utf8,<svg xmlns=%27http://www.w3.org/2000/svg%27 width=%27120%27 height=%27120%27><filter id=%27n%27><feTurbulence type=%27fractalNoise%27 baseFrequency=%270.9%27 numOctaves=%272%27/></filter><rect width=%27120%27 height=%27120%27 filter=%27url(%23n)%27/></svg>")', mixBlendMode: 'overlay' });
  stage.append(fxEls.vig, fxEls.scan, fxEls.grain); parent.append(stage);
}
let last = performance.now(), acc = 0;
function loop(now) {
  requestAnimationFrame(loop);
  const step = 1000 / FPS; acc += now - last; last = now; if (acc < step - 1) return;
  const dt = Math.min(0.1, acc / 1000); acc = 0; const t = now / 1000;
  for (const [, r] of ticks) { try { r.tick(dt, t); } catch (e) { } }
}

// ---------- редактор ----------
let sel = null, hist = [], hp = -1, snap = true, preview = false, saveT = 0, ui = {};
const byId = (id) => scene.layers.find((l) => l.id === id);
function emit() { clearTimeout(saveT); saveT = setTimeout(() => { if (window.GS) GS.send({ t: 'layout', v: JSON.stringify(scene) }); }, 250); }
function commit() { const s = JSON.stringify(scene); if (hist[hp] === s) return; hist = hist.slice(0, hp + 1); hist.push(s); if (hist.length > 80) hist.shift(); hp = hist.length - 1; emit(); }
function restore(s) { scene = JSON.parse(s); if (!byId(sel)) sel = null; rebuild(); drawAll(); emit(); }
function undo() { if (hp > 0) { hp--; restore(hist[hp]); } }
function redo() { if (hp < hist.length - 1) { hp++; restore(hist[hp]); } }

const pend = {};
function pickFile(kind) {
  return new Promise((res) => {
    if (window.GS && GS.isHost !== false && window.chrome && window.chrome.webview) { const req = uid(); pend[req] = res; GS.send({ t: 'pick', kind, req }); return; }
    const i = document.createElement('input'); i.type = 'file'; i.accept = kind === 'video' ? 'video/*' : 'image/*'; i.onchange = () => res(i.files[0] ? { name: URL.createObjectURL(i.files[0]) } : null); i.click();
  });
}
if (window.GS) GS.on('picked', (d) => { const r = pend[d.req]; if (r) { delete pend[d.req]; if (d.err) alert(d.err); r(d.name ? { name: d.name } : null); } });

function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function btn(text, fn, cls) { const b = el('button', cls || '', text); b.onclick = fn; return b; }

function field(obj, f, onChange) {
  const row = el('div', 'row'); row.append(el('label', '', f.label));
  const set = (v, final) => { obj[f.key] = v; onChange(final); };
  if (f.type === 'range') { const i = el('input'); i.type = 'range'; i.min = f.min; i.max = f.max; i.step = f.step || 0.01; i.value = obj[f.key]; const v = el('span', 'val', String(Math.round(obj[f.key] * 100) / 100)); i.oninput = () => { v.textContent = String(Math.round(i.value * 100) / 100); set(parseFloat(i.value), false); }; i.onchange = () => set(parseFloat(i.value), true); row.append(i, v); }
  else if (f.type === 'color') { const i = el('input'); i.type = 'color'; i.value = obj[f.key]; i.oninput = () => set(i.value, false); i.onchange = () => set(i.value, true); row.append(i); }
  else if (f.type === 'text') { const i = el(f.multi ? 'textarea' : 'input'); if (!f.multi) i.type = 'text'; i.value = obj[f.key]; if (f.multi) { i.rows = 3; css(i, { flex: 1, background: '#5a5e68', color: '#eef1f6', border: '1px solid #6a6e79', borderRadius: '8px', padding: '3px 6px' }); } i.oninput = () => set(i.value, false); i.onchange = () => set(i.value, true); row.append(i); }
  else if (f.type === 'select') { const s = el('select'); for (const [v, t] of f.opts) { const o = el('option', '', t); o.value = v; s.append(o); } s.value = obj[f.key]; s.onchange = () => set(s.value, true); row.append(s); }
  else if (f.type === 'check') { const i = el('input'); i.type = 'checkbox'; i.checked = !!obj[f.key]; i.onchange = () => set(i.checked, true); row.append(i); }
  else if (f.type === 'file') { const b = btn(obj[f.key] ? 'Заменить…' : 'Выбрать…', async () => { const r = await pickFile(f.kind); if (r) { obj[f.key] = r.name; onChange(true); drawProps(); } }, 'sec'); row.append(b); if (obj[f.key]) row.append(el('span', 'val', '✓')); }
  return row;
}
const FIELDS = {
  text: [{ key: 't', label: 'Текст', type: 'text', multi: true }, { key: 'font', label: 'Шрифт', type: 'select', opts: FONTS.map((f) => [f, f]) }, { key: 'size', label: 'Размер', type: 'range', min: 1, max: 40, step: 0.5 }, { key: 'color', label: 'Цвет', type: 'color' }, { key: 'glow', label: 'Свечение', type: 'range', min: 0, max: 2, step: 0.05 }, { key: 'weight', label: 'Жирность', type: 'select', opts: [[400, 'Обычный'], [700, 'Жирный']] }, { key: 'align', label: 'Выравнивание', type: 'select', opts: [['left', 'Слева'], ['center', 'По центру'], ['right', 'Справа']] }, { key: 'spacing', label: 'Расстояние', type: 'range', min: 0, max: 0.6, step: 0.01 }, { key: 'italic', label: 'Курсив', type: 'check' }],
  clock: [{ key: 'fmt', label: 'Формат', type: 'select', opts: [['24', '24 часа'], ['12', '12 часов']] }, { key: 'sec', label: 'Секунды', type: 'check' }, { key: 'date', label: 'Дата', type: 'check' }, { key: 'font', label: 'Шрифт', type: 'select', opts: FONTS.map((f) => [f, f]) }, { key: 'size', label: 'Размер', type: 'range', min: 3, max: 50, step: 0.5 }, { key: 'color', label: 'Цвет', type: 'color' }, { key: 'glow', label: 'Свечение', type: 'range', min: 0, max: 2, step: 0.05 }],
  image: [{ key: 'src', label: 'Файл', type: 'file', kind: 'image' }, { key: 'fit', label: 'Вписывание', type: 'select', opts: [['cover', 'Заполнить'], ['contain', 'Вписать'], ['fill', 'Растянуть']] }, { key: 'radius', label: 'Скругление', type: 'range', min: 0, max: 20, step: 0.5 }],
  video: [{ key: 'src', label: 'Файл', type: 'file', kind: 'video' }, { key: 'fit', label: 'Вписывание', type: 'select', opts: [['cover', 'Заполнить'], ['contain', 'Вписать'], ['fill', 'Растянуть']] }],
  shape: [{ key: 'kind', label: 'Форма', type: 'select', opts: [['rect', 'Прямоугольник'], ['circle', 'Круг']] }, { key: 'c1', label: 'Цвет 1', type: 'color' }, { key: 'c2', label: 'Цвет 2', type: 'color' }, { key: 'ang', label: 'Угол', type: 'range', min: 0, max: 360, step: 1 }, { key: 'radius', label: 'Скругление', type: 'range', min: 0, max: 5, step: 0.05 }, { key: 'bw', label: 'Рамка', type: 'range', min: 0, max: 12, step: 1 }, { key: 'bc', label: 'Цвет рамки', type: 'color' }, { key: 'blur', label: 'Размытие под', type: 'range', min: 0, max: 30, step: 1 }],
  particles: [{ key: 'kind', label: 'Что летит', type: 'select', opts: [['snow', 'Снег'], ['stars', 'Звёзды'], ['rain', 'Дождь'], ['bubbles', 'Пузыри'], ['fireflies', 'Светлячки'], ['sparks', 'Искры']] }, { key: 'count', label: 'Сколько', type: 'range', min: 5, max: 600, step: 5 }, { key: 'speed', label: 'Скорость', type: 'range', min: 0.1, max: 3, step: 0.05 }, { key: 'size', label: 'Размер', type: 'range', min: 0.3, max: 4, step: 0.05 }, { key: 'color', label: 'Цвет', type: 'color' }, { key: 'wind', label: 'Ветер', type: 'range', min: -1, max: 1, step: 0.05 }],
  eq: [{ key: 'bars', label: 'Полос', type: 'range', min: 8, max: 96, step: 1 }, { key: 'c1', label: 'Цвет снизу', type: 'color' }, { key: 'c2', label: 'Цвет сверху', type: 'color' }, { key: 'gap', label: 'Промежуток', type: 'range', min: 0, max: 0.8, step: 0.05 }, { key: 'mirror', label: 'Зеркально', type: 'check' }],
};
const BASE = [{ key: 'op', label: 'Прозрачность', type: 'range', min: 0, max: 1, step: 0.01 }, { key: 'rot', label: 'Поворот', type: 'range', min: -180, max: 180, step: 1 }];

function drawProps() {
  const p = ui.right; p.replaceChildren();
  const l = byId(sel);
  if (!l) {
    p.append(el('div', 'h', 'Фон сцены'));
    const b = scene.bg, ch = (fin) => { applyBg(); if (fin) commit(); };
    p.append(field(b, { key: 't', label: 'Тип', type: 'select', opts: [['color', 'Цвет'], ['gradient', 'Градиент'], ['image', 'Картинка'], ['video', 'Видео']] }, (fin) => { applyBg(); if (fin) { commit(); drawProps(); } }));
    p.append(field(b, { key: 'c1', label: 'Цвет 1', type: 'color' }, ch));
    if (b.t === 'gradient') { p.append(field(b, { key: 'c2', label: 'Цвет 2', type: 'color' }, ch)); p.append(field(b, { key: 'ang', label: 'Угол', type: 'range', min: 0, max: 360, step: 1 }, ch)); }
    if (b.t === 'image' || b.t === 'video') { p.append(field(b, { key: 'src', label: 'Файл', type: 'file', kind: b.t }, ch)); p.append(field(b, { key: 'fit', label: 'Вписывание', type: 'select', opts: [['cover', 'Заполнить'], ['contain', 'Вписать'], ['fill', 'Растянуть']] }, ch)); }
    p.append(el('div', 'h', 'Эффекты на всю сцену'));
    const fx = scene.fx, cf = (fin) => { applyFx(); if (fin) commit(); };
    p.append(field(fx, { key: 'vignette', label: 'Виньетка', type: 'range', min: 0, max: 0.9, step: 0.01 }, cf));
    p.append(field(fx, { key: 'scan', label: 'Строки', type: 'range', min: 0, max: 0.5, step: 0.01 }, cf));
    p.append(field(fx, { key: 'grain', label: 'Зерно', type: 'range', min: 0, max: 0.6, step: 0.01 }, cf));
    p.append(field(fx, { key: 'blur', label: 'Размытие', type: 'range', min: 0, max: 12, step: 0.5 }, cf));
    p.append(el('div', 'h', 'Готовые сцены'));
    p.append(el('div', 'note', 'Заменяют текущую сцену (её можно вернуть кнопкой «Отменить»).'));
    for (const name of Object.keys(PRESETS)) { const b2 = btn(name, () => { scene = PRESETS[name](); sel = null; rebuild(); drawAll(); commit(); }, 'sec'); b2.style.margin = '3px 4px 3px 0'; p.append(b2); }
    return;
  }
  p.append(el('div', 'h', 'Слой'));
  const nm = { key: 'name', label: 'Название', type: 'text' };
  p.append(field(l, nm, (fin) => { drawLayers(); if (fin) commit(); }));
  p.append(el('div', 'h', 'Свойства'));
  const apply = (fin) => { rebuildLayer(l); drawSel(); if (fin) commit(); };
  for (const f of FIELDS[l.type] || []) p.append(field(l, f, (fin) => { if (f.key === 'kind' || f.key === 'bars' || f.key === 'count') { apply(fin); if (fin) drawProps(); } else apply(fin); }));
  for (const f of BASE) p.append(field(l, f, (fin) => { const e = stage.querySelector(`.lay[data-id="${l.id}"]`); if (e) geom(l, e); drawSel(); if (fin) commit(); }));
  const pos = el('div', 'row'); pos.append(el('label', '', 'Положение'));
  const mkn = (k) => { const i = el('input'); i.type = 'number'; i.step = 1; i.value = Math.round(l[k] * 100); i.onchange = () => { l[k] = clamp(parseFloat(i.value) / 100, -2, 3); const e = stage.querySelector(`.lay[data-id="${l.id}"]`); if (e) geom(l, e); drawSel(); commit(); }; i.title = k; return i; };
  pos.append(mkn('x'), mkn('y'), mkn('w'), mkn('h')); p.append(pos); p.append(el('div', 'note', 'слева направо: X, Y, ширина, высота — в процентах экрана'));
  const al = el('div', 'row'); al.style.flexWrap = 'wrap';
  for (const [t, fn] of [['По центру', () => { l.x = (1 - l.w) / 2; l.y = (1 - l.h) / 2; }], ['На весь экран', () => { l.x = 0; l.y = 0; l.w = 1; l.h = 1; l.rot = 0; }], ['Слева', () => { l.x = 0; }], ['Справа', () => { l.x = 1 - l.w; }], ['Сверху', () => { l.y = 0; }], ['Снизу', () => { l.y = 1 - l.h; }]]) al.append(btn(t, () => { fn(); const e = stage.querySelector(`.lay[data-id="${l.id}"]`); if (e) geom(l, e); drawSel(); drawProps(); commit(); }, 'sec'));
  p.append(al);
}

function drawLayers() {
  const p = ui.layers; p.replaceChildren();
  for (const l of [...scene.layers].reverse()) {
    const it = el('div', 'item' + (l.id === sel ? ' sel' : '')); it.append(el('span', 'n', l.name));
    const eye = btn(l.vis ? '👁' : '–', (e) => { e.stopPropagation(); l.vis = !l.vis; const e2 = stage.querySelector(`.lay[data-id="${l.id}"]`); if (e2) geom(l, e2); drawLayers(); commit(); }, 'sec');
    const lock = btn(l.lock ? '🔒' : '🔓', (e) => { e.stopPropagation(); l.lock = !l.lock; drawLayers(); commit(); }, 'sec');
    const up = btn('▲', (e) => { e.stopPropagation(); move(l, 1); }, 'sec'), dn = btn('▼', (e) => { e.stopPropagation(); move(l, -1); }, 'sec');
    it.append(eye, lock, up, dn); it.onclick = () => select(l.id); p.append(it);
  }
  if (!scene.layers.length) p.append(el('div', 'note', 'Слоёв пока нет — добавьте выше.'));
}
function move(l, d) { const i = scene.layers.indexOf(l), j = i + d; if (j < 0 || j >= scene.layers.length) return; scene.layers.splice(i, 1); scene.layers.splice(j, 0, l); rebuild(); drawAll(); commit(); }
function select(id) { sel = id; drawLayers(); drawProps(); drawSel(); }
function drawAll() { drawLayers(); drawProps(); drawSel(); }
let addN = 0;
function addLayer(type) { const l = mk(type); l.x = 0.28 + (addN % 5) * 0.03; l.y = 0.28 + (addN++ % 5) * 0.04; if (type === 'particles') Object.assign(l, { x: 0, y: 0, w: 1, h: 1 }); if (type === 'clock') Object.assign(l, { x: 0.25, y: 0.35, w: 0.5, h: 0.3 }); scene.layers.push(l); stage.insertBefore(buildLayer(l), fxEls.vig); select(l.id); commit(); }
function removeSel() { const l = byId(sel); if (!l) return; scene.layers = scene.layers.filter((x) => x !== l); sel = null; rebuild(); drawAll(); commit(); }
function dupSel() { const l = byId(sel); if (!l) return; const c = clone(l); c.id = uid(); c.name += ' (копия)'; c.x += 0.03; c.y += 0.03; scene.layers.push(c); rebuild(); select(c.id); commit(); }

// рамка выделения и перетаскивание
function drawSel() {
  ui.hand.replaceChildren(); const l = byId(sel);
  if (!l || preview || !l.vis) return;
  const W = ui.wrap.clientWidth, H = ui.wrap.clientHeight;
  const box = el('div'); box.id = 'sel'; css(box, { left: l.x * W + 'px', top: l.y * H + 'px', width: l.w * W + 'px', height: l.h * H + 'px', transform: `rotate(${l.rot}deg)` });
  const hs = [[0, 0, 'nwse'], [0.5, 0, 'ns'], [1, 0, 'nesw'], [1, 0.5, 'ew'], [1, 1, 'nwse'], [0.5, 1, 'ns'], [0, 1, 'nesw'], [0, 0.5, 'ew']];
  for (const [fx, fy, cur] of hs) { const h = el('div', 'hd'); css(h, { left: fx * 100 + '%', top: fy * 100 + '%', cursor: cur + '-resize' }); h.dataset.h = fx + ',' + fy; box.append(h); }
  const rot = el('div', 'hd'); css(rot, { left: '50%', top: '-24px', borderRadius: '50%', cursor: 'grab', background: '#8db8ff' }); rot.dataset.h = 'rot'; box.append(rot);
  ui.hand.append(box);
}
function hit(px, py) {
  const W = ui.wrap.clientWidth, H = ui.wrap.clientHeight;
  for (let i = scene.layers.length - 1; i >= 0; i--) {
    const l = scene.layers[i]; if (!l.vis || l.lock) continue;
    const cx = (l.x + l.w / 2) * W, cy = (l.y + l.h / 2) * H, a = -l.rot * Math.PI / 180;
    const dx = px - cx, dy = py - cy, lx = dx * Math.cos(a) - dy * Math.sin(a), ly = dx * Math.sin(a) + dy * Math.cos(a);
    if (Math.abs(lx) <= l.w * W / 2 && Math.abs(ly) <= l.h * H / 2) return l;
  }
  return null;
}
function guides(l) {
  const gv = ui.gv, gh = ui.gh; gv.style.display = gh.style.display = 'none'; if (!snap) return;
  const T = 0.008; const xs = [0, 0.5, 1], ys = [0, 0.5, 1];
  for (const o of scene.layers) if (o !== l && o.vis) { xs.push(o.x, o.x + o.w / 2, o.x + o.w); ys.push(o.y, o.y + o.h / 2, o.y + o.h); }
  const cand = (pts, v) => { let best = null; for (const p of pts) { const d = p - v; if (Math.abs(d) < T && (best === null || Math.abs(d) < Math.abs(best))) best = d; } return best; };
  const parts = [[l.x, 'x', 0], [l.x + l.w / 2, 'x', l.w / 2], [l.x + l.w, 'x', l.w]];
  let bx = null, gx = 0; for (const [v, , off] of parts) { const d = cand(xs, v); if (d !== null && (bx === null || Math.abs(d) < Math.abs(bx))) { bx = d; gx = v + d; } }
  if (bx !== null) { l.x += bx; gv.style.left = gx * 100 + '%'; gv.style.display = 'block'; }
  const py = [[l.y], [l.y + l.h / 2], [l.y + l.h]]; let by = null, gy = 0; for (const [v] of py) { const d = cand(ys, v); if (d !== null && (by === null || Math.abs(d) < Math.abs(by))) { by = d; gy = v + d; } }
  if (by !== null) { l.y += by; gh.style.top = gy * 100 + '%'; gh.style.display = 'block'; }
}
function pointer(e) { const r = ui.wrap.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
function startDrag(e) {
  if (e.button !== 0) return; const [px, py] = pointer(e); const W = ui.wrap.clientWidth, H = ui.wrap.clientHeight;
  const hd = e.target.closest && e.target.closest('.hd'); let l = byId(sel); let mode = null, info = {};
  if (hd && l) {
    if (hd.dataset.h === 'rot') mode = 'rot';
    else { mode = 'size'; const [fx, fy] = hd.dataset.h.split(',').map(Number); info = { sx: fx === 0 ? -1 : fx === 1 ? 1 : 0, sy: fy === 0 ? -1 : fy === 1 ? 1 : 0 }; }
  } else { const h = hit(px, py); if (!h) { select(null); return; } if (h.id !== sel) select(h.id); l = h; mode = 'move'; }
  const start = { l: clone(l), px, py, W, H }; ui.wrap.setPointerCapture(e.pointerId);
  const mv = (ev) => {
    const [qx, qy] = pointer(ev); const dx = qx - start.px, dy = qy - start.py, s = start.l;
    if (mode === 'move') { l.x = s.x + dx / W; l.y = s.y + dy / H; guides(l); }
    else if (mode === 'rot') { const cx = (s.x + s.w / 2) * W, cy = (s.y + s.h / 2) * H; let a = Math.atan2(qy - cy, qx - cx) * 180 / Math.PI + 90; if (ev.shiftKey) a = Math.round(a / 15) * 15; l.rot = Math.round(a * 10) / 10; if (l.rot > 180) l.rot -= 360; }
    else {
      const a = s.rot * Math.PI / 180, c = Math.cos(a), si = Math.sin(a), lx = dx * c + dy * si, ly = -dx * si + dy * c;
      let nw = s.w * W + info.sx * lx, nh = s.h * H + info.sy * ly;
      if (ev.shiftKey && info.sx && info.sy) { const k = Math.max(nw / (s.w * W), nh / (s.h * H)); nw = s.w * W * k; nh = s.h * H * k; }
      nw = Math.max(12, nw); nh = Math.max(12, nh);
      const dw = nw - s.w * W, dh = nh - s.h * H, ox = info.sx * dw / 2, oy = info.sy * dh / 2;
      const ccx = (s.x + s.w / 2) * W + ox * c - oy * si, ccy = (s.y + s.h / 2) * H + ox * si + oy * c;
      l.w = nw / W; l.h = nh / H; l.x = (ccx - nw / 2) / W; l.y = (ccy - nh / 2) / H;
    }
    const el2 = stage.querySelector(`.lay[data-id="${l.id}"]`); if (el2) geom(l, el2); drawSel();
  };
  const up = () => { ui.wrap.removeEventListener('pointermove', mv); ui.wrap.removeEventListener('pointerup', up); ui.gv.style.display = ui.gh.style.display = 'none'; if (JSON.stringify(start.l) !== JSON.stringify(l)) { drawProps(); commit(); } };
  ui.wrap.addEventListener('pointermove', mv); ui.wrap.addEventListener('pointerup', up);
}
function fit() {
  const c = ui.center, cw = c.clientWidth - 40, ch = c.clientHeight - 40; let w = cw, h = w * 9 / 16; if (h > ch) { h = ch; w = h * 16 / 9; }
  css(ui.wrap, { width: w + 'px', height: h + 'px', left: (c.clientWidth - w) / 2 + 'px', top: (c.clientHeight - h) / 2 + 'px' });
  css(stage, { left: 0, top: 0, width: '100%', height: '100%' }); setU(); drawSel();
}
function buildEditor() {
  document.body.classList.add('edit');
  const app = document.getElementById('app'); app.replaceChildren();
  const top = el('div'); top.id = 'top'; top.append(el('b', '', 'Студия обоев'));
  const bU = btn('↶ Отменить', undo, 'sec'), bR = btn('↷ Вернуть', redo, 'sec');
  const bS = btn('Прилипание: вкл', () => { snap = !snap; bS.textContent = 'Прилипание: ' + (snap ? 'вкл' : 'выкл'); bS.className = snap ? 'on' : 'sec'; }, 'on');
  const bP = btn('Просмотр без рамок', () => { preview = !preview; bP.className = preview ? 'on' : 'sec'; drawSel(); }, 'sec');
  top.append(bU, bR, bS, bP, el('span', 'note', 'Delete — удалить · Ctrl+D — копия · стрелки — сдвиг · Shift — пропорции/шаг поворота'));
  const left = el('div'); left.id = 'left';
  left.append(el('div', 'h', 'Добавить слой'));
  const add = el('div', 'add'); for (const [t, n] of [['text', 'Текст'], ['clock', 'Часы'], ['image', 'Картинка'], ['video', 'Видео'], ['shape', 'Фигура'], ['particles', 'Частицы'], ['eq', 'Эквалайзер']]) add.append(btn('+ ' + n, () => addLayer(t), 'sec'));
  left.append(add); left.append(el('div', 'h', 'Слои (сверху — выше)')); ui.layers = el('div'); left.append(ui.layers);
  const dd = el('div', 'row'); dd.style.marginTop = '8px'; dd.append(btn('Копия', dupSel, 'sec'), btn('Удалить', removeSel, 'danger')); left.append(dd);
  ui.center = el('div'); ui.center.id = 'center'; ui.wrap = el('div'); ui.wrap.id = 'wrap'; ui.center.append(ui.wrap);
  makeStage(ui.wrap);
  ui.hand = el('div'); css(ui.hand, { position: 'absolute', inset: 0, pointerEvents: 'none' }); ui.hand.id = 'hand';
  ui.gv = el('div'); ui.gv.id = 'guideV'; ui.gh = el('div'); ui.gh.id = 'guideH'; ui.wrap.append(ui.gv, ui.gh, ui.hand);
  const hd = new MutationObserver(() => {}); void hd;
  ui.right = el('div'); ui.right.id = 'right';
  app.append(top, left, ui.center, ui.right);
  ui.wrap.addEventListener('pointerdown', startDrag);
  addEventListener('resize', fit);
  addEventListener('keydown', (e) => {
    const tag = (document.activeElement && document.activeElement.tagName) || '';
    if (/INPUT|TEXTAREA|SELECT/.test(tag)) return;
    const l = byId(sel);
    if (e.key === 'Delete' || e.key === 'Backspace') { removeSel(); e.preventDefault(); }
    else if (e.ctrlKey && (e.key === 'z' || e.key === 'Z')) { undo(); e.preventDefault(); }
    else if (e.ctrlKey && (e.key === 'y' || e.key === 'Y')) { redo(); e.preventDefault(); }
    else if (e.ctrlKey && (e.key === 'd' || e.key === 'D')) { dupSel(); e.preventDefault(); }
    else if (l && e.key.startsWith('Arrow')) { const st = (e.shiftKey ? 0.02 : 0.004); if (e.key === 'ArrowLeft') l.x -= st; if (e.key === 'ArrowRight') l.x += st; if (e.key === 'ArrowUp') l.y -= st; if (e.key === 'ArrowDown') l.y += st; const e2 = stage.querySelector(`.lay[data-id="${l.id}"]`); if (e2) geom(l, e2); drawSel(); clearTimeout(buildEditor.t); buildEditor.t = setTimeout(commit, 300); e.preventDefault(); }
  });
  rebuild(); fit(); drawAll(); hist = [JSON.stringify(scene)]; hp = 0;
  new ResizeObserver(fit).observe(ui.center);
}

function boot() {
  if (EDIT) { buildEditor(); }
  else {
    const app = document.getElementById('app'); makeStage(document.body); css(stage, { inset: 0, width: '100vw', height: '100vh' }); setU(); addEventListener('resize', setU); rebuild(); app.remove();
  }
  requestAnimationFrame(loop);
}
boot();
window.__studio = { get scene() { return scene; }, addLayer, select, undo, redo };
})();
