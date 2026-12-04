// Assert the linked-views spec works once Dash has fed it rows.
//
//   node docs/check_linked_views.mjs
//
// tests/test_spec.py checks the spec's shape. This runs it: build_spec() fills
// the template with a synthetic query, Vega-Lite compiles it, and the dataflow
// executes headlessly. Each section below opens a view of its own, so none
// inherits a control or a brush another one moved. Together they fail on the
// things that break silently in a hand-written spec:
//
//   - a time domain of NaN -> NaN, which is what ISO-string times produce;
//   - controls that compile but change nothing on screen;
//   - a map brush that empties a view instead of filtering it, which is what
//     happens when a layer reads its own copy of the data;
//   - a control that rewrites a brush's stored selection.
//
// Versions are pinned to what dash-vega-components 0.11 bundles, since that is
// the renderer this spec ships to. They install into a temporary directory so
// the repo keeps its zero-npm-dependency setup; set VEGA_MODULES to a directory
// that already holds them to skip the install. The basemap is fetched from
// jsdelivr, so this needs network access.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import vm from 'node:vm';

const REPO = fileURLToPath(new URL('..', import.meta.url));
const VEGA = process.env.VEGA || '5.30.0';
const VEGA_LITE = process.env.VEGA_LITE || '5.20.1';
const ROWS = 300;

const GEN = `
import json, sys
import numpy as np, pandas as pd
from earthquake_dashboard.spec import build_spec
n = int(sys.argv[1])
rng = np.random.default_rng(0)
df = pd.DataFrame({
    'place': [f'{i} km SE of Somewhere' for i in range(n)],
    'time': pd.to_datetime(pd.date_range('2026-08-01', periods=n, freq='2h'), utc=True),
    'lat': rng.uniform(-60, 60, n), 'lon': rng.uniform(-180, 180, n),
    'mag': rng.uniform(2, 8, n), 'sig': rng.integers(50, 900, n),
    'depth': rng.uniform(-10, 700, n), 'tsunami': rng.integers(0, 2, n).astype(bool),
    'cdi': rng.uniform(0, 9, n), 'alert': rng.choice(['green', 'yellow', 'orange', 'red'], n, p=[0.7, 0.15, 0.1, 0.05]),
    'felt': rng.integers(0, 400, n), 'mmi': rng.uniform(1, 9, n),
    'url': [f'https://earthquake.usgs.gov/earthquakes/eventpage/x{i}' for i in range(n)],
}).astype({'sig': 'int64'})
# What the loader works out. dyfi_sig runs below zero here, as depth does.
df['mag_sig'] = np.floor(df['mag'] ** 2 * 100 / 6.5 + 0.5)
df['pager_sig'] = df['alert'].map({'red': 2000, 'orange': 1000, 'yellow': 650, 'green': 0}).astype(float)
df['dyfi_sig'] = df['sig'] - np.maximum(df['mag_sig'], df['pager_sig'])
df['is_sig'] = df['sig'] > 600
df.loc[::45, 'mmi'] = np.nan
# USGS rows can lack a value; the chart has to leave such a row out of the view
# that needs it without dropping it from the others.
df.loc[[7, 99], 'time'] = pd.NaT
df.loc[::50, 'depth'] = np.nan
df.loc[::60, 'mag'] = np.nan
fit = {'plots': int(sys.argv[2]), 'hist': int(sys.argv[3])} if len(sys.argv) > 3 else None
print(json.dumps(build_spec(df, plot_width=fit)))
`;

/** The template filled by build_spec() with `n` synthetic quakes. With `fit`,
 *  its map and heatmap add up to fit.plots pixels and its histograms are
 *  fit.hist wide. */
function buildSpec(n = ROWS, fit = null) {
  const out = execFileSync('pixi',
    ['run', '--manifest-path', join(REPO, 'pixi.toml'), 'python', '-c', GEN, String(n), ...(fit ? [String(fit.plots), String(fit.hist)] : [])],
    { cwd: REPO, encoding: 'utf8', maxBuffer: 256 * 1024 * 1024 });
  return JSON.parse(out.split('\n').filter(l => l.startsWith('{')).pop());
}

console.log('building the spec');
const spec = buildSpec();
/** How many of the query's quakes have a value in every one of `columns`. */
const having = (...columns) => spec.datasets.eq.filter(r => columns.every(c => r[c] != null)).length;

let modules = process.env.VEGA_MODULES;
if (!modules) {
  modules = mkdtempSync(join(tmpdir(), 'vl-linked-'));
  console.log(`installing vega@${VEGA} vega-lite@${VEGA_LITE}`);
  execFileSync('npm', ['install', '--silent', '--no-audit', '--no-fund', `vega@${VEGA}`, `vega-lite@${VEGA_LITE}`],
    { cwd: modules, stdio: 'ignore' });
}
const resolve = createRequire(join(modules, 'x.js')).resolve;
const vega = await import(pathToFileURL(resolve('vega')).href);
const vl = await import(pathToFileURL(resolve('vega-lite')).href);

// ---- running the spec ------------------------------------------------------

const warnings = [], errors = [];
const logger = {
  level() { return this; }, info() {}, debug() {},
  warn(m) { warnings.push(String(m)); }, error(m) { errors.push(String(m)); },
};
const compile = s => vl.compile(s, { logger }).spec;

// One download of the basemap, however many views open.
const loader = vega.loader();
const fetched = new Map();
const load = loader.load.bind(loader);
loader.load = (uri, options) => {
  if (!fetched.has(uri)) fetched.set(uri, load(uri, options));
  return fetched.get(uri);
};

/** A fresh view of `compiled`, run once with `signals` set over BASE, or over
 * nothing for the section that checks what the chart opens on. */
async function open(compiled, signals = {}, { asOpened = false } = {}) {
  signals = asOpened ? signals : { ...BASE, ...signals };
  const quiet = { ...logger, warn() {} };
  const view = new vega.View(vega.parse(compiled), { renderer: 'none', loader, logger: quiet });
  // Once before anything is set. A control takes its opening value from the
  // config's DEFAULTS table on the first run, which would undo a value set
  // before it; the page never sets one that early either.
  await view.runAsync();
  for (const [name, value] of Object.entries(signals)) view.signal(name, value);
  await view.runAsync();
  return view;
}

const set = async (view, signals) => {
  for (const [name, value] of Object.entries(signals)) view.signal(name, value);
  await view.runAsync();
};

// ---- reading a view --------------------------------------------------------

function walk(node, visit) {
  visit(node);
  for (const child of node.items || []) walk(child, visit);
}

/** The drawn items of the layer called `name` in the spec. */
function items(view, name) {
  let hit;
  walk(view.scenegraph().root, n => { if (n.marktype && n.name === `${name}_marks`) hit = n; });
  if (!hit) throw new Error(`no layer named ${name}`);
  return hit.items;
}

/** How many quakes the bars or cells of layer `name` stand for. */
const rowsIn = (view, name) =>
  items(view, name).reduce((sum, i) => sum + (i.datum.__count ?? i.datum.n), 0);

/** Every text drawn in `role` under `node`. */
function texts(node, role) {
  const out = [];
  walk(node, n => {
    if (n.marktype === 'text' && n.role === role) for (const i of n.items) out.push(String(i.text));
  });
  return out;
}
const legendTitles = view => texts(view.scenegraph().root, 'legend-title');
/** Every legend as [title, x, y, bottom, item], x and y from the chart's corner. The
 *  points' stand in one column beside the map, the heatmap's two in another
 *  beside the heatmap; a title cannot tell them apart, since both views can
 *  be coloured by the same variable. */
function legendsOf(view) {
  const out = [];
  (function down(mark, ox, oy) {
    for (const item of mark.items || []) {
      const [x, y] = mark.marktype === 'group' ? [ox + (item.x || 0), oy + (item.y || 0)] : [ox, oy];
      if (mark.role === 'legend') out.push([texts(item, 'legend-title')[0], Math.round(x), Math.round(y), item.bounds.y2, item]);
      for (const child of item.items || []) down(child, x, y);
    }
  })(view.scenegraph().root, 0, 0);
  return out;
}
/** The scale called `name`, as the running view holds it: what a mark or a
 *  legend is drawn through. Vega-Lite names a scale after its channel, and
 *  after its view too unless views share it. */
function scaleIn(view, name) {
  let found = null;
  (function find(context) {
    if (context.scales && context.scales[name]) found = context.scales[name].value;
    for (const sub of context.subcontext || []) find(sub);
  })(view._runtime);
  if (!found) throw new Error(`no scale named ${name}`);
  return found;
}
const pointLegends = view => { const all = legendsOf(view), x = Math.min(...all.map(l => l[1])); return all.filter(l => l[1] === x); };
const heatLegends = view => { const all = legendsOf(view), x = Math.min(...all.map(l => l[1])); return all.filter(l => l[1] !== x); };

/** A tick label as a number. Vega prints a negative with a true minus sign. */
const asNumber = label => Number(String(label).replace('−', '-'));

/** The titles and tick labels of the axes of the view called `name`. */
function axes(view, name) {
  let group;
  walk(view.scenegraph().root, n => { if (n.marktype === 'group' && n.name === `${name}_group`) group = n; });
  if (!group) throw new Error(`no view named ${name}`);
  // A log axis is handed every round tick there is and blanks the ones outside its range.
  return { titles: texts(group, 'axis-title'), labels: texts(group, 'axis-label').filter(l => l !== '') };
}

/** What one axis of the view called `name` draws: the values at its visible
 *  ticks and grid lines, and its visible labels. `orient` is bottom or left. */
function axisOf(view, name, orient) {
  let group;
  walk(view.scenegraph().root, n => { if (n.marktype === 'group' && n.name === `${name}_group`) group = n; });
  const out = { ticks: [], grid: [], labels: [], hidden: 0 };
  walk(group, n => {
    if (n.role !== 'axis') return;
    for (const axis of n.items) {
      if (axis.orient !== orient) continue;
      walk(axis, m => {
        const into = { 'axis-tick': out.ticks, 'axis-grid': out.grid }[m.role];
        if (into) for (const i of m.items) { if (i.opacity === 0) out.hidden++; else into.push(i.datum.value); }
        if (m.role === 'axis-label') for (const i of m.items) if (i.opacity !== 0 && i.text !== '') out.labels.push(String(i.text));
      });
    }
  });
  return out;
}

// ---- the ends of an axis's range ----------------------------------------
// An axis that labels both ends of its range (each of the heatmap's, and a
// histogram's with Log X): the template's rule, in the template's numbers but
// for the width of a character, which BASE sets to what Vega takes it to be here.
const LABEL_CHAR_PX = 8, LABEL_SEP = 4, LABEL_GAP_Y = 14;

/** Each value an axis of view `name` was handed: where it stands along the
 *  axis, its label's text and whether Vega thinned the label, and whether its
 *  tick and grid line are drawn. */
function axisMarks(view, name, orient) {
  let group;
  walk(view.scenegraph().root, n => { if (n.marktype === 'group' && n.name === `${name}_group`) group = n; });
  // Vega-Lite draws an axis's grid lines as an axis of their own, with its
  // own copy of each value: so each is matched by its value.
  const byValue = new Map(), across = orient === 'bottom' || orient === 'top';
  walk(group, n => {
    if (n.role !== 'axis') return;
    for (const axis of n.items) {
      if (axis.orient !== orient) continue;
      walk(axis, m => {
        if (!['axis-tick', 'axis-grid', 'axis-label'].includes(m.role)) return;
        for (const i of m.items) {
          const at = byValue.get(i.datum.value) || { value: i.datum.value };
          byValue.set(i.datum.value, at);
          if (m.role === 'axis-label') Object.assign(at, { text: String(i.text), thinned: i.opacity === 0, pos: across ? i.x : i.y });
          else at[m.role === 'axis-tick' ? 'tick' : 'grid'] = i.opacity !== 0;
        }
      });
    }
  });
  const marks = [...byValue.values()];
  const unlabelled = marks.filter(m => m.text === undefined);
  if (unlabelled.length) throw new Error(`the ${orient} axis of ${name} draws ${unlabelled.length} values with no label item, the first ${unlabelled[0].value}`);
  return marks;
}

/** How far along the axis a label stands from where its axis's range starts. */
const along = (mark, orient, size) => (orient === 'left' ? size - mark.pos : mark.pos);
/** A label's text as a number: d3 writes thousands with commas and a minus as U+2212. */
const readNumber = text => asNumber(text.replace(/,/g, ''));
/** Whether `text` is how an axis writes the value `want`: to the figures it keeps. */
const writes = (text, want) => {
  const read = readNumber(text), size = Math.abs(want);
  return Math.abs(read - want) <= Math.max(size >= 100 ? 0.5 : size >= 10 ? 0.05 : 0.005, 6e-4 * size);
};
/** A time as the heatmap's axes write it, in the format the axis chose. */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const dated = (ms, format) => {
  const d = new Date(ms), two = k => String(k).padStart(2, '0'), month = MONTHS[d.getUTCMonth()];
  return format === '%b %Y' ? `${month} ${d.getUTCFullYear()}`
    : format === '%b %d %H:%M' ? `${month} ${two(d.getUTCDate())} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}` : `${month} ${two(d.getUTCDate())}`;
};

/** What is wrong with how the axis `orient` of view `name`, `size` px long,
 *  labels the ends of a range from `lo` to `hi`. The label at each end must
 *  read that end and must not be thinned; one inside must stand clear of both
 *  ends' labels by the rule; a label is written where, and only where, its
 *  tick and grid line are drawn; and, given the round values in the range,
 *  every label inside reads one of them and every one left bare stands too
 *  near an end. `time` names a time axis's format; `at` places a round value
 *  where the axis was handed it, by default in the logarithm's own units. */
function endsHeld(view, name, orient, size, [lo, hi], { round = null, time = null, at = r => (r < 0 ? -1 : 1) * Math.log(1 + Math.abs(r)) } = {}) {
  const problems = [], marks = axisMarks(view, name, orient);
  const written = marks.filter(m => m.text !== ''), shown = written.filter(m => !m.thinned);
  shown.sort((a, b) => along(a, orient, size) - along(b, orient, size));
  if (shown.length < 2) return [`only ${shown.map(m => m.text).join(' ')} is shown`];
  const [first, last] = [shown[0], shown.at(-1)];
  const reads = (m, want) => (time ? m.text === dated(want, time) : writes(m.text, want));
  if (Math.abs(along(first, orient, size)) > 0.5 || !reads(first, lo)) problems.push(`its first label reads ${first.text} at ${along(first, orient, size).toFixed(1)} px, not ${time ? dated(lo, time) : lo} at 0`);
  if (Math.abs(along(last, orient, size) - size) > 0.5 || !reads(last, hi)) problems.push(`its last label reads ${last.text} at ${along(last, orient, size).toFixed(1)} px, not ${time ? dated(hi, time) : hi} at ${size}`);
  const room = (m, end) => (orient === 'left' ? LABEL_GAP_Y : (end.text.length + m.text.length / 2) * LABEL_CHAR_PX + LABEL_SEP);
  const crowds = (m, text) => {
    const x = along(m, orient, size), probe = { ...m, text };
    return x < room(probe, first) || size - x < room(probe, last);
  };
  for (const m of written) {
    if (m === first || m === last) continue;
    if (crowds(m, m.text)) problems.push(`${m.text} stands ${along(m, orient, size).toFixed(1)} px along, too near an end's label`);
    if (round && !round.some(r => writes(m.text, r))) problems.push(`${m.text} is not a round value in its range`);
  }
  for (const m of marks) if ((m.text !== '') !== !!m.tick || !!m.tick !== !!m.grid) problems.push(`the value at ${along(m, orient, size).toFixed(1)} px is labelled "${m.text}" with its tick ${m.tick ? 'drawn' : 'hidden'} and its grid line ${m.grid ? 'drawn' : 'hidden'}`);
  if (round) {
    const bare = round.filter(r => r > lo && r < hi && !written.some(m => writes(m.text, r)));
    for (const r of bare) {
      const m = marks.find(k => k.text === '' && Math.abs(k.value - at(r)) < 1e-9);
      const text = Math.abs(r).toLocaleString('en-US');
      if (m && !crowds(m, r < 0 ? `-${text}` : text)) problems.push(`the round value ${r} is left bare ${along(m, orient, size).toFixed(1)} px along, clear of both ends`);
    }
  }
  return problems;
}

/** The compiled spec's layer names, and the dataset each one's marks read. */
function layersOf(compiled) {
  const found = {};
  (function scan(group) {
    for (const m of group.marks || []) {
      if (m.name?.endsWith('_marks') && m.from?.data) found[m.name.slice(0, -'_marks'.length)] = m.from.data;
      if (m.type === 'group') scan(m);
    }
  })(compiled);
  return found;
}

// ---- brushing --------------------------------------------------------------
// A brush's own signals live inside its view and cannot be reached from here,
// so these write the selection store the brush would have written.

/** An interval brush from `lo` to `hi` on `field`. */
const setBrush = (view, param, unit, field, lo, hi) =>
  view.data(`${param}_store`, [{ unit, fields: [{ field, channel: 'x', type: 'R' }], values: [[lo, hi]] }]);

/** A map brush over the western half of the points on screen. */
function setMapBrush(view, compiled) {
  const points = view.data(layersOf(compiled).map_points);
  const lons = points.map(r => r.lon).sort((a, b) => a - b);
  const cut = lons[Math.floor(lons.length / 2)];
  const chosen = points.filter(r => r.lon <= cut).sort((a, b) => a._vgsid_ - b._vgsid_);
  view.data('BRUSH_MAP_store', chosen);
  return [chosen.length, points.length];
}

/** Where a control opens: its entry in the config's DEFAULTS table. */
const opensAt = param => spec.config.params.find(p => p.name === 'DEFAULTS').value[param.name];

/** A legal value for a bound param that is not the one it has. */
function anotherValue(param) {
  const { bind } = param, value = opensAt(param);
  if (bind.input === 'select') return bind.options.find(o => o !== value);
  if (bind.input === 'range') return value !== bind.min ? bind.min : bind.max;
  if (bind.input === 'checkbox') return !value;
  return '#123456'; // a colour input
}

// ---- the checks ------------------------------------------------------------

const failures = [];
const say = line => console.log(`  ${line}`);
const fail = line => { failures.push(line); };
const compiled = compile(spec);
const layers = layersOf(compiled);
const FILTERED = Object.keys(layers).filter(n => n.endsWith('_filtered'));
const ALL = Object.keys(layers).filter(n => n.endsWith('_all'));
// Every point on screen, so a count of rows is a count of the whole query.
// A flat map with every quake in view...
const CAMERA = { PROJECTION: 'equirectangular', rotate0_deg: 0, rotate1_deg: 0, rotate2_deg: 0 };
// ...and picks the sections below can reason about: a colour variable no
// quake lacks, on a scheme that brightens all the way up, and a yes-or-no fill.
// What the chart opens on is the template's business, and has its own section.
const FLAT = { ...CAMERA, COLOR_VAR: 'sig', HEAT_COLOR: 'sig', COLOR_SCHEME: 'magma', OPACITY_VAR: 'mag', SHAPE_VAR: 'tsunami', FILL_VAR: 'is_sig' };
// Under every section's own settings, the picks those sections were written
// against, where the chart opened until Jonathan's defaults of 2026-11-30. A
// section about behaviour then reads the same whatever the chart opens on.
// And here, with no fonts, Vega takes a text to be 0.8 of its font size wide
// a character, 8 px for an axis label, where a browser draws these monospace
// ones 6.03 px wide: the rule that keeps a label clear of an end's is told the
// wider figure, as a browser is told 6.5. check_export holds it to a browser.
const BASE = { HIST2: 'mag', HIST3: 'depth', HEAT_X: 'time', HEAT_Y: 'depth', HEAT_X_LOG: false,
  HEAT_Y_LOG: false, HEAT_COLOR: 'mmi', CELL_METRIC: 'mean', HEAT_EXP_LOG: 0, COLOR_VAR: 'mmi',
  OPACITY_VAR: 'cdi', FILL_VAR: 'sig', FILTERED_OPACITY: 0.5, LABEL_CHAR_PX: 8 };

console.log(`\nvega-lite ${vl.version}, ${ROWS} rows`);

{ // Histogram 1 opens on time, and its domain is a real range.
  const view = await open(compiled);
  const [t0, t1] = view.signal('hist1Extent').map(d => +d);
  const iso = t => (Number.isFinite(t) ? new Date(t).toISOString() : t);
  say(`time domain: ${iso(t0)} -> ${iso(t1)}`);
  if (view.signal('HIST1') !== 'time') fail('histogram 1 does not open on time');
  if (!Number.isFinite(t0) || !Number.isFinite(t1)) fail('the time domain is not a finite range');
}

