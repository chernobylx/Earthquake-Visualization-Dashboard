# Significance Preprocessing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `DataLoader.preprocess()` fills in `alert` and `cdi` and adds `felt`, `mmi`, `mag_sig`, `pager_sig`, `dyfi_sig` and `is_sig`, so the table shows them.

**Architecture:** One pure function, `add_significance_parts(df)`, in `data_loader.py`, called by `preprocess()` before it selects `COL_TYPES`. The six new columns are declared in `COL_TYPES`, which the table, `vega_parse()`, `DataVisualizer` and the marimo app already read.

**Tech Stack:** pandas, numpy, pytest (`pixi run check`).

**Spec:** `docs/superpowers/specs/2026-11-24-significance-preprocessing-design.md`

## Global Constraints

- `COL_TYPES` order: `place, time, lat, lon, mag, sig, depth, tsunami, cdi, alert, felt, mmi, mag_sig, pager_sig, dyfi_sig, is_sig, url`.
- Types: `felt` int64; `mmi`, `mag_sig`, `pager_sig`, `dyfi_sig` float64; `is_sig` bool; `alert` object.
- Nothing is rounded or clamped. A blank input leaves a blank (NaN) result, never 0, except the two fills the spec names (`cdi`, `felt`).
- `spec.KEPT_COLUMNS` and the Vega-Lite template are not touched.

## Review Focus

1. USGS returns a window where every `felt`, `mmi`, `cdi` or `alert` is null, so the column arrives as object or all-NaN: the types above must still hold.
2. An alert string outside the four levels: `pager_sig` blank, not an error.
3. A blank alert with `sig` exactly 500: not imputed (the rule is below 500).
4. `sig` exactly 600: `is_sig` is False.
5. A frame handed to `DataVisualizer` without the new columns is refused by name, as for any other missing column (existing behaviour; fixtures must carry the columns).

---

### Task 1: The rules

**Files:**
- Modify: `src/earthquake_dashboard/data_loader.py` (`COL_TYPES`, new function, `preprocess`)
- Test: `tests/test_data_loader.py`

**Interfaces:**
- Produces: `add_significance_parts(df: pd.DataFrame) -> pd.DataFrame` (returns `df` with the two fills and six columns; needs `alert, sig, mag, cdi, felt, mmi`). `PAGER_SIG = {'red': 2000, 'orange': 1000, 'yellow': 500, 'green': 0}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_data_loader.py`, on one hand-made frame:

```python
PARTS = pd.DataFrame({
    #          imputed   kept blank  red     orange   yellow  green   blank mag  unknown
    'alert': [None,     None,       'red',  'orange', 'yellow', 'green', 'green', 'purple'],
    'sig':   [499,      500,        2100,   1000,     601,    600,    300,       50],
    'mag':   [5.0,      5.5,        7.8,    6.5,      6.0,    6.2,    None,      2.0],
    'cdi':   [None,     3.1,        9.0,    None,     4.2,    0.0,    2.0,       None],
    'felt':  [None,     12.0,       5000.0, None,     39.0,   1.0,    None,      None],
    'mmi':   [None,     4.4,        9.1,    6.0,      None,   3.2,    None,      None],
})
```

  - `test_a_blank_alert_under_500_is_green`: alert == `['green', None, 'red', 'orange', 'yellow', 'green', 'green', 'purple']` (compare with `None` for the blank), dtype object.
  - `test_mag_sig`: `pytest.approx([384.615, 465.385, 936.0, 650.0, 553.846, 591.385], abs=1e-3)` for rows 0-5, row 6 NaN, row 7 `61.538`.
  - `test_pager_sig`: `[0, NaN, 2000, 1000, 500, 0, 0, NaN]`, dtype float64.
  - `test_dyfi_sig`: `sig - max(mag_sig, pager_sig)`: row 0 `114.385`, row 1 NaN, row 2 `100.0`, row 3 `0.0`, row 4 `47.154`, row 5 `8.615`, row 6 NaN, row 7 NaN.
  - `test_blank_cdi_and_felt_are_zero`: cdi `[0, 3.1, 9, 0, 4.2, 0, 2, 0]` float64; felt `[0, 12, 5000, 0, 39, 1, 0, 0]` int64.
  - `test_mmi_is_carried_as_it_came`: `[NaN, 4.4, 9.1, 6.0, NaN, 3.2, NaN, NaN]` float64.
  - `test_is_sig_is_above_600`: `[False, False, True, True, True, False, False, False]` bool.
  - `test_columns_with_nothing_in_them_keep_their_types`: every `alert, cdi, felt, mmi` None (object columns), `sig` `[10, 700]`, `mag` `[1.0, 6.0]`: types as in Global Constraints, alert `['green', None]`.
  - Extend `test_preprocess_keeps_the_event_url`'s frame with `'felt': [12], 'mmi': [3.9]`; it already asserts `list(df.columns) == list(COL_TYPES)`.

- [ ] **Step 2: Run** `pixi run pytest tests/test_data_loader.py -q`. Expected: the new tests fail on the missing name `add_significance_parts`.

- [ ] **Step 3: Implement** `PAGER_SIG`, `add_significance_parts` and the six `COL_TYPES` entries; call the function from `preprocess()` before the column selection. Use `pd.to_numeric(..., errors='coerce')` on `cdi`, `felt`, `mmi` and `mag`, and `np.maximum` for step 4 so a blank on either side stays blank.

- [ ] **Step 4: Run** `pixi run pytest tests/test_data_loader.py -q`. Expected: pass (the live-USGS class may skip offline).

- [ ] **Step 5: Commit** `feat: the loader takes significance apart`.

### Task 2: What reads the column list

**Files:**
- Modify: `tests/test_vega_parse.py`, `tests/test_visualizer.py` (both frame builders), `README.md` (column table), `src/earthquake_dashboard/pages/index.py` (Fields group)

- [ ] **Step 1: Run** `pixi run check`. Expected failures: `test_parse_kinds_are_vega_kinds` and every `DataVisualizer` test whose frame lacks the new columns.
- [ ] **Step 2: Update the expectations and fixtures.** `vega_parse()` gains `felt, mmi, mag_sig, pager_sig, dyfi_sig: 'number'` and `is_sig: 'boolean'`. The two frame builders in `tests/test_visualizer.py` gain the six columns with the types above (run them through `add_significance_parts` where the builder already has `alert, sig, mag, cdi`, after adding `felt` and `mmi`).
- [ ] **Step 3: Run** `pixi run check` and `node docs/check_linked_views.mjs`. Expected: both exit 0.
- [ ] **Step 4: Document.** README's column table gets the six rows and notes the two fills; the Quick start's Fields group gets one row for the significance parts.
- [ ] **Step 5: Run the app** and confirm the table shows the columns for the default query.
- [ ] **Step 6: Commit** `docs: the significance columns`.
