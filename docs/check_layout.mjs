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
// And it reads where the points' controls landed. They fill a grid four rows
// deep: a picker, its contrast slider, the box that turns the contrast off and
// its floor. Shape has only a second picker, so each column is as it should be
// only if the stylesheet starts it where it should. It moves each contrast
// slider and ticks each box, and counts what the quakes are drawn in.
//
// And the heatmap's controls, beside the points' above the chart, from the
// map's right edge to the chart's: four columns, each axis's picker over its
// bins and its log box, the colour's picker over its statistic, its contrast
// and the box that turns that off, and the opacity's picker over its statistic
// and its contrast. They stood under the heatmap, two rows between its axis
// and the histograms, until there was no room for the opacity's.
//
// And it reads the places chart_fit.js stored for the stylesheet against where
// each view stands, on a page nobody has touched and again after the window is
// resized. The script once took the stage's place, then set the map's width,
// which rewraps the points' controls above the chart and moves the stage; the
// other views were measured against where the stage had been. At 1280 px every
// group but the map's stood 28 px too high until a control was moved, and
// after a resize from 1366 to 1000 px they stood 42 px too low.
//
// And it asks chart_fit.js for a fit while the chart is not drawn. A new chart
// is on the page for a moment as an empty 20 px svg, and a window dragged
// narrower in steps sends a resize into that moment. The script measured the
// empty svg against the last chart's plots, took the chart to need 749 px
// less than nothing around them, and asked for plots wider than the window;
// a few such steps and the chart stood 2793 px wide in a 1026 px well, with
// its right edge stored at 20 px, until the next resize. It is a race, so it
// is asked for here outright, and then a window is dragged as well.
//
// And the page around the chart: the nav is a rail down the left side, and the
// catalog's status stands in the Query card's banner.
//
// Env overrides: CHROME, BASE (app url), WIDTHS (window widths, comma separated).
import { openPage, sleep } from './cdp.mjs';

const BASE = process.env.BASE || 'http://127.0.0.1:8050';
// 1200 is the narrowest window with the rail; 1100 is one without it, where
// the nav goes back across the top.
// 1280 is where the points' controls rewrap as the map's width is first set.
const WIDTHS = (process.env.WIDTHS || '1920,1366,1280,1200,1100').split(',').map(Number);
// One resize with no reload, between two widths that wrap those controls
// differently.
const RESIZE = (process.env.RESIZE || '1366,1000').split(',').map(Number);
// The chart is never narrower than its plots' floor and what stands around
// them, about 955 px. Beside a 172 px rail that needs a window of 1145, and
// by 1160 the colours are still 5 px short of their gap. So: from 1200.
const RAIL_FROM = 1200;
// Laid over the chart, so each must stay inside it...
const OVER = ['.map-controls', '.beside-hist1', '.beside-hist2', '.beside-hist3', '.bottom-right'];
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

// How far each place chart_fit.js stored is from where that view stands now,
// in px: left and top for a view, right and bottom for the chart.
const STORED = `(() => {
  const well = document.getElementById('visualizer_output'), stage = well.querySelector('.chart-stage');
  const origin = stage.getBoundingClientRect(), stored = name => parseFloat(well.style.getPropertyValue('--' + name));
  const off = {};
  for (const view of ['map', 'heat', 'hist1', 'hist2', 'hist3']) {
    const plot = stage.querySelector('.linked-views svg .' + view + '_view_group path.background').getBoundingClientRect();
    off[view] = [stored(view + '-left') - (plot.left - origin.left), stored(view + '-top') - (plot.top - origin.top)];
  }
  const svg = stage.querySelector('.linked-views svg').getBoundingClientRect();
  off.chart = [stored('chart-right') - (svg.right - origin.left), stored('chart-bottom') - (svg.bottom - origin.top)];
  return JSON.stringify(off);
})()`;
// A place is stored rounded, so half a pixel either way is as near as it gets.
const misplaced = off => Object.entries(off).filter(([, by]) => !by.every(px => Math.abs(px) <= 1))
  .map(([name, by]) => `${name} by ${by.map(px => Math.round(px * 10) / 10).join(' and ')} px`);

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
// And the heatmap's own colour legend, which stands at the chart's right edge:
// its longest titles, and dates for labels.
const PICKS = [['SHAPE_VAR', 'Alert'], ['SIZE_VAR', 'Pager sig'], ['SIZE_VAR', 'Felt reports'], ['OPACITY_VAR', 'DYFI sig'],
  ['HEAT_COLOR', 'Mag sig'], ['HEAT_COLOR', 'CDI'], ['HEAT_COLOR', 'Time'], ['HEAT_COLOR', 'Longitude'], ['HEAT_COLOR', 'Pager sig']];
// A box, ticked or cleared as a hand would.
const tick = name => `(() => { document.querySelector('input[type="checkbox"][name="${name}"]').click(); return true; })()`;
const TICKS = ['HEAT_X_LOG', 'HEAT_Y_LOG'];
// The heatmap's controls, a column each: an axis's picker over its bins and
// its log box, twice, the colour's picker over its statistic, its contrast and
// the box that turns the contrast off, and the opacity's picker over its
// statistic and its contrast.
const HEAT_COLUMNS = [['HEAT_X', 'heat_x_bins', 'HEAT_X_LOG'], ['HEAT_Y', 'heat_y_bins', 'HEAT_Y_LOG'],
  ['HEAT_COLOR', 'CELL_METRIC', 'HEAT_EXP_LOG', 'HEAT_EXP_OFF'], ['HEAT_OPACITY', 'HEAT_OPACITY_METRIC', 'HEAT_OPACITY_EXP_LOG']];