{ // Each camera control moves the map. Bars and points are SVG paths too, so
  // this reads the land layer's alone.
  const view = await open(compiled);
  const land = async () => {
    const group = (await view.toSVG()).match(/<g class="[^"]*\bland_marks\b[^"]*"[^>]*>(.*?)<\/g>/s);
    return group ? [...group[1].matchAll(/<path[^>]*\bd="([^"]*)"/g)].map(m => m[1]) : [];
  };
  let last = await land();
  for (const [name, value] of [['rotate0_deg', 60], ['rotate0_min', 30], ['zoom_log', 2.6], ['PROJECTION', 'mercator']]) {
    await set(view, { [name]: value });
    const now = await land();
    // Countries on the far side are empty paths before and after.
    const drawn = now.filter((p, i) => p || last[i]).length;
    const redrawn = now.reduce((n, p, i) => n + (p !== last[i] ? 1 : 0), 0);
    say(`${name}: ${redrawn} of ${drawn} countries redrawn`);
    if (!drawn || redrawn < drawn / 2) fail(`${name} did not move the map`);
    last = now;
  }
  // The camera turns by degrees plus minutes.
  if (view.signal('rotate0') !== 60.5) fail(`60 degrees and 30 minutes of spin turn the globe ${view.signal('rotate0')} degrees`);
}

{ // A map brush filters every coloured layer and empties none.
  const view = await open(compiled, FLAT);
  const count = () => Object.fromEntries([...FILTERED, ...ALL].map(n => [n, rowsIn(view, n)]));
  const before = count();
  const [chosen, of] = setMapBrush(view, compiled);
  await view.runAsync();
  const after = count();
  say(`map brush on ${chosen} of ${of} points, ${FILTERED.length} coloured layers:`);
  for (const name of [...FILTERED, ...ALL]) {
    const [b, a] = [before[name], after[name]];
    say(`  ${name.padEnd(15)} ${String(b).padStart(5)} -> ${String(a).padStart(5)}`);
    if (b > 0 && a === 0) fail(`${name} emptied under the map brush (${b} -> 0)`);
    else if (FILTERED.includes(name) && !(a < b)) fail(`${name} did not filter under the map brush`);
    else if (ALL.includes(name) && a !== b) fail(`${name} is a grey total, yet the map brush changed it`);
  }
}

{ // No control rewrites a brush's stored selection. This cannot see a drawn
  // brush shift because its axis rescaled; the fixed domain under each brush,
  // pinned in tests/test_spec.py, and a look in a browser cover that.
  const view = await open(compiled, FLAT);
  setMapBrush(view, compiled);
  setBrush(view, 'BRUSH_HIST1', 'hist1_brush', 'hist1_norm', 0.25, 0.75);
  setBrush(view, 'BRUSH_HIST2', 'hist2_brush', 'hist2_norm', 0.2, 0.7);
  setBrush(view, 'BRUSH_HIST3', 'hist3_brush', 'hist3_norm', 0.1, 0.9);
  await view.runAsync();
  const stores = compiled.data.map(d => d.name).filter(n => n.endsWith('_store'));
  const held = () => JSON.stringify(stores.map(s => view.data(s).map(t => t._vgsid_ ?? t.values)));
  const before = held();
  if (view.data(stores[0]).length === 0 || stores.some(s => view.data(s).length === 0))
    fail('the brush-survival check left a brush unset');
  const bound = spec.params.filter(p => p.bind);
  const culprits = [];
  // Under "pad" autosizing a control can change how wide the chart draws, by
  // relabelling an axis or a legend. The page must not answer that with a
  // redraw (see chart_fit.js); this says which controls do it, for the record.
  const drawnWidth = async () => parseFloat((await view.toSVG()).match(/<svg[^>]*\bwidth="([\d.]+)"/)[1]);
  let width = await drawnWidth();
  const resizers = [];
  for (const param of bound) {
    await set(view, { [param.name]: anotherValue(param) });
    if (held() !== before) culprits.push(param.name);
    const now = await drawnWidth();
    if (Math.abs(now - width) > 8) resizers.push(`${param.name} ${now > width ? '+' : ''}${(now - width).toFixed(0)}`);
    width = now;
  }
  say(`controls that change the chart's drawn width by more than 8 px: ${resizers.join(', ') || 'none'}`);
  // The chart keeps the size it was first drawn at, and the page places its
  // controls from where the plots were. So no picker may move a plot: not by
  // a taller legend pushing the histograms down, nor a wider one the heatmap.
  // Each plot's own corner, not its bounds: an axis may grow into its margin.
  const spots = () => {
    const out = [];
    (function down(mark, ox, oy) {
      for (const item of mark.items || []) {
        const [x, y] = mark.marktype === 'group' ? [ox + (item.x || 0), oy + (item.y || 0)] : [ox, oy];
        if (mark.marktype === 'group' && /^(map|heat|hist[123])_view_group$/.test(mark.name || '')) out.push(`${mark.name} ${x.toFixed(0)},${y.toFixed(0)}`);
        for (const child of item.items || []) down(child, x, y);
      }
    })(view.scenegraph().root, 0, 0);
    return out.join(' | ');
  };
  // The point legends' column, from its top to the bottom of the lowest: it
  // has to end above the histograms, 560 px below the top of the map.
  const legendsBottom = () => Math.max(...pointLegends(view).map(l => l[3]));
  let tallest = 0;
  const movers = [];
  for (const param of bound.filter(p => p.bind.input === 'select' && p.name !== 'PROJECTION')) {
    const home = opensAt(param);
    for (const option of param.bind.options) {
      await set(view, { [param.name]: home });
      const was = spots();
      await set(view, { [param.name]: option });
      if (spots() !== was) movers.push(`${param.name} = ${option}`);
      tallest = Math.max(tallest, legendsBottom());
    }
    await set(view, { [param.name]: home });
  }
  if (movers.length) fail(`these picks moved a plot: ${movers.join(', ')}`);
  if (!(tallest > 300 && tallest < 540)) fail(`the point legends reach ${tallest.toFixed(0)} px down; the histograms start at 560`);
  say(`no option of ${bound.filter(p => p.bind.input === 'select' && p.name !== 'PROJECTION').length} dropdowns moves a plot; the point legends reach ${tallest.toFixed(0)} px down at most`);
  say(`${bound.length} controls moved with ${stores.length} brushes set: ` +
      (culprits.length ? `${culprits.join(', ')} changed a brush` : 'every brush kept its selection'));
  for (const name of culprits) fail(`moving ${name} changed a brush's selection`);
}

{ // A quake with no value for the picked size, colour or opacity is still on
  // the map. Vega-Lite drops a mark whose field is null unless the spec gives
  // it something to draw.
  const view = await open(compiled, FLAT);
  const points = () => items(view, 'map_points');
  const drawn = [];
  for (const signals of [{}, { SIZE_VAR: 'depth' }, { OPACITY_VAR: 'depth' }, { COLOR_VAR: 'depth' }, { COLOR_VAR: 'mag' }]) {
    await set(view, signals);
    drawn.push(points().length);
    if (points().length !== ROWS) fail(`${JSON.stringify(signals)} left ${points().length} of ${ROWS} quakes on the map`);
  }
  // Colour is by magnitude now: a quake without one is grey, the rest coloured.
  const grey = points().filter(i => i.fill === 'grey');
  if (grey.length !== ROWS - having('mag') || grey.some(i => i.datum.mag != null))
    fail(`${grey.length} points are grey when colouring by magnitude; ${ROWS - having('mag')} quakes lack one`);
  say(`blank values: ${drawn.join(', ')} of ${ROWS} quakes drawn as the pickers move; ${grey.length} with no magnitude drawn grey`);
}

{ // The time histogram: equal slices, as many as its slider says.
  const view = await open(compiled, FLAT);
  const bars = () => items(view, 'hist1_all');
  const dated = having('time');
  const seen = [];
  for (const bins of [32, 8, 1]) {
    await set(view, { hist1_bins: bins });
    seen.push(bars().length);
    if (bars().length > bins) fail(`${bins} time bins drew ${bars().length} bars`);
    if (rowsIn(view, 'hist1_all') !== dated)
      fail(`${bins} time bins: the bars hold ${rowsIn(view, 'hist1_all')} quakes, not the ${dated} that have a time`);
    // A quake with no time is left out, not drawn before the axis starts.
    if (bars().some(b => !(b.x >= 0))) fail(`${bins} time bins: a bar starts left of the axis`);
  }
  say(`time bins 32, 8, 1: ${seen.join(', ')} bars over ${dated} dated quakes`);
  if (!(seen[1] < seen[0])) fail('fewer time bins did not draw fewer bars');
  if (seen[2] !== 1) fail(`one time bin drew ${seen[2]} bars`);
}

