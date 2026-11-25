"""The linked-views chart: a hand-written Vega-Lite template, fed by Dash.

The chart lives in specs/linked_views.vl.json, not in Python. Its controls --
the camera, the colours, what each view plots and how finely it bins -- are
bound params, so moving one redraws the chart in the browser with no round trip
to the server. The one thing Python still has to do is put the query's rows
into it.

Dash sends the result to dash-vega-components, which tears the whole view
down and builds a new one whenever its spec differs at all. A new spec is
therefore expensive -- it clears every brush -- so refresh() sends one only
when the *rows* change. Comparing specs would not do: the controls the user
has just moved are written into each new spec, so two specs over identical rows
differ the moment a slider has been touched, and a table sort would rebuild.
"""
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import pandas as pd

# Next to this module, so the path holds both in the installed package and in
# the flattened Plotly Cloud bundle, where this file sits at the bundle root.
TEMPLATE_PATH = Path(__file__).parent / 'specs' / 'linked_views.vl.json'

# The columns the template reads: what a tooltip or a link shows, and every
# variable a picker offers. Every table filter re-sends the rows, so a column
# no picker offers would only be payload.
KEPT_COLUMNS = ('time', 'place', 'lat', 'lon', 'mag', 'depth', 'sig', 'url',
                'cdi', 'felt', 'mmi', 'mag_sig', 'pager_sig', 'dyfi_sig',
                'tsunami', 'alert', 'is_sig')


@lru_cache(maxsize=1)
def _template_text() -> str:
    return TEMPLATE_PATH.read_text(encoding='utf-8')


def load_template() -> dict:
    """A fresh copy of the template, safe to modify."""
    return json.loads(_template_text())


# Every param the template binds to an input: the chart's controls. Their
# current values survive a data refresh -- dash-vega-components reports them
# back through signalData when they are listed in signalsToObserve. Read from
# the template, so a control added there cannot be left off this list.
BOUND_PARAMS: tuple[str, ...] = tuple(
    p['name'] for p in load_template()['params'] if 'bind' in p)

# What the page asks the chart to report: the controls, and the width the plots
# were drawn at, which it compares with the drawn chart to fit the next one.
OBSERVED_SIGNALS: tuple[str, ...] = (*BOUND_PARAMS, 'PLOT_WIDTH')

# The views that carry a width: the map and the heatmap, which share the top
# row, and the histograms under them, which share one of their own.
MAP_VIEW, HEAT_VIEW = 'map_view', 'heat_view'
HIST_VIEWS = ('hist1_view', 'hist2_view', 'hist3_view')
MIN_PLOT_WIDTH, MAX_PLOT_WIDTH = 560, 2400
MIN_HIST_WIDTH, MAX_HIST_WIDTH = 240, 2400
LEFT_SHARE = 0.62


def _views(node):
    if isinstance(node, dict):
        yield node
        for key in ('hconcat', 'vconcat', 'concat', 'layer'):
            for child in node.get(key, []):
                yield from _views(child)


