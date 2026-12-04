# Log axes for each histogram, end labels, and new chart defaults

Asked on 2026-11-30, after the draw-order change: "I'd also like the ability to control
whether the x and y axes for each of the histograms is on a log scale individually instead
of a single check box for all the counts." Shown the choice of what a log x does to the
bins, Jonathan chose **log-spaced bins**, and listed new chart defaults, among them
"heatmap y: depth (log)" and "heatmap x: mmi (log)", with "update axis labels so that the
end of the range is always shown".

## What changes

- **Each histogram** gets two checkboxes in place of the one "Log counts" box under
  histogram 1: **Log X** and **Log counts**. Log counts opens checked, as today; Log X
  opens unchecked.
- **Log X bins in log space**: the value goes through the transform the heatmap's log axes
  already use, `sign(v) * ln(1 + |v|)`, before it is binned, so each bar covers an equal
  ratio of values and every bar is as wide as the next. Zeros and negatives (depth above
  sea level, magnitudes under 0, quakes with no felt reports) stay in, near the low end.
  The axis is labelled in the variable's own units, with the heatmap's round ticks.
- **Time** ignores Log X, as the heatmap's Log X and Log Y do.
- **The bin rule** (Freedman-Diaconis) runs on the logged values when Log X is on. The
  count does not depend on the logarithm's base.
- **Brushes** stay where they are on the histogram's 0-1 axis, as they do when the variable
  changes, so after a toggle a standing brush covers other values.
- **End labels**: the heatmap's axes always label the end of their range; so do the new
  log-x histogram axes. A round tick too close to an end to be read beside it is left
  unlabelled. Histogram axes without Log X are unchanged.
- **Spin E-W** runs from 0 to 360 instead of -180 to 180, and opens at 180.

## New defaults

| Control | Opens at | Was |
| --- | --- | --- |
| Point size | Magnitude | same |
| Size contrast | 0.7 | 0 |
| Size floor | 0.02 | 0.3 |
| Colour | Significance | MMI |
| Colour contrast | 0 | same |
| Colour floor | 0 | 0.2 |
| Point opacity | MMI | CDI |
| Opacity contrast | 0.4 | 0 |
| Opacity floor | 0.1 | 0.01 |
| Point shape | Alert | same |
| Point fill | Significant | Significance |
| Filtered opacity | 0.15 | 0.5 |
| Projection | naturalEarth1 | orthographic |
| Spin E-W | 180 (slider 0 to 360) | 0 (-180 to 180) |
| Histograms 1, 2, 3 | Time, Significance, MMI | Time, Magnitude, Depth |
| Heatmap X | MMI, Log X | Time, linear |
| Heatmap Y | Depth, Log Y | Depth, linear |
| Heatmap colour, statistic | Significance, Max | MMI, Mean |
| Heatmap contrast | -0.1 | 0 |
| Scale (points and heatmap) | Turbo | same |
| Water hue, sat, light | 230, 100, 95 | 240, 30, 13 |
| Land hue, sat, light | 200, 75, 90 | 262, 24, 24 |

Zoom was not in the list and stays at 0.6.

## Approaches

- *Same bins on a log axis*: only the axis stretches; the first bar takes most of the width.
  Not chosen.
- *Log-spaced bins* (chosen). Two ways to draw them:
  - in the logarithm's own units, as the heatmap does, which moves the histogram's brush
    off its 0-1 field, so a brush would no longer keep its place;
  - on the histogram's existing 0-1 axis (chosen), with the round ticks placed where the
    logged values fall on it. The brush, its field and the other views' tests of it are
    unchanged.

## Left to the builder

- How the end label is placed: the heatmap's round ticks past an end are already clamped to
  it, so the first of them can carry the end's value; a literal list is the fallback.
- How close, in pixels, a round tick may stand to an end label.
- Where the five new checkboxes sit in the chart's control boxes.

## Not changed

- The marimo notebook's chart, which has its own controls.
- `export.py`: a saved page fixes the new controls like the others.