{ // The point pickers: each changes what it says it does, and nothing fades out.
  const view = await open(compiled, FLAT);
  const points = () => items(view, 'map_points');
  const column = key => JSON.stringify(points().map(i => i[key]));
  const faintest = () => Math.min(...points().map(i => i.opacity));
  const moved = [];
  const expect = async (signals, key, what) => {
    const before = column(key);
    await set(view, signals);
    if (column(key) === before) fail(`${Object.keys(signals)[0]} did not change point ${what}`);
    else moved.push(Object.keys(signals)[0]);
    if (faintest() < view.signal('OPACITY_MIN') - 1e-9) fail(`a point's opacity fell to ${faintest()}, below the ${view.signal('OPACITY_MIN')} floor`);
  };
  const titles = pointLegends(view).map(l => l[0]);
  if (!titles.includes('Significance')) fail(`no legend is titled Significance: ${titles.join(' | ')}`);
  await expect({ COLOR_VAR: 'depth' }, 'fill', 'colour');
  const retitled = pointLegends(view).map(l => l[0]);
  if (retitled.includes('Significance') || !retitled.includes('Depth (km)'))
    fail(`colouring by depth left the legends titled ${retitled.join(' | ')}`);
  await expect({ SIZE_VAR: 'sig' }, 'size', 'size');
  await expect({ SIZE_EXP_LOG: 0.5 }, 'size', 'size');
  await expect({ OPACITY_VAR: 'depth' }, 'opacity', 'opacity');
  await expect({ COLOR_EXP_LOG: 0.5 }, 'fill', 'colour');
  await expect({ OPACITY_EXP_LOG: 0.5 }, 'opacity', 'opacity');
  // Contrast means the same thing whatever drives the channel: as it falls,
  // the middling quake gains size, brightness and opacity. A pow scale works
  // outward from zero, and depth is handed over as a negative, so for depth
  // alone the slider ran backwards.
  //
  // At a contrast of zero there is no contrast: every point is drawn alike,
  // whatever its value. A pow scale with an exponent of exactly 0 does that by
  // itself, drawing everything at the middle of its range.
  //
  // The slider holds the contrast's logarithm, from -1 to 1, and no power of
  // ten is zero. A box beside it is what sets the contrast to 0, wherever the
  // slider stands.
  for (const exp of ['SIZE_EXP', 'COLOR_EXP', 'OPACITY_EXP']) {
    const slider = spec.params.find(p => p.name === `${exp}_LOG`), box = spec.params.find(p => p.name === `${exp}_OFF`);
    if (!slider || !box) { fail(`${exp} has no ${slider ? 'box' : 'slider'}`); continue; }
    const { min, max, step } = slider.bind;
    if (min !== -1 || max !== 1 || step !== 0.1) fail(`${exp}'s slider runs from ${min} to ${max} by ${step}`);
    for (const at of [min, -0.5, 0, 0.3, max]) {
      await set(view, { [`${exp}_LOG`]: at });
      if (Math.abs(view.signal(exp) - 10 ** at) > 1e-12) fail(`${exp}'s slider at ${at} gives a contrast of ${view.signal(exp)}, not ${10 ** at}`);
      if (points().length !== ROWS || points().some(p => !Number.isFinite(p.size) || !Number.isFinite(p.opacity))) fail(`${exp}'s slider at ${at} left a quake undrawn`);
      await set(view, { [`${exp}_OFF`]: true });
      if (view.signal(exp) !== 0) fail(`${exp}'s box ticked with the slider at ${at} gives a contrast of ${view.signal(exp)}, not 0`);
      await set(view, { [`${exp}_OFF`]: false });
      if (Math.abs(view.signal(exp) - 10 ** at) > 1e-12) fail(`${exp}'s box unticked leaves a contrast of ${view.signal(exp)}, not the slider's ${10 ** at}`);
    }
    await set(view, { [`${exp}_LOG`]: 0 });
  }
  const brightness = fill => { const m = /rgb\((\d+), (\d+), (\d+)\)/.exec(fill); return m ? 0.2126 * m[1] + 0.7152 * m[2] + 0.0722 * m[3] : NaN; };
  const flat = {};
  for (const [exp, picker, read, what, raw] of [['SIZE_EXP', 'SIZE_VAR', i => i.size, 'size', i => i.size], ['COLOR_EXP', 'COLOR_VAR', i => brightness(i.fill), 'brightness', i => i.fill], ['OPACITY_EXP', 'OPACITY_VAR', i => i.opacity, 'opacity', i => i.opacity]]) {
    const offered = spec.params.find(p => p.name === picker).bind.options;
    if (offered.length !== 9 || offered.includes('lat') || offered.includes('lon')) fail(`${picker} offers ${offered.join(', ')}`);
    for (const variable of offered) {
      await set(view, { [picker]: variable });
      if (points().length !== ROWS || points().some(p => !Number.isFinite(read(p)) && p.datum[variable] != null))
        fail(`${picker} = ${variable} left a quake without ${what}`);
      const ranked = points().map((p, i) => [p.datum[variable], i]).filter(r => r[0] != null).sort((a, b) => a[0] - b[0]);
      const middle = ranked[Math.floor(ranked.length / 2)][1];
      const seen = [];
      for (const contrast of [1, 0.3, 0.1]) { await set(view, { [`${exp}_LOG`]: Math.log10(contrast) }); seen.push(read(points()[middle])); }
      // Where the values run on. Most quakes have a pager_sig of 0, the
      // bottom of the scale, and that stays put whatever the contrast.
      if (variable !== 'pager_sig' && !(seen[0] < seen[1] && seen[1] < seen[2]))
        fail(`${exp} by ${variable}: the middling quake's ${what} goes ${seen.map(v => v.toFixed(2)).join(' -> ')} as contrast falls from 1 to 0.1`);
      await set(view, { [`${exp}_OFF`]: true });
      // A quake with no value to colour by stays grey; the rest are one colour.
      const drawn = points().filter(p => what !== 'brightness' || p.datum[variable] != null).map(raw);
      const kinds = [...new Set(drawn.map(v => typeof v === 'number' ? v.toFixed(9) : v))];
      if (points().length !== ROWS || drawn.some(v => v == null || Number.isNaN(v))) fail(`${exp} = 0 by ${variable} left a point without ${what}`);
      if (kinds.length !== 1) fail(`${exp} = 0 by ${variable}: the points have ${kinds.length} different ${what === 'brightness' ? 'colours' : what + 's'} (${kinds.slice(0, 3).join(', ')}…), not one`);
      flat[what] = kinds[0];
      await set(view, { [`${exp}_OFF`]: false, [`${exp}_LOG`]: 0 });
    }
  }
  { // The colour floor: how far down its scheme the colour scale starts. It
    // opens at 0, the whole scheme (at 0.2, leaving out the darkest fifth,
    // until 2026-11-30); lower, the lowest quake is darker, further up it is
    // lighter, and at 1 every quake has one colour.
    const floor = spec.params.find(p => p.name === 'COLOR_MIN');
    if (!floor) fail('there is no colour floor');
    else {
      if (opensAt(floor) !== 0 || floor.bind.min !== 0 || floor.bind.max !== 1 || floor.bind.step !== 0.01) fail(`the colour floor opens at ${opensAt(floor)} and runs from ${floor.bind.min} to ${floor.bind.max} by ${floor.bind.step}`);
      const shades = () => points().map(p => brightness(p.fill)).filter(Number.isFinite);
      const seen = {};
      await set(view, { COLOR_VAR: 'mag', COLOR_SCHEME: 'magma' });
      for (const at of [0.2, 0, 0.6, 1]) {
        await set(view, { COLOR_MIN: at });
        if (points().length !== ROWS || !shades().length) fail(`a colour floor of ${at} left no quake coloured`);
        seen[at] = { darkest: Math.min(...shades()), kinds: new Set(shades().map(s => s.toFixed(3))).size };
      }
      if (!(seen[0].darkest < seen[0.2].darkest && seen[0.2].darkest < seen[0.6].darkest))
        fail(`the darkest quake's brightness is ${seen[0].darkest.toFixed(1)}, ${seen[0.2].darkest.toFixed(1)} and ${seen[0.6].darkest.toFixed(1)} at a colour floor of 0, 0.2 and 0.6: it should rise`);
      if (seen[1].kinds !== 1 || seen[0.2].kinds < 2) fail(`at a colour floor of 1 the quakes have ${seen[1].kinds} colours, and ${seen[0.2].kinds} at 0.2`);
      await set(view, { COLOR_MIN: opensAt(floor) });
      say(`colour floor: the darkest quake's brightness is ${seen[0].darkest.toFixed(1)} at 0, ${seen[0.2].darkest.toFixed(1)} at 0.2 and ${seen[0.6].darkest.toFixed(1)} at 0.6; one colour at 1`);
    }
  }
  { // With a contrast off its scale puts every legend tick in one place. No
    // two labels a reader can see may be drawn there, whatever the variable.
    const overprinted = () => {
      const hits = [];
      for (const [title, , , , legend] of pointLegends(view)) {
        const seen = new Map();
        // Where each label is in the legend, not in the entry that holds it:
        // a symbol legend's entries are groups, each with its own corner.
        (function down(mark, ox, oy) {
          for (const i of mark.items || []) {
            const [x, y] = [ox + (i.x || 0), oy + (i.y || 0)];
            if (mark.marktype === 'text' && mark.role === 'legend-label' && String(i.text ?? '').trim() && i.opacity !== 0) {
              const at = `${Math.round(x)},${Math.round(y)}`;
              if (seen.has(at)) hits.push(`${title}: "${seen.get(at)}" over "${i.text}"`); else seen.set(at, i.text);
            }
            if (mark.marktype === 'group') for (const child of i.items || []) down(child, x, y);
          }
        })({ marktype: 'group', items: [{ items: legend.items }] }, 0, 0);
      }
      return hits;
    };
    const legible = () => pointLegends(view).reduce((n, l) => n + texts(l[4], 'legend-label').filter(t => t.trim()).length, 0);
    let tried = 0;
    for (const [exp, picker] of [['SIZE_EXP', 'SIZE_VAR'], ['COLOR_EXP', 'COLOR_VAR'], ['OPACITY_EXP', 'OPACITY_VAR']]) {
      for (const variable of spec.params.find(p => p.name === picker).bind.options) {
        await set(view, { [picker]: variable, [`${exp}_OFF`]: false });
        const open = legible();
        if (overprinted().length) fail(`${picker} = ${variable}: legend labels are drawn over each other: ${overprinted().join('; ')}`);
        await set(view, { [`${exp}_OFF`]: true });
        if (overprinted().length) fail(`${exp}_OFF ticked by ${variable}: legend labels are drawn over each other: ${overprinted().join('; ')}`);
        await set(view, { [`${exp}_OFF`]: false });
        if (legible() !== open) fail(`${exp}_OFF unticked by ${variable}: the legends have ${legible()} labels, where there were ${open}`);
        tried++;
      }
    }
    say(`no legend label is drawn over another with a contrast off: ${tried} variables tried`);
  }
  { // Nor with a contrast on, however strong. A high power squeezes a colour
    // legend's ticks to one end of its bar, and Vega, thinning the labels,
    // always kept the first and the last, whether or not they still fit. It
    // showed when the top round number is well under the largest value: felt
    // reports ran 0 to 14,818 in the catalogue, ticked at 0, 5,000 and 10,000,
    // and at the top of the slider "0" was printed on "10,000". So here one
    // quake is felt by nobody and one by 14,818, where the rest stop under 400.
    //
    // And again with 13,240 at the top. The label at the very bottom of a bar
    // is not centred on its tick but stood on it, 5 px higher, so a second
    // label 6 to 8% of the way up still met it: "10,000" resting on "0".
    // Two labels a reader can see whose boxes share any ground. Their boxes,
    // not their anchors: a label at the end of a bar is not drawn where one in
    // the middle is.
    const crowded = legend => {
      const hits = [];
      walk(legend, mark => {
        if (!(mark.marktype === 'text' && mark.role === 'legend-label')) return;
        const seen = mark.items.filter(i => String(i.text ?? '').trim() && i.opacity !== 0);
        seen.forEach((a, n) => seen.slice(n + 1).forEach(b => {
          const [across, down] = [Math.min(a.bounds.x2, b.bounds.x2) - Math.max(a.bounds.x1, b.bounds.x1), Math.min(a.bounds.y2, b.bounds.y2) - Math.max(a.bounds.y1, b.bounds.y1)];
          if (across > 0.5 && down > 0.5) hits.push(`"${a.text}" and "${b.text}" share ${down.toFixed(1)} px of height`);
        }));
      });
      return hits;
    };
    // Which labels a colour legend shows is the template's to say. Vega's own
    // thinning kept every other label and the last, and at a strong contrast
    // left as few as one: felt reports at a slider of 1 read "0" alone. So each
    // colour legend is given its values -- d3's round numbers, or the range's
    // two ends where d3 gives fewer than three, as Vega would have them -- and
    // thins them itself, from the bottom of the bar up: a label shows if its
    // box clears the box of the last label shown below it by LEGEND_GAP. Where
    // fewer than three round numbers show, the bar's middle and top are added
    // and always show, and a round number shows only where it also clears the
    // next of them above it. This holds what the template worked out to what
    // Vega drew: the places to the bit, the boxes apart, three labels or more
    // wherever the range has a span, every label left out for a cause, the
    // middle and top added only when needed, and nothing with the box ticked.
    const constant = (name, measured) => {
      const param = spec.config.params.find(p => p.name === name);
      if (!param) fail(`the config names no ${name}; going on with ${measured}`);
      return param ? param.value : measured;
    };
    const [BAR, LABEL, GAP, SLACK] = [['LEGEND_BAR', 200], ['LEGEND_LABEL', 10], ['LEGEND_GAP', 1], ['LEGEND_MID_SLACK', 0.1]]
      .map(([name, measured]) => constant(name, measured));
    const box = (i, size) => i.baseline === 'top' ? [i.y, i.y + size] : i.baseline === 'bottom' ? [i.y - size, i.y] : [i.y - size / 2, i.y + size / 2];
    const visible = i => String(i.text ?? '').trim() !== '' && i.opacity !== 0;
    const ruled = (view, legend, prefix, off, shift, time) => {
      const problems = [];
      let bar = null, labels = [];
      walk(legend, n => {
        if (n.role === 'legend-gradient') bar = n.items[0];
        if (n.marktype === 'text' && n.role === 'legend-label') labels = n.items;
      });
      if (!bar) return problems;
      if (Math.abs(bar.height - BAR) > 1e-9) problems.push(`the bar is ${bar.height} px long, not LEGEND_BAR`);
      const read = name => { try { return view.signal(prefix + name); } catch { return undefined; } };
      const [count, cand, perc, flat, midPerc] = ['Candidates', 'Cand', 'Perc', 'Flat', 'MidPerc'].map(read);
      if (count === undefined) return [`the template works out no ${prefix}Candidates`];
      for (const i of labels) {
        const k = i.datum.index, worked = k < count ? perc[k] : k === count ? midPerc : 1;
        if (i.fontSize !== LABEL) problems.push(`"${i.datum.label}" is ${i.fontSize} px, not LEGEND_LABEL`);
        if (!Object.is(i.datum.perc, worked)) problems.push(`label ${k}, "${i.datum.label}", is at ${i.datum.perc} of the bar, where the template worked out ${worked}`);
        if (k < count && !Object.is(i.datum.value, cand[k])) problems.push(`label ${k} is ${i.datum.value}, where the template has ${cand[k]}`);
        if (visible(i) && (Math.abs(i.bounds.y1 - box(i, LABEL)[0]) > 0.01 || Math.abs(i.bounds.y2 - box(i, LABEL)[1]) > 0.01))
          problems.push(`"${i.text}" is drawn at ${i.bounds.y1}..${i.bounds.y2}, not where its place puts it`);
      }
      const shown = labels.filter(visible).sort((a, b) => a.datum.perc - b.datum.perc);
      if (view.signal(off)) return [...problems, ...shown.map(i => `"${i.text}" is shown with ${off} ticked`)];
      for (let n = 1; n < shown.length; n++) {
        const room = box(shown[n - 1], LABEL)[0] - box(shown[n], LABEL)[1];
        if (room < GAP - 1e-9) problems.push(`"${shown[n].text}" stands ${room.toFixed(2)} px from "${shown[n - 1].text}" below it`);
      }
      if (count >= 2 && !flat && shown.length < 3) problems.push(`only ${shown.length} labels show on a range with a span: ${shown.map(i => `"${i.text}"`).join(', ')}`);
      // The rule again, on Vega's own labels.
      const finite = labels.filter(i => Number.isFinite(i.datum.value)).sort((a, b) => a.datum.perc - b.datum.perc);
      const added = finite.filter(i => i.datum.index >= count);
      let last = Infinity, alone = 0;
      for (const i of finite.filter(j => j.datum.index < count)) { const [top, bottom] = box(i, LABEL); if (last - bottom >= GAP) { alone++; last = top; } }
      const wanted = !flat && count >= 2 && alone < 3;
      if (wanted !== (added.length > 0)) problems.push(`the round numbers alone show ${alone}, and ${added.length} labels are added`);
      if (added.length && added.length !== 2) problems.push(`${added.length} labels are added, not the middle and the top`);
      last = Infinity;
      const expected = new Set();
      finite.forEach((i, n) => {
        const [top, bottom] = box(i, LABEL), fixed = i.datum.index >= count;
        const above = finite.slice(n + 1).find(j => j.datum.index >= count);
        if (fixed || last - bottom >= GAP && (!above || top - box(above, LABEL)[1] >= GAP)) { expected.add(i); last = top; }
      });
      for (const i of finite) if (expected.has(i) !== visible(i))
        problems.push(visible(i) ? `"${i.text}" shows, where the rule leaves it out` : `"${i.datum.label}" is left out, where the rule shows it`);
      const middle = added.find(i => i.datum.index === count), top = added.find(i => i.datum.index === count + 1);
      if (middle && Math.abs(middle.datum.perc - 0.5) > SLACK + 1e-12) problems.push(`the middle label "${middle.text}" stands at ${middle.datum.perc} of the bar`);
      if (added.length && !(top && top.datum.perc === 1)) problems.push(`the top label stands at ${top ? top.datum.perc : 'no place'}`);
      // What the added labels read: five figures of the printed value, or a day.
      for (const i of added.filter(visible)) {
        const printed = i.datum.value + view.signal(shift), text = String(i.text);
        if (time && view.signal('HEAT_COLOR') === 'time') { if (!/^[A-Z][a-z]{2} \d{2}$/.test(text)) problems.push(`the added label "${text}" is not a day`); }
        else if (!(Math.abs(asNumber(text.replace(/,/g, '')) - printed) <= 1e-4 * Math.max(1, Math.abs(printed)))) problems.push(`the added label for ${printed} reads "${text}"`);
      }
      return problems;
    };
    const LEGEND = { HEAT_COLOR: ['heatColour', 'HEAT_EXP_OFF', 'heatColourShift', true], COLOR_VAR: ['colour', 'COLOR_EXP_OFF', 'colourShift', false] };
    let counted = 0, fewest = Infinity;
    const holds = (view, picker, legends, where) => {
      const [prefix, off, shift, time] = LEGEND[picker];
      for (const legend of legends(view)) {
        for (const problem of ruled(view, legend[4], prefix, off, shift, time)) fail(`${where}, ${legend[0]}: ${problem}`);
        let bar = false; walk(legend[4], n => { if (n.role === 'legend-gradient') bar = true; });
        if (bar && !view.signal(off) && view.signal(`${prefix}Candidates`) >= 2 && !view.signal(`${prefix}Flat`)) {
          counted++;
          fewest = Math.min(fewest, texts(legend[4], 'legend-label').filter(t => t.trim()).length);
        }
      }
    };
    const steps = Array.from({ length: 21 }, (_, i) => (i - 10) / 10);
    let tried = 0;
    for (const top of [14818, 13240]) {
    const rows = spec.datasets.eq.map(r => ({ ...r }));
    const felt = rows.filter(r => r.felt != null);
    [felt[0].felt, felt[1].felt] = [0, top];
    const wide = await open(compile({ ...spec, datasets: { eq: rows } }), FLAT);
    for (const [picker, slider, legends] of [['HEAT_COLOR', 'HEAT_EXP_LOG', heatLegends], ['COLOR_VAR', 'COLOR_EXP_LOG', pointLegends]]) {
      for (const variable of spec.params.find(p => p.name === picker).bind.options) {
        for (const step of steps) {
          await set(wide, { [picker]: variable, [slider]: step });
          const hits = legends(wide).flatMap(l => crowded(l[4]).map(hit => `${l[0]}: ${hit}`));
          if (hits.length) fail(`felt reports to ${top}, ${picker} = ${variable}, ${slider} = ${step}: legend labels are drawn over each other: ${hits.join('; ')}`);
          holds(wide, picker, legends, `felt reports to ${top}, ${picker} = ${variable}, ${slider} = ${step}`);
          // Leaving labels out is the cure, so not all of them.
          const bare = legends(wide).filter(l => !texts(l[4], 'legend-label').some(t => t.trim())).map(l => l[0]);
          if (bare.length) fail(`${picker} = ${variable}, ${slider} = ${step}: no label is left on the legend of ${bare.join(', ')}`);
          tried++;
        }
      }
      await set(wide, { [slider]: 0 });
    }
    }
    // The same on the rows as they are, by Significance, where the 0.085 share
    // lost "600" at 0.8; and on a view that is changed in every other way the
    // range can change: the globe turned, the colour floor moved, new rows.
    const plain = await open(compiled, FLAT);
    for (const [picker, slider, legends] of [['HEAT_COLOR', 'HEAT_EXP_LOG', heatLegends], ['COLOR_VAR', 'COLOR_EXP_LOG', pointLegends]])
      for (const variable of spec.params.find(p => p.name === picker).bind.options)
        for (const step of steps) {
          await set(plain, { [picker]: variable, [slider]: step });
          holds(plain, picker, legends, `${picker} = ${variable}, ${slider} = ${step}`);
          tried++;
        }
    const globe = await open(compiled, { PROJECTION: 'orthographic', rotate1_deg: 0, rotate2_deg: 0, COLOR_VAR: 'sig', HEAT_COLOR: 'depth' });
    let turned = 0;
    for (const spin of [0, 40, 80, 120, 160, 200, 240, 280, 320]) for (const step of [-1, -0.3, 0.4, 0.8, 1]) {
      await set(globe, { rotate0_deg: spin, COLOR_EXP_LOG: step, HEAT_EXP_LOG: step, COLOR_MIN: (spin % 3) / 4 });
      holds(globe, 'COLOR_VAR', pointLegends, `the globe turned to ${spin}, contrast ${step}`);
      holds(globe, 'HEAT_COLOR', heatLegends, `the globe turned to ${spin}, contrast ${step}`);
      turned++;
    }
    for (const [what, keep] of [['quakes above magnitude 5', r => r.mag > 5], ['the first 40 quakes', (r, n) => n < 40], ['every quake', () => true]]) {
      globe.data('eq', spec.datasets.eq.filter(keep));
      for (const step of [-1, 0.5, 1]) {
        await set(globe, { COLOR_EXP_LOG: step, HEAT_EXP_LOG: step });
        holds(globe, 'COLOR_VAR', pointLegends, `${what}, contrast ${step}`);
        holds(globe, 'HEAT_COLOR', heatLegends, `${what}, contrast ${step}`);
      }
    }
    // A "No contrast" box ticked makes the power 0, and anything raised to 0
    // is 1: d3 puts every value at the middle of the bar, and so Vega every
    // label, while the template shows none. The places worked out must be the
    // middle too, on rows with many round numbers and on rows with too few,
    // where the legend labels the range's two ends. Felt reports of 1 and 14
    // alone are such rows: d3 steps that range by 5, which gives only 5 and 10.
    // (With the box unticked those two ends are two labels, and the legend
    // adds its middle.)
    const SLIDER = { COLOR_VAR: 'COLOR_EXP_LOG', HEAT_COLOR: 'HEAT_EXP_LOG' };
    const sparse = await open(compile({ ...spec, datasets: { eq: spec.datasets.eq.map((r, n) => ({ ...r, felt: n % 2 ? 14 : 1 })) } }), { ...FLAT, COLOR_VAR: 'felt', HEAT_COLOR: 'felt' });
    let boxed = 0;
    for (const [picker, legends] of [['COLOR_VAR', pointLegends], ['HEAT_COLOR', heatLegends]]) {
      const [, off] = LEGEND[picker], slider = SLIDER[picker];
      const [prefix] = LEGEND[picker], ends = sparse.signal(`${prefix}Cand`).slice(0, sparse.signal(`${prefix}Candidates`));
      if (ends.join(', ') !== '1, 14') fail(`felt reports of 1 and 14 alone give ${picker}'s legend the values ${ends.join(', ')}, not the range's two ends`);
      for (const step of [-1, 0, 1]) {
        await set(sparse, { [slider]: step, [off]: false });
        holds(sparse, picker, legends, `felt reports of 1 and 14 alone, ${slider} = ${step}`);
        await set(sparse, { [off]: true });
        holds(sparse, picker, legends, `felt reports of 1 and 14 alone, ${slider} = ${step}, ${off} ticked`);
        boxed++;
      }
      await set(sparse, { [slider]: 0, [off]: false });
      for (const variable of spec.params.find(p => p.name === picker).bind.options) {
        for (const step of [-1, 0.5]) {
          await set(plain, { [picker]: variable, [slider]: step, [off]: true });
          holds(plain, picker, legends, `${picker} = ${variable}, ${slider} = ${step}, ${off} ticked`);
          boxed++;
        }
      }
      await set(plain, { [slider]: 0, [off]: false });
    }
    // With no quake on the side of the globe that faces the reader, nothing was
    // coloured, the points' scale had no range, and Vega labelled its two ends:
    // "Infinity" printed on "-Infinity" at the middle of a black bar. Since
    // 2026-11-30 the map keeps the far side unseen, so its scales hold every
    // quake however the globe turns: nothing is drawn, and every legend still
    // reads the quakes' own range, its colour bar filled.
    const far = spec.datasets.eq.map((r, n) => ({ ...r, lon: 150 + (n % 40), lat: (n % 30) - 15 }));
    const away = await open(compile({ ...spec, datasets: { eq: far } }), { PROJECTION: 'orthographic', rotate0_deg: 0, rotate1_deg: 0, rotate2_deg: 0 });
    const [inView, beyond] = [items(away, 'map_points'), items(away, 'map_far')];
    if (inView.length || beyond.length !== far.length || beyond.some(p => p.opacity !== 0 || p.size !== 0))
      fail(`of ${far.length} quakes between 150 and 190 east, on a globe facing 0 the map draws ${inView.length} and holds ${beyond.length} unseen`);
    for (const step of [0, 1]) {
      await set(away, { COLOR_EXP_LOG: step });
      for (const legend of pointLegends(away)) {
        const read = texts(legend[4], 'legend-label').filter(t => t.trim());
        if (read.some(t => /Infinity|NaN/.test(t)) || crowded(legend[4]).length) fail(`with no quake in view, slider ${step}: the legend ${legend[0]} reads ${read.join(' ')}`);
        walk(legend[4], n => { if (n.role === 'legend-gradient' && n.items[0].fill?.gradient !== 'linear') fail(`with no quake in view, slider ${step}: the colour bar is filled ${JSON.stringify(n.items[0].fill).slice(0, 60)}, not with the scale`); });
      }
    }
    say(`every colour legend with a range shows ${fewest} labels or more, none drawn over another and none left out without a cause, each where the template worked it out: ${counted} legends with a range over ${tried} settings, ${turned} turns of the globe and three new sets of rows; ${boxed} settings with a "No contrast" box ticked show none; nothing in view leaves the points' colour legend bare`);
  }
  { // A colour legend's bar shows the colours the chart is drawn in, at any
    // contrast. Vega draws a bar from the scale's colours at about fifteen
    // round values of the variable and blends between them. A power scale
    // bunches those at one end: by felt reports at a slider of -1, three
    // quarters of the heatmap's bar was one blend from blue to orange while
    // cells were drawn green and yellow. So each bar is filled from stops
    // written out in the template, evenly spaced along the bar.
    //
    // What a bar should show is taken from Vega, not worked out here: at each
    // label, the scale's own colour for that label's value; between labels,
    // the scale held at a contrast of 1, where its colours run evenly along
    // the bar; and the marks themselves, which must be filled from that scale.
    const bars = await open(compiled, FLAT);
    const scaleOf = name => scaleIn(bars, name);
    const rgb = colour => { const m = /^rgb\((\d+), (\d+), (\d+)\)$/.exec(String(colour)); return m ? [+m[1], +m[2], +m[3]] : null; };
    const apart = (a, b) => Math.max(...a.map((x, i) => Math.abs(x - b[i])));
    const barOf = legend => { let bar = null; walk(legend[4], n => { if (n.role === 'legend-gradient') bar = n.items[0]; }); return bar; };
    const labelsOf = legend => { const out = []; walk(legend[4], n => { if (n.marktype === 'text' && n.role === 'legend-label') out.push(...n.items.map(i => i.datum)); }); return out; };
    // The colour a share `f` of the way up a bar, as SVG blends its stops.
    const shown = (fill, f) => {
      const stops = fill.stops;
      let [a, b] = [stops[0], stops[stops.length - 1]];
      for (let k = 1; k < stops.length; k++) if (stops[k].offset >= f) { [a, b] = [stops[k - 1], stops[k]]; break; }
      const [ca, cb] = [rgb(a.color), rgb(b.color)], t = b.offset === a.offset ? 0 : (f - a.offset) / (b.offset - a.offset);
      return ca && cb ? ca.map((x, i) => x + t * (cb[i] - x)) : null;
    };
    const LEGENDS = [
      { name: "the points' legend", scale: 'color', picker: 'COLOR_VAR', slider: 'COLOR_EXP_LOG', box: 'COLOR_EXP_OFF', find: () => pointLegends(bars).find(barOf),
        marks: () => items(bars, 'map_points').filter(i => i.datum.has_colour).map(i => [i.fill, i.datum.color_value]) },
      { name: "the heatmap's legend", scale: 'heat_view_fill', picker: 'HEAT_COLOR', slider: 'HEAT_EXP_LOG', box: 'HEAT_EXP_OFF', find: () => heatLegends(bars).find(barOf),
        marks: () => items(bars, 'heat_filtered').map(i => [i.fill, i.datum.cell_value]) },
    ];
    // Every fifth of a pixel of a 200 px bar. 9 stops measure 40.8 at worst,
    // on turbo with the colour floor at 0, where the scheme's dark end bends
    // fastest; 8 measure more than this allows. (33 stops measured 4.3; they
    // were given up for speed, since each bar drawn adds its stops to the page
    // until the chart is rebuilt.)
    const SHARES = Array.from({ length: 1001 }, (_, j) => j / 1000);
    const NEAR = 42;    // of 255, in the channel that is furthest out
    for (const legend of LEGENDS) {
      const options = spec.params.find(p => p.name === legend.picker).bind.options;
      const worst = { between: [0, ''], label: [0, ''] };
      let measured = 0, broken = '';
      for (const floor of [0.2, 0]) for (const scheme of ['turbo', 'viridis']) for (const variable of options) {
        await set(bars, { COLOR_MIN: floor, COLOR_SCHEME: scheme, [legend.picker]: variable, [legend.slider]: 0 });
        const even = scaleOf(legend.scale), [lo, hi] = even.domain();
        if (!(lo >= 0)) broken ||= `${variable}: the scale's range starts at ${lo}, below 0, where a power has no root`;
        const ramp = SHARES.map(f => rgb(even(lo + f * (hi - lo))));
        for (let step = -10; step <= 10; step++) {
          await set(bars, { [legend.slider]: step / 10 });
          const scale = scaleOf(legend.scale), bar = barOf(legend.find()), where = `${variable} at a slider of ${step / 10}, floor ${floor}, ${scheme}`;
          if (!bar || !bar.fill || !bar.fill.stops) { broken ||= `${where}: the bar is filled ${JSON.stringify(bar && bar.fill)}`; continue; }
          if (!(bar.height > bar.width && bar.fill.x1 === bar.fill.x2 && bar.fill.y1 === 1 && bar.fill.y2 === 0)) broken ||= `${where}: the bar does not run from its bottom to its top`;
          if (bar.fill.stops.some(stop => !rgb(stop.color))) { broken ||= `${where}: a stop is coloured ${bar.fill.stops.map(st => st.color).find(c => !rgb(c))}`; continue; }
          SHARES.forEach((f, j) => { const off = apart(shown(bar.fill, f), ramp[j]); if (off > worst.between[0]) worst.between = [off, `${where}, ${(f * 100).toFixed(1)}% of the way up`]; });
          for (const datum of labelsOf(legend.find())) {
            const off = apart(shown(bar.fill, datum.perc), rgb(scale(datum.value)));
            if (off > worst.label[0]) worst.label = [off, `${where}, at the label for ${datum.value}`];
          }
          const strays = legend.marks().filter(([fill, value]) => fill !== scale(value));
          if (strays.length) broken ||= `${where}: ${strays.length} marks are not filled from the legend's scale, the first ${strays[0][0]} for ${strays[0][1]}`;
          measured++;
        }
      }
      if (broken) fail(`${legend.name}: ${broken}`);
      for (const [kind, [off, where]] of Object.entries(worst))
        if (off > NEAR) fail(`${legend.name}'s bar is ${off.toFixed(1)} of 255 from the scale's colour ${kind === 'label' ? 'at a label' : 'between labels'}: ${where}`);
      // With the box ticked every mark is one colour, and the bar is that colour.
      await set(bars, { COLOR_MIN: 0.2, COLOR_SCHEME: 'magma', [legend.slider]: 0, [legend.box]: true });
      const flat = barOf(legend.find()).fill, drawn = new Set(legend.marks().map(([fill]) => fill));
      const inBar = new Set(typeof flat === 'string' ? [flat] : flat.stops.map(stop => stop.color));
      if (inBar.size !== 1 || drawn.size !== 1 || !drawn.has([...inBar][0])) fail(`${legend.name}, box ticked: the bar is filled ${[...inBar].slice(0, 3).join(', ')} and the marks ${[...drawn].slice(0, 3).join(', ')}`);
      await set(bars, { [legend.box]: false });
      say(`${legend.name}: ${measured} bars, at most ${worst.between[0].toFixed(1)} of 255 from the scale between labels and ${worst.label[0].toFixed(1)} at a label; one colour with the box ticked`);
    }
    // The points' bar is as see-through as it was.
    const dim = barOf(LEGENDS[0].find()).opacity;
    if (dim !== 0.7) fail(`the points' colour bar has an opacity of ${dim}`);
    // A scale with nothing to spread -- one quake, or a variable no quake has a
    // value for -- still gives its bar a colour, and the marks theirs.
    const none = spec.datasets.eq.map(r => ({ ...r, mmi: null }));
    // And a least value one float step past a round one. A variable that runs
    // below zero is shifted to start at zero, and the shift was the round
    // number: the scale then started at -1e-17, which has no root, and every
    // stop of the bar was no colour. The browser painted it black.
    const hair = spec.datasets.eq.map((r, n) => ({ ...r, lat: n ? Math.abs(r.lat) : -0.060000000000000005 }));
    for (const [what, rows, signals] of [['one quake', spec.datasets.eq.slice(0, 1), {}], ['no quake with an MMI', none, { COLOR_VAR: 'mmi', HEAT_COLOR: 'mmi' }],
                                         ['a least latitude a hair under -0.06', hair, { COLOR_VAR: 'lat', HEAT_COLOR: 'lat' }]]) {
      const odd = await open(compile({ ...spec, datasets: { eq: rows } }), { ...FLAT, ...signals });
      for (const step of [-1, -0.5, 0, 0.5, 1]) {
        await set(odd, { COLOR_EXP_LOG: step, HEAT_EXP_LOG: step });
        for (const [name, legends] of [["the points' legend", pointLegends], ["the heatmap's legend", heatLegends]]) {
          const bar = barOf(legends(odd).find(barOf));
          const colours = typeof bar.fill === 'string' ? [bar.fill] : bar.fill.stops.map(stop => stop.color);
          if (!colours.length || colours.some(c => !rgb(c))) fail(`${what}, slider ${step}: ${name}'s bar is filled ${[...new Set(colours)].slice(0, 3).join(', ')}`);
        }
      }
    }
  }
  { // The other legends are symbols, one for each labelled value, and exact for
    // a plainer reason: each symbol is drawn through the scale the marks are
    // drawn through. That is so only while no mark is sized or faded by
    // anything after its scale, so it is read here, not assumed.
    const view = await open(compiled, { ...FLAT, SIZE_VAR: 'depth', OPACITY_VAR: 'felt', COLOR_VAR: 'mag' });
    const symbolsOf = legend => { const out = []; walk(legend[4], n => { if (n.role === 'legend-symbol') out.push(...n.items); }); return out; };
    const same = (a, b) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b));
    let read = 0;
    for (const [size, opacity] of [['depth', 'felt'], ['mag', 'dyfi_sig'], ['felt', 'lat']]) for (const step of [-1, -0.4, 0, 0.7, 1]) for (const floor of [0.3, 0]) {
      await set(view, { SIZE_VAR: size, OPACITY_VAR: opacity, SIZE_EXP_LOG: step, OPACITY_EXP_LOG: step, SIZE_MIN: floor, OPACITY_MIN: floor || 0.01 });
      const where = `size by ${size}, opacity by ${opacity}, sliders at ${step}, floors ${floor}`;
      const label = view.signal('VAR_LABEL');
      for (const [channel, scaleName, field, title, legends, layers] of [
        ['size', 'size', 'size_value', label[size], pointLegends, ['map_points']],
        ['opacity', 'map_view_opacity', 'opacity_value', label[opacity], pointLegends, ['map_points']],
        ['opacity', 'heat_view_opacity', 'opacity_shown', 'Quakes per cell', heatLegends, ['heat_all', 'heat_filtered']],
      ]) {
        const scale = scaleIn(view, scaleName);
        for (const name of layers) {
          const strays = items(view, name).filter(i => !same(i[channel], scale(i.datum[field])));
          if (strays.length) fail(`${where}: ${strays.length} of ${name} have a ${channel} their scale does not give, the first ${strays[0][channel]} for ${strays[0].datum[field]}`);
        }
        const legend = legends(view).find(l => l[0] === title && symbolsOf(l).length);
        if (!legend) { fail(`${where}: no symbol legend titled ${title}`); continue; }
        const off = symbolsOf(legend).filter(i => !same(i[channel], scale(i.datum.value)));
        if (off.length) fail(`${where}: the legend ${title} draws ${off[0].datum.value} at a ${channel} of ${off[0][channel]}, where the scale gives ${scale(off[0].datum.value)}`);
        read += symbolsOf(legend).length;
      }
      const shape = scaleIn(view, 'shape'), known = new Set(shape.domain());
      const misshapen = items(view, 'map_points').filter(i => known.has(i.datum.shape_value) && i.shape !== shape(i.datum.shape_value));
      if (misshapen.length) fail(`${where}: ${misshapen.length} points are not the shape their scale gives`);
    }
    say(`symbol legends: ${read} symbols each drawn as the scale draws that value's marks, by size, opacity and count`);
  }
  say(`contrast sliders run from 0.1 to 10 in powers of ten; with the box ticked every point has size ${flat.size}, colour ${flat.brightness}, opacity ${flat.opacity}`);
  // A legend still reads in the variable's own units: depths, not offsets.
  await set(view, { SIZE_VAR: 'depth', COLOR_VAR: 'depth', OPACITY_VAR: 'depth' });
  const depths = [];
  walk(view.scenegraph().root, n => {
    if (n.role === 'legend') for (const legend of n.items)
      if (texts(legend, 'legend-title')[0] === 'Depth (km)') depths.push(...texts(legend, 'legend-label').map(asNumber));
  });
  const deepest = Math.min(...spec.datasets.eq.map(r => r.depth).filter(d => d != null));
  if (depths.some(d => d > 0.5) || !depths.some(d => d < deepest / 2))
    fail(`legends for depth, which runs from ${deepest.toFixed(0)} to 0, read ${[...new Set(depths)].join(' ')}`);
  await set(view, { SIZE_VAR: 'sig', COLOR_VAR: 'depth', OPACITY_VAR: 'depth' });
  // The points' four legends stand in one column beside the map...
  const ofPoints = pointLegends(view), xs = new Set(ofPoints.map(l => l[1]));
  // ...and the heatmap's two in another beside the heatmap: the count behind
  // a cell's opacity, and under it the statistic behind its colour. They end
  // above the first histogram's row, 560 px down.
  const ofHeat = heatLegends(view), legends = legendsOf(view);
  if (ofPoints.length !== 4 || ofHeat.length !== 2 || new Set(ofHeat.map(l => l[1])).size !== 1 || ofHeat[0][0] !== 'Quakes per cell' || !(ofHeat[1][2] > ofHeat[0][2]))
    fail(`the legends are not four in a column and two in another: ${JSON.stringify(legends.map(l => l.slice(0, 3)))}`);
  if (!(Math.max(...ofHeat.map(l => l[3])) < 540)) fail(`the heatmap's legends reach ${Math.max(...ofHeat.map(l => l[3])).toFixed(0)} px down; the first histogram's row starts at 560`);
  say(`point pickers: ${moved.join(', ')} each redrew ${points().length} points; legends ${legends.map(l => l[0]).join(' | ')} stacked at x ${[...xs].join(', ')}`);
}

