// Assert, in a real browser, that dragging on the map and on a histogram
// filters the other views instead of emptying them.
//
//   CHROME=/path/to/chrome node docs/check_brush.mjs      (with `pixi run app` up)
//
// The map brush matches quakes by an id Vega gives each row of the one dataset
// every layer reads. A layer that came to read a copy of its own would match
// nothing and go blank on a map drag. check_linked_views.mjs sets brushes
// headlessly; this drags the mouse across the page the app serves.
//
// The quakes a drag should leave coloured are counted here from where the
// points are drawn, not read back from the chart.
//
// Env overrides: CHROME, BASE (app url).
import { openPage, sleep } from './cdp.mjs';

const BASE = process.env.BASE || 'http://127.0.0.1:8050';

// What is drawn: each point's centre and whether it is coloured, and how many
// coloured bars and cells there are. And, in the order the points are drawn,
// whether each is outside a brush. Inside every brush a point draws its fill
// or its outline at full opacity, whichever the fill picker gives it (filled
// by Significant, a significant quake's outline is 0 and its fill 1); outside,
// both are at most the Filtered opacity, which opens at 0.15.
const READ = `(() => {
  const all = sel => [...document.querySelectorAll('.linked-views svg ' + sel)];
  const box = sel => { const r = document.querySelector('.linked-views svg ' + sel).getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; };
  return JSON.stringify({
    points: all('.map_points_marks path').map(p => { const r = p.getBoundingClientRect();
      return { x: r.x + r.width / 2, y: r.y + r.height / 2, lit: p.getAttribute('fill') !== 'grey' || p.getAttribute('stroke') !== 'grey' }; }),
    out: all('.map_points_marks path').map(p => Math.max(...['fill-opacity', 'stroke-opacity'].map(a => parseFloat(p.getAttribute(a) ?? '1'))) < 0.99),
    cells: all('.heat_filtered_marks path').length,
    bars: [1, 2, 3].map(n => all('.hist' + n + '_filtered_marks path').length),
    map: box('.map_view_group > g > path.background'), hist: box('.hist1_view_group > g > path.background'),
  });
})()`;

const failures = [];
const fail = text => failures.push(text);
// Tall enough to hold the whole page: a drag has to land on what it is aimed at.
// At 2600 px it held the page until the Query card took a second row of tiles,
// which put the first histogram at 2612 px.
const HEIGHT = 3400;
const page = await openPage({ port: 9338, width: 1366, height: HEIGHT, scale: 1 });
const read = async () => JSON.parse(await page.evalJs(READ));
const drag = async (x0, y0, x1, y1) => {
  const at = (type, x, y, buttons) => page.S('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons, clickCount: 1 });
  await at('mousePressed', x0, y0, 1);
  for (let i = 1; i <= 8; i++) await at('mouseMoved', x0 + (x1 - x0) * i / 8, y0 + (y1 - y0) * i / 8, 1);
  await at('mouseReleased', x1, y1, 0);
  await sleep(1500);
};
const lit = state => state.points.filter(p => p.lit).length;
// Points outside a brush drawn after, so over, the first point inside one.
const over = state => state.out.filter((out, i) => out && i > state.out.indexOf(false)).length;
const drawnUnder = (state, after) => {
  const n = over(state), outside = state.out.filter(Boolean).length;
  console.log(`  ${outside} points outside a brush, ${n} of them drawn over a point inside one`);
  if (!(outside > 0 && outside < state.out.length)) fail(`after ${after}, ${outside} of ${state.out.length} points are outside a brush, which tests nothing`);
  if (n) fail(`after ${after}, ${n} points outside a brush are drawn over points inside it`);
};
try {
  // Not awaited: Chrome does not always answer Page.navigate, though the page loads.
  page.goto(`${BASE}/dashboard`).catch(() => {});
  await page.waitFor(`location.pathname === '/dashboard' && document.querySelector('.linked-views svg .hist3_view_group')`,
    `the chart at ${BASE}/dashboard (is the app up, and can this Chrome reach it?)`, 90000);
  await sleep(6000);   // the fitted redraw

  const opened = await read();
  console.log(`  as it opens: ${opened.points.length} points, ${lit(opened)} coloured; ${opened.cells} coloured cells; ${opened.bars.join(', ')} coloured bars`);
  if (!(lit(opened) > 20 && opened.cells > 0 && opened.bars.every(n => n > 0))) fail('the chart opens with too little drawn to test a brush on');
  for (const [what, box] of [['map', opened.map], ['first histogram', opened.hist]])
    if (!(box.y >= 0 && box.y + box.h <= HEIGHT)) fail(`the ${what} runs from ${Math.round(box.y)} to ${Math.round(box.y + box.h)} px down, outside a window ${HEIGHT} px tall`);

  // A box over the middle of the map.
  const m = opened.map;
  const [x0, y0, x1, y1] = [m.x + m.w * 0.3, m.y + m.h * 0.3, m.x + m.w * 0.62, m.y + m.h * 0.7];
  const inside = p => p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1;
  const want = opened.points.filter(p => p.lit && inside(p)).length;
  await drag(x0, y0, x1, y1);
  const mapped = await read();
  console.log(`  a box on the map over ${want} coloured points: ${lit(mapped)} coloured; ${mapped.cells} cells; ${mapped.bars.join(', ')} bars`);
  if (lit(mapped) !== want) fail(`a box over ${want} coloured points left ${lit(mapped)} coloured`);
  if (!(want > 0 && want < lit(opened))) fail(`the box holds ${want} of ${lit(opened)} coloured points, which tests nothing`);
  if (mapped.cells === 0) fail('the map brush emptied the heatmap');
  if (mapped.cells > opened.cells) fail(`the map brush left more cells (${mapped.cells}) than there were (${opened.cells})`);
  mapped.bars.forEach((n, i) => { if (n === 0) fail(`the map brush emptied histogram ${i + 1}`); });
  drawnUnder(mapped, 'the map brush');

  // Then a stretch of histogram 1, on top of it.
  const h = mapped.hist;
  await drag(h.x + h.w * 0.25, h.y + h.h / 2, h.x + h.w * 0.7, h.y + h.h / 2);
  const both = await read();
  console.log(`  and a stretch of histogram 1: ${lit(both)} coloured; ${both.cells} cells; ${both.bars.join(', ')} bars`);
  if (!(lit(both) > 0 && lit(both) < lit(mapped))) fail(`with a histogram brush as well, ${lit(both)} points are coloured of the map brush's ${lit(mapped)}`);
  if (both.cells === 0 || both.cells > mapped.cells) fail(`with a histogram brush as well, the heatmap has ${both.cells} cells of ${mapped.cells}`);
  if (both.bars[1] === 0 || both.bars[2] === 0) fail('the histogram brush emptied another histogram');
  drawnUnder(both, 'the histogram brush');
} finally {
  page.close();
}
if (failures.length) { console.log('FAILED\n  ' + failures.join('\n  ')); process.exit(1); }
console.log('a drag on the map and on a histogram filters the other views, and draws the points it leaves out under the rest');
process.exit(0);
