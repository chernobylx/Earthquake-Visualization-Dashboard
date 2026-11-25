// Assert, in a real browser, that each histogram opens with the bins the
// Freedman-Diaconis rule gives it, and that a slider moved by hand is kept.
//
//   CHROME=/path/to/chrome node docs/check_bins.mjs      (with `pixi run app` up)
//
// Python works the rule out when it builds a spec, and writes the count twice:
// into the bin slider, and into a param beside it that the chart reports back.
// While the two agree nobody has moved the slider, and the next spec gets the
// rule's count again. That round trip runs through dash-vega-components and a
// Dash callback, so only the page can show that it holds.
//
// This reads every spec the server sends, works the rule out again from the
// rows in it, and compares that with the spec and with the sliders drawn. Then
// it moves one slider and one picker and changes the window's width, which
// makes the page ask for a new spec over the same rows.
//
// Env overrides: CHROME, BASE (app url).
import { openPage, sleep } from './cdp.mjs';

const BASE = process.env.BASE || 'http://127.0.0.1:8050';

// Keeps the last spec the server sent, and counts them.
const TAP = `(() => {
  window.__specs = 0; window.__spec = null;
  const find = o => { if (!o || typeof o !== 'object') return null; if (o.datasets && o.params) return o;
    for (const k in o) { const hit = find(o[k]); if (hit) return hit; } return null; };
  const real = window.fetch;
  window.fetch = async (...args) => {
    const reply = await real(...args);
    if (String(args[0] && args[0].url || args[0]).includes('_dash-update-component'))
      reply.clone().text().then(text => { if (!text.includes('"datasets"')) return;
        const spec = find(JSON.parse(text)); if (spec) { window.__spec = spec; window.__specs++; } }).catch(() => {});
    return reply;
  };
})()`;

// The last spec's histograms: the variable, the bins and the rule's count it
// carries, the count worked out here from its rows, and the slider as drawn.
const READ = `(() => {
  // A control's opening value is its entry in the config's DEFAULTS table;
  // what the rule set is a param's own value.
  const spec = window.__spec, params = { ...Object.fromEntries(spec.params.map(p => [p.name, p.value])),
    ...spec.config.params.find(p => p.name === 'DEFAULTS').value };
  const rule = variable => {
    const v = spec.datasets.eq.map(r => r[variable]).filter(x => x != null).sort((a, b) => a - b), n = v.length;
    const q = p => { const h = (n - 1) * p, lo = Math.floor(h); return v[lo] + (h - lo) * (v[Math.min(lo + 1, n - 1)] - v[lo]); };
    const width = 2 * (q(0.75) - q(0.25)) / Math.cbrt(n), span = v[n - 1] - v[0];
    return Math.min(100, Math.max(1, width > 0 && span > 0 ? Math.ceil(span / width - 1e-9) : Math.ceil(Math.log2(n)) + 1));
  };
  return JSON.stringify({ specs: window.__specs, rows: spec.datasets.eq.length, hist: [1, 2, 3].map(n => ({
    variable: params['HIST' + n], bins: params['hist' + n + '_bins'], echo: params['hist' + n + '_rule'], rule: rule(params['HIST' + n]),
    slider: +document.querySelector('input[type="range"][name="hist' + n + '_bins"]').value,
    picker: document.querySelector('select[name="HIST' + n + '"]').selectedOptions[0].textContent.trim(),
    bars: document.querySelectorAll('.linked-views svg .hist' + n + '_all_marks path').length })) });
})()`;
const slide = (name, value) => `(() => {
  const s = document.querySelector('input[type="range"][name="${name}"]');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(s, ${value});
  s.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
})()`;
const pick = (name, label) => `(() => {
  const s = document.querySelector('select[name="${name}"]');
  s.value = [...s.options].find(o => o.textContent.trim() === '${label}').value;
  s.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
})()`;