{ // The floors: where the size and the opacity scales start, as a share of
  // where they end. Both scales run from the lowest value drawn, so a floor
  // is the faintest quake, or the smallest, whatever the variable. Size's ran
  // from zero once, and then by magnitude, where nothing is near zero, the
  // smallest quake stood well above the floor.
  const view = await open(compiled, FLAT);
  const points = () => items(view, 'map_points');
  const least = key => Math.min(...points().map(i => i[key]));
  const most = key => Math.max(...points().map(i => i[key]));
  const near = (a, b) => Math.abs(a - b) < 1e-6;
  const LARGEST = 361;
  const floorOf = name => opensAt(spec.params.find(p => p.name === name));
  if (!near(least('opacity'), floorOf('OPACITY_MIN')) || !near(most('opacity'), 1)) fail(`opacity opens running ${least('opacity')} to ${most('opacity')}, not ${floorOf('OPACITY_MIN')} to 1`);
  for (const floor of [0.4, 0, 1]) {
    await set(view, { OPACITY_MIN: floor });
    if (!near(least('opacity'), floor) || !near(most('opacity'), 1)) fail(`OPACITY_MIN = ${floor}: opacity runs ${least('opacity')} to ${most('opacity')}`);
  }
  if (!near(least('size'), floorOf('SIZE_MIN') * LARGEST) || !near(most('size'), LARGEST)) fail(`size opens running ${least('size')} to ${most('size')}, not ${floorOf('SIZE_MIN') * LARGEST} to ${LARGEST}`);
  // Whatever sets the size: magnitude, where nothing is near zero; pager_sig,
  // where most quakes are zero; depth, which is handed over as a negative.
  for (const variable of spec.params.find(p => p.name === 'SIZE_VAR').bind.options) {
    await set(view, { SIZE_VAR: variable });
    for (const floor of [0.01, 0.5, 0, 1]) {
      await set(view, { SIZE_MIN: floor });
      if (!near(least('size'), floor * LARGEST) || !near(most('size'), LARGEST)) fail(`SIZE_MIN = ${floor} by ${variable}: size runs ${least('size')} to ${most('size')}, not ${floor * LARGEST} to ${LARGEST}`);
    }
  }
  // And it is the lowest quake that is smallest, the highest that is largest.
  await set(view, { SIZE_VAR: 'mag', SIZE_MIN: 0.3 });
  const byMag = points().filter(p => p.datum.mag != null).sort((a, b) => a.datum.mag - b.datum.mag);
  if (!near(byMag[0].size, 0.3 * LARGEST) || !near(byMag.at(-1).size, LARGEST)) fail(`by magnitude the weakest quake is drawn at ${byMag[0].size} and the strongest at ${byMag.at(-1).size}`);
  // A larger floor draws larger symbols in the size legend, and the legends
  // stand in a column that has to end above the histograms. Against the
  // tallest stack: four alert shapes, and felt reports, which has most ticks.
  let bottom = 0;
  const legendsBottom = () => Math.max(...pointLegends(view).map(l => l[3]));
  for (const size of ['felt', 'mag', 'pager_sig']) for (const floor of [0, 0.5, 1]) {
    await set(view, { SHAPE_VAR: 'alert', SIZE_VAR: size, SIZE_MIN: floor, OPACITY_MIN: floor });
    bottom = Math.max(bottom, legendsBottom());
  }
  if (!(bottom > 300 && bottom < 540)) fail(`with the floors raised the point legends reach ${bottom.toFixed(0)} px down; the histograms start at 560`);
  say(`floors: the faintest quake is drawn at OPACITY_MIN, the smallest at SIZE_MIN x ${LARGEST}, by any variable; the legends reach ${bottom.toFixed(0)} px down at most`);
}

{ // As it opens, where Jonathan set it on 2026-11-30: colour by significance
  // on turbo, opacity by measured shaking, shape by alert, and fill by
  // Significant, so a significant quake is filled and any other an outline.
  const view = await open(compiled, CAMERA, { asOpened: true });
  const points = items(view, 'map_points');
  if (points.length !== ROWS) fail(`the chart opens with ${points.length} of ${ROWS} quakes drawn`);
  const titles = legendTitles(view);
  const wanted = ['Significance', 'Magnitude', 'PAGER alert', 'MMI (or CDI)', 'Quakes per cell', 'Significance'];
  if (JSON.stringify([...titles].sort()) !== JSON.stringify([...wanted].sort())) fail(`the chart opens with legends ${titles.join(' | ')}`);
  // A quake with no significance would be grey; the rest are coloured, and not all alike.
  const grey = points.filter(p => p.fill === 'grey');
  if (grey.length !== ROWS - having('sig') || grey.some(p => p.datum.sig != null)) fail(`${grey.length} points open grey; ${ROWS - having('sig')} quakes have no significance`);
  const hues = new Set(points.filter(p => p.fill !== 'grey').map(p => p.fill));
  // From a floor of 0 Vega's turbo starts all but black, #23171b, before its
  // blues, and ends red: the least significant quake is near black, the most
  // redder than it is blue.
  const rgb = fill => /rgb\((\d+), (\d+), (\d+)\)/.exec(fill).slice(1).map(Number);
  const ranked = points.filter(p => p.datum.sig != null).sort((a, b) => a.datum.sig - b.datum.sig);
  const [low, high] = [rgb(ranked[0].fill), rgb(ranked.at(-1).fill)];
  if (hues.size < 50 || !(Math.max(...low) < 64 && high[0] > high[2])) fail(`the opening colours do not run from near black to red: lowest significance ${ranked[0].fill}, highest ${ranked.at(-1).fill}`);
  // A significant quake is filled, with no outline; any other is an outline.
  const amiss = points.filter(p => p.datum.is_sig ? !(p.fillOpacity === 1 && p.strokeOpacity === 0) : !(p.fillOpacity === 0 && p.strokeOpacity === 1));
  if (amiss.length || !points.some(p => p.datum.is_sig) || points.every(p => p.datum.is_sig)) fail(`the chart opens with ${amiss.length} quakes not filled as significant or outlined as not`);
  const shapes = new Set(points.map(p => `${p.datum.alert} ${p.shape}`));
  if (shapes.size !== 4) fail(`the chart opens with shapes ${[...shapes].join(', ')}, not one to an alert level`);
  // Each histogram opens with as many bins as the Freedman-Diaconis rule
  // gives its variable: bins 2 * IQR / n^(1/3) wide across the whole span.
  // Worked out again here, so that this does not take Python's word for it.
  const rule = variable => {
    const v = spec.datasets.eq.map(r => r[variable]).filter(x => x != null).sort((a, b) => a - b), n = v.length;
    const q = p => { const h = (n - 1) * p, lo = Math.floor(h); return v[lo] + (h - lo) * (v[Math.min(lo + 1, n - 1)] - v[lo]); };
    return Math.min(100, Math.max(1, Math.ceil((v[n - 1] - v[0]) / (2 * (q(0.75) - q(0.25)) / Math.cbrt(n)) - 1e-9)));
  };
  const opened = [];
  for (const n of [1, 2, 3]) {
    const variable = view.signal(`HIST${n}`), want = rule(variable), bars = items(view, `hist${n}_all`).length;
    if (view.signal(`hist${n}_bins`) !== want || view.signal(`hist${n}_rule`) !== want)
      fail(`histogram ${n} opens with ${view.signal(`hist${n}_bins`)} ${variable} bins (reported as ${view.signal(`hist${n}_rule`)}); the rule gives ${want}`);
    if (!(bars > 0 && bars <= want)) fail(`histogram ${n} opens with ${bars} bars in ${want} bins`);
    opened.push(`${variable} ${want}`);
  }
  say(`as it opens: ${points.length} quakes, ${grey.length} grey for want of an MMI, ${hues.size} colours from ${ranked[0].fill} to ${ranked.at(-1).fill}; ${[...shapes].join(', ')}; bins by the rule: ${opened.join(', ')}`);
}

{ // The shape picker: a point's shape says whether a tsunami followed, what
  // alert PAGER gave, or whether USGS counts the quake as significant.
  const view = await open(compiled, FLAT);
  const points = () => items(view, 'map_points');
  const level = v => (v === true ? 'yes' : v === false ? 'no' : v == null ? 'none' : String(v));
  const said = [];
  for (const [variable, title, levels] of [['tsunami', 'Tsunami', ['no', 'yes']], ['alert', 'PAGER alert', ['green', 'yellow', 'orange', 'red']], ['is_sig', 'Significant', ['no', 'yes']]]) {
    await set(view, { SHAPE_VAR: variable });
    if (points().length !== ROWS) fail(`shape by ${variable} drew ${points().length} of ${ROWS} quakes`);
    // One shape to a level, and no two levels the same shape.
    const shapes = new Map();
    for (const p of points()) {
      const l = level(p.datum[variable]);
      if (!shapes.has(l)) shapes.set(l, new Set());
      shapes.get(l).add(p.shape);
    }
    if ([...shapes.values()].some(s => s.size !== 1)) fail(`shape by ${variable}: one level drawn in more than one shape`);
    const used = [...shapes.values()].map(s => [...s][0]);
    if (new Set(used).size !== shapes.size || shapes.size !== levels.length)
      fail(`shape by ${variable}: ${shapes.size} levels (${[...shapes.keys()].join(', ')}) drawn in ${new Set(used).size} shapes (${used.join(', ')})`);
    // Every one has a colour to be filled or outlined in.
    if (points().some(p => !p.fill || p.fill === 'transparent')) fail(`shape by ${variable}: a point has no colour`);
    // The legend names the variable and lists its levels in their own order,
    // in a colour that shows on the canvas.
    let labels = null, fills = [];
    walk(view.scenegraph().root, n => {
      if (n.role === 'legend') for (const legend of n.items) if (texts(legend, 'legend-title')[0] === title) {
        labels = texts(legend, 'legend-label');
        walk(legend, m => { if (m.marktype === 'symbol') for (const i of m.items) fills.push(i.fill); });
      }
    });
    if (JSON.stringify(labels) !== JSON.stringify(levels)) fail(`the shape legend for ${variable} reads ${JSON.stringify(labels)}, not ${levels.join(', ')}`);
    // The same grey as the size legend's symbols, which shows on the canvas.
    const sizeFills = [];
    walk(view.scenegraph().root, n => {
      if (n.role === 'legend') for (const legend of n.items) if (texts(legend, 'legend-title')[0] === 'Magnitude')
        walk(legend, m => { if (m.marktype === 'symbol') for (const i of m.items) sizeFills.push(i.fill); });
    });
    if (!fills.length || !sizeFills.length || new Set([...fills, ...sizeFills]).size !== 1 || fills[0] !== 'grey')
      fail(`the shape legend's symbols for ${variable} are filled ${[...new Set(fills)].join(', ')}; the size legend's are ${[...new Set(sizeFills)].join(', ')}`);
    said.push(`${variable}: ${[...shapes].map(([l, s]) => `${l} ${[...s][0]}`).join(', ')}`);
  }
  say(`point shape: ${said.join(' | ')}`);
}

{ // The fill picker. By a boolean, a quake is filled where it is true and an
  // outline where it is false. By a number, every quake keeps its outline and
  // its fill runs from nothing at the lowest value to solid at the highest.
  // "Always" fills every quake and "None" leaves every one an outline.
  const view = await open(compiled, FLAT);
  const points = () => items(view, 'map_points');
  const offered = spec.params.find(p => p.name === 'FILL_VAR').bind.options;
  const FIXED = { always: [1, 0], none: [0, 1] }, FLAGS = ['tsunami', 'is_sig'];
  const numbers = offered.filter(v => !(v in FIXED) && !FLAGS.includes(v));
  if (offered.length !== 13 || numbers.length !== 9) fail(`the fill picker offers ${offered.join(', ')}`);
  const said = [];
  // The two that read no column: every quake alike, in the colour it had.
  for (const [variable, [fill, outline]] of Object.entries(FIXED)) {
    if (!offered.includes(variable)) { fail(`the fill picker does not offer ${variable}`); continue; }
    await set(view, { FILL_VAR: variable });
    if (points().length !== ROWS) fail(`fill ${variable} drew ${points().length} of ${ROWS} quakes`);
    const off = points().filter(p => p.fillOpacity !== fill || p.strokeOpacity !== outline);
    if (off.length) fail(`fill ${variable}: ${off.length} quakes are not at fill ${fill} and outline ${outline}; one is at ${off[0].fillOpacity} and ${off[0].strokeOpacity}`);
    if (points().some(p => p.stroke !== p.fill || p.strokeWidth !== 1.5)) fail(`fill ${variable}: a point's outline is not its fill colour at 1.5 px`);
    said.push(`${variable} ${points().length - off.length} of ${ROWS} at fill ${fill}, outline ${outline}`);
  }
  for (const variable of FLAGS) {
    await set(view, { FILL_VAR: variable });
    if (points().length !== ROWS) fail(`fill by ${variable} drew ${points().length} of ${ROWS} quakes`);
    const filled = points().filter(p => p.fillOpacity === 1 && p.strokeOpacity === 0);
    const hollow = points().filter(p => p.fillOpacity === 0 && p.strokeOpacity === 1);
    const wanted = spec.datasets.eq.filter(r => r[variable] === true).length;
    if (filled.length !== wanted || hollow.length !== ROWS - wanted)
      fail(`fill by ${variable}: ${filled.length} filled and ${hollow.length} hollow; ${wanted} of ${ROWS} quakes are true`);
    if (filled.some(p => p.datum[variable] !== true) || hollow.some(p => p.datum[variable] === true)) fail(`fill by ${variable}: the wrong quakes are filled`);
    // An outline in the colour the fill would have been.
    if (hollow.some(p => p.stroke !== p.fill || p.strokeWidth !== 1.5)) fail(`fill by ${variable}: a hollow point's outline is ${hollow[0].stroke} at ${hollow[0].strokeWidth} px; its fill colour is ${hollow[0].fill}`);
    said.push(`${variable} ${filled.length} filled, ${hollow.length} hollow`);
  }
  // In step with the variable: never less solid for a larger value.
  const inStep = (variable, read, lo, hi, what) => {
    const valued = points().filter(p => p.datum[variable] != null).sort((a, b) => a.datum[variable] - b.datum[variable]);
    const blank = points().filter(p => p.datum[variable] == null);
    const seen = valued.map(read);
    if (seen.some(v => !(v >= lo - 1e-9 && v <= hi + 1e-9)) || Math.abs(seen[0] - lo) > 1e-9 || Math.abs(seen.at(-1) - hi) > 1e-9)
      fail(`${what} by ${variable} runs from ${seen[0]} to ${seen.at(-1)}, not ${lo} to ${hi}`);
    if (seen.some((v, i) => i && v < seen[i - 1] - 1e-9)) fail(`${what} by ${variable} falls as ${variable} rises`);
    if (blank.some(p => Math.abs(read(p) - lo) > 1e-9)) fail(`${what} by ${variable}: a quake with no ${variable} is at ${read(blank[0])}, not ${lo}`);
    return blank.length;
  };
  let blanks = 0;
  for (const variable of numbers) {
    await set(view, { FILL_VAR: variable });
    if (points().length !== ROWS) fail(`fill by ${variable} drew ${points().length} of ${ROWS} quakes`);
    if (points().some(p => p.strokeOpacity !== 1 || p.stroke !== p.fill || p.strokeWidth !== 1.5)) fail(`fill by ${variable}: a quake has lost its 1.5 px outline`);
    blanks += inStep(variable, p => p.fillOpacity, 0, 1, 'fill opacity');
  }
  said.push(`${numbers.length} numbers each run the fill from 0 to 1 (${blanks} blank values left unfilled)`);
  // Recoloured, the outlines follow.
  await set(view, { COLOR_VAR: 'depth', COLOR_SCHEME: 'viridis', COLOR_EXP_LOG: 0.4 });
  if (points().some(p => p.stroke !== p.fill)) fail('after recolouring, a point\'s outline and fill differ');
  say(`point fill: ${said.join(' | ')}`);
}

