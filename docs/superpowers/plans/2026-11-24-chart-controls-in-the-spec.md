# Chart Controls in the Spec Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every chart control in the Dash app becomes a bound param of the hand-written Vega-Lite spec, so each one redraws in the browser as it moves.

**Architecture:** `linked_views.vl.json` grows one piece per task: a time bin slider, point encoding pickers, two selectable histograms, heatmap axis and metric pickers, and colour inputs. A picked variable reaches a scale through a `calculate` into a fixed field; axes whose variable changes are drawn on a fixed 0–1 scale and relabelled. Python still only inlines rows, and now carries every bound param across a data refresh.

**Tech Stack:** Vega-Lite 5.20.1 and Vega 5.30.0 (as bundled by dash-vega-components 0.11), Dash, pytest, a headless Node check.

**Spec:** `docs/superpowers/specs/2026-11-24-chart-controls-in-the-spec-design.md`

## Global Constraints

- The chart must compile and run under exactly Vega 5.30.0 and Vega-Lite 5.20.1. `docs/check_linked_views.mjs` pins them.
- The chart stays one hand-written JSON file: `src/earthquake_dashboard/specs/linked_views.vl.json`. No generator.
- No chart control makes a server request or sends a new spec. No control clears a brush.
- Every quake layer reads `{"name": "eq"}` and nothing else. No layer fetches data.
- Keep the branch's fixes: epoch-millisecond times with UTC scales, `href` and the curated tooltip on map points, magma trimmed to `{"name": "magma", "extent": [0.2, 1]}` on every data-driven colour, the basemap pinned to `vega-datasets@v1.29.0`.
- Camera params keep their names: `PROJECTION`, `zoom`, `rotate0`, `rotate1`, `rotate2`. The map stays 500 × 400.
- Run commands from the worktree root. Both of these load this worktree's `src` (checked 2026-11-24: 97 tests pass, the check prints `OK`):
  - `pixi run check` (lint, then every test). For one test while working: `pixi run pytest tests/test_spec.py::test_name -v`.
  - `node docs/check_linked_views.mjs` (needs network: npm and the jsdelivr basemap)
- "Run both commands" in a task means those two. Every commit leaves both green. Commit locally; do not push.
- Commit messages end with `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- The shell's `grep` skips git-ignored files. Use `/usr/bin/grep` for whole-tree searches.

## Review Focus

Inputs the design implies but does not spell out. Each is pinned by a check in the task named.

1. **A row missing the picked variable** (USGS sends null magnitude and depth). It is left out of that histogram or heatmap and out of any brush drawn on it, and still counts in every other view. Tasks 4 and 5.
2. **A variable with no range** (one row, or every value equal). The histogram draws one bar and the heatmap one cell; nothing is NaN and nothing errors. Tasks 4 and 5.
3. **A row with no time.** It is left out of the time histogram, not drawn off the axis at 1970. Task 2.
4. **Heatmap X and Y set to the same variable.** It draws a diagonal that accounts for every row. Task 5.
5. **A bin count of 1.** One bar, or one cell, spanning the whole axis. Tasks 2, 4 and 5.

## Shared definitions

Tasks refer to these by name. `{H}`/`{h}` stand for `HIST1`/`hist1` or `HIST2`/`hist2`; `{A}`/`{a}` for `X`/`x` or `Y`/`y`.

**Layer names.** Each quake layer gets a `name`, which Vega-Lite turns into a mark named `<name>_marks`. Existing `description` values stay.

| View | Brush layer | Grey layer | Coloured layer |
|---|---|---|---|
| Map | — | — | `map_points` |
| Time | `time_brush` | `time_all` | `time_filtered` |
| Histogram 1 | `hist1_brush` | `hist1_all` | `hist1_filtered` |
| Histogram 2 | `hist2_brush` | `hist2_all` | `hist2_filtered` |
| Heatmap | — | `heat_all` | `heat_filtered` |

**Variables.** Column codes with the labels dropdowns show (`bind.labels`) and titles use (`VAR_LABEL`):

| Code | Dropdown label | `VAR_LABEL` |
|---|---|---|
| `time` | Time | Time (UTC) |
| `mag` | Magnitude | Magnitude |
| `depth` | Depth | Depth (km) |
| `sig` | Significance | Significance |
| `lat` | Latitude | Latitude |
| `lon` | Longitude | Longitude |

`POINT_VARS = mag, depth, sig`. `HIST_VARS = POINT_VARS + lat, lon`. `HEAT_VARS = time + HIST_VARS`.

**Bound params**, in file order, which is the panel order:

| Group | Name | Default | Input | Label |
|---|---|---|---|---|
| Map | `PROJECTION` | `orthographic` | select, options unchanged | Projection |
| | `zoom` | `150` | range 10–1000 step 1 | Zoom |
| | `rotate0`, `rotate1`, `rotate2` | `0` | unchanged | unchanged |
| Colours | `CANVAS` | `#0e0435` | color | Canvas |
| | `LAND` | `#d3d3d3` | color | Land |
| | `BORDER` | `#808080` | color | Borders |
| Points | `SIZE_VAR` | `mag` | select `POINT_VARS` | Point size |
| | `SIZE_EXP` | `1` | range 0.5–4 step 0.5 | Size contrast |
| | `COLOR_VAR` | `sig` | select `POINT_VARS` | Colour |
| | `OPACITY_VAR` | `mag` | select `POINT_VARS` | Point opacity |
| Histograms | `time_bins` | `32` | range 1–100 step 1 | Time bins |
| | `HIST1` | `mag` | select `HIST_VARS` | Histogram 1 |
| | `hist1_bins` | `10` | range 1–20 step 1 | Histogram 1 bins |
| | `HIST2` | `depth` | select `HIST_VARS` | Histogram 2 |
| | `hist2_bins` | `10` | range 1–20 step 1 | Histogram 2 bins |
| Heatmap | `HEAT_X` | `time` | select `HEAT_VARS` | Heatmap X |
| | `heat_x_bins` | `30` | range 1–60 step 1 | Heatmap X bins |
| | `HEAT_Y` | `depth` | select `HEAT_VARS` | Heatmap Y |
| | `heat_y_bins` | `10` | range 1–60 step 1 | Heatmap Y bins |
| | `CELL_METRIC` | `mean` | select `mean, max, min, median`, labels Mean, Max, Min, Median | Cell colour |

