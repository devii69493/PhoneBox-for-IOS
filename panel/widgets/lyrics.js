import { D, api, h, icon, media, mediaPosMs, t } from "../main.js";
import { W } from "../registry.js";
export function parseLrc(text) {
  const lines = [];
  for (const raw of String(text || "").split(/\r?\n/)) {
    const lead = raw.match(/^\s*(?:\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\]\s*)+/);
    if (!lead) continue;
    const stamps = [...lead[0].matchAll(/\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]/g)];
    const words = raw.slice(lead[0].length).trim();
    for (const m of stamps) lines.push({ ms: Math.round((+m[1] * 60 + parseFloat(m[2].replace(":", "."))) * 1e3), text: words });
  }
  return lines.sort((a, b) => a.ms - b.ms);
}
export function lyricAt(lines, ms) {
  let lo = 0, hi = lines.length - 1, at = -1;
  while (lo <= hi) {
    const mid = lo + hi >> 1;
    if (lines[mid].ms <= ms) {
      at = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return at;
}
export function parsePlayerOffsets(list) {
  const map = /* @__PURE__ */ new Map();
  for (const raw of Array.isArray(list) ? list : []) {
    const at = String(raw).lastIndexOf("=");
    const value = String(raw).slice(at + 1).trim();
    const ms = Number(value);
    if (at < 1 || value === "" || !Number.isFinite(ms)) continue;
    map.set(String(raw).slice(0, at).trim().toLowerCase(), Math.max(-5e3, Math.min(5e3, Math.round(ms))));
  }
  return map;
}
export function offsetFor(perPlayer, app, general) {
  const own = perPlayer.get(String(app || "").trim().toLowerCase());
  return own === void 0 ? general : own;
}
W.lyrics = {
  needs: ["state", "fast", "media"],
  create(box, { o, page, w }) {
    const wq = "widget=" + encodeURIComponent(`${page.id}/${w.id}`);
    const list = h("div", "ly-list");
    const note = h("div", "ly-note");
    box.append(h("div", "w-title", o.title || t("w.lyrics.title")), list, note, h("div", "ly-credit", "LRCLIB"));
    const offset = Math.max(-5e3, Math.min(5e3, Number(o.offset) || 0));
    const perPlayer = parsePlayerOffsets(o.playerOffsets);
    const plainToo = o.plain !== false;
    let track = "", result = null, lines = [], rows = [], shown = -2, loading = false, retryAt = 0, timedShown = null, requestGen = 0;
    const trackKey = (m) => m?.title && !m.phone ? [m.app, m.title, m.artist, m.album, m.durMs].join("\n") : "";
    const hasPosition = () => Number(media?.durMs) > 0;
    const say = (text) => {
      note.textContent = text;
      note.hidden = !text;
    };
    const asPage = (texts) => texts.map((l) => h("div", "ly-line" + (l.trim() ? "" : " gap"), l.trim() || " "));
    const paint = () => {
      rows = [];
      shown = -2;
      timedShown = null;
      box.classList.remove("timed", "plain");
      if (!track) {
        list.replaceChildren();
        say(t("w.lyrics.idle"));
        return;
      }
      if (loading || !result) {
        list.replaceChildren();
        say(t("w.lyrics.loading"));
        return;
      }
      const s = result.status;
      if (s === "off") {
        list.replaceChildren();
        say(t("w.lyrics.off"));
        return;
      }
      if (s === "idle") {
        list.replaceChildren();
        say(t("w.lyrics.idle"));
        return;
      }
      if (s !== "ok" && s !== "notfound") {
        list.replaceChildren();
        say(t("w.lyrics.error"));
        return;
      }
      if (s === "notfound" || s === "ok" && !result.instrumental && !lines.length && !(plainToo && result.plain)) {
        list.replaceChildren();
        say(t("w.lyrics.notFound"));
        return;
      }
      if (result.instrumental && !lines.length) {
        list.replaceChildren();
        say(t("w.lyrics.instrumental"));
        return;
      }
      if (lines.length && hasPosition()) {
        box.classList.add("timed");
        timedShown = true;
        rows = lines.map((l) => h("div", "ly-line" + (l.text ? "" : " gap"), l.text || icon("music")));
        list.replaceChildren(...rows);
        say("");
        follow(true);
        return;
      }
      box.classList.add("plain");
      if (lines.length) {
        timedShown = false;
        list.replaceChildren(...asPage(lines.map((l) => l.text)));
        say(t("w.lyrics.noPosition"));
      } else {
        list.replaceChildren(...asPage(String(result.plain).split(/\r?\n/)));
        say(t("w.lyrics.plain"));
      }
      list.scrollTop = 0;
    };
    const follow = (jump = false) => {
      if (!rows.length || !media) return;
      const pos = mediaPosMs(media) + offsetFor(perPlayer, media.app, offset);
      const at = lyricAt(lines, pos);
      if (at === shown && !jump) return;
      shown = at;
      rows.forEach((r, i) => {
        r.classList.toggle("now", i === at);
        r.classList.toggle("past", i < at);
      });
      const el = rows[Math.max(0, at)];
      const top = el.offsetTop - list.clientHeight / 2 + el.offsetHeight / 2;
      if (jump) list.scrollTop = top;
      else list.scrollTo?.({ top, behavior: "smooth" });
    };
    const fetchFor = async (key) => {
      const gen = ++requestGen;
      if (o.lookup !== true) {
        loading = false;
        result = { status: "off" };
        lines = [];
        paint();
        return;
      }
      loading = true;
      result = null;
      lines = [];
      paint();
      let answer;
      try {
        answer = await api(`/lyrics?${wq}`, "GET", 2e4);
      } catch (_) {
        answer = { status: "error" };
      }
      if (gen !== requestGen || key !== track) return;
      loading = false;
      result = answer && typeof answer === "object" ? answer : { status: "error" };
      if (result.status === "error") retryAt = Date.now() + 3e4;
      lines = result.synced ? parseLrc(result.synced) : [];
      paint();
    };
    paint();
    return {
      update(kind) {
        const key = trackKey(media);
        if (key !== track) {
          track = key;
          if (key) fetchFor(key);
          else {
            result = null;
            lines = [];
            paint();
          }
          return;
        }
        if (key && result?.status === "error" && !loading && Date.now() > retryAt) {
          fetchFor(key);
          return;
        }
        if (timedShown !== null && timedShown !== hasPosition()) {
          paint();
          return;
        }
        if (kind === "fast" || kind === "state") follow();
      }
    };
  }
};
