# Earthquake Visualization Dashboard

[![CI](https://github.com/chernobylx/Earthquake-Visualization-Dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/chernobylx/Earthquake-Visualization-Dashboard/actions/workflows/ci.yml)

An interactive dashboard for exploring earthquake data from the
[USGS Earthquake Catalog API](https://earthquake.usgs.gov/fdsnws/event/1/), built with
[Dash](https://dash.plotly.com/) and [Vega-Lite](https://vega.github.io/vega-lite/).

Query the live USGS catalog by date, magnitude, significance, depth, and geographic
bounds, then explore what comes back through a linked set of views — a world map,
three brushable histograms, and a heatmap whose axes you choose. Every view shares the same
Vega-Lite selections, so a brush drawn on the map or any histogram filters all the
others.

**[Try the live dashboard](https://0be82526-8d32-4767-bbed-2b63946ff944.plotly.app/dashboard)** — hosted on Plotly Cloud, querying the USGS catalog in real time.

![Linked views over 1,892 M2.5+ earthquakes from the past 30 days: a gnomonic map centred on Africa, showing the quakes in view coloured by significance, time and magnitude histograms with the in-view counts drawn over grey totals, and a time-depth heatmap coloured by mean significance](docs/figures/dashboard.png)

## Features

- **Live data loading** — query the USGS FDSN event API through a validated parameter
  object, preview the match count before committing to a download, and browse the raw
  records in a sortable, filterable table.
- **Cross-filtered views** — the map, three histograms over variables you pick (they
  open on time, significance and MMI) and a heatmap share interval selections. Brush the map or any histogram and
  every other view narrows to match, drawn over grey bars that keep the unfiltered
  totals in view.
- **A chart that redraws as you move its controls** — fifteen projections with zoom,
  spin, tilt and roll; the variable behind each point's size, colour, opacity, shape and
  fill; the
  variable and bin count of each histogram, and whether each one's values and counts run
  on log scales; the heatmap's two axes and whether each is logarithmic, its grid, and the
  variable and statistic that colour a cell; the
  colour scale, and the colours of the canvas, water, land, borders and graticule (the water's
  and the land's each by a hue, a saturation and a lightness slider). These are the
  chart's own controls rather than the app's, so moving one redraws at once with no
  trip to the server. On the orthographic, gnomonic and stereographic projections the
  far side of the globe is hidden rather than drawn through. The map keeps every quake in
  an unseen layer of its own, so its scales and legends hold still as the globe turns; it
  draws only the quakes in view, and a brush on the map takes in only those. The
  histograms and the heatmap leave the far side out.
- **Every point identifies its event** — hover an earthquake for its place, its instant
  to the second in UTC, magnitude, depth, significance and coordinates to four
  decimals; click it to open its record on earthquake.usgs.gov in a new tab.
- **A dark, card-based interface** — a rail down the left side names the app and its two
  pages (a bar across the top in a window narrower than 1200 px), and the dashboard is
  laid out as Query, Loaded records, and Linked views cards.
  The Query card's banner shows the query window and how many events are loaded.

![The dashboard: a sticky header showing the query window and 1,892 loaded events, above the Query card's range sliders and buttons, the Loaded records table, and the Linked views card's projection, zoom, spin, tilt, roll and magnitude-bin controls](docs/figures/app-ui.png)

## Quick start

### With pixi (recommended)

Install [pixi](https://pixi.sh), then from the repository root:

```bash
pixi install
```

```bash
pixi run app
```

### With pip

Requires Python 3.11 or newer.

```bash
pip install -e ".[dev]"
```

```bash
python -m earthquake_dashboard.app
```

### Using the app

Open <http://127.0.0.1:8050>. The **Quick start** page walks through the workflow in six
steps; click **Launch dashboard →**, or **Dashboard** in the rail on the left, to reach the app. There:

1. Set your query in the **Query** card: date range, magnitude, significance, depth,
   latitude, and longitude. It opens on the last thirty days, read in UTC each time the
   page loads. Both dates count as 00:00 UTC, so the end bound sits on tomorrow — an end
   date of today would stop before today's events. Four more tiles reach further into the
   [USGS API](https://earthquake.usgs.gov/fdsnws/event/1/), each filter off until you set
   it:
   - **Near a point**: a latitude, a longitude and a radius in km. With the box, a quake
     must be in both. The circle reaches across the date line while the longitude slider
     spans the whole world; with a narrower box, USGS keeps only the circle's own side of
     the line.
   - **Felt and alerts**: a PAGER alert level or above, a minimum number of *Did You Feel
     It?* reports, and a range for the strongest shaking those reports describe (CDI).
     Each keeps only quakes USGS has rated that way, so on its whole range the intensity
     slider sends nothing. The table shows a blank alert as green and a blank intensity
     as 0, so "Green or above" leaves out quakes the table shows as green.
   - **Event**: the event type (earthquake, quarry blast, explosion and four more), whether
     a seismologist has reviewed it, a network, and a product USGS has published for it,
     such as a ShakeMap. A network brings its own solution for each quake: its
     magnitude, time, depth and coordinates, which can differ from those shown under Any
     (the place name stays the same). A quake USGS lists as M6.7 came back from the
     Pacific Tsunami Warning Center as M6.9, so a network can also let in quakes that Any
     leaves out.
   - **Results**: the order, and a limit. With a limit, a fetch takes the first that many in
     that order however many match: the 500 largest, say.
2. Click **Preview Count** to see how many events match, without downloading them.
   **Matching Events** empties as you click, so no earlier count stands there while USGS
   answers; Fetch Data empties it the same way. A query the API or the app would refuse
   says why there instead, such as a circle missing its radius.
3. Click **Fetch Data** to load the records into the **Loaded records** table. The
   **Linked views** chart draws itself from them; filtering the table narrows what it
   draws. After a fetch, **Matching Events** says how many match the query fetched, as
   Preview Count would, and a query that matches nothing empties the table and says "0
   events match". With no limit, more than 20,000 matches are refused: Matching Events
   says why, and the table keeps the rows it had.

The dashboard does step 3 for you when it opens: it arrives with the default query
already loaded and charted, so the steps above are for changing the query. To be polite
to USGS, the app remembers each answer for ten minutes and serves a repeat of the same
query from memory, so reloading the page or fetching an unchanged query costs USGS
nothing. A quake newer than that shows up once the ten minutes have passed.

The controls in the **Linked views** card belong to the chart itself and redraw it as you
move them. Each group sits by the view it changes: the points' over the map, and the
heatmap's beside them, over the heatmap, out to the chart's right edge; the camera's
directly under the map, so the map stays in view while they move; each histogram's
beside that histogram; and the colours' in the chart's bottom right corner. The
heatmap's stand in four columns as the points' do: each axis's picker over its bins and
its log box, the colour's picker over its statistic, its contrast and its "No contrast"
box, and the opacity's picker over its statistic and its contrast. With its controls up
there, the heatmap reaches 100 px past the map's foot, into the room they left: its axis
ends as far above the first histogram as each histogram's ends above the next. The map opens on the
naturalEarth1 projection at a zoom of 0.6, spun 180 degrees to centre the Pacific; spin
runs from 0 to 360. Spin and tilt each
have a minutes slider under their degrees, for aiming at high zoom; a bin slider always
sits directly under the selector for its axis, and a contrast slider under each of the
points' size, colour and opacity pickers. A contrast slider moves in powers of ten: it
reads from -1 to 1, for a contrast of 0.1 to 10. Size opens at 0.7, a contrast of 5;
colour at 0, a contrast of 1; and opacity at 0.4, a contrast of 2.5. Under
each is a "No contrast" box that overrides it: ticked, the contrast is 0 and every point
is drawn alike. Under the size and the opacity contrast is a floor slider, from 0 to 1: how
opaque the faintest point is, and how large the smallest is as a share of the largest
point's area. Opacity opens at 0.1 and size at 0.02. Colour has a floor too: the share of
its scheme left out at the dark end. It opens at 0, the whole scheme, and goes up to 1;
the heatmap's cells and the histograms' bars follow it. Size, colour and opacity take any numeric field but latitude and longitude; a
histogram or a heatmap axis takes time or any numeric field. A point's shape shows
`tsunami`, `alert` or `is_sig`. The chart opens with size by magnitude, colour by `sig`
on the turbo scale, opacity by `mmi`, shape by `alert` and fill by `is_sig`, on a pale map:
water at a hue of 230, saturation 100 and lightness 95, land at 200, 75 and 90. The fill picker takes
either kind: by `tsunami` or `is_sig` a point is filled where it is true and an outline
in the same colour where it is false; by a numeric field every point keeps its outline
and its fill runs from clear at the field's lowest value to solid at its highest. Two more
choices read no field: "Always" fills every point and "None" leaves every one an outline. A
point outside a brush turns grey, and the **Filtered opacity** slider, under the fill picker,
sets how much of its opacity it keeps: 0.15 until you move it, none at 0, so the points
outside vanish, and all of it at 1. Points outside a brush are drawn under those inside
it, so a grey point never covers one the brushes kept. The points' size, colour,
shape and opacity legends are stacked beside the map. Beside each histogram, a "Log X" box
bins its variable in sign(v) × log(1 + |v|), as a log heatmap axis does, so every bar
covers the same ratio of values and is as wide as the next; its axis takes the heatmap's
round ticks and labels both ends. A "Log counts" box puts the bars' heights on a log
scale. Log counts opens ticked and Log X unticked, and a time histogram ignores Log X.
A histogram's brush keeps its place when you change its
variable, its bin count or its Log X box. Each histogram opens with the number of bins the
[Freedman–Diaconis rule](https://en.wikipedia.org/wiki/Freedman%E2%80%93Diaconis_rule)
gives its variable, 100 at most: bins twice the interquartile range over the cube root
of the count wide. A new query or a table filter sets them again, except on a slider
you have moved. The map says how many earthquakes the filtered table holds,
and a heatmap cell names its ranges, its count and its colour's statistic on hover.
The heatmap is coloured by a variable of its own, any of the twelve an axis takes,
with its own legend under the count legend beside it. Or it is coloured by **Count**,
first in its colour picker: how many quakes each cell holds inside the brushes, on a
scale from 0 to the fullest cell with no brush, so a brush darkens the cells it thins
and leaves the legend alone; the statistic picker has nothing to do then. It opens on the maximum `sig` of
each cell, over MMI across and depth down, both on log axes, and at a contrast of -0.1. It shares the
points' colour scheme and floor, and no longer follows the points' colour picker. It has a
contrast slider and a "No contrast" box of its own, under its colour picker and statistic.
A cell's opacity has a picker, a statistic and a contrast slider of its own too. It opens
on **Count**, the opacity the heatmap had before: how many quakes a cell holds, from 0.3
at the fewest any cell holds to 0.8 at the most. Or it is a statistic of any of the
twelve variables, on a scale over that variable's whole range, so a brush does not
rescale it. The grey cells take the same statistic over every quake and the coloured
ones over those inside the brushes, on the one scale; a cell none of whose quakes has
the variable stays, at the faintest, and its tooltip says "none".
A box for each of its axes bins that axis evenly in sign(v) × log(1 + |v|) instead of
in v, which spreads out a variable crowded near zero, such as depth or felt reports,
and still has a place for zeros and for depths, which the chart holds as negatives.
A log axis has round ticks -- 0, then 1, 2 and 5 times each power of ten, either side
of zero -- unless fewer than three of those lie in its range, as for magnitude from
2.5 to 7.5, when it has six evenly spaced ticks labelled with the values they stand
at; a time axis ignores its box. Every heatmap axis, log, linear or time, labels both
ends of its range with the range's own first and last values, as does a histogram's
with Log X; a tick too near an end to be read beside that label is left bare, with its
grid line.

The chart is drawn as wide as the table, and its histograms as wide as the room left
beside them by their controls and the colours. Vega-Lite cannot size a concatenated chart
to its container, so the page measures the room and the server writes the widths into the
spec: the first chart is drawn from a guess and redrawn once to fit, and a window resize
redraws it again. Like any new spec, that clears the brushes, so a control never causes
one. Nor does a control move a plot: the legends and the heatmap's axis have room set
aside, so the histograms and the heatmap stay where they were drawn whatever a picker
does to a legend.

New rows from the table rebuild the chart, which clears any brushes but keeps every
control where you left it; sorting the table changes nothing the chart draws, so it
leaves it alone. The Query card's banner mirrors the query's date range and the number of events loaded — or
matching, after a preview.

**Clear Table** empties the table and resets the count. Set `DASH_DEBUG=1` to start the app
with Dash's debug tooling enabled.

**Save as HTML**, under **Export** in the Linked views card, saves the chart as one page,
`earthquakes-YYYY-MM-DD-HHMM.html` (the time in UTC), that draws when double-clicked. It
holds the rows the table shows, inside the chart's spec: a page opened from disk cannot
read a file beside it. Only the map's controls work in it, above the chart and lined up
with the map: projection, zoom, spin, tilt and roll. Every other control is fixed where it
was when the page was saved, each histogram's bins as drawn. The heatmap stands beside the
map and the histograms, as tall as they are together. With its controls above the chart, the
map grows down into the room they take under it on the dashboard, a third taller, and the
world grows with it, in its middle: Zoom reads what it read on the dashboard and draws the
world a third larger. The first histogram stands where it does on the dashboard, clear of
the map's legends, and no histogram is wider than the map, so none reaches the heatmap's
axis. Its brushes and tooltips work as on the
dashboard; it opens with no brush. It loads Vega, Vega-Lite and vega-embed from jsDelivr, the
versions the dashboard draws with, and its basemap as the dashboard does, so it needs an
internet connection. The file's only styling places the map's controls, and a line of its
script reads where the map was drawn, since the histograms' axes decide how far in it
stands. As the page draws, vega-embed and its tooltips add their own stylesheets, as on the
dashboard.

## The marimo front-end

The same `DataLoader` also drives a [marimo](https://marimo.io) notebook under `apps/`.
Its chart is a different one: the Altair figure built by `DataVisualizer`. It has pickers
of its own for the same things, and unlike the Dash chart it takes any number of filter
histograms over any numeric column; moving one rebuilds the figure in Python. The Dash app
draws the hand-written spec instead:

```bash
pixi run -e alt marimo-app      # read-only app mode
pixi run -e alt marimo-edit     # the same notebook, editable
```

[![Open in molab](https://marimo.io/molab-shield.svg)](https://molab.marimo.io/github/chernobylx/Earthquake-Visualization-Dashboard/blob/main/apps/marimo_app.py)

The marimo notebook also runs in the cloud with no checkout: the badge opens it in
[molab](https://molab.marimo.io), which builds its environment from the inline script
metadata at the top of the file.

![The marimo front-end: the same map, histograms and heatmap under marimo's grid layout, with the loaded frame in a sortable table and the chart controls above it](docs/figures/marimo-app.png)

marimo differs from Dash in two ways worth knowing. Its cells are reactive, so the
controls take effect without an Apply step — except the fetch and the chart, which stay
behind **Fetch data** and **Render chart** so a slider drag does not re-query USGS or
re-encode thousands of rows per frame. And the loaded frame sits in `mo.ui.dataframe`,
whose filters narrow what the chart sees.

It renders dark, like the Dash app. The theme lives in the inline script metadata at the top
of the notebook rather than in `pyproject.toml`, because molab fetches only that one file and
would never see a project-level setting. `marimo.App()` takes no theme argument and silently
ignores one.

The task names deliberately differ from the `marimo` executable: a pixi task named `marimo`
would shadow the binary, and extra arguments would then get appended to the task's own
command and silently produce a mangled invocation.

The marimo tasks pass `--no-sandbox`, and that flag is load-bearing. The notebook's inline
script metadata installs `earthquake-dashboard` **from git** so molab — which mirrors the
single `.py` file and nothing around it — can resolve the package. `marimo run` honours that
metadata by re-executing itself under `uv run --isolated`, which serves whatever `main`
holds and never imports `src/`. Testing a local fix against that server shows the old
behaviour: the map-brush fix below reached Dash, on the editable install, and appeared to do
nothing in marimo until the flag went in. `tests/test_front_end_tasks.py` fails if it is
dropped.

marimo also serves the chart's data as a CSV URL rather than inlining it, which is a payload
win but costs the types: Vega infers nothing from a CSV without an explicit `format.parse`,
and Vega-Lite supplies one only for fields it encodes itself. The heatmap converts time with
its own `toDate()` calculate, so its stream got no parse at all and every column arrived as
text — brushing the time histogram then compared an ISO string against the selection's epoch
milliseconds, coerced to `NaN`, dropped every row and emptied the heatmap, while `max(mag)`
was a lexicographic maximum over strings. The notebook now wraps marimo's transformer and
declares `vega_parse()`, the parse map implied by `COL_TYPES`. Dash never saw either bug
because it inlines the frame as typed JSON.

## The data

Records come from the USGS FDSN event API on demand and are never committed; anything
written under `data/` is gitignored. Each loaded event carries these fields, and the
loader enforces their types before the visualizer will accept a frame:

| Field | Type | Meaning |
|---|---|---|
| `place` | string | Human-readable location description |
| `time` | datetime (UTC) | When the event occurred |
| `lat` / `lon` | float | Geographic coordinates |
| `depth` | float | Depth below the surface, in km |
| `mag` | float | Magnitude |
| `sig` | int | USGS significance score |
| `tsunami` | bool | Whether a tsunami was generated |
| `cdi` | float | Community Decimal Intensity (reported shaking). A blank one takes `mmi`, which is on the same scale, or is 0 where USGS sent neither. Its titles read "CDI (or MMI)" |
| `alert` | string | PAGER alert level: green, yellow, orange, or red. A blank one is filled in as green |
| `felt` | int | "Did You Feel It?" reports received; 0 where USGS has none |
| `mmi` | float | Modified Mercalli Intensity (instrumental shaking). A blank one takes `cdi`, which is on the same scale, or is 0 where USGS sent neither. Its titles read "MMI (or CDI)" |
| `mag_sig` | float | The magnitude part of `sig`: `mag² × 100 / 6.5`, to the nearest whole number |
| `pager_sig` | float | The alert part of `sig`: red 2000, orange 1000, yellow 650, green 0 |
| `dyfi_sig` | float | The felt-report part of `sig`: `sig` less the larger of `mag_sig` and `pager_sig`, and never less than 0 |
| `is_sig` | bool | Whether `sig` is above 600 |
| `url` | string | The event's page on earthquake.usgs.gov, which the map links each point to |

USGS scores a quake as the larger of a magnitude part and an alert part, plus a part for
felt reports ([its own account](https://earthquake.usgs.gov/earthquakes/browse/significant.php));
`mag_sig`, `pager_sig` and `dyfi_sig` work those back out. That page gives a yellow alert
as 500, but the scores in the feed are built with 650, which is what the loader uses. `dyfi_sig` is taken from the
rounded `mag_sig`, so it is a whole number as well. USGS sets some scores by hand: the
M6.8 Kumamoto earthquake of July 2026 has a red alert and a `sig` of 723, fixed by a
separate significance record. Such a score is below its own alert part, so `dyfi_sig`
is held at 0 and not left far below it.

A single request is capped at 20,000 records by the API. With no limit set, a fetch
counts first and refuses more than that, rather than keep the first 20,000 in the
order chosen; with a limit, it takes that many in that order.

## Known limitations

**Every view of the chart must read one dataset, or the map brush stops working.** Dragging
on the globe cross-filters the heatmap and the histograms, the same as brushing a histogram
does — but it gets there by a different route, and that route is fragile in a way the spec
will not warn you about.

The map's marks are placed by `longitude`/`latitude` through a projection, so a Vega-Lite
interval selection has no invertible scale to project onto: it compiles with neither
`encodings` nor `fields`, whichever way you ask for them. Vega-Lite therefore compiles the
map brush to `vlSelectionIdTest` — an identity match on Vega's internal `_vgsid_` row ids —
rather than to a range test on `lon`/`lat`. Vega hands out those ids from a single global
counter shared across datasets, so two datasets hold *disjoint* id ranges: in a broken build
the map's quakes ran 179–3528 while the heatmap's stream had no ids at all. The match then
fails for every row and the heatmap empties the instant you brush the globe.

It works as long as every view descends from the same identified dataset. In the Dash
app's spec every quake layer reads the one named `eq` dataset that Python fills;
`test_every_quake_layer_reads_the_one_shared_dataset` fails if a layer gains a source of its
own, which is how the heatmap first arrived, fetching a test file by URL. In marimo the
Altair chart had the same problem from another direction: its transformer mints a fresh
virtual file each time it runs, `create_chart` builds one `alt.Chart` per view, and the
eight views of one figure ended up on eight different URLs and eight separate source nodes.
The notebook now hands back one URL per distinct frame, so they share a source, and
`test_the_heatmap_and_the_map_read_the_same_dataset` guards it. Either way the symptom of
losing it is a silently empty view, not a bad spec.

**A quake with no value for the colour variable is grey.** USGS occasionally lists a quake
with no depth or no magnitude. Colour by that variable and the map draws the quake grey;
the histograms count it in their grey totals but not in their coloured bars, so a coloured
bar can stand shorter than its total with nothing brushed. A quake with no value for the
size or opacity variable is drawn at the bottom of that scale.

**A colour legend's bar is filled from stops written out in the template.** Vega fills a
bar from the scale's colours at about fifteen round values of the variable and blends
between them. A contrast slider moved far from 0 bunches those values at one end, and most
of the bar became one blend that lacked colours the points or the cells were drawn in: up
to 221 of 255 out in one channel. So each of the two colour legends carries 17 stops of its
own, evenly spaced up the bar, each the scale's colour for the value that stands there.
Spaced so, a bar is as close to its scale at one contrast as at any other. The chart opens
on turbo from a floor of 0, where the scheme's dark end bends fastest; there 17 stops are
within 5.1 of 255 of the scale in its worst channel, and 9, the count until the chart
opened there, were 16.6 out (7.9 from the old floor of 0.2). 33 stops were within 3 of 255, but each bar
drawn adds its stops to the page until the chart is rebuilt, so long sessions at the
sliders slowed with them. The
stops ask for the scales by the names Vega-Lite gives them, `color` and `heat_view_fill`;
`docs/check_linked_views.mjs` fails if either changes.

**A colour legend shows at least three labels, so a reader can see how a contrast bends
the scale.** A strong contrast squeezes a bar's round numbers to one end, and Vega's own
thinning, which keeps every other label and the last, left as few as one: felt reports at a
slider of 1 read "0" alone. So each colour legend is given its values and thins its own
labels. Its values are the round numbers Vega would have picked, by d3's own rule, or the
range's two ends where that gives fewer than three. From the bottom of the bar up, a label
shows if it clears the one below it by 1 px. Where fewer than three show, the bar also
labels its middle and its top: felt reports at a slider of 1 read 0 · 14,000 · 14,822. The
middle is the value halfway up the bar, rounded to as few figures as keep it within a tenth
of the bar of the middle (a time to the day), and the two added labels read to five
significant figures. Three cannot show with a "No contrast" box ticked, when every value is
one colour and the bar is left bare; with no quake on the side of the globe in view, when
the points' colour legend is a title alone; or on a range of one value, which has one label. The size, opacity, shape and count legends are symbols, one for
each labelled value, drawn through the scale the marks are drawn through, and the same
check reads that.
A point or a cell is translucent, so on screen it is its scale's colour over whatever is
behind it; a legend shows the scale's colour.

## Architecture

The code is a small installable package under `src/earthquake_dashboard/`, in three
layers:

| Module | Responsibility |
|---|---|
| `data_loader.py` | `RequestParams`, a validated dataclass mirroring the USGS query parameters, and `DataLoader`, which counts, queries, and preprocesses against the live API and returns a typed GeoDataFrame |
| `spec.py` + `specs/linked_views.vl.json` | The Dash app's chart: a hand-written Vega-Lite template, and `build_spec`, which inlines the table's rows as its `eq` dataset — times as UTC epoch milliseconds, which its own date expressions need — and carries every control's value over from the last view. The numbers the chart was tuned with (its tolerance, formats, tick target and the like) are named constants in the template's `config.params` Where each control opens is there too, in one table, `DEFAULTS`: change an entry to change how the chart opens. |
| `visualizer.py` | `DataVisualizer` checks the input frame's columns and dtypes, then composes the marimo notebook's Altair chart: world map plus earthquake layer, per-variable histogram selectors, and a heatmap, all wired through shared selections |
| `app.py` + `pages/` | The multi-page Dash app — layout, widgets, and the callbacks connecting the query and the table to the chart |

Keeping the API client and the chart factory out of the Dash layer means both can be
exercised directly by the test suite, without standing up a server.

## Project structure

| Path | Purpose |
|---|---|
| `src/earthquake_dashboard/` | Installable package: API client, chart factory, Dash app, and `export.py`, which saves the chart as a page of its own |
| `src/earthquake_dashboard/specs/` | `linked_views.vl.json`, the Dash app's chart |
| `src/earthquake_dashboard/pages/` | `index.py` (the Quick start guide, at `/`) and `dashboard.py` (the Query, Loaded records, and Linked views cards, at `/dashboard`) |
| `src/earthquake_dashboard/assets/` | `styles.css`, the interface's palette and component styling; `backdrop.js`, the animated background; and `chart_fit.js`, which measures the room the chart has |
| `tests/` | pytest suite |
| `notebooks/` | `eq-dashboard.ipynb`, the self-contained ipywidgets prototype this dashboard grew out of |
| `apps/` | `marimo_app.py`, the marimo front-end over the same two classes |
| `apps/layouts/` | `marimo_app.grid.json`, the grid layout marimo reads in app mode — one entry per cell, in source order |
| `docs/figures/` | Images used in this README |
| `docs/make_figures.mjs` / `docs/make_marimo_figure.mjs` | Regenerate those images by driving the running apps with headless Chrome |
| `docs/cdp.mjs` | The DevTools Protocol client both figure scripts share |
| `docs/check_linked_views.mjs` | Runs the Dash chart's spec headlessly under the Vega versions it ships to, and fails if a control or a brush stops working |
| `docs/check_layout.mjs` | Loads the running app in headless Chrome and fails if a group of controls laid over the chart covers another, covers a plot, or leaves the chart, or if the points' or the heatmap's controls above the chart are out of their columns, reach over the chart, or the heatmap's do not stand beside the points' out to the chart's right edge |
| `docs/check_brush.mjs` | Loads the running app in headless Chrome, drags the mouse over the map and then a histogram, and fails if the points left coloured are not the ones inside the box, or if a brush empties another view |
| `docs/check_export.mjs` | Saves the chart as two pages from synthetic rows, as from 1920 and 1440 px windows, opens each from disk in headless Chrome, and fails unless it draws with no warning, only the map's controls, above the chart and lined up with the map, the map grown into the room they leave, with the globe grown as much and in its middle, the heatmap as tall as the map and the histograms, nothing over the map's legends or any axis, and no axis label hidden |
| `docs/check_bins.mjs` | Loads the running app in headless Chrome and fails if a histogram does not open with the Freedman–Diaconis rule's bins, or a bin slider moved by hand is not kept through a redraw |
| `scripts/bundle_plotly.py` | Flattens the package into a Plotly Cloud upload bundle (`pixi run bundle`) |
| `scripts/embed_layout.py` | Re-embeds the marimo grid layout into the notebook (`pixi run layout`) |
| `pixi.toml` / `pyproject.toml` | Environment, packaging, and tool configuration |

## Development

```bash
pixi run check
```

That runs lint and tests together; `pixi run lint`, `pixi run format`, and
`pixi run test` run [ruff](https://docs.astral.sh/ruff/) check, ruff format, and pytest
individually.

The suite covers request-parameter validation, the DataFrame contract `DataVisualizer`
enforces, and live count/query/preprocess round trips against the real API. The live
tests skip themselves when USGS is unreachable, and assert relationships rather than
fixed record counts — the catalog is revised over time, so pinning an exact number for
a historical window makes the suite fail for reasons that have nothing to do with the
code.

CI runs the same lint and tests on Python 3.11 and 3.12. It lints `src` and `tests`,
while `pixi run lint` also covers `apps` and `scripts` — a reason to run the pixi task
locally before pushing front-end or tooling changes.

### Regenerating the README figures

The figures under `docs/figures/` are captured from the real app rather than hand-cropped.
Start the app, then drive it with headless Chrome:

```bash
export CHROME="/c/Program Files/Google/Chrome/Application/chrome.exe"
pixi run app                      # in one shell
node docs/make_figures.mjs        # dashboard.png and app-ui.png
```

It loads a query, clicks Preview Count and Fetch Data, waits for the chart to draw
itself, and writes both PNGs. `MIN_MAG`, `BASE`, and `OUTDIR` override the defaults. Node 22+ only — no npm install, it uses the built-in WebSocket to speak CDP.

The marimo figure comes from its own script, because that app has to be clicked through
rather than waited on, and its widgets live in shadow roots:

```bash
pixi run -e alt marimo-app        # in one shell
node docs/make_marimo_figure.mjs  # marimo-app.png
```

`CHROME` can be any Chrome or Chromium binary. Under WSL, point it at a Linux build
rather than the Windows one — Windows Chrome's debugging port is not reachable across
the WSL network boundary, so the script cannot attach to it.

## Deployment

The dashboard is hosted on [Plotly Cloud](https://plotly.com/) at
<https://0be82526-8d32-4767-bbed-2b63946ff944.plotly.app/>, running Altair 5.5 on
Python 3.13. That version matters: `altair` is pinned to `>=5,<6` here because Altair 6
emits Vega-Lite v6 specs, while the renderer bundled with `dash-vega-components` speaks
Vega-Lite v5. Unpinned, the chart still renders but the browser warns about the
mismatch and falls back to best-effort handling of anything v6-specific.

The deployed copy is the same code as `src/earthquake_dashboard/`, flattened
(`app2.py`, `DataLoader.py`, `DataVisualizer.py`, `pages/`) to suit the platform, with
its conda environment captured in a `Viz.yaml` export.

### Bundling for upload

The Cloud UI takes a folder of app files, not a `src`-layout package. Whatever you
upload is what lands on `sys.path`, and Plotly Cloud installs your dependencies but not
your project — so `from earthquake_dashboard.data_loader import ...` has nothing to
resolve against. `pixi run bundle` builds the flattened copy for you:

```bash
pixi run bundle
```

It hoists the package contents to the bundle root, rewrites those imports to plain
module imports, writes a `requirements.txt` from the dependency list in
`pyproject.toml` — so the `altair>=5,<6` and `pandas>=2,<3` pins survive the trip — and
then imports the result as a module to prove the flattening broke nothing. Output is
`dist/earthquake-dashboard-plotly/` and a matching `.zip`, both gitignored.

The app module is renamed to `app2.py` on the way in. Plotly Cloud fixes an app's
entrypoint at its *first* publish and will not change it afterwards, and the live app
was first published from a copy whose entrypoint was `app2.py`; uploading an `app.py`
to it gets you a boot loop of `FileNotFoundError: '/home/appuser/app/app2.py'` in the
runtime log. Publishing a *new* app instead? Pass `--entrypoint app.py`, the name Cloud
auto-detects.

Drag that directory onto the upload area at <https://cloud.plotly.com/> and choose
Python 3.13. The `.zip` is for handing the same bundle to someone else; the UI itself
wants files or folders.

`pyproject.toml` is deliberately not shipped: its `[build-system]` section points
hatchling at `src/earthquake_dashboard`, a path the flattened bundle does not have.

### Redeploying

Plotly Cloud now has a CLI, which publishes a whole project directory rather than a
hand-flattened copy, and skips anything matched by `.gitignore` — so `.pixi/` and `data/`
stay out of the upload:

```bash
pip install "dash[cloud]"
plotly user login
plotly app publish --app-id <id>
```

Two details decide whether this can be automated:

- `--name` **always creates a new app**. Updating an existing one needs `--app-id`, or a
  committed `plotly-cloud.toml` — the CLI writes `name`, `app_id`, `app_url`, and the
  team fields there on first publish, and reads them back on later ones.
- `--entrypoint-module` is set once at first publish and silently ignored on every
  update after it, which is why the bundle renames the app module rather than the app
  being repointed at `app.py`.
- `plotly user login` is a browser OAuth flow, so CI needs an API key in `PLOTLY_API_KEY`
  instead. API keys are a Pro-plan feature; the free plan covers one app and interactive
  publishing only.

Neither the CLI path nor a CI workflow is wired up here yet — the live app was published
through the web UI, from a bundle like the one `pixi run bundle` now produces.
