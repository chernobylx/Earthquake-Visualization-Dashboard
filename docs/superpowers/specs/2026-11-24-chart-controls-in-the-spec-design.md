# Chart controls in the spec

Design, 2026-11-24. Status: approved by Jonathan, 2026-11-24.

## Intent

The Dash app's chart should respond the moment a control moves. On `main` the chart is
built by Altair on the server: its sliders fire on release and every change sends a whole
new chart. Pull request 47 (the branch this work sits on) replaced that with a hand-written
Vega-Lite spec whose camera sliders are the spec's own bound params, so they redraw in the
browser. It got there partly by dropping the chart dropdowns `main` had, not by moving them.

Jonathan has since prototyped a richer spec in the Vega editor. This work brings the parts
of that prototype they named into the branch's spec, and restores the dropped dropdowns as
spec params, so that every chart control lives in the spec and none needs a new one.

The rule they gave: whenever possible a change shows immediately, without regenerating the
spec. Any Dash component that Vega can implement belongs in the spec.

## What exists today

`src/earthquake_dashboard/specs/linked_views.vl.json` (450 lines) is the chart. Dash sends
it rows and nothing else:

- `spec.py` inlines the table's rows as the `eq` dataset and sends a new spec only when the
  rows change, because dash-vega-components 0.11 rebuilds the whole view, clearing every
  brush, on any spec difference.
- Dash cannot set a param in a running view. `CAMERA_PARAMS` lists the params whose values
  are read back (`signalsToObserve`) and written into the next spec, so a rebuild reopens
  where the user left off.
- vega-embed draws the bound params into `#chart_controls` (`opt.bind`).

Already on the branch, and confirmed by Jonathan in a browser on 2026-11-23: live
projection, zoom, spin, tilt and roll. Also already there: the visible-hemisphere filter in
the histograms and heatmap, a grey "all" layer under a coloured "filtered" layer in both
histograms, heatmap opacity bound to the count per cell, and a magnitude bin slider.

Still in Dash, and staying there: the query form, its three buttons and the table. They
call USGS and hold the rows.

## Goals

Each item below is a param bound to an input in the spec. Moving it redraws in the browser
with no request to the server and no cleared brush.

1. **Time bins.** A slider sets the number of bars in the time histogram. Bars are equal
   slices of the padded time span, not UTC days.
2. **Point encodings.** Pickers choose which variable drives point size, colour and
   opacity, plus a slider for the size scale's exponent. The colour picker also colours
   the filtered histograms.
3. **Selectable histograms.** The magnitude histogram becomes a histogram whose variable
   is picked, and a second one is added below it. Each has its own bin slider, its own
   brush, a grey layer of all rows and a coloured layer of the filtered rows.
4. **Heatmap axes.** Pickers choose the X and Y variables, including time on either axis.
   Each axis has a bin slider.
5. **Heatmap cell metric.** A picker chooses the statistic of the colour variable that
   each cell's colour reports: mean, max, min or median. Opacity stays the count.
6. **Colours.** Colour inputs set the canvas, the land fill and the country borders.
7. **State survives a data refresh.** Every bound param keeps its value when new rows
   rebuild the view.

## Non-goals

- Adopting the prototype's camera names (`Zoom`, `Yaw`, `Pitch`, `Roll`). The branch's
  `zoom` and `rotate0..2` stay; their slider labels already read well.
- Adopting the prototype's wider layout.
- A variable number of histograms. `main` let the user add and remove them; a static spec
  has fixed slots, so there are three: time and two selectable.
- Moving the query form or the table into the spec.
- Changing the marimo app, which keeps its Altair chart.
- Merging pull request 47. How this work reaches `main` is decided when it is done.
- Text that adapts to the canvas colour. Labels stay white, so a light canvas hides them.
- Making the chart feel live at the 20,000-row cap. That is later work. It will likely
  mean one coloured bar per bin where the prototype stacks one per colour value, or the
  canvas renderer, and both change what is seen.

## Anti-goals

The work has failed, even if it runs, when any of these is true:

- A chart control makes a request to the server or sends a new spec.
- Moving a control clears a brush.
- Any view reads its own copy of the data. The map brush matches rows by Vega's internal
  ids, which line up only while every view descends from the one `eq` dataset.
- One of the branch's fixes is lost: UTC time handling over epoch-millisecond rows, the
  USGS link and curated tooltip on each point, the trimmed magma ramp
  (`extent: [0.2, 1]`), the pinned basemap version, readable control labels.

## Constraints

- **Renderer.** dash-vega-components 0.11 bundles Vega 5.30.0 and Vega-Lite 5.20.1. The
  spec must compile and run under exactly those.
- **The spec stays hand-written.** It is one JSON file that can be pasted into the Vega
  editor with rows added. No generator.
- **Live at typical query sizes.** A query returns up to 20,000 rows, and every slider
  tick re-evaluates the per-row calculations. Jonathan set the bar on 2026-11-24: the
  chart must feel live at typical sizes, a few thousand rows. Tuning for the full range
  comes later. Measured headlessly, dataflow only, one camera tick costs 27 ms on the
  branch and 41 ms on the prototype at 2,000 rows, and 180 ms and 288 ms at 20,000.
- **Verification.** Spec-shape tests and a headless run are necessary but do not show what
  a browser draws. Headless Chrome cannot reach localhost on the ThinkPad, so Jonathan
  drives the browser check there.

## Approaches

1. **Extend the branch's spec in place. Chosen.** Port each piece into
   `linked_views.vl.json` one at a time. Every existing fix stays put and stays under its
   test; each step adds its own test and headless check. Cost: the prototype's camera
   names are not adopted.
2. **Start from the prototype and re-apply the branch's fixes.** The file stays the one in
   the Vega editor, but about eight fixes are redone by hand in 1,200 lines, every spec
   test fails at once, and renamed camera params ripple into `spec.py`, the check script
   and the README.
3. **Generate the spec from Python parts.** Removes the repetition, but the chart stops
   being a file that can be edited by hand in the Vega editor. Dropped for that reason.

Jonathan picked the first on 2026-11-24.

## Design

### How a picked variable reaches a scale

The prototype's method, used throughout: a `calculate` reads the picked column
(`datum[SIZE_VAR]`) into a fixed field, and the encoding reads that field. Legend and axis
titles come from the param.

Axes whose variable changes use the prototype's normalised axis. The value is mapped to
0–1 over the variable's extent, binned by hand from a bin-count param, and drawn on a fixed
`[0, 1]` scale. `labelExpr` maps each tick back to a real value. For time it formats a UTC
date; otherwise a number. Tick positions for numbers use the prototype's round-step
params; for time, evenly spaced ticks are enough.

A trial on 2026-11-24 ran this headlessly under Vega-Lite 5.20.1 for the heatmap: all 16
pairings of time, magnitude, depth and significance on X and Y drew cells accounting for
every row, labels switched between dates and numbers, and bin sliders, the cell metric
and colour inputs all changed the view by signal with no compile warnings. The trial was
not viewed in a browser.

### The pieces

**Time histogram.** Keep the invisible brush layer on the real `time` field. The grey and
coloured layers take the prototype's equal-width bins (`time_bin_start`, `time_bin_end`
from a `time_bins` param), on a UTC scale over `timeExtent`. Rows carry epoch
milliseconds, so the bin arithmetic uses `datum.time` directly.

**Map points.** Size, colour and opacity read calculated fields. Size uses a `pow` scale
with the exponent param. The colour condition tests all four brushes. The curated tooltip,
`href` and pointer cursor stay.

**Selectable histograms.** Two views built as the prototype builds them: an invisible
layer carrying the brush on the normalised field, a grey layer, a coloured layer. They
replace the magnitude view, `mag_bins`, `magExtent` and `BRUSH_MAG`. Every filtered layer
in the chart computes both normalised fields before filtering, since each brush tests one.

**Heatmap.** Both layers bin on normalised X and Y fields. The filtered layer aggregates
explicitly, grouped by cell: a count plus the mean, max, min and median of the colour
variable. A final `calculate` picks the statistic named by the metric param. The grey layer
keeps count as opacity. Because the map now also encodes opacity, the chart resolves
opacity scales independently, as the prototype does.

**Colours.** Three params bound to `{"input": "color"}` feed the top-level `background`,
the land fill and the border stroke.

**Dash side.** The list of params that survive a refresh grows to every bound param. A
test asserts the two sets are equal, so a new control cannot be forgotten. The list's name
should stop saying "camera". The control panel's help text, the Quick start page and the
README are updated; the README's known limitation about UTC-day time bins is removed.

### Decisions made for Jonathan to check

These are my calls, not things they asked for:

- **Variables offered.** Size, colour and opacity: magnitude, depth, significance (as the
  prototype). Histograms add latitude and longitude. Heatmap axes add those and time.
  `main` offered every numeric column.
- **Opening view.** The prototype's: orthographic at zoom 150. The branch opens on
  gnomonic at zoom 200.
- **Other defaults.** Size by magnitude, colour by significance, opacity by magnitude;
  histograms on magnitude and depth with 10 bins; 32 time bins; heatmap time × depth at
  30 × 10 cells, coloured by the mean. These match the prototype or today's look.
- **Opacity floor.** Point opacity ranges over `[0.3, 1]`, not from zero, so the faintest
  quakes stay visible. Pull request 46 set the same floor in the Altair chart.
- **Heatmap bins.** Equal slices of each variable's range, where today they are whole UTC
  days and round depth steps. Tick labels still read as dates and numbers.
- **Canvas colour.** A colour input cannot hold transparency, so the canvas default
  becomes opaque `#0e0435`; today it is `#0e0435ee`.
- **A brush survives a variable switch.** A histogram's brush lives on the 0–1 axis, so
  after its variable changes the brush covers the same fraction of the new variable's
  range. The prototype behaves this way.
- **The unused `VAR` param goes.** Nothing reads it or `varExtent`; the pickers above
  replace what it was reserved for.

## Verification

- `tests/test_spec.py`, extended. It keeps the checks for one shared dataset, no fetched
  quake data, links, and trimmed magma on every data-driven colour scale. It adds: every
  bound param survives a refresh; each histogram has a grey and a coloured layer; every
  filtered layer applies the visibility filter and all four brushes; heatmap opacity is a
  count.
- `docs/check_linked_views.mjs`, extended. It runs the filled spec headlessly under the
  bundled Vega versions and asserts that each new param changes the view: bin sliders
  change bar and cell counts, variable pickers change extents and labels, a heatmap axis
  switches to and from time, the metric changes cell values, and a map brush still
  filters every other view without emptying one. It also prints the cost of one camera
  tick and one bin tick at 2,000 and 20,000 rows. The numbers are reported, not enforced.
- `pixi run check` passes.
- Jonathan drives the app in a browser and confirms each control redraws as it moves and
  that a table filter keeps every control's value.

## Left to the builder

- Param names for the new controls. The prototype's are a good start (`SIZE_VAR`,
  `SIZE_EXP`, `OPACITY_VAR`, `COLOR_VAR`, `time_bins`, `HIST1`, `hist1_bins`, `HIST2`,
  `hist2_bins`).
- Slider ranges and steps, and the wording of control labels.
- The order of controls in the panel, and whether CSS groups them under headings. About
  twenty controls will sit there, so some grouping by view is expected.
- Panel heights, so the heatmap lines up with the taller left column.
- The order of the work. One piece per commit, each with its test, is expected.
- Whether to recapture the README figures now or leave that for the end.
- Whether to thin the invisible brush layers, which draw one bar per distinct value, up
  to 20,000 each. Nothing seen would change. Do it only if the brush checks still pass;
  otherwise leave it for the later tuning.

## Amendments after the first browser check

Jonathan drove the chart on 2026-11-24 and asked for ten changes. These override the text
above where they differ.

1. **Time axis.** It hugs the quakes, with one percent of room each end, where it was
   padded a UTC day each side. A query of a few hours no longer draws a three-day axis.
2. **Count readout.** The map says how many earthquakes the filtered table holds.
3. **Water colour.** A colour input for the sphere.
4. **Colour defaults.** Land `#3a2f4d`, borders `#b58ce8` and graticule `#4c78a8`: the
   Altair chart's on `main`, whose graticule was Vega-Lite's default mark colour. That
   chart drew no water, so its sea was the `#16121d` canvas showing through. Jonathan
   then set the canvas at `#09070e` and the water at four times its luminance and
   bluer: `#17172b`, hue 240 where `main`'s colour is 265. *My calls: relative
   luminance, and pure blue as how far "towards blue" goes.*
   Axis lines, ticks, grid lines and view frames follow the graticule's colour; labels,
   titles and the readout follow the borders'. Both move with their pickers.
5. **Log counts.** One checkbox for all three histograms, ticked by default. *My call:
   one, not three.* The size-contrast slider runs to 10, and the dashboard fetches its
   default query when it opens. A
   scale's type cannot follow a param, so the count axis is `symlog` and the checkbox
   moves its constant.
6. **Log zoom.** The slider runs from -2 to 8 and the zoom is 100 × 2 to that power, so
   0 is a zoom of 100 and each step of 1 doubles it. The globe is centred in the map,
   and a point outside a brush is drawn grey at half its opacity.
7. **Map controls under the map.** Projection, zoom, spin, tilt and roll are bound to a
   strip the page lays over a gap the chart leaves between the map and the histograms.
   The chart is one SVG, so nothing can be placed inside it; the gap and the strip's
   position are numbers that must agree. *My reading: these five, directly under the
   map, and the other groups stay in the panel.* Each rotation later gained a minutes
   slider under its degrees (the camera turns by degrees plus sixtieths; degrees step
   by 0.1 and minutes run from -60 to 60), and the histograms' and heatmap's controls
   moved to containers that fill column by column, two rows deep, so a bin slider is
   always directly under the selector for its axis. The points' and the colours'
   controls are each one stacked column beside them.
   The points' size, colour and opacity legends stand in one column beside the map:
   the left column owns its legends (`resolve.legend`), while the colour scale stays
   shared with the heatmap, whose copy of that legend is off. Vega-Lite 5.20.1 draws no
   legend for `fillOpacity`, so moving the heatmap's count there would have lost its
   legend.
   The loader keeps each USGS answer for ten minutes, since the page now fetches on
   open. *My calls: ten minutes, and the last eight answers.*
   Final placement: every group sits by the view it changes. The colours' row on the
   points' row, over the map; the heatmap's block over the heatmap; the camera's strip
   in the gap under the map; the histograms' block beneath the chart. `chart_fit.js`
   reads where the map and the heatmap were drawn and sets four custom properties the
   stylesheet lines the groups up with. Roll lost its minutes slider and moved to the
   strip's bottom row; spin is twice as wide as tilt. *My reading: "place the heatmap
   controls beneath the chart" meant the histograms', since the heatmap's go over the
   heatmap (confirmed). My call: roll sits between the two minutes sliders, so that
   tilt's minutes stay under tilt.*
   Colour and opacity each gained a contrast slider like size's: the exponent of a
   `pow` scale, later set to run from 0 to 10 in steps of 0.1. At zero a scale draws
   every point alike. Point opacity now runs from 0.01, not 0.3, at Jonathan's
   request, which overrides the opacity floor decided above. *My call: five colour inputs do not fit the 2 × 2 Jonathan
   asked for, so they are two rows of three.* The sixth cell later took a dropdown for
   the colour scale (magma, inferno, plasma, viridis, cividis, turbo), which reaches
   the scale as `{"name": {"signal": ...}}`: Vega-Lite 5.20.1 rejects an `expr` there.
   Last layout: the heatmap is as tall as the map, and the room under it holds the
   controls. The points' sit over the map; the camera's under it; the heatmap's under
   the heatmap; each histogram's beside it and as tall; the colours' in the bottom
   right corner. All but the points' are laid over the chart from positions
   `chart_fit.js` measures.
   **All three histograms are selectable.** The time histogram was a view of its own;
   time is now a variable any histogram can show, on the normalised axis with date
   labels, binned over the span from the first quake to the last. The histograms open
   on time, magnitude and depth, and there are three histogram brushes and no time
   brush. Bin sliders run from 1 to 100; minutes from -180 to 180; roll from 0 to 180.
   *My call: Log counts sits beside the first histogram.*
   The chart is now a top row (map, legends, heatmap) over the histograms, so the
   histograms can be wider than the map: they take the room their controls (336 px)
   and the colours (272 px) leave beside them, a second width the page measures.
   Readouts are as narrow as their longest number. The spin and tilt tracks are two
   to one by construction: the strip's gaps are grid columns of their own. A bin
   slider's track is 100 px. The three colour columns are one width, 84 px, and the
   dropdown is labelled "Scale" so that it fits.
   The colours' corner is the drawn chart's, which the page measures, not the
   heatmap's: the heatmap's legend stands to its right. Pinned to the heatmap they sat
   110 px over the histograms' controls, which are sized as if the colours ended at
   the chart's edge. `docs/check_layout.mjs` checks the overlaid groups in a browser.
   They stand 12 px in from the chart's right and bottom edges, and the histograms
   give up those 12 px so the gap to their controls stays 18.
   **Depth is drawn downwards.** The rows handed to the chart carry the negative of
   USGS's depth, so a deeper quake is lower on an axis, smaller as a point and darker
   on the colour scale. The table keeps USGS's figure.
   A pow scale works outward from zero, so for a variable below zero the contrast
   sliders ran backwards. Each channel's values are therefore counted from the bottom
   of the variable's range when that is below zero, rounded down to its leading digit
   so legend ticks stay round, and each legend adds the offset back. Positive
   variables are untouched.
   **A contrast of zero draws every point alike.** The exponent is the slider's own
   value, zero included, and a pow scale with an exponent of 0 draws everything at the
   middle of its range: half the largest size, the scheme's middle colour, opacity
   0.505. The points jump there from where 0.1 left them. For a while the exponent
   stopped a thousandth above zero to avoid that jump; Jonathan chose the uniformity
   over the smooth last step. The offset above is what keeps zero uniform for a
   variable below zero, whose values a pow scale would otherwise split by sign.