**Derived params** (no `bind`):

```text
VAR_LABEL     value: {"time": "Time (UTC)", "mag": "Magnitude", ...}   (the table above)
timeRaw       extent(pluck(data('eq'), 'time'))                                   (exists)
timeExtent    [utcOffset('date', timeRaw[0], -1), utcOffset('date', timeRaw[1], 1)]  (exists)
timeSpan      [+timeExtent[0], +timeExtent[1]]
{h}Extent     extent(pluck(data('eq'), {H}))
{h}Span       ({h}Extent[1] - {h}Extent[0]) || 1
{h}TickBase   pow(10, floor(log({h}Span / 6) / LN10))
{h}TickStep   ({h}Span / 6 / {h}TickBase < 1.5 ? 1 : {h}Span / 6 / {h}TickBase < 3.5 ? 2 : {h}Span / 6 / {h}TickBase < 7.5 ? 5 : 10) * {h}TickBase
{h}Ticks      sequence((ceil({h}Extent[0] / {h}TickStep - 1e-9) * {h}TickStep - {h}Extent[0]) / {h}Span, 1 + 1e-9, {h}TickStep / {h}Span)
heat{A}Extent, heat{A}Span, heat{A}TickBase, heat{A}TickStep   as the four above, reading HEAT_{A}
heat{A}Ticks  HEAT_{A} === 'time' ? sequence(0, 1 + 1e-9, 0.2) : <the {h}Ticks expression over heat{A}…>
```

**Transform expressions:**

```text
VISIBLE     the existing transformed_lat calculate and the filter after it, copied unchanged
NORM({h})   isValid(datum[{H}]) ? (datum[{H}] - {h}Extent[0]) / {h}Span : NaN          as {h}_norm
BINS({h})   filter   isValid(datum.{h}_norm)
            min(floor(datum.{h}_norm * {h}_bins), {h}_bins - 1) / {h}_bins               as bin_start
            datum.bin_start + 1 / {h}_bins                                               as bin_end
TIME_BINS   filter   isValid(datum.time)
            (timeSpan[1] - timeSpan[0]) / time_bins                                      as time_step
            timeSpan[0] + min(floor((datum.time - timeSpan[0]) / datum.time_step), time_bins - 1) * datum.time_step   as time_bin_start
            datum.time_bin_start + datum.time_step                                       as time_bin_end
HEAT_CELLS  isValid(datum[HEAT_{A}]) ? (datum[HEAT_{A}] - heat{A}Extent[0]) / heat{A}Span : NaN   as heat_{a}n   (both axes)
            filter   isValid(datum.heat_xn) && isValid(datum.heat_yn)
            min(floor(datum.heat_{a}n * heat_{a}_bins), heat_{a}_bins - 1) / heat_{a}_bins        as heat_{a}0
            datum.heat_{a}0 + 1 / heat_{a}_bins                                                   as heat_{a}1
COLOUR      datum[COLOR_VAR]                                                             as color_value
BRUSHES     four filters, one each: {"param": "BRUSH_TIME"}, "BRUSH_MAP", "BRUSH_HIST1", "BRUSH_HIST2"
```

Missing values become `NaN`, not null, because `null >= 0` is true in JavaScript: a brush touching the left edge would otherwise select them.

