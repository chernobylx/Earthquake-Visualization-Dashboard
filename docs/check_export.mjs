// Checks a chart saved with the dashboard's Save as HTML, opened as a reader
// opens it: double-clicked, from disk.
//
//   CHROME=/path/to/chrome node docs/check_export.mjs
//
// It saves two pages from synthetic rows through earthquake_dashboard.export,
// with a few controls moved, and opens each from file:// in headless Chrome.
// The pages load Vega from jsDelivr and their basemap likewise, so this needs
// network access; the dashboard need not be running. It fails unless each chart
// draws, basemap and all, with no warning from Vega or Vega-Lite; the only
// controls on the page are the map's seven, above the chart, lined up with the
// map and as wide; the map reaches down into the room they leave, to MAP_GAP
// above the first histogram, the globe grown with it and in its middle; the
// heatmap stands from the map's top to the last histogram's foot; nothing is
// drawn over the map's legends, a histogram's axis or the heatmap's, and no
// axis hides a label; the controls that were moved show as they were saved; and
// the projection and a spin slider still move the map.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { openPage, sleep } from './cdp.mjs';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = mkdtempSync(join(tmpdir(), 'export-check-'));

// What is saved: 600 synthetic quakes, with the points coloured by felt reports,
// the heatmap by magnitude over longitude and felt reports, whose label "100"
// stands level with the first histogram's labels, and the globe turned. The
// quakes span four days, so the time histogram labels its ticks to the minute,
// its longest labels; and their magnitudes and felt intensities span what a
// USGS feed's do, 2.5 to 7.6 and 0 to 9, so the map's legends reach as far
// down as on real rows.
const SAVE = `
import json, sys
from datetime import datetime, timezone
import numpy as np, pandas as pd
from earthquake_dashboard.export import MAP_CONTROLS, MAP_GAP, export_html, export_spec
from earthquake_dashboard.spec import chart_rows, spec_from_rows
n = 600
rng = np.random.default_rng(1)
df = pd.DataFrame({
    'place': [f'{i} km SE of Somewhere' for i in range(n)],
    'time': pd.to_datetime(pd.date_range('2026-08-01', periods=n, freq='10min'), utc=True),
    'lat': rng.uniform(-60, 60, n), 'lon': rng.uniform(-180, 180, n),
    'mag': rng.uniform(2.5, 7.6, n), 'sig': rng.integers(50, 900, n), 'depth': rng.uniform(0, 700, n),
    'tsunami': rng.integers(0, 2, n).astype(bool), 'cdi': np.round(rng.uniform(0, 9, n)),
    'alert': rng.choice(['green', 'yellow', 'orange', 'red'], n, p=[0.7, 0.15, 0.1, 0.05]),
    'felt': rng.integers(0, 400, n), 'mmi': rng.uniform(1, 9, n),
    'url': [f'https://earthquake.usgs.gov/earthquakes/eventpage/x{i}' for i in range(n)],
})
df['mag_sig'] = np.floor(df['mag'] ** 2 * 100 / 6.5 + 0.5)
df['pager_sig'] = df['alert'].map({'red': 2000, 'orange': 1000, 'yellow': 650, 'green': 0}).astype(float)
df['dyfi_sig'] = (df['sig'] - np.maximum(df['mag_sig'], df['pager_sig'])).clip(lower=0)
df['is_sig'] = df['sig'] > 600
controls = {'COLOR_VAR': 'felt', 'HEAT_COLOR': 'mag', 'HEAT_X': 'lon', 'HEAT_Y': 'felt',
            'PROJECTION': 'equirectangular', 'rotate0_deg': 20}
path, fit = sys.argv[1], json.loads(sys.argv[2])
spec = export_spec(chart_rows(df), controls, fit)
open(path, 'w', encoding='utf-8').write(export_html(spec, 'Earthquakes, saved for the check'))
labels = next(p['value'] for p in spec['config']['params'] if p['name'] == 'VAR_LABEL')
opens = next(p['value'] for p in spec['config']['params'] if p['name'] == 'DEFAULTS')
# How far across the dashboard draws an orthographic globe, twice the zoom
# (the template's zoom param, 100 * 2^zoom_log), and how much taller the map is.
grow = spec['hconcat'][0]['vconcat'][0]['height'] / spec_from_rows(chart_rows(df), controls, fit)['vconcat'][0]['hconcat'][0]['height']
globe = {'dashboard': 2 * 100 * 2 ** opens['zoom_log'], 'grow': grow}
print(json.dumps({'map': MAP_CONTROLS, 'map_gap': MAP_GAP, 'globe': globe, 'padding': spec['config']['padding'],
                  'colour': labels[controls['COLOR_VAR']], 'heat': labels[controls['HEAT_COLOR']],
                  'projection': controls['PROJECTION'], 'spin': controls['rotate0_deg']}))
`;