{ // The three histograms: any variable, any bin count, each with its own brush.
  const view = await open(compiled, FLAT);
  const same = (got, want, what) => { if (got !== want) fail(`${what}: ${got}, expected ${want}`); };
  const OPENS_ON = { 1: 'time', 2: 'mag', 3: 'depth' };
  const TITLE = { time: 'Time (UTC)', mag: 'Magnitude', depth: 'Depth (km)' };
  const report = [];
  for (const n of [1, 2, 3]) {
    const [all, pick, bins, shown] = [`hist${n}_all`, `HIST${n}`, `hist${n}_bins`, OPENS_ON[n]];
    const other = shown === 'mag' ? 'depth' : 'mag';
    // A quake missing a value is left out of the histogram of that value only.
    same(rowsIn(view, all), having(shown), `quakes in histogram ${n}, which shows ${shown}`);
    const seen = [];
    for (const count of [10, 5, 1]) {
      await set(view, { [bins]: count });
      seen.push(items(view, all).length);
      if (seen.at(-1) > count) fail(`${bins} = ${count} drew ${seen.at(-1)} bars`);
      same(rowsIn(view, all), having(shown), `quakes in histogram ${n} at ${count} bins`);
    }
    if (!(seen[1] < seen[0])) fail(`fewer bins in histogram ${n} did not draw fewer bars`);
    // One bin spans the axis: the 500 px plot less Vega-Lite's 5 px of scale
    // padding at each end and 1 px of bin spacing.
    const [only] = items(view, all);
    if (seen[2] !== 1 || Math.abs(only.width - 489) > 1) fail(`one bin in histogram ${n} drew ${seen[2]} bars, the first ${only.width} wide`);
    await set(view, { [bins]: 10 });

    const before = axes(view, `hist${n}_view`);
    await set(view, { [pick]: other });
    const after = axes(view, `hist${n}_view`);
    if (!before.titles.includes(TITLE[shown]) || !after.titles.includes(TITLE[other]) || after.titles.includes(TITLE[shown]))
      fail(`histogram ${n} was titled ${before.titles} then ${after.titles}`);
    if (JSON.stringify(before.labels) === JSON.stringify(after.labels)) fail(`switching histogram ${n} left its tick labels as they were`);
    same(rowsIn(view, all), having(other), `quakes in histogram ${n} once it shows ${other}`);
    await set(view, { [pick]: shown });
    const ticks = l => l.labels.filter(t => t !== '0' && !/^[\d,]+$/.test(t) || Number(t) > 0).slice(0, 2).join(' ');
    report.push(`${seen.join(', ')} bars; ${before.titles[0]} (${ticks(before)}) -> ${after.titles[0]} (${ticks(after)})`);
  }
  say(`histograms at 10, 5, 1 bins: ${report.join(' | ')}`);
  // No tick reads what floating point left of a zero.
  await set(view, { HIST2: 'depth' });
  const residue = axes(view, 'hist2_view').labels.find(l => /e[-+]?\d/i.test(l));
  if (residue) fail(`a histogram axis has a tick labelled ${residue}`);
  await set(view, { HIST2: 'mag' });
  // A time axis reads as dates, not as milliseconds.
  const dates = axes(view, 'hist1_view').labels.filter(l => /[A-Za-z]/.test(l));
  if (dates.length < 2) fail(`the time histogram's axis reads ${axes(view, 'hist1_view').labels.join(' ')}`);

  // A brush on histogram 1 filters the other views.
  const others = ['hist2_filtered', 'hist3_filtered', 'heat_filtered'];
  const unbrushed = others.map(n => rowsIn(view, n));
  setBrush(view, 'BRUSH_HIST1', 'hist1_brush', 'hist1_norm', 0, 0.5);
  await view.runAsync();
  others.forEach((name, i) => {
    const now = rowsIn(view, name);
    if (!(now < unbrushed[i]) || now === 0) fail(`a brush on histogram 1 took ${name} from ${unbrushed[i]} to ${now}`);
  });
  say(`brush on the first half of histogram 1: ${others.map((n, i) => `${n} ${unbrushed[i]} -> ${rowsIn(view, n)}`).join(', ')}`);

  // A blank value is never inside a brush, even one that starts at 0 -- in any
  // layer. The heatmap is set to axes that do not themselves need the value.
  for (const [n, brushed] of [[3, 'depth'], [2, 'mag']]) {
    const whole = await open(compiled, { ...FLAT, HEAT_X: 'lat', HEAT_Y: 'lon' });
    setBrush(whole, `BRUSH_HIST${n}`, `hist${n}_brush`, `hist${n}_norm`, 0, 1);
    await whole.runAsync();
    const under = `under a brush across all of histogram ${n}`;
    same(rowsIn(whole, 'hist1_filtered'), having('time', brushed), `quakes in the time histogram ${under}`);
    same(rowsIn(whole, `hist${5 - n}_filtered`), having('mag', 'depth'), `quakes in the other histogram ${under}`);
    same(rowsIn(whole, 'heat_filtered'), having(brushed), `quakes in the heatmap ${under}`);
    same(items(whole, 'map_points').filter(i => i.fill !== 'grey').length, having(brushed), `coloured map points ${under}`);
  }
}

{ // Log counts: the tall bars give room to the short ones, in each of the
  // three histograms by its own box, and the coloured stack still ends where
  // its grey total does. A box changes its own histogram and no other.
  const view = await open(compiled, FLAT);
  const tops = name => {
    const top = new Map();
    for (const i of items(view, name)) top.set(i.x.toFixed(1), Math.min(top.get(i.x.toFixed(1)) ?? Infinity, i.y));
    return [...top].sort((a, b) => a[0] - b[0]).map(e => +e[1].toFixed(2));
  };
  const spread = name => { const h = items(view, name).map(i => i.height); return Math.max(...h) / Math.min(...h); };
  const report = [];
  for (const [n, name] of [[1, 'hist1'], [2, 'hist2'], [3, 'hist3']]) {
    const others = [1, 2, 3].filter(m => m !== n).map(m => `hist${m}_all`);
    const drawnOthers = () => JSON.stringify(others.map(o => items(view, o).map(i => [i.y, i.height])));
    const before = drawnOthers();
    await set(view, { [`HIST${n}_COUNTS_LOG`]: false });
    const linear = spread(`${name}_all`);
    if (drawnOthers() !== before) fail(`unticking histogram ${n}'s log counts redrew another histogram`);
    if (JSON.stringify(tops(`${name}_all`)) !== JSON.stringify(tops(`${name}_filtered`))) fail(`${name}: coloured bars do not reach their grey totals`);
    await set(view, { [`HIST${n}_COUNTS_LOG`]: true });
    const log = spread(`${name}_all`);
    if (JSON.stringify(tops(`${name}_all`)) !== JSON.stringify(tops(`${name}_filtered`))) fail(`${name}: on log counts, coloured bars do not reach their grey totals`);
    if (!(log < linear)) fail(`log counts left the ${name} bars as uneven as before (${linear.toFixed(1)}x -> ${log.toFixed(1)}x)`);
    report.push(`${name} ${linear.toFixed(1)}x -> ${log.toFixed(1)}x`);
  }
  say(`log counts, tallest bar over shortest: ${report.join(', ')}`);
  await set(view, { zoom_log: 0 });
  if (view.signal('zoom') !== 100) fail(`a zoom slider at 0 gives a zoom of ${view.signal('zoom')}, not 100`);
  await set(view, { zoom_log: 3 });
  if (view.signal('zoom') !== 800) fail(`a zoom slider at 3 gives a zoom of ${view.signal('zoom')}, not 800`);
}

{ // Log X on a histogram (Jonathan, 2026-11-30): bins of equal width in
  // sign(v) * log(1 + |v|), each an equal ratio of values; the same quakes in
  // them; time ignores the box; a brush drawn before a toggle holds the quakes
  // its labels name after it; and each end of the range is labelled, with no
  // round value's label crowding it.
  const L = v => (v < 0 ? -1 : 1) * Math.log(1 + Math.abs(v)), U = t => (t < 0 ? -1 : 1) * (Math.exp(Math.abs(t)) - 1);
  const view = await open(compiled, { ...FLAT, HIST2: 'depth', hist2_bins: 12, HIST3: 'felt', hist3_bins: 10 });
  const rows = spec.datasets.eq;
  const binsOf = name => JSON.stringify(items(view, name).map(i => `${i.datum.bin_start}:${i.datum.__count}`).sort());
  const expected = (variable, bins, logged) => {
    const f = logged ? L : (v => v), vals = rows.map(r => r[variable]).filter(v => v != null);
    const lo = f(Math.min(...vals)), reach = (f(Math.max(...vals)) - lo) || 1, counts = new Map();
    for (const v of vals) { const b = Math.min(Math.floor((f(v) - lo) / reach * bins), bins - 1) / bins; counts.set(b, (counts.get(b) || 0) + 1); }
    return JSON.stringify([...counts].map(([b, k]) => `${b}:${k}`).sort());
  };
  const labelled = name => {
    const out = [];
    walk(view.scenegraph().root, n => {
      if (n.marktype === 'group' && n.name === `${name}_group`) walk(n, a => {
        if (a.role === 'axis') for (const axis of a.items) if (axis.orient === 'bottom') walk(axis, m => {
          if (m.role === 'axis-label') for (const i of m.items) if (i.opacity !== 0 && i.text !== '') out.push({ x: i.x, text: String(i.text) });
        });
      });
    });
    return out.sort((a, b) => a.x - b.x);
  };
  const as = x => Math.abs(x) >= 100 ? Math.round(x) : Math.abs(x) >= 10 ? Math.round(x * 10) / 10 : Math.round(x * 100) / 100;
  const report = [];
  for (const [n, variable, bins] of [[2, 'depth', 12], [3, 'felt', 10]]) {
    const name = `hist${n}_all`;
    await set(view, { [`HIST${n}_X_LOG`]: false });
    const total = rowsIn(view, name);
    if (binsOf(name) !== expected(variable, bins, false)) fail(`histogram ${n} by ${variable}, unlogged, is not binned evenly in the values`);
    await set(view, { [`HIST${n}_X_LOG`]: true });
    if (rowsIn(view, name) !== total) fail(`with Log X, histogram ${n} counts ${rowsIn(view, name)} quakes, not ${total}`);
    if (binsOf(name) !== expected(variable, bins, true)) fail(`with Log X, histogram ${n} by ${variable} is not binned evenly in its logarithm`);
    const widths = items(view, name).map(i => i.width);
    if (Math.max(...widths) - Math.min(...widths) > 0.01) fail(`with Log X, histogram ${n}'s bars are ${Math.min(...widths).toFixed(2)} to ${Math.max(...widths).toFixed(2)} px wide`);
    const vals = rows.map(r => r[variable]).filter(v => v != null);
    // d3 writes a minus as U+2212.
    const labels = labelled(`hist${n}_view`), read = labels.map(l => +l.text.replace(/,/g, '').replace('\u2212', '-'));
    if (view.signal(`hist${n}Round`) !== true) fail(`histogram ${n} by ${variable} has fewer than three round values in its range`);
    if (read[0] !== as(Math.min(...vals)) || read.at(-1) !== as(Math.max(...vals)))
      fail(`with Log X, histogram ${n} by ${variable} (${Math.min(...vals)} to ${Math.max(...vals)}) is labelled ${labels.map(l => l.text).join(' ')}, not from end to end`);
    let width = 0;
    walk(view.scenegraph().root, g => { if (g.marktype === 'group' && g.name === `hist${n}_view_group`) width = g.items[0].width; });
    const [lo, reach] = [view.signal(`hist${n}Lo`), view.signal(`hist${n}Reach`)];
    const roundIn = [0]; for (let k = 0; k < 8; k++) for (const c of [1, 2, 5]) roundIn.push(c * 10 ** k, -c * 10 ** k);
    const want = roundIn.filter(c => c >= Math.min(...vals) && c <= Math.max(...vals));
    for (const problem of endsHeld(view, `hist${n}_view`, 'bottom', width, [Math.min(...vals), Math.max(...vals)], { round: want, at: r => (L(r) - lo) / reach }))
      fail(`with Log X, histogram ${n} by ${variable}: ${problem}`);
    if (labels.length < 4) fail(`with Log X, histogram ${n} by ${variable} shows only ${labels.map(l => l.text).join(' ')}`);
    report.push(`${variable} ${labels.map(l => l.text).join(' ')}`);
  }
  // Time has no logarithm worth drawing: its box does nothing.
  await set(view, { HIST1: 'time', HIST1_X_LOG: false });
  const plain = binsOf('hist1_all'), plainLabels = labelled('hist1_view').map(l => l.text).join(' ');
  await set(view, { HIST1_X_LOG: true });
  if (binsOf('hist1_all') !== plain || labelled('hist1_view').map(l => l.text).join(' ') !== plainLabels) fail('with Log X, a time histogram is not drawn as without it');
  await set(view, { HIST1_X_LOG: false });
  // A brush across the middle half of depth, drawn on a plain axis and left
  // standing as the box is ticked: it stays where it is on the axis, and holds
  // the quakes between the values the log axis has there.
  await set(view, { HIST2_X_LOG: false });
  setBrush(view, 'BRUSH_HIST2', 'hist2_brush', 'hist2_norm', 0.25, 0.75);
  await view.runAsync();
  await set(view, { HIST2_X_LOG: true });
  const [lo2, reach2] = [view.signal('hist2Lo'), view.signal('hist2Reach')];
  const [a, b] = [U(lo2 + 0.25 * reach2), U(lo2 + 0.75 * reach2)];
  const inside = rows.filter(r => r.depth != null && r.time != null && r.depth >= a && r.depth <= b).length;
  if (rowsIn(view, 'hist1_filtered') !== inside) fail(`a brush over the middle half of log depth (${a.toFixed(2)} to ${b.toFixed(2)}) holds ${rowsIn(view, 'hist1_filtered')} quakes in the time histogram, not ${inside}`);
  say(`log x: bins even in log(1 + |v|), as wide and holding as many; time ignores the box; a standing brush holds ${inside} quakes from ${a.toFixed(1)} to ${b.toFixed(1)} km; labels ${report.join(' | ')}`);
}

{ // A time brush colours exactly the quakes inside it.
  const view = await open(compiled, FLAT);
  const [t0, t1] = view.signal('hist1Extent').map(d => +d);
  const [lo, hi] = [t0 + (t1 - t0) / 3, t1 - (t1 - t0) / 3];
  setBrush(view, 'BRUSH_HIST1', 'hist1_brush', 'hist1_norm', 1 / 3, 2 / 3);
  await view.runAsync();
  const inside = spec.datasets.eq.filter(r => r.time != null && r.time >= lo && r.time <= hi).length;
  const coloured = items(view, 'map_points').filter(i => i.fill !== 'grey').length;
  say(`time brush over the middle third: ${coloured} of ${ROWS} map points coloured`);
  if (coloured !== inside) fail(`a time brush holding ${inside} quakes coloured ${coloured} map points`);
  // A point outside the brush is grey and half as opaque; one inside is
  // neither. Its strength is its fill's if it is filled, its outline's if not.
  const strength = i => i.fillOpacity + i.strokeOpacity;
  const faded = items(view, 'map_points').filter(i => strength(i) === 0.5);
  if (faded.length !== ROWS - inside || faded.some(i => i.fill !== 'grey' || i.stroke !== 'grey'))
    fail(`${faded.length} points are at half opacity; ${ROWS - inside} are outside the brush`);
  if (items(view, 'map_points').some(i => i.fill !== 'grey' && strength(i) !== 1)) fail('a point inside the brush is faded');
  const kinds = new Set(items(view, 'map_points').map(i => `${i.fillOpacity}/${i.strokeOpacity}`));
  if (!['1/0', '0/1', '0.5/0', '0/0.5'].every(k => kinds.has(k)) || kinds.size !== 4) fail(`filled and hollow points, inside and outside the brush, have opacities ${[...kinds].join(' ')}`);
}

{ // With nothing brushed and every quake in view, each coloured layer holds
  // what its grey layer holds, bin for bin -- so the two bin the same way.
  const view = await open(compiled, FLAT);
  const tally = (name, key) => {
    const bins = new Map();
    for (const { datum } of items(view, name)) bins.set(key(datum), (bins.get(key(datum)) || 0) + (datum.__count ?? datum.n));
    return JSON.stringify([...bins].sort());
  };
  const agree = (view_, key, what) => {
    if (tally(`${view_}_filtered`, key) !== tally(`${view_}_all`, key)) fail(`the coloured and grey ${what} disagree bin for bin`);
  };
  const cell = d => `${d.heat_x0},${d.heat_y0}`;
  let compared = 0;
  for (const [vars, bins] of [[['time', 'mag', 'depth'], [32, 10, 4]], [['lat', 'lon', 'time'], [3, 17, 7]], [['depth', 'sig', 'mag'], [20, 1, 9]], [['cdi', 'felt', 'mmi'], [9, 40, 8]], [['mag_sig', 'pager_sig', 'dyfi_sig'], [12, 4, 25]]]) {
    await set(view, Object.fromEntries([1, 2, 3].flatMap(n => [[`HIST${n}`, vars[n - 1]], [`hist${n}_bins`, bins[n - 1]]])));
    for (const n of [1, 2, 3]) {
      agree(`hist${n}`, d => d.bin_start, `histogram ${n} bars (${vars[n - 1]}, ${bins[n - 1]} bins)`); compared++;
    }
  }
  for (const [x, y, bx, by] of [['time', 'depth', 30, 10], ['mag', 'lat', 5, 9], ['lon', 'time', 12, 3]]) {
    await set(view, { HEAT_X: x, HEAT_Y: y, heat_x_bins: bx, heat_y_bins: by });
    agree('heat', cell, `heatmap cells (${x} x ${y}, ${bx} x ${by})`); compared++;
  }
  say(`coloured layers match their grey totals bin for bin in ${compared} settings`);
}