**Order inside every coloured layer:** `VISIBLE`, then `NORM(hist1)` and `NORM(hist2)`, then `BRUSHES`, then that view's bins and `COLOUR`, then any `aggregate`, then the metric pick. The brushes must come before an aggregate: the map brush matches rows by `_vgsid_`, which an aggregate discards.

Until Task 4 lands, the brushes are `BRUSH_TIME`, `BRUSH_MAP` and `BRUSH_MAG`, and there are no `NORM` steps: Tasks 2 and 3 keep the three brush filters the file has and place their own steps after them.

**Check sections do not share a view.** Every section of the check script opens a fresh view from the filled spec, sets what it needs, and reads its numbers. A section never inherits a param or a brush another one moved. The brush-survival loop runs on a view of its own.

**Normalised axis** (histograms; the heatmap uses the same shape with its own params):

```json
"scale": {"domain": [0, 1], "nice": false},
"axis": {
  "title": {"expr": "VAR_LABEL[{H}]"},
  "values": {"expr": "{h}Ticks"},
  "labelExpr": "format({h}Extent[0] + datum.value * {h}Span, '.4~g')"
}
```

Heatmap `labelExpr`, per axis:
`HEAT_{A} === 'time' ? utcFormat(heat{A}Extent[0] + datum.value * heat{A}Span, heat{A}Span > 3.2e10 ? '%b %Y' : heat{A}Span < 4.4e8 ? '%b %d %H:%M' : '%b %d') : format(heat{A}Extent[0] + datum.value * heat{A}Span, '.4~g')`

**Legend titles.** Every data-driven colour encoding carries the identical `"legend": {"title": {"signal": "VAR_LABEL[COLOR_VAR]"}}`, so the shared legend keeps one title. It is `signal`, not `expr`: Vega-Lite 5.20.1 hands a legend title's `expr` to Vega untranslated and the title reads "null" (found in Task 3). Axis titles take `expr`. Size and opacity use `SIZE_VAR` and `OPACITY_VAR` the same way.

---

### Task 1: Groundwork — bound params survive a refresh, layers get names

**Files:**
- Modify: `src/earthquake_dashboard/spec.py`
- Modify: `src/earthquake_dashboard/pages/dashboard.py` (import and `signalsToObserve`, callback argument name)
- Modify: `src/earthquake_dashboard/specs/linked_views.vl.json`
- Modify: `tests/test_spec.py`, `docs/check_linked_views.mjs`

**Interfaces:**
- Produces, in `spec.py`: `BOUND_PARAMS: tuple[str, ...]`, computed from the template as the names of params that have a `bind`. It replaces `CAMERA_PARAMS`. `spec_from_rows(rows, controls=None)`, `build_spec(df, controls=None)`, `refresh(data, controls, last_digest)` — the `camera` argument is renamed `controls`.
- Produces, in the template: layer names from the table (the magnitude view uses `mag_brush`, `mag_all`, `mag_filtered` until Task 4). `PROJECTION` defaults to `orthographic`, `zoom` to `150`. `VAR` and `varExtent` are deleted.
- Produces, in `tests/test_spec.py`: `layer(spec, name) -> dict` (the unit with that `name`), `another_value(param)` (below).
- Produces, in the check script's probe: `rowsIn(view, name) -> number` (sum of `datum.__count ?? datum.n` over the items of mark `<name>_marks`), `items(view, name) -> item[]`, `setBrush(view, param, unit, field, lo, hi)` (writes one interval tuple to `<param>_store`), `axisTitles(view) -> string[]`, `legendTitles(view) -> string[]`. In the outer script: `buildSpec(n) -> string` (the `GEN` snippet with the row count as an argument, default 300).

- [ ] **Step 1: Write the failing tests** in `tests/test_spec.py`. Delete `test_the_variable_param_stays_unbound_until_something_reads_it` and `test_every_camera_param_exists_in_the_template`. Rename every `camera=` keyword to `controls=`. In `test_the_camera_carries_over` replace `'orthographic'` with `'mercator'`. Add:

```python
def another_value(param):
    """A legal value for a bound param that is not its default."""
    bind = param['bind']
    if bind['input'] == 'select':
        return next(o for o in bind['options'] if o != param['value'])
    if bind['input'] == 'range':
        return bind['min'] if param['value'] != bind['min'] else bind['max']
    return '#123456'  # a colour input


def test_every_bound_param_survives_a_refresh():
    bound = [p for p in load_template()['params'] if 'bind' in p]
    assert set(BOUND_PARAMS) == {p['name'] for p in bound}
    controls = {p['name']: another_value(p) for p in bound}
    built = {p['name']: p for p in build_spec(make_frame(), controls=controls)['params']}
    for name, value in controls.items():
        assert built[name]['value'] == value, name


def test_the_unused_variable_param_is_gone():
    text = json.dumps(load_template())
    assert '"VAR"' not in text and 'varExtent' not in text


def test_the_chart_opens_on_the_orthographic_globe():
    params = {p['name']: p for p in load_template()['params']}
    assert params['PROJECTION']['value'] == 'orthographic'
    assert params['zoom']['value'] == 150


def test_every_quake_layer_has_its_own_name():
    quake = [u for u in units(load_template()) if u.get('data') == {'name': 'eq'}]
    names = [u.get('name') for u in quake]
    assert all(names) and len(set(names)) == len(names), names
```