const failures = [];
const fail = text => failures.push(text);
const page = await openPage({ port: 9337, width: 1366, height: 1000, scale: 1 });
const read = async () => JSON.parse(await page.evalJs(READ));
// A new width, and the spec the page asks for once it has measured it.
const redraw = async (width, after) => {
  await page.S('Emulation.setDeviceMetricsOverride', { width, height: 1000, deviceScaleFactor: 1, mobile: false });
  await page.waitFor(`window.__specs > ${after}`, `a new spec at ${width} px`, 60000);
  await sleep(6000);
  return read();
};
const say = (when, state) => console.log(`  ${when}: ${state.rows} quakes; ` + state.hist.map(h => `${h.picker} ${h.slider} bins (rule ${h.rule}, ${h.bars} bars)`).join(', '));
try {
  await page.S('Page.addScriptToEvaluateOnNewDocument', { source: TAP });
  // Not awaited: Chrome does not always answer Page.navigate, though the page loads.
  page.goto(`${BASE}/dashboard`).catch(() => {});
  await page.waitFor(`location.pathname === '/dashboard' && document.querySelector('.linked-views svg .hist3_view_group') && window.__spec`,
    `the chart at ${BASE}/dashboard (is the app up, and can this Chrome reach it?)`, 90000);
  await sleep(6000);   // the fitted redraw

  const opened = await read();
  say('as it opens', opened);
  opened.hist.forEach((h, i) => {
    const n = i + 1;
    if (h.bins !== h.rule || h.echo !== h.rule) fail(`histogram ${n} was sent ${h.bins} ${h.variable} bins, reported as ${h.echo}; the rule gives ${h.rule}`);
    if (h.slider !== h.rule) fail(`histogram ${n}'s slider opens at ${h.slider}; the rule gives ${h.rule} for ${h.variable}`);
    if (!(h.bars > 0 && h.bars <= h.rule)) fail(`histogram ${n} opens with ${h.bars} bars in ${h.rule} bins`);
  });

  // One slider moved by hand, one picker changed and its slider left alone.
  const mine = opened.hist[1].rule > 50 ? opened.hist[1].rule - 13 : opened.hist[1].rule + 13;
  await page.evalJs(slide('hist2_bins', mine));
  await page.evalJs(pick('HIST3', 'Significance'));
  await sleep(2000);
  const moved = await read();
  if (moved.specs !== opened.specs) fail('moving a control fetched a new spec');
  if (moved.hist[2].slider !== opened.hist[2].slider) fail(`picking a variable moved its bin slider to ${moved.hist[2].slider}`);

  const narrow = await redraw(1200, moved.specs);
  say(`after hist2_bins = ${mine}, histogram 3 by significance, and a redraw at 1200 px`, narrow);
  if (narrow.rows !== opened.rows) fail(`the redraw has ${narrow.rows} rows, not ${opened.rows}`);
  const [h1, h2, h3] = narrow.hist;
  if (h1.slider !== h1.rule) fail(`untouched, histogram 1's slider is at ${h1.slider} after a redraw; the rule gives ${h1.rule}`);
  if (h2.slider !== mine || h2.bins !== mine) fail(`moved to ${mine}, histogram 2's slider is at ${h2.slider} after a redraw (sent ${h2.bins})`);
  if (h2.echo !== h2.rule) fail(`histogram 2 reports the rule as ${h2.echo}, not ${h2.rule}`);
  if (h3.variable !== 'sig') fail(`histogram 3 shows ${h3.variable} after a redraw, not sig`);
  if (h3.slider !== h3.rule) fail(`histogram 3's slider is at ${h3.slider} after a redraw; the rule gives ${h3.rule} for ${h3.variable}`);

  // And it stays the user's through another.
  const wide = await redraw(1366, narrow.specs);
  if (wide.hist[1].slider !== mine) fail(`histogram 2's slider is at ${wide.hist[1].slider} after a second redraw, not ${mine}`);
  if (wide.hist[0].slider !== wide.hist[0].rule || wide.hist[2].slider !== wide.hist[2].rule) fail('a second redraw moved an untouched slider off the rule');
} finally {
  page.close();
}
if (failures.length) { console.log('FAILED\n  ' + failures.join('\n  ')); process.exit(1); }
console.log('each histogram opens on the rule, and a slider moved by hand is kept');
process.exit(0);
