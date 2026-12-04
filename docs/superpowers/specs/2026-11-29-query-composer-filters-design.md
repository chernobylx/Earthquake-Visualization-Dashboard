# More of the API's parameters in the query composer

Asked on 2026-11-29: "update the query composer to include more of the parameters accepted
by the api". Asked what for, Jonathan said "Just dive in", so every choice below is the
builder's call, made from the API's own documentation and from counts asked of it on
2026-11-29.

## Today

Both query panels, the dashboard's Query card and the marimo notebook's, send the same 12
of the API's parameters: the date range, and a minimum and a maximum for magnitude,
significance, depth, latitude and longitude. `RequestParams` can also carry a circle, a
limit, an offset and a sort order, but no control sets them. The API
(<https://earthquake.usgs.gov/fdsnws/event/1/>) takes about 45.

## Goals

- The parameters that change which quakes come back, in both panels.
- Every new filter off until it is set, so the default query, and every query without the
  new filters, sends what it sends today.
- One place that turns the controls' values into the request, used by both panels.
- A query the API would refuse, or that this app refuses, says why where the count stands,
  instead of failing without a word.

## Non-goals

- Output formats and their options (`format`, `callback`, `jsonerror`, `kmlanimated`,
  `kmlcolorby`), `nodata`, and what a response carries for each event
  (`includeallorigins`, `includeallmagnitudes`, `includearrivals`, `includesuperseded`).
- Paging and the catalogue's own housekeeping, which do change which quakes come back
  but answer no reader's question: `offset` skips the first matches, and
  `includedeleted` brings in events the catalogue has deleted.
- Single-event lookups: `eventid`, `productcode`.
- New columns in the table.

## Added

| Control | Sends | Off when |
| --- | --- | --- |
| Near a point: latitude, longitude, radius (km) | `latitude`, `longitude`, `maxradiuskm` | all three blank; partly filled is refused, with the reason |
| PAGER alert, at least | `minalertlevel` | Any |
| Felt reports, at least | `minfelt` | blank or 0 |
| DYFI intensity | `mincdi`, `maxcdi` | the whole range, 0 to 12 |
| Event type | `eventtype` | Any |
| Review status | `reviewstatus` | Any |
| Network | `catalog` | Any |
| Has product | `producttype` | Any |
| Order | `orderby` | newest first, as sent today |
| Limit | `limit` | blank |

- **Off means not sent.** Each felt, alert and intensity filter keeps only quakes that
  have that data. On 2026-11-01 to 11-08, M2.5 and up, 494 quakes matched; with `mincdi=0`
  64 did, and with `maxcdi=12` the same 64. A full-range slider therefore sends nothing.
- **The circle and the box together** keep the quakes inside both, as the API does. The
  circle is how to search across the date line, which the box's slider cannot. As
  reviewed: sent with any longitude box, the whole world's included, USGS keeps only the
  circle's own side of the line (Fiji, 1,000 km, September 2026: 119 quakes alone, 39 with
  -180 to 180, none with -180 to -170, where the other 80 are). So the longitude range,
  when it spans the whole world and so leaves nothing out, is not sent with a circle, and
  the circle reaches across the line while the longitude slider spans the whole world.
  The latitude range cuts no circle and is sent as before.
