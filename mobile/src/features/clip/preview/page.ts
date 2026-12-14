// Page de l'aperçu 9:16 du studio, chargée dans une WebView : une <video> cachée (proxy.mp4) redessinée à chaque image
// sur un <canvas>, comme l'aperçu du site. Hermes compile le JS de l'app en bytecode, `Function.toString` ne rend donc
// pas le source de shared : le calcul du plan d'image (`screenFrame` de core/apps/clip/editor/clip-compose.ts, `planFrame` de
// core/apps/clip/editor/clip-frame-plan.ts) et les plages coupées par le dérush (`activeSpans`, `skipTarget` de core/apps/clip/editor/clip-derush.ts) sont
// réécrits ici à la main, et page.test.ts et page-plan.test.ts les comparent sur des cas fixes. Pendant la lecture d'un
// moment, les plages coupées sont sautées. Aucun script distant (CSP), aucune requête hors des médias.
// Messages reçus par `window.__cm` : {type:'load', src} | {type:'state', clip, mode, plan, muted, t?} |
// {type:'play'|'pause'} | {type:'seek', t} ; `plan` : plan de cadrage rendu, déjà reconnu valable par l'app, ou null
// (image calculée d'après les réglages du clip). Envoyés : {t, duration, playing, ready, error, fps?, image?}, 10 par
// seconde au plus.

