// PhoneBox web shell for iPhone. Loaded before the panel; it does not touch the panel's own code.
//
//   * keeps --pb-vh at the height that is really visible (Safari's 100vh includes the space under its toolbars)
//   * stops the page zooming and rubber-banding, which a panel that fills the screen does not want
//   * sends the phone back to the connect page when the helper no longer knows it
//   * a small menu (the button in the bottom corner, or a three-finger tap): theme, keep the screen awake, reload,
//     disconnect, Add to Home Screen help
//   * themes: Megadeth (the default; theme-megadeth.css) or the panel's original look
//   * a start-up screen with a Megadeth album of the day, and a banner while the computer cannot be reached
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

  // ---------------------------------------------------------------- theme
  // Chosen per iPhone in the menu. Applied before the panel draws, so there is no flash of the other look.
  // The default comes from the helper (its setup page), loaded just before this as /pbw/config.js.
  var THEMES = { megadeth: 'Megadeth', original: 'Original' };
  var config = window.__PBW || {};
  var theme = THEMES[store.get('theme')] ? store.get('theme') : THEMES[config.defaultTheme] ? config.defaultTheme : 'original';
  function setAttr(selector, name, value) {
    var node = document.querySelector(selector);
    if (node) node.setAttribute(name, value);
  }
  function applyTheme() {
    var mega = theme === 'megadeth';
    doc.classList.toggle('pbw-mega', mega);
    setAttr('meta[name="theme-color"]', 'content', mega ? '#030303' : '#0b0d12');
    // what Add to Home Screen takes: the name and the icon of the look in use
    setAttr('meta[name="apple-mobile-web-app-title"]', 'content', mega ? 'Megadeth' : 'PhoneBox');
    setAttr('link[rel="apple-touch-icon"]', 'href', mega ? 'icon-megadeth-180.png' : 'apple-touch-icon.png');
  }
  applyTheme();
  var NAME = theme === 'megadeth' ? 'Megadeth' : 'PhoneBox';
  if (theme === 'megadeth') document.title = 'Megadeth';

  // ---------------------------------------------------------------- network speed unit
  // Mbps (bits, like speed tests and internet plans) unless the menu says MB/s (bytes, PhoneBox's own unit).
  // The build taught the panel's formatter to read this.
  var bits = store.get('units') !== 'bytes';
  window.__pbwBits = bits;

  // ---------------------------------------------------------------- night mode
  // Dims the panel between two times (22:00 to 07:00 unless changed), or until switched off. Touches pass through,
  // so the panel still works; only the light goes down. A browser cannot set the screen's own brightness.
  var night = {
    mode: { off: 1, auto: 1, on: 1 }[store.get('night')] ? store.get('night') : 'off',
    from: /^\d\d:\d\d$/.test(store.get('nightFrom') || '') ? store.get('nightFrom') : '22:00',
    to: /^\d\d:\d\d$/.test(store.get('nightTo') || '') ? store.get('nightTo') : '07:00',
    veil: null
  };
  function minutes(hhmm) { var p = hhmm.split(':'); return (+p[0]) * 60 + (+p[1]); }
  function nightNow() {
    if (night.mode !== 'auto') return night.mode === 'on';
    var d = new Date();
    var now = d.getHours() * 60 + d.getMinutes();
    var a = minutes(night.from), b = minutes(night.to);
    return a === b ? false : a < b ? now >= a && now < b : now >= a || now < b; // a window may run past midnight
  }
  function applyNight() {
    if (!document.body) return;
    if (!night.veil) {
      night.veil = document.createElement('div');
      night.veil.className = 'pbw-night';
      night.veil.setAttribute('aria-hidden', 'true');
      document.body.appendChild(night.veil);
    }
    night.veil.classList.toggle('on', nightNow());
  }
  setInterval(applyNight, 30000);

  // ---------------------------------------------------------------- album of the day
  // Megadeth's studio albums, one a day in turn. Titles and years only, plus a note where it is well known.
  var ALBUMS = [
    ['Killing Is My Business... and Business Is Good!', 1985, 'The debut.'],
    ['Peace Sells... but Who\u2019s Buying?', 1986, ''],
    ['So Far, So Good... So What!', 1988, ''],
    ['Rust in Peace', 1990, 'Often ranked among the greatest thrash metal albums.'],
    ['Countdown to Extinction', 1992, 'Reached No. 2 on the Billboard 200.'],
    ['Youthanasia', 1994, ''],
    ['Cryptic Writings', 1997, ''],
    ['Risk', 1999, ''],
    ['The World Needs a Hero', 2001, ''],
    ['The System Has Failed', 2004, ''],
    ['United Abominations', 2007, ''],
    ['Endgame', 2009, ''],
    ['Th1rt3en', 2011, ''],
    ['Super Collider', 2013, ''],
    ['Dystopia', 2016, 'Its title track won the Grammy for Best Metal Performance.'],
    ['The Sick, the Dying... and the Dead!', 2022, '']
  ];
  function albumOfTheDay() {
    var now = new Date();
    var day = Math.floor((Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
    var a = ALBUMS[day % ALBUMS.length];
    var index = day % ALBUMS.length;
    // the cover comes from the helper, which looks it up in Apple's catalogue the first time (none is stored here)
    return { title: a[0], year: a[1], note: a[2], number: index + 1, cover: '/pbw/cover?n=' + index };
  }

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
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      var toAgent = url.indexOf('/agent/') === 0 || url.indexOf(window.location.origin + '/agent/') === 0;
      return nativeFetch(input, init).then(function (response) {
        if (response.status === 401 && response.headers.get('X-PhoneBox-Web') === 'connect' && !leaving) {
          leaving = true;
          window.location.replace('/connect');
        }
        // 502: the helper is up but PhoneBox is not answering; 503: the helper is not linked to PhoneBox
        if (toAgent) link(response.status !== 502 && response.status !== 503);
        return response;
      }, function (error) {
        var aborted = init && init.signal && init.signal.aborted;
        if (toAgent && !aborted) link(false); // the helper itself (or the Wi-Fi) is gone
        throw error;
      });
    };
  }

  // ---------------------------------------------------------------- connection banner
  // Shown after a few failed requests in a row (one slow answer is not an outage), hidden by the next good one.
  var failures = 0;
  var banner = null;
  function link(ok) {
    if (ok) {
      failures = 0;
      if (banner && !banner.hidden) {
        banner.textContent = 'Back online';
        banner.className = 'pbw-banner ok';
        setTimeout(function () { if (failures === 0 && banner) banner.hidden = true; }, 1600);
      }
      return;
    }
    failures++;
    if (failures < 3) return;
    if (!banner) {
      banner = document.createElement('div');
      banner.setAttribute('role', 'status');
      document.body.appendChild(banner);
    }
    banner.className = 'pbw-banner';
    banner.textContent = 'Can\u2019t reach the computer \u2014 retrying\u2026';
    banner.hidden = false;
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
    v.setAttribute('title', NAME);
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
    var icon = el('img'); icon.src = theme === 'megadeth' ? 'icon-megadeth-180.png' : 'apple-touch-icon.png'; icon.alt = '';
    var title = el('b', '', NAME);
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
      tip.appendChild(document.createTextNode('. Open ' + NAME + ' from the new icon and connect once more there: iOS keeps a Home Screen app separate from Safari.'));
      card.appendChild(tip);
    }
    var album = albumOfTheDay();
    var albumRow = el('div', 'pbw-album');
    var cover = el('img', 'pbw-cover');
    cover.alt = '';
    cover.onerror = function () { cover.style.display = 'none'; };
    cover.src = album.cover;
    var words = el('div');
    words.appendChild(el('small', '', 'Album of the day \u00b7 No. ' + album.number + ' of ' + ALBUMS.length));
    words.appendChild(el('b', 'pbw-metal', album.title));
    words.appendChild(el('span', '', album.year + (album.note ? ' \u00b7 ' + album.note : '')));
    albumRow.appendChild(cover);
    albumRow.appendChild(words);
    card.appendChild(albumRow);

    card.appendChild(row('Theme', theme === 'megadeth' ? 'Unofficial fan theme: black steel and blood red.' : 'PhoneBox\u2019s own colours.',
      THEMES[theme], theme === 'megadeth' ? 'on' : '', function () {
        theme = theme === 'megadeth' ? 'original' : 'megadeth';
        store.set('theme', theme);
        // the panel reads its colours once, when it draws its widgets (charts, rings): a reload repaints them all
        window.location.reload();
      }));
    card.appendChild(row('Network speed', bits ? 'Megabits per second, as speed tests show it.' : 'Megabytes per second, as PhoneBox shows it (8\u00d7 smaller).',
      bits ? 'Mbps' : 'MB/s', '', function () {
        store.set('units', bits ? 'bytes' : 'bits');
        window.location.reload(); // the widgets format their numbers when they draw
      }));
    var nightText = { off: 'Off', auto: night.from + '\u2013' + night.to, on: 'On now' }[night.mode];
    card.appendChild(row('Night mode', night.mode === 'auto' ? 'Dims the panel every night, back to normal in the morning.'
      : night.mode === 'on' ? 'Dimmed until you switch it off.' : 'Tap to dim the panel at night.',
      nightText, night.mode !== 'off' ? 'on' : '', function () {
        night.mode = { off: 'auto', auto: 'on', on: 'off' }[night.mode];
        store.set('night', night.mode);
        applyNight();
        render();
      }));
    if (night.mode === 'auto') {
      var times = el('div', 'pbw-times');
      [['from', 'Dim from'], ['to', 'until']].forEach(function (pair) {
        var label = el('label', '', pair[1] + ' ');
        var input = el('input');
        input.type = 'time';
        input.value = night[pair[0]];
        input.addEventListener('change', function () {
          if (!/^\d\d:\d\d$/.test(input.value)) return;
          night[pair[0]] = input.value;
          store.set(pair[0] === 'from' ? 'nightFrom' : 'nightTo', input.value);
          applyNight();
          render();
        });
        label.appendChild(input);
        times.appendChild(label);
      });
      card.appendChild(times);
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
    var foot = el('p', '', 'The \u22ef button in the corner, or a three-finger tap, opens this menu.');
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
    if (menuButton) menuButton.hidden = true;
    render();
  }
  function hide() {
    if (sheet) sheet.hidden = true;
    if (menuButton) menuButton.hidden = false;
  }

  // a small, quiet button in the bottom corner, beside the page dots, so the menu can be found without a gesture
  var menuButton = null;
  function addMenuButton() {
    menuButton = el('button', 'pbw-menu-btn');
    menuButton.type = 'button';
    menuButton.setAttribute('aria-label', NAME + ' menu');
    menuButton.textContent = '\u22ef';
    menuButton.addEventListener('click', function (e) { e.stopPropagation(); show(); });
    ['touchstart', 'touchend', 'pointerdown', 'pointerup'].forEach(function (type) {
      menuButton.addEventListener(type, function (e) { e.stopPropagation(); });
    });
    document.body.appendChild(menuButton);
  }

  // ---------------------------------------------------------------- start-up screen
  // Megadeth theme only: the name in chrome, the album of the day, and a bar until the panel has drawn its pages.
  function splash() {
    if (theme !== 'megadeth' || store.get('splash') === '0') return;
    var album = albumOfTheDay();
    var s = el('div', 'pbw-splash');
    s.setAttribute('aria-hidden', 'true');
    var cover = el('img', 'pbw-splash-cover');
    cover.alt = '';
    cover.onerror = function () { cover.style.display = 'none'; };
    cover.src = album.cover;
    s.appendChild(el('div', 'pbw-splash-name pbw-metal pbw-chrome-text', 'Megadeth'));
    s.appendChild(el('div', 'pbw-splash-rule'));
    s.appendChild(cover);
    s.appendChild(el('small', '', 'Album of the day'));
    s.appendChild(el('div', 'pbw-splash-album pbw-metal', album.title));
    s.appendChild(el('span', '', String(album.year)));
    var bar = el('div', 'pbw-splash-bar');
    bar.appendChild(el('i'));
    s.appendChild(bar);
    document.body.appendChild(s);
    var started = Date.now();
    var gone = false;
    function close() {
      if (gone) return;
      gone = true;
      s.classList.add('out');
      setTimeout(function () { if (s.parentNode) s.parentNode.removeChild(s); }, 500);
    }
    s.addEventListener('click', close);
    (function wait() {
      if (gone) return;
      var ready = document.querySelector('#pager .page .w');
      var shown = Date.now() - started;
      if ((ready && shown > 1400) || shown > 7000) close(); else setTimeout(wait, 150);
    })();
  }

  document.addEventListener('touchstart', function (e) {
    if (e.touches.length === 3 && (!sheet || sheet.hidden)) { e.preventDefault(); show(); }
  }, { passive: false, capture: true });

  window.PhoneBoxWeb = { menu: show, standalone: standalone, album: albumOfTheDay };

  // Megadeth theme: barbed wire along the top and bottom, and the album of the day as a huge faded title behind the
  // pages (theme-megadeth.css draws them; the Original theme hides them)
  function decorate() {
    ['top', 'bottom'].forEach(function (where) {
      var wire = el('div', 'pbw-wire ' + where);
      wire.setAttribute('aria-hidden', 'true');
      document.body.insertBefore(wire, document.body.firstChild); // first, so the pages are drawn over it
    });
    var mark = el('div', 'pbw-watermark', albumOfTheDay().title);
    mark.setAttribute('aria-hidden', 'true');
    document.body.insertBefore(mark, document.body.firstChild);
  }

  // ---------------------------------------------------------------- AI tools left out
  // Sessions from these tools are hidden on the iPhone (the AI page's quota cards and the clock leave them out through
  // their Providers setting in PhoneBox). The sessions widget has no setting for it, so rows marked with the tool go.
  var HIDDEN_TOOLS = ['codex'];
  function hideTools(root) {
    if (!root || !root.querySelectorAll) return;
    HIDDEN_TOOLS.forEach(function (tool) {
      var marks = root.querySelectorAll('.sess .tl.' + tool);
      for (var i = 0; i < marks.length; i++) {
        var row = marks[i].closest('.sess');
        if (row && row.style.display !== 'none') row.style.display = 'none';
      }
    });
  }
  function watchTools() {
    hideTools(document.body);
    new MutationObserver(function (records) {
      for (var i = 0; i < records.length; i++) hideTools(records[i].target);
    }).observe(document.body, { childList: true, subtree: true });
  }

  function start() { decorate(); addMenuButton(); applyNight(); splash(); watchTools(); }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);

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
