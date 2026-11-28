"""The chart as a page of its own: one HTML file that draws when double-clicked.

The spec is the dashboard's own, `spec_from_rows()` with the table's rows, the
controls the chart reports and the width the page measured, so the saved page
draws what the dashboard showed. Then:

- Every control but the map's loses its input. A control's param reads its value
  from the config's DEFAULTS table, where the dashboard writes what the chart
  reported, so without its input it holds that value.
- The heatmap stands beside the map and the three histograms, as tall as they are
  together: on the dashboard the room under it holds controls the page has not.
- The rows stay inline in the spec. A page opened from disk cannot read a file
  beside it: Chrome refuses the request, and the chart draws empty.

The page loads Vega, Vega-Lite and vega-embed from jsDelivr, the versions the
dashboard's renderer (dash-vega-components 0.11) declares, and fetches its
basemap as the dashboard does, so it needs the internet. Its one stylesheet
places the map's controls above the chart, lined up with the map, and does
nothing else.

See docs/superpowers/specs/2026-11-28-chart-export-design.md.
"""
import copy
import html
import json
from datetime import datetime, timezone

import pandas as pd

# Package-absolute, as every module here imports: scripts/bundle_plotly.py
# rewrites these for the flattened Plotly Cloud bundle, and not relative ones.
from earthquake_dashboard.spec import chart_rows, load_template, spec_from_rows

SCRIPTS = ('https://cdn.jsdelivr.net/npm/vega@5.30.0',
           'https://cdn.jsdelivr.net/npm/vega-lite@5.20.1',
           'https://cdn.jsdelivr.net/npm/vega-embed@6.26.0')

# The controls a saved page keeps: those the template puts under the map.
MAP_CONTROLS: tuple[str, ...] = tuple(
    p['name'] for p in load_template()['params']
    if isinstance(p.get('bind'), dict) and p['bind'].get('element') == '#map_controls')

# px between the map and the first histogram, and between histograms. Room for a
# histogram's axis, labels and title, under its bars: on the dashboard, where Vega
# measures it, the catalogue's histograms stand 59 px apart.
HIST_GAP = 60

# The map's controls: the dashboard's two rows, projection over zoom, then spin
# over its minutes and roll, and tilt over its minutes. Each control a label over
# its input, a slider's readout beside it. Placement and size only. They start
# where the map does, which is as far in as the histograms' axes push the column
# they share, a width their labels decide: the page reads it once the chart is
# drawn, as the dashboard reads its own, and until then they start at the
# chart's padding.
STYLE = """\
#map_controls {{
  margin-left: var(--map-left, {padding}px);
  margin-bottom: 12px;
  width: {width}px;
  display: grid;
  grid-template-columns: 150px 14px minmax(0, 1fr) 22px 14px minmax(0, 1fr) 22px 14px minmax(0, 1fr) 7px 44px;
  grid-template-rows: repeat(2, auto);
  gap: 10px 0;
}}
#map_controls .vega-bind {{ min-width: 0; padding: 0; }}
#map_controls .vega-bind:has([name='PROJECTION']) {{ grid-area: 1 / 1; }}
#map_controls .vega-bind:has([name='zoom_log']) {{ grid-area: 2 / 1; }}
#map_controls .vega-bind:has([name='rotate0_deg']) {{ grid-area: 1 / 3 / auto / 8; }}
#map_controls .vega-bind:has([name='rotate1_deg']) {{ grid-area: 1 / 9 / auto / 12; }}
#map_controls .vega-bind:has([name='rotate0_min']) {{ grid-area: 2 / 3 / auto / 5; }}
#map_controls .vega-bind:has([name='rotate2_deg']) {{ grid-area: 2 / 6 / auto / 8; }}
#map_controls .vega-bind:has([name='rotate1_min']) {{ grid-area: 2 / 9 / auto / 12; }}
#map_controls .vega-bind label {{ display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px 4px; }}
#map_controls .vega-bind-name {{ grid-column: 1 / -1; }}
#map_controls select {{ grid-column: 1 / -1; width: 100%; }}
#map_controls input[type='range'] {{ width: 100%; margin: 0; }}
#map_controls input[type='range'] + span {{ width: 40px; min-width: 0; }}
#map_controls .vega-bind:has([name$='_min']) input[type='range'] + span {{ width: 28px; }}
#map_controls .vega-bind:has([name='rotate2_deg']) input[type='range'] + span {{ width: 34px; }}
#map_controls .vega-bind:has([name='zoom_log']) input[type='range'] + span {{ width: 34px; }}
"""


