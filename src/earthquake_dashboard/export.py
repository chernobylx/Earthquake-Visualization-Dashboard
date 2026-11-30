"""The chart as a page of its own: one HTML file that draws when double-clicked.

The spec is the dashboard's own, `spec_from_rows()` with the table's rows, the
controls the chart reports and the width the page measured, so the saved page
draws what the dashboard showed. Then:

- Every control but the map's loses its input. A control's param reads its value
  from the config's DEFAULTS table, where the dashboard writes what the chart
  reported, so without its input it holds that value; a histogram's bins too,
  as drawn.
- The heatmap stands beside the map and the three histograms, as tall as they are
  together: on the dashboard the room under it holds controls the page has not.
  The first histogram stands where it does on the dashboard, clear of the map's
  legends, and no histogram is wider than the map.
- The map's controls stand above the chart, so the map grows down into the room
  they have under it on the dashboard, and the world grows with it, in its
  middle: the Zoom slider reads what it read there and draws the world as much
  larger as the map is taller.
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
from earthquake_dashboard.spec import HISTOGRAMS, chart_rows, load_template, spec_from_rows

SCRIPTS = ('https://cdn.jsdelivr.net/npm/vega@5.30.0',
           'https://cdn.jsdelivr.net/npm/vega-lite@5.20.1',
           'https://cdn.jsdelivr.net/npm/vega-embed@6.26.0')

# The controls a saved page keeps: those the template puts under the map.
MAP_CONTROLS: tuple[str, ...] = tuple(
    p['name'] for p in load_template()['params']
    if isinstance(p.get('bind'), dict) and p['bind'].get('element') == '#map_controls')

# The counts the rule gave each histogram, which the chart reports beside its
# bin slider; see spec_from_rows().
RULES = frozenset(rule for _, _, rule in HISTOGRAMS)

# px between one histogram and the next. Room for a
# histogram's axis, labels and title, under its bars: on the dashboard, where Vega
# measures it, the catalogue's histograms stand 59 px apart.
HIST_GAP = 60

# px between the map's foot and the first histogram: as far as one histogram's
# axis texts end above the next histogram, measured in a browser (HIST_GAP less
# 33 px of labels and title), so the map stands as close to the histograms as
# they stand to each other.
MAP_GAP = 27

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
    # A bin slider that agrees with its rule's count has not been moved, and
    # the dashboard's next redraw starts it at the rule's count for whatever its
    # histogram shows by then. Until that redraw the chart draws the slider's
    # count, even for a variable picked since. A saved page has no redraw: told
    # no rule's count, spec_from_rows() keeps every slider where it stands.
    if isinstance(controls, dict):
        controls = {name: value for name, value in controls.items() if name not in RULES}
    spec = spec_from_rows(rows, controls, plot_width)
    for param in spec['params']:
        if 'bind' in param and param['name'] not in MAP_CONTROLS:
            del param['bind']
    top_row, hists = spec.pop('vconcat')
    the_map, heat = top_row['hconcat']
    column = hists['vconcat']
    # The first histogram stands where it does on the dashboard, `spacing` below
    # the map's top: the rows stand that far apart, top to top, the top row
    # having no height of its own under flush bounds. The map's legends stand
    # 18 px right of the map and reach as far down from its top as they do
    # there, 520 to 585 px on real rows by what sizes and fades the points,
    # beside the first histogram at most, and a time histogram's last label,
    # centred on its right end, reaches up to 32 px past it, into the legends'
    # column. On the dashboard the map's controls stand under the
    # map; here they stand above the chart, so the map grows down into their
    # room.
    hist_top, on_dashboard = spec['spacing'], the_map['height']
    the_map['height'] = hist_top - MAP_GAP
    # The world grows with the map, filling as much of it as of the
    # dashboard's: the Zoom slider reads what it read there and draws the world
    # that much larger. It stands in the middle of the map; the config centres
    # the projection on the dashboard's.
    scale = the_map['projection']['scale']
    scale['expr'] = f"({scale['expr']}) * {the_map['height']} / {on_dashboard}"
    spec['config']['projection']['translate'][1] = the_map['height'] // 2
    # And no histogram is wider than the map: the heatmap's axis stands 200 px
    # past the map's edge, and at the dashboard's widest a histogram's last label
    # was drawn into it ("Aug 05 03:50" over "100", with felt reports up it).
    for hist in column:
        hist['width'] = min(hist['width'], the_map['width'])
    hists.update(bounds='flush', spacing=HIST_GAP)
    heat['height'] = hist_top + sum(h['height'] for h in column) + HIST_GAP * (len(column) - 1)
    left = {'description': 'Map over the histograms', 'bounds': 'flush', 'spacing': MAP_GAP,
            'resolve': copy.deepcopy(spec['resolve']), 'vconcat': [the_map, hists]}
    # The column has no width of its own, so under flush bounds the heatmap stands
    # this far from the chart's left edge: past the map and its legends, as on the
    # dashboard.
    spec['spacing'] = the_map['width'] + top_row['spacing']
    spec['hconcat'] = [left, heat]
    return spec


# The saved spec is laid out to be read: two spaces a level, and whatever fits
# in WIDTH columns, counting its indent and key, on one line. A list of records,
# each holding plain values, keeps one record a line: the inline rows are such a
# list, so a month of quakes is a few thousand lines, where field by field it
# would be tens of thousands, and on one line it was a megabyte long.
WIDTH = 100


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(', ', ': '))


def _record(value) -> bool:
    return isinstance(value, dict) and not any(isinstance(v, (dict, list)) for v in value.values())


def _laid_out(value, level: int = 0, lead: int = 0) -> str:
    """`value` as JSON at `level` levels in, `lead` columns after its indent."""
    inline = _json(value)
    if not isinstance(value, (dict, list)) or not value or 2 * level + lead + len(inline) <= WIDTH:
        return inline
    indent, inner = '  ' * level, '  ' * (level + 1)
    if isinstance(value, dict):
        members = []
        for key, item in value.items():
            name = f'{_json(key)}: '
            members.append(inner + name + _laid_out(item, level + 1, len(name)))
        return '{\n' + ',\n'.join(members) + f'\n{indent}}}'
    if all(_record(item) for item in value):
        members = [inner + _json(item) for item in value]
    else:
        members = [inner + _laid_out(item, level + 1) for item in value]
    return '[\n' + ',\n'.join(members) + f'\n{indent}]'


def _script_json(value) -> str:
    """`value` as JSON that is safe inside a <script>, and laid out to be read:
    no "</script>" or "<!--" can be spelled in it, nor a line break JavaScript
    would end a line at. Those characters only ever stand inside strings, so
    escaping them leaves the layout as it was."""
    text = _laid_out(value)
    for char, escaped in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026'),
                          ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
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
