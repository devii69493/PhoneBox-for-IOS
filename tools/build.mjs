#!/usr/bin/env node
// Builds panel/ (what the iPhone loads) from the upstream PhoneBox panel sources.
//
//   node tools/build.mjs --src <phonebox checkout> [--out panel]
//
// The upstream panel is written for a current Android WebView. Safari on iOS 15 (the last iOS an iPhone SE 1st gen
// gets) lacks a few things it relies on, so this build rewrites them:
//
//   * CSS container queries and cq units (Safari 16)  -> custom properties and attributes kept up to date by cq.js
//   * color-mix() (Safari 16.2)                        -> a plain fallback, the original kept behind @supports
//   * overflow: clip (Safari 16), 100vh, vendor prefixes
//   * a RegExp lookbehind (Safari 16.4)                -> built without it when the engine refuses it
//   * newer JS syntax                                   -> lowered by esbuild to Safari 15
//
// Nothing else in the panel is changed; the shell files in web/shell/ are added next to it.
import { readFileSync, writeFileSync, mkdirSync, rmSync, readdirSync, copyFileSync, existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import postcss from 'postcss';
import valueParser from 'postcss-value-parser';
import selectorParser from 'postcss-selector-parser';
import autoprefixer from 'autoprefixer';
import { transformSync } from 'esbuild';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '..');
const args = process.argv.slice(2);
const arg = (name, fallback) => { const i = args.indexOf('--' + name); return i >= 0 ? args[i + 1] : fallback; };
const SRC = resolve(arg('src', join(ROOT, '.upstream')));
const OUT = resolve(arg('out', join(ROOT, 'panel')));
const WWW = join(SRC, 'android', 'app', 'src', 'main', 'assets', 'www');
const SHELL = join(ROOT, 'web', 'shell');
if (!existsSync(join(WWW, 'main.js'))) {
  console.error(`No PhoneBox sources at ${SRC}. Run tools/fetch-upstream.sh first, or pass --src.`);
  process.exit(1);
}

const TARGET = ['safari15'];
const BROWSERS = ['ios_saf >= 15'];
const CQ_UNIT = /^(-?(?:\d+\.?\d*|\.\d+))(cqw|cqh|cqi|cqb|cqmin|cqmax)$/i;
const CQ_VAR = { cqw: '--cqw', cqi: '--cqw', cqh: '--cqh', cqb: '--cqh', cqmin: '--cqmin', cqmax: '--cqmax' };

// ------------------------------------------------------------------------------------------------ container queries
// Every distinct size feature ("max-width: 300px") gets an id. cq.js writes the ids that hold for a container into
// its data-cq attribute, and the rules inside an @container block are rewritten to select on it.
const atoms = new Map();      // "max-width:300" -> { id, feature, value }
const containers = new Map(); // selector -> 'size' | 'inline'

function atomFor(feature, raw) {
  let value;
  if (feature.endsWith('aspect-ratio')) {
    const m = /^(\d+(?:\.\d+)?)\s*(?:\/\s*(\d+(?:\.\d+)?))?$/.exec(raw);
    if (!m) throw new Error('unsupported aspect ratio: ' + raw);
    value = +m[1] / (m[2] ? +m[2] : 1);
  } else {
    const m = /^(\d+(?:\.\d+)?)px$/.exec(raw);
    if (!m) throw new Error('unsupported container length: ' + raw);
    value = +m[1];
  }
  const key = feature + ':' + value;
  if (!atoms.has(key)) atoms.set(key, { id: 'q' + atoms.size, feature, value });
  return atoms.get(key);
}

function parseCondition(params) {
  const parts = params.trim().split(/\s+and\s+/i);
  return parts.map((part) => {
    const m = /^\(\s*((?:min|max)-(?:width|height|aspect-ratio))\s*:\s*([^)]+?)\s*\)$/.exec(part);
    if (!m) throw new Error('unsupported @container condition: ' + params);
    return atomFor(m[1].toLowerCase(), m[2]);
  });
}

// A max-* feature holds for the nearest container exactly when it holds for some ancestor container, and a min-*
// feature exactly when it holds for all of them, because a nested container is never larger than the one around
// it. That turns "the nearest container" (which a selector cannot express) into plain ancestor tests. Everything is
// wrapped in :where() so the rewritten rule keeps the specificity it had inside @container.
function conditionSelector(list) {
  return list.map((a) => (a.feature.startsWith('max-')
    ? `:where([data-cq~="${a.id}"] *)`
    : `:where([data-cq] *):where(:not([data-cq]:not([data-cq~="${a.id}"]) *))`)).join('');
}

