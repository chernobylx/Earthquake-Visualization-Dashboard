# Significance preprocessing: design

Approved by Jonathan on 2026-11-24.

## Intent

USGS's significance score is the larger of a magnitude part and a PAGER alert part, plus
a "Did You Feel It?" part. The table should show those parts, the two USGS fields the
third is built from (`felt`, `mmi` alongside the existing `cdi`), and a flag for
significant quakes. Jonathan asked for the rules below; why he wants the columns was
not said.

## Approaches

1. **In `DataLoader.preprocess()`, with the columns declared in `COL_TYPES`.** Chosen.
   The table, the type checks in `DataVisualizer` and the marimo app all read that list,
   so every consumer gets the same frame.
2. In the Dash page's callback only. Rejected: marimo would not get the columns, and the
   two front-ends would show different data from the same loader.

## The rules, in order

| Step | Column | Rule | Type |
|---|---|---|---|
| 1 | `alert` | blank and `sig` < 500 becomes `green`; otherwise unchanged | object |
| 2 | `mag_sig` | `mag ** 2 * 100 / 6.5` | float64 |
| 3 | `pager_sig` | red 2000, orange 1000, yellow 500, green 0 | float64 |
| 4 | `dyfi_sig` | `sig - max(mag_sig, pager_sig)` | float64 |
| 5 | `cdi` | blank becomes 0 | float64 |
| 6 | `felt` | from USGS; blank becomes 0 | int64 |
| 7 | `mmi` | from USGS; blank stays blank | float64 |
| 8 | `is_sig` | `sig > 600` | bool |

Step 3 reads the alert as step 1 left it. Jonathan first asked for a calculated
`n_responses` (`min(1000, dyfi_sig * 10 / cdi)`); it reproduced `felt` to within 4 on
live data, and he chose to pull `felt` in instead.

## Calls Claude made, shown to Jonathan with the design

- A blank `felt` becomes 0, the meaning the dropped `n_responses` had with no `cdi`.
- A blank `mmi` stays blank: no fill rule was given.
- A quake with no alert and `sig` of 500 or more keeps a blank alert, so its `pager_sig`
  and `dyfi_sig` are blank. A blank `mag` likewise leaves `mag_sig` and `dyfi_sig` blank.
- Nothing is rounded or clamped. `sig` is a whole number, so `dyfi_sig` can come out a
  fraction below zero.
- The six new columns follow `alert` in the table: `felt`, `mmi`, `mag_sig`,
  `pager_sig`, `dyfi_sig`, `is_sig`.

## What else changes

- The Dash chart: nothing. `spec.chart_rows` sends it only the columns it plots.
- The marimo app builds its variable pickers from the numeric entries of `COL_TYPES`, so
  the five new numeric columns appear there.

## Non-goals

Adding the new columns to the Dash chart's pickers. Rounding for display.

## Verification

A test per rule on a hand-made frame, written before the code, covering a blank alert on
each side of 500, each alert level, a blank `mag`, a blank `cdi`, `felt` and `mmi`, and
`sig` at 600 and 601. `pixi run check` stays green.

## Amendment, 2026-11-25

Jonathan, on seeing the table: "Round mag_sig to the nearest integer." `mag_sig` is now
`mag ** 2 * 100 / 6.5` to the nearest whole number, still float64 for the quake with no
magnitude. *Claude's calls:* a half goes up, and the value is rounded to nine places
first, because published magnitudes land on exact halves (5.85 gives 526.5) that
floating point puts a hair to either side; and `dyfi_sig` is taken from the rounded
`mag_sig`, as step 4 reads, so it is a whole number too. This replaces "Nothing is
rounded" above for these two columns.

Jonathan, next: "Impute mmi to zero when cdi is 0." A blank `mmi` is now 0 where `cdi`
is 0, read after `cdi`'s own blanks are filled, so a quake with neither gets 0 for both.
*Claude's call:* "impute" fills blanks only. An `mmi` USGS did send is kept even beside a
`cdi` of 0, and a blank `mmi` beside any other `cdi` stays blank. This replaces "A blank
`mmi` stays blank" above.

**Yellow is 650.** The rules came from USGS's page on significance
(https://earthquake.usgs.gov/earthquakes/browse/significant.php), which gives yellow as
500. The final review found the feed's scores disagree: of 203 yellow quakes from 2018
to 2026, all 203 fit an alert part of 650 and 44 fit 500. Jonathan chose "650, as the
feed". The fill rule for a blank alert still reads `sig` below 500; it was not changed.
Still open, put to Jonathan and not answered: 91 of 94 blank-alert quakes with `sig` of
500 or more since 2024 fit an alert part of 0, and the rules leave their `pager_sig` and
`dyfi_sig` blank.

**Every blank alert is green.** Jonathan's answer to the open point above: "Yes, all
green". The fill no longer reads `sig`, so a blank alert always gives a `pager_sig` of 0
and a `dyfi_sig`. `pager_sig` and `dyfi_sig` are now blank only for an alert that is not
a PAGER level, and `mag_sig` and `dyfi_sig` for a quake with no magnitude. This replaces
step 1's "and `sig` < 500" and the call about blank alerts above.

**`dyfi_sig` is held at zero.** Jonathan asked why the 2026 Kumamoto earthquake (M6.8,
red alert) has a `sig` under 2000. Its record carries a `significance` product from
source `admin` with the value 723, stamped the day of the quake; its PAGER and felt-report
products are later and did not move the score. In two samples (321 quakes) every quake
with that product misses USGS's formula and every quake without it fits. Subtracting the
alert part from such a score gave a `dyfi_sig` of -1277. Jonathan: "clamping it at zero
is probably the best we can do." So `dyfi_sig` is never less than 0, for every row, which
also absorbs the -1 that rounding gives. This replaces "Nothing is rounded or clamped"
for this column. Not done: telling such a quake apart in the table (the feed's `types`
lists the product).