// The plots' widths, as the dashboard measures them. From a 1920 px window, its
// widest, the histograms are wider than the map; from a 1440 px window, a
// little narrower, so a time histogram's last label, centred on its right end,
// reaches past the map's edge, into the column its legends stand in.
const FITS = [['1920', { plots: 1257, hist: 929 }], ['1440', { plots: 844, hist: 515 }]];

const failures = [];
const browser = await openPage({ port: 9471, width: 1700, height: 1200, scale: 1 });
try {
  // Every warning a page logs, Vega's and Vega-Lite's among them, from its
  // first script on.
  await browser.S('Page.addScriptToEvaluateOnNewDocument', { source: `window.__warnings = [];
    const warn = console.warn.bind(console);
    console.warn = (...args) => { window.__warnings.push(args.map(String).join(' ')); warn(...args); };` });
  for (const [window, fit] of FITS) {
    const page = join(OUT, `saved-${window}.html`);
    const facts = JSON.parse(execFileSync('pixi', ['run', '--manifest-path', join(REPO, 'pixi.toml'), 'python', '-c', SAVE, page, JSON.stringify(fit)],
      { cwd: REPO, encoding: 'utf8' }).split('\n').filter(l => l.startsWith('{')).pop());
    console.log(`saved ${page} (${(readFileSync(page).length / 1024).toFixed(0)} KB), as from a ${window} px window`);
    try {
      await check(page, facts, message => failures.push(`${window}: ${message}`));
    } catch (error) {
      failures.push(`${window}: ${error}`);
    }
  }
} finally {
  browser.close();
}
if (failures.length) { console.log('FAILED\n  ' + failures.join('\n  ')); process.exit(1); }
console.log('OK: each saved page draws from disk, with the map\'s seven controls above it, the heatmap beside the map and the histograms, and nothing drawn over anything else');