function scopeSelector(selector, extra) {
  return selectorParser((root) => {
    root.each((sel) => {
      // the subject is the last compound; the test goes before its pseudo-elements, which must stay last
      let start = 0;
      sel.each((node, i) => { if (node.type === 'combinator') start = i + 1; });
      let at = sel.nodes.length;
      for (let i = start; i < sel.nodes.length; i++) {
        const n = sel.nodes[i];
        if (n.type === 'pseudo' && (n.value.startsWith('::') || /^:(before|after|first-line|first-letter)$/i.test(n.value))) { at = i; break; }
      }
      const piece = selectorParser().astSync(extra).first;
      const before = sel.nodes[at];
      for (const n of piece.nodes.slice()) {
        if (before) sel.insertBefore(before, n.clone()); else sel.append(n.clone());
      }
    });
  }).processSync(selector);
}

const containerQueries = () => ({
  postcssPlugin: 'phonebox-container-queries',
  Once(root) {
    // @supports (font-size: 1cqh) { … } guards rules for engines with cq units; after this build that is every engine
    root.walkAtRules('supports', (rule) => {
      if (/\d(cq[a-z]+)\b/i.test(rule.params)) rule.replaceWith(rule.nodes);
    });

    root.walkDecls('container-type', (decl) => {
      const kind = decl.value.trim() === 'size' ? 'size' : 'inline';
      for (const sel of decl.parent.selectors) {
        if (containers.has(sel) && containers.get(sel) !== kind) throw new Error('container declared twice: ' + sel);
        containers.set(sel, kind);
      }
      // size containment is the part of container-type that changes layout; iOS 15.4+ has it under its own name
      decl.replaceWith(decl.clone({ prop: 'contain', value: kind === 'size' ? 'size style' : 'style' }));
    });

    root.walkAtRules('container', (rule) => {
      const extra = conditionSelector(parseCondition(rule.params));
      rule.walkAtRules('container', () => { throw new Error('nested @container is not supported'); });
      rule.walkRules((r) => {
        if (r.parent.type === 'atrule' && /keyframes$/i.test(r.parent.name)) return;
        r.selectors = r.selectors.map((s) => scopeSelector(s, extra));
      });
      rule.replaceWith(rule.nodes);
    });

    root.walkDecls((decl) => {
      if (!/cq(w|h|i|b|min|max)\b/i.test(decl.value)) return;
      const parsed = valueParser(decl.value);
      parsed.walk((node) => {
        if (node.type !== 'word') return;
        const m = CQ_UNIT.exec(node.value);
        if (m) node.value = `calc(${m[1]} * var(${CQ_VAR[m[2].toLowerCase()]}))`;
      });
      decl.value = parsed.toString();
    });

    // Outside every container the units fall back to the viewport, as the specification says. Inside one, its
    // children take the size cq.js wrote on it and everything deeper inherits it. The container itself is left alone:
    // its own cq units are about the container around it. A container writes --cq0* or --cq1* by its nesting depth
    // (data-cqp), so a container that is the direct child of another reads its parent's size and not its own.
    root.prepend(postcss.parse(`:root { --cqw: 1vw; --cqh: 1vh; --cqmin: 1vmin; --cqmax: 1vmax; }
[data-cqp="0"] > * { --cqw: var(--cq0w); --cqh: var(--cq0h); --cqmin: min(var(--cq0w), var(--cq0h)); --cqmax: max(var(--cq0w), var(--cq0h)); }
[data-cqp="1"] > * { --cqw: var(--cq1w); --cqh: var(--cq1h); --cqmin: min(var(--cq1w), var(--cq1h)); --cqmax: max(var(--cq1w), var(--cq1h)); }
`));
  },
});
containerQueries.postcss = true;

// ------------------------------------------------------------------------------------------------ color-mix()
// A declaration that uses var() is accepted by the parser whatever else is in it, so an unknown color-mix() does not
// fall back to an earlier declaration: it computes to nothing. The fallback therefore replaces the declaration, and
// the original moves into an @supports block right after the rule.
function mixFallback(node) {
  const groups = [[]];
  for (const n of node.nodes) {
    if (n.type === 'div' && n.value === ',') groups.push([]); else groups.at(-1).push(n);
  }
  if (groups.length !== 3) return null;
  const colors = groups.slice(1).map((g) => {
    const words = g.filter((n) => n.type !== 'space');
    const pct = words.find((n) => n.type === 'word' && /%$/.test(n.value));
    const color = words.filter((n) => n !== pct).map((n) => valueParser.stringify(n)).join(' ');
    return { color, pct: pct ? parseFloat(pct.value) : null };
  });
  const [a, b] = colors;
  if (a.pct === null && b.pct === null) { a.pct = 50; b.pct = 50; }
  if (a.pct === null) a.pct = 100 - b.pct;
  if (b.pct === null) b.pct = 100 - a.pct;
  const clear = (c) => c.color === 'transparent';
  // mixed with transparent: a neutral veil of about the same strength; otherwise the colour that dominates
  if (clear(b)) return `rgba(148, 163, 184, ${(a.pct / 100 * 0.9).toFixed(2)})`;
  if (clear(a)) return `rgba(148, 163, 184, ${(b.pct / 100 * 0.9).toFixed(2)})`;
  return a.pct >= b.pct ? a.color : b.color;
}

