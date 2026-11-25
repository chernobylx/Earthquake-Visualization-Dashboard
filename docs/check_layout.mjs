// Assert, in a real browser, that the groups of controls laid over the chart
// keep clear of each other and stay inside the chart.
//
//   CHROME=/path/to/chrome node docs/check_layout.mjs      (with `pixi run app` up)
//
// The chart is one SVG; the controls are HTML positioned over it from
// measurements assets/chart_fit.js takes of the drawn chart. Nothing short of
// a browser lays either out, so nothing short of one can say whether a group
// has landed on another. It did: the colours were pinned to the heatmap's
// right edge while the histograms were sized as if they ended at the chart's,
// and they sat on the histograms' controls.
//
// It also moves the pickers that change a legend's height. The chart keeps the
// size it was first drawn at, so if a taller legend pushed the histograms down
// the bottom axis ran off the end of it, and a shorter one left the colours
// stranded below the chart's last line. Nothing may move, and nothing drawn
// may fall outside the chart.
//
// Env overrides: CHROME, BASE (app url), WIDTHS (window widths, comma separated).
import { openPage, sleep } from './cdp.mjs';

const BASE = process.env.BASE || 'http://127.0.0.1:8050';
const WIDTHS = (process.env.WIDTHS || '1920,1366,1200').split(',').map(Number);
// Laid over the chart, so each must stay inside it...
const OVER = ['.map-controls', '.under-heat', '.beside-hist1', '.beside-hist2', '.beside-hist3', '.bottom-right'];
// ...and what none of them may cover: each other and the plots.
const INSET = 12;   // px between the colours and the chart's right and bottom edges
const PLOTS = ['map', 'heat', 'hist1', 'hist2', 'hist3'].map(v => `.linked-views svg .${v}_view_group path.background`);

const MEASURE = `(() => {
  const well = document.getElementById('visualizer_output');
  const box = s => { const el = document.querySelector(s); if (!el) return null;
    const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom].map(Math.round); };
  const all = {}; for (const s of ${JSON.stringify([...OVER, ...PLOTS, '.linked-views svg'])}) all[s] = box(s);
  return JSON.stringify({ boxes: all, scrolls: well.scrollWidth - well.clientWidth });
})()`;

// Where the plots are and how far any text reaches past the chart's edges.
const DRAWN = `(() => {
  const svg = document.querySelector('.linked-views svg'), box = svg.getBoundingClientRect();
  let past = 0, what = '';
  for (const t of svg.querySelectorAll('text')) {
    const r = t.getBoundingClientRect();
    const out = Math.max(box.left - r.left, box.top - r.top, r.right - box.right, r.bottom - box.bottom);
    if (out > past) { past = out; what = t.textContent; }
  }
  const plots = ${JSON.stringify(PLOTS)}.map(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round).join(','); });
  return JSON.stringify({ past: Math.round(past), what, plots });
})()`;
const pick = (name, label) => `(() => {
  const s = document.querySelector('select[name="${name}"]');
  s.value = [...s.options].find(o => o.textContent.trim() === '${label}').value;
  s.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
})()`;
// A taller shape legend; a shorter size legend; a longer size legend.
const PICKS = [['SHAPE_VAR', 'Alert'], ['SIZE_VAR', 'Pager sig'], ['SIZE_VAR', 'Felt reports'], ['OPACITY_VAR', 'DYFI sig']];

const failures = [];
const page = await openPage({ port: 9334, width: WIDTHS[0], height: 1000, scale: 1 });
try {
  for (const width of WIDTHS) {
    await page.S('Emulation.setDeviceMetricsOverride', { width, height: 1000, deviceScaleFactor: 1, mobile: false });
    // Not awaited: Chrome does not always answer Page.navigate, though the
    // page loads. The chart appearing is the evidence that it did. Through a
    // blank page first, so that it is this width's chart and not the last's.
    page.goto('about:blank').catch(() => {});
    await page.waitFor(`location.href === 'about:blank'`, 'a blank page', 30000);
    page.goto(`${BASE}/dashboard`).catch(() => {});
    await sleep(1000);
    await page.waitFor(`location.pathname === '/dashboard' && document.querySelector('.linked-views svg .hist3_view_group')`,
      `the chart at ${BASE}/dashboard (is the app up, and can this Chrome reach it?)`, 90000);
    await sleep(6000);   // the fitted redraw, and the positions measured from it
    const { boxes, scrolls } = JSON.parse(await page.evalJs(MEASURE));
    const fail = text => failures.push(`${width} px: ${text}`);
    for (const [name, b] of Object.entries(boxes)) if (!b) fail(`${name} is not on the page`);
    if (failures.length) break;
    const chart = boxes['.linked-views svg'];
    if (scrolls > 0) fail(`the chart is ${scrolls} px wider than its well`);
    for (const name of OVER) {
      const [l, t, r, b] = boxes[name];
      const out = Math.max(chart[0] - l, chart[1] - t, r - chart[2], b - chart[3]);
      if (out > 0) fail(`${name} reaches ${out} px outside the chart`);
      for (const other of [...OVER, ...PLOTS]) {
        if (other <= name && OVER.includes(other)) continue;   // each pair once
        const [ol, ot, or, ob] = boxes[other];
        const across = Math.min(r, or) - Math.max(l, ol), down = Math.min(b, ob) - Math.max(t, ot);
        if (across > 0 && down > 0) fail(`${name} covers ${across} x ${down} px of ${other}`);
      }
    }
    const colours = boxes['.bottom-right'], beside = boxes['.beside-hist3'];
    // The colours stand a little in from the corner, and the histograms give
    // up that much, so the gap to their controls is the same 18 px.
    const inset = [chart[2] - colours[2], chart[3] - colours[3]];
    if (inset.some(px => Math.abs(px - INSET) > 1)) fail(`the colours are ${inset.join(' and ')} px in from the chart's right and bottom, not ${INSET}`);
    if (Math.abs(colours[0] - beside[2] - 18) > 2) fail(`the colours are ${colours[0] - beside[2]} px from the histogram controls, not 18`);
    console.log(`  ${width} px: chart ${chart[2] - chart[0]} wide; colours ${colours[0] - beside[2]} px clear of the histogram controls, `
      + `${chart[2] - colours[2]} px from the chart's right edge and ${chart[3] - colours[3]} px from its bottom`);

    const before = JSON.parse(await page.evalJs(DRAWN));
    if (before.past > 0) fail(`"${before.what}" is drawn ${before.past} px outside the chart`);
    for (const [name, label] of PICKS) {
      await page.evalJs(pick(name, label));
      await sleep(2000);
      const after = JSON.parse(await page.evalJs(DRAWN));
      if (after.past > 0) fail(`${name} = ${label}: "${after.what}" is drawn ${after.past} px outside the chart`);
      if (after.plots.join(' ') !== before.plots.join(' ')) fail(`${name} = ${label} moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`);
    }
  }
} finally {
  page.close();
}
if (failures.length) { console.log('FAILED\n  ' + failures.join('\n  ')); process.exit(1); }
console.log('the controls over the chart keep clear of each other and inside it');
process.exit(0);