8. **Chart as wide as the table.** The page measures its well and the server writes plot
   widths into the spec; `assets/chart_fit.js` learns how much room the axes and legends
   take from the first chart drawn and asks for one redraw to fit. A window resize
   redraws too. A redraw is a new spec and clears the brushes, so the script acts only
   on a resize or a spec it has not measured yet, never on a control: a picker that
   lengthens a legend leaves the chart a few pixels off until the next resize or rows.
   This bends the anti-goal "sends a new spec" for resizes only. *My call.*
9. **Graticule colour.** A colour input.
10. **Heatmap tooltip.** A cell names its two ranges in real units, its count, and the
    statistic behind its colour.
11. **More variables, and a shape.** After the loader gained the significance columns
    (`2026-11-24-significance-preprocessing-design.md`), Jonathan asked that the point
    pickers offer every quantitative variable but `lat` and `lon`, the histograms and
    the heatmap every quantitative variable and time, and for a fourth point picker,
    shape, over `tsunami`, `alert` and `is_sig`, with the points filled "for now".
    The points are a filled `point` mark, since a `circle` has one shape. The shape
    scale's domain is fixed by an expression: no and yes, or the four alert levels in
    order of severity, so a level keeps its shape whatever is on screen and the legend
    lists them all. `spec.KEPT_COLUMNS` grew to every column a picker offers.
    *My calls:* shape opens on `tsunami`, the first listed; a boolean reads yes or no;
    short names in the dropdowns ("Mag sig", "Pager sig", "DYFI sig") so they fit their
    110 px, with full titles on axes and legends; a value outside the domain (an alert
    that is not a PAGER level) is drawn as a circle.
12. **No picker moves a plot.** The rows were spaced from the bottom of whatever hung
    lowest in the top row, and the heatmap from the right of the widest legend. A
    picker that changed a legend therefore moved the histograms up or down and the
    heatmap sideways, while the SVG kept its first size and the controls their first
    places: the bottom axis title was cut off and the heatmap's legend ran off the
    right. The fourth legend made it happen on every shape pick, but size by
    significance already did it. Both concatenations now use flush bounds with fixed
    spacing: the histograms start 560 px below the top of the map and the heatmap
    200 px right of it. The legends are kept to that room: titles are cut at 112 px
    and the size and opacity legends show about four entries. `docs/check_layout.mjs`
    moves the pickers in a browser and fails if a plot moves or anything is drawn
    outside the chart; `docs/check_linked_views.mjs` tries every option of every
    dropdown. *My call*, found by the review of item 11. A shorter colour bar was
    tried and dropped: it labelled the raw ends of its range.
13. **A fill picker.** Jonathan: "Add a dropdown that binds either of the booleans to
    the filled property of the points." A fifth point picker, under the shape picker,
    over `tsunami` and `is_sig`: a quake is filled where the picked one is true and an
    outline where it is false. Vega-Lite's `filled` belongs to the whole mark, so
    every point carries a fill and a 1.5 px outline in one colour (a `stroke` channel
    that repeats the colour channel, with no legend) and `fillOpacity` and
    `strokeOpacity` decide which shows; the brush's fade halves whichever that is.
    *My calls:* it opens on `is_sig`, since shape opens on `tsunami`; a blank counts
    as false; there is no legend for it, and no "all filled" option, which the request
    did not list. This ends "filled by default for now" from item 11.
14. **Stroke width, and fill by a number.** Jonathan: "Add a dropdown for stroke
    width. Also add the quantitative variables to the filled dropdown and bind them
    to the fill opacity instead of filled/not." The fill picker now offers the two
    booleans and the nine quantitative variables. By a boolean it works as in item
    13. By a number every point keeps its outline and its fill opacity runs linearly
    from 0 at the variable's lowest value to 1 at its highest; a blank is 0. Both
    opacities are calculated per quake (`fill_level`, `outline_level`) and reach the
    mark as expression values inside the brush condition, so the fade still halves
    them. A sixth point picker, "Stroke width", sets the outline from 0.5 px at its
    variable's lowest to 4 px at its highest. *My calls:* "a dropdown for stroke
    width" read as a variable picker like the others, over the same nine variables,
    opening on magnitude; neither has a contrast slider or a legend, the legends'
    column being full; the Points block is 180 px wider than the map so that five
    columns fit.
15. **No stroke width picker.** Jonathan, on seeing item 14: "please remove the stroke
    width dropdown." The outline is 1.5 px again and the Points block is as wide as
    the map. Fill by a number stays.
16. **What the chart opens on.** Jonathan: "Set the default color scheme to turbo. Set
    the default color to MMI, point opacity to cdi, shape to alert, fill to
    significance." Size stays on magnitude. *My calls:* "significance" for fill is the
    score, `sig`, not the yes-or-no `is_sig`; and the axis and legend titles for the
    six newer variables are shortened to sixteen characters at most ("MMI (measured)",
    "CDI (reported)", "PAGER sig."), since the two that now open in the legends were
    cut off at the column's 112 px. Told to Jonathan, not changed: on a typical month
    most quakes have a `cdi` of 0, so opacity by `cdi` draws them at the 0.01 floor,
    all but invisible; and a quake with a `cdi` but no `mmi` is grey and is left out of
    the coloured bars and cells. `docs/check_linked_views.mjs` now pins the picks its
    sections reason about and has a section for the chart as it opens.
17. **Floors for size and opacity.** Jonathan, asked whether a quake with a `cdi` of 0
    should stay all but invisible: "Add sliders to control the floor of opacity and
    size." Two sliders, "Size floor" and "Opacity floor" (`SIZE_MIN`, `OPACITY_MIN`),
    each from 0 to 1 in steps of 0.01, under the contrast slider of their column; the
    Points block is three rows deep. Each is where its scale's range starts as a share
    of where it ends: opacity runs from the floor to 1, size from the floor times 361
    square pixels to 361, which is the largest point Vega-Lite was already drawing.
    *My calls:* both open at 0.01, so the chart looks as it did (the size range began
    at 4 square pixels and now begins at 3.61); the size floor is a share of area, not
    of width, because area is what the scale sets; and the size scale still starts
    from zero, so its floor is what a value of zero is drawn at. By magnitude no quake
    is near zero, so the smallest point on the map is larger than the floor, and
    raising the floor lifts every point toward the largest. The names avoid
    `sizeFloor` and `opacityFloor`, which already mean the lowest value in the data.
    Colour and fill have no floor; none was asked for. `docs/check_layout.mjs` now
    reads where the points' controls landed and moves both sliders to each end.
18. **The size floor is the smallest quake.** Asked whether the size floor should be
    the size of the smallest quake drawn instead of the size of a value of zero,
    Jonathan chose "Smallest quake". The size scale no longer starts from zero
    (`"zero": false`), so its range runs from the lowest value drawn to the highest,
    as opacity's always did, and the floor is the smallest point on the map whatever
    sets the size. This replaces the third call in item 17. *My calls:* the size floor
    opens at 0.3, not 0.01. By magnitude the smallest quake in a typical month was
    drawn at about 0.3 of the largest's area while the scale ran from zero, and a
    straight line through the same two ends is the same line, so the map opens
    looking as it did (measured in the page: 10.4 px across at the smallest against
    10.6 before, 19 at the largest); at 0.01 the weakest quakes would have opened as
    2 px dots. What does change: the size legend starts at the lowest value rather
    than 0, and a quake twice the magnitude is no longer drawn at twice the area.