const colorMix = () => ({
  postcssPlugin: 'phonebox-color-mix',
  Once(root) {
    const rules = [];
    root.walkRules((rule) => { rules.push(rule); }); // collected first: the @supports copies added below are not walked
    for (const rule of rules) {
      const modern = [];
      rule.each((decl) => {
        if (decl.type !== 'decl' || !decl.value.includes('color-mix(')) return;
        const parsed = valueParser(decl.value);
        let ok = true;
        // innermost first, so a nested color-mix() is already a plain colour when its parent is read
        const lower = (nodes) => {
          for (const node of nodes) {
            if (node.type !== 'function') continue;
            lower(node.nodes);
            if (node.value.toLowerCase() !== 'color-mix') continue;
            const flat = mixFallback(node);
            if (flat === null) { ok = false; continue; }
            node.type = 'word';
            node.value = flat;
          }
        };
        lower(parsed.nodes);
        if (!ok) throw new Error('unsupported color-mix(): ' + decl.value);
        modern.push(decl.clone());
        decl.value = parsed.toString();
      });
      if (!modern.length) continue;
      const supports = postcss.atRule({ name: 'supports', params: '(color: color-mix(in srgb, red, blue))' });
      const copy = rule.clone({ nodes: [] });
      modern.forEach((d) => copy.append(d));
      supports.append(copy);
      rule.after(supports);
    }
  },
});
colorMix.postcss = true;

// ------------------------------------------------------------------------------------------------ small fixes
const smallFixes = () => ({
  postcssPlugin: 'phonebox-small-fixes',
  Once(root) {
    const decls = [];
    root.walkDecls((decl) => { decls.push(decl); });
    for (const decl of decls) {
      // overflow: clip is Safari 16; hidden first, so an engine that knows clip still uses it
      if (/^overflow(-[xy])?$/.test(decl.prop) && decl.value.trim() === 'clip') decl.cloneBefore({ value: 'hidden' });
      // 100vh on an iPhone is the height without Safari's toolbars; ios-shell.js keeps --pb-vh at what is really visible
      if (/\b100vh\b/.test(decl.value)) decl.value = decl.value.replace(/\b100vh\b/g, 'var(--pb-vh, 100vh)');
    }
  },
});
smallFixes.postcss = true;

