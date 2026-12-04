# Histogram log axes, end labels and new defaults: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each histogram gets its own Log X (log-spaced bins) and Log counts; the heatmap's
axes and the new log-x axes always label their range's end; the chart opens on Jonathan's
new defaults.

**Architecture:** All in the Vega-Lite template (`specs/linked_views.vl.json`), with the bin
rule in `spec.py` and placement in `assets/styles.css`. A histogram keeps binning a 0-1 field
(`histN_norm`), which with Log X on is the logged value rescaled to 0-1, so its brush is
untouched.

**Tech Stack:** Vega-Lite 5.20.1 / Vega 5.30.0 (dash-vega-components 0.11), Dash 4, pytest,
headless Chrome checks in `docs/`.

**Spec:** `docs/superpowers/specs/2026-11-30-histogram-log-axes-design.md`

## Global Constraints

- The log transform is the heatmap's: `(v < 0 ? -1 : 1) * log(1 + abs(v))`; its inverse
  `(t < 0 ? -1 : 1) * (exp(abs(t)) - 1)`. Time ignores it.
- With Log X off, `histN_norm` is exactly today's `(v - extent[0]) / span`.
- `HISTOGRAMS` stays a 3-tuple (`export.py` unpacks it); the log params sit beside it.
- `export.py` is not changed.
- Defaults: the design's table, verbatim.

## Review Focus

- Toggling Log X keeps the total count and keeps every bar the same width.
- A brush drawn before a toggle still selects the interval its labels show after it.
- An end label never collides with a round tick's label, at the dashboard's heatmap size
  and at the saved page's (twice as tall).
- Time with Log X checked draws as without it.
- A brushed-out point is classified by the larger of its fill and outline opacity (filled
  by Significant, a kept point's outline is 0).

---

### Task 1: The new defaults and Spin E-W's range

**Files:** template DEFAULTS and the `rotate0_deg` bind; `tests/test_spec.py`;
`docs/check_brush.mjs` (classification); `docs/check_export.mjs` (a -90 spin becomes 270);
README where it names an opening value.

- [ ] Tests: DEFAULTS equal the table; `rotate0_deg` binds 0 to 360; run, fail.
- [ ] Change the template; run `pixi run check`; pass.
- [ ] Browser: check_brush, check_layout (background), check_bins, check_export; screenshots
      of the dashboard at 1440 and 1920 and of a saved page; measure whether the flat world
      fits at zoom 0.6, and the saved page's east-west span. Commit.

### Task 2: Log counts for each histogram

**Files:** template (`HISTN_COUNTS_LOG`, bound in `#histN_controls`, opening true; each
histogram's two count scales and axes read their own); tests; `docs/check_linked_views.mjs`
(sets them by name); README.

- [ ] Tests first; implement; `pixi run check`; check_linked_views. Commit.

### Task 3: Log X for each histogram

**Files:** template (`HISTN_X_LOG`; `histNLog`, `histNLo`, `histNReach`, round-tick params as
the heatmap's; `histN_norm`; ticks and labels; x scale `clamp`); `spec.py` (rule on logged
values); tests; `docs/check_linked_views.mjs` (behaviour); README.

- [ ] Tests: `histN_norm` unchanged with Log X off; the rule on logged values; the params'
      shapes.
- [ ] check_linked_views, behaviour: same total with Log X on and off; bars equal width with
      geometric edges; time ignores the box; a brush selects the labelled interval after a
      toggle; the last label is the range's end.
- [ ] Implement; checks pass. Commit.

### Task 4: End labels on the heatmap's axes

**Files:** template (each heat axis: values one step past each end, the clamped tick there
labelled with the end, round ticks within a pixel gap of an end unlabelled); tests;
check_linked_views (the last label equals the end); check_export (no label hidden or
overlapped at the saved page's size).

- [ ] Tests; implement; checks. Commit.

### Task 5: Controls layout, docs, and the whole check suite

- [ ] Place the five new boxes (`assets/styles.css`); check_layout; README; design notes.
- [ ] Full suite: pytest, check_brush, check_bins, check_layout, check_linked_views,
      check_export. Commit.

### Task 6: Review

- [ ] A workflow review of the branch since the draw-order commit, then the fixes it finds.