19. **Bins by the Freedman-Diaconis rule.** Jonathan: "When chart is loaded, set the
    number of bins in each histogram by the Freedman-Diaconis Rule." A bin is
    2 x IQR / n^(1/3) wide and there are as many as span the values, from 1 to the
    slider's 100. Python works it out in `spec_from_rows()`, for the rows and the
    variable each histogram shows, because a bound param cannot also be an expression
    and a Vega expression has no quartiles. *My calls:* "loaded" is every spec the
    server sends -- a new query, a table filter, a new window width -- but a slider
    moved by hand is kept. The spec carries the rule's count twice, in the slider and
    in an unbound param beside it (`hist1_rule`...), which the chart reports back;
    while the two agree the slider has not been moved. So changing a histogram's
    variable does not re-bin it at once, only at the next spec. Quartiles are
    interpolated linearly. Where the IQR is 0 (most quakes have a `cdi`, `mmi` and
    `pager_sig` of 0) the rule has no answer and Sturges' rule, ceil(log2 n) + 1,
    stands in. The heatmap's bins are not touched. On the default month the three
    open at 15, 18 and 98 bins. `docs/check_bins.mjs` checks the round trip in a
    browser.
20. **The heatmap's own colour, and log axes.** Jonathan: "Add a dropdown to allow
    selecting the variable bound to the color of the heatmap. Also add checkboxes to
    allow log scales for each of the heatmaps axes." A picker, "Heatmap colour"
    (`HEAT_COLOR`), over the twelve variables an axis takes, opening on `mmi`, which
    is what the cells showed while they followed the points. The statistic picker is
    relabelled "Cell statistic". The cells are encoded through `fill`, a channel
    nothing else uses, so they have a scale and a legend of their own while the map's
    points and the histograms' bars still share one; `resolve` could only have split
    those along with them. That scale is the heatmap's own at both levels of the
    layout, or its legend stood beside the count legend instead of under it. Its
    domain is the variable's whole range, so a brush or a statistic moves the cells
    and not the legend. Two boxes, "Log X" and "Log Y". *My calls:* the points'
    colour picker no longer recolours the heatmap, which is what a picker of its own
    means; the cells keep the points' scheme and contrast slider rather than gaining
    two more controls; time is a colour option, offset by its first value so that
    contrast has something to work on, and its legend and tooltip read as dates.
    "Log" is sign(v) x log(1 + |v|): felt reports, `cdi`, `mmi` and the three
    significance parts are mostly zeros and depth is held negative, so a plain
    logarithm would have had nothing to say about most quakes. The cells are still
    laid out from 0 to 1, so nothing under them changes; only the normalisation and
    every way back to a value (tooltips, tick labels) do. A log axis has six evenly
    spaced ticks labelled with the values they stand at, as a time axis does; round
    ticks (1, 10, 100) would need per-tick arithmetic a Vega expression cannot do
    without a second set of axis coordinates. A time axis ignores its box. The strip
    under the heatmap now runs to the chart's right edge, under the legends, so that
    four columns fit at 1200 px.
21. **Round ticks on a log axis.** Asked whether to build them, Jonathan chose "Build
    round ticks". A log axis is now drawn in the logarithm's own units: the cells are
    still binned from 0 to 1, and two calculated fields per axis say where the axis
    draws each edge, which is the same place. The scale under them is given every
    round value there is as a literal list (`LOG_TICKS`: 0, and 1, 2 and 5 times each
    power of ten to ten million, either side of zero), so the scale does the
    arithmetic an expression cannot. It clamps the ones outside the range to its
    ends, where they are given an empty label and no tick or grid line; Vega's
    label thinning ignores an empty label. This replaces the evenly spaced ticks of
    item 20. *My call:* an axis with fewer than three round values in its range
    (magnitude, 2.5 to 7.5, has only the 5) keeps the six evenly spaced ones. The
    round values in a range are counted from its two ends by rank in the 1-2-5
    series; the first version guessed from the range's width, a factor of ten, and
    so gave `mmi` and `cdi`, 0 to 8, uneven ticks though 0, 1, 2 and 5 lie in it.
    Each step of the count is a param of its own, per axis and per end of the
    range (`heatXLowAbs`, `…Decade`, `…Lead`, `…Rank`, `…IsRound`), because an
    expression cannot name a value and the count was unreadable written as one.
    Where labels crowd, Vega drops every other one; the ticks and grid lines stay.
