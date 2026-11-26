// Container queries for Safari on iOS 15, which has none.
//
// tools/build.mjs rewrote the panel's stylesheets: a cq unit became calc(n * var(--cqw)) and the like, and a rule in
// an @container block now selects on the data-cq attribute of the containers around it. This script supplies both:
// it watches every container, writes its size into custom properties (which the stylesheet hands to its children,
// so an element reads the nearest container's, as the real units do) and lists the size features that hold for it
// in data-cq.
(function () {
  'use strict';

  var data = window.__PB_CQ;
  if (!data || typeof ResizeObserver === 'undefined' || typeof MutationObserver === 'undefined') return;

  var kinds = { size: [], inline: [] };
  data.containers.forEach(function (c) { kinds[c.kind === 'size' ? 'size' : 'inline'].push(c.selector); });
  var SIZE = kinds.size.join(',');
  var INLINE = kinds.inline.join(',');
  var ANY = [SIZE, INLINE].filter(Boolean).join(',');
  if (!ANY) return;

  var sizes = new WeakMap(); // container -> { kind, w, h }

  function kindOf(el) {
    if (SIZE && el.matches(SIZE)) return 'size';
    if (INLINE && el.matches(INLINE)) return 'inline';
    return null;
  }

  // The height a container's height queries are about: its own, or for an inline-size container that of the nearest
  // size container around it (null when there is none: such a query is then false).
  function blockSize(el, state) {
    if (state.kind === 'size') return state.h;
    var up = SIZE && el.parentElement ? el.parentElement.closest(SIZE) : null;
    var outer = up ? sizes.get(up) : null;
    return outer ? outer.h : null;
  }

  function holds(atom, w, h) {
    switch (atom.feature) {
      case 'min-width': return w >= atom.value;
      case 'max-width': return w <= atom.value;
      case 'min-height': return h !== null && h >= atom.value;
      case 'max-height': return h !== null && h <= atom.value;
      case 'min-aspect-ratio': return h !== null && h > 0 && w / h >= atom.value;
      case 'max-aspect-ratio': return h !== null && h > 0 && w / h <= atom.value;
      default: return false;
    }
  }

  // How deep the container is nested, odd or even: it decides which pair of properties it writes (see the build's
  // note next to the [data-cqp] rules), so a container never shadows the size its own styles should read.
  function parity(el) {
    var up = el.parentElement ? el.parentElement.closest('[data-cqp]') : null;
    return up && up.getAttribute('data-cqp') === '0' ? '1' : '0';
  }

  function apply(el, state) {
    var h = blockSize(el, state);
    var style = el.style;
    var p = parity(el);
    if (el.getAttribute('data-cqp') !== p) {
      var other = p === '0' ? '1' : '0';
      style.removeProperty('--cq' + other + 'w');
      style.removeProperty('--cq' + other + 'h');
      el.setAttribute('data-cqp', p);
    }
    var cqw = state.w / 100 + 'px';
    // an inline-size container passes the height it inherited through to its children
    var cqh = state.kind === 'size' ? state.h / 100 + 'px' : 'var(--cqh)';
    if (style.getPropertyValue('--cq' + p + 'w') !== cqw) style.setProperty('--cq' + p + 'w', cqw);
    if (style.getPropertyValue('--cq' + p + 'h') !== cqh) style.setProperty('--cq' + p + 'h', cqh);
    var ids = '';
    for (var i = 0; i < data.atoms.length; i++) {
      if (holds(data.atoms[i], state.w, h)) ids += (ids ? ' ' : '') + data.atoms[i].id;
    }
    if (el.getAttribute('data-cq') !== ids) el.setAttribute('data-cq', ids);
  }

  function measure(el, state, rect) {
    var w = rect ? rect.width : 0;
    var h = rect ? rect.height : 0;
    if (!rect) {
      // the content box, which is what the units and the queries measure
      var cs = getComputedStyle(el);
      w = el.clientWidth - parseFloat(cs.paddingLeft || 0) - parseFloat(cs.paddingRight || 0);
      h = el.clientHeight - parseFloat(cs.paddingTop || 0) - parseFloat(cs.paddingBottom || 0);
    }
    state.w = Math.max(0, w);
    state.h = Math.max(0, h);
  }

  var resizes = new ResizeObserver(function (entries) {
    for (var i = 0; i < entries.length; i++) {
      var el = entries[i].target;
      var state = sizes.get(el);
      if (!state) continue;
      measure(el, state, entries[i].contentRect);
      apply(el, state);
      // inline-size containers inside take their height queries from this one
      if (state.kind === 'size' && INLINE) {
        var inner = el.querySelectorAll(INLINE);
        for (var j = 0; j < inner.length; j++) {
          var s = sizes.get(inner[j]);
          if (s && s.kind === 'inline') apply(inner[j], s);
        }
      }
    }
  });

  function watch(el) {
    var kind = kindOf(el);
    var state = sizes.get(el);
    if (!kind) {
      if (state) unwatch(el);
      return;
    }
    if (state) {
      // seen before: its kind can have changed with its classes, and its depth when it was moved
      if (state.kind !== kind || el.getAttribute('data-cqp') !== parity(el)) { state.kind = kind; apply(el, state); }
      return;
    }
    state = { kind: kind, w: 0, h: 0 };
    sizes.set(el, state);
    measure(el, state, null);
    apply(el, state);
    resizes.observe(el);
  }

  function unwatch(el) {
    resizes.unobserve(el);
    sizes.delete(el);
    el.removeAttribute('data-cq');
    el.removeAttribute('data-cqp');
    ['--cq0w', '--cq0h', '--cq1w', '--cq1h'].forEach(function (p) { el.style.removeProperty(p); });
  }

  function scan(root) {
    if (root.nodeType !== 1) return;
    if (root.matches(ANY)) watch(root);
    var found = root.querySelectorAll(ANY);
    for (var i = 0; i < found.length; i++) watch(found[i]);
  }

  var changes = new MutationObserver(function (records) {
    for (var i = 0; i < records.length; i++) {
      var r = records[i];
      if (r.type === 'attributes') {
        // a class change can make an element a container, or stop it being one (a key that gets a size)
        if (r.target.nodeType === 1 && (sizes.has(r.target) || r.target.matches(ANY))) watch(r.target);
      } else {
        for (var j = 0; j < r.addedNodes.length; j++) scan(r.addedNodes[j]);
      }
    }
  });

  function start() {
    scan(document.documentElement);
    changes.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
  }

  if (document.body) start();
  else document.addEventListener('DOMContentLoaded', start);
})();