- [ ] **Step 2: Run** `pixi run pytest tests/test_spec.py -v`. Expected: collection fails with `ImportError: cannot import name 'BOUND_PARAMS'`.

- [ ] **Step 3: Implement.** In `spec.py`, define `BOUND_PARAMS` from `load_template()` and rename `camera` to `controls` throughout, docstrings included. In `dashboard.py`, follow the rename. In the template, change the two defaults, delete `VAR` and `varExtent`, and add the `name` to each quake layer.

- [ ] **Step 4: Rework the check script.** Replace the rect-by-type lookup with the named helpers. Keep its three assertions and change how they are made:
  - Camera: compare each step with the *previous* state, not the first, using `rotate0 = 60`, `zoom = 400`, `PROJECTION = 'mercator'`. Then reset to `equirectangular` with `rotate0 = 0`.
  - Map brush: every `*_filtered` layer's `rowsIn` falls and stays above 0; every `*_all` layer's `rowsIn` is unchanged. Derive the two lists from the layer names in the compiled spec, so later tasks need not edit the count.
  - New: with `BRUSH_MAP_store` and `BRUSH_TIME_store` both set, move every bound param in the spec to another legal value in turn (a second option, or `min`/`max`, or `#123456`). After each, both stores hold what they held. Fail naming the param that changed one. This catches only a param that rewrites a store. It cannot see a brush that shifts because its axis rescaled: the brush's own signals are out of reach headlessly. That half of the anti-goal rests on each brush layer's fixed axis domain, which the tests pin, and on the browser check in Task 8.

- [ ] **Step 5: Run** both commands. Expected: lint clean, all tests pass; the check prints `OK` with three filtered layers and the brush-survival line.

- [ ] **Step 6: Commit** — `refactor: carry every bound chart param across a refresh`.

### Task 2: Time bins

**Files:** Modify `linked_views.vl.json`, `tests/test_spec.py`, `docs/check_linked_views.mjs`.

**Interfaces:**
- Consumes: `layer`, `rowsIn`, `items`, `buildSpec` from Task 1.
- Produces: params `time_bins`, `timeSpan`; fields `time_bin_start`, `time_bin_end` in `time_all` and `time_filtered`.

- [ ] **Step 1: Write the failing test.**

```python
def test_time_bars_are_equal_slices_set_by_a_slider():
    spec = load_template()
    params = {p['name']: p for p in spec['params']}
    assert params['time_bins']['value'] == 32
    assert params['time_bins']['bind'] == {
        'input': 'range', 'name': 'Time bins', 'min': 1, 'max': 100, 'step': 1}
    for name in ('time_all', 'time_filtered'):
        enc = layer(spec, name)['encoding']
        assert enc['x']['field'] == 'time_bin_start' and enc['x']['bin'] == {'binned': True}
        assert enc['x']['scale'] == {'type': 'utc', 'domain': {'expr': 'timeExtent'}}
        assert enc['x2'] == {'field': 'time_bin_end'}
        assert 'timeUnit' not in enc['x']
    brush = layer(spec, 'time_brush')['encoding']['x']
    assert brush['field'] == 'time'
    # No control moves this domain, so no control can shift or clear the brush.
    assert brush['scale'] == {'type': 'utc', 'domain': {'expr': 'timeExtent'}}


def test_time_bins_never_parse_a_date():
    """Rows carry epoch milliseconds; time() and timeOffset() read local time."""
    text = json.dumps(load_template())
    assert 'time(datum' not in text and 'timeOffset(' not in text
```

- [ ] **Step 2: Run it.** Expected: `KeyError: 'time_bins'`.

- [ ] **Step 3: Implement.** Add the two params. In `time_all` use `TIME_BINS`; in `time_filtered` put `TIME_BINS` after the brush filters (the shared order). Both encode `x` as in the test, type `temporal`, with `x2`.

- [ ] **Step 4: Extend the check.** In `GEN`, blank two times (`df.loc[[7, 99], 'time'] = pd.NaT`). Assert under `equirectangular`:
  - `rowsIn('time_all')` is the row count minus 2, and every `time_all` bar has `x >= 0` (Review Focus 3).
  - `time_all` has at most 32 bars; at `time_bins = 8`, at most 8 and fewer than before; at `time_bins = 1`, exactly 1 (Review Focus 5). Row totals do not change.

- [ ] **Step 5: Run** both commands. Expected: pass and `OK`.

