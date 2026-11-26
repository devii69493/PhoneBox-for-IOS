import { W } from "../registry.js";
import { h, api, D, emit, streaming, t, pages, curPage, idle } from "../main.js";
const PALETTES = {
  classic: [[0, "#16a34a"], [0.55, "#84cc16"], [0.72, "#facc15"], [0.88, "#f97316"], [1, "#ef4444"]],
  fire: [[0, "#7f1d1d"], [0.4, "#dc2626"], [0.7, "#f97316"], [1, "#fde047"]],
  ice: [[0, "#1e3a8a"], [0.45, "#2563eb"], [0.75, "#22d3ee"], [1, "#f0f9ff"]]
};
const FALL = { slow: 55, normal: 110, fast: 200 };
const PEAK_HOLD = 450;
const PEAK_GRAVITY = 260;
function frame(d) {
  if (!d || !Array.isArray(d.b)) return;
  D.spectrum = d.b;
  D.spectrumAt = Date.now();
  emit("spectrum");
}
window.addEventListener("phonebox-spectrum", (e) => frame(e.detail));
const mountedBars = /* @__PURE__ */ new Set();
const shows = (m) => !idle() && !document.body.classList.contains("night") && m.box.isConnected && pages[curPage] === m.page && !m.box.closest(".stack-item:not(.active)");
const onScreen = () => [...mountedBars].some(shows);
async function keepAlive() {
  let fast = false;
  for (const m of mountedBars) if (!m.box.isConnected) mountedBars.delete(m);
  if (onScreen()) {
    const stream = streaming();
    fast = !stream;
    if (!stream || Date.now() - (D.spectrumWantAt || 0) >= 2e3) {
      try {
        const r = await api("/spectrum", "GET", 1500);
        D.spectrumWantAt = Date.now();
        D.spectrumShown = r.shown !== false;
        D.spectrumOk = r.active !== false;
        if (!stream && r.b) frame(r);
      } catch (_) {
      }
    }
  }
  setTimeout(keepAlive, fast ? 40 : 250);
}
setTimeout(keepAlive, 250);
function mix(stops, f) {
  let i = 1;
  while (i < stops.length - 1 && stops[i][0] < f) i++;
  const [f0, c0] = stops[i - 1], [f1, c1] = stops[i];
  const t2 = Math.max(0, Math.min(1, (f - f0) / (f1 - f0 || 1)));
  const p = (c, k) => parseInt(c.slice(1 + k * 2, 3 + k * 2), 16);
  return `rgb(${[0, 1, 2].map((k) => Math.round(p(c0, k) + (p(c1, k) - p(c0, k)) * t2)).join(",")})`;
}
W.spectrum = {
  needs: ["spectrum"],
  create(box, ctx) {
    const o = ctx.o;
    const me = { box, page: ctx.page };
    mountedBars.add(me);
    const bars = Math.max(4, Math.min(48, Math.round(+o.bars || 24)));
    const style = PALETTES[o.style] ? o.style : o.style === "single" ? "single" : "classic";
    const color = /^#[0-9a-f]{6}$/i.test(o.color || "") ? o.color : "#2dd4bf";
    const stops = style === "single" ? [[0, color], [1, color]] : PALETTES[style];
    const segmented = o.segments !== false, peaks = o.peaks !== false;
    const fall = FALL[o.falloff] || FALL.normal;
    const canvas = h("canvas", "spec-canvas");
    const wrap = h("div", "spec-wrap", canvas);
    const msg = h("div", "spec-msg", t("w.spectrum.waiting"));
    if (o.title) box.append(h("div", "w-title", o.title));
    box.append(wrap, msg);
    const g = canvas.getContext("2d");
    const level = new Float32Array(bars), peak = new Float32Array(bars), peakAt = new Float64Array(bars), peakV = new Float32Array(bars);
    let target = new Float32Array(bars);
    let W2 = 0, H2 = 0, dpr = 1, colors = [], raf = 0, last = 0;
    const resize = () => {
      if (!box.isConnected) return ro.disconnect();
      dpr = window.devicePixelRatio || 1;
      W2 = Math.max(1, Math.round(wrap.clientWidth * dpr));
      H2 = Math.max(1, Math.round(wrap.clientHeight * dpr));
      canvas.width = W2;
      canvas.height = H2;
      colors = [];
      draw();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    const draw = () => {
      g.clearRect(0, 0, W2, H2);
      if (!W2 || !H2) return;
      const gap = Math.max(1, Math.round(W2 / bars * 0.18));
      const bw = (W2 - gap * (bars - 1)) / bars;
      const segH = Math.max(2 * dpr, Math.round(H2 / 34)), segGap = Math.max(1, Math.round(segH * 0.35));
      const segs = segmented ? Math.max(4, Math.floor((H2 + segGap) / (segH + segGap))) : 0;
      if (segmented && colors.length !== segs) colors = Array.from({ length: segs }, (_, s) => mix(stops, (s + 0.5) / segs));
      let grad = null;
      if (!segmented) {
        grad = g.createLinearGradient(0, H2, 0, 0);
        for (const [f, c] of stops) grad.addColorStop(f, c);
      }
      for (let i = 0; i < bars; i++) {
        const x = Math.round(i * (bw + gap)), w = Math.max(1, Math.round(bw));
        const v = level[i] / 100;
        if (segmented) {
          const lit = Math.round(v * segs);
          for (let s = 0; s < segs; s++) {
            const y = H2 - (s + 1) * segH - s * segGap;
            g.globalAlpha = s < lit ? 1 : 0.07;
            g.fillStyle = colors[s];
            g.fillRect(x, y, w, segH);
          }
          g.globalAlpha = 1;
        } else if (v > 0) {
          g.fillStyle = grad;
          g.fillRect(x, H2 - v * H2, w, v * H2);
        }
        if (peaks && peak[i] > 0.5) {
          g.fillStyle = style === "single" ? color : "rgba(226,232,240,.9)";
          if (segmented) {
            const s = Math.min(segs - 1, Math.round(peak[i] / 100 * segs));
            g.fillRect(x, H2 - (s + 1) * segH - s * segGap, w, segH);
          } else {
            const capH = Math.max(2 * dpr, Math.round(H2 / 60));
            g.fillRect(x, Math.max(0, H2 - peak[i] / 100 * H2 - capH), w, capH);
          }
        }
      }
    };
    const step = (t2) => {
      raf = 0;
      if (!box.isConnected) return;
      if (!shows(me)) {
        level.fill(0);
        peak.fill(0);
        target.fill(0);
        last = 0;
        draw();
        return;
      }
      const dt = last ? Math.min(0.1, (t2 - last) / 1e3) : 0;
      last = t2;
      let moving = false;
      for (let i = 0; i < bars; i++) {
        level[i] = target[i] >= level[i] ? target[i] : Math.max(target[i], level[i] - fall * dt);
        if (level[i] >= peak[i]) {
          peak[i] = level[i];
          peakAt[i] = t2;
          peakV[i] = 0;
        } else if (t2 - peakAt[i] > PEAK_HOLD) {
          peakV[i] += PEAK_GRAVITY * dt;
          peak[i] = Math.max(level[i], peak[i] - peakV[i] * dt);
        }
        if (level[i] > 0.1 || peak[i] > 0.5 || target[i] > 0) moving = true;
      }
      if (Date.now() - (D.spectrumAt || 0) > 600) target.fill(0);
      draw();
      if (moving || Date.now() - (D.spectrumAt || 0) < 600) raf = requestAnimationFrame(step);
      else last = 0;
    };
    const kick = () => {
      if (!raf && shows(me)) raf = requestAnimationFrame(step);
    };
    const hint = setInterval(() => {
      if (!box.isConnected) return clearInterval(hint);
      const stale = Date.now() - (D.spectrumAt || 0) > 3e3;
      msg.textContent = t(D.spectrumShown === false ? "w.spectrum.save" : D.spectrumOk === false ? "w.spectrum.unavailable" : "w.spectrum.waiting");
      msg.hidden = !stale;
    }, 1e3);
    return {
      update() {
        const src = D.spectrum;
        if (!src || !src.length) return;
        const next = new Float32Array(bars);
        for (let i = 0; i < bars; i++) {
          const a = Math.floor(i * src.length / bars), b = Math.max(a + 1, Math.floor((i + 1) * src.length / bars));
          let m = 0;
          for (let k = a; k < b; k++) m = Math.max(m, src[k] || 0);
          next[i] = m;
        }
        target = next;
        msg.hidden = true;
        kick();
      }
    };
  }
};