const HEAT_GRID = `(() => {
  const box = el => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom].map(Math.round); };
  const at = {}, wide = {};
  for (const name of ${JSON.stringify(HEAT_COLUMNS.flat())}) {
    const el = document.querySelector('#heat_controls [name="' + name + '"]');
    at[name] = el ? box(el.closest('.vega-bind')) : null;
    // A picker too narrow to read is no picker.
    if (el && el.tagName === 'SELECT') wide[name] = Math.round(el.getBoundingClientRect().width);
  }
  const block = document.querySelector('.over-heat'), points = document.querySelector('.over-map');
  return JSON.stringify({ at, wide, block: block && box(block), points: points && box(points),
    chart: box(document.querySelector('.linked-views svg')) });
})()`;
// A dropdown set to the option with this value.
const choose = (name, value) => `(() => {
  const s = document.querySelector('select[name="${name}"]');
  s.value = '${value}';
  s.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
})()`;
// A colour legend's bar as the browser drew it, and how far each mark of its
// view is from the nearest colour anywhere on it, of 255 in the channel that
// is furthest out. A mark with no value is grey and is not on the bar.
const BAR = (group, marks) => `(() => {
  const svg = document.querySelector('.linked-views svg'), bar = svg.querySelector('.${group} .role-legend-gradient path');
  const id = /url\\(.*#([^)"']+)/.exec(bar.getAttribute('fill') || ''), gradient = id && svg.querySelector('#' + CSS.escape(id[1]));
  const rgb = c => { const m = /rgb\\((\\d+), ?(\\d+), ?(\\d+)\\)/.exec(c || ''); return m ? [+m[1], +m[2], +m[3]] : null; };
  if (!gradient) return JSON.stringify({ stops: 0 });
  const stops = [...gradient.querySelectorAll('stop')].map(s => [parseFloat(s.getAttribute('offset')), rgb(s.getAttribute('stop-color'))]);
  const shown = [];
  for (let j = 0; j <= 2000; j++) {
    const f = j / 2000; let a = stops[0], b = stops[stops.length - 1];
    for (let k = 1; k < stops.length; k++) if (stops[k][0] >= f) { a = stops[k - 1]; b = stops[k]; break; }
    const t = b[0] === a[0] ? 0 : (f - a[0]) / (b[0] - a[0]);
    shown.push(a[1].map((x, i) => x + t * (b[1][i] - x)));
  }
  const fills = [...svg.querySelectorAll('.${marks} path')].map(p => rgb(p.getAttribute('fill'))).filter(Boolean);
  const off = fills.map(c => Math.min(...shown.map(r => Math.max(...r.map((x, i) => Math.abs(x - c[i]))))));
  return JSON.stringify({ stops: stops.length, marks: fills.length, astray: off.filter(d => d > 10).length, worst: Math.round(Math.max(0, ...off) * 10) / 10,
    even: stops.length > 1 && stops.every(([at], k) => Math.abs(at - k / (stops.length - 1)) < 1e-6),
    upright: gradient.getAttribute('x1') === gradient.getAttribute('x2') && gradient.getAttribute('y1') === '1' && gradient.getAttribute('y2') === '0' });
})()`;
// A slider, moved as a hand would move it.
const slide = (name, value) => `(() => {
  const s = document.querySelector('input[type="range"][name="${name}"]');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(s, ${value});
  s.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
})()`;
// The floors at each end: the size legend's symbols grow with the size floor.
const SLIDES = [['SIZE_MIN', 1], ['OPACITY_MIN', 1], ['SIZE_MIN', 0], ['OPACITY_MIN', 0]];
// The quakes as drawn: how many, the narrowest, and the faintest.
const POINTS = `(() => {
  const marks = [...document.querySelectorAll('.linked-views svg .map_points_marks path')];
  const widths = marks.map(m => m.getBBox().width), faint = marks.map(m => +(m.getAttribute('opacity') ?? m.style.opacity ?? 1));
  return JSON.stringify({ n: marks.length, narrowest: Math.min(...widths), widest: Math.max(...widths), faintest: Math.min(...faint) });
})()`;
// The points' controls, each with the box of the label and input Vega drew.
const POINT_CONTROLS = ['SIZE_VAR', 'SIZE_EXP_LOG', 'SIZE_EXP_OFF', 'SIZE_MIN', 'COLOR_VAR', 'COLOR_EXP_LOG', 'COLOR_EXP_OFF', 'COLOR_MIN',
  'OPACITY_VAR', 'OPACITY_EXP_LOG', 'OPACITY_EXP_OFF', 'OPACITY_MIN', 'SHAPE_VAR', 'FILL_VAR'];