# Draws the chart, then lines the map's controls up with the map. Written
# without "<", ">" or "&", which the script's tests hold it to.
EMBED = """\
vegaEmbed('#vis', spec, {renderer: 'svg', actions: false}).then(function () {
  const map = document.querySelector('#vis svg .map_view_group path.background');
  if (!map) return;
  const left = map.getBoundingClientRect().left - document.getElementById('vis').getBoundingClientRect().left;
  document.getElementById('map_controls').style.setProperty('--map-left', left + 'px');
});
"""


def _views(node):
    if isinstance(node, dict):
        yield node
        for key in ('hconcat', 'vconcat', 'concat', 'layer'):
            for child in node.get(key, []):
                yield from _views(child)


def export_spec(rows: list[dict], controls: dict | None = None, plot_width: dict | None = None) -> dict:
    """The spec a saved page draws: the dashboard's for `rows`, `controls` and
    `plot_width`, with every control but the map's fixed and the heatmap beside
    the map and the histograms."""
    spec = spec_from_rows(rows, controls, plot_width)
    for param in spec['params']:
        if 'bind' in param and param['name'] not in MAP_CONTROLS:
            del param['bind']
    top_row, hists = spec.pop('vconcat')
    the_map, heat = top_row['hconcat']
    column = hists['vconcat']
    heat['height'] = the_map['height'] + sum(h['height'] + HIST_GAP for h in column)
    left = {'description': 'Map over the histograms', 'bounds': 'flush', 'spacing': HIST_GAP,
            'resolve': copy.deepcopy(spec['resolve']), 'vconcat': [the_map, *column]}
    # The column has no width of its own, so under flush bounds the heatmap stands
    # this far from the chart's left edge: past the map and its legends, as on the
    # dashboard.
    spec['spacing'] = the_map['width'] + top_row['spacing']
    spec['hconcat'] = [left, heat]
    return spec


def _script_json(value) -> str:
    """`value` as JSON that is safe inside a <script>: no "</script>" or "<!--"
    can be spelled in it, nor a line break JavaScript would end a line at."""
    text = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    for char, escaped in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026'),
                          (' ', '\\u2028'), (' ', '\\u2029')):
        text = text.replace(char, escaped)
    return text


def export_html(spec: dict, title: str) -> str:
    """A page that draws `spec`, with its map's controls above the chart."""
    the_map = next(v for v in _views(spec) if v.get('name') == 'map_view')
    style = STYLE.format(padding=spec['config']['padding'], width=the_map['width'])
    scripts = '\n'.join(f'<script src="{src}"></script>' for src in SCRIPTS)
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f'<title>{html.escape(title)}</title>\n{scripts}\n<style>\n{style}</style>\n</head>\n<body>\n'
        '<div id="map_controls"></div>\n<div id="vis"></div>\n<script>\n'
        f'const spec = {_script_json(spec)};\n'
        f'{EMBED}</script>\n</body>\n</html>\n')


def export_filename(now: datetime) -> str:
    """earthquakes-YYYY-MM-DD-HHMM.html, the time in UTC."""
    return now.astimezone(timezone.utc).strftime('earthquakes-%Y-%m-%d-%H%M.html')


def export_download(n_clicks, data: list[dict] | None, controls: dict | None,
                    plot_width: dict | None, now: datetime) -> dict | None:
    """What the dashboard's Export button saves for the table's rows `data`: a
    dcc.Download payload, or None when there is nothing to chart."""
    rows = chart_rows(pd.DataFrame(data or []))
    if not n_clicks or rows is None:
        return None
    when = now.astimezone(timezone.utc)
    page = export_html(export_spec(rows, controls, plot_width), f'Earthquakes, saved {when:%Y-%m-%d %H:%M} UTC')
    return {'content': page, 'filename': export_filename(when), 'type': 'text/html', 'base64': False}