- **The lists** come from the API's `application.json`, each by its own rule: the 7 event
  types with 10 or more events in the year to 2026-11-30 (earthquake 139,545 to landslide
  11; types with 2 or fewer left out); 17 networks, USGS's own, the regional networks and
  the two tsunami warning centres, each with events that year (`ld` had none; the rest,
  ShakeAlert's `ew` among them with 66, are left out); and 8 product types a reader would
  ask for. The raw lists hold duplicates (`quarry blast`, `quarry_blast`) and internal
  names, so they are not offered as they come.
- **A network** does not narrow the preferred solutions to one network's: `catalog`
  returns that network's own, with its magnitude, time, depth, coordinates and id; the
  place name stays the same. As reviewed: the Peru quake listed as M6.7 (`us6000ucfm`)
  comes back from `pt` as M6.9 (`pt26325050`), about 40 km away, and so passes a 6.8
  minimum the preferred solution does not. The dashboard says so on hover; the README
  says so in full.
- **Alert and intensity against the table.** The table fills a blank alert in as green
  and a blank intensity as 0, so "Green or above" leaves out quakes the table shows as
  green, and an intensity range from 0 quakes it shows at 0. The tile's hover text says
  so.
- **The limit.** Blank: every match, and a fetch over 20,000 is refused, as today. Set: the
  first that many in the chosen order, even when more match; Preview Count says how many
  match and which the fetch will take. The order also sets the table's first order.
- **After Fetch Data**, as reviewed: the dashboard's Matching Events is both buttons'
  answer, so a pressed fetch that works says there how many match its own query, in
  Preview Count's words: the rows it loaded, unless it stopped at its limit, when it asks
  the count (kept ten minutes, so never below the rows). A first fix had the fetch read
  what stood there and take back only a refusal; verification found "0 events match",
  written by an empty fetch, left beside the next fetch's rows, and a slow fetch turning a
  fresh count back into "Press Preview Count". The fetch as the page opens leaves "Press
  Preview Count" alone. A fetch that lands after a later Preview Count still replaces that
  count with its own, which is true of the rows it loaded. The notebook has a message
  under each button, so neither question arises there.

## Left out, and why

- `maxmmi`: the API filters ShakeMap intensity by a maximum only.
- `mingap`, `maxgap`: location quality, a column the table does not have.
- `updatedafter`: for keeping a copy of the catalogue in step.
- `contributor`: overlaps `catalog`. `alertlevel`, `maxalertlevel`: "at least" covers the
  question a reader asks.
- A longitude box across the date line: the circle covers it, with the longitude slider
  at its whole range.

## Layout

- Dashboard: four tiles after Longitude: Near a point, Felt and alerts, Event, Results.
  As built, each puts a small label over its field, the field as wide as the tile. A
  label beside its field was tried first, to keep a tile as short as the date tile, and
  dropped: beside the label a dropdown had room for about seven characters once its
  clear button and arrow took theirs, so "Green or above" read "Green ...". The new row
  is about 290 px tall, the first 214. The card's grid fits tiles to the width
  (`auto-fit`, 190 px at least), so twelve tiles make two rows from 1366 to 1920 px. The
  panel's comments and a test still said its eight tiles map to grid areas by position;
  that CSS went in the redesign (`b0c898c`), and both are corrected.
- Notebook: the same controls in the query panel, its rows wrapping in the narrow
  column. The panel's grid cell grows from 18 rows to 56 (360 px to 1,120), and the count
  and fetch messages each take the column's width. As reviewed: at 1280 px the panel's
  content is 1,097 px tall, so 54 rows cut 9 px off its buttons; where a browser draws
  scrollbars, the date row, wider than the column below 1,536 px, adds a 15 px
  horizontal one at the panel's foot, which 55 rows still let cover 4 px of them. And a
  refusal runs to three 28 px lines at 1280 px ("Can't query: 50,958 events match - over
  the 20,000 limit, ..."), of which the fetch cell's 2 rows showed one. The count and
  fetch cells are now 5 rows each, which hold three lines. The cells under them move
  down 42 rows, 840 px, which leaves blank space beside the panel under the table.
  Under about 1,260 px the panel's content outgrows its cell again; at 1920 px the
  panel's buttons stand 303 px above its foot, so the count's answer lands below a
  1,000 px window.

## Errors

`RequestParams.validate()` and the new mapping raise `InvalidParamError` with the reason;
so does a fetch with no limit when more than 20,000 match. Both panels show the reason
where the count stands, and a fetch that fails leaves the table as it was. Until now an
invalid query raised inside the callback, and the page showed nothing.

A fraction in Felt by or Limit, as reviewed: the dashboard's number fields take any step,
since a browser blanks a value that misses one and Dash then sends nothing, so the
dashboard refuses 2.5 ("felt reports must be a whole number"). The notebook's number
fields step by 1 and show 3 for a typed 2.5, which is what they send.