{ // The far side of the globe is left out of every coloured view but the map,
  // which keeps it unseen, so the map's scales and legends hold every quake
  // however the globe turns (Jonathan, 2026-11-30). The map's points are the
  // quakes in view; under them a layer holds every quake, drawn clear and at
  // no size in the middle of the view, no link, tooltip or pointer. The map's brush
  // takes in the points whose marks stand in its box, and is the points' alone:
  // in one layer, a brush over the middle took in every unseen quake parked
  // there. Every quake, not the far side alone, so that on a flat map the layer
  // is not empty, which had Vega warn of an infinite extent on every load.
  const facing = (r, rotate0, rotate1) => {
    const rad = Math.PI / 180;
    const s = Math.sin(r.lat * rad) * Math.sin(-rotate1 * rad) +
      Math.cos(r.lat * rad) * Math.cos(-rotate1 * rad) * Math.cos((r.lon + rotate0) * rad);
    return Math.asin(Math.min(1, Math.max(-1, s))) / rad;
  };
  const SCALES = ['size', 'map_view_opacity', 'color', 'stroke', 'shape'];
  const report = [];
  let domains = null;
  for (const [projection, rotate0, rotate1, horizon] of
    [['orthographic', 0, 0, 0], ['orthographic', 60, -20, 0], ['orthographic', 200, 30, 0],
     ['gnomonic', 0, 0, 30], ['stereographic', 120, 10, -52], ['mercator', 60, -20, -90]]) {
    const view = await open(compiled, { ...FLAT, PROJECTION: projection, rotate0_deg: rotate0, rotate1_deg: rotate1 });
    const where = `${projection} at ${rotate0}, ${rotate1}`;
    const seen = (...columns) => spec.datasets.eq.filter(r =>
      facing(r, rotate0, rotate1) >= horizon && columns.every(c => r[c] != null)).length;
    const got = {
      hist1_filtered: rowsIn(view, 'hist1_filtered'), hist2_filtered: rowsIn(view, 'hist2_filtered'),
      hist3_filtered: rowsIn(view, 'hist3_filtered'), heat_filtered: rowsIn(view, 'heat_filtered'),
    };
    const want = { hist1_filtered: seen('time'), hist2_filtered: seen('mag'),
      hist3_filtered: seen('depth'), heat_filtered: seen('time', 'depth') };
    for (const name of Object.keys(want))
      if (got[name] !== want[name]) fail(`${where}: ${name} holds ${got[name]} quakes, ${want[name]} face the viewer`);
    const shown = items(view, 'map_points'), unseen = items(view, 'map_far');
    if (unseen.length !== spec.datasets.eq.length) fail(`${where}: the map's unseen layer holds ${unseen.length} quakes of ${spec.datasets.eq.length}`);
    if (shown.length !== seen() || shown.some(p => facing(p.datum, rotate0, rotate1) < horizon)) fail(`${where}: the map's points are ${shown.length} quakes, ${seen()} face the viewer`);
    const answers = unseen.filter(p => p.tooltip != null || p.href != null || (p.cursor && p.cursor !== 'default') || p.size !== 0 || p.opacity !== 0);
    if (answers.length) fail(`${where}: ${answers.length} unseen quakes are drawn or answer the mouse, the first with tooltip ${JSON.stringify(answers[0].tooltip)}, href ${answers[0].href}, cursor ${answers[0].cursor}, size ${answers[0].size}, opacity ${answers[0].opacity}`);
    if (unseen.length && !unseen.every(p => Number.isFinite(p.x) && Number.isFinite(p.y))) fail(`${where}: an unseen quake is drawn at no place`);
    if (shown.some(p => p.tooltip == null || p.cursor !== 'pointer')) fail(`${where}: a quake in view has no tooltip or no pointer`);
    // The unseen stand in the middle of the view, and a brush there holds
    // only the points in view.
    let map; walk(view.scenegraph().root, n => { if (n.marktype === 'group' && n.name === 'map_view_group') map = n.items[0]; });
    const [cx, cy] = [map.width / 2, map.height / 2];
    if (unseen.some(p => Math.abs(p.x - cx) > 1 || Math.abs(p.y - cy) > 1)) fail(`${where}: an unseen quake stands away from the middle of the view`);
    const boxed = shown.filter(p => Math.abs(p.x - cx) <= 60 && Math.abs(p.y - cy) <= 60);
    if (boxed.some(p => facing(p.datum, rotate0, rotate1) < horizon)) fail(`${where}: a brush over the middle of the view would take in a quake beyond the horizon`);
    const now = JSON.stringify(SCALES.map(name => view.scale(name).domain()));
    if (domains === null) domains = now;
    else if (now !== domains) fail(`${where}: the map's scales read ${now}, not ${domains} as at first`);
    report.push(`${projection} ${rotate0},${rotate1}: ${shown.length} shown, ${unseen.length} unseen`);
  }
  say(`quakes in view of ${ROWS}, the map's five scales the same at every turn: ${report.join('; ')}`);
}

{ // The heatmap: any pair of variables, any grid, any statistic.
  const view = await open(compiled, FLAT);
  const cells = () => items(view, 'heat_all');
  const vars = spec.params.find(p => p.name === 'HEAT_X').bind.options;
  const finite = c => [c.x, c.y, c.width, c.height].every(Number.isFinite) && c.width > 0 && c.height > 0;
  let pairs = 0;
  for (const x of vars) for (const y of vars) {
    await set(view, { HEAT_X: x, HEAT_Y: y });
    pairs++;
    // Every quake that has both values is in a cell, the same variable on
    // both axes included.
    if (!cells().length || !cells().every(finite)) fail(`heatmap ${x} x ${y}: ${cells().length} cells, not all drawable`);
    if (rowsIn(view, 'heat_all') !== having(x, y))
      fail(`heatmap ${x} x ${y} holds ${rowsIn(view, 'heat_all')} quakes, expected ${having(x, y)}`);
  }
  const numeric = l => Number.isFinite(asNumber(l));
  await set(view, { HEAT_X: 'time', HEAT_Y: 'mag' });
  const dated = axes(view, 'heat_view');
  await set(view, { HEAT_X: 'mag', HEAT_Y: 'depth' });
  const plain = axes(view, 'heat_view');
  if (dated.labels.every(numeric)) fail(`a time axis is labelled with numbers: ${dated.labels.join(' ')}`);
  await set(view, { HEAT_X: 'lat', HEAT_Y: 'time' });
  const upright = axes(view, 'heat_view').labels;
  if (upright.every(numeric)) fail(`a time axis on Y is labelled with numbers: ${upright.join(' ')}`);
  if (!plain.labels.every(numeric)) fail(`magnitude by depth is labelled ${plain.labels.join(' ')}`);
  // A tick at zero reads 0, not what floating point left of it.
  if (plain.labels.some(l => /e[-+]?\d/i.test(l))) fail(`a heatmap axis has a tick labelled ${plain.labels.find(l => /e[-+]?\d/i.test(l))}`);
  if (!dated.titles.includes('Time (UTC)') || !plain.titles.includes('Depth (km)'))
    fail(`heatmap axes were titled ${dated.titles} then ${plain.titles}`);
  say(`heatmap: ${pairs} axis pairings hold every quake; time ticks ${dated.labels.filter(l => !numeric(l)).slice(0, 3).join(', ')}`);

  await set(view, { HEAT_X: 'time', HEAT_Y: 'depth' });
  // Hovering a cell names what it holds, in the picked variables' own units.
  const tip = name => items(view, name)[0].tooltip;
  const byTime = [tip('heat_all'), tip('heat_filtered')];
  await set(view, { HEAT_X: 'mag', HEAT_Y: 'time' });
  const byMag = tip('heat_filtered');
  await set(view, { HEAT_X: 'time', HEAT_Y: 'depth' });
  say(`heatmap tooltip: ${JSON.stringify(byTime[1])}`);
  if (!/^Time \(UTC\): 2026-\d\d-\d\d \d\d:\d\d to 2026-/.test(byTime[1]?.X) || !/^Depth \(km\): [-−]?[\d.]+ to [-−]?[\d.]+$/.test(byTime[1]?.Y))
    fail(`a time-by-depth cell reads ${JSON.stringify(byTime[1])}`);
  if (!/^mean Significance: [\d.]+$/.test(byTime[1]?.Colour) || !(byTime[1]['Quakes in selection'] >= 1)) fail(`a coloured cell reads ${JSON.stringify(byTime[1])}`);
  if (!(byTime[0]?.Quakes >= 1) || 'Colour' in byTime[0]) fail(`a grey cell reads ${JSON.stringify(byTime[0])}`);
  if (!/^Magnitude: [\d.]+ to [\d.]+$/.test(byMag?.X) || !/^Time \(UTC\): 2026-/.test(byMag?.Y)) fail(`a magnitude-by-time cell reads ${JSON.stringify(byMag)}`);
  const seen = [];
  for (const [bx, by] of [[30, 10], [5, 4], [1, 1]]) {
    await set(view, { heat_x_bins: bx, heat_y_bins: by });
    seen.push(cells().length);
    if (cells().length > bx * by) fail(`a ${bx} x ${by} heatmap drew ${cells().length} cells`);
  }
  if (!(seen[1] < seen[0]) || seen[2] !== 1) fail(`heatmap cells at 30x10, 5x4, 1x1: ${seen.join(', ')}`);

  await set(view, { heat_x_bins: 5, heat_y_bins: 4 });
  const coloured = () => items(view, 'heat_filtered').map(i => i.datum);
  const means = coloured().map(d => d.cell_value);
  for (const metric of spec.params.find(p => p.name === 'CELL_METRIC').bind.options) {
    await set(view, { CELL_METRIC: metric });
    if (!coloured().every(d => d.cell_value === d[metric])) fail(`cells are not coloured by their ${metric}`);
  }
  if (!coloured().every(d => d.min <= d.median && d.median <= d.max && d.min <= d.mean && d.mean <= d.max))
    fail('a cell\'s statistics are out of order');
  await set(view, { CELL_METRIC: 'max' });
  const maxes = coloured().map(d => d.cell_value);
  if (JSON.stringify(means) === JSON.stringify(maxes)) fail('the cell statistic did not change the cells');
  say(`heatmap: ${seen.join(', ')} cells at 30x10, 5x4, 1x1; first cell mean ${means[0].toFixed(1)}, max ${maxes[0]}`);
}

{ // The heatmap's colour: a variable of its own, on a scale of its own.
  const view = await open(compiled, FLAT);   // time by depth
  const rows = spec.datasets.eq;
  const [bx, by] = [view.signal('heat_x_bins'), view.signal('heat_y_bins')];
  const extent = v => { const xs = rows.map(r => r[v]).filter(x => x != null); return [Math.min(...xs), Math.max(...xs)]; };
  const [times, depths] = [extent('time'), extent('depth')];
  const slot = (v, [lo, hi], bins) => Math.min(Math.floor((v - lo) / (hi - lo) * bins), bins - 1) / bins;
  const cells = () => items(view, 'heat_filtered');
  const pointFills = () => JSON.stringify(items(view, 'map_points').map(i => i.fill));
  const cellFills = () => JSON.stringify(cells().map(i => i.fill));
  const legend = () => heatLegends(view)[1];
  const labels = () => texts(legend()[4], 'legend-label');
  const points = pointFills();
  const options = spec.params.find(p => p.name === 'HEAT_COLOR').bind.options;
  if (options.length !== 13 || options[0] !== 'count') fail(`HEAT_COLOR offers ${options.join(', ')}`);
  for (const variable of options) {
    await set(view, { HEAT_COLOR: variable });
    // Each cell's mean, worked out here from the rows; by Count, how many it holds.
    const counted = variable === 'count', sums = new Map();
    for (const r of rows) {
      if (r.time == null || r.depth == null || (!counted && r[variable] == null)) continue;
      const key = `${slot(r.time, times, bx)},${slot(r.depth, depths, by)}`, sum = sums.get(key) || [0, 0];
      sums.set(key, [sum[0] + (counted ? 1 : r[variable]), sum[1] + 1]);
    }
    const shift = view.signal('heatColourShift'), drawn = cells();
    if (drawn.length !== sums.size) fail(`coloured by ${variable} the heatmap has ${drawn.length} cells; ${sums.size} hold a quake with one`);
    const wrong = drawn.filter(c => {
      const sum = sums.get(`${c.datum.heat_x0},${c.datum.heat_y0}`), want = sum && (counted ? sum[0] : sum[0] / sum[1]);
      return !sum || Math.abs(c.datum.cell_value + shift - want) > 1e-6 * Math.max(1, Math.abs(want));
    });
    if (wrong.length) fail(`coloured by ${variable}, ${wrong.length} cells are not at the ${counted ? 'count' : 'mean'} of their quakes`);
    // A colour for each count the cells hold; five at least for a variable.
    const kinds = new Set(drawn.map(c => c.fill)).size, counts = new Set([...sums.values()].map(sum => sum[0])).size;
    if (drawn.some(c => !/^rgb\(/.test(c.fill)) || (counted ? kinds !== counts : kinds < 5)) fail(`coloured by ${variable} the cells are filled ${[...new Set(drawn.map(c => c.fill))].slice(0, 4).join(', ')}`);
    if (legend()[0] !== view.signal('VAR_LABEL')[variable]) fail(`coloured by ${variable} the heatmap's legend is titled ${legend()[0]}`);
    // The legend reads in the variable's own units, over its whole range. A
    // tick may stand a hair outside it: Vega labels 2 for a range from 2.001.
    const [lo, hi] = counted ? [0, Math.max(...[...sums.values()].map(sum => sum[0]))] : extent(variable);
    const read = labels(), slack = (hi - lo) * 0.05, number = l => asNumber(l.replace(/,/g, ''));
    if (read.length < 2 || (variable === 'time' ? read.some(l => !/^[A-Z][a-z]{2} \d\d$/.test(l)) : read.some(l => !(number(l) >= lo - slack && number(l) <= hi + slack))))
      fail(`coloured by ${variable}, which runs ${lo} to ${hi}, the heatmap's legend reads ${read.join(' ')}`);
    if (pointFills() !== points) fail(`colouring the heatmap by ${variable} recoloured the map's points`);
  }
  // By Count the scale runs from 0 to the fullest cell with no brush at all,
  // so a brush darkens the cells it thins and the legend holds still. A cell
  // names its count where the others name their statistic.
  await set(view, { HEAT_COLOR: 'count' });
  const fullest = Math.max(...items(view, 'heat_all').map(i => i.datum.n));
  const span = () => JSON.stringify(scaleIn(view, 'heat_view_fill').domain());
  // Each cell's fill by where it stands: a brush can change the order they are drawn in.
  const placed = () => JSON.stringify(cells().map(i => [i.datum.heat_x0, i.datum.heat_y0, i.fill]).sort((a, b) => a[0] - b[0] || a[1] - b[1]));
  const [unbrushed, countLabels, countFills, held] = [span(), labels().join(' '), placed(), rowsIn(view, 'heat_filtered')];
  if (unbrushed !== JSON.stringify([0, fullest])) fail(`by Count the heatmap's scale spans ${unbrushed}, not 0 to the fullest cell's ${fullest}`);
  const counts = cells().map(c => c.tooltip);
  if (!counts.every(t => t.Colour === `count: ${t['Quakes in selection'].toLocaleString('en-US')}`)) fail(`by Count a cell reads ${JSON.stringify(counts[0])}`);
  setBrush(view, 'BRUSH_HIST1', 'hist1_brush', 'hist1_norm', 0, 0.5);
  await view.runAsync();
  const thinned = cells().map(c => c.datum), kept = rowsIn(view, 'heat_filtered');
  if (span() !== unbrushed || labels().join(' ') !== countLabels) fail(`a brush moved the Count scale to ${span()} and its legend to ${labels().join(' ')}`);
  if (!thinned.every(d => d.cell_value === d.n) || !(kept < held) || placed() === countFills)
    fail(`under a brush the cells by Count hold ${kept} of ${held} quakes, ${thinned.every(d => d.cell_value === d.n) ? 'each at its count' : 'not each at its count'}, and are ${placed() === countFills ? 'unchanged' : 'recoloured'}`);
  view.data('BRUSH_HIST1_store', []);
  await view.runAsync();
  if (placed() !== countFills) fail('with the brush gone the cells by Count are not as they were');
  say(`heatmap colour by Count: 0 to ${fullest} quakes, legend ${countLabels}; a brush keeps ${kept} of ${held} quakes and the legend`);
  await set(view, { HEAT_COLOR: 'mag' });
  const [before, read] = [cellFills(), labels().join(' ')];
  // The points' picker is no longer the cells'.
  await set(view, { COLOR_VAR: 'depth' });
  if (cellFills() !== before) fail('colouring the points by depth recoloured the heatmap');
  // Its scale is the variable's whole range: a statistic moves the cells, not the legend.
  await set(view, { CELL_METRIC: 'max' });
  if (cellFills() === before || labels().join(' ') !== read) fail(`the cell statistic left the cells ${cellFills() === before ? 'as they were' : 'changed'} and the legend reading ${labels().join(' ')}`);
  await set(view, { CELL_METRIC: 'mean' });
  // The points' contrast is not the cells': neither its slider nor its box.
  await set(view, { COLOR_EXP_LOG: 0.5 });
  if (cellFills() !== before) fail('the colour contrast slider recoloured the heatmap');
  await set(view, { COLOR_EXP_LOG: -1, COLOR_EXP_OFF: true });
  if (cellFills() !== before) fail('the colour contrast box recoloured the heatmap');
  await set(view, { COLOR_EXP_LOG: 0, COLOR_EXP_OFF: false });
  // The cells have a contrast of their own: a slider in powers of ten, and a
  // box that makes them one colour and leaves their legend bare. Neither
  // touches the points.
  const dotFills = () => JSON.stringify(items(view, 'map_points').map(i => i.fill));
  const dots = dotFills();
  await set(view, { HEAT_EXP_LOG: 0.5 });
  if (cellFills() === before) fail('the heatmap contrast slider did not recolour the heatmap');
  if (Math.abs(view.signal('HEAT_EXP') - 10 ** 0.5) > 1e-12) fail(`the heatmap contrast slider at 0.5 gives ${view.signal('HEAT_EXP')}`);
  await set(view, { HEAT_EXP_OFF: true });
  const one = new Set(cells().map(i => i.fill));
  if (view.signal('HEAT_EXP') !== 0 || one.size !== 1) fail(`the heatmap contrast box ticked gives a contrast of ${view.signal('HEAT_EXP')} and cells in ${one.size} colours`);
  if (labels().some(t => t.trim())) fail(`with the heatmap's contrast off its legend still reads ${labels().join(' ')}`);
  if (dotFills() !== dots) fail('the heatmap contrast recoloured the points');
  await set(view, { HEAT_EXP_OFF: false, HEAT_EXP_LOG: 0 });
  if (cellFills() !== before || labels().join(' ') !== read) fail('back at a contrast of 1 the heatmap is not as it was');
  // It shares their scheme.
  await set(view, { COLOR_SCHEME: 'viridis' });
  if (cellFills() === before) fail('the colour scheme did not change the heatmap');
  // And their floor.
  const floored = cellFills(), opened = view.signal('COLOR_MIN');
  await set(view, { COLOR_MIN: opened === 0 ? 0.2 : 0 });
  if (cellFills() === floored) fail('the colour floor did not change the heatmap');
  await set(view, { COLOR_MIN: opened });
  if (cellFills() !== floored) fail(`the colour floor back at ${opened} did not put the heatmap back`);
  say(`heatmap colour: Count and ${options.length - 1} variables, each cell at the count or the mean of its quakes; legend by magnitude reads ${read}`);
}

{ // The heatmap's opacity: Count, as it was before it had a picker, or a
  // statistic of a variable over that variable's whole range, with a contrast
  // of its own. The grey cells and the coloured ones go through one scale.
  const rows = spec.datasets.eq;
  const extent = v => { const xs = rows.map(r => r[v]).filter(x => x != null); return [Math.min(...xs), Math.max(...xs)]; };
  const [times, depths] = [extent('time'), extent('depth')];
  const slot = (v, [lo, hi], bins) => Math.min(Math.floor((v - lo) / (hi - lo) * bins), bins - 1) / bins;
  const key = d => `${d.heat_x0},${d.heat_y0}`;
  const close = (a, b) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b));
  /** Each cell's values of `variable`, from `data`, by where the cell stands. */
  const valuesIn = (view, variable, data = rows) => {
    const [bx, by] = [view.signal('heat_x_bins'), view.signal('heat_y_bins')], out = new Map();
    for (const r of data) {
      if (r.time == null || r.depth == null) continue;
      const k = `${slot(r.time, times, bx)},${slot(r.depth, depths, by)}`;
      if (!out.has(k)) out.set(k, []);
      if (r[variable] != null) out.get(k).push(r[variable]);
    }
    return out;
  };
  const STATS = { mean: xs => xs.reduce((a, b) => a + b, 0) / xs.length, max: xs => Math.max(...xs), min: xs => Math.min(...xs) };
  const view = await open(compiled, FLAT);   // time by depth, coloured by significance
  const scale = () => scaleIn(view, 'heat_view_opacity');
  const grey = () => items(view, 'heat_all'), coloured = () => items(view, 'heat_filtered');
  const legend = () => heatLegends(view)[0];
  const labels = () => texts(legend()[4], 'legend-label').filter(t => t.trim()).map(t => asNumber(t.replace(/,/g, '')));

  // As it opens: Count at a contrast of 1, the scale the heatmap had, straight
  // from 0.3 at the fewest quakes a cell holds to 0.8 at the most, and the
  // legend that scale gave.
  if (view.signal('HEAT_OPACITY') !== 'count' || view.signal('HEAT_OPACITY_EXP') !== 1)
    fail(`the heatmap's opacity opens on ${view.signal('HEAT_OPACITY')} at a contrast of ${view.signal('HEAT_OPACITY_EXP')}`);
  const ns = [...grey(), ...coloured()].map(i => i.datum.n), [lo, hi] = [Math.min(...ns), Math.max(...ns)];
  if (JSON.stringify(scale().domain()) !== JSON.stringify([lo, hi])) fail(`by Count the opacity scale spans ${JSON.stringify(scale().domain())}, not the ${lo} to ${hi} quakes the cells hold`);
  const was = n => 0.3 + 0.5 * (n - lo) / (hi - lo);
  for (const [name, drawn] of [['grey', grey()], ['coloured', coloured()]]) {
    const off = drawn.filter(i => !close(i.opacity, was(i.datum.n)));
    if (off.length) fail(`as it opens, ${off.length} ${name} cells are not at the opacity their count gave them before, the first ${off[0].opacity} for ${off[0].datum.n}`);
  }
  const ticks = vega.scale('linear')().domain([lo, hi]).ticks(5);
  if (legend()[0] !== 'Quakes per cell' || labels().join(' ') !== ticks.join(' '))
    fail(`as it opens the opacity legend reads "${legend()[0]}" ${labels().join(' ')}, where a straight scale over ${lo} to ${hi} ticks ${ticks.join(' ')}`);
  const counted = [grey().length, coloured().length];

  // By a variable: here DYFI sig, which runs below zero and which a quake with
  // no magnitude lacks. Each cell is at the statistic of its quakes' values,
  // every quake for a grey cell, on a scale over the variable's whole range
  // offset as the colour's is; the legend reads in the variable's own units.
  await set(view, { HEAT_OPACITY: 'dyfi_sig' });
  const [vlo, vhi] = extent('dyfi_sig'), shift = view.signal('heatOpacityShift');
  if (!(shift <= vlo && shift < 0) || JSON.stringify(scale().domain()) !== JSON.stringify([vlo - shift, vhi - shift]))
    fail(`by DYFI sig, which runs ${vlo} to ${vhi}, the opacity scale spans ${JSON.stringify(scale().domain())} offset by ${shift}`);
  for (const metric of ['mean', 'max', 'min']) {
    await set(view, { HEAT_OPACITY_METRIC: metric });
    const values = valuesIn(view, 'dyfi_sig');
    for (const [name, drawn] of [['grey', grey()], ['coloured', coloured()]]) {
      // A cell whose quakes all lack the variable has no statistic, and is drawn at the scale's foot.
      const wrong = drawn.filter(i => { const xs = values.get(key(i.datum)); return !xs || (xs.length ? !close(i.datum.opacity_cell + shift, STATS[metric](xs)) : i.datum.opacity_cell != null || !close(i.datum.opacity_shown, vlo - shift)); });
      if (wrong.length) fail(`by the ${metric} DYFI sig, ${wrong.length} ${name} cells are not at the ${metric} of their quakes'`);
      const astray = drawn.filter(i => !close(i.opacity, scale()(i.datum.opacity_shown)));
      if (astray.length) fail(`by the ${metric} DYFI sig, ${astray.length} ${name} cells are not at the opacity the scale gives them`);
    }
    if (grey().length !== counted[0] || coloured().length !== counted[1]) fail(`by the ${metric} DYFI sig the heatmap draws ${grey().length} grey and ${coloured().length} coloured cells, not ${counted.join(' and ')}`);
  }
  const tipped = coloured().find(i => i.datum.opacity_cell != null)?.tooltip?.Opacity;
  if (!/^min DYFI sig\.: [−-]?[\d.,e+−-]+$/.test(tipped)) fail(`a cell by the min DYFI sig says ${tipped}`);
  const slack = (vhi - vlo) * 0.05;
  if (legend()[0] !== 'DYFI sig.' || labels().length < 2 || labels().some(v => !(v >= vlo - slack && v <= vhi + slack)))
    fail(`by DYFI sig, which runs ${vlo} to ${vhi}, the opacity legend reads "${legend()[0]}" ${labels().join(' ')}`);
  await set(view, { HEAT_OPACITY_METRIC: 'mean' });

  // A contrast of its own: in powers of ten, as the colour's, moving the
  // opacities and nothing else.
  const fills = () => JSON.stringify(coloured().map(i => [key(i.datum), i.fill]).sort());
  const [before, coloursBefore] = [JSON.stringify(coloured().map(i => i.opacity)), fills()];
  await set(view, { HEAT_OPACITY_EXP_LOG: 0.5 });
  if (!close(view.signal('HEAT_OPACITY_EXP'), 10 ** 0.5) || !close(scale().exponent(), 10 ** 0.5)) fail(`the opacity contrast at 0.5 gives a power of ${view.signal('HEAT_OPACITY_EXP')}`);
  if (JSON.stringify(coloured().map(i => i.opacity)) === before) fail('the opacity contrast left the cells as they were');
  if (fills() !== coloursBefore) fail('the opacity contrast recoloured the cells');
  if (coloured().some(i => !close(i.opacity, scale()(i.datum.opacity_shown)))) fail('at a contrast of 10^0.5 a cell is not where the scale puts it');
  await set(view, { HEAT_OPACITY_EXP_LOG: 0 });
  if (JSON.stringify(coloured().map(i => i.opacity)) !== before) fail('the opacity contrast back at 0 left the cells changed');

  // A brush thins the coloured cells but moves neither the scale nor the grey ones.
  const [span, greyBefore, held] = [JSON.stringify(scale().domain()), JSON.stringify(grey().map(i => [key(i.datum), i.opacity]).sort()), rowsIn(view, 'heat_filtered')];
  setBrush(view, 'BRUSH_HIST1', 'hist1_brush', 'hist1_norm', 0, 0.5);
  await view.runAsync();
  if (JSON.stringify(scale().domain()) !== span) fail(`a brush moved the opacity scale from ${span} to ${JSON.stringify(scale().domain())}`);
  if (JSON.stringify(grey().map(i => [key(i.datum), i.opacity]).sort()) !== greyBefore) fail('a brush changed the grey cells\' opacity');
  if (!(rowsIn(view, 'heat_filtered') < held)) fail(`a brush left the coloured cells holding ${rowsIn(view, 'heat_filtered')} of ${held} quakes`);
  view.data('BRUSH_HIST1_store', []);
  await view.runAsync();

  // Count as the colour reads the fullest cell off a scale of its own, so it
  // holds whatever the opacity shows.
  await set(view, { HEAT_COLOR: 'count' });
  const fullest = Math.max(...grey().map(i => i.datum.n));
  if (JSON.stringify(scaleIn(view, 'heat_view_fill').domain()) !== JSON.stringify([0, fullest]))
    fail(`coloured by Count with the opacity by DYFI sig, the colour scale spans ${JSON.stringify(scaleIn(view, 'heat_view_fill').domain())}, not 0 to ${fullest}`);
  await set(view, { HEAT_COLOR: 'sig' });

  // A cell none of whose quakes has the variable stays, at the faintest, and
  // says so: no MMI at all in the deepest row of cells.
  const by = view.signal('heat_y_bins'), deepest = (by - 1) / by;
  const blank = rows.map(r => (r.depth != null && slot(r.depth, depths, by) === deepest ? { ...r, mmi: null } : r));
  const sparse = await open(compile({ ...spec, datasets: { eq: blank } }), { ...FLAT, HEAT_OPACITY: 'mmi' });
  const bare = items(sparse, 'heat_all').filter(i => i.datum.heat_y0 === deepest);
  const held2 = rows.filter(r => r.time != null && r.depth != null).length;
  if (rowsIn(sparse, 'heat_all') !== held2) fail(`with no MMI in the deepest row the grey cells hold ${rowsIn(sparse, 'heat_all')} of ${held2} quakes`);
  if (!bare.length || bare.some(i => !close(i.opacity, 0.3) || i.datum.opacity_cell != null)) fail(`the deepest grey cells, with no MMI, are at ${bare.map(i => i.opacity).join(', ')}`);
  const said = items(sparse, 'heat_filtered').find(i => i.datum.heat_y0 === deepest)?.tooltip?.Opacity;
  if (said !== 'mean MMI (or CDI): none') fail(`a cell with no MMI says ${said}`);
  say(`heatmap opacity: Count opens as it was, ${lo} to ${hi} quakes, legend ${ticks.join(' ')}; by DYFI sig ${scale().domain().map(v => v.toFixed(0)).join(' to ')} offset by ${shift}, mean, max and min per cell; a brush moves neither its scale nor the grey cells; ${bare.length} cells with no MMI stay, at 0.3`);
}

