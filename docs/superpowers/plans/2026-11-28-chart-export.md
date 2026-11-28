# Chart Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A button on the dashboard saves the chart as one HTML file that draws when double-clicked.

**Architecture:** A new module `src/earthquake_dashboard/export.py` turns the dashboard's own spec (`spec_from_rows()`) into the exported one and writes the page around it; a Dash callback in `pages/dashboard.py` sends it as a download.

**Tech Stack:** Python, Dash (`dcc.Download`), Vega-Lite 5.20.1 / Vega 5.30.0 / vega-embed 6.26.0 from jsDelivr, headless Chrome through `docs/cdp.mjs`.

**Spec:** `docs/superpowers/specs/2026-11-28-chart-export-design.md`

## Global Constraints

- Script URLs: `https://cdn.jsdelivr.net/npm/vega@5.30.0`, `https://cdn.jsdelivr.net/npm/vega-lite@5.20.1`, `https://cdn.jsdelivr.net/npm/vega-embed@6.26.0`.
- Live controls: the params whose `bind.element` is `#map_controls`, read from the template.
- File name: `earthquakes-YYYY-MM-DD-HHMM.html`, UTC.
- The page's only `<style>` holds the map controls' placement and nothing else.
- The inline JSON escapes `<`, `>`, `&`, U+2028 and U+2029.

## Review Focus

- A place name holding `</script>` or `<!--` must not end or open anything in the page.
- Controls the chart has not reported (an empty `signalData`) must fall back to where the template opens them.
- The heatmap's foot must stand level with the last histogram's in a browser, not only by arithmetic.
- A table filtered to no rows must save nothing.
- The file must draw from `file://`, basemap included.

---

### Task 1: The exported spec and page

**Files:**
- Create: `src/earthquake_dashboard/export.py`
- Test: `tests/test_export.py`

**Interfaces:**
- Produces: `MAP_CONTROLS: tuple[str, ...]`; `export_spec(rows: list[dict], controls: dict | None = None, plot_width: dict | None = None) -> dict`; `export_html(spec: dict, title: str) -> str`; `export_filename(now: datetime) -> str`.

- [ ] Write tests: rows inline; only `MAP_CONTROLS` bound, to `#map_controls`; every other control fixed at the reported value; the layout (left column map and histograms, heatmap right, its height the column's span); the page's three pinned scripts, one style whose selectors all start `#map_controls`, the controls' box before the chart's, the JSON round-tripping and a hostile place name escaped; the file name.
- [ ] Run `pixi run pytest -q tests/test_export.py`; expect failures (no module).
- [ ] Write `export.py`; run the tests; expect them to pass.

### Task 2: The button and the download

**Files:**
- Modify: `src/earthquake_dashboard/pages/dashboard.py` (the chart's panel; a `dcc.Download`; a callback)
- Test: `tests/test_export.py`

- [ ] Write a test for `export_download(n_clicks, data, controls, plot_width, now)`: a download of the page for rows; nothing for no rows.
- [ ] Add the button, the download and the callback; run `pixi run check`.

### Task 3: The file in a browser

**Files:**
- Create: `docs/check_export.mjs`

- [ ] Save a file from synthetic rows, open it from `file://` in headless Chrome, and check: it draws, basemap included; the only controls are the seven, above the chart, lined up with the map; the heatmap's top and foot level with the map's top and the last histogram's foot; the projection and a spin slider move the map; nothing else is bound.
- [ ] Set the spacings from what it measures; run it to OK.

### Task 4: Docs, gates, review

- [ ] README: the Export section and the new check in the table.
- [ ] `pixi run check`, the headless check, the browser checks; an adversarial review workflow; commit.