- [ ] **Step 6: Commit** — `feat: a slider for the number of time bins`.

### Task 3: Point encodings

**Files:** Modify `linked_views.vl.json`, `tests/test_spec.py`, `docs/check_linked_views.mjs`.

**Interfaces:**
- Produces: params `VAR_LABEL`, `SIZE_VAR`, `SIZE_EXP`, `COLOR_VAR`, `OPACITY_VAR`; fields `size_value`, `opacity_value`, `color_value`; top-level `resolve`.

- [ ] **Step 1: Write the failing tests.** Change `test_every_significance_colour_uses_trimmed_magma` to also assert each definition's `field` is `color_value` and its `legend` is `{'title': {'signal': 'VAR_LABEL[COLOR_VAR]'}}`; rename it `test_every_data_colour_uses_trimmed_magma_on_the_picked_variable`. The count stays 4. Add:

```python
POINT_VARS = ['mag', 'depth', 'sig']


def test_pickers_choose_what_drives_each_point():
    spec = load_template()
    params = {p['name']: p for p in spec['params']}
    for name, default in (('SIZE_VAR', 'mag'), ('COLOR_VAR', 'sig'), ('OPACITY_VAR', 'mag')):
        assert params[name]['value'] == default
        assert params[name]['bind']['options'] == POINT_VARS
    enc = layer(spec, 'map_points')['encoding']
    assert enc['size']['field'] == 'size_value'
    assert enc['size']['scale'] == {'type': 'pow', 'exponent': {'expr': 'SIZE_EXP'}}
    assert enc['opacity']['field'] == 'opacity_value'
    assert enc['opacity']['scale'] == {'range': [0.3, 1]}
    assert enc['color']['condition']['field'] == 'color_value'


def test_the_map_and_the_heatmap_keep_separate_opacity_scales():
    assert load_template()['resolve'] == {'scale': {'opacity': 'independent'}}


def test_the_point_keeps_its_link_and_tooltip():
    enc = layer(load_template(), 'map_points')['encoding']
    assert enc['href'] == {'field': 'url', 'type': 'nominal'}
    assert [t['title'] for t in enc['tooltip']][:2] == ['Location', 'Time (UTC)']
```

- [ ] **Step 2: Run them.** Expected: `KeyError: 'SIZE_VAR'`.

- [ ] **Step 3: Implement.** Add the params with labels from the tables. `map_points` calculates the three fields; its size, opacity and colour read them, with legend titles from `VAR_LABEL`. `time_filtered`, `mag_filtered` and `heat_filtered` add `COLOUR` and colour by `color_value` (the heatmap keeps `"aggregate": "mean"` until Task 5). Add the top-level `resolve` in this commit.

- [ ] **Step 4: Extend the check.** Read size, fill and opacity from the first five `map_points` items. Assert: `SIZE_VAR = 'depth'` changes sizes; `SIZE_EXP = 3` changes them again; `COLOR_VAR = 'mag'` changes fills and the legend titles then include `Magnitude`; `OPACITY_VAR = 'depth'` changes opacities; no point's opacity is below 0.3.

- [ ] **Step 5: Run** both commands. Expected: pass and `OK`.

- [ ] **Step 6: Commit** — `feat: pick what drives point size, colour and opacity`.

### Task 4: Selectable histograms

**Files:** Modify `linked_views.vl.json`, `tests/test_spec.py`, `docs/check_linked_views.mjs`.

**Interfaces:**
- Consumes: `COLOUR`, `VAR_LABEL` from Task 3.
- Produces: params `HIST1`, `hist1_bins`, `HIST2`, `hist2_bins` and their derived params; brushes `BRUSH_HIST1`, `BRUSH_HIST2` on fields `hist1_norm`, `hist2_norm`; layers `hist1_*`, `hist2_*`. Removes `mag_bins`, `magExtent`, `BRUSH_MAG` and the `mag_*` layers.

- [ ] **Step 1: Write the failing tests.** In the colour test the count becomes 5. Add:

