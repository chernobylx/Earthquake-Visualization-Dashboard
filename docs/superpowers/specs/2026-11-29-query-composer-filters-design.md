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

- Parameters that do not change which quakes reach the table: output formats and their
  options (`format`, `callback`, `jsonerror`, `kmlanimated`, `kmlcolorby`), `nodata`,
  `offset`, `includeallorigins`, `includeallmagnitudes`, `includearrivals`,
  `includedeleted`, `includesuperseded`.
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
  circle is how to search across the date line, which the box's slider cannot.
- **The lists** come from the API's `application.json`, cut to the values seen in the year
  to 2026-11-30: 7 event types with 10 or more events (earthquake 139,545 to landslide 11;
  types with 2 or fewer left out), the 17 networks with events (`ld` had none), and 8
  product types a reader would ask for. The raw lists hold duplicates (`quarry blast`,
  `quarry_blast`) and internal names, so they are not offered as they come.
- **The limit.** Blank: every match, and a fetch over 20,000 is refused, as today. Set: the
  first that many in the chosen order, even when more match; Preview Count says how many
  match and which the fetch will take. The order also sets the table's first order.

## Left out, and why

- `maxmmi`: the API filters ShakeMap intensity by a maximum only.
- `mingap`, `maxgap`: location quality, a column the table does not have.
- `updatedafter`: for keeping a copy of the catalogue in step.
- `contributor`: overlaps `catalog`. `alertlevel`, `maxalertlevel`: "at least" covers the
  question a reader asks.
- A longitude box across the date line: the circle covers it.

## Layout

- Dashboard: four tiles after Longitude: Near a point, Felt and alerts, Event, Results.
  Each is a two-column grid of a small label and its field, so a tile stays about as
  tall as the date tile. The card's grid fits tiles to the width (`auto-fit`, 190 px at
  least), so twelve tiles make two rows at 1440 and 1920 px. The panel's comments and a
  test still say its eight tiles map to grid areas by position; that CSS went in the
  redesign (`b0c898c`), and both are corrected.
- Notebook: the same controls in the query panel, whose grid cell grows to hold them.

## Errors

`RequestParams.validate()` and the new mapping raise `InvalidParamError` with the reason;
so does a fetch with no limit when more than 20,000 match. Both panels show the reason
where the count stands, and a fetch that fails leaves the table as it was. Until now an
invalid query raised inside the callback, and the page showed nothing.
