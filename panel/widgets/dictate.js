import { API, PANEL_HEADERS, bridge, curPage, h, haptic, icon, pages, t, toast } from "../main.js";
import { W } from "../registry.js";
const sessions = /* @__PURE__ */ new Map();
window.onAndroidSpeech = (kind, text, id) => {
  const handler = sessions.get(id);
  if (handler) handler(kind, text);
};
const MAX_CHARS = 1e3;
const ERRORS = {
  "1": "w.dictate.network",
  "2": "w.dictate.network",
  "4": "w.dictate.network",
  "13": "w.dictate.network",
  "6": "w.dictate.noMatch",
  "7": "w.dictate.noMatch",
  "9": "w.dictate.permission",
  permission: "w.dictate.permission",
  "permission-blocked": "w.dictate.permissionBlocked",
  unavailable: "w.dictate.unavailable",
  "offline-unsupported": "w.dictate.offlineUnsupported",
  "offline-unavailable": "w.dictate.network"
};
W.dictate = {
  needs: ["tick"],
  create(box, { o, page, w }) {
    box.classList.add("dc");
    const wq = "widget=" + encodeURIComponent(`${page.id}/${w.id}`);
    const mic = h("button", "dc-mic", icon("mic"));
    mic.setAttribute("aria-label", t("w.dictate.tap"));
    const said = h("div", "dc-text");
    const note = h("div", "dc-note", t("w.dictate.tap"));
    box.append(mic, said, note);
    let alive = true, session = 0;
    const can = !!(bridge && bridge.listen && bridge.canListen);
    const visible = () => !document.body.classList.contains("night") && pages[curPage] === page && !box.closest(".stack-item:not(.active)");
    let watch = 0;
    const done = () => {
      sessions.delete(session);
      session = 0;
      mic.classList.remove("on");
      clearInterval(watch);
      watch = 0;
    };
    const guard = () => {
      if (session && !visible()) {
        bridge.cancelListening(session);
        done();
        say("w.dictate.tap");
      }
    };
    const say = (key) => {
      note.textContent = key ? t(key) : "";
    };
    async function send(text) {
      if (o.control !== true) {
        say("w.dictate.controlOff");
        return;
      }
      const query = encodeURIComponent(text);
      if (text.length > MAX_CHARS || query.length > 12e3) {
        say("w.dictate.tooLong");
        return;
      }
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), 3e4);
      try {
        const r = await fetch(`${API}/dictate?${wq}&text=${query}`, {
          method: "POST",
          cache: "no-store",
          signal: ctl.signal,
          headers: PANEL_HEADERS
        });
        if (!r.ok) {
          let error = "HTTP " + r.status;
          try {
            error = (await r.json()).error || error;
          } catch (_) {
          }
          throw new Error(error);
        }
        if (alive) say("w.dictate.sent");
      } catch (e) {
        if (alive) {
          say("");
          toast(e?.message || t("w.offline"), "err");
        }
      } finally {
        clearTimeout(timer);
      }
    }
    function onSpeech(kind, text) {
      if (!alive) return;
      if (kind === "ready") {
        said.textContent = "";
        say("w.dictate.listening");
      } else if (kind === "partial") said.textContent = text;
      else if (kind === "final") {
        done();
        said.textContent = text;
        if (text.trim()) send(text);
        else say("w.dictate.noMatch");
      } else if (kind === "error") {
        done();
        say(text === "cancelled" ? "w.dictate.tap" : ERRORS[text] || "w.dictate.noMatch");
      }
    }
    mic.onclick = () => {
      haptic();
      if (!can) {
        say("w.dictate.update");
        return;
      }
      if (session) {
        bridge.stopListening(session);
        return;
      }
      if (!bridge.canListen()) {
        say("w.dictate.unavailable");
        return;
      }
      session = bridge.listen(String(o.language || "").trim(), o.offline === true) || 0;
      if (!session) return;
      sessions.set(session, onSpeech);
      watch = setInterval(guard, 500);
      mic.classList.add("on");
      said.textContent = "";
      say("w.dictate.listening");
    };
    if (!can) say("w.dictate.update");
    else if (o.control !== true) say("w.dictate.controlOff");
    return {
      update() {
        guard();
      },
      destroy() {
        alive = false;
        if (session) bridge.cancelListening(session);
        done();
      }
    };
  }
};