```python
HIST_VARS = ['mag', 'depth', 'sig', 'lat', 'lon']
BRUSHES = ['BRUSH_TIME', 'BRUSH_MAP', 'BRUSH_HIST1', 'BRUSH_HIST2']
VISIBLE = 'datum.transformed_lat >= (PROJECTION'


def position(transforms, predicate):
    return next(i for i, t in enumerate(transforms) if predicate(t))


def test_two_histograms_each_pick_a_variable_and_a_bin_count():
    spec = load_template()
    params = {p['name']: p for p in spec['params']}
    for n, default in ((1, 'mag'), (2, 'depth')):
        assert params[f'HIST{n}']['value'] == default
        assert params[f'HIST{n}']['bind']['options'] == HIST_VARS
        assert params[f'hist{n}_bins']['value'] == 10
        brush = layer(spec, f'hist{n}_brush')['params'][0]
        assert brush == {'name': f'BRUSH_HIST{n}', 'select': {
            'type': 'interval', 'encodings': ['x'], 'fields': [f'hist{n}_norm']}}
        # A fixed domain: switching the variable or the bins cannot move the brush.
        assert layer(spec, f'hist{n}_brush')['encoding']['x']['scale'] == {
            'domain': [0, 1], 'nice': False}
        assert layer(spec, f'hist{n}_all')['encoding']['color'] == {'value': 'grey'}
        coloured = layer(spec, f'hist{n}_filtered')['encoding']
        assert coloured['color']['field'] == 'color_value'
        assert coloured['x']['scale'] == {'domain': [0, 1], 'nice': False}


def test_the_magnitude_only_histogram_is_gone():
    text = json.dumps(load_template())
    for gone in ('mag_bins', 'magExtent', 'BRUSH_MAG'):
        assert gone not in text


def test_every_coloured_layer_filters_by_visibility_then_all_four_brushes():
    spec = load_template()
    for name in ('time_filtered', 'hist1_filtered', 'hist2_filtered', 'heat_filtered'):
        ts = layer(spec, name)['transform']
        visible = position(ts, lambda t: str(t.get('filter', '')).startswith(VISIBLE))
        norms = [position(ts, lambda t, f=f: t.get('as') == f) for f in ('hist1_norm', 'hist2_norm')]
        brushes = [position(ts, lambda t, b=b: t.get('filter') == {'param': b}) for b in BRUSHES]
        assert visible < min(norms) and max(norms) < min(brushes), name
        aggregates = [i for i, t in enumerate(ts) if 'aggregate' in t]
        assert all(i > max(brushes) for i in aggregates), name


def test_a_point_is_coloured_only_inside_all_four_brushes():
    test = layer(load_template(), 'map_points')['encoding']['color']['condition']['test']
    assert sorted(p['param'] for p in test['and']) == sorted(BRUSHES)
```

- [ ] **Step 2: Run them.** Expected: `KeyError: 'HIST1'`.

- [ ] **Step 3: Implement.** Replace the Mag View with two views built from the shared definitions: brush layer (`NORM`, opacity 0), grey layer (`NORM`, `BINS`), coloured layer (shared order, then `BINS`, `COLOUR`). All three layers of a view carry the same normalised axis. `map_points` and every coloured layer compute both `NORM` fields; replace every `BRUSH_MAG` reference in the same commit.

- [ ] **Step 4: Extend the check.** In `GEN`, blank every 50th depth and every 60th magnitude. Assert under `equirectangular`:
  - `rowsIn('hist1_all')` is the rows minus the blank magnitudes; `rowsIn('hist2_all')` the rows minus the blank depths; `rowsIn('time_all')` is unchanged by either (Review Focus 1).
  - `hist1_bins = 5` leaves at most 5 bars; `= 1` leaves one whose width is the plot width (Review Focus 5).
  - `HIST1 = 'depth'` changes the axis title from `Magnitude` to `Depth (km)` and the tick labels.
  - `setBrush(view, 'BRUSH_HIST1', 'hist1_brush', 'hist1_norm', 0, 0.5)` lowers `rowsIn` of `time_filtered`, `hist2_filtered` and `heat_filtered`, none to 0.
  - A brush over the whole axis, `setBrush(view, 'BRUSH_HIST2', 'hist2_brush', 'hist2_norm', 0, 1)`, leaves `rowsIn('hist1_filtered')` equal to the rows with both a magnitude and a depth: a blank value is never inside a brush, even one that starts at 0 (Review Focus 1).
  - The brush-survival loop from Task 1 now sets and compares all four brush stores. Its limit is the same: it shows no param rewrites a store, not that a drawn brush stays put.
  - Four layers now filter under the map brush.
  - A second view over one row (`spec.datasets.eq = [oneRow]`): no runtime error, `hist1_all` has one bar with finite `x` and `width`, every tick label is a finite number (Review Focus 2).

- [ ] **Step 5: Run** both commands. Expected: pass and `OK`.

- [ ] **Step 6: Commit** — `feat: two histograms over any variable, each with its own bins and brush`.

### Task 5: Heatmap axes and cell metric

**Files:** Modify `linked_views.vl.json`, `tests/test_spec.py`, `docs/check_linked_views.mjs`.

**Interfaces:**
- Consumes: `color_value`, the shared order, `VAR_LABEL`.
- Produces: params `HEAT_X`, `heat_x_bins`, `HEAT_Y`, `heat_y_bins`, `CELL_METRIC` and derived params; fields `heat_x0`, `heat_x1`, `heat_y0`, `heat_y1`, `n`, `cell_value`.

- [ ] **Step 1: Write the failing tests.** In the colour test, the heatmap's field becomes `cell_value`. Add:

