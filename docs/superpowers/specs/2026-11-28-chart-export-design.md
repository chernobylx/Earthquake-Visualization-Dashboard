# Exporting the chart as a page of its own

Approved in chat on 2026-11-28.

## Intent

Jonathan: "The final feature I would like to add for now, is the ability to export the
visualization ... The visualization is exported as an html with the embedded visualization.
The data is embedded directly in the spec. The spec contains only the charts and map controls
with the other options are fixed. The heatmap is expanded to fill the right side of the
chart. There should be styling in the document only for placing the map controls properly."

Asked who opens it and how: "The file will require internet", and "Ideally by double
clicking it." A data file beside the page was tried and dropped: a page opened from disk
cannot read a file beside it (Chrome: "Failed to fetch"; over HTTP it reads it), so the rows
stay in the spec.

## Goals

- One HTML file, saved from the dashboard, that draws the chart when double-clicked.
- The rows the records table shows, inline in the spec.
- The map, the heatmap and the three histograms, with their brushes and tooltips. It opens
  with no brush.
- The seven map controls live: projection, zoom, spin, its minutes, tilt, its minutes, roll.
- Every other control fixed at its value when the file was saved.
- The heatmap a right-hand column as tall as the map and the three histograms together.

## Non-goals

- Working offline. Vega, Vega-Lite and vega-embed load from jsDelivr, and so does the map's
  basemap, as on the dashboard.
- Any styling but what places the map controls: no fonts, colours, borders or page theme.
- Carrying a brush, a tooltip or a table sort into the file.

## Constraints

- Vega 5.30.0, Vega-Lite 5.20.1 and vega-embed 6.26.0: what dash-vega-components 0.11, the
  dashboard's renderer, declares, so the file draws as the dashboard does.
- Rows hold free text (place names), which must not end the page's script.

## Approaches

- *Data in a file beside the page:* smaller page, data readable on its own. Breaks on a
  double-click, which was the aim.
- *Data in the spec (chosen):* one file, works from disk.
- Where the map controls sit, shown two ways: under the map, in the gap above the first
  histogram, on the chart's dark background, which needs a light text colour beyond
  placement; or above the chart, lined up with the map, on the plain page, placement only.
  Jonathan chose **above the chart**.

## The design

- **Saving.** An Export section in the chart's panel ("Linked views"), with a button that
  saves `earthquakes-YYYY-MM-DD-HHMM.html`, the time in UTC.
- **The spec.** `spec_from_rows()` with the table's rows, the controls the chart reports
  (`signalData`) and the width the page measured, as the dashboard's own chart is built; then:
  every bound param but the map's loses its `bind`, so it reads its value from `DEFAULTS`,
  where the saved value is; and the layout becomes the map over the three histograms on the
  left, the heatmap on the right, from the map's top to the last histogram's foot.
- **The page.** The three scripts; one `<style>` whose every rule is the map controls'
  placement: lined up with the map and as wide, the page's two-row grid of seven, and the
  layout inside each control; the controls' box, then the chart's; one script that embeds
  the spec, its JSON written so that no `<`, `>` or `&` in it can end the script.
- **Lined up with the map, as built.** The map shares its column with the histograms, and
  Vega lines their plots up behind the histograms' count axes, whose width their labels
  decide: 36 px on the check's rows, so the map stood 36 px further in than the chart's
  padding. A stylesheet written when the page is saved cannot know that width, so the
  script, once the chart is drawn, reads where the map stands and hands the stylesheet
  that offset, as the dashboard reads its own chart. Until then the controls start at the
  padding. Fixing the axes' width in the saved spec was the other way, and would have
  changed how the histograms are laid out.

- **Fixed after review.** Two things the dashboard's own build got wrong for a saved page:
  - *Bins.* `spec_from_rows()` restarts a bin slider that agrees with its rule's count at
    the rule's count for the histogram's variable now. A picker changed since the last
    redraw left the slider, and the bins drawn, at the old variable's count, so the page
    saved other bins than the dashboard showed. The save now leaves out the rule's counts,
    and every slider stays where it stands.
  - *Histograms under the legends.* The map's legends stand 18 px right of the map and hang
    120 to 185 px below its foot, by what sizes and fades the points. On the dashboard they hang into the gap over the
    histograms, 160 px; here the first histogram stood 60 px below the map, and from a
    window of about 1500 px up it was wider than the map and hid the legends' last entries.
    The first histogram now stands where it does on the dashboard, 560 px below the map's
    top. A time histogram's last label, centred on its right end, reaches up to 32 px past
    it ("Nov 28 20:15"), into the legends' column, so keeping the histograms narrower than
    the map would not have been enough. Flushing the end labels inside the plot was tried
    and dropped: Vega then hid every other label of a 515 px histogram, the end time among
    them. A histogram is also no wider than the map, since the heatmap's axis stands 200 px
    past the map's edge: at the dashboard's widest, with four days of quakes and felt
    reports up the heatmap, histogram 1's last label was drawn 6 px into the heatmap's
    "100".

- **The map fills the room its controls leave** (2026-11-29). Jonathan, on a saved page:
  "With the map controls above the chart, the map should be taller to fill the empty
  space." On the dashboard the controls stand under the map, over the histograms; a saved
  page has them above the chart, and the room under its map stood empty. The map now grows
  down into it, to `MAP_GAP`, 27 px, above the first histogram: as far as one histogram's
  axis texts end above the next. The first histogram, the heatmap and the page's height
  stay as they were. The config centres the projection on the dashboard's 400 px map, so
  the saved page moves that centre to the middle of the taller map; without the move the
  world stayed where it was and the new room stood empty under it. Drawn at the
  dashboard's scale, a globe then only sat in the middle of more room. Shown both,
  Jonathan chose to grow it: the saved map's scale is the dashboard's times 533 / 400, so
  the world fills as much of the taller map as of the dashboard's, and the Zoom slider
  reads what it read there and draws the world a third larger. Opening the slider 0.41
  higher instead would have kept what a reading means, but shown a number the dashboard
  never did.

## Left to the builder

- The spacings that put the heatmap where it stands on the dashboard and its foot level with
  the last histogram's, measured in a browser.
- The check that opens a saved file from disk in headless Chrome.
