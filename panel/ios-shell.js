// PhoneBox web shell for iPhone. Loaded before the panel; it does not touch the panel's own code.
//
//   * keeps --pb-vh at the height that is really visible (Safari's 100vh includes the space under its toolbars)
//   * stops the page zooming and rubber-banding, which a panel that fills the screen does not want
//   * sends the phone back to the connect page when the helper no longer knows it
//   * a small menu (three-finger tap): Add to Home Screen help, keep the screen awake, reload, disconnect
(function () {
  'use strict';

  var doc = document.documentElement;
  var standalone = window.navigator.standalone === true
    || (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches);
  var ua = window.navigator.userAgent || '';
  var otherBrowser = /CriOS/.test(ua) ? 'Chrome' : /FxiOS/.test(ua) ? 'Firefox' : /EdgiOS/.test(ua) ? 'Edge' : '';
  var store = {
    get: function (k) { try { return window.localStorage.getItem('pbw.' + k); } catch (_) { return null; } },
    set: function (k, v) { try { window.localStorage.setItem('pbw.' + k, v); } catch (_) {} }
  };

  // ---------------------------------------------------------------- visible height
  function fit() { doc.style.setProperty('--pb-vh', window.innerHeight + 'px'); }
  fit();
  window.addEventListener('resize', fit);
  window.addEventListener('orientationchange', function () { setTimeout(fit, 50); setTimeout(fit, 400); });
  window.addEventListener('pageshow', fit);

  // ---------------------------------------------------------------- no zoom
  // iOS ignores user-scalable=no. Pinching is stopped here; double-tap zoom by touch-action in ios-shell.css.
  ['gesturestart', 'gesturechange', 'gestureend'].forEach(function (type) {
    document.addEventListener(type, function (e) { e.preventDefault(); }, { passive: false });
  });
  // ---------------------------------------------------------------- lost pairing
  var nativeFetch = window.fetch ? window.fetch.bind(window) : null;
  var leaving = false;
  if (nativeFetch) {
    window.fetch = function (input, init) {
      return nativeFetch(input, init).then(function (response) {
        if (response.status === 401 && response.headers.get('X-PhoneBox-Web') === 'connect' && !leaving) {
          leaving = true;
          window.location.replace('/connect');
        }
        return response;
      });
    };
  }

  // ---------------------------------------------------------------- keep the screen awake
  // iOS 15 has no Wake Lock API. A playing video keeps the display on, so this plays a tiny silent one. iOS only
  // starts it from a touch, and it takes over the phone's audio session (music playing on the iPhone pauses), which
  // is why it is a choice in the menu and off until chosen.
  var AWAKE_SRC = 'data:video/mp4;base64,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';
  var awake = { video: null, wanted: store.get('awake') === '1', running: false };

  function awakeVideo() {
    if (awake.video) return awake.video;
    var v = document.createElement('video');
    v.setAttribute('playsinline', '');
    v.setAttribute('webkit-playsinline', '');
    v.setAttribute('title', 'PhoneBox');
    v.setAttribute('aria-hidden', 'true');
    v.src = AWAKE_SRC;
    v.style.cssText = 'position:fixed;left:-10px;top:-10px;width:1px;height:1px;opacity:.01;pointer-events:none';
    // a looping video is allowed to let the phone sleep; one that keeps seeking is not
    v.addEventListener('timeupdate', function () { if (v.currentTime > 0.6) v.currentTime = Math.random() * 0.3; });
    document.body.appendChild(v);
    awake.video = v;
    return v;
  }
  function awakeStart() {
    if (!awake.wanted || document.hidden) return;
    try {
      var p = awakeVideo().play();
      if (p && p.then) p.then(function () { awake.running = true; render(); }, function () { awake.running = false; render(); });
    } catch (_) { awake.running = false; }
  }
  function awakeStop() {
    awake.running = false;
    if (awake.video) { try { awake.video.pause(); } catch (_) {} }
  }
  document.addEventListener('touchend', function () { if (awake.wanted && !awake.running) awakeStart(); }, true);
  document.addEventListener('visibilitychange', function () { if (document.hidden) awakeStop(); else awakeStart(); });

  // ---------------------------------------------------------------- menu
  var sheet = null;
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function row(title, detail, state, cls, onTap) {
    var b = el('button', 'pbw-row' + (cls ? ' ' + cls : ''));
    b.type = 'button';
    var s = el('span', '', title);
    if (detail) s.appendChild(el('small', '', detail));
    b.appendChild(s);
    if (state) b.appendChild(el('i', '', state));
    b.addEventListener('click', onTap);
    return b;
  }
  function render() {
    if (!sheet || sheet.hidden) return;
    var card = sheet.firstChild;
    card.textContent = '';
    var head = el('div', 'pbw-head');
    var icon = el('img'); icon.src = 'apple-touch-icon.png'; icon.alt = '';
    var title = el('b', '', 'PhoneBox');
    title.appendChild(el('small', '', standalone ? 'Home Screen app' : 'Open in ' + (otherBrowser || 'Safari')));
    var close = el('button', 'pbw-close', '×'); close.type = 'button'; close.setAttribute('aria-label', 'Close');
    close.addEventListener('click', hide);
    head.appendChild(icon); head.appendChild(title); head.appendChild(close);
    card.appendChild(head);

    if (!standalone && otherBrowser) {
      var note = el('p');
      note.appendChild(document.createTextNode('The panel works in ' + otherBrowser + '. For a full-screen app on iOS 15, open this address in '));
      note.appendChild(el('b', '', 'Safari'));
      note.appendChild(document.createTextNode(' and use Share, then Add to Home Screen. Turning the iPhone sideways hides most of ' + otherBrowser + '\u2019s bars.'));
      card.appendChild(note);
    } else if (!standalone) {
      var tip = el('p');
      tip.appendChild(document.createTextNode('For a full-screen panel, tap the '));
      tip.appendChild(el('b', '', 'Share'));
      tip.appendChild(document.createTextNode(' button in Safari, then '));
      tip.appendChild(el('b', '', 'Add to Home Screen'));
      tip.appendChild(document.createTextNode('. Open PhoneBox from the new icon and connect once more there: iOS keeps a Home Screen app separate from Safari.'));
      card.appendChild(tip);
    }
    card.appendChild(row('Keep the screen awake',
      awake.wanted ? (awake.running ? 'On. Music playing on this iPhone is paused while the panel is open.' : 'Tap the panel once to start it.')
        : 'Otherwise set Auto-Lock to Never in Settings › Display & Brightness.',
      awake.wanted ? 'On' : 'Off', awake.wanted ? 'on' : '', function () {
        awake.wanted = !awake.wanted;
        store.set('awake', awake.wanted ? '1' : '0');
        if (awake.wanted) awakeStart(); else awakeStop();
        render();
      }));
    card.appendChild(row('Reload the panel', '', '', '', function () { window.location.reload(); }));
    card.appendChild(row('Disconnect this iPhone', 'It will need a new code from the computer.', '', 'danger', function () {
      if (!window.confirm('Disconnect this iPhone from the computer?')) return;
      var go = function () { window.location.replace('/connect'); };
      if (nativeFetch) nativeFetch('/connect/forget', { method: 'POST', headers: { 'X-PhoneBox-Web': '1' } }).then(go, go); else go();
    }));
    var foot = el('p', '', 'Three-finger tap opens this menu.');
    foot.style.margin = '4px 0 0';
    card.appendChild(foot);
  }
  function show() {
    if (!sheet) {
      sheet = el('div');
      sheet.id = 'pbwSheet';
      sheet.appendChild(el('div', 'pbw-card'));
      sheet.addEventListener('click', function (e) { if (e.target === sheet) hide(); });
      ['touchstart', 'touchmove', 'touchend', 'pointerdown', 'pointerup', 'mousedown', 'mouseup'].forEach(function (type) {
        sheet.addEventListener(type, function (e) { e.stopPropagation(); }); // the panel underneath must not see these
      });
      document.body.appendChild(sheet);
    }
    sheet.hidden = false;
    render();
  }
  function hide() { if (sheet) sheet.hidden = true; }

  document.addEventListener('touchstart', function (e) {
    if (e.touches.length === 3 && (!sheet || sheet.hidden)) { e.preventDefault(); show(); }
  }, { passive: false, capture: true });

  window.PhoneBoxWeb = { menu: show, standalone: standalone };

  // the first time, and whenever the panel is still running in a Safari tab, say how to get it full screen
  function greet() {
    var key = standalone ? 'greeted.app' : 'greeted.tab';
    if (store.get(key) === '1') return;
    store.set(key, '1');
    show();
  }
  if (document.readyState === 'complete') setTimeout(greet, 600);
  else window.addEventListener('load', function () { setTimeout(greet, 600); });
})();