{ // Log axes: bins of equal width in sign(v) * log(1 + |v|). Both boxes start
  // unticked here; the chart opens with them ticked.
  const view = await open(compiled, { ...FLAT, HEAT_X: 'depth', HEAT_Y: 'felt', heat_x_bins: 12, heat_y_bins: 8,
    HEAT_X_LOG: false, HEAT_Y_LOG: false });
  const rows = spec.datasets.eq;
  const T = v => (v < 0 ? -1 : 1) * Math.log(1 + Math.abs(v)), U = t => (t < 0 ? -1 : 1) * (Math.exp(Math.abs(t)) - 1), same_ = v => v;
  const span = (v, f) => { const xs = rows.map(r => r[v]).filter(x => x != null).map(f); const lo = Math.min(...xs); return [lo, (Math.max(...xs) - lo) || 1]; };
  // The cells worked out here: which each quake falls in, and how many.
  const expected = (x, fx, bx, y, fy, by) => {
    const [[xlo, xreach], [ylo, yreach]] = [span(x, fx), span(y, fy)], counts = new Map();
    for (const r of rows) {
      if (r[x] == null || r[y] == null) continue;
      const key = `${Math.min(Math.floor((fx(r[x]) - xlo) / xreach * bx), bx - 1) / bx},${Math.min(Math.floor((fy(r[y]) - ylo) / yreach * by), by - 1) / by}`;
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    return JSON.stringify([...counts].map(([key, n]) => `${key},${n}`).sort());
  };
  const drawn = name => JSON.stringify(items(view, name).map(i => `${i.datum.heat_x0},${i.datum.heat_y0},${i.datum.n}`).sort());
  const linear = drawn('heat_all');
  if (linear !== expected('depth', same_, 12, 'felt', same_, 8)) fail('depth by felt reports, unlogged, is not binned evenly in the values');
  await set(view, { HEAT_X_LOG: true });
  if (drawn('heat_all') !== expected('depth', T, 12, 'felt', same_, 8)) fail('with Log X ticked, depth is not binned evenly in its logarithm');
  await set(view, { HEAT_Y_LOG: true });
  const logged = drawn('heat_all');
  if (logged !== expected('depth', T, 12, 'felt', T, 8)) fail('with both boxes ticked, depth by felt reports is not binned evenly in their logarithms');
  if (logged === linear) fail('ticking the log boxes left the heatmap as it was');
  if (drawn('heat_filtered') !== logged) fail('on log axes the coloured cells and the grey disagree');
  // A cell's tooltip names the values at its edges, not their logarithms.
  const [dlo, dreach] = span('depth', T), [flo, freach] = span('felt', T);
  const parse = text => text.split(': ')[1].split(' to ').map(asNumber);
  const close = (a, b) => Math.abs(a - b) <= 6e-4 * Math.max(1, Math.abs(b));
  let tips = 0;
  for (const name of ['heat_all', 'heat_filtered']) for (const cell of items(view, name)) {
    const d = cell.datum, [x0, x1] = parse(cell.tooltip.X), [y0, y1] = parse(cell.tooltip.Y);
    const want = [U(dlo + d.heat_x0 * dreach), U(dlo + d.heat_x1 * dreach), U(flo + d.heat_y0 * freach), U(flo + d.heat_y1 * freach)];
    if (![x0, x1, y0, y1].every((v, i) => close(v, want[i]))) { fail(`a log cell reads ${cell.tooltip.X} and ${cell.tooltip.Y}; its edges are at ${want.map(v => v.toPrecision(4)).join(', ')}`); break; }
    tips++;
  }
  // Round ticks: 0, then 1, 2 and 5 times each power of ten, either side of
  // zero. Each end of the range is labelled with its own value, by the tick
  // first past it; every other label is a round value in the range, clear of
  // the ends' labels, and every round value left bare stands too near an end.
  // Worked out here from the rows.
  const round = [0]; for (let k = 0; k < 8; k++) for (const c of [1, 2, 5]) round.push(c * 10 ** k, -c * 10 ** k);
  const within = v => { const xs = rows.map(r => r[v]).filter(x => x != null), [lo, hi] = [Math.min(...xs), Math.max(...xs)]; return round.filter(c => c >= lo && c <= hi).sort((a, b) => a - b); };
  const number = l => asNumber(l.replace(/,/g, ''));
  const plot = name => { let g; walk(view.scenegraph().root, n => { if (n.marktype === 'group' && n.name === `${name}_group`) g = n.items[0]; }); return g; };
  const seen = [];
  const extentOf = v => { const xs = rows.map(r => r[v]).filter(x => x != null); return [Math.min(...xs), Math.max(...xs)]; };
  for (const [x, y] of [['felt', 'depth'], ['lat', 'sig'], ['dyfi_sig', 'lon'], ['pager_sig', 'felt']]) {
    await set(view, { HEAT_X: x, HEAT_Y: y, HEAT_X_LOG: true, HEAT_Y_LOG: true });
    const area = plot('heat_view');
    for (const [variable, orient] of [[x, 'bottom'], [y, 'left']]) {
      const axis = axisOf(view, 'heat_view', orient), want = within(variable);
      for (const problem of endsHeld(view, 'heat_view', orient, orient === 'bottom' ? area.width : area.height, extentOf(variable), { round: want }))
        fail(`a log axis for ${variable}: ${problem}`);
      if (!axis.hidden) fail(`a log axis for ${variable} hides no tick outside its range`);
      if (orient === 'bottom') seen.push(`${variable} ${axis.labels.join(' ')}`);
    }
    // The cells are where they were binned: each a slice of the plot.
    const { width, height } = plot('heat_view');
    const astray = items(view, 'heat_all').filter(c => Math.abs(c.x - c.datum.heat_x0 * width) > 1e-6 || Math.abs(c.y - (1 - c.datum.heat_y1) * height) > 1e-6
      || Math.abs(c.width - width / 12) > 1e-6 || Math.abs(c.height - height / 8) > 1e-6);
    if (astray.length) fail(`on log axes ${astray.length} ${x} by ${y} cells are not drawn where they were binned`);
  }
  // Every variable in turn: round ticks wherever three or more round values
  // lie in its range, however narrow that is -- 0 to 9 spans less than a
  // factor of ten and holds 0, 1, 2 and 5 -- and six even ticks where fewer do.
  const paths = { round: [], even: [] }, LOG = spec.config.params.find(p => p.name === 'LOG_TICKS').value;
  for (const variable of spec.params.find(p => p.name === 'HEAT_X').bind.options.filter(v => v !== 'time')) {
    await set(view, { HEAT_X: variable, HEAT_Y: 'time' });
    const want = within(variable), handed = view.signal('heatXTicks');
    if (want.length >= 3 ? JSON.stringify(handed) !== JSON.stringify(LOG) : handed.length !== 6)
      fail(`a log axis for ${variable}, with ${want.length} round values in its range (${want.join(' ')}), is handed ${handed.length} ticks`);
    for (const problem of endsHeld(view, 'heat_view', 'bottom', plot('heat_view').width, extentOf(variable), { round: want.length >= 3 ? want : null }))
      fail(`a log axis for ${variable}: ${problem}`);
    paths[want.length >= 3 ? 'round' : 'even'].push(variable);
  }
  if (!paths.round.includes('cdi') || !paths.even.includes('mag')) fail(`round ticks for ${paths.round.join(', ')}; even for ${paths.even.join(', ')}`);
  // An axis with fewer than three round values in its range: six evenly
  // spaced ticks instead, each reading the value it stands at.
  await set(view, { HEAT_X: 'mag', HEAT_Y: 'time' });
  const narrow = axisOf(view, 'heat_view', 'bottom'), read = narrow.labels.map(number);
  const mags = rows.map(r => r.mag).filter(v => v != null), stand = view.signal('heatXTicks').map(U).sort((a, b) => a - b);
  const gaps = stand.slice(1).map((v, i) => v - stand[i]);
  // Six ticks from the lowest to the highest, further apart in value the
  // further along. At this width Vega may drop every other label for room.
  if (stand.length !== 6 || Math.abs(stand[0] - Math.min(...mags)) > 1e-6 || Math.abs(stand[5] - Math.max(...mags)) > 1e-6 || gaps.some((g, i) => !(g > 0) || (i && !(g > gaps[i - 1]))))
    fail(`a log axis for magnitude, ${Math.min(...mags)} to ${Math.max(...mags)}, has ticks at ${stand.map(v => v.toFixed(2)).join(' ')}`);
  if (read.length < 3 || read.some(v => !stand.some(t => Math.abs(t - v) < 0.006))) fail(`a log axis for magnitude with ticks at ${stand.map(v => v.toFixed(2)).join(' ')} is labelled ${narrow.labels.join(' ')}`);
  await set(view, { HEAT_X: 'felt', HEAT_Y: 'time' });
  // Time has no logarithm worth drawing: its box does nothing.
  const dated = drawn('heat_all');
  if (dated !== expected('felt', T, 12, 'time', same_, 8)) fail('with Log Y ticked, a time axis is not binned evenly in time');
  await set(view, { HEAT_X: 'depth', HEAT_Y: 'felt', HEAT_X_LOG: false, HEAT_Y_LOG: false });
  if (drawn('heat_all') !== linear) fail('unticking the log boxes did not bring the cells back');
  say(`log axes: depth by felt reports binned evenly in log(1 + |v|), ${tips} tooltips at their cells' edges; round ticks ${seen.join(' | ')}; round for ${paths.round.join(', ')}, even for ${paths.even.join(', ')}; magnitude ${narrow.labels.join(' ')}`);
}

{ // Jonathan: "update axis labels so that the end of the range is always
  // shown". Every heatmap axis does, linear and time as well as log: a linear
  // axis's nice ticks run a step past each end and the first past each is
  // labelled with the end; a time axis's six ticks run from end to end. A
  // label too near an end's is left bare, with its tick and grid line.
  const view = await open(compiled, FLAT);
  const rows = spec.datasets.eq;
  const extentOf = v => { const xs = rows.map(r => r[v]).filter(x => x != null).map(Number); return [Math.min(...xs), Math.max(...xs)]; };
  let group;
  walk(view.scenegraph().root, n => { if (n.marktype === 'group' && n.name === 'heat_view_group') group = n.items[0]; });
  const seen = [];
  for (const [x, y] of [['mag', 'depth'], ['time', 'sig'], ['lat', 'time'], ['dyfi_sig', 'felt']]) {
    await set(view, { HEAT_X: x, HEAT_Y: y, HEAT_X_LOG: false, HEAT_Y_LOG: false });
    for (const [variable, orient, upper] of [[x, 'bottom', 'X'], [y, 'left', 'Y']]) {
      const time = variable === 'time' ? view.signal(`heat${upper}TimeFormat`) : null;
      for (const problem of endsHeld(view, 'heat_view', orient, orient === 'bottom' ? group.width : group.height, extentOf(variable), { time }))
        fail(`a ${time ? 'time' : 'linear'} axis for ${variable}: ${problem}`);
      // The nice ticks run a step past each end, and only the first past each is drawn.
      if (!time) {
        const handed = view.signal(`heat${upper}Ticks`), step = view.signal(`heat${upper}Step`);
        if (!(handed[0] < 0 && handed[0] > -step - 1e-9 && handed.at(-1) > 1 && handed.at(-2) <= 1 + step)) fail(`a linear axis for ${variable} is handed ${handed.map(t => t.toFixed(3)).join(' ')}`);
      }
    }
    seen.push(`${x} by ${y}: ${axisOf(view, 'heat_view', 'bottom').labels.join(' ')} | ${axisOf(view, 'heat_view', 'left').labels.join(' ')}`);
  }
  say(`heatmap axes label both ends: ${seen.join('; ')}`);
}

{ // One quake, on log axes and coloured by time: nothing has any range.
  const logged = errors.length;
  const view = await open(compile((() => { const one = structuredClone(spec); one.datasets.eq = [spec.datasets.eq.find(r => Object.values(r).every(v => v != null))]; return one; })()),
    { ...FLAT, HEAT_X: 'felt', HEAT_Y: 'depth', HEAT_X_LOG: true, HEAT_Y_LOG: true, HEAT_COLOR: 'time' });
  for (const name of ['heat_all', 'heat_filtered']) {
    const drawn = items(view, name);
    if (drawn.length !== 1 || ![drawn[0].x, drawn[0].y, drawn[0].width, drawn[0].height].every(Number.isFinite) || !(drawn[0].width > 0))
      fail(`one quake on log axes drew ${drawn.length} cells in ${name}`);
  }
  const labels = axes(view, 'heat_view').labels;
  if (labels.some(l => !Number.isFinite(asNumber(l.replace(/,/g, ''))))) fail(`one quake on log axes is labelled ${labels.join(' ')}`);
  if (errors.length > logged) fail('one quake on log axes made the dataflow log errors');
}

{ // The colour inputs repaint the basemap and the canvas. The water and the
  // land have no input: three sliders each, a hue in degrees and a saturation
  // and a lightness in percent.
  const view = await open(compiled);
  const land = () => items(view, 'land')[0].fill, water = () => items(view, 'water')[0].fill;
  const before = [land(), view.background()];
  // They open on the colours Jonathan set on 2026-11-30: the water at a hue
  // of 230, saturation 100 and lightness 95, the land at 200, 75 and 90.
  const near = (fill, r, g, b) => { const m = /^rgb\((\d+), (\d+), (\d+)\)$/.exec(fill); return !!m && [r, g, b].every((c, i) => Math.abs(+m[i + 1] - c) <= 1); };
  if (!near(water(), 229, 234, 255)) fail(`the water opens filled ${water()}, not rgb(229, 234, 255)`);
  if (!near(land(), 210, 236, 249)) fail(`the land opens filled ${land()}, not rgb(210, 236, 249)`);
  for (const [name, read] of [['WATER', water], ['LAND', land]]) {
    const opens = Object.fromEntries(['H', 'S', 'L'].map(part => [`${name}_${part}`, view.signal(`${name}_${part}`)]));
    const at = async signals => { await set(view, { ...opens, ...signals }); return read(); };
    const seen = {
      red: await at({ [`${name}_H`]: 0, [`${name}_S`]: 100, [`${name}_L`]: 50 }),
      round: await at({ [`${name}_H`]: 360, [`${name}_S`]: 100, [`${name}_L`]: 50 }),
      green: await at({ [`${name}_H`]: 120, [`${name}_S`]: 100, [`${name}_L`]: 50 }),
      grey: await at({ [`${name}_S`]: 0, [`${name}_L`]: 50 }),
      black: await at({ [`${name}_L`]: 0 }),
      white: await at({ [`${name}_L`]: 100 }),
    };
    const want = { red: 'rgb(255, 0, 0)', round: 'rgb(255, 0, 0)', green: 'rgb(0, 255, 0)', grey: 'rgb(128, 128, 128)', black: 'rgb(0, 0, 0)', white: 'rgb(255, 255, 255)' };
    for (const [what, fill] of Object.entries(want)) if (seen[what] !== fill) fail(`${name}'s sliders at ${what} fill it ${seen[what]}, not ${fill}`);
    await set(view, opens);
  }
  await set(view, { LAND_H: 0, LAND_S: 100, LAND_L: 50, CANVAS: '#000000' });
  const after = [land(), view.background()];
  say(`colours: land ${before[0]} -> ${after[0]}, canvas ${before[1]} -> ${after[1]}; hue, saturation and lightness each reach their ends`);
  if (after[0] !== 'rgb(255, 0, 0)') fail(`the land is filled ${after[0]} with its sliders at 0, 100, 50`);
  if (after[1] !== '#000000') fail(`the canvas is ${after[1]} after setting CANVAS to #000000`);
  const stroke = items(view, 'land')[0].stroke;
  await set(view, { BORDER: '#00ff00' });
  if (stroke === items(view, 'land')[0].stroke) fail('BORDER did not change the country borders');
  await set(view, { WATER_H: 240, WATER_S: 100, WATER_L: 50, GRATICULE: '#ffff00' });
  if (water() !== 'rgb(0, 0, 255)') fail(`the water is filled ${water()} with its sliders at 240, 100, 50`);
  if (items(view, 'graticule')[0].stroke !== '#ffff00') fail('GRATICULE did not change the graticule');
  // Axes are drawn in the graticule's colour and text in the borders'.
  const painted = (role, key) => {
    const found = new Set();
    walk(view.scenegraph().root, n => { if (n.marktype && n.role === role) for (const i of n.items) found.add(i[key]); });
    return [...found].join(' ');
  };
  for (const role of ['axis-domain', 'axis-tick', 'axis-grid'])
    if (painted(role, 'stroke') !== '#ffff00') fail(`${role} is drawn ${painted(role, 'stroke')} with the graticule set to #ffff00`);
  for (const role of ['axis-label', 'axis-title', 'legend-label', 'legend-title'])
    if (painted(role, 'fill') !== '#00ff00') fail(`${role} is drawn ${painted(role, 'fill')} with the borders set to #00ff00`);
  if (items(view, 'map_readout')[0].fill !== '#00ff00') fail('the readout does not follow the borders colour');
  // The globe sits in the middle of the 500 x 400 map.
  const globe = items(view, 'water')[0].bounds;
  const centre = [(globe.x1 + globe.x2) / 2, (globe.y1 + globe.y2) / 2];
  if (Math.abs(centre[0] - 250) > 1 || Math.abs(centre[1] - 200) > 1) fail(`the globe is centred at ${centre.map(c => c.toFixed(0))}, not 250, 200`);
  // The readout counts the rows the table handed over.
  const readout = items(view, 'map_readout')[0].text;
  say(`readout: ${readout}`);
  if (readout !== `${ROWS} earthquakes`) fail(`the map reads "${readout}" over ${ROWS} quakes`);
}

{ // A one-day query: date-only ticks would all read the same day.
  const day = structuredClone(spec);
  const t0 = Date.UTC(2026, 7, 1, 3);
  day.datasets.eq.forEach((r, i) => { if (r.time != null) r.time = t0 + Math.round(i * 24 * 3600e3 / ROWS); });
  const view = await open(compile(day), FLAT);
  const numeric = l => Number.isFinite(Number(l));
  const ticks = axes(view, 'heat_view').labels.filter(l => !numeric(l));
  say(`heatmap time ticks over one day: ${ticks.join(', ')}`);
  if (ticks.length < 2 || new Set(ticks).size !== ticks.length) fail(`a one-day heatmap repeats its time labels: ${ticks.join(', ')}`);
  // The time histogram spans the quakes, not the whole days they fall in.
  const [from, to] = view.signal('hist1Extent').map(d => +d);
  const bars = items(view, 'hist1_all').length;
  const drawn = view.signal('hist1_bins');
  say(`one-day query: time axis spans ${((to - from) / 3600e3).toFixed(1)} h, ${bars} of ${drawn} bars drawn`);
  if (to - from > 25 * 3600e3) fail(`a one-day query drew a time axis ${((to - from) / 3600e3).toFixed(0)} hours long`);
  if (bars < drawn - 2) fail(`a one-day query filled ${bars} of ${drawn} time bars`);
}

// A query of one quake: every variable has no range at all.
const lone = structuredClone(spec);
lone.datasets.eq = [spec.datasets.eq.find(r => Object.values(r).every(v => v != null))];
const loneCompiled = compile(lone);
{
  const logged = errors.length;
  const view = await open(loneCompiled, FLAT);
  for (const name of ['hist1_all', 'hist2_all', 'hist3_all']) {
    const bars = items(view, name);
    if (bars.length !== 1 || ![bars[0].x, bars[0].width].every(Number.isFinite) || !(bars[0].width > 0))
      fail(`one quake drew ${bars.length} bars in ${name} (x ${bars[0]?.x}, width ${bars[0]?.width})`);
  }
  const labels = [...axes(view, 'hist2_view').labels, ...axes(view, 'hist3_view').labels];
  const numeric = labels.filter(l => Number.isFinite(asNumber(l)));
  if (numeric.length !== labels.length) fail(`one quake labelled a histogram axis ${labels.join(' ')}`);
  for (const name of ['heat_all', 'heat_filtered']) {
    const drawn = items(view, name);
    if (drawn.length !== 1 || ![drawn[0].x, drawn[0].y, drawn[0].width, drawn[0].height].every(Number.isFinite))
      fail(`one quake drew ${drawn.length} cells in ${name}`);
  }
  const cell = items(view, 'heat_filtered')[0]?.datum.cell_value;
  if (!Number.isFinite(cell)) fail(`one quake's heatmap cell is coloured by ${cell}`);
  if (errors.length > logged) fail('one quake made the dataflow log errors');
  say(`one quake: one bar in each histogram, one heatmap cell, ${labels.length} finite tick labels`);
}

{ // The page lays the camera's controls over a gap under the map, and fits
  // the chart to its well by asking for wider plots. Both lean on geometry:
  // where the map ends, and that the room the axes and legends take does not
  // depend on how wide the plots are.
  const place = (view, name) => {
    let found;
    (function down(mark, ox, oy) {
      for (const item of mark.items || []) {
        const [x, y] = mark.marktype === 'group' ? [ox + (item.x || 0), oy + (item.y || 0)] : [ox, oy];
        if (mark.marktype === 'group' && mark.name === `${name}_group`) found = { x, y, width: item.width, height: item.height };
        for (const child of item.items || []) down(child, x, y);
      }
    })(view.scenegraph().root, 0, 0);
    return found;
  };
  const drawnWidth = async view => parseFloat((await view.toSVG()).match(/<svg[^>]*\bwidth="([\d.]+)"/)[1]);
  const narrow = await open(compiled);
  const wide = await open(compile(buildSpec(ROWS, { plots: 1100, hist: 640 })));
  const [map, time] = [place(narrow, 'map_view'), place(narrow, 'hist1_view')];
  const gap = time.y - (map.y + map.height);
  const above = narrow.origin()[1] + map.y;   // what sits above the map inside the chart's padding
  say(`layout: map ${map.width} x ${map.height}, ${above.toFixed(0)} px below the chart's top padding; ${gap.toFixed(0)} px gap under it`);
  if (above < 0 || above > 12) fail(`the map starts ${above.toFixed(0)} px down, but the control strip is placed for 0 to 12`);
  if (gap < 150) fail(`the gap under the map is ${gap.toFixed(0)} px, too small for the camera's strip`);
  // The heatmap's controls stand above the chart, so it reaches 100 px past
  // the map's foot, into the room they left, and stops 60 px above the first
  // histogram: room for its axis and the gap under a histogram's.
  const heat = place(narrow, 'heat_view');
  if (heat.height !== map.height + 100 || Math.abs(heat.y - map.y) > 1 || Math.abs(time.y - (heat.y + heat.height) - 60) > 1)
    fail(`the heatmap is ${heat.height} px tall at ${heat.y}, ${(time.y - heat.y - heat.height).toFixed(0)} px above the first histogram; the map is ${map.height} at ${map.y}`);
  const rows = [1, 2, 3].map(n => place(narrow, `hist${n}_view`));
  say(`layout: map x ${map.x.toFixed(0)}, heatmap x ${heat.x.toFixed(0)}, histograms x ${rows[0].x.toFixed(0)} wide ${rows[0].width}, tops ${rows.map(r => r.y.toFixed(0)).join(' ')}`);
  if (rows.some(r => r.height !== 50) || !(rows[0].y < rows[1].y && rows[1].y < rows[2].y)) fail(`the histograms are not three 50 px rows: ${JSON.stringify(rows)}`);
  // chart_fit.js finds each view in the drawn SVG by its group's class and
  // reads its plot from that group's background.
  const svg = await narrow.toSVG();
  for (const name of ['map_view_group', 'heat_view_group', 'hist1_view_group', 'hist2_view_group', 'hist3_view_group'])
    if (!new RegExp(`<g class="[^"]*\\b${name}\\b[^"]*"[^>]*>\\s*<g[^>]*>\\s*<path class="background"`).test(svg))
      fail(`the drawn chart has no ${name} with a background for the page to measure`);
  const [w0, w1] = [await drawnWidth(narrow), await drawnWidth(wide)];
  const [o0, o1] = [w0 - narrow.signal('PLOT_WIDTH'), w1 - wide.signal('PLOT_WIDTH')];
  say(`width: plots of ${narrow.signal('PLOT_WIDTH')} draw ${w0.toFixed(0)} px wide, plots of ${wide.signal('PLOT_WIDTH')} draw ${w1.toFixed(0)} (overhead ${o0.toFixed(0)} and ${o1.toFixed(0)})`);
  if (place(wide, 'map_view').width !== 682 || place(wide, 'heat_view').width !== 418) fail('plots of 1100 did not draw a 682 px map beside a 418 px heatmap');
  if ([1, 2, 3].some(n => place(wide, `hist${n}_view`).width !== 640)) fail('a histogram width of 640 was not drawn');
  // The histograms must stay narrower than the top row, or the chart's width
  // would be theirs and the room measured around the plots would be wrong.
  if (!(w1 > place(wide, 'hist1_view').x + 640)) fail('the histogram row is wider than the map and heatmap row');
  if (Math.abs(o0 - o1) > 12) fail(`the room around the plots changed from ${o0.toFixed(0)} to ${o1.toFixed(0)} px with their width`);
}

{ // assets/chart_fit.js, run against a stand-in for the page.
  const page = { wellWidth: 1228, svgWidth: 0, empty: false, sent: [] };
  const styled = {};
  // The page as a browser would report it: the wrapper the overlaid controls
  // are positioned against starts at 114, 300, and each view's plot is where
  // the chart drew it.
  const drawn = {
    map: { left: 168, top: 311, width: 500, height: 400 }, heat: { left: 900, top: 311, width: 300, height: 400 },
    hist1: { left: 168, top: 877, width: 500, height: 50 }, hist2: { left: 168, top: 973, width: 500, height: 50 },
    hist3: { left: 168, top: 1069, width: 500, height: 50 },
  };
  const plotOf = selector => {
    const view = page.empty ? null : Object.keys(drawn).find(v => selector.includes(`.${v}_view_group path.background`));
    return view ? { getBoundingClientRect: () => drawn[view] } : null;
  };
  // The chart itself: drawn from the wrapper's corner, 900 px tall. Or, with
  // `empty`, what a new spec is before Vega has run it: an svg 20 px square
  // with no view in it.
  const chart = () => ({
    getBoundingClientRect: () => (page.empty ? { left: 114, top: 300, right: 134, bottom: 320, width: 20 }
      : { left: 114, top: 300, right: 114 + page.svgWidth, bottom: 1200, width: page.svgWidth }),
    querySelector: plotOf,
  });
  const stage = {
    getBoundingClientRect: () => ({ left: 114, top: 300 }),
    querySelector: selector => (!page.svgWidth ? null : selector === '.linked-views svg' ? chart() : plotOf(selector)),
  };
  const well = {
    clientWidth: 0,
    style: { setProperty: (name, value) => { styled[name] = value; }, getPropertyValue: name => styled[name] || '' },
    querySelector: selector => {
      if (selector === '.chart-stage') return stage;
      if (selector === '.linked-views svg' && page.svgWidth) return chart();
      return null;
    },
  };
  const NO_UPDATE = Symbol('no_update');
  const sandbox = {
    window: { dash_clientside: { no_update: NO_UPDATE, set_props: (id, props) => page.sent.push([id, props]) }, addEventListener() {} },
    document: { getElementById: id => (id === 'visualizer_output' ? Object.assign(well, { clientWidth: page.wellWidth }) : null) },
    getComputedStyle: () => ({ paddingLeft: '14px', paddingRight: '14px' }),
    setTimeout, clearTimeout,
  };
  vm.runInNewContext(readFileSync(join(REPO, 'src/earthquake_dashboard/assets/chart_fit.js'), 'utf8'), sandbox);
  const { fit } = sandbox.window.dash_clientside.chart;
  const show = v => (typeof v === 'symbol' ? 'no_update' : JSON.stringify(v));
  const expect = (got, want, what) => { if (show(got) !== show(want)) fail(`chart_fit: ${what}: got ${show(got)}, expected ${show(want)}`); };
  // Beside a histogram go its controls and the colours, 12 px in from the
  // chart's edge: 676 px, past a 54 px axis.
  const histFor = room => Math.max(240, room - 2 - 54 - 676);
  // 1200 px of room. Nothing drawn yet: a guess of 420 px for axes and legends.
  expect(fit(1, undefined, undefined, null), { plots: 1200 - 420 - 2, hist: histFor(1200) }, 'first widths, from the guess');
  expect(Object.keys(styled).length, 0, 'positions reported before any chart is drawn');
  // Drawn at 778 (spec 'a'): the chart came out 1150 wide, so the overhead is really 372.
  page.svgWidth = 1150;
  expect(fit(1, { PLOT_WIDTH: 778 }, { plots: 778, hist: 468 }, 'a'), { plots: 1200 - 372 - 2, hist: 468 }, 'second widths, from the measurement');
  // Redrawn at 826 (spec 'b'): it fits, to within a few pixels. Leave it alone.
  page.svgWidth = 1196;
  expect(fit(1, { PLOT_WIDTH: 826 }, { plots: 826, hist: 468 }, 'b'), NO_UPDATE, 'a chart that fits');
  // The stylesheet is told where every view is, measured from that wrapper.
  expect(Object.keys(styled).length, 22, 'positions reported: four sides of five views, and the chart\'s corner');
  // The colours go in the chart's bottom right corner, which is not the
  // heatmap's: the heatmap's legend stands to its right.
  expect([styled['--chart-right'], styled['--chart-bottom']].join(' '), '1196px 900px', 'where the chart ends');
  expect([styled['--map-left'], styled['--map-top'], styled['--map-width'], styled['--map-height']].join(' '), '54px 11px 500px 400px', 'where the map is');
  expect([styled['--heat-left'], styled['--heat-top'], styled['--heat-width']].join(' '), '786px 11px 300px', 'where the heatmap is');
  expect([styled['--hist1-top'], styled['--hist2-top'], styled['--hist3-top'], styled['--hist3-height']].join(' '), '577px 673px 769px 50px', 'where the histograms are');
  // A control moves and a legend grows 40 px. That must not redraw the chart:
  // a redraw is a new spec, and a new spec clears the brushes. The heatmap
  // moved along with the legend, though, and its controls should follow.
  page.svgWidth = 1236;
  drawn.heat.left = 940;
  expect(fit(1, { PLOT_WIDTH: 826, OPACITY_VAR: 'depth' }, { plots: 826, hist: 468 }, 'b'), NO_UPDATE, 'a control that widens the chart');
  expect(styled['--heat-left'], '826px', 'the heatmap after a legend grew');
  expect(styled['--chart-right'], '1236px', 'the chart\'s right edge after a legend grew');
  // The window narrows to 1000 px of room. The overhead is the one measured
  // when spec 'b' was drawn, not whatever a control has made of it since, and
  // the histograms give up the same 200 px.
  page.wellWidth = 1028;
  expect(fit(2, { PLOT_WIDTH: 826 }, { plots: 826, hist: 468 }, 'b'), { plots: 1000 - 370 - 2, hist: histFor(1000) }, 'a narrower window');
  // The answer is on its way; the chart on screen is still the old one.
  expect(fit(2, { PLOT_WIDTH: 826, rotate0_deg: 41 }, { plots: 628, hist: 268 }, 'b'), NO_UPDATE, 'waiting for the redraw');
  // If the overhead kept changing with the width, it gives up after three
  // redraws for one resize...
  const unsettled = token => {
    let asked = { plots: 628, hist: 268 }, refits = 0;
    for (let i = 0; i < 10; i++) {
      page.svgWidth = asked.plots + (i % 2 ? 370 : 470);
      const next = fit(token, { PLOT_WIDTH: asked.plots }, asked, `${token}-${i}`);
      if (next === NO_UPDATE) break;
      asked = next; refits++;
    }
    return refits;
  };
  // The narrower window above was this resize's first redraw, so two remain.
  expect(unsettled(2), 2, 'further redraws before giving up on a chart that never settles');
  // ...and a later resize is still answered, with three of its own.
  expect(unsettled(3), 3, 'redraws after a later resize');
  // A window too narrow for the controls beside a histogram still leaves it 240 px.
  page.wellWidth = 728;
  expect(fit(4, { PLOT_WIDTH: 628 }, { plots: 628, hist: 268 }, 'z').hist, 240, 'the narrowest histogram');
  // A window dragged narrower in steps. Spec 'm' is drawn and fits 1200 px of
  // room with 370 px around its plots.
  page.wellWidth = 1228;
  page.svgWidth = 1196;
  expect(fit(5, { PLOT_WIDTH: 826 }, { plots: 826, hist: 468 }, 'm'), NO_UPDATE, 'a chart that fits, before the drag');
  // The next step lands while spec 'n' is on the page but not yet run: an
  // empty svg, and signals that are still the last chart's. Measured, that is
  // 20 - 826 px around the plots, and plots of 1804 px in 1000 px of room. It
  // is not measured: the answer comes from the 370 px that are known, and the
  // places of the last chart stand.
  page.wellWidth = 1028;
  page.empty = true;
  expect(fit(6, { PLOT_WIDTH: 826 }, { plots: 826, hist: 468 }, 'n'), { plots: 1000 - 370 - 2, hist: histFor(1000) }, 'a resize while the new chart is an empty svg');
  expect(styled['--chart-right'], '1196px', 'the chart\'s right edge while the new chart is an empty svg');
  // Then 'n' is drawn, and it is measured as any chart is.
  page.empty = false;
  page.svgWidth = 998;
  expect(fit(6, { PLOT_WIDTH: 628 }, { plots: 628, hist: 268 }, 'n'), NO_UPDATE, 'the chart drawn after the drag');
  expect(styled['--chart-right'], '998px', 'the chart\'s right edge once it is drawn');
  say('chart_fit.js: guesses, measures, settles, ignores controls, follows a resize, gives up on a chart that never settles, and measures no chart before it is drawn');
}

// What one slider tick costs: the dataflow alone, with no drawing. Printed for
// the record, not checked -- the chart is meant to feel live at a few thousand
// rows, and the 20,000-row cap is known to be slower.
const median = xs => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];
for (const n of [2000, 20000]) {
  const view = await open(compile(buildSpec(n)));
  const cost = async (name, values) => {
    const took = [];
    for (const value of values) {
      const start = performance.now();
      await set(view, { [name]: value });
      took.push(performance.now() - start);
    }
    return median(took).toFixed(0);
  };
  const camera = await cost('rotate0_deg', Array.from({ length: 10 }, (_, i) => 10 + i));
  const bins = await cost('hist1_bins', Array.from({ length: 10 }, (_, i) => 11 + (i % 2)));
  say(`${String(n).padStart(6)} rows: one camera step ${camera} ms, one bin step ${bins} ms`);
}

const noisy = warnings.filter(w => !/aggregate function|Cannot project a selection on encoding channel "y"/.test(w));
if (noisy.length) say(`compile warnings:\n    ${[...new Set(noisy)].join('\n    ')}`);
if (errors.length) { say(`runtime errors: ${[...new Set(errors)].join('; ')}`); fail('the dataflow logged errors'); }

console.log(failures.length ? `\nFAILED\n  ${failures.join('\n  ')}` : '\nOK');
process.exit(failures.length ? 1 : 0);
