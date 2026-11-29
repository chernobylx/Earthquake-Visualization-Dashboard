# Query composer filters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Both query panels send eleven more of the USGS API's parameters, and let the order and the limit be set, each off until set.

**Architecture:** `data_loader.py` gains the new `RequestParams` fields and their checks,
`composer_filters()` (controls' values to request keywords, off states left out),
`describe_count()` (the Preview Count sentence) and a limit-aware `DataLoader.query()`.
The dashboard and the notebook each build their own controls and call those.

**Tech Stack:** Python 3.13, Dash 4.4.1, marimo 0.24, pytest, headless Chrome via
`docs/cdp.mjs`.

**Spec:** `docs/superpowers/specs/2026-11-29-query-composer-filters-design.md`

## Global Constraints

- Off means not sent: with every new control off, the request equals today's request.
- Allowed values, verbatim from the API: alert levels `green`, `yellow`, `orange`, `red`;
  review statuses `automatic`, `reviewed`; orders `time`, `time-asc`, `magnitude`,
  `magnitude-asc`; `limit` 1 to 20000; CDI 0 to 12; circle latitude -90 to 90, longitude
  -180 to 180, radius at most 20001.6 km. This app's own, stricter: `minfelt` at least 1
  (the API takes 0), the radius above 0 (the API takes 0), and `mincdi` no more than
  `maxcdi`.
- Lists offered: event types `earthquake`, `quarry blast`, `explosion`, `ice quake`,
  `mining explosion`, `other event`, `landslide`; networks `us ak ci nc hv uw nn uu mb nm
  se pr ok tx av pt at`; products `shakemap dyfi losspager moment-tensor focal-mechanism
  finite-fault oaf ground-failure`.
- No new module: the Plotly Cloud bundle flattens the package, so the new names live in
  `data_loader.py`.
- Live-API tests carry `needs_usgs`.

## Review Focus

- A partly filled circle: refused with a reason, never sent as the whole world.
- A full-range DYFI slider: sends nothing (it would cut 494 quakes to 64).
- A limit with more matches than the limit: Fetch takes the first N; Preview Count says so.
- No limit and over 20,000: Fetch refuses with the reason, and the table keeps its rows.
- A dropdown cleared back to empty: off, as Any.

---

### Task 1: The new parameters and their checks

**Files:** Modify `src/earthquake_dashboard/data_loader.py`; Test `tests/test_query_filters.py`

**Interfaces:** Produces `RequestParams` fields `minalertlevel`, `minfelt`, `mincdi`,
`maxcdi`, `eventtype`, `reviewstatus`, `catalog`, `producttype` (all `None` by default),
`limit: Optional[int] = None`; constants `ALERT_LEVELS`, `REVIEW_STATUSES`, `ORDERS`
(value to "newest first" etc.), `CDI_RANGE = (0, 12)`, `LIMIT_CAP = 20000`, `EVENT_TYPES`,
`CATALOGS`, `PRODUCT_TYPES` (value to label).

- [ ] Write tests: each rule above raises `InvalidParamError` with the parameter's name;
      a default `RequestParams()` sends no new key (`None`); a circle needs all of
      latitude, longitude and one radius, and both radii at once is refused.
- [ ] Run `pixi run python -m pytest tests/test_query_filters.py -q`; expect failures.
- [ ] Add the fields, constants and checks to `RequestParams.validate()`.
- [ ] Run the same; expect pass. Commit.

### Task 2: From controls to request, and the count's sentence

**Files:** Modify `data_loader.py`; Test `tests/test_query_filters.py`

**Interfaces:** Produces `composer_filters(near=(None, None, None), alert=None,
felt=None, cdi=None, eventtype=None, reviewstatus=None, catalog=None, producttype=None,
orderby=None, limit=None) -> dict` and `describe_count(n: int, params: RequestParams)
-> str`.

- [ ] Tests: every control off gives `{}`; blank is `None`, `''` or whitespace; felt 0
      is off; CDI `(0, 12)` is off and `(2, 12)` sends both ends; a full circle sends
      three floats; a partial circle raises "Near a point needs a latitude, a longitude
      and a radius"; numbers arrive as int or float. `describe_count`: under the cap,
      over the cap with no limit (mentions narrowing and a limit), over a limit ("Fetch
      takes the 500 largest").
- [ ] Run; fail. Implement. Run; pass. Commit.

### Task 3: A limit the fetch honours

**Files:** Modify `data_loader.py`; Test `tests/test_query_filters.py` (offline, with the
`FakeUSGS` pattern from `tests/test_data_loader.py`)

**Interfaces:** `DataLoader.query()` sends `limit` as set, or `LIMIT_CAP` when it is not;
with no limit it counts first and raises `InvalidParamError` over the cap; with a limit it
asks no count. `count()` still drops `limit`.

- [ ] Tests: no limit, 21,000 matching: raises `InvalidParamError` naming 21,000, and no
      query is sent; limit 500: no count is asked, the query carries `limit=500` and the
      order; no limit, 6 matching: the query carries `limit=20000`.
- [ ] Run; fail. Implement. Run the whole loader suite; pass. Commit.

### Task 4: The dashboard's controls

**Files:** Modify `src/earthquake_dashboard/pages/dashboard.py`,
`src/earthquake_dashboard/assets/styles.css`, `tests/test_default_window.py`; Test
`tests/test_query_panel.py`

**Interfaces:** Consumes Tasks 1 to 3. Produces tiles `near_point`, `felt_alerts`,
`event_kind`, `results` after `longitude_range`, with fields `near_latitude`,
`near_longitude`, `near_radius`, `alert_dropdown`, `felt_input`, `cdi_range_slider`,
`eventtype_dropdown`, `review_dropdown`, `catalog_dropdown`, `product_dropdown`,
`order_dropdown`, `limit_input`; `QUERY_STATES` (the `State`s both callbacks read) and
`query_params(*values) -> RequestParams`.

- [ ] Tests: the panel holds twelve tiles in order; each field exists with its
      options (values from the constants, `Any` as `None`); both callbacks read
      `QUERY_STATES`; `query_params` with today's defaults equals today's request; an
      invalid query shows "Can't query: ..." under Matching Events and Fetch leaves the
      table (`no_update`); the count message comes from `describe_count`. Update the
      eight-tile test and the stale comments.
- [ ] Run; fail. Implement tiles, CSS (`.field-grid`: as built, each label over its field),
      callbacks. Run `pixi run check`; pass. Commit.

### Task 5: The notebook's controls

**Files:** Modify `apps/marimo_app.py`, `apps/layouts/marimo_app.grid.json` (then
`pixi run layout`)

- [ ] Add the same controls to the query cell, `current_params()` through
      `composer_filters`, the count through `describe_count`, and the fetch's refusal shown
      with `mo.stop`. Grow the query panel's grid cell and move the cells under it.
- [ ] Run the notebook (`pixi run` its marimo task) in headless Chrome; Preview count
      with a circle matches the API's own count. Commit.

### Task 6: Words

**Files:** `src/earthquake_dashboard/pages/index.py`, `README.md`

- [ ] Step 01 and the README's query step name the new filters and the limit. Commit.

### Task 7: Live checks

- [ ] `needs_usgs` tests: a circle query's quakes all lie within the radius; `minfelt=10`
      returns only quakes with 10 or more reports; `eventtype='quarry blast'` returns only
      quarry blasts.
- [ ] In the running app: set Near a point, Felt reports and a limit, press Preview Count
      and Fetch Data, compare with the API's own count, screenshot at 1440 and 1920.
- [ ] `docs/check_layout.mjs` in the background (about 10 minutes).