// How many different sizes, colours and opacities the quakes are drawn in, and
// how solid a contrast's slider is drawn. A point's width depends on its shape
// as well as its size, so sizes are counted by width.
const KINDS = `(() => {
  const marks = [...document.querySelectorAll('.linked-views svg .map_points_marks path')];
  const kinds = read => new Set(marks.map(read)).size;
  const dim = name => +getComputedStyle(document.querySelector('#point_controls [name="' + name + '"]').closest('.vega-bind')).opacity;
  return JSON.stringify({
    n: marks.length,
    SIZE: kinds(m => m.getBBox().width.toFixed(1)),
    COLOR: new Set(marks.map(m => m.getAttribute('fill')).filter(f => f !== 'grey')).size,
    OPACITY: kinds(m => m.getAttribute('opacity') ?? m.style.opacity ?? '1'),
    solid: { SIZE: dim('SIZE_EXP_LOG'), COLOR: dim('COLOR_EXP_LOG'), OPACITY: dim('OPACITY_EXP_LOG') },
  });
})()`;
const GRID = `(() => {
  const out = {};
  for (const name of ${JSON.stringify(POINT_CONTROLS)}) {
    const el = document.querySelector('#point_controls [name="' + name + '"]');
    const b = el && el.closest('.vega-bind').getBoundingClientRect();
    out[name] = b ? [b.left, b.top, b.right, b.bottom].map(Math.round) : null;
  }
  const block = document.querySelector('.over-map').getBoundingClientRect(), chart = document.querySelector('.linked-views svg').getBoundingClientRect();
  return JSON.stringify({ at: out, gap: Math.round(chart.top - block.bottom) });
})()`;