def _pixels(value, low, high) -> int | None:
    """`value` as a whole number of pixels between `low` and `high`, or None
    when it is not a number at all.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return round(min(high, max(low, value)))


def plot_widths(fit) -> tuple[int, int, int]:
    """The widths of the map, the heatmap and the histograms.

    `fit` is what assets/chart_fit.js measured it has room for: `plots`, which
    the map and heatmap should add up to, and `hist`, how wide a histogram can
    be beside its controls. It comes from the browser, so anything that is not
    a sensible number falls back to the template's own width.
    """
    template = {v['name']: v['width'] for v in _views(load_template())
                if v.get('name') in (MAP_VIEW, HEAT_VIEW, HIST_VIEWS[0])}
    fit = fit if isinstance(fit, dict) else {}
    plots = _pixels(fit.get('plots'), MIN_PLOT_WIDTH, MAX_PLOT_WIDTH)
    hist = _pixels(fit.get('hist'), MIN_HIST_WIDTH, MAX_HIST_WIDTH)
    if plots is None:
        left, heat = template[MAP_VIEW], template[HEAT_VIEW]
    else:
        left = round(plots * LEFT_SHARE)
        heat = plots - left
    return left, heat, template[HIST_VIEWS[0]] if hist is None else hist


def chart_rows(df: pd.DataFrame | None) -> list[dict] | None:
    """`df` as the template's `eq` rows, or None when there are none."""
    if df is None or df.empty:
        return None

    df = df[[c for c in KEPT_COLUMNS if c in df.columns]].copy()
    # The table hands times back as ISO strings; a fresh query has datetimes.
    df['time'] = pd.to_datetime(df['time'], utc=True, format='ISO8601')

    # Sorted on everything sent, so the same rows in any order are the same
    # rows here. Done while time is still a datetime, so a missing one sorts
    # last instead of failing to compare with the integers below.
    df = df.sort_values(list(df.columns), kind='mergesort').reset_index(drop=True)

    # Epoch milliseconds, not strings: the template computes its time domain
    # with offsets over data('eq') directly, which never parses dates, so ISO
    # strings made that domain NaN -> NaN. Missing times become null by hand:
    # NaT cast to int64 is the int64 minimum, a date 292 million years ago.
    missing = df['time'].isna()
    ms = df['time'].dt.as_unit('ms').astype('int64')
    df['time'] = [None if gone else int(v) for v, gone in zip(ms, missing, strict=True)]

    # Depth downwards. USGS counts kilometres below the surface, so deeper is a
    # larger number; the chart gets the negative, which puts a deeper quake
    # lower on an axis. Subtracted from zero so that the surface is 0.0, not -0.0.
    if 'depth' in df.columns:
        df['depth'] = 0 - df['depth']

    # NaN is not JSON; Vega reads null as missing.
    df = df.astype(object).where(df.notna(), None)
    return df.to_dict('records')


def spec_from_rows(rows: list[dict], controls: dict | None = None,
                   plot_width=None) -> dict:
    """The template with `rows` inlined as the `eq` dataset.

    `controls` is dash-vega-components' signalData: any BOUND_PARAMS value in
    it becomes that param's starting value, so a rebuilt view opens with every
    control where the user left it.

    `plot_width` is the room the page measured for the plots; see
    plot_widths(). Vega-Lite cannot size a concatenated chart to its container,
    so the page measures and the widths are written in here.
    """
    spec = load_template()
    spec['datasets'] = {'eq': rows}
    left, heat, hist = plot_widths(plot_width)
    for view in _views(spec):
        if view.get('name') == MAP_VIEW:
            view['width'] = left
        elif view.get('name') == HEAT_VIEW:
            view['width'] = heat
        elif view.get('name') in HIST_VIEWS:
            view['width'] = hist
    spec['config']['projection']['translate'][0] = left // 2
    controls = controls if isinstance(controls, dict) else {}
    for param in spec['params']:
        value = controls.get(param['name'])
        if param['name'] in BOUND_PARAMS and value is not None:
            param['value'] = copy.deepcopy(value)
        elif param['name'] == 'PLOT_WIDTH':
            param['value'] = left + heat
    return spec


def build_spec(df: pd.DataFrame | None, controls: dict | None = None,
               plot_width=None) -> dict | None:
    """The template filled with `df`'s rows, or None when there are none."""
    rows = chart_rows(df)
    return None if rows is None else spec_from_rows(rows, controls, plot_width)


def rows_digest(rows: list[dict], plot_width=None) -> str:
    """What the chart on screen was drawn from: its rows and its width."""
    drawn = [rows, plot_widths(plot_width)]
    return hashlib.sha1(json.dumps(drawn, sort_keys=True).encode()).hexdigest()


class Refresh(NamedTuple):
    spec: dict | None   # None: send nothing new
    digest: str | None  # the rows the chart now shows
    empty: bool         # no rows: hide the chart


def refresh(data: list[dict] | None, controls: dict | None,
            last_digest: str | None, plot_width=None) -> Refresh:
    """What the chart callback should send for the table's current rows.

    The digest is of the rows and the width alone, so a sort -- or any other
    update that leaves both as they were -- sends nothing, however far the
    controls have moved since the last spec.
    """
    rows = chart_rows(pd.DataFrame(data or []))
    if rows is None:
        return Refresh(None, None, True)
    digest = rows_digest(rows, plot_width)
    if digest == last_digest:
        return Refresh(None, digest, False)
    return Refresh(spec_from_rows(rows, controls, plot_width), digest, False)