```python
HEAT_VARS = ['time', *HIST_VARS]
CELL = ['heat_x0', 'heat_x1', 'heat_y0', 'heat_y1']


def aggregate_of(unit):
    return next(t for t in unit['transform'] if 'aggregate' in t)


def test_the_heatmap_picks_both_axes_and_their_bins():
    spec = load_template()
    params = {p['name']: p for p in spec['params']}
    assert (params['HEAT_X']['value'], params['HEAT_Y']['value']) == ('time', 'depth')
    assert params['HEAT_X']['bind']['options'] == params['HEAT_Y']['bind']['options'] == HEAT_VARS
    assert (params['heat_x_bins']['value'], params['heat_y_bins']['value']) == (30, 10)
    for name in ('heat_all', 'heat_filtered'):
        unit = layer(spec, name)
        enc = unit['encoding']
        assert [enc[c]['field'] for c in ('x', 'x2', 'y', 'y2')] == CELL
        assert enc['x']['scale'] == enc['y']['scale'] == {'domain': [0, 1], 'nice': False}
        assert aggregate_of(unit)['groupby'] == CELL
    text = json.dumps(spec)
    assert 'timeUnit' not in text and 'maxbins' not in text


def test_heatmap_opacity_is_the_count_in_each_cell():
    spec = load_template()
    for name in ('heat_all', 'heat_filtered'):
        unit = layer(spec, name)
        assert {'op': 'count', 'as': 'n'} in aggregate_of(unit)['aggregate']
        assert unit['encoding']['opacity']['field'] == 'n'


def test_the_cell_colour_is_the_picked_statistic_of_the_colour_variable():
    spec = load_template()
    metric = next(p for p in spec['params'] if p['name'] == 'CELL_METRIC')
    assert metric['value'] == 'mean'
    assert metric['bind']['options'] == ['mean', 'max', 'min', 'median']
    unit = layer(spec, 'heat_filtered')
    ops = {a['op']: a for a in aggregate_of(unit)['aggregate'] if a['op'] != 'count'}
    assert set(ops) == set(metric['bind']['options'])
    assert all(a['field'] == 'color_value' and a['as'] == op for op, a in ops.items())
    assert unit['transform'][-1] == {'calculate': 'datum[CELL_METRIC]', 'as': 'cell_value'}
    assert unit['encoding']['color']['field'] == 'cell_value'
```

- [ ] **Step 2: Run them.** Expected: `KeyError: 'HEAT_X'`.

- [ ] **Step 3: Implement.** `heat_all`: `HEAT_CELLS`, then an aggregate of `count as n` grouped by the cell. `heat_filtered`: the shared order, then `HEAT_CELLS`, `COLOUR`, the aggregate (count plus the four statistics), then the metric pick. Both encode the cell on the normalised axes with the heatmap `labelExpr`, opacity `n`. Set the heatmap's `height` to 689, the prototype's value for a 400-high map over three 50-high histograms.

- [ ] **Step 4: Extend the check.** Assert under `equirectangular`:
  - For all 36 pairings of `HEAT_X` and `HEAT_Y`: `heat_all` has at least one cell, every cell has finite `x`, `y`, `width`, `height`, and `rowsIn('heat_all')` equals the rows with neither variable blank. This covers the same variable on both axes (Review Focus 1 and 4).
  - With X on `time` the X tick labels are not numbers; with X on `mag` they are.
  - `heat_x_bins = 5, heat_y_bins = 4` leaves at most 20 cells; `1, 1` leaves exactly one (Review Focus 5).
  - `CELL_METRIC = 'max'` changes `cell_value`, and each cell's `max >= mean`.
  - The map brush and a `BRUSH_HIST1` brush each lower `rowsIn('heat_filtered')` without emptying it.
  - The one-row view from Task 4 draws one cell with a finite `cell_value` (Review Focus 2).

- [ ] **Step 5: Run** both commands. Expected: pass and `OK`.

- [ ] **Step 6: Commit** — `feat: pick the heatmap's axes, bins and cell statistic`.

### Task 6: Colours

**Files:** Modify `linked_views.vl.json`, `tests/test_spec.py`, `docs/check_linked_views.mjs`, `src/earthquake_dashboard/assets/styles.css`.

**Interfaces:**
- Produces: params `CANVAS`, `LAND`, `BORDER`.

- [ ] **Step 1: Write the failing test.**

```python
def test_colour_inputs_set_the_canvas_the_land_and_the_borders():
    spec = load_template()
    params = {p['name']: p for p in spec['params']}
    for name, default, label in (('CANVAS', '#0e0435', 'Canvas'), ('LAND', '#d3d3d3', 'Land'),
                                 ('BORDER', '#808080', 'Borders')):
        assert params[name]['value'] == default
        assert params[name]['bind'] == {'input': 'color', 'name': label}
    assert spec['background'] == {'expr': 'CANVAS'}
    assert 'background' not in spec['config']
    land = next(u for u in units(spec) if u.get('description') == 'Geoshape')['mark']
    assert land['fill'] == {'expr': 'LAND'} and land['stroke'] == {'expr': 'BORDER'}
```