// The site's nav and the Query card's banner.
const FRAME = `(() => {
  const box = s => { const el = document.querySelector(s); if (!el) return null;
    const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom].map(Math.round); };
  const text = s => { const el = document.querySelector(s); return el ? el.textContent.trim() : null; };
  return JSON.stringify({
    rail: box('.site-header'), page: box('.page'), brand: box('.brand'), status: box('.query-status .status'), panel: box('#loader_control_panel'),
    links: [...document.querySelectorAll('.site-header .nav-link')].map(a => { const b = a.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom].map(Math.round); }),
    inRail: !!document.querySelector('.site-header .status, .site-header .status-live, .site-header #header_count'),
    live: text('.query-status .status-live'), count: text('.query-status #header_count'), span: text('.query-status #header_range'),
    tall: innerHeight, sideways: document.documentElement.scrollWidth - innerWidth });
})()`;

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
    // First, before anything is moved: moving a control stores every place
    // afresh, which would hide a place stored wrongly as the page opened.
    const astray = misplaced(JSON.parse(await page.evalJs(STORED)));
    if (astray.length) fail(`untouched, the stored places are off: ${astray.join('; ')}`);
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

    // The colours' controls: four rows. Three inputs; the water's hue,
    // saturation and lightness; the land's; and the scale's dropdown.
    const SWATCH_ROWS = [['CANVAS', 'BORDER', 'GRATICULE'], ['WATER_H', 'WATER_S', 'WATER_L'], ['LAND_H', 'LAND_S', 'LAND_L'], ['COLOR_SCHEME']];
    const swatch = JSON.parse(await page.evalJs(`(() => { const out = {}; for (const name of ${JSON.stringify(SWATCH_ROWS.flat())}) {
      const el = document.querySelector('#colour_controls [name="' + name + '"]'); const b = el && el.closest('.vega-bind').getBoundingClientRect();
      out[name] = b ? [b.left, b.top, b.right, b.bottom].map(Math.round) : null; } return JSON.stringify(out); })()`));
    const lacking = SWATCH_ROWS.flat().filter(name => !swatch[name]);
    if (lacking.length) fail(`the colours' controls lack ${lacking.join(', ')}`);
    else SWATCH_ROWS.forEach((row, i) => {
      const cells = row.map(name => swatch[name]);
      if (cells.some(c => c[1] !== cells[0][1])) fail(`${row.join(', ')} are not on one row: tops ${cells.map(c => c[1]).join(', ')}`);
      if (cells.some((c, j) => j && c[0] < cells[j - 1][2])) fail(`${row.join(', ')} do not run left to right`);
      if (i && cells[0][1] < swatch[SWATCH_ROWS[i - 1][0]][3]) fail(`${row[0]} is not under ${SWATCH_ROWS[i - 1][0]}`);
      if (cells.some(c => c[0] < colours[0] || c[2] > colours[2] + 1)) fail(`${row.join(', ')} reach outside the colours' block`);
    });

    // The points' controls: four columns of a picker, its contrast, the box
    // that turns the contrast off and its floor, where it has them; the last
    // column is the two pickers without.
    const grid = JSON.parse(await page.evalJs(GRID));
    const missing = POINT_CONTROLS.filter(name => !grid.at[name]);
    if (missing.length) fail(`the points' controls lack ${missing.join(', ')}`);
    else {
      const columns = [['SIZE_VAR', 'SIZE_EXP_LOG', 'SIZE_EXP_OFF', 'SIZE_MIN'], ['COLOR_VAR', 'COLOR_EXP_LOG', 'COLOR_EXP_OFF', 'COLOR_MIN'], ['OPACITY_VAR', 'OPACITY_EXP_LOG', 'OPACITY_EXP_OFF', 'OPACITY_MIN'], ['SHAPE_VAR', 'FILL_VAR']];
      columns.forEach((column, i) => {
        const [head, ...under] = column.map(name => grid.at[name]);
        if (head[1] !== grid.at.SIZE_VAR[1]) fail(`${column[0]} is not on the top row of the points' controls`);
        if (i && head[0] < grid.at[columns[i - 1][0]][2]) fail(`${column[0]} is not to the right of ${columns[i - 1][0]}`);
        under.forEach((box, j) => {
          const above = j ? under[j - 1] : head;
          if (box[0] !== head[0] || box[1] < above[3]) fail(`${column[j + 1]} is not under ${column[j]}: ${box.join(',')} against ${above.join(',')}`);
        });
      });
      if (grid.gap < 0) fail(`the points' controls reach ${-grid.gap} px over the chart`);
    }

    // The nav: a rail down the left edge, as tall as the window, its links
    // one under another, and the page beside it.
    const frame = JSON.parse(await page.evalJs(FRAME));
    if (!frame.rail || !frame.page || frame.links.length !== 2) fail(`the page has ${frame.links.length} nav links${frame.rail ? '' : ' and no nav'}`);
    else if (width < RAIL_FROM) {
      // Too narrow for a rail and the chart both: the nav is across the top.
      const [l, t, r, b] = frame.rail;
      if (l !== 0 || t !== 0 || r !== width || b > 90 || frame.page[1] < b || frame.page[0] !== 0) fail(`in a window narrower than ${RAIL_FROM} px the nav is at ${frame.rail.join(',')} and the page at ${frame.page.join(',')}, not a bar across the top`);
      if (frame.sideways > 0) fail(`the page is ${frame.sideways} px wider than the window`);
    } else {
      const [l, t, r, b] = frame.rail;
      if (l !== 0 || t !== 0 || r > 220 || b < frame.tall - 1) fail(`the nav is at ${frame.rail.join(',')} in a window ${frame.tall} px tall, not a rail down its left side`);
      if (frame.page[0] < r) fail(`the page starts at ${frame.page[0]} px, under the nav, which ends at ${r}`);
      if (frame.links[1][1] < frame.links[0][3] || frame.links[0][1] < frame.brand[3]) fail(`the nav's links are not one under another, under the name: ${JSON.stringify(frame.links)}`);
      if (frame.links.some(a => a[0] < l || a[2] > r) || frame.brand[2] > r) fail(`the nav's name or links reach outside it: ${JSON.stringify([frame.brand, ...frame.links])}`);
      if (frame.sideways > 0) fail(`the page is ${frame.sideways} px wider than the window`);
    }
    // The catalog's status: in the Query card's banner, at its right.
    if (frame.inRail) fail('the nav still carries the catalog status');
    if (!frame.status || !frame.panel) fail('the Query card has no status');
    else {
      const [sl, st, sr, sb] = frame.status, [pl, pt, pr] = frame.panel;
      if (st < pt || sb > pt + 44 || sr > pr || sl < pl + 90) fail(`the status is at ${frame.status.join(',')}; the Query banner is the top 40 px of ${frame.panel.join(',')}`);
      if (frame.live !== 'catalog live' || !/^[\d,]+ loaded$/.test(frame.count) || !/^\d{4}-\d\d-\d\d → \d{4}-\d\d-\d\d$/.test(frame.span))
        fail(`the Query banner reads "${frame.live}", "${frame.span}", "${frame.count}"`);
    }

    // The heatmap's block: above the chart, clear of the points' block and to
    // its right, out to the chart's right edge; each column a picker over what
    // goes with it, as the points' are.
    const heat = JSON.parse(await page.evalJs(HEAT_GRID));
    const absent = HEAT_COLUMNS.flat().filter(name => !heat.at[name]);
    if (absent.length || !heat.block || !heat.points) fail(`the heatmap's controls lack ${[...absent, ...(heat.block ? [] : ['their block'])].join(', ')}`);
    else {
      const [block, points, chart] = [heat.block, heat.points, heat.chart];
      if (block[3] > chart[1]) fail(`the heatmap's controls reach ${block[3] - chart[1]} px over the chart`);
      if (block[0] < points[2] + 30) fail(`the heatmap's controls start ${block[0] - points[2]} px right of the points', not 36`);
      if (Math.abs(block[2] - chart[2]) > 2) fail(`the heatmap's controls end ${chart[2] - block[2]} px short of the chart's right edge`);
      if (block[1] !== points[1]) fail(`the heatmap's controls stand at ${block[1]}, the points' at ${points[1]}`);
      HEAT_COLUMNS.forEach((column, i) => {
        const [head, ...under] = column.map(name => heat.at[name]);
        if (head[1] !== heat.at.HEAT_X[1]) fail(`${column[0]} is not on the top row of the heatmap's controls`);
        if (i && head[0] < heat.at[HEAT_COLUMNS[i - 1][0]][2]) fail(`${column[0]} is not to the right of ${HEAT_COLUMNS[i - 1][0]}`);
        under.forEach((box, j) => {
          const above = j ? under[j - 1] : head;
          if (box[0] !== head[0] || box[1] < above[3]) fail(`${column[j + 1]} is not under ${column[j]}: ${box.join(',')} against ${above.join(',')}`);
        });
        for (const name of column) if (heat.at[name][2] > block[2] + 1) fail(`${name} reaches past the heatmap's controls`);
      });
      for (const [name, px] of Object.entries(heat.wide)) if (px < 100) fail(`the ${name} picker is ${px} px wide`);
      console.log(`  ${width} px: the heatmap's controls ${block[2] - block[0]} x ${block[3] - block[1]} px, ${block[0] - points[2]} px right of the points', `
        + `pickers ${Object.values(heat.wide).join(', ')} px wide`);
    }

    const before = JSON.parse(await page.evalJs(DRAWN));
    if (before.past > 0) fail(`"${before.what}" is drawn ${before.past} px outside the chart`);
    // The heatmap's own contrast, in its block under the colour's picker and
    // statistic: the slider recolours the cells, the box makes them one colour,
    // no plot moves. Before any picker is touched, while the cells are still in
    // many colours.
    if (!(await page.evalJs(`!!document.querySelector('#heat_controls input[type="range"][name="HEAT_EXP_LOG"]') && !!document.querySelector('#heat_controls input[type="checkbox"][name="HEAT_EXP_OFF"]')`))) fail('the heatmap has no contrast slider or no box');
    else {
      const cells = () => page.evalJs(`[...document.querySelectorAll('.linked-views svg .heat_filtered_marks path')].map(p => p.getAttribute('fill')).join('|')`);
      const still = async what => { const after = JSON.parse(await page.evalJs(DRAWN)); if (after.plots.join(' ') !== before.plots.join(' ')) fail(`${what} moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`); if (after.past > 0) fail(`${what}: "${after.what}" is drawn ${after.past} px outside the chart`); };
      const opened = await cells();
      const heatOpens = await page.evalJs(`document.querySelector('input[type="range"][name="HEAT_EXP_LOG"]').value`);
      await page.evalJs(slide('HEAT_EXP_LOG', 1));
      await sleep(2000);
      const spread = await cells();
      if (spread === opened) fail('the heatmap contrast slider at 1 left the cells as they were');
      await still('HEAT_EXP_LOG = 1');
      // The box, ticked with the slider back at 0, where the cells differ: a
      // contrast of 10 may already have drawn them alike.
      await page.evalJs(slide('HEAT_EXP_LOG', 0));
      await sleep(2000);
      const many = new Set((await cells()).split('|')).size;
      await page.evalJs(tick('HEAT_EXP_OFF'));
      await sleep(2000);
      const flat = new Set((await cells()).split('|')).size;
      if (!(flat === 1 && many > 1)) fail(`with the heatmap's contrast off its cells are in ${flat} colours, and in ${many} with it on`);
      await still('HEAT_EXP_OFF ticked');
      await page.evalJs(tick('HEAT_EXP_OFF'));
      await page.evalJs(slide('HEAT_EXP_LOG', heatOpens));
      await sleep(2000);
      if ((await cells()) !== opened) fail(`the heatmap contrast back at ${heatOpens}, where it opened, did not put the cells back`);
      console.log(`  ${width} px: heatmap contrast: ${new Set(opened.split('|')).size} colours at 10^0, ${new Set(spread.split('|')).size} at 10^1, ${flat} with the box ticked`);
      // Each colour legend's bar holds the colours its marks are drawn in, at a
      // strong contrast too. Vega's own bar did not: by felt reports at -1,
      // 41 of 90 cells were more than 40 of 255 from every colour on it. The
      // stops are written out in the template; this is the browser drawing them.
      // They are told from Vega's own by their places: the template's stand
      // evenly up the bar, Vega's at round numbers, which a strong contrast
      // bunches at one end. A mark may be 10 of 255 from the nearest colour on
      // its bar: 17 stops are within 5.1 of the scale on turbo from a floor of
      // 0, where the chart opens, worked out as below from d3's turbo every
      // two-thousandth of the bar, so no mark drawn from that scale is further.
      // 9 stops were 16.6 out there; see exact_bar in tests/test_spec.py.
      for (const [whose, group, marks, picker, slider] of [["the heatmap's", 'heat_view_group', 'heat_filtered_marks', 'HEAT_COLOR', 'HEAT_EXP_LOG'],
                                                             ["the points'", 'map_view_group', 'map_points_marks', 'COLOR_VAR', 'COLOR_EXP_LOG']]) {
        const was = await page.evalJs(`document.querySelector('select[name="${picker}"]').value`);
        const slid = await page.evalJs(`document.querySelector('input[type="range"][name="${slider}"]').value`);
        await page.evalJs(choose(picker, 'felt'));
        await page.evalJs(slide(slider, -1));
        await sleep(2500);
        const bar = JSON.parse(await page.evalJs(BAR(group, marks)));
        if (!(bar.even && bar.upright)) fail(`${whose} colour bar is drawn from ${bar.stops} stops${bar.even ? '' : ' not evenly spaced'}${bar.upright ? '' : ', and not from its bottom to its top'}`);
        else if (!(bar.marks > 1 && bar.astray === 0)) fail(`by felt reports at a slider of -1, ${bar.astray} of ${bar.marks} marks are more than 10 of 255 from every colour on ${whose} bar, the worst ${bar.worst}`);
        else console.log(`  ${width} px: ${whose} bar by felt reports at 10^-1: ${bar.stops} stops, ${bar.marks} marks within ${bar.worst} of 255 of it`);
        await page.evalJs(choose(picker, was));
        await page.evalJs(slide(slider, slid));
        await sleep(2500);
      }
      if ((await cells()) !== opened) fail('the heatmap is not as it opened after its legend was read');
    }
    for (const [name, label] of PICKS) {
      await page.evalJs(pick(name, label));
      await sleep(2000);
      const after = JSON.parse(await page.evalJs(DRAWN));
      if (after.past > 0) fail(`${name} = ${label}: "${after.what}" is drawn ${after.past} px outside the chart`);
      if (after.plots.join(' ') !== before.plots.join(' ')) fail(`${name} = ${label} moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`);
    }
    // On an axis that has a logarithm to draw: time ignores its box. Felt
    // reports run from zero into the thousands, so its labels are the widest.
    await page.evalJs(pick('HEAT_X', 'Felt reports'));
    await page.evalJs(pick('HEAT_Y', 'Felt reports'));
    for (const name of TICKS) {
      if (!(await page.evalJs(`!!document.querySelector('input[type="checkbox"][name="${name}"]')`))) { fail(`there is no ${name} box`); continue; }
      await page.evalJs(tick(name));
      await sleep(2000);
      const after = JSON.parse(await page.evalJs(DRAWN));
      if (after.past > 0) fail(`${name} ticked: "${after.what}" is drawn ${after.past} px outside the chart`);
      if (after.plots.join(' ') !== before.plots.join(' ')) fail(`${name} ticked moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`);
    }
    for (const [name, value] of SLIDES) {
      if (!(await page.evalJs(`!!document.querySelector('input[type="range"][name="${name}"]')`))) { fail(`there is no ${name} slider`); continue; }
      await page.evalJs(slide(name, value));
      await sleep(2000);
      const after = JSON.parse(await page.evalJs(DRAWN)), points = JSON.parse(await page.evalJs(POINTS));
      // That the slider took: at a floor of 1 every quake is drawn alike.
      if (!(points.n > 0)) fail(`${name} = ${value}: no quakes are drawn`);
      if (name === 'OPACITY_MIN' && Math.abs(points.faintest - value) > 0.005) fail(`OPACITY_MIN = ${value}: the faintest quake is drawn at ${points.faintest}`);
      if (name === 'SIZE_MIN' && value === 1 && points.narrowest < 14) fail(`SIZE_MIN = 1: the smallest quake is ${points.narrowest.toFixed(1)} px across, the largest ${points.widest.toFixed(1)}`);
      if (after.past > 0) fail(`${name} = ${value}: "${after.what}" is drawn ${after.past} px outside the chart`);
      if (after.plots.join(' ') !== before.plots.join(' ')) fail(`${name} = ${value} moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`);
      console.log(`  ${width} px: ${name} = ${value}: ${points.n} quakes, ${points.narrowest.toFixed(1)} to ${points.widest.toFixed(1)} px across, the faintest at ${points.faintest}`);
    }
    // The contrasts, with the floors back where a contrast shows. Each slider
    // to both ends, then its box: ticked, the quakes are drawn alike wherever
    // the slider stands, its slider is dimmed, and no plot moves. Each contrast
    // starts at 0 and the colour floor at 0.2, where the chart opened until
    // 2026-11-30: it now opens with the size contrast at 0.7, where three
    // sizes are drawn, too few to tell a contrast by.
    await page.evalJs(slide('SIZE_MIN', 0.3));
    await page.evalJs(slide('OPACITY_MIN', 0.01));
    await page.evalJs(slide('COLOR_MIN', 0.2));
    for (const channel of ['SIZE', 'COLOR', 'OPACITY']) await page.evalJs(slide(`${channel}_EXP_LOG`, 0));
    await sleep(2000);
    const varied = JSON.parse(await page.evalJs(KINDS));
    for (const channel of ['SIZE', 'COLOR', 'OPACITY']) {
      const slider = `${channel}_EXP_LOG`, box = `${channel}_EXP_OFF`;
      if (!(await page.evalJs(`!!document.querySelector('input[type="range"][name="${slider}"]') && !!document.querySelector('input[type="checkbox"][name="${box}"]')`))) { fail(`${channel} has no contrast slider or no box`); continue; }
      const unmoved = async what => {
        const after = JSON.parse(await page.evalJs(DRAWN));
        if (after.past > 0) fail(`${what}: "${after.what}" is drawn ${after.past} px outside the chart`);
        if (after.plots.join(' ') !== before.plots.join(' ')) fail(`${what} moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`);
      };
      // A readout that widened with its number would shorten the track under
      // the hand that is dragging it: "-1" is two characters and "-0.3" four.
      // What the page's own slider says, not what this check asked of it: a
      // slider told to go past its end stops there without complaint.
      const reads = () => page.evalJs(`(() => { const s = document.querySelector('input[type="range"][name="${slider}"]'); return [s.min, s.max, s.step, s.value].join(' '); })()`);
      if (!(await reads()).startsWith('-1 1 0.1 ')) fail(`${slider} runs "${await reads()}" (min, max, step, value), not from -1 to 1 by 0.1`);
      const tracks = [];
      for (const value of [-1, -0.3, 1]) {
        await page.evalJs(slide(slider, value));
        await sleep(2000);
        await unmoved(`${slider} = ${value}`);
        if (+(await reads()).split(' ')[3] !== value) fail(`${slider} slid to ${value} reads ${(await reads()).split(' ')[3]}`);
        tracks.push(+(await page.evalJs(`document.querySelector('input[type="range"][name="${slider}"]').getBoundingClientRect().width`)));
      }
      if (Math.max(...tracks) - Math.min(...tracks) > 0.5) fail(`${slider}'s track is ${tracks.map(t => t.toFixed(1)).join(', ')} px long at -1, -0.3 and 1`);
      const spread = JSON.parse(await page.evalJs(KINDS));
      // The box, ticked with the slider at 0, where the quakes differ most: a
      // contrast of 10 has already drawn most of them alike.
      await page.evalJs(slide(slider, 0));
      await sleep(2000);
      await page.evalJs(tick(box));
      await sleep(2000);
      const flat = JSON.parse(await page.evalJs(KINDS));
      await unmoved(`${box} ticked`);
      // Four shapes at most, each its own width at one size.
      const most = channel === 'SIZE' ? 4 : 1;
      if (!(flat.n > 0 && flat[channel] <= most && varied[channel] > most)) fail(`${box} ticked: the quakes are drawn in ${flat[channel]} ${channel.toLowerCase()}s, and in ${varied[channel]} with the slider at 0`);
      if (!(flat.solid[channel] < 1 && spread.solid[channel] === 1)) fail(`${box} ticked: its slider is drawn at ${flat.solid[channel]} of solid, and at ${spread.solid[channel]} unticked`);
      // And while it is ticked the slider changes nothing.
      await page.evalJs(slide(slider, 1));
      await sleep(2000);
      const held = JSON.parse(await page.evalJs(KINDS));
      if (held[channel] !== flat[channel]) fail(`${box} ticked: moving the slider to 1 changed the quakes from ${flat[channel]} ${channel.toLowerCase()}s to ${held[channel]}`);
      await page.evalJs(tick(box));
      await page.evalJs(slide(slider, 0));
      await sleep(2000);
      const back = JSON.parse(await page.evalJs(KINDS));
      if (back[channel] !== varied[channel]) fail(`${box} unticked and the slider back at 0: ${back[channel]} ${channel.toLowerCase()}s, where there were ${varied[channel]}`);
      console.log(`  ${width} px: ${channel} contrast: ${varied[channel]} kinds at 10^0, ${spread[channel]} at 10^1, ${flat[channel]} with the box ticked`);
    }
    // The water's and the land's sliders, moved in the page: the basemap is
    // repainted, no plot moves, and a track keeps its length from "0" to "360".
    for (const [name, mark] of [['WATER', 'water'], ['LAND', 'land']]) {
      const fill = () => page.evalJs(`document.querySelector('.linked-views svg .${mark}_marks path').getAttribute('fill')`);
      const track = () => page.evalJs(`document.querySelector('input[type="range"][name="${name}_H"]').getBoundingClientRect().width`);
      if (!(await page.evalJs(`['H', 'S', 'L'].every(part => !!document.querySelector('input[type="range"][name="${name}_' + part + '"]'))`))) { fail(`${name} lacks a slider`); continue; }
      const opened = await fill(), tracks = [+(await track())];
      for (const [part, value] of [['H', 120], ['S', 100], ['L', 50]]) await page.evalJs(slide(`${name}_${part}`, value));
      await sleep(2000);
      tracks.push(+(await track()));
      const moved = JSON.parse(await page.evalJs(DRAWN));
      if ((await fill()) !== 'rgb(0, 255, 0)') fail(`${name}'s sliders at 120, 100, 50 fill the ${mark} ${await fill()}, not rgb(0, 255, 0)`);
      if (moved.plots.join(' ') !== before.plots.join(' ')) fail(`${name}'s sliders moved a plot: ${before.plots.join(' ')} -> ${moved.plots.join(' ')}`);
      await page.evalJs(slide(`${name}_H`, 0));
      await sleep(1000);
      tracks.push(+(await track()));
      if (Math.max(...tracks) - Math.min(...tracks) > 0.5) fail(`${name}_H's track is ${tracks.map(t => t.toFixed(1)).join(', ')} px long as its number changes`);
      console.log(`  ${width} px: ${mark} ${opened} -> ${await fill()} with its sliders at 0, 100, 50; hue track ${tracks[0].toFixed(0)} px`);
    }
    // The colour floor, to both ends: at 1 every quake has the scheme's last
    // colour, and neither end moves a plot.
    if (!(await page.evalJs(`!!document.querySelector('input[type="range"][name="COLOR_MIN"]')`))) fail('there is no COLOR_MIN slider');
    else {
      const colours = {};
      for (const value of [0, 1, 0.2]) {
        await page.evalJs(slide('COLOR_MIN', value));
        await sleep(2000);
        const after = JSON.parse(await page.evalJs(DRAWN));
        if (after.past > 0) fail(`COLOR_MIN = ${value}: "${after.what}" is drawn ${after.past} px outside the chart`);
        if (after.plots.join(' ') !== before.plots.join(' ')) fail(`COLOR_MIN = ${value} moved a plot: ${before.plots.join(' ')} -> ${after.plots.join(' ')}`);
        colours[value] = JSON.parse(await page.evalJs(KINDS)).COLOR;
      }
      if (!(colours[1] === 1 && colours[0] > 1 && colours[0.2] === varied.COLOR)) fail(`the quakes are drawn in ${colours[0]}, ${colours[1]} and ${colours[0.2]} colours at a colour floor of 0, 1 and 0.2; there were ${varied.COLOR}`);
      console.log(`  ${width} px: colour floor: ${colours[0]} colours at 0, ${colours[1]} at 1, ${colours[0.2]} at 0.2`);
    }
  }
  // A resize, with no reload and nothing moved after it.
  const [from, to] = RESIZE;
  await page.S('Emulation.setDeviceMetricsOverride', { width: from, height: 1000, deviceScaleFactor: 1, mobile: false });
  page.goto('about:blank').catch(() => {});
  await page.waitFor(`location.href === 'about:blank'`, 'a blank page', 30000);
  page.goto(`${BASE}/dashboard`).catch(() => {});
  await sleep(1000);
  await page.waitFor(`location.pathname === '/dashboard' && document.querySelector('.linked-views svg .hist3_view_group')`, `the chart at ${from} px`, 90000);
  await sleep(6000);
  await page.S('Emulation.setDeviceMetricsOverride', { width: to, height: 1000, deviceScaleFactor: 1, mobile: false });
  await sleep(8000);   // the resize settles, then the chart is redrawn to fit
  const astray = misplaced(JSON.parse(await page.evalJs(STORED)));
  if (astray.length) failures.push(`resized from ${from} to ${to} px, the stored places are off: ${astray.join('; ')}`);
  else console.log(`  resized from ${from} to ${to} px: every stored place is where its view stands`);

  // A window dragged narrower in steps, each landing while the last one's
  // chart may still be drawing. Then nothing is touched.
  const FITS = `(() => { const well = document.getElementById('visualizer_output'), svg = well.querySelector('.linked-views svg');
    return JSON.stringify({ chart: Math.round(svg.getBoundingClientRect().width), scrolls: well.scrollWidth - well.clientWidth }); })()`;
  await page.S('Emulation.setDeviceMetricsOverride', { width: 1366, height: 1000, deviceScaleFactor: 1, mobile: false });
  await sleep(8000);
  for (const width of [1340, 1310, 1290, 1270, 1250, 1230, 1200]) {
    await page.S('Emulation.setDeviceMetricsOverride', { width, height: 1000, deviceScaleFactor: 1, mobile: false });
    await sleep(300);
  }
  await sleep(10000);
  const dragged = JSON.parse(await page.evalJs(FITS)), adrift = misplaced(JSON.parse(await page.evalJs(STORED)));
  if (dragged.scrolls > 0) failures.push(`dragged from 1366 to 1200 px in seven steps, the chart is ${dragged.chart} px wide and ${dragged.scrolls} px wider than its well`);
  else if (adrift.length) failures.push(`dragged from 1366 to 1200 px in seven steps, the stored places are off: ${adrift.join('; ')}`);
  else console.log(`  dragged from 1366 to 1200 px in seven steps: the chart is ${dragged.chart} px wide, inside its well, and every stored place holds`);

  // And the moment itself: an empty svg where the chart was, a spec the script
  // has not measured, the last chart's signals, and a resize.
  const undrawn = JSON.parse(await page.evalJs(`(() => {
    const well = document.getElementById('visualizer_output'), svg = well.querySelector('.linked-views svg'), style = getComputedStyle(well);
    const inner = well.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    const built = Math.round(parseFloat(well.style.getPropertyValue('--map-width')) + parseFloat(well.style.getPropertyValue('--heat-width')));
    const right = well.style.getPropertyValue('--chart-right');
    const empty = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    empty.setAttribute('width', 20); empty.setAttribute('height', 20);
    svg.parentNode.replaceChild(empty, svg);
    let asked;
    try { asked = window.dash_clientside.chart.fit(Date.now(), { PLOT_WIDTH: built }, null, 'a spec not yet drawn'); }
    finally { empty.parentNode.replaceChild(svg, empty); }
    const none = asked === window.dash_clientside.no_update;
    return JSON.stringify({ inner, built, none, plots: none ? null : asked.plots, right, after: well.style.getPropertyValue('--chart-right') });
  })()`));
  if (!undrawn.none && !(undrawn.plots > 0 && undrawn.plots < undrawn.inner)) failures.push(`asked to fit while the chart was an empty svg, the page asked for plots ${undrawn.plots} px wide in a well ${undrawn.inner} px wide`);
  else if (undrawn.after !== undrawn.right) failures.push(`asked to fit while the chart was an empty svg, the page stored the chart's right edge at ${undrawn.after}, where it had ${undrawn.right}`);
  else console.log(`  asked to fit while the chart was an empty svg: plots ${undrawn.none ? 'left alone' : undrawn.plots + ' px'} in a well of ${undrawn.inner} px, and the stored places kept`);
} finally {
  page.close();
}
if (failures.length) { console.log('FAILED\n  ' + failures.join('\n  ')); process.exit(1); }
console.log('the controls over the chart keep clear of each other and inside it; the floors sit under their contrasts and move no plot; a ticked box flattens its contrast');
process.exit(0);