async function buildCss(name) {
  const css = readFileSync(join(WWW, name), 'utf8');
  const result = await postcss([containerQueries(), colorMix(), smallFixes(), autoprefixer({ overrideBrowserslist: BROWSERS })])
    .process(css, { from: join(WWW, name), to: join(OUT, name) });
  for (const w of result.warnings()) console.warn('  ' + name + ': ' + w.toString());
  if (/@container|\dcq(w|h|i|b|min|max)\b|container-type/.test(result.css.replace(/\/\*[\s\S]*?\*\//g, ''))) {
    throw new Error(name + ': container query syntax survived the build');
  }
  writeFileSync(join(OUT, name), result.css);
}

// ------------------------------------------------------------------------------------------------ JavaScript
const LOOKBEHIND = "const EMOJI_RE = new RegExp('(?<!\\\\u200D)(' + ";
function buildJs(rel) {
  let code = readFileSync(join(WWW, rel), 'utf8');
  if (rel === 'main.js') {
    // new RegExp('(?<!…)…') throws on Safari before 16.4, and it runs while the module loads, so the panel would stay
    // black. The lookbehind only keeps an emoji that is the tail of a joined sequence from becoming an icon.
    if (code.split(LOOKBEHIND).length !== 2) throw new Error('main.js: the emoji RegExp is not where the build expects it');
    code = code.replace(LOOKBEHIND, "const EMOJI_RE = __pbRegExp('(?<!\\\\u200D)(' + ");
    // Network speed in bits per second (Mbps, as speed tests and internet plans count it) when the iPhone's menu
    // asks for it: ios-shell.js sets window.__pbwBits. Otherwise the panel's own bytes per second (MB/s).
    const RATE = "export function fmtRate(bps) {\n  if (bps == null) return ['\u2014', ''];\n";
    if (code.split(RATE).length !== 2) throw new Error('main.js: fmtRate is not where the build expects it');
    code = code.replace(RATE, RATE + "  if (window.__pbwBits) {\n    const b = bps * 8;\n"
      + "    if (b >= 1e9) return [(b / 1e9).toFixed(1), 'Gbps'];\n"
      + "    if (b >= 1e6) return [(b / 1e6).toFixed(b >= 1e8 ? 0 : 1), 'Mbps'];\n"
      + "    if (b >= 1e3) return [(b / 1e3).toFixed(0), 'Kbps'];\n"
      + "    return [Math.round(b).toString(), 'bps'];\n  }\n");
    code = 'const __pbRegExp = (source, flags) => { try { return new RegExp(source, flags); } '
      + "catch (_) { return new RegExp(source.replace(/\\(\\?<[!=][^)]*\\)/g, ''), flags); } };\n" + code;
  }
  if (!rel.startsWith('locale-') && rel !== 'i18n.js') {
    const rest = code.replace(LOOKBEHIND.replace('new RegExp', '__pbRegExp'), '').replace(/source\.replace\(.*?\)/, '');
    if (/\(\?<[!=]/.test(rest)) throw new Error(rel + ': a RegExp lookbehind the build does not handle');
  }
  const out = transformSync(code, { target: TARGET, charset: 'utf8', legalComments: 'none', sourcefile: rel, logLevel: 'error' });
  writeFileSync(join(OUT, rel), out.code);
}

// ------------------------------------------------------------------------------------------------ index.html
function buildIndex() {
  let html = readFileSync(join(WWW, 'index.html'), 'utf8');
  const head = `<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="PhoneBox">
<meta name="theme-color" content="#050505">
<meta name="format-detection" content="telephone=no">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" href="favicon.ico">
<link rel="manifest" href="manifest.webmanifest">
<link rel="stylesheet" href="ios-shell.css">
<link rel="stylesheet" href="theme-megadeth.css">
`;
  const scripts = `<script src="/pbw/config.js"></script>
<script src="cq-data.js"></script>
<script src="cq.js"></script>
<script src="ios-shell.js"></script>
`;
  const must = (needle) => { if (html.split(needle).length !== 2) throw new Error('index.html: expected exactly one ' + needle); };
  must('</head>');
  must('<script src="compat.js"></script>');
  html = html.replace('</head>', head + '</head>').replace('<script src="compat.js"></script>', scripts + '<script src="compat.js"></script>');
  writeFileSync(join(OUT, 'index.html'), html);
}

// ------------------------------------------------------------------------------------------------ run
rmSync(OUT, { recursive: true, force: true });
mkdirSync(join(OUT, 'widgets'), { recursive: true });

const files = readdirSync(WWW).filter((f) => f !== 'widgets');
const widgets = readdirSync(join(WWW, 'widgets')).map((f) => 'widgets/' + f);
for (const f of files.filter((f) => f.endsWith('.css'))) await buildCss(f);
for (const f of [...files, ...widgets].filter((f) => f.endsWith('.js'))) buildJs(f);
for (const f of [...files, ...widgets]) {
  if (!/\.(css|js|html)$/.test(f)) copyFileSync(join(WWW, f), join(OUT, f));
}
buildIndex();

writeFileSync(join(OUT, 'cq-data.js'), '// Generated by tools/build.mjs: the panel\'s containers and the size features its rules ask about.\n'
  + 'window.__PB_CQ = ' + JSON.stringify({
    containers: [...containers].map(([selector, kind]) => ({ selector, kind })),
    atoms: [...atoms.values()],
  }, null, 1) + ';\n');
for (const f of readdirSync(SHELL)) copyFileSync(join(SHELL, f), join(OUT, f));
copyFileSync(join(SRC, 'agent', 'PhoneBox.Agent', 'phonebox.ico'), join(OUT, 'favicon.ico'));

let commit = 'unknown';
try { commit = execFileSync('git', ['-C', SRC, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim(); } catch (_) { /* not a checkout */ }
const version = /<Version>([^<]+)<\/Version>/.exec(readFileSync(join(SRC, 'agent', 'PhoneBox.Agent', 'PhoneBox.Agent.csproj'), 'utf8'))?.[1] || 'unknown';
writeFileSync(join(OUT, 'build.json'), JSON.stringify({ upstream: 'https://github.com/ersinkoc/phonebox', commit, version }, null, 1) + '\n');
console.log(`panel built in ${OUT}: PhoneBox ${version} (${commit.slice(0, 10)}), ${containers.size} containers, ${atoms.size} size features`);