- [ ] **Step 2: Run it.** Expected: `KeyError: 'CANVAS'`.

- [ ] **Step 3: Implement** the three params, the top-level `background`, and the two mark properties; delete `config.background`. In `styles.css`, give `.chart-controls input[type='color']` the full cell width and the panel's field border, beside the existing `select` rule.

- [ ] **Step 4: Extend the check.** `LAND = '#ff0000'` changes the fill of the country shapes; `CANVAS = '#000000'` changes `view.background()`.

- [ ] **Step 5: Run** both commands. Expected: pass and `OK`.

- [ ] **Step 6: Commit** — `feat: colour inputs for the canvas, land and borders`.

### Task 7: The panel and the docs

**Files:**
- Modify: `src/earthquake_dashboard/assets/styles.css`, `src/earthquake_dashboard/pages/dashboard.py` (help text and the comment above `dvc.Vega`), `src/earthquake_dashboard/pages/index.py` (`GROUPS`), `README.md`, `src/earthquake_dashboard/spec.py` (module docstring).
- Test: any test under `tests/` that reads the text changed here (find them with `/usr/bin/grep -rn "Quick start\|GROUPS\|widget-help" tests/`).

- [ ] **Step 1: Group the panel.** vega-embed gives each input a `name` attribute equal to its param. For the first control of each group — `PROJECTION` (Map), `CANVAS` (Colours), `SIZE_VAR` (Points), `time_bins` (Histograms), `HEAT_X` (Heatmap) — add a rule of the form `.chart-controls .vega-bind:has([name='CANVAS'])` that starts a new grid row (`grid-column-start: 1`) and prints the group's name through `::before`, styled like `.vega-bind-name`.

- [ ] **Step 2: Rewrite the copy.** Use elements-of-style:writing-clearly-and-concisely.
  - `dashboard.py` help: brushes work on the map and all three histograms; every control redraws as it moves; new rows reset the brushes and keep every control.
  - `index.py` `GROUPS`: the map controls, the point pickers, three histograms (time plus two you choose), the heatmap pickers and cell statistic, the colours. Remove "per UTC day" and "Day by depth".
  - `README.md`: the feature list (lines 11–31), the Linked views paragraph (82–83), and the file table's check-script row. Delete the known limitation "The time views bin by UTC day". Leave the figures and their alt text for Task 8.

- [ ] **Step 3: Run** `pixi run check`. Expected: lint clean, all tests pass. Fix any test that pinned the old copy.

- [ ] **Step 4: Commit** — `docs: describe the chart's own controls`.

### Task 8: Tick cost, review, and the browser check

**Files:** Modify `docs/check_linked_views.mjs`; later `README.md` and `docs/figures/`.

- [ ] **Step 1: Report tick cost.** After the assertions, build specs of 2,000 and 20,000 rows with `buildSpec(n)`. For each, time one `rotate0` step and one `hist1_bins` step (median of 10, `runAsync` included) and print a line per size. Print only; no assertion. Before this work, by the same method without the basemap: 27 ms and 13 ms at 2,000 rows, 180 ms and 109 ms at 20,000.

- [ ] **Step 2: Run** `pixi run check` and `node docs/check_linked_views.mjs`. Expected: both pass; the timings print. Commit — `test: report the chart's tick cost at 2,000 and 20,000 rows`.

- [ ] **Step 3: Request a code review** of the branch against the design, with superpowers:requesting-code-review. Act on it with superpowers:receiving-code-review.

- [ ] **Step 4: Jonathan drives the browser.** Headless Chrome cannot reach localhost on the ThinkPad. The executing session first restarts the app, which runs with debug off and does not reload: stop whatever holds port 8050 (in the session that wrote this plan, background task `bh43lsuxo`), then start `PORT=8050 pixi run app` in the background. Jonathan opens http://127.0.0.1:8050/dashboard, fetches the default query, and confirms:
  - each control redraws as it moves, with no flash of a rebuilt chart;
  - a brush on the map and on each histogram filters the other views, and moving any control leaves it in place;
  - a histogram's brush keeps its fraction when its variable changes;
  - filtering the table keeps every control's value;
  - the panel's groups read well, and the heatmap lines up with the left column.

- [ ] **Step 5: Recapture the figures** once the look is settled: Jonathan runs `node docs/make_figures.mjs` with the app up, then the README's alt text is updated to match and committed — `docs: recapture the dashboard figures`.

- [ ] **Step 6: Finish the branch** with superpowers:finishing-a-development-branch. How the work reaches `main` is Jonathan's call.

## Not in this plan

- Thinning the invisible brush layers. The design made it optional; it belongs with the later tuning for the 20,000-row cap.
- Any change to the marimo app, the query form or the table.
