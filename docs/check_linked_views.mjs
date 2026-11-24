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
import { mkdtempSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const REPO = fileURLToPath(new URL('..', import.meta.url));
const VEGA = process.env.VEGA || '5.30.0';
const VEGA_LITE = process.env.VEGA_LITE || '5.20.1';
const ROWS = 300;
// Rows the synthetic query leaves blank, by column. See GEN.
const BLANK = { time: 2 };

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
    'cdi': rng.uniform(0, 9, n), 'alert': rng.choice(['green', 'yellow'], n),
    'url': [f'https://earthquake.usgs.gov/earthquakes/eventpage/x{i}' for i in range(n)],
}).astype({'sig': 'int64'})
# USGS rows can lack a value; the chart has to leave such a row out of the view
# that needs it without dropping it from the others.
df.loc[[7, 99], 'time'] = pd.NaT
print(json.dumps(build_spec(df)))
`;

/** The template filled by build_spec() with `n` synthetic quakes. */
function buildSpec(n = ROWS) {
  const out = execFileSync('pixi',
    ['run', '--manifest-path', join(REPO, 'pixi.toml'), 'python', '-c', GEN, String(n)],
    { cwd: REPO, encoding: 'utf8', maxBuffer: 256 * 1024 * 1024 });
  return JSON.parse(out.split('\n').filter(l => l.startsWith('{')).pop());
}

console.log('building the spec');
const spec = buildSpec();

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

/** A fresh view of `compiled`, run once with `signals` set. */
async function open(compiled, signals = {}) {
  const quiet = { ...logger, warn() {} };
  const view = new vega.View(vega.parse(compiled), { renderer: 'none', loader, logger: quiet });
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

function texts(view, role) {
  const out = [];
  walk(view.scenegraph().root, n => {
    if (n.marktype === 'text' && n.role === role) for (const i of n.items) out.push(String(i.text));
  });
  return out;
}
const axisTitles = view => texts(view, 'axis-title');
const legendTitles = view => texts(view, 'legend-title');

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

/** A legal value for a bound param that is not the one it has. */
function anotherValue(param) {
  const { bind, value } = param;
  if (bind.input === 'select') return bind.options.find(o => o !== value);
  if (bind.input === 'range') return value !== bind.min ? bind.min : bind.max;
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
const FLAT = { PROJECTION: 'equirectangular', rotate0: 0, rotate1: 0, rotate2: 0 };

console.log(`\nvega-lite ${vl.version}, ${ROWS} rows`);

{ // The time domain is a real range.
  const view = await open(compiled);
  const [t0, t1] = view.signal('timeExtent').map(d => +d);
  const iso = t => (Number.isFinite(t) ? new Date(t).toISOString() : t);
  say(`time domain: ${iso(t0)} -> ${iso(t1)}`);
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
  for (const [name, value] of [['rotate0', 60], ['zoom', 400], ['PROJECTION', 'mercator']]) {
    await set(view, { [name]: value });
    const now = await land();
    // Countries on the far side are empty paths before and after.
    const drawn = now.filter((p, i) => p || last[i]).length;
    const redrawn = now.reduce((n, p, i) => n + (p !== last[i] ? 1 : 0), 0);
    say(`${name}: ${redrawn} of ${drawn} countries redrawn`);
    if (!drawn || redrawn < drawn / 2) fail(`${name} did not move the map`);
    last = now;
  }
}

{ // A map brush filters every coloured layer and empties none.
  const view = await open(compiled, FLAT);
  const count = () => Object.fromEntries([...FILTERED, ...ALL].map(n => [n, rowsIn(view, n)]));
  const before = count();
  const [chosen, of] = setMapBrush(view, compiled);
  await view.runAsync();
  const after = count();
  say(`map brush on ${chosen} of ${of} points:`);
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
  const [t0, t1] = view.signal('timeExtent').map(d => +d);
  setMapBrush(view, compiled);
  setBrush(view, 'BRUSH_TIME', 'time_brush', 'time', t0 + (t1 - t0) / 4, t1 - (t1 - t0) / 4);
  await view.runAsync();
  const stores = compiled.data.map(d => d.name).filter(n => n.endsWith('_store'));
  const held = () => JSON.stringify(stores.map(s => view.data(s).map(t => t._vgsid_ ?? t.values)));
  const before = held();
  const bound = spec.params.filter(p => p.bind);
  const culprits = [];
  for (const param of bound) {
    await set(view, { [param.name]: anotherValue(param) });
    if (held() !== before) culprits.push(param.name);
  }
  say(`${bound.length} controls moved with ${stores.length} brushes set: ` +
      (culprits.length ? `${culprits.join(', ')} changed a brush` : 'every brush kept its selection'));
  for (const name of culprits) fail(`moving ${name} changed a brush's selection`);
}

{ // The time histogram: equal slices, as many as the slider says.
  const view = await open(compiled, FLAT);
  const bars = () => items(view, 'time_all');
  const dated = ROWS - BLANK.time;
  const seen = [];
  for (const bins of [32, 8, 1]) {
    await set(view, { time_bins: bins });
    seen.push(bars().length);
    if (bars().length > bins) fail(`time_bins = ${bins} drew ${bars().length} bars`);
    if (rowsIn(view, 'time_all') !== dated)
      fail(`time_bins = ${bins}: the bars hold ${rowsIn(view, 'time_all')} quakes, not the ${dated} that have a time`);
    // A quake with no time is left out, not drawn before the axis starts.
    if (bars().some(b => !(b.x >= 0))) fail(`time_bins = ${bins}: a bar starts left of the axis`);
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
    if (faintest() < 0.3 - 1e-9) fail(`a point's opacity fell to ${faintest()}, below the 0.3 floor`);
  };
  const titles = legendTitles(view);
  if (!titles.includes('Significance')) fail(`no legend is titled Significance: ${titles.join(' | ')}`);
  await expect({ COLOR_VAR: 'depth' }, 'fill', 'colour');
  const retitled = legendTitles(view);
  if (retitled.includes('Significance') || !retitled.includes('Depth (km)'))
    fail(`colouring by depth left the legends titled ${retitled.join(' | ')}`);
  await expect({ SIZE_VAR: 'sig' }, 'size', 'size');
  await expect({ SIZE_EXP: 3 }, 'size', 'size');
  await expect({ OPACITY_VAR: 'depth' }, 'opacity', 'opacity');
  say(`point pickers: ${moved.join(', ')} each redrew ${points().length} points; legends ${retitled.join(' | ')}`);
}

const noisy = warnings.filter(w => !/aggregate function|Cannot project a selection on encoding channel "y"/.test(w));
if (noisy.length) say(`compile warnings:\n    ${[...new Set(noisy)].join('\n    ')}`);
if (errors.length) { say(`runtime errors: ${[...new Set(errors)].join('; ')}`); fail('the dataflow logged errors'); }

console.log(failures.length ? `\nFAILED\n  ${failures.join('\n  ')}` : '\nOK');
process.exit(failures.length ? 1 : 0);