async function check(page, facts, fail) {
  // Not awaited: on this machine the reply to a navigation can fail to come
  // although the page loads. What it loads is waited for instead.
  browser.goto(pathToFileURL(page).href).catch(() => {});
  await browser.waitFor(`location.href === ${JSON.stringify(pathToFileURL(page).href)}`, 'the saved page');
  const LAND = `document.querySelector('#vis svg .land_marks path')`;
  await browser.waitFor(`${LAND} && (${LAND}.getAttribute('d') || '').length > 1000`, 'the map and its basemap', 90000);

  // The only controls: the map's, in their own box above the chart.
  const controls = await browser.evalJs(`[...document.querySelectorAll('.vega-bind')].map(b => ({
    name: (b.querySelector('[name]') || {}).name, home: b.closest('#map_controls') ? 'map' : 'elsewhere' }))`);
  const names = controls.map(c => c.name).sort(), wanted = [...facts.map].sort();
  if (names.join() !== wanted.join()) fail(`the page's controls are ${names.join(', ')}, not the map's ${wanted.join(', ')}`);
  if (controls.some(c => c.home !== 'map')) fail(`a control stands outside the map's box: ${controls.filter(c => c.home !== 'map').map(c => c.name).join(', ')}`);

  const box = selector => `(() => { const b = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return { left: b.left, top: b.top, right: b.right, bottom: b.bottom, width: b.width, height: b.height }; })()`;
  const [panel, chart, map, heat, hist1, hist3] = await Promise.all(['#map_controls', '#vis svg', '#vis svg .map_view_group path.background',
    '#vis svg .heat_view_group path.background', '#vis svg .hist1_view_group path.background',
    '#vis svg .hist3_view_group path.background'].map(s => browser.evalJs(box(s))));
  if (!(panel.bottom <= chart.top + 0.5)) fail(`the map's controls reach ${panel.bottom.toFixed(1)} px, below the chart's top at ${chart.top.toFixed(1)}`);
  if (Math.abs(panel.left - map.left) > 1) fail(`the map's controls start at ${panel.left.toFixed(1)} px, the map at ${map.left.toFixed(1)}`);
  if (Math.abs(panel.width - map.width) > 1) fail(`the map's controls are ${panel.width.toFixed(1)} px wide, the map ${map.width.toFixed(1)}`);
  // The map takes the room its controls have under it on the dashboard.
  if (Math.abs(hist1.top - map.bottom - facts.map_gap) > 1) fail(`the map's foot stands ${(hist1.top - map.bottom).toFixed(1)} px above the first histogram, not ${facts.map_gap}`);
  if (Math.abs(heat.top - map.top) > 1) fail(`the heatmap's top is at ${heat.top.toFixed(1)} px, the map's at ${map.top.toFixed(1)}`);
  if (Math.abs(heat.bottom - hist3.bottom) > 1) fail(`the heatmap's foot is at ${heat.bottom.toFixed(1)} px, the last histogram's at ${hist3.bottom.toFixed(1)}`);
  if (!(heat.left > map.right)) fail(`the heatmap starts at ${heat.left.toFixed(1)} px, left of the map's edge at ${map.right.toFixed(1)}`);
  console.log(`  the map's controls ${panel.width.toFixed(0)} x ${panel.height.toFixed(0)} px, above the chart, at the map's left edge; the map ${map.width.toFixed(0)} x ${map.height.toFixed(0)}, its foot ${(hist1.top - map.bottom).toFixed(1)} px above histogram 1; the heatmap ${heat.width.toFixed(0)} x ${heat.height.toFixed(0)}, from ${(heat.top - map.top).toFixed(0)} px below the map's top to ${(hist3.bottom - heat.bottom).toFixed(0)} px above the last histogram's foot`);

  // Nothing drawn over anything else, and nothing hidden. The map's legends
  // stand right of the map, from its top down, on some rows past its foot and
  // beside the first histogram; each histogram's axis stands in the gap over
  // the next; the heatmap's axis stands beside the histograms' right ends.
  // Vega hides an axis label that would overlap its neighbour.
  const drawn = await browser.evalJs(`(() => {
    const svg = document.querySelector('#vis svg');
    const box = el => { const b = el.getBoundingClientRect(); return { left: b.left, top: b.top, right: b.right, bottom: b.bottom }; };
    const shown = t => getComputedStyle(t).opacity !== '0' && t.getAttribute('opacity') !== '0';
    const texts = g => [...g.querySelectorAll('.role-axis text')].filter(t => t.textContent.trim())
      .map(t => ({ text: t.textContent, shown: shown(t), ...box(t) }));
    const hists = [1, 2, 3].map(n => { const g = svg.querySelector('.hist' + n + '_view_group');
      return { plot: box(g.querySelector('path.background')), texts: texts(g) }; });
    const legends = [...svg.querySelectorAll('.map_view_group .role-legend')].map(l => ({
      title: (l.querySelector('.role-legend-title text') || {}).textContent,
      parts: [...l.querySelectorAll('.role-legend-title text, .role-legend-symbol path, .role-legend-label text, .role-legend-gradient path')]
        .map(e => ({ text: e.tagName === 'text' ? e.textContent : null, ...box(e) })).filter(e => e.right > e.left && e.bottom > e.top) }));
    return { hists, legends, heat: texts(svg.querySelector('.heat_view_group')), warnings: window.__warnings };
  })()`);
  const meet = (a, b, gap) => a.left < b.right + gap && b.left < a.right + gap && a.top < b.bottom + gap && b.top < a.bottom + gap;
  const part = p => p.text ? `"${p.text}"` : `mark at ${p.left.toFixed(0)}, ${p.top.toFixed(0)}`;
  if (drawn.legends.length !== 4) fail(`the map's view holds ${drawn.legends.length} legends, not its colour, size, shape and opacity legends`);
  drawn.hists.forEach((h, i) => {
    if (h.plot.right > map.right + 1) fail(`histogram ${i + 1} reaches ${(h.plot.right - map.right).toFixed(1)} px past the map's right edge`);
    const hidden = h.texts.filter(t => !t.shown);
    if (hidden.length) fail(`histogram ${i + 1} hides ${hidden.map(t => `"${t.text}"`).join(', ')}`);
    const texts = h.texts.filter(t => t.shown);
    for (const legend of drawn.legends) for (const p of legend.parts) {
      if (meet(p, h.plot, 0)) fail(`histogram ${i + 1} is drawn over the "${legend.title}" legend's ${part(p)}`);
      for (const t of texts) if (meet(p, t, 2)) fail(`histogram ${i + 1}'s "${t.text}" meets the "${legend.title}" legend's ${part(p)}`);
    }
    for (const t of texts) for (const u of drawn.heat) if (u.shown && meet(t, u, 2)) fail(`histogram ${i + 1}'s "${t.text}" meets the heatmap's "${u.text}"`);
    const next = drawn.hists[i + 1];
    if (next) for (const t of texts.filter(t => t.top >= h.plot.bottom - 1))
      if (t.bottom > next.plot.top - 2) fail(`histogram ${i + 1}'s "${t.text}" reaches ${(t.bottom - next.plot.top).toFixed(1)} px into histogram ${i + 2}`);
  });
  // Each of the heatmap's axes labels both ends of its range, at the ends:
  // flush with them across, centred on them up and down. Vega thins a label
  // that would overlap its neighbour, keeping the first and each that clears
  // the last kept; neither end's label may be thinned, and no two shown may
  // overlap.
  const heatAxes = await browser.evalJs(`(() => {
    const g = document.querySelector('#vis svg .heat_view_group');
    const box = el => { const b = el.getBoundingClientRect(); return { left: b.left, top: b.top, right: b.right, bottom: b.bottom }; };
    const shown = t => getComputedStyle(t).opacity !== '0' && t.getAttribute('opacity') !== '0';
    return { plot: box(g.querySelector('path.background')),
      axes: [...g.querySelectorAll('.role-axis')].map(axis => [...axis.querySelectorAll('.role-axis-label text')]
        .filter(t => t.textContent.trim()).map(t => ({ text: t.textContent, shown: shown(t), ...box(t) }))).filter(a => a.length) };
  })()`);
  const plot = heatAxes.plot;
  for (const labels of heatAxes.axes) {
    const across = labels.every(l => l.top >= plot.bottom - 1);
    const at = l => (across ? (l.left + l.right) / 2 : (l.top + l.bottom) / 2);
    labels.sort((a, b) => (across ? at(a) - at(b) : at(b) - at(a)));
    const [first, last] = [labels[0], labels.at(-1)];
    const where = across ? [first.left - plot.left, plot.right - last.right] : [(first.top + first.bottom) / 2 - plot.bottom, (last.top + last.bottom) / 2 - plot.top];
    const name = across ? 'across' : 'up';
    if (!first.shown || !last.shown) fail(`the heatmap's axis ${name} thins its end label "${first.shown ? last.text : first.text}"`);
    if (where.some(px => Math.abs(px) > 1.5)) fail(`the heatmap's axis ${name} labels its ends "${first.text}" and "${last.text}" ${where.map(px => px.toFixed(1)).join(' and ')} px from them`);
    const shownLabels = labels.filter(l => l.shown);
    for (let k = 1; k < shownLabels.length; k++) if (meet(shownLabels[k - 1], shownLabels[k], 0)) fail(`the heatmap's axis ${name} draws "${shownLabels[k - 1].text}" over "${shownLabels[k].text}"`);
  }
  if (heatAxes.axes.length !== 2) fail(`the heatmap has ${heatAxes.axes.length} labelled axes`);
  else console.log(`  the heatmap's axes run ${heatAxes.axes.map(a => `${a[0].text} to ${a.at(-1).text}`).join(' across, and ')} up, their ends labelled at the ends`);
  // MAP_GAP is the room one histogram's axis texts leave above the next, so the
  // map stands as close to the histograms as they stand to each other.
  const under = drawn.hists[0].texts.filter(t => t.shown && t.top >= drawn.hists[0].plot.bottom - 1);
  const rhythm = drawn.hists[1].plot.top - Math.max(...under.map(t => t.bottom));
  const mapGap = drawn.hists[0].plot.top - map.bottom;
  if (Math.abs(mapGap - rhythm) > 2) fail(`the map's foot stands ${mapGap.toFixed(1)} px above histogram 1, where a histogram's axis texts end ${rhythm.toFixed(1)} px above the next`);
  if (drawn.warnings.length) fail(`the page warned: ${drawn.warnings.slice(0, 3).join(' | ')}`);
  const side = d => (d >= 0 ? `${d.toFixed(1)} px inside` : `${(-d).toFixed(1)} px past`);
  const first = drawn.hists[0];
  const lastLabel = first.texts.filter(t => t.shown).reduce((a, t) => (t.right > a.right ? t : a));
  const legendFoot = drawn.legends.length ? Math.max(...drawn.legends.flatMap(l => l.parts.map(p => p.bottom))) : null;
  const level = d => (d >= 0 ? `${d.toFixed(0)} px above` : `${(-d).toFixed(0)} px below`);
  console.log(`  the map's legends end ${legendFoot === null ? 'nowhere' : `${level(map.bottom - legendFoot)} its foot, ${(first.plot.top - legendFoot).toFixed(0)} px over histogram 1`}; histogram 1 ends ${side(map.right - first.plot.right)} the map's edge, its last label "${lastLabel.text}" ${side(map.right - lastLabel.right)} it`);

  // What was saved shows: the legends' titles name the variables chosen, and
  // the map's controls open where they were left.
  const titles = await browser.evalJs(`[...document.querySelectorAll('#vis svg .role-legend-title text')].map(t => t.textContent)`);
  for (const title of [facts.colour, facts.heat]) if (!titles.includes(title)) fail(`no legend is titled "${title}": ${titles.join(', ')}`);
  const opened = await browser.evalJs(`({ projection: document.querySelector('#map_controls select[name="PROJECTION"]').value,
    spin: document.querySelector('#map_controls input[name="rotate0_deg"]').value })`);
  if (opened.projection !== facts.projection || Number(opened.spin) !== facts.spin)
    fail(`the map's controls open on ${opened.projection} and a spin of ${opened.spin}, not the saved ${facts.projection} and ${facts.spin}`);
  // Both colour bars are the template's, drawn from its stops, and labelled
  // three times or more: the scales keep the names the bars ask for.
  const bars = await browser.evalJs(`[...document.querySelectorAll('#vis svg .role-legend')].map(l => {
    const bar = l.querySelector('.role-legend-gradient path');
    const id = bar && /url\\(.*#([^)"']+)/.exec(bar.getAttribute('fill') || '');
    const gradient = id && document.getElementById(id[1]);
    return gradient ? { title: (l.querySelector('.role-legend-title text') || {}).textContent, stops: gradient.querySelectorAll('stop').length,
      labels: [...l.querySelectorAll('.role-legend-label text')].filter(t => t.textContent.trim()).length } : null;
  }).filter(Boolean)`);
  if (bars.length !== 2) fail(`${bars.length} colour bars are drawn, not the points' and the heatmap's`);
  for (const bar of bars) if (!(bar.stops >= 2 && bar.labels >= 3)) fail(`the colour bar "${bar.title}" has ${bar.stops} stops and ${bar.labels} labels`);

  // And the map's controls move the map.
  const land = () => browser.evalJs(`${LAND}.getAttribute('d')`);
  const before = await land();
  await browser.evalJs(`(() => { const s = document.querySelector('#map_controls select[name="PROJECTION"]'); s.value = 'orthographic'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  await sleep(1500);
  const globe = await land();
  if (globe === before) fail('choosing the orthographic projection left the map as it was');
  // The globe in the middle of the map, grown as much as the map has.
  const sphere = await browser.evalJs(box('#vis svg .water_marks path'));
  const off = [(sphere.left + sphere.right - map.left - map.right) / 2, (sphere.top + sphere.bottom - map.top - map.bottom) / 2];
  if (off.some(d => Math.abs(d) > 1)) fail(`the globe's centre stands ${off.map(d => d.toFixed(1)).join(', ')} px from the map's`);
  const across = facts.globe.dashboard * facts.globe.grow;
  if (Math.abs(sphere.height - across) > 2 || Math.abs(sphere.width - across) > 2)
    fail(`the globe is ${sphere.width.toFixed(1)} x ${sphere.height.toFixed(1)} px, not ${across.toFixed(1)} across: ${facts.globe.dashboard.toFixed(1)} on the dashboard, grown ${facts.globe.grow.toFixed(4)} times with the map`);
  console.log(`  the orthographic globe ${sphere.width.toFixed(1)} x ${sphere.height.toFixed(1)} px, ${(sphere.height / facts.globe.dashboard).toFixed(3)} times the dashboard's ${facts.globe.dashboard.toFixed(1)}, its centre ${off.map(d => d.toFixed(1)).join(', ')} px from the map's`);
  await browser.evalJs(`(() => { const r = document.querySelector('#map_controls input[name="rotate0_deg"]'); r.value = '270'; r.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  await sleep(1500);
  if ((await land()) === globe) fail('spinning the globe left the map as it was');
  await browser.shoot(page.replace(/\.html$/, '.png'));
}
