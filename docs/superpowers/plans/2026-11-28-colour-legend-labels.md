# Colour Legend Labels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every colour legend with a range shows at least three labels, so a reader can see how a contrast bends the scale.

**Architecture:** Each colour legend is given its own list of label values (`legend.values` as an expression) and does its own thinning (`labelOverlap: false`), worked out in top-level params: d3's round numbers, thinned from the bottom of the bar up; where fewer than three survive, the bar's middle and top are added and always shown.

**Tech Stack:** Vega-Lite 5.20.1 / Vega 5.30 expressions in `src/earthquake_dashboard/specs/linked_views.vl.json`; pytest string mirrors in `tests/test_spec.py`; the headless check `docs/check_linked_views.mjs`.

**Spec:** design note item 38 in `docs/superpowers/specs/2026-11-24-chart-controls-in-the-spec-design.md` (approved in chat on 2026-11-28 as "Round numbers, topped up", then "Build it").

## Global Constraints

- Candidates are exactly the labels Vega makes today: d3-array `ticks(lo, hi, 4)` by the existing `colourTick*` / `heatColourTick*` params, or `[lo, hi]` when that gives fewer than three, or `[lo]` for a range of one value, or none when the range is not finite.
- Thinning, from the bottom up: a label shows if its box clears the box of the last label shown below it by `LEGEND_GAP` (1 px). Boxes in Vega's arithmetic: `y = (1 - perc) * LEGEND_BAR`; `LEGEND_LABEL` tall; stood on its tick at `perc <= 0`, hung from it at `perc >= 1`, centred otherwise.
- Top-up when fewer than three candidates show and the scale is not flat: the middle (the value at half the bar, rounded to the fewest significant figures, 1 to 4, of the printed value that keep it inside the range and within `LEGEND_MID_SLACK` = 0.1 of the bar's middle; for the heatmap's time, to the nearest UTC day under the same test; otherwise exact) and the top (the range's highest value). Both always show; a candidate shows only if it also clears the next of them above it.
- Extra labels print with `LEGEND_FORMAT` = `,.5~r` (time: `utcFormat(.., '%b %d')`); round numbers print as today.
- A ticked box: no labels. No range: no labels. A range of one value: one label.
- The place worked out for every label must equal Vega's `datum.perc` to the bit.

## Review Focus

- A setting with a range that still shows two labels: the check must fail it, and the user is told (going further is beyond what was approved).
- Equal values collapse into one Vega label with the later index: the middle or top equal to a round number, and the two-ends case's top.
- Printed extras of raw data (13 to 16 decimals on lat, lon, depth) must stay inside `labelLimit` and the room the layout sets aside.
- The shift: round and print `value + shift`, not the shifted value.
- Settings that already show three must change only as simulated: 5 of 441 on the default query's rows.

---

### Task 1: The label params, the legends' values and labels

**Files:**
- Modify: `src/earthquake_dashboard/specs/linked_views.vl.json` (config constants; the params from `colourTickStep` to `heatColourFirstLabel`; both colour legends)
- Test: `tests/test_spec.py` (`first_label`, `crowded`, their tests, `CONSTANTS`)

- [ ] Replace `first_label()` and `crowded()` with `legend_labels(prefix, scale, exponent, shift, time)` returning the ordered params, and `label_expr(...)` for each legend's `labelExpr`; assert the template's params, `values`, `labelOverlap: false` and `labelExpr` against them; add `LEGEND_FORMAT`, `LEGEND_MID_SLACK`, `DAY_MS` to `CONSTANTS`.
- [ ] Run `pixi run pytest -q tests/test_spec.py`; expect the new assertions to fail.
- [ ] Write the params into the template from the helper by text replacement (each old block found once).
- [ ] Run the tests; expect all to pass.

### Task 2: The check holds the rule to what Vega draws

**Files:**
- Modify: `docs/check_linked_views.mjs` (`ruled()`, `FIRST`, `holds()` and their comments and summary line)

- [ ] Rewrite `ruled()`: places to the bit; shown boxes apart by `LEGEND_GAP`; three or more shown wherever the range has a span; every hidden label hidden for a cause; extras present only when the round numbers alone show fewer than three; the middle within `LEGEND_MID_SLACK`; nothing shown with the box ticked.
- [ ] Run it on the new template: expect OK. Run it on a copy of `78fac7b`'s template through `PYTHONPATH`: expect it to fail on settings that showed fewer than three.

### Task 3: Docs, gates, review

- [ ] README's colour-legend paragraph; design note item 38 (what changed, measured, limits); items 35 and 36 marked as replaced.
- [ ] `pixi run check`, the headless check, the bins, brush and layout browser checks (the app restarted on the new commit).
- [ ] An adversarial review workflow on the commit; fix confirmed findings test-first.