22. **The nav down the left side.** Jonathan: "Move the nav bar to the left side of the
    screen. Place the catalog live indicator and earthquakes loaded readout to the
    query header." The site header is a rail 172 px wide down the left of the window,
    the app's name over its two links, and stays put while the page scrolls. The
    catalog's status stands at the right of the Query card's banner. *My calls:* the
    query's date span moves with the other two, not being asked for by name but having
    nowhere else to go; the status is the card's first child, laid over the banner,
    since the panel maps its eight children to grid areas by position; in a window
    narrower than 1200 px the nav goes back across the top. The chart is never
    narrower than about 955 px, which beside the rail takes a window of 1145; at
    1100 it scrolled sideways where it had fitted, and at 1160 the colours stood 5 px
    too near the histograms' controls. The first cut put this at 900.
    The rail costs the chart 172 px, and at a 1200 px window that left the heatmap's
    strip too narrow for its names, which wrapped into a third row over the first
    histogram's controls. So its controls are renamed "X bins", "Y bins", "Colour"
    and "Statistic" (item 20 called the last two "Heatmap colour" and "Cell
    statistic"), and a name that does not fit is cut short rather than wrapped.
    `docs/check_layout.mjs` checks the rail and the banner at each width, and now
    tries 1100 px too, for the bar across the top.
23. **Nothing in the template written twice that Vega-Lite can share.** Jonathan, after
    asking what an expression of 900 characters did: "Search the rest of
    the spec for places where you can apply DRY. Also search the spec for arbitrary
    constants that can be moved to the config." Then, of the three batches found:
    "Apply batches 1–3". No change in what is drawn.
    - *What a view's layers share.* A view's `encoding` and `projection` go to every
      layer in it. So the camera is on `map_view`; the heatmap's `x`, `x2`, `y` and
      `y2` on `heat_view`; and each histogram's two bar layers sit in a layer of
      their own, `hist{n}_bars`, that carries their `x`, `x2` and `y`. The brush's
      layer plots another field and stays beside it. Bars are grey by
      `config.bar.color`. `labelOverlap: true` is gone, being the default.
    - *What every view reads.* The chart names `eq` once, at the root, and every
      quake layer inherits it; the three `hist{n}_norm` fields are calculated there.
      The latitude a quake has once the globe is turned stays on its five layers:
      at the root it would make the seven layers no brush filters recompute on every turn.
      The colour scheme and its extent are `config.range.ramp` and `.heatmap`.
    - *Named steps.* `horizonLat`, `{stem}TickRatio`, `{floor}Unit` and
      `{stem}TimeFormat`, as with the round-value count of item 21.
    - *Named constants.* `config.params` holds ten of them (`EPS`, `NUMBER_FORMAT`,
      `TICK_TARGET`, `MONTH_LABELS_OVER`, `HOUR_LABELS_UNDER`, `TIP_TIME_FORMAT`,
      `COUNT_TICKS`, `LINEAR_COUNTS`, `HORIZON`, `POINT_AREA`) and the two lookup
      tables, `VAR_LABEL` and `LOG_TICKS`. A config param becomes a Vega signal
      like any other, so an expression reads it by name.
    *Left as it was, and why:* the projection cannot go in `config.projection`,
    where Vega-Lite takes it as a default and fits the map to the data over it;
    `config.point` would also restyle the legends' symbols; the view sizes, spacings
    and slider bounds are read or rewritten by `spec.py` and `chart_fit.js`. The
    three histograms, the heatmap's two axes and the pickers' option lists are
    still copies of one another. JSON has no references and Vega-Lite no macros,
    so only generating them would remove them, and the template would stop being a
    spec that can be pasted into the Vega editor.
    *How it was checked:* batch 1 compiles to the same Vega spec, node for node.
    Batches 2 and 3 change the compiled spec, so the old and new templates were
    each drawn in headless Vega under nine control settings and the SVGs compared
    as text. `docs/check_brush.mjs` is new: it drags the mouse over the map and a
    histogram in the browser, because the map brush depends on every layer reading
    one dataset and that is what batch 2 rearranged.
24. **Fill always, or never.** Jonathan: "Add always and none as options for point
    fill." The fill picker now offers "Always" and "None" ahead of the two booleans
    and the nine numbers. Neither reads a column: a param, `fillFixed`, is 1 for
    `always`, 0 for `none` and null for a variable, and `fill_level` and
    `outline_level` take it before they look at the data. This is the "all filled"
    option item 13 left out.
    *My calls:* "Always" draws every quake as a boolean draws a true one, solid
    with no outline, and not as a number draws its highest value, solid inside an
    outline; "None" draws every quake as a false one. The two come first in the
    list, fixed choices before variables. The chart still opens on `sig`.
    *How it was checked:* the headless check sets each and reads every point's fill
    and outline opacity; in the browser, picking each in the dropdown put all 467
    points at fill 1 and outline 0, then at fill 0 and outline 1.
25. **Contrast in powers of ten, and a box for none.** Jonathan: "let's make the
    contrast sliders be log scaled. So the contrast value is itself the result of
    10^{slider value}. Let the slider run from -3 to 1 with step=0.1. Also include
    checkboxes that override the sliders and set the contrast to 0 when checked."
    Each of the three contrasts is now three params: a slider, `SIZE_EXP_LOG`, from
    -3 to 1 and opening at 0; a box, `SIZE_EXP_OFF`; and `SIZE_EXP` itself, which
    has no control and is `SIZE_EXP_OFF ? 0 : pow(10, SIZE_EXP_LOG)`. Every scale
    still reads `SIZE_EXP`, so nothing downstream changed, the heatmap and the
    histograms' bars sharing the colour contrast included. This follows `zoom_log`
    and `zoom`.
    *My calls:* the box is named "No contrast" and sits in a row of its own under
    its slider, since a cell of the Points block is about 100 px wide and has no
    room beside a slider. The block is four rows deep and 24 px taller, or 36 px
    in a window narrow enough to wrap the box's name. A ticked box dims its
    slider, by a rule in the stylesheet. Every readout in the block is four
    characters wide, so a track keeps its length as its number changes. The readout beside a slider
    shows the slider's value, the power, as `zoom_log`'s does: Vega prints it and
    the spec cannot change what it prints.
    *How it was checked:* the headless check moves each slider to five places and
    compares the contrast with ten to that power, ticked and unticked;
    `docs/check_layout.mjs` moves each slider to both ends and ticks each box in
    the browser at four window widths, and counts the sizes, colours and
    opacities the quakes are drawn in.
26. **A floor for colour.** Jonathan: "Allow the color scale to go below .2." Every
    colour scale took the scheme from 0.2 of the way along it to its end, a number
    written in `config.range`. That number is now a param, `COLOR_MIN`, bound to a
    "Colour floor" slider from 0 to 1 that opens at 0.2, and the two ramps in
    `config.range` read it: `"extent": [{"signal": "COLOR_MIN"}, 1]`. A signal
    there is outside Vega-Lite's schema, as the scheme's name beside it already
    was; Vega takes both.
    *My calls:* "allow" read as a control that can be taken below 0.2, not as a
    new fixed number, so the chart opens as it did; the slider fills the empty
    fourth cell of the colour's column, where size and opacity have their floors;
    it runs up to 1 as they do, where every quake has the scheme's last colour.
    The heatmap's cells and the histograms' bars follow it, since they take their
    ramp from the same place.
    *How it was checked:* the headless check reads the darkest quake's brightness
    at a floor of 0, 0.2 and 0.6 and counts one colour at 1, and sees the heatmap
    change and change back; the layout check moves the slider to both ends in the
    browser at four widths.
27. **A narrower contrast, and none of it on the heatmap.** Jonathan: "Change the
    range of the contrast sliders to [-1,1]" and "The heatmap color scale should
    not be affected by the contrast sliders". The three sliders of item 25 now run
    from -1 to 1, a contrast of 0.1 to 10, with 1 in the middle of the track. The
    heatmap's fill scale was a pow scale with `COLOR_EXP` for its exponent; it is
    a linear scale, which is what that was at a contrast of 1, so the heatmap
    opens as it did and neither the colour contrast's slider nor its box moves it.
    *My calls:* the heatmap keeps the points' scheme and their floor, which are
    not contrasts; the histograms' bars keep the points' contrast, since they are
    coloured on the points' own scale and the request named the heatmap.
    *How it was checked:* the headless check moves the colour contrast's slider
    and ticks its box and compares the cells' fills with what they were.
28. **A bare legend when colour has no contrast.** Two reviews of items 25 to 27
    found a flaw older than them: at a contrast of 0 the colour scale puts every
    legend tick at the middle of the bar, and Vega, which hides labels that
    collide, keeps the first and the last and drew one over the other. Jonathan:
    "Yes, fix it". The points' colour legend's `labelExpr` now begins
    `COLOR_EXP_OFF ? '' :`, so with the box ticked the bar is one colour under its
    title and carries no labels. The heatmap's legend needs nothing, its scale
    being linear since item 27; size and opacity have symbol legends, whose
    labels each have a row.
    *How it was checked:* the headless check ticks each contrast's box under each
    of its nine variables and fails if two labels a reader can see are drawn at
    one place; it failed for all nine colour variables before the change. In the
    browser the labels read 0, 2, 4, 6, then nothing, then 0, 2, 4, 6 again, and
    I looked at the ticked legend.
29. **Hue, saturation and lightness for the water and the land.** Jonathan: "Can
    you add HSL sliders for the water and land colors?" Asked whether the sliders
    should replace the two colour inputs or stand beside them, Jonathan chose to
    replace them. `WATER` and `LAND` are no longer bound: each is
    `'' + hsl(WATER_H, WATER_S / 100, WATER_L / 100)`, from three sliders, a hue
    from 0 to 360 and a saturation and a lightness from 0 to 100. `hsl()` returns
    a colour object, and the `'' +` makes it the string a mark's fill is.
    *Approaches:* replacing the inputs keeps one control per value and stays in
    the spec. Keeping an input beside its sliders would need page script to hold
    the two in step, since a param has one binding. Sliders for all five colours
    would be fifteen, which do not fit over the chart.
    *My calls:* whole degrees and percents, so the water opens on #17172b exactly
    and the land on #392f4c, one step of 255 from its #3a2f4d in red and in blue.
    The Colours block is four rows of three, filled row by row: the three
    remaining inputs, the water's sliders, the land's, and the scale's dropdown
    across the last. It is 90 px taller and grows upward into free room. The
    names are "Water hue", "Water sat" and "Water light", to fit an 84 px cell.
    *How it was checked:* the headless check takes each colour to red, green,
    grey, black and white and round the hue to 360; the layout check moves the
    sliders in the browser at four widths, reads the basemap's fill, and asserts
    the block's four rows. I looked at screenshots at 1366 and 1100 px.
30. **A contrast for the heatmap.** Jonathan: "Add a contrast slider for the heatmap
    color please." `HEAT_EXP_LOG`, a slider from -1 to 1 named "Heatmap contrast",
    `HEAT_EXP_OFF`, a "No contrast" box, and `HEAT_EXP`, worked out from the two as
    the points' contrasts are. The heatmap's fill scale is a pow scale again, with
    `HEAT_EXP` for its exponent, so item 27 still holds: the points' contrast does
    not move the cells. With the box ticked the heatmap's legend is bare, as the
    points' is in item 28.
    *My calls:* a box as well as the slider, since the other three contrasts have
    one and a slider in powers of ten cannot reach 0. The pair has a container of
    its own, `#heat_contrast_controls`: the strip under the heatmap has room for
    two rows above the histograms and both are full, and a fifth column there
    would squeeze its pickers to about 75 px in a narrow window. The new strip
    is in the first histogram's row, over the Colours block and as wide, which
    was empty.
    *How it was checked:* the headless check moves the slider and ticks the box
    and reads the cells, the legend and the points; the layout check does the
    same in the browser at four widths, and includes the strip among the groups
    that may not cover one another or a plot. I looked at screenshots at 1366 and
    1100 px.
31. **Where every control opens, in the config.** Jonathan: "Move all of the
    defaults, such as map projection = orthographic, into config as well please."
    `config.params` has a table, `DEFAULTS`, with one entry per control, 48 of
    them, in the controls' own order and a line for each group. A control's param
    no longer has a `value`: it is `{"name": "PROJECTION", "expr":
    "DEFAULTS.PROJECTION", "bind": ...}`. Vega-Lite compiles a param with both an
    expression and a binding to a signal initialised from the expression once,
    after which it follows its control. `build_spec()` writes a carried value, or
    a histogram's bins, into the table, not into the param.
    *Approaches:* one table, against a constant per control (`PROJECTION_DEFAULT`
    and 47 more beside `EPS`), which would bury the constants; against having
    `spec.py` copy defaults into the params, which would leave a template that
    is not a chart until Python has filled it.
    *What it costs:* a signal has no value until the chart's first run, so one
    set before that run is overwritten by it. The page never sets one that early;
    `docs/check_linked_views.mjs` did, and now runs a view once first.
    *A copy for the page:* Vega draws each input from its signal's value before
    that first run, and the run waits for the basemap. A review measured what
    that did in the page: on every open, resize and table filter, 30 of the 48
    controls showed a blank (a dropdown's first option, a slider's middle, a
    black swatch) for 85 to 478 ms, and for as long as the basemap took when it
    was slow. So `build_spec()` also writes each entry beside its control as the
    param's `value`. Vega-Lite accepts a value beside an expression and the
    expression wins, so the chart is unchanged and the table still decides; the
    copy is only what the input is drawn with. The template itself carries none.
    After the change no frame showed a control off its value through an open, a
    resize, a filter and a rebuild with the basemap held back 3 s.
    *Left as they were:* the four params that are not controls and that
    `build_spec()` sets (`hist1_rule` to `hist3_rule`, `PLOT_WIDTH`), and each
    view's width.
    *How it was checked:* the template before and after draws the same SVG under
    eleven control settings in headless Vega; in the browser all 48 controls show
    what the table says as the page opens, and eight moved by hand keep their
    place through a rebuild forced by a resize; the headless, layout, brush and
    bin checks pass.
32. **What a review of items 28 to 31 found.** Four reviewers, each finding
    re-tried by a second; eight findings stood and two were set aside as taste.
    - *Controls drawn at blanks on every rebuild.* New with item 31, and fixed
      there: see "A copy for the page".
    - *Places stored against a stage that had moved.* Older than these items,
      but the heatmap's contrast strip and the taller Colours block inherit it.
      `chart_fit.js` took the stage's place, then stored the map's width, which
      rewraps the points' controls above the chart and moves the stage; every
      other view was then measured against where the stage had been. In a
      1280 px window every group but the map's stood 28 px too high until a
      control was moved, and after a resize from 1366 to 1000 px, 42 px too
      low. `place()` now measures everything before it stores anything.
      `docs/check_layout.mjs` compares each stored place with where its view
      stands on an untouched page, at 1280 px as well, and again after that
      resize. It had passed because moving any control stores the places
      afresh, and its four widths were not among the bad ones.
    - *"0" printed on "10,000".* The fault of item 28, reachable with a slider:
      at a contrast of 10^0.9 or 10 a colour legend's ticks are squeezed to the
      bottom of its bar, and Vega, thinning the labels, keeps the first and the
      last whether or not they fit. It needs a top round number well under the
      largest value, which felt reports have (0 to 14,818, ticked at 0, 5,000
      and 10,000). Both colour legends now leave out a label that is not the
      first and sits within `LEGEND_CROWD` (0.06 of the bar, 12 px) of its
      bottom, or is not the last and sits that near its top (the second half
      was not what the expression said, and 0.06 was too little: see item 34).
      At the top of the
      slider that legend reads "0" alone. The headless check gives one quake
      14,818 felt reports and tries each of the twelve variables at each of the
      slider's 21 steps on both legends.
    - *A colour legend's bar off a contrast of 1.* Vega draws the bar from the
      colours at the scale's round ticks, about fifteen of them evenly spaced in
      the variable, and blends straight between. A power scale bunches those at
      one end: by felt reports at a slider of -1, three quarters of the bar is
      one blend from blue to orange with no green or yellow in it, while cells
      are drawn green and yellow. The cells and the points are coloured
      correctly; the bar is wrong. The points' legend has had this since it had
      a contrast, and the heatmap's since item 30. Left for Jonathan to decide,
      and fixed in item 33.
    - *Three camera angles no test pinned,* and three docstrings left behind by
      items 29 and 31: fixed.
    - *Set aside:* a hue slider's 60 px track moves about 8 degrees per pixel
      under the mouse, so a drag cannot land on every hue; the arrow keys move
      one degree.
33. **Exact bars on the colour legends.** Jonathan: "Ideally all legends will be
    exact. What is necessary to fix this?", and then "Build it". Each of the two
    colour legends gets `encoding.gradient.fill`, a value whose expression is a
    linear gradient of 33 stops evenly spaced up the bar. A power scale puts the
    value v a share (v^e - lo^e) / (hi^e - lo^e) of the way up, so the stop a
    share f of the way up is coloured `scale(name, (lo^e + f (hi^e - lo^e))^(1/e))`,
    with lo and hi from `domain(name)` and e the legend's contrast. With the box
    ticked e is 0, which has no root; the bar is then the one colour the scale
    gives everything, as the marks are.
    *Measured,* headless, on 1,764 bars (both legends, each variable, the
    slider's 21 steps, a colour floor of 0.2 and 0, turbo and viridis), the
    worst channel of 255: Vega's own bar 221 from the scale between labels and
    39 at a label; 17 stops 13; 33 stops about 4 (4.3 on a finer measure, item
    34). Vega's bar at a contrast of 1
    is 4, so 33 stops are as good everywhere as it was at its best. In the
    browser on the live catalogue, by felt reports at a slider of -1, every
    cell and every point is within about 1 of a colour on its bar, where 41 of
    90 cells had been more than 40 from every colour on Vega's.
    *Approaches:* more of Vega's stops (`count` on the gradient), which stay
    evenly spaced in the variable, so a thousand still leave half the bar one
    blend at -1; a hidden second scale to draw the bar from, which needs a dummy
    encoding on a mark in each view; a linear scale with the contrast worked into
    the data, which is exact but leaves labels that are not round numbers even
    at the default. Written-out stops change nothing but the bar.
    *What it costs:* an expression of about 6,000 characters in each legend,
    which `tests/test_spec.py` regenerates and compares; and a dependence on
    the names Vega-Lite gives the scales, `color` and `heat_view_fill`, which
    the headless check reads the scales by, so a rename fails it. The form is
    `{"value": {"expr": ...}}`: Vega-Lite drops a `{"signal": ...}` there
    without a word.
    *Odd data:* with one quake, or a variable no quake has a value for, the
    scale has nothing to spread and gives every mark its middle colour. The bar
    is that colour. Vega's own bar showed the whole scheme there.
    *The other legends:* size, opacity, shape and "Quakes per cell" are symbol
    legends, one symbol for each labelled value, drawn through the scale the
    marks are drawn through. The headless check now reads that too: 420 symbols
    and every point and cell, across three pairs of variables, five slider
    steps and two floors. A quake with no alert is not a fifth shape: the
    loader fills a blank alert in as green.
    *A limit no bar removes:* points and cells are translucent, so on screen
    each is its scale's colour over what is behind it, and the points' bar is
    drawn at 0.7.
    *How it was checked:* the headless check takes what a bar should show from
    Vega, not from the formula above: the running scale's colour at each
    label's value, the scale held at a contrast of 1 between labels, and every
    mark's own fill against that scale. It failed at 221 and 222 before the
    change. The layout check reads the gradient the browser drew.
    *The browser helper:* after a restart of the machine headless Chrome loaded
    no page at all. It was waiting on D-Bus for a system keyring that never
    answered; `docs/cdp.mjs` now starts it with `--password-store=basic`.
34. **What a review of item 33 and of item 32's three fixes found.** Four
    reviewers, each finding re-tried by a second; nine stood.
    - *A scale that starts a hair below zero.* New with item 33. A variable
      that runs below zero is shifted to start at zero, by its least value
      rounded down to its leading digit. Rounding -0.060000000000000005 down
      gives -0.06, a hair above it, so the scale started at -7e-18, which has
      no root, and every stop of the bar was no colour; a browser painted the
      bar black. No value in the catalogue does it, and 18 million tried values
      found none but ones planted a float step from a round number. The four
      shifts are now `min(floor, rounded)`, never above the least value.
    - *4.3, not 4.* Measured every 2,000,000th of the bar, 33 stops are 4.28 of
      255 out at worst, on turbo with the colour floor at 0, over 0.04% of the
      bar's length and at no pixel's centre; every other scheme and floor is
      under 3.6. The headless check measured 201 places and allowed 6, which a
      bar of 29 or 31 stops passed. It now measures 1,001 and allows 4.5.
    - *Slower slider steps after long play.* Not fixed. Vega's SVG renderer
      adds a gradient to the chart's `<defs>` each time a bar is redrawn and
      rewrites all of them at every render, until the chart is rebuilt by a
      resize or a table filter. That was so before; a bar now has 33 stops
      where it had about 17, so the cost grows faster. On the live page a
      slider step took 1.02 times what it did after 80 moves and 1.19 times
      after 640. Fewer stops would buy that back at the price of the bar:
      17 stops are 13 of 255 out.
    - *Two labels still touching.* Older than item 32, and its rule did not
      reach it. The label at the very bottom of a bar stands on its tick, 5 px
      higher than one centred on it, so a second label 6 to 8% of the way up
      met it: "3" resting on "0" by MMI with the table filtered. `LEGEND_CROWD`
      became 0.085, 17 px, which left out labels that had room (item 35
      replaces it). The headless check compared the labels' anchors and
      missed it; it now compares their boxes, and has a second top value,
      13,240, that put "10,000" at 6% of the bar.
    - *The rule's second half.* Item 32 says a label is also left out when it
      "is not the last and sits that near its top". The expression was
      `datum.index < 1`, and `datum.index` counts labels from 0, so it meant
      the first label, and matched nothing in 882 settings. It is removed, and
      nothing replaces it. (The reason first given here, that Vega's thinning
      always has three labels to work on at the top, was wrong; item 35 gives
      the right one.)
    - *"Infinity" printed on "-Infinity".* Older than these items. With no
      quake on the side of the globe that faces the reader nothing is coloured,
      the points' colour scale has no range, and Vega labels its two ends, on
      one spot at the middle of a black bar. A label that is not a number is
      now left out, and a bar whose scale has no range is transparent: the
      legend is its title alone.
    - *A chart 2,793 px wide in a 1,026 px well.* Older than these items. A new
      chart is on the page for a moment as an empty svg 20 px square. A window
      dragged narrower in steps 300 ms apart sends a resize into that moment;
      `chart_fit.js` measured the empty svg against the last chart's plots and
      asked for plots wider than the window, and after a few such steps the
      chart stayed that wide, with its right edge stored at 20 px, until the
      next resize. Reviewers saw it in 2 of 12 and 7 of 8 tries. The script now
      measures nothing until the map's plot is drawn, and takes no measurement
      in which the chart is not wider than its plots. The layout check asks for
      a fit over an empty svg outright, which failed before the change, and
      drags a window; ten further drags left the chart inside its well.
    - *Not fixed: a control moved while a new chart is on its way.* Older than
      these items. The request for a chart carries the controls as they stood
      when it was sent, and dash-vega-components reports a move up to 250 ms
      late. A control moved in that window is put back by the new chart, and
      the page still reports the lost move, so the next rebuild, minutes later,
      applies it with nobody touching anything. It needs the page to hold a
      move made in flight and reapply it, which is a change of its own.
35. **What a re-check of item 34 found.** (Its label rule was replaced in item
    38.) Two reviewers attacked item 34's
    label rule and its change to `chart_fit.js`, each finding re-tried by a
    second; six stood, one was judged taste.
    - *Labels left out with room.* New with item 34. A share of the bar can be
      right only for one of the two places Vega puts the first label: standing
      on the bar's bottom when its round number is the bottom of the range,
      centred on its tick otherwise, 5 px lower. 0.085 was sized for the first;
      in the second it left out labels with up to 6.8 px between them and the
      first label. On the live catalogue, points by Significance at a slider of
      1 read "200" alone where "600" had stood 4.5 px clear. Over the
      reviewers' 22 sets of rows, 276 of 9,240 settings lost a label; on the
      live page, 11 of 420. The rule now works out where Vega puts the first
      label and leaves a label out only when it would come within `LEGEND_GAP`
      (1 px) of it. Vega labels a bar at the round numbers d3 picks for the
      scale's range, about four on a 200 px bar, and at the range's two ends
      when that gives fewer than three; the params `colourTick*` and
      `heatColourTick*` take d3-array's `tickSpec` operation for operation
      (all but the power of ten, item 36 found: Vega's expressions cannot take
      it as d3 does), and
      `colourFirstLabel` and `heatColourFirstLabel` say where the first label
      stands. A fuzz of 66,869 ranges, at and beside every power of ten and
      run on the params as committed, matched d3 to the last bit in every one,
      the two ranges with no span included.
      `LEGEND_BAR` (200 px), `LEGEND_LABEL` (10 px) and `LEGEND_GAP` replace
      `LEGEND_CROWD`. The headless check holds the worked-out place to the
      label Vega draws in every setting it tries, with the globe turned and
      new rows given, and fails a label left out with room as it fails two
      that overlap; it failed 77 times on item 34's rule.
      *Measured* with the reviewers' own harness, against item 33's 0.06 rule:
      slider 0 the same in all 462 settings; no overlap in 9,240, where 0.06
      left 5; 39 labels left out, each with 0.04 to 0.96 px of room, which a
      browser's text box, 1 px taller than Vega's, closes. Over 12,071 ranges
      and 439,509 legend settings: no overlap, none left out with room, the
      first label's place right in every one. On the live page, swept beside
      item 33's page on the same 3,231 quakes: no label it showed clear is
      missing (item 34 lost one in 11 settings), slider 0 is the same, and its
      one overlap at the bottom of a bar is gone; the three filtered cases
      that overlapped under 0.06 are clear.
    - *The reason given for the top of a bar.* Item 34 said Vega's thinning
      always has three labels to work on there. It does not: with fewer than
      three round numbers Vega labels the range's two ends instead, at the
      bar's bottom and top, and that is what keeps a two-label bar apart. With
      three or more, its thinning keeps any two apart but the first and the
      last.
    - *Taste, left:* at a slider of -0.6 two pairs of labels near the top of a
      bar are 0.6 and 0.8 px apart in Vega's boxes, so 0.2 and 0.4 px into each
      other in a browser's, with no ink touching. Vega's thinning leaves them;
      its `labelSeparation` would change which labels show at ordinary
      settings.
    - *Not fixed, older than items 33 and 34, and raised as tasks of their
      own:*
      - A rebuilt chart whose signals are the same as the last chart's gets no
        `fit()` call, because Dash runs no callback for an unchanged prop: with
        all three histograms by felt reports, a small change to a magnitude
        filter left the chart 14 px short of its well, or 10 px over it, with
        the controls over it 12 px off their views. The next control move then
        asked for a new spec, which cleared a brush.
      - With two basemaps arriving out of order, `fit()` measured a drawn chart
        against another chart's `PLOT_WIDTH` and once left the chart 84 px
        wider than its room. Seen only with each basemap fetch held back by a
        random 150 to 1,050 ms; the browser caches the basemap after its first
        fetch.
      - A variable below zero is shifted by its least value rounded down at its
        own size, so after a filter leaves a small least value its legend's
        labels are not round (latitude 16, 36, 56, 76 from -3.6), and a shift
        one float step below a round least value drops the label at the bar's
        foot. What the shift should be is a design question: rounding it to the
        labels' step would make them round but move where a contrast is
        measured from.
36. **What a re-check of item 35 found.** (The rule was replaced in item 38.)
    One reviewer attacked item 35's
    rule and a second re-tried each finding; all four stood, two older than
    item 35 and two new with it. None shows on the page with the catalogue's
    rows.
    - *Fixed: where the first label stands with a "No contrast" box ticked.*
      New with item 35, and nothing drawn depended on it. The box makes the
      power 0, and anything raised to 0 is 1, so d3 puts every value at the
      middle of the bar and Vega every label there, while the template shows
      none. `colourFirstLabel` and `heatColourFirstLabel` came out 0 over 0
      there, NaN, and 0 on rows with too few round numbers, where Vega labels
      the range's two ends. Each is now 0.5 whenever the range's two ends are
      equal once raised to the contrast, as in d3, and that is asked before the
      two-ends case. The headless check now ticks each box, on its usual rows
      and on felt reports of 1 and 14 alone, a range d3 steps by 5, giving only
      5 and 10, so that Vega labels its two ends; it failed all 48 of those
      settings before the fix. The reviewers' fuzz of the params (911,442
      pairs of range and contrast) and their run of the page bundle's own tick
      code (858,752) had differed from d3 in 10 and 189 pairs, every one with
      the two ends' powers equal; both now differ in none, as does the first
      with a power of 0 added (954,844), and item 35's 66,869 ranges still
      match.
    - *Left, out of the catalogue's reach.* Measured for every variable
      either picker offers, on the page's default query (3,237 quakes) and on
      the week of the Tohoku quake (2,271):
      - *Two values a few float steps apart.* Older than item 35. When a
        range's spread is about 2e-16 of its size, as with felt reports of
        1e7 and 1e7 + 2e-9, d3's round numbers repeat, Vega keeps one label
        for each value, and none is label 0. The bottom label is then left out
        though it has room. At sliders of -0.9 to -0.5, where the two ends'
        powers are equal, two labels printed on one spot; since the fix above,
        neither shows there. It needs a range whose low end is at least 1.4e15
        times its spread; in the catalogue the most is 8e7, for depth.
      - *A tie at exactly `LEGEND_GAP`.* Older. The rule puts a label's height
        on the bar at its share times 200, measured up from the bottom; Vega
        puts it at one less its share, times 200, measured down from the top.
        The two can round one float step apart, and at exactly 1 px of room
        the label is left out. At a slider of 0 labels after the first stand
        more than 31 px apart, so it cannot happen there; at other contrasts
        it needs a one-step coincidence. The 40 ties the reviewers found all
        went one way: a label left out with exactly 1 px, none shown with less.
      - *Spans of about 4e23 and up.* New with item 35. The params take the
        power of ten as `floor(log(step) / LN10)`, d3 as
        `Math.floor(Math.log10(step))`, and Vega's expressions have no `log10`.
        The two differ by one at some steps beside a power of ten, and d3's
        factor makes up the difference only up to 10^22; at the small end it
        needs steps under about 1e-21. The catalogue's largest span is 2.6e9,
        the default month's times in milliseconds (the catalogue's 126 years
        would be 4e12), and its smallest gap is 1.8e-9.
    - *The check's blind spots, left.* `ruled()` says nothing when no label
      has index 0, as with repeated round numbers. It reads `LEGEND_GAP` from
      the spec it checks, so the unit tests, which pin it, are what catch a
      changed gap. And its branch for a label at the bar's very top decided
      nothing in any setting tried: no first label stood above 0.896 of the
      bar where that branch needs 0.92. It stays, as Vega's own rule for that
      place.
    - *Sound:* the whole template on two long-lived views over about 90 sets
      of rows (some 13,200 legend states, and the same as a fresh view in 407
      of 407 comparisons); the live page moved through its own controls
      (1,322 legend states, each the same to the bit as Vega run headless on
      the page's spec and signals); and 21 deliberate changes to the rule,
      each failing the unit tests, and 16 of the 20 put through the check
      failing that too.
37. **Nine stops on each colour bar.** Jonathan, given item 34's cost of long
    slider sessions: "Use 17 stops"; then "What is the minimum number of color
    stops to create a useful approximation of the true color scale?"; then,
    shown the answer, "Use 9 stops."
    - *Why the error does not move with the contrast.* Each stop stands at a
      share f of the bar and is coloured by the scale at the value standing
      there, and a power scale puts that value at the scheme's point
      floor + f (1 - floor). So a bar is as far from its scale at one contrast
      as at another, and how far depends only on the scheme, the colour floor
      and the number of stops. Vega draws magma, inferno, plasma and viridis
      as straight blends between 31 fixed colours, and cividis and turbo
      between 64; no number of stops gets closer than those blends.
    - *The answer given.* Worked out from Vega's own schemes, every quarter
      pixel of the 200 px bar, over colour floors 0 to 0.5. The worst
      CIEDE2000 difference, and how far a reader matching a mark's colour to
      the bar lands from its place: turbo, which swings through every hue,
      needs about twice the stops of the other five. At 9 stops, turbo 8.1
      and 7.0 px with the floor at 0, 1.7 and 2.5 px at the opening floor; the
      other five 3.3 and 4.5 px at worst. At 13, turbo 5.1 and 2.8 px; at 17,
      3.5 and 1.8 px. About 2 px is the floor 8-bit colour sets: cividis is 2 px
      off even with 33 stops.
    - *Measured in the check,* on 1,764 bars: 9 stops are 40.6 of 255 from the
      scale between labels and 40.8 at a label, both on turbo with the floor at
      0, near the bar's foot. `NEAR` is now 42; a copy of the template with 8
      stops measured 50.3 and 50.6 and failed it. In the browser, at felt
      reports and a slider of -1 on the opening floor and scheme, every point
      is within 5.8 of 255 of a colour on its bar and every cell within 4.6;
      the layout check allows 10, since 9 stops are within 8.6 of the scale
      there, worked out from Vega's own turbo (8.5 as the headless check
      measures a drawn bar). It told the template's bar from Vega's own by having 33 or more
      stops; Vega's own has 11 to 16, so it now asks that the stops stand
      evenly up the bar, which Vega's, at round numbers, do not.
    - *What it costs at the default contrast.* At a contrast of 1 Vega's own
      bar is closer than 9 stops: 6.6 of 255 against 8.5 on turbo at the
      opening floor, 6.2 against 12.0 on viridis, 31.1 against 40.6 on turbo
      with the floor at 0. Away from 1, Vega's own bar was up to 221 out.
    - *Not measured:* how much faster a long slider session now runs. Item 34
      found why it slows, each drawn bar's stops kept in the page until the
      chart is rebuilt, so 9 stops should slow it less than Vega's own 11 to
      16 did; no figure is given.