const SCRIPT = `
(() => {
  'use strict';
  const CLIP_W = 360, CLIP_H = 640, SOURCE_LONG = 640;
  const OUT_W = 1080, OUT_H = 1920, EFFECT_S = 0.3, SLIDE_FRAC = 0.15, BORDER_PX = 6;
  const BG_BLUR = { blur: 10, brightness: 0.93 }, SCREEN_BLUR = { blur: 12, brightness: 0.8 }, NO_BLUR = { blur: 0, brightness: 1 };
  const REPORT_MS = 100, FPS_MS = 1000, MAX_STEP_MS = 1000;
  const MIN_CUT = 0.02, SKIP_EPS = 0.02;
  const cv = document.getElementById('c'), ctx = cv.getContext('2d'), v = document.getElementById('v');
  let clip = null, plan = null, mode = 'clip', loopTo = null, error = null, src = null, resume = null, image = null, spans = [];
  let dirty = true, frames = 0, playMs = 0, fps = null, prev = null, lastReport = -Infinity, lastText = '';

  function clamp(x, lo, hi) { return Math.min(Math.max(x, lo), hi); }
  function cropFrac(ratio) { return Math.min(1, (9 / 16) / ratio); }
  function centerX(c) {
    if (c.layout === 'fixed') return c.crop_x == null ? 0.5 : c.crop_x;
    if (c.layout === 'track' && c.target) return c.target.x;
    return c.layout === 'left' ? 0.3 : c.layout === 'right' ? 0.7 : 0.5;
  }
  function trackAt(points, t) {
    if (!points.length) return null;
    if (t <= points[0][0]) return points[0];
    for (let i = 1; i < points.length; i++) {
      const b = points[i];
      if (t < b[0]) {
        const a = points[i - 1];
        const k = b[0] > a[0] ? (t - a[0]) / (b[0] - a[0]) : 0;
        return a.map((x, j) => j === 0 ? t : x + ((b[j] == null ? x : b[j]) - x) * k);
      }
    }
    return points[points.length - 1];
  }
  function trackPoints(l) { return l.track && l.track.points ? l.track.points : []; }
  function followScale(l, t) {
    const pts = trackPoints(l);
    if (!l.follow_size || !pts.length || pts[0].length < 5) return 1;
    const now = trackAt(pts, t), ref = trackAt(pts, l.track.t);
    if (!now || !ref || !(ref[3] > 0) || !(ref[4] > 0)) return 1;
    return clamp(Math.sqrt((now[3] * now[4]) / (ref[3] * ref[4])), 0.25, 4);
  }
  function takenPx(l, t, sw, sh) {
    let cw = l.src.w * sw, ch = l.src.h * sh;
    const a = (l.dst.w * OUT_W) / (l.dst.h * OUT_H);
    if (cw / ch > a) cw = ch * a; else ch = cw / a;
    const k = followScale(l, t) / clamp(l.zoom || 1, 0.5, 4);
    let aw = cw * k, ah = ch * k;
    if (aw > sw) { ah *= sw / aw; aw = sw; }
    if (ah > sh) { aw *= sh / ah; ah = sh; }
    const pts = trackPoints(l), p = pts.length ? trackAt(pts, t) : null;
    const cx = p ? p[1] * sw : (l.src.x + l.src.w / 2) * sw;
    const cy = p ? p[2] * sh : (l.src.y + l.src.h / 2) * sh;
    return [clamp(cx - aw / 2, 0, sw - aw), clamp(cy - ah / 2, 0, sh - ah), aw, ah];
  }
  function windowOf(l, dur) {
    const a = l.start == null ? 0 : clamp(l.start, 0, dur);
    const b = l.end == null ? dur : clamp(l.end, 0, dur);
    return b > a ? [a, b] : [0, dur];
  }
  function effectAt(l, rel, dur) {
    const w = windowOf(l, dur), a = w[0], b = w[1], e = EFFECT_S;
    if (rel < a || rel > b) return null;
    let alpha = 1, scale = 1, dy = 0;
    if (l.enter === 'fade') alpha *= clamp((rel - a) / e, 0, 1);
    if (l.exit === 'fade') alpha *= clamp((b - rel) / e, 0, 1);
    if (l.enter === 'pop') {
      const u = rel - a;
      scale *= u < e * 0.65 ? 0.6 + 0.48 * u / (e * 0.65) : u < e ? 1.08 - 0.08 * (u - e * 0.65) / (e * 0.35) : 1;
    }
    if (l.exit === 'pop' && rel > b - 0.2) scale *= Math.max(0.6, 1 - 0.4 * (rel - (b - 0.2)) / 0.2);
    if (l.enter === 'slide') dy += SLIDE_FRAC * (1 - clamp((rel - a) / e, 0, 1));
    if (l.exit === 'slide') dy += SLIDE_FRAC * clamp((rel - (b - e)) / e, 0, 1);
    return { alpha: alpha, scale: scale, dy: dy };
  }
  function roundRadius(w, h) { return Math.max(2, Math.min(w, h) * 0.08); }
  function look(base, extra) {
    const o = {};
    for (const k in base) o[k] = base[k];
    for (const j in extra) o[j] = extra[j];
    return o;
  }
  function compositionFrame(comp, abs, clipStart, dur, vw, vh, W, H) {
    const bg = comp.background || { type: 'blur', color: '#000000' };
    let background;
    if (bg.type === 'color') background = { kind: 'color', color: bg.color || '#000' };
    else {
      const k = Math.max(W / vw, H / vh);
      background = look({ kind: 'video', src: [0, 0, vw, vh], dst: [(W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k] },
        bg.type === 'blur' ? BG_BLUR : NO_BLUR);
    }
    const rel = abs - clipStart, layers = [];
    for (let i = 0; i < comp.layers.length; i++) {
      const l = comp.layers[i], fx = effectAt(l, rel, dur);
      if (!fx || fx.alpha <= 0) continue;
      let dw = l.dst.w * W, dh = l.dst.h * H, dx = l.dst.x * W, dy = l.dst.y * H;
      if (fx.scale !== 1) { const cx = dx + dw / 2, cy = dy + dh / 2; dw *= fx.scale; dh *= fx.scale; dx = cx - dw / 2; dy = cy - dh / 2; }
      dy += fx.dy * H;
      layers.push({
        id: l.id, src: takenPx(l, abs, vw, vh), dst: [dx, dy, dw, dh], alpha: fx.alpha, scale: fx.scale, dy: fx.dy * H,
        shape: l.shape, path: l.shape === 'free' && l.path && l.path.length >= 3 ? l.path : null,
        radius: l.shape === 'round' ? roundRadius(dw, dh) : 0,
        border: l.border ? (l.border_color || '#fff') : null, borderWidth: l.border ? BORDER_PX * W / OUT_W : 0
      });
    }
    return { background: background, video: null, layers: layers };
  }
  function screenFrame(c, abs, vw, vh, W, H) {
    if (c.layout === 'compose' && c.composition) return compositionFrame(c.composition, abs, c.start, c.end - c.start, vw, vh, W, H);
    const ratio = vw / vh;
    if (c.layout === 'blur' || ratio < 0.75) {
      const h = W / ratio;
      return {
        background: look({ kind: 'video', src: [0, 0, vw, vh], dst: [-H * 0.4, 0, H * ratio, H] }, SCREEN_BLUR),
        video: { src: [0, 0, vw, vh], dst: [0, (H - h) / 2, W, h] },
        layers: []
      };
    }
    const frac = cropFrac(ratio), x = clamp(centerX(c), frac / 2, 1 - frac / 2) - frac / 2;
    return { background: null, video: { src: [x * vw, 0, frac * vw, vh], dst: [0, 0, W, H] }, layers: [] };
  }

  function shotAt(shots, rel) {
    if (!shots.length) return null;
    let x = shots[0][1];
    for (let i = 1; i < shots.length && rel >= shots[i][0]; i++) x = shots[i][1];
    return x;
  }
  function roundHalfEven(x) {
    const f = Math.floor(x), d = x - f;
    return d > 0.5 ? f + 1 : d < 0.5 ? f : f % 2 === 0 ? f : f + 1;
  }
  function planCropBox(p, abs) {
    const x = p.kind === 'crop' ? shotAt(p.shots || [], abs - p.settings.start) : null;
    const size = p.source || { w: 0, h: 0 }, w = size.w, h = size.h;
    if (x == null || !(w > 0 && h > 0)) return null;
    const ratio = OUT_W / OUT_H;
    const cw = Math.min(w, roundHalfEven(h * ratio / 2) * 2);
    const ch = cw < w ? h : roundHalfEven(w / ratio / 2) * 2;
    const px = Math.trunc(Math.min(Math.max(x * w - cw / 2, 0), w - cw));
    const py = Math.max(0, Math.floor((h - ch) / 2));
    return { x: px / w, y: py / h, w: cw / w, h: ch / h };
  }
  function renderedComposition(p) {
    const comp = p.settings.composition;
    if (!comp || !p.fixed_size) return comp;
    return look(comp, { layers: comp.layers.map(l => look(l, { follow_size: false })) });
  }
  function planFrame(c, p, abs, vw, vh, W, H) {
    const s = p.settings, comp = p.kind === 'compose' ? renderedComposition(p) : null;
    if (comp) return compositionFrame(comp, abs, s.start, s.end - s.start, vw, vh, W, H);
    if (p.kind === 'whole') return screenFrame(look(c, { layout: 'blur' }), abs, vw, vh, W, H);
    const b = planCropBox(p, abs);
    if (!b) return screenFrame(c, abs, vw, vh, W, H);
    return { background: null, video: { src: [b.x * vw, b.y * vh, b.w * vw, b.h * vh], dst: [0, 0, W, H] }, layers: [] };
  }
  function frameAt(c, p, abs, vw, vh, W, H) { return p ? planFrame(c, p, abs, vw, vh, W, H) : screenFrame(c, abs, vw, vh, W, H); }

  function cutSpans(c) {
    if (!c || !c.derush || c.derush.rhythm === 'none' || !Array.isArray(c.cuts)) return [];
    const list = [];
    for (let i = 0; i < c.cuts.length; i++) {
      const x = c.cuts[i];
      if (!x || !x.active) continue;
      const a = Math.max(x.start, c.start), b = Math.min(x.end, c.end);
      if (b - a >= MIN_CUT) list.push([a, b]);
    }
    list.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
    const out = [];
    for (let i = 0; i < list.length; i++) {
      const last = out[out.length - 1];
      if (last && list[i][0] <= last[1]) last[1] = Math.max(last[1], list[i][1]);
      else out.push([list[i][0], list[i][1]]);
    }
    return out;
  }
  function skipTo(t) {
    for (let i = 0; i < spans.length; i++) if (t >= spans[i][0] && t < spans[i][1] - SKIP_EPS) return spans[i][1];
    return null;
  }

  function filterOf(b) {
    const parts = [];
    if (b.blur > 0) parts.push('blur(' + b.blur + 'px)');
    if (b.brightness !== 1) parts.push('brightness(' + b.brightness + ')');
    return parts.length ? parts.join(' ') : 'none';
  }
  function image9(s, d) { ctx.drawImage(v, s[0], s[1], s[2], s[3], d[0], d[1], d[2], d[3]); }
  function roundRect(x, y, w, h, r) {
    if (ctx.roundRect) { ctx.roundRect(x, y, w, h, r); return; }
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }
  function shapePath(shape, path, r, radius) {
    const x = r[0], y = r[1], w = r[2], h = r[3];
    ctx.beginPath();
    if (shape === 'free' && path) {
      for (let i = 0; i < path.length; i++) {
        if (i) ctx.lineTo(x + path[i][0] * w, y + path[i][1] * h); else ctx.moveTo(x + path[i][0] * w, y + path[i][1] * h);
      }
      ctx.closePath();
    } else if (shape === 'circle' || shape === 'free') ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2);
    else if (shape === 'round') roundRect(x, y, w, h, radius);
    else ctx.rect(x, y, w, h);
  }
  function drawBorder(l) {
    ctx.save();
    ctx.globalAlpha = l.alpha;
    ctx.lineWidth = l.borderWidth;
    ctx.strokeStyle = l.border;
    if (l.shape === 'free') shapePath(l.shape, l.path, l.dst, l.radius);
    else {
      const bw = l.borderWidth, r = [l.dst[0] + bw / 2, l.dst[1] + bw / 2, l.dst[2] - bw, l.dst[3] - bw];
      shapePath(l.shape, null, r, l.shape === 'round' ? roundRadius(r[2], r[3]) : 0);
    }
    ctx.stroke();
    ctx.restore();
  }
  function drawFrame(f) {
    const b = f.background;
    if (b && b.kind === 'color') { ctx.fillStyle = b.color; ctx.fillRect(0, 0, cv.width, cv.height); }
    else if (b) { ctx.filter = filterOf(b); image9(b.src, b.dst); ctx.filter = 'none'; }
    if (f.video) image9(f.video.src, f.video.dst);
    for (let i = 0; i < f.layers.length; i++) {
      const l = f.layers[i];
      ctx.save();
      ctx.globalAlpha = l.alpha;
      shapePath(l.shape, l.path, l.dst, l.radius);
      ctx.clip();
      image9(l.src, l.dst);
      ctx.restore();
      if (l.border) drawBorder(l);
    }
  }
  function drawSource(vw, vh) {
    const W = cv.width, H = cv.height, k = Math.min(W / vw, H / vh), w = vw * k, h = vh * k, x = (W - w) / 2, y = (H - h) / 2;
    image9([0, 0, vw, vh], [x, y, w, h]);
    return { x: x / W, y: y / H, w: w / W, h: h / H };
  }
  function draw() {
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, cv.width, cv.height);
    if (mode === 'source') { image = drawSource(v.videoWidth, v.videoHeight); return; }
    image = null;
    if (clip) drawFrame(frameAt(clip, plan, v.currentTime, v.videoWidth, v.videoHeight, cv.width, cv.height));
  }

  function resize() {
    let w = CLIP_W, h = CLIP_H;
    if (mode === 'source') {
      const iw = window.innerWidth || CLIP_W, ih = window.innerHeight || CLIP_H, s = SOURCE_LONG / Math.max(iw, ih);
      w = Math.round(iw * s); h = Math.round(ih * s);
    }
    if (cv.width !== w) cv.width = w;
    if (cv.height !== h) cv.height = h;
    dirty = true;
  }
  function report(now, playing) {
    const m = { t: v.currentTime || 0, duration: isFinite(v.duration) ? v.duration : 0, playing: playing, ready: v.readyState >= 2, error: error };
    if (mode === 'source' && image) m.image = image;
    if (fps != null) m.fps = fps;
    const text = JSON.stringify(m);
    if (text === lastText || !window.ReactNativeWebView) return;
    fps = null; lastText = text; lastReport = now;
    window.ReactNativeWebView.postMessage(text);
  }
  function tick() {
    const now = performance.now(), step = prev == null ? 0 : Math.min(now - prev, MAX_STEP_MS);
    prev = now;
    let playing = !v.paused && !v.ended;
    const skip = playing && loopTo != null ? skipTo(v.currentTime) : null;
    if (skip != null) { v.currentTime = skip; dirty = true; }
    if (loopTo != null && v.currentTime >= loopTo) { v.pause(); loopTo = null; playing = false; }
    if (v.readyState >= 2 && v.videoWidth > 0 && (dirty || playing)) {
      draw();
      dirty = false;
      if (playing) frames++;
    }
    if (playing) playMs += step;
    if (playMs >= FPS_MS) { fps = Math.round(frames * 1000 / playMs); frames = 0; playMs = 0; }
    if (now - lastReport >= REPORT_MS) report(now, playing);
    requestAnimationFrame(tick);
  }

  function seek(t) {
    if (typeof t !== 'number' || !isFinite(t)) return;
    v.currentTime = Math.max(0, isFinite(v.duration) ? Math.min(t, v.duration) : t);
    dirty = true;
  }
  function start() {
    const p = v.play();
    if (p && p.catch) p.catch(() => {});
  }
  function play() {
    if (clip) {
      if (v.currentTime < clip.start - 0.05 || v.currentTime >= clip.end - 0.1) v.currentTime = clip.start;
      loopTo = clip.end;
    }
    start();
  }
  function load(next) {
    if (typeof next !== 'string' || !next) return;
    if (src && v.readyState >= 1) resume = { t: v.currentTime, play: !v.paused && !v.ended };
    src = next;
    error = null;
    v.src = next;
    v.load();
  }

  v.addEventListener('loadedmetadata', () => {
    if (resume) { v.currentTime = resume.t; if (resume.play) start(); resume = null; }
    else if (clip && v.currentTime < 0.01) v.currentTime = clip.start;
    dirty = true;
  });
  v.addEventListener('loadeddata', () => { dirty = true; });
  v.addEventListener('seeked', () => { dirty = true; });
  v.addEventListener('error', () => { error = 'media' + (v.error && v.error.code ? ':' + v.error.code : ''); });
  window.addEventListener('resize', resize);

  window.__frame = frameAt;
  window.__spans = cutSpans;
  window.__cm = m => {
    if (!m || typeof m !== 'object') return;
    if (m.type === 'load') load(m.src);
    else if (m.type === 'state') {
      clip = m.clip && typeof m.clip === 'object' ? m.clip : null;
      plan = clip && m.plan && typeof m.plan === 'object' && m.plan.settings ? m.plan : null;
      v.muted = m.muted === true;
      spans = cutSpans(clip);
      if ((m.mode === 'clip' || m.mode === 'source') && m.mode !== mode) { mode = m.mode; resize(); }
      if (typeof m.t === 'number') seek(m.t);
      dirty = true;
    } else if (m.type === 'play') play();
    else if (m.type === 'pause') { loopTo = null; v.pause(); }
    else if (m.type === 'seek') seek(m.t);
  };

  resize();
  requestAnimationFrame(tick);
})();
`

export const PREVIEW_HTML: string = `<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src 'self'">
<style>html,body{margin:0;height:100%;background:#000;overflow:hidden}canvas{display:block;width:100%;height:100%}video{position:absolute;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none}</style>
</head><body>
<video id="v" playsinline webkit-playsinline preload="auto"></video>
<canvas id="c" width="360" height="640"></canvas>
<script>${SCRIPT}</script>
</body></html>`