38. **At least three labels on each colour bar.** Jonathan: "I would also like
    there to be a minimum of 3 tick marks displayed so that the user has an
    idea of how the scale is distorted." Shown two ways (round numbers topped
    up where they fall short, or the bar's bottom, middle and top always),
    Jonathan chose "Round numbers, topped up", then approved the design below.
    - *The rule.* A colour legend's values are the round numbers Vega would
      have picked (d3's `ticks(lo, hi, 4)`, by the `Tick` params), or the
      range's two ends where that gives fewer than three, one value for a range
      of one, none without a range. From the bottom of the bar up, a label shows
      if its box clears the box of the last label shown below it by
      `LEGEND_GAP`, in Vega's own arithmetic: y = (1 - perc) * `LEGEND_BAR`, a
      label `LEGEND_LABEL` tall, stood on its tick at the foot, hung from it at
      the top, centred elsewhere. Where fewer than three show, the bar's middle
      and top are added and always show, and a round number shows only where it
      also clears the next of them above. The middle is the value halfway up,
      rounded to the fewest significant figures, one to four, of the printed
      value (value plus shift) that keep it inside the range and within
      `LEGEND_MID_SLACK` (0.1) of the bar's middle; a time to the nearest day
      under the same test; exact if none passes. The added labels print with
      `LEGEND_FORMAT`, `,.5~r`, or as a day.
    - *How.* `legend.values` is an expression, which Vega-Lite 5.20 hands Vega
      as a live signal, and `labelOverlap` is false. 47 params on the points'
      legend and 48 on the heatmap's, written from `colour_labels()` in the
      tests, which pin them string for string and in order. The first-label
      params of items 35 and 36 are gone.
    - *A spike first,* on a one-view chart: given values, Vega skips its
      two-ends fallback, so the template takes it; `datum.index` is a value's
      place in the list; equal values become one label, the later index
      winning, so a middle or top equal to a round number is simply that
      label; a NaN would print "NaN", so the list is cut to its length; and a
      decimal among round numbers prints at their precision, 7.83 as "8",
      which is why the added labels have a format of their own (`NUMBER_FORMAT`
      would print 14,822 as "1.482e+4").
    - *Measured* on the default query's 3,186 quakes, all 441 colour-legend
      settings: before, 79 showed fewer than three; after, every one shows
      three to six. 357 look as they did; 63 are topped up; 16 that showed two
      get a third round number from the new thinning alone (CDI, MMI, PAGER
      sig and DYFI sig at -1 and -0.9 read 0 · 2 · 4, not 0 · 6); 5 that showed
      three change (the heatmap by time at -1 to -0.6: a date more, or its last
      one swapped). The template's labels equal a separate simulation of the
      rule in all 441, at the same places to the bit in all but six, where the
      simulation's rounding gave 6.300000000000001 for the template's 6.3.
      Without the bottom of the bar, which was not asked for, no setting fell
      below three either.
    - *The check.* `ruled()` holds every label to the place and value the
      template worked out, to the bit; the shown boxes at least `LEGEND_GAP`
      apart; three or more wherever the range has a span; the rule run again
      on Vega's own labels, so that every label left out has a cause and every
      one due is shown; the middle and top added only when the round numbers
      alone show fewer than three, the middle within `LEGEND_MID_SLACK`, the top
      at the bar's top; the added labels reading their value to five figures,
      or a day; nothing with the box ticked. Over 1,437 legends with a range in
      1,323 settings, the fewest shown is three. A copy with the top-up off
      failed 307 settings showing one or two; a copy hiding labels with up to
      20 px of room failed 840 labels left out. A copy with Vega's thinning back
      on changed nothing, since the labels shown never overlap and blank ones
      are not thinned; `labelOverlap: false` stays as a guard.
    - *Where three cannot show:* a ticked box, where every value is one colour;
      no quake in view; a range of one value.
    - *Not guaranteed by construction:* where the top-up adds two labels, the
      third is a round number that survives. None failed on the catalogue's
      rows or the check's; a range whose round numbers all stand within a label
      of the bar's middle or top would show two, and the check fails if one
      does. Labelling the bar's bottom too would close it.
