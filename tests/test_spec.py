"""The hand-written linked-views spec and the rows Dash feeds into it.

The chart is a Vega-Lite template (specs/linked_views.vl.json) whose controls
are bound params, so it redraws in the browser.
Python's only job is to put the query's rows into it. These tests pin the
things that break silently when that goes wrong: a time column the template's
own expressions cannot read, a layer that reads its own copy of the data and
so drops out of the brushes, and a spec that changes when nothing did.
"""
import colorsys
import copy
import json
import math
import re

import pandas as pd
import pytest

from earthquake_dashboard.spec import (
    BOUND_PARAMS,
    KEPT_COLUMNS,
    OBSERVED_SIGNALS,
    build_spec,
    freedman_diaconis_bins,
    load_template,
    plot_widths,
    refresh,
)


def make_frame() -> pd.DataFrame:
    return pd.DataFrame({
        'place': ['B place', 'A place', 'C place'],
        'time': pd.to_datetime(['2026-09-11T21:23:55.907Z',
                                '2026-09-01T03:00:00Z',
                                '2026-09-05T12:00:00Z'], utc=True, format='ISO8601'),
        'lat': [-4.98, 35.70, 61.2],
        'lon': [106.87, -117.52, -150.1],
        'mag': [6.5, 4.1, 2.3],
        'sig': [657, 271, 81],
        'depth': [372.0, 8.0, 40.5],
        'tsunami': [False, True, False],
        'cdi': [3.4, None, float('nan')],
        'alert': ['green', None, None],
        'felt': [12, 0, 0],
        'mmi': [4.4, None, 0.0],
        'mag_sig': [650.0, 259.0, 81.0],
        'pager_sig': [0.0, 0.0, 0.0],
        'dyfi_sig': [7.0, 12.0, 0.0],
        'is_sig': [True, False, False],
        'url': ['https://earthquake.usgs.gov/a', 'https://earthquake.usgs.gov/b',
                'https://earthquake.usgs.gov/c'],
    }).astype({'sig': 'int64'})


def units(node):
    """Every leaf view (one with a mark) in a spec, however deeply composed."""
    if isinstance(node, dict):
        if 'mark' in node:
            yield node
        for key in ('hconcat', 'vconcat', 'concat', 'layer'):
            for child in node.get(key, []):
                yield from units(child)


def nodes(node):
    """Every view in a spec, composite or leaf."""
    if isinstance(node, dict):
        yield node
        for key in ('hconcat', 'vconcat', 'concat', 'layer'):
            for child in node.get(key, []):
                yield from nodes(child)


def layer(spec, name):
    """The view called `name`."""
    return next(n for n in nodes(spec) if n.get('name') == name)


def lineage(spec, name):
    """The view called `name` and every view it sits in, outermost first."""
    def walk(node, above):
        here = [*above, node]
        if node.get('name') == name:
            return here
        for key in ('hconcat', 'vconcat', 'concat', 'layer'):
            for child in node.get(key, []):
                found = walk(child, here)
                if found:
                    return found
        return None
    return walk(spec, [])


def encoding_of(spec, name):
    """What the view called `name` encodes. Vega-Lite hands a view's encoding
    to every layer in it, and a layer's own channel replaces the one handed down.
    """
    merged = {}
    for view in lineage(spec, name):
        merged.update(view.get('encoding', {}))
    return merged


def transforms_of(spec, name):
    """Every transform the view called `name` reads its rows through: those of
    the views it sits in, outermost first, then its own.
    """
    return [t for view in lineage(spec, name) for t in view.get('transform', [])]


def params_of(spec):
    """The spec's params by name, each control with the value it opens on.

    A control opens on its entry in DEFAULTS, a table in the config, and that
    entry is read back here as its 'value', which is what the tests below ask
    about. The template's params carry none; a built spec's carry a copy. See
    test_every_control_opens_on_a_value_named_in_the_config.
    """
    opens = constants_of(spec)['DEFAULTS']
    return {p['name']: {**p, 'value': opens[p['name']]} if 'bind' in p else p
            for p in spec['params']}


def constants_of(spec):
    """The named constants in the chart's config, by name."""
    return {p['name']: p['value'] for p in spec['config']['params']}


def rows_of(spec):
    return spec['datasets']['eq']


# --- the template -----------------------------------------------------------

def test_the_template_is_vega_lite_5():
    """dash-vega-components 0.11 renders with Vega-Lite 5.20, not 6."""
    assert 'vega-lite/v5' in load_template()['$schema']


def test_every_quake_layer_reads_the_one_shared_dataset():
    """The map brush matches rows by Vega's internal ids, so it filters only
    the views that read the same dataset as the map. A layer with its own copy
    -- the heatmap once fetched the GitHub test file separately -- gets a
    second id range, matches nothing, and empties on every map drag. It would
    also show that stale file instead of the query.
    """
    spec = load_template()
    assert spec['data'] == {'name': 'eq'}
    for unit in nodes(spec):
        data = unit.get('data')
        if data is None:
            continue  # inherits from its parent
        if 'sphere' in data or 'graticule' in data:
            continue
        if data.get('format', {}).get('type') == 'topojson':
            continue  # the basemap, not quakes
        if data == {'values': [{}]}:
            continue  # one empty row to hang a line of text on
        assert data == {'name': 'eq'}, f"{unit.get('description')} reads {data}"


def test_what_the_layers_of_a_view_share_is_written_once():
    """JSON has no way to say "the same as above", but Vega-Lite does for the
    layers of one view: the view's own encoding and projection go to each of
    them. So the camera is written on the map, not on each of its four layers;
    the heatmap's axes on the heatmap, not on both of its layers; and a
    histogram's axes on the pair of layers that draw its bars. The layer that
    carries a histogram's brush plots another field, so it sits beside that pair.

    Bars are grey unless a layer colours them, which is the chart's config to
    say. Vega-Lite thins overlapping labels unasked on every axis here, by
    dropping every other one. Only an axis that labels both ends of its range
    asks for more: greedily, keeping the first and each that clears the last
    kept, which never drops an end's label: the heatmap's two, and a
    histogram's with Log X ticked. (The colour legends turn Vega's thinning
    off; they thin their own labels, by colour_labels().)
    """
    spec = load_template()
    assert layer(spec, 'map_view')['projection'] == {
        'type': {'expr': 'PROJECTION'}, 'rotate': {'expr': '[rotate0, rotate1, rotate2]'},
        'scale': {'expr': 'zoom'}}
    assert not any('projection' in unit for unit in units(spec))
    heat = layer(spec, 'heat_view')
    assert set(heat['encoding']) == {'x', 'x2', 'y', 'y2'}
    for unit in heat['layer']:
        assert not set(unit['encoding']) & {'x', 'x2', 'y', 'y2'}, unit['name']
    for n in (1, 2, 3):
        brush, bars = layer(spec, f'hist{n}_view')['layer']
        assert (brush['name'], bars['name']) == (f'hist{n}_brush', f'hist{n}_bars')
        assert set(bars['encoding']) == {'x', 'x2', 'y'}
        assert [unit['name'] for unit in bars['layer']] == [f'hist{n}_all', f'hist{n}_filtered']
        for unit in bars['layer']:
            assert not set(unit.get('encoding', {})) & {'x', 'x2', 'y'}, unit['name']
        assert 'color' not in brush['encoding']
        assert 'encoding' not in layer(spec, f'hist{n}_all')
    assert spec['config']['bar'] == {'color': 'grey'}
    axes = []

    def collect(node):
        if isinstance(node, dict):
            if isinstance(node.get('axis'), dict):
                axes.append(node['axis'])
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)
    collect(spec)
    asked = [axis['labelOverlap'] for axis in axes if 'labelOverlap' in axis]
    assert asked == ['greedy', 'greedy'] + [{'expr': f"hist{n}Log ? 'greedy' : true"} for n in (1, 2, 3) for _ in range(2)]
    assert 'labelOverlap' not in json.dumps(spec['config'])


def test_what_every_view_reads_is_worked_out_once():
    """The chart names its rows once, at the top, and every layer that draws
    quakes inherits them from there -- the same one dataset the map brush needs
    them all to share. Where a quake stands along each histogram's axis is
    worked out there too: the histogram that draws it reads that, and so does
    every layer that one of the three brushes filters.
    """
    spec = load_template()
    assert spec['data'] == {'name': 'eq'}
    # On a log axis the logged value; see the log x test.
    assert spec['transform'] == [
        {'calculate': f'isValid(datum[HIST{n}]) ? ((hist{n}Log ? {symlog(f"datum[HIST{n}]")} : datum[HIST{n}]) '
                      f'- hist{n}Lo) / hist{n}Reach : NaN',
         'as': f'hist{n}_norm'} for n in (1, 2, 3)]
    quakes = ['map_points', 'heat_all', 'heat_filtered',
              *(f'hist{n}_{part}' for n in (1, 2, 3) for part in ('brush', 'all', 'filtered'))]
    for name in quakes:
        assert all('data' not in view for view in lineage(spec, name)[1:]), name
        own = layer(spec, name).get('transform', [])
        assert not any(str(t.get('as')).endswith('_norm') for t in own), name
    assert json.dumps(spec['vconcat']).count('"name": "eq"') == 0
    for n in (1, 2, 3):
        assert 'transform' not in layer(spec, f'hist{n}_brush')


# The numbers and formats the chart was tuned with, by the name each goes under.
CONSTANTS = {
    'EPS': 1e-9,                           # how near counts as equal
    'NUMBER_FORMAT': '.4~g',               # a value in a label or a tooltip
    'TICK_TARGET': 6,                      # about how many ticks an axis has
    'MONTH_LABELS_OVER': 3.2e10,           # ms: a time axis longer than this names months
    'HOUR_LABELS_UNDER': 4.4e8,            # ms: one shorter than this names hours
    'TIP_TIME_FORMAT': '%Y-%m-%d %H:%M',   # a time in a tooltip
    'COUNT_TICKS': [1, 10, 100, 1000, 10000],   # a log count axis
    'LINEAR_COUNTS': 1e9,                  # the symlog constant that leaves counts linear
    'HORIZON': {'orthographic': 0, 'gnomonic': 30, 'stereographic': -52},
    'POINT_AREA': 361,                     # px squared: the largest point, 19 across
    'LEGEND_BAR': 200,                     # px: how long a colour legend's bar is
    'LEGEND_LABEL': 10,                    # px: how tall a legend's label is
    'LEGEND_GAP': 1,                       # px: the least room between two labels shown
    'LEGEND_FORMAT': ',.5~r',              # a colour legend's middle and top, when it adds them
    'LEGEND_MID_SLACK': 0.1,               # of the bar: how far from its middle the middle label may stand
    'DAY_MS': 86400000,                    # ms: a day, which a time's middle label is rounded to
    'LABEL_CHAR_PX': 6.5,                  # px: a character of a 10 px monospace axis label, 6.03 measured, with room
    'LABEL_SEP': 4,                        # px: the least room between an end's label and its neighbour's, across
    'LABEL_GAP_Y': 14,                     # px: the nearest a label stands to an end's, up and down: 11 tall, and room
}


def test_every_control_opens_on_a_value_named_in_the_config():
    """Where each control opens -- the projection on orthographic, the zoom at
    0.6, size by magnitude -- is in one table in the config, DEFAULTS, with the
    other named constants. In the template a control's param reads its own
    entry and carries no value itself, so the table is the one place that says
    how the chart opens.

    Vega-Lite compiles a param that has both an expression and a binding to a
    signal initialised from the expression once; after that it follows its
    control.
    """
    spec = load_template()
    opens = constants_of(spec)['DEFAULTS']
    bound = [p for p in spec['params'] if 'bind' in p]
    # One entry per control, in the controls' own order, and nothing else.
    assert list(opens) == [p['name'] for p in bound]
    for param in bound:
        assert 'value' not in param, param['name']
        assert param['expr'] == f"DEFAULTS.{param['name']}", param['name']
    # Nothing else reads the table: an entry is where a control starts, not a
    # constant an expression can lean on.
    assert json.dumps(spec).count('DEFAULTS.') == len(bound)
    assert opens['PROJECTION'] == 'naturalEarth1'
    assert all(type(value) in (str, int, float, bool) for value in opens.values())


def test_a_built_spec_opens_its_controls_through_the_same_table():
    """build_spec() changes where a control opens -- a carried value, a
    histogram's bins -- by changing its entry in the table.

    It also writes each entry beside its control as the param's value. The
    chart does not need it: Vega-Lite accepts a value beside an expression and
    the expression wins. The page does. Vega draws an input from its signal's
    value before the chart's first run, and the expression is only read during
    that run, so without the copy every rebuilt chart showed each dropdown on
    its first option and each slider at its middle until the basemap had
    loaded.
    """
    spec = build_spec(make_frame(), controls={'PROJECTION': 'mercator', 'SIZE_EXP_OFF': True, 'COLOR_MIN': 0})
    opens = constants_of(spec)['DEFAULTS']
    assert (opens['PROJECTION'], opens['SIZE_EXP_OFF'], opens['COLOR_MIN']) == ('mercator', True, 0)
    bound = [param for param in spec['params'] if 'bind' in param]
    assert len(bound) == len(opens) == 57
    for param in bound:
        assert param['expr'] == f"DEFAULTS.{param['name']}", param['name']
        assert param['value'] == opens[param['name']], param['name']
        assert type(param['value']) is type(opens[param['name']]), param['name']
    # The bins a rule chose are an entry like any other, so they are copied too.
    by_name = {param['name']: param for param in spec['params']}
    for slider, rule in (('hist1_bins', 'hist1_rule'), ('hist2_bins', 'hist2_rule'), ('hist3_bins', 'hist3_rule')):
        assert by_name[slider]['value'] == by_name[rule]['value'] == opens[slider]
    # And the template it was built from is not the one that changed.
    template = load_template()
    assert constants_of(template)['DEFAULTS']['PROJECTION'] == 'naturalEarth1'
    assert not any('value' in param for param in template['params'] if 'bind' in param)


def test_the_numbers_the_chart_was_tuned_with_are_named_in_its_config():
    """A tolerance written out 49 times can be changed in 48 of them. Each
    such number has a name in the config's params -- constants: a value, and
    nothing that binds or computes it -- and the chart's expressions read the
    name. The two tables the expressions look things up in sit with them.
    """
    spec = load_template()
    constants = {p['name']: p for p in spec['config']['params']}
    assert all(set(p) == {'name', 'value'} for p in constants.values())
    assert {name: constants[name]['value'] for name in CONSTANTS} == CONSTANTS
    assert set(constants) == {*CONSTANTS, 'VAR_LABEL', 'LOG_TICKS', 'DEFAULTS'}
    assert not set(constants) & {p['name'] for p in spec['params']}
    body = json.dumps({key: value for key, value in spec.items() if key != 'config'})
    for name in constants:
        assert re.search(rf'\b{name}\b', body), f'{name} is never read'
    for literal in ('1e-9', "'.4~g'", '3.2e10', '4.4e8', "'%Y-%m-%d %H:%M'",
                    '[1, 10, 100, 1000, 10000]', '1e9', "'gnomonic'"):
        assert literal not in body, literal
    assert not re.search(r'\b361\b|Span / 6\b', body)
    # How the line of text over the map is set is a style of the config's, too.
    assert spec['config']['style']['readout'] == {
        'x': 8, 'y': 14, 'align': 'left', 'baseline': 'middle', 'fontSize': 12}
    assert layer(spec, 'map_readout')['mark'] == {
        'type': 'text', 'style': 'readout', 'fill': {'expr': 'BORDER'},
        'text': {'expr': "format(length(data('eq')), ',') + ' earthquakes'"}}


def test_the_template_fetches_no_quake_data_of_its_own():
    assert 'githubusercontent' not in json.dumps(load_template())


def test_points_link_to_usgs_in_a_new_tab():
    """Carried over from the Altair chart (#46): the point is the link. One
    beyond the globe's horizon is no point of this layer; see
    test_the_far_side_stays_in_the_map_unseen."""
    spec = load_template()
    points = layer(spec, 'map_points')
    assert points['encoding']['href'] == {'field': 'url', 'type': 'nominal'}
    assert spec['usermeta']['embedOptions']['loader']['target'] == '_blank'


def another_value(param):
    """A legal value for a bound param that is not its default."""
    bind = param['bind']
    if bind['input'] == 'select':
        return next(o for o in bind['options'] if o != param['value'])
    if bind['input'] == 'range':
        return bind['min'] if param['value'] != bind['min'] else bind['max']
    if bind['input'] == 'checkbox':
        return not param['value']
    return '#123456'  # a colour input


def test_every_bound_param_survives_a_refresh():
    """A control that is not carried over snaps back to its default whenever
    the table's rows change. The list is read from the template, so a new
    control cannot be left off it.
    """
    bound = [p for p in params_of(load_template()).values() if 'bind' in p]
    assert set(BOUND_PARAMS) == {p['name'] for p in bound}
    controls = {p['name']: another_value(p) for p in bound}
    built = params_of(build_spec(make_frame(), controls=controls))
    for name, value in controls.items():
        assert built[name]['value'] == value, name


# --- how many bins a histogram opens with --------------------------------------

def test_the_freedman_diaconis_rule_counts_bins():
    """A bin as wide as twice the middle half of the values, over the cube root
    of how many there are; and as many bins as it takes to span them all. The
    quartiles are interpolated linearly, as numpy and pandas do by default.
    """
    # 1..8: quartiles 2.75 and 6.25, so 2 * 3.5 / 2 = 3.5 wide; 7 / 3.5 = 2.
    assert freedman_diaconis_bins([1, 2, 3, 4, 5, 6, 7, 8]) == 2
    # 0..63: quartiles 15.75 and 47.25, so 2 * 31.5 / 4 = 15.75 wide; 63 / 15.75 = 4.
    assert freedman_diaconis_bins(list(range(64))) == 4
    # ...and 4, not 5 by a rounding error in the cube root or the division.
    assert freedman_diaconis_bins([v / 7 for v in range(64)]) == 4
    # A part of a bin is a bin: 0..99 is 99 / (2 * 49.5 / 100 ** (1 / 3)) = 4.64.
    assert freedman_diaconis_bins(list(range(100))) == 5
    # Which way the numbers run is all one: depth is handed over negative.
    assert freedman_diaconis_bins([-v for v in range(100)]) == 5
    assert type(freedman_diaconis_bins(list(range(100)))) is int


def test_the_rule_reads_only_the_values_that_are_there():
    nan = float('nan')
    assert freedman_diaconis_bins([1, None, 2, 3, nan, 4, 5, 6, None, 7, 8]) == 2


def test_the_rule_keeps_to_what_the_slider_can_show():
    """One far quake stretches the span without widening the bins, and the
    slider stops at 100."""
    assert freedman_diaconis_bins([*range(1000), 10 ** 6]) == 100
    assert freedman_diaconis_bins([*range(1000), 10 ** 6], high=40) == 40
    assert freedman_diaconis_bins([1, 2, 3, 4, 5, 6, 7, 8], low=3) == 3


def test_where_the_rule_has_no_answer_sturges_does():
    """Half the values alike or more, and the middle half has no width to
    divide by: most quakes have a `cdi`, an `mmi` and a `pager_sig` of 0. Then
    it is Sturges' rule, one more than the base-2 logarithm of the count.
    """
    assert freedman_diaconis_bins([0] * 90 + list(range(1, 11))) == 8   # ceil(log2(100)) + 1
    assert freedman_diaconis_bins([5.0, 5.0, 5.0, 5.0]) == 3            # no span at all
    assert freedman_diaconis_bins([4.2]) == 1
    assert freedman_diaconis_bins([]) == 1
    assert freedman_diaconis_bins([None, float('nan')]) == 1


def spread_frame(n: int = 64) -> pd.DataFrame:
    """`n` quakes whose time, magnitude and depth each step evenly, so the rule
    gives the same count for all three: 4 for 64 of them, 5 for 100."""
    frame = pd.concat([make_frame().iloc[[0]]] * n, ignore_index=True)
    frame['time'] = pd.to_datetime(pd.date_range('2026-09-01', periods=n, freq='1h'), utc=True)
    frame['mag'] = [2 + i / 16 for i in range(n)]
    frame['depth'] = [float(i * 3) for i in range(n)]
    frame['sig'] = [0] * (n - 4) + [100, 200, 300, 400]
    return frame


HIST_BINS = ('hist1_bins', 'hist2_bins', 'hist3_bins')
HIST_RULES = ('hist1_rule', 'hist2_rule', 'hist3_rule')
# Three variables these tests' rows give a count of 4 or 5 each, named here
# rather than left to the chart's defaults.
SHOWN = {'HIST1': 'time', 'HIST2': 'mag', 'HIST3': 'depth'}


def test_a_chart_opens_with_the_rule_s_bins():
    """Each histogram's bin slider starts where the rule puts it for the
    variable that histogram shows, and the spec says so in a param beside it.
    """
    template = params_of(load_template())
    for rule in HIST_RULES:
        assert 'bind' not in template[rule]
    params = params_of(build_spec(spread_frame(), controls=SHOWN))
    for bins, rule in zip(HIST_BINS, HIST_RULES, strict=True):
        assert params[bins]['value'] == 4, bins
        assert type(params[bins]['value']) is int
        assert params[rule]['value'] == 4, rule
    # By the variable each shows. Most of these have a `sig` of 0: Sturges, 7.
    params = params_of(build_spec(spread_frame(), controls={**SHOWN, 'HIST2': 'sig'}))
    assert [params[b]['value'] for b in HIST_BINS] == [4, 7, 4]
    assert [params[r]['value'] for r in HIST_RULES] == [4, 7, 4]


def test_the_rule_gives_way_to_a_slider_that_was_moved():
    """The chart reports each slider and what the rule had set it to. While the
    two agree nobody has moved it, and a chart built from new rows gets the
    rule's count for those rows. Once they differ the slider is the user's,
    and it is carried over like any other control.
    """
    untouched = {**SHOWN, 'hist1_bins': 4, 'hist1_rule': 4, 'hist2_bins': 4, 'hist2_rule': 4,
                 'hist3_bins': 4, 'hist3_rule': 4}
    params = params_of(build_spec(spread_frame(100), controls=untouched))
    assert [params[b]['value'] for b in HIST_BINS] == [5, 5, 5]
    assert [params[r]['value'] for r in HIST_RULES] == [5, 5, 5]

    moved = {**untouched, 'hist2_bins': 40}
    params = params_of(build_spec(spread_frame(100), controls=moved))
    assert [params[b]['value'] for b in HIST_BINS] == [5, 40, 5]
    # What the rule says is still reported, so the slider stays the user's.
    assert [params[r]['value'] for r in HIST_RULES] == [5, 5, 5]

    # A picker changed and its slider left alone: the next chart fits the new variable.
    switched = {**untouched, 'HIST3': 'sig'}
    params = params_of(build_spec(spread_frame(), controls=switched))
    assert [params[b]['value'] for b in HIST_BINS] == [4, 4, 7]


def test_the_chart_reports_what_the_rule_set():
    assert set(HIST_RULES) < set(OBSERVED_SIGNALS)
    assert not set(HIST_RULES) & set(BOUND_PARAMS)


def test_the_unused_variable_param_is_gone():
    text = json.dumps(load_template())
    assert '"VAR"' not in text and 'varExtent' not in text


# Where Jonathan set the chart to open, on 2026-11-30: see
# docs/superpowers/specs/2026-11-30-histogram-log-axes-design.md.
OPENS_ON = {
    'PROJECTION': 'naturalEarth1', 'zoom_log': 0.6, 'rotate0_deg': 180,
    'WATER_H': 230, 'WATER_S': 100, 'WATER_L': 95, 'LAND_H': 200, 'LAND_S': 75, 'LAND_L': 90,
    'COLOR_SCHEME': 'turbo',
    'SIZE_VAR': 'mag', 'SIZE_EXP_LOG': 0.7, 'SIZE_MIN': 0.02,
    'COLOR_VAR': 'sig', 'COLOR_EXP_LOG': 0, 'COLOR_MIN': 0,
    'OPACITY_VAR': 'mmi', 'OPACITY_EXP_LOG': 0.4, 'OPACITY_MIN': 0.1,
    'SHAPE_VAR': 'alert', 'FILL_VAR': 'is_sig', 'FILTERED_OPACITY': 0.15,
    'HIST1': 'time', 'HIST2': 'sig', 'HIST3': 'mmi',
    'HEAT_X': 'mmi', 'HEAT_X_LOG': True, 'HEAT_Y': 'depth', 'HEAT_Y_LOG': True,
    'HEAT_COLOR': 'sig', 'CELL_METRIC': 'max', 'HEAT_EXP_LOG': -0.1,
    'HEAT_OPACITY': 'count', 'HEAT_OPACITY_METRIC': 'mean', 'HEAT_OPACITY_EXP_LOG': 0,
}


def test_the_chart_opens_where_jonathan_set_it():
    """Each on a value its own control can show: a slider's within its range, a
    picker's among its options."""
    spec = load_template()
    params = params_of(spec)
    assert {name: params[name]['value'] for name in OPENS_ON} == OPENS_ON
    for name, value in OPENS_ON.items():
        bind = params[name]['bind']
        if bind['input'] == 'range':
            assert bind['min'] <= value <= bind['max'], name
        elif bind['input'] == 'select':
            assert value in bind['options'], name


def test_spin_runs_once_round_the_world_from_0_to_360():
    """Jonathan: "spin e-w: 180, and adjust the slider range so that it goes
    from 0 to 360". The projection and the horizon filter read the angle only
    through sines and cosines, so 0 to 360 turns the world as -180 to 180 did;
    180 opens on the Pacific."""
    params = params_of(load_template())
    assert params['rotate0_deg']['bind'] == {
        'input': 'range', 'name': 'Spin E–W', 'min': 0, 'max': 360, 'step': 0.1,
        'element': '#map_controls'}
    assert params['rotate0_deg']['value'] == 180
    # North up, no tilt or roll, and no minutes on any angle.
    for angle in ('rotate0_min', 'rotate1_deg', 'rotate1_min', 'rotate2_deg'):
        assert params[angle]['value'] == 0, angle


def test_every_quake_layer_has_its_own_name():
    """The headless check finds each layer's marks by this name."""
    quake = [u for u in units(load_template()) if u.get('data') == {'name': 'eq'}]
    names = [u.get('name') for u in quake]
    assert all(names) and len(set(names)) == len(names), names


def test_time_is_a_variable_like_any_other():
    """The time histogram was a view of its own, padded a UTC day each side and
    then one percent. Now time is one of the variables any histogram can show,
    binned over the span from the first quake to the last.
    """
    text = json.dumps(load_template())
    for gone in ('utcOffset', 'timeExtent', 'timePad', 'timeSpan', 'time_bins',
                 'BRUSH_TIME', 'time_view', 'time_all'):
        assert gone not in text, gone


def test_time_bins_never_parse_a_date():
    """Rows carry epoch milliseconds; time() and timeOffset() read local time."""
    text = json.dumps(load_template())
    assert 'time(datum' not in text and 'timeOffset(' not in text


# --- build_spec -------------------------------------------------------------

def test_rows_go_inline_under_eq():
    spec = build_spec(make_frame())
    assert len(rows_of(spec)) == 3


def test_time_becomes_utc_epoch_milliseconds():
    """The template's timeExtent is timeOffset() over raw data('eq'), which
    does not parse dates. ISO strings came out NaN -> NaN and broke the time
    axis; epoch milliseconds are numbers it can offset.
    """
    times = [r['time'] for r in rows_of(build_spec(make_frame()))]
    assert all(isinstance(t, int) for t in times)
    assert times[0] == int(pd.Timestamp('2026-09-01T03:00:00Z').timestamp() * 1000)


def test_iso_string_times_from_the_table_work_too():
    """derived_virtual_data hands the times back as strings."""
    df = make_frame()
    df['time'] = df['time'].map(lambda t: t.isoformat())
    assert rows_of(build_spec(df)) == rows_of(build_spec(make_frame()))


def test_missing_values_become_null_and_the_spec_is_plain_json():
    df = make_frame()
    df.loc[1, 'depth'] = float('nan')
    spec = build_spec(df)
    json.dumps(spec, allow_nan=False)  # raises on NaN
    assert None in [r['depth'] for r in rows_of(spec)]


def test_a_missing_time_is_null_not_the_int64_minimum():
    """NaT cast straight to int64 is -9223372036854775808: a date 292 million
    years ago that drags the time domain with it, silently.
    """
    df = make_frame()
    df.loc[0, 'time'] = pd.NaT
    times = [r['time'] for r in rows_of(build_spec(df))]
    assert None in times
    assert all(t is None or t > 0 for t in times)


def test_the_chart_draws_depth_downwards():
    """USGS gives depth as kilometres below the surface, so a deeper quake is
    a larger number. The chart is handed the negative, so that deeper is lower
    on an axis, smaller as a point and darker on the colour scale. The table
    keeps the figure USGS gave.
    """
    df = make_frame()
    df.loc[2, 'depth'] = float('nan')
    df.loc[1, 'depth'] = 0.0
    depths = {r['place']: r['depth'] for r in rows_of(build_spec(df))}
    assert depths == {'B place': -372.0, 'A place': 0.0, 'C place': None}
    assert str(depths['A place']) == '0.0'   # not -0.0
    assert make_frame()['depth'].tolist() == [372.0, 8.0, 40.5]


def test_only_the_columns_the_template_reads_are_sent():
    """Every filter re-sends the rows, so what no picker offers stays behind.
    Every variable a picker does offer has to be there.
    """
    keys = set(rows_of(build_spec(make_frame()))[0])
    assert keys == set(KEPT_COLUMNS)
    params = params_of(load_template())
    offered = {option for name in ('SIZE_VAR', 'HIST1', 'HEAT_X', 'SHAPE_VAR')
               for option in params[name]['bind']['options']}
    assert offered <= keys, offered - keys


def test_a_non_dict_camera_is_ignored():
    assert build_spec(make_frame(), controls=['zoom_log', 3]) == build_spec(make_frame())


def test_row_order_does_not_change_the_spec():
    """A table sort must not look like new data: dash-vega-components tears the
    view down whenever the spec differs at all.
    """
    df = make_frame()
    assert build_spec(df) == build_spec(df.iloc[::-1].reset_index(drop=True))


def test_the_camera_carries_over():
    camera = {'PROJECTION': 'mercator', 'zoom_log': 2.5, 'rotate0_deg': -75}
    params = params_of(build_spec(make_frame(), controls=camera))
    assert params['PROJECTION']['value'] == 'mercator'
    assert params['zoom_log']['value'] == 2.5
    assert params['rotate0_deg']['value'] == -75


def test_unknown_and_missing_camera_values_are_ignored():
    default = build_spec(make_frame())
    spec = build_spec(make_frame(), controls={'zoom_log': None, 'BRUSH_MAP': {'x': 1}, 'nope': 3})
    assert spec == default


def test_the_template_itself_is_never_modified():
    before = copy.deepcopy(load_template())
    build_spec(make_frame(), controls={'zoom_log': 2.9})
    assert load_template() == before


@pytest.mark.parametrize('empty', [pd.DataFrame(), None])
def test_no_rows_means_no_spec(empty):
    assert build_spec(empty) is None


# --- refresh: what the chart callback sends ---------------------------------

def records(df):
    """The table hands rows over the way derived_virtual_data does."""
    out = df.copy()
    out['time'] = out['time'].map(lambda t: t.isoformat())
    return out.to_dict('records')


def test_new_rows_send_a_spec_and_a_digest():
    r = refresh(records(make_frame()), controls=None, last_digest=None)
    assert r.spec is not None and r.digest and not r.empty


def test_a_sort_after_moving_the_camera_sends_nothing():
    """The rebuild would otherwise wipe the brushes: the camera the user just
    moved makes the new spec differ from the one on screen, even though not
    one row changed.
    """
    first = refresh(records(make_frame()), controls=None, last_digest=None)
    sorted_rows = records(make_frame().iloc[::-1].reset_index(drop=True))
    again = refresh(sorted_rows, controls={'rotate0_deg': -75}, last_digest=first.digest)
    assert again.spec is None and not again.empty
    assert again.digest == first.digest


def test_different_rows_rebuild_and_carry_the_camera():
    first = refresh(records(make_frame()), controls=None, last_digest=None)
    fewer = records(make_frame().iloc[:2])
    r = refresh(fewer, controls={'rotate0_deg': -75}, last_digest=first.digest)
    assert r.spec is not None and r.digest != first.digest
    assert params_of(r.spec)['rotate0_deg']['value'] == -75


@pytest.mark.parametrize('data', [None, []])
def test_no_rows_is_empty(data):
    r = refresh(data, controls=None, last_digest='abc')
    assert r.empty and r.spec is None and r.digest is None


# `signal`, not `expr`: Vega-Lite 5.20 rejects an expr for a scheme's name and
# passes a signal through to Vega, which takes one.
# The same for where along the scheme the scale starts: a number in Vega-Lite's
# schema, a signal in what Vega takes.
RAMP = {'scheme': {'signal': 'COLOR_SCHEME'}, 'extent': [{'signal': 'COLOR_MIN'}, 1]}
# A legend's ticks are labelled in the variable's own units; see the shifts.
REAL_UNITS = "{0} ? format(datum.value + {0}, NUMBER_FORMAT) : datum.label"


def colour_labels(prefix, scale, exponent, shift, time=False):
    """The params that say which values a colour legend labels and which of
    its labels show, in the order the template lists them.

    Vega labels a bar at the round numbers d3 picks for its scale's range,
    about four of them on a 200 px bar, and at the range's two ends instead
    when that gives fewer than three. The `Tick` params are d3's own steps
    (d3-array's tickSpec), operation for operation but one, so that they come
    out the same to the last bit. The one is the power of ten. Vega's
    expressions have no `log10`, so it is `log(step) / LN10`, which can fall
    one short beside a power of ten; d3's factor makes that up for spans from
    about 4e-21 to 4e23, far wider than any in the catalogue. Each round number
    is `(i1 + i) / -inc` or `(i1 + i) * inc`, as d3 has it: the `+ 0` of the
    first one turns a negative zero into a zero, which prints without a sign.

    A strong contrast squeezes those round numbers to one end of the bar, and
    Vega's own thinning, which keeps every other label and the last, left as
    few as one. So the legend is given its values and thins its own labels,
    from the bottom of the bar up: a label shows if its box clears the box of
    the last label shown below it by LEGEND_GAP. The boxes are Vega's: a label
    at y = (1 - perc) * LEGEND_BAR, LEGEND_LABEL tall, stood on its tick at the
    bar's foot, hung from it at the top, centred anywhere else. Where fewer
    than three round numbers show, the bar also labels its middle and its top,
    which always show; a round number then shows only where it also clears the
    next of them above it. The middle is the value halfway up the bar, rounded
    to the fewest significant figures, one to four, of the printed value that
    keep it inside the range and within LEGEND_MID_SLACK of the bar's middle
    (a time to the nearest day, under the same test), or exact if none does.
    The top is the range's highest value.

    Where the two ends of the range come out the same once raised to the
    contrast, as whenever a "No contrast" box is ticked, d3 puts every value at
    the middle of the bar; nothing is added there. With no range there are no
    values, and with a range of one value there is one.
    """
    a, b = f"domain('{scale}')[0]", f"domain('{scale}')[1]"
    step, power, factor, inc, i1, i2 = (f'{prefix}Tick{name}' for name in ('Step', 'Power', 'Factor', 'Inc', 'First', 'Last'))
    flat, low, span, ticks, count, cand, perc, top, bottom = (
        f'{prefix}{name}' for name in ('Flat', 'PowLo', 'PowSpan', 'Ticks', 'Candidates', 'Cand', 'Perc', 'Top', 'Bottom'))
    kept = [f'{prefix}Kept{k}' for k in range(7)]
    rounds, topup = f'{prefix}ShownRound', f'{prefix}TopUp'
    exact, digit, mids, day, mid, mperc, mtop, mbottom = (
        f'{prefix}{name}' for name in ('MidExact', 'MidPower', 'Mids', 'MidDay', 'Mid', 'MidPerc', 'MidTop', 'MidBottom'))
    below = [f'{prefix}Below{k}' for k in range(7)]
    show = [f'{prefix}Show{k}' for k in range(7)]
    error = f'{step} / pow(10, {power})'
    up = f'round({a} * -{inc})', f'round({a} / {inc})'
    down = f'round({b} * -{inc})', f'round({b} / {inc})'

    def share(v):
        return f'{flat} ? 0.5 : (pow({v}, {exponent}) - {low}) / {span}'

    def box_top(p):
        return f'(1 - {p}) * LEGEND_BAR - ({p} <= 0 ? LEGEND_LABEL : {p} >= 1 ? 0 : LEGEND_LABEL / 2)'

    def box_bottom(p):
        return f'(1 - {p}) * LEGEND_BAR + ({p} <= 0 ? 0 : {p} >= 1 ? LEGEND_LABEL : LEGEND_LABEL / 2)'

    printed = f'({exact} + {shift})'

    def rounded(k):
        m, back = (digit, f'-{digit}') if k == 1 else (f'{digit} - {k - 1}', f'{k - 1} - {digit}')
        return (f'({m} >= 0 ? round({printed} / pow(10, {m})) * pow(10, {m}) '
                f': round({printed} * pow(10, {back})) / pow(10, {back})) - {shift}')

    def near(v):
        return f'{v} > {a} && {v} < {b} && abs((pow({v}, {exponent}) - {low}) / {span} - 0.5) <= LEGEND_MID_SLACK'

    def candidate(k):
        tick = f'{inc} < 0 ? ({i1} + {k}) / -{inc} : ({i1} + {k}) * {inc}'
        return f'{count} > {k} ? ({ticks} >= 3 ? ({tick}) : {a if k == 0 else b}) : NaN'

    params = {
        step: f'({b} - {a}) / max(2, 2 * floor(LEGEND_BAR / 100))',
        power: f'floor(log({step}) / LN10)',
        factor: f'{error} >= sqrt(50) ? 10 : {error} >= sqrt(10) ? 5 : {error} >= sqrt(2) ? 2 : 1',
        inc: f'{power} < 0 ? -(pow(10, -{power}) / {factor}) : pow(10, {power}) * {factor}',
        i1: f'{inc} < 0 ? ({up[0]} / -{inc} < {a} ? {up[0]} + 1 : {up[0]}) : ({up[1]} * {inc} < {a} ? {up[1]} + 1 : {up[1]})',
        i2: f'{inc} < 0 ? ({down[0]} / -{inc} > {b} ? {down[0]} - 1 : {down[0]}) : ({down[1]} * {inc} > {b} ? {down[1]} - 1 : {down[1]})',
        flat: f'!({b} - {a}) || !isFinite({b} - {a}) || pow({b}, {exponent}) === pow({a}, {exponent})',
        low: f'pow({a}, {exponent})',
        span: f'pow({b}, {exponent}) - pow({a}, {exponent})',
        ticks: f'{i2} - {i1} + 1',
        count: f'!isFinite({b} - {a}) ? 0 : !({b} - {a}) ? 1 : {ticks} >= 3 ? min({ticks}, 7) : 2',
        cand: '[' + ', '.join(candidate(k) for k in range(7)) + ']',
        perc: '[' + ', '.join(share(f'{cand}[{k}]') for k in range(7)) + ']',
        top: '[' + ', '.join(box_top(f'{perc}[{k}]') for k in range(7)) + ']',
        bottom: '[' + ', '.join(box_bottom(f'{perc}[{k}]') for k in range(7)) + ']',
    }
    for k in range(7):
        prev = '1 / 0' if k == 0 else kept[k - 1]
        params[kept[k]] = f'isFinite({cand}[{k}]) && {prev} - {bottom}[{k}] >= LEGEND_GAP ? {top}[{k}] : {prev}'
    params[rounds] = ' + '.join(f'({kept[k]} < {"1 / 0" if k == 0 else kept[k - 1]})' for k in range(7))
    params[topup] = f'!{flat} && {count} >= 2 && {rounds} < 3'
    params[exact] = f'pow({low} + 0.5 * {span}, 1 / {exponent})'
    params[digit] = f'floor(log(abs({printed})) / LN10)'
    params[mids] = '[' + ', '.join(rounded(k) for k in range(1, 5)) + ']'
    chain = ' : '.join(f'{near(f"{mids}[{k}]")} ? {mids}[{k}]' for k in range(4)) + f' : {exact}'
    if time:
        params[day] = f'round({printed} / DAY_MS) * DAY_MS - {shift}'
        params[mid] = f"HEAT_COLOR === 'time' ? ({near(day)} ? {day} : {exact}) : {chain}"
    else:
        params[mid] = chain
    params[mperc] = share(mid)
    params[mtop] = box_top(mperc)
    params[mbottom] = box_bottom(mperc)
    for k in range(7):
        prev = '1 / 0' if k == 0 else show[k - 1]
        params[below[k]] = f'{topup} && {mperc} < {perc}[{k}] ? min({prev}, {mtop}) : {prev}'
        clears_above = f'({mperc} > {perc}[{k}] ? {top}[{k}] - {mbottom} : {top}[{k}] - LEGEND_LABEL) >= LEGEND_GAP'
        params[show[k]] = (f'isFinite({cand}[{k}]) && {below[k]} - {bottom}[{k}] >= LEGEND_GAP && (!{topup} || {clears_above}) '
                           f'? {top}[{k}] : {below[k]}')
    listed = [f'{count} > {k} ? {cand}[{k}] : {count} === {k} ? {mid} : {b}' for k in range(7)]
    listed += [f'{count} === 7 ? {mid} : {b}', b]
    params[f'{prefix}Values'] = f'slice([{", ".join(listed)}], 0, {count} + ({topup} ? 2 : 0))'
    flags = [f'{count} > {k} ? {show[k]} < {below[k]} : {topup}' for k in range(7)] + [topup, topup]
    params[f'{prefix}Shown'] = '[' + ', '.join(flags) + ']'
    return params


def colour_label_expr(prefix, off, shift, time=False):
    """A colour legend's label: blank with the box ticked, where the label is
    not shown, or where its value is not a number. A round number reads as it
    did; the middle and top the legend adds read to five significant figures,
    and a time as its day.
    """
    timed = f"HEAT_COLOR === 'time' ? utcFormat(datum.value + {shift}, '%b %d') : " if time else ''
    return (f"{off} || !{prefix}Shown[datum.index] || !isFinite(datum.value) ? '' : " + timed
            + f"datum.index >= {prefix}Candidates ? format(datum.value + {shift}, LEGEND_FORMAT) : " + REAL_UNITS.format(shift))


def exact_bar(scale, exponent):
    """What a colour legend's bar is filled with: 17 stops, evenly spaced up
    the bar, each the scale's colour for the value that stands there.

    Vega fills a bar from the scale's colours at about fifteen round values of
    the variable and blends between them. A contrast far from 1 bunches those
    at one end, and most of the bar becomes one blend that can lack colours
    the chart is drawn in: measured, up to 221 of 255 out. Nothing in a legend
    asks for stops spaced along the bar, so they are written out. A power
    scale puts the value v a share (v^e - lo^e) / (hi^e - lo^e) of the way up,
    so the value a share f of the way up is (lo^e + f (hi^e - lo^e))^(1/e).
    Spaced so, the stops are as far from the scale at one contrast as at any
    other; how far depends on the scheme and the colour floor. On turbo from a
    floor of 0, where the chart opens since 2026-11-30, the colour furthest
    from the bar is, in its worst channel, 16.6 of 255 off with 9 stops, 8.0
    with 13, 5.1 with 17 and 3.2 with 25 (7.9, 5.2, 4.1 and 2.0 from the old
    floor of 0.2). docs/check_layout.mjs allows a mark 10. Fewer stops are
    cheaper: each bar drawn adds its stops to the page until the chart is
    rebuilt.

    With the box ticked the power is 0, which has no root; every mark is then
    the one colour the scale gives anything, and so is the bar. With nothing in
    view the scale has no range, nothing is coloured, and there is no bar.
    """
    lo, hi = f"pow(domain('{scale}')[0], {exponent})", f"pow(domain('{scale}')[1], {exponent})"
    stops = ', '.join(
        f"{{offset: {k / 16}, color: scale('{scale}', pow({lo} + {k / 16} * ({hi} - {lo}), 1 / {exponent}))}}"
        for k in range(17))
    return {'gradient': {'fill': {'value': {'expr': (
        f"!isFinite(domain('{scale}')[0]) ? 'transparent' : "
        f"{exponent}_OFF ? scale('{scale}', domain('{scale}')[0]) : "
        f"{{gradient: 'linear', x1: 0, y1: 1, x2: 0, y2: 0, stops: [{stops}]}}")}}}}


def test_every_data_colour_uses_trimmed_magma_on_the_picked_variable():
    """One shared colour scale, one scheme, one legend title.

    The layers that colour by the picked variable share a scale and a single
    legend, so they have to agree. As the chart opens, the scheme's darkest
    fifth is left out: magma's is close to the chart's #0e0435 background, and
    most quakes sit at the low end of any variable, so they would all but
    vanish at the black end. A slider moves that floor.
    """
    # The scheme and how much of it is used: once, in the config, for every
    # scale that runs along a ramp -- `heatmap` is the ramp a rect is given.
    assert load_template()['config']['range'] == {'ramp': RAMP, 'heatmap': RAMP}
    assert json.dumps(load_template()['vconcat']).count('COLOR_SCHEME') == 0
    assert json.dumps(load_template()['vconcat']).count('COLOR_MIN') == 0
    colours = []
    for node in nodes(load_template()):
        colour = node.get('encoding', {}).get('color')
        if not colour:
            continue
        for definition in (colour, colour.get('condition', {})):
            if 'field' in definition:
                colours.append((node.get('name'), definition))
    # The map's points, the far side's unseen marks, which keep the scale's
    # range whole, and the histograms' bars. The heatmap's cells are on a scale
    # of their own, through `fill`: see the heatmap's tests.
    assert [d for d, _ in colours] == ['map_far', 'map_points', 'hist1_filtered', 'hist2_filtered', 'hist3_filtered']
    for name, definition in colours:
        assert definition['field'] == 'color_value', name
        assert definition.get('scale') == {
            'type': 'pow', 'exponent': {'expr': 'COLOR_EXP'}}, name
        # `signal`, not `expr`: Vega-Lite 5.20 hands a legend title's expr to
        # Vega untranslated, and the legend then reads "null".
        # One colour scale, and one legend for it: the map's, beside the map.
        # With the contrast off every quake is one colour and the scale puts
        # every tick at the middle of the bar, where Vega drew the first label
        # and the last on top of each other. The bar is left bare instead.
        wanted = {'title': {'signal': 'VAR_LABEL[COLOR_VAR]'},
                  'labelExpr': colour_label_expr('colour', 'COLOR_EXP_OFF', 'colourShift'),
                  # Its own values, and its own thinning: see colour_labels().
                  'values': {'expr': 'colourValues'},
                  'labelOverlap': False,
                  # Vega-Lite names the one colour scale the views share `color`.
                  'encoding': exact_bar('color', 'COLOR_EXP'),
                  } if name in ('map_points', 'map_far') else None
        # The far side's layer carries the points' legend word for word: in the
        # same view, a layer's `legend: null` turns the legend they share off
        # (Vega-Lite warns of conflicting "disable" and takes true), and a layer
        # with none would add its defaults to it.
        assert definition.get('legend', 'unset') == wanted, name
        calculated = {t.get('as'): t.get('calculate') for t in layer(load_template(), name)['transform']}
        assert 'datum[COLOR_VAR]' in calculated.get('color_value', ''), name
        assert 'colourShift' in calculated['color_value'], name


# Every quantitative variable but where the quake was: the map shows that.
POINT_VARS = ['mag', 'depth', 'sig', 'cdi', 'felt', 'mmi', 'mag_sig', 'pager_sig', 'dyfi_sig']
POINT_LABELS = ['Magnitude', 'Depth', 'Significance', 'CDI', 'Felt reports', 'MMI',
                'Mag sig', 'Pager sig', 'DYFI sig']
SHAPE_VARS = ['tsunami', 'alert', 'is_sig']


def test_pickers_choose_what_drives_each_point():
    spec = load_template()
    params = params_of(spec)
    # Size by magnitude, colour by significance and opacity by measured shaking.
    for name, default in (('SIZE_VAR', 'mag'), ('COLOR_VAR', 'sig'), ('OPACITY_VAR', 'mmi')):
        assert params[name]['value'] == default
        assert params[name]['bind']['options'] == POINT_VARS
        assert params[name]['bind']['labels'] == POINT_LABELS
    enc = layer(spec, 'map_points')['encoding']
    assert enc['size']['field'] == 'size_value'
    # The contrast itself, zero included: a pow scale with an exponent of 0
    # draws every point at the middle of its range, and a contrast of zero is
    # meant to draw every point alike.
    # From the lowest value drawn, not from zero: the floor is the smallest quake.
    assert enc['size']['scale'] == {
        'type': 'pow', 'zero': False, 'exponent': {'expr': 'SIZE_EXP'},
        'range': [{'expr': 'SIZE_MIN * POINT_AREA'}, {'expr': 'POINT_AREA'}]}
    assert enc['opacity']['field'] == 'opacity_value'
    assert enc['opacity']['scale'] == {
        'type': 'pow', 'exponent': {'expr': 'OPACITY_EXP'}, 'range': [{'expr': 'OPACITY_MIN'}, 1]}
    assert enc['color']['condition']['field'] == 'color_value'


def test_a_contrast_slider_moves_in_powers_of_ten_and_a_box_turns_it_off():
    """Under each picker, a slider for its scale's exponent: past 1 it spreads
    the top of the range apart, which is where the big quakes are.

    The slider holds the exponent's logarithm, from -1 to 1, so the contrast
    runs from a tenth to ten with as much of the track below 1 as above it. Size
    opens at 0.7, colour at 0 and opacity at 0.4. No power of ten is zero, so a box under
    the slider overrides it: ticked, the contrast is 0 and every point is drawn
    alike, wherever the slider stands.
    """
    spec = load_template()
    params = params_of(spec)
    names = [p['name'] for p in spec['params']]
    for name, label, opens in (('SIZE_EXP', 'Size', 0.7), ('COLOR_EXP', 'Colour', 0),
                               ('OPACITY_EXP', 'Opacity', 0.4)):
        slider, box = f'{name}_LOG', f'{name}_OFF'
        assert params[slider]['value'] == opens
        assert params[slider]['bind'] == {
            'input': 'range', 'name': f'{label} contrast', 'min': -1, 'max': 1, 'step': 0.1,
            'element': '#point_controls'}
        assert params[box]['value'] is False
        assert params[box]['bind'] == {
            'input': 'checkbox', 'name': 'No contrast', 'element': '#point_controls'}
        # What every scale reads is worked out from the two, and has no control.
        assert params[name] == {'name': name, 'expr': f'{box} ? 0 : pow(10, {slider})'}
        # The slider, then its box, then what they make.
        at = names.index(slider)
        assert names[at:at + 3] == [slider, box, name]


def test_the_heatmap_has_a_contrast_of_its_own():
    """The same pair the points' colour has, a slider in powers of ten and a
    box that turns the contrast off, for the cells alone. They stand with the
    heatmap's other controls above the chart, under its colour's picker and
    statistic, and are named as the points' colour contrast is.
    """
    spec = load_template()
    params = params_of(spec)
    names = [p['name'] for p in spec['params']]
    assert params['HEAT_EXP_LOG']['value'] == -0.1
    assert params['HEAT_EXP_LOG']['bind'] == {
        'input': 'range', 'name': 'Colour contrast', 'min': -1, 'max': 1, 'step': 0.1,
        'element': '#heat_controls'}
    assert params['HEAT_EXP_OFF']['value'] is False
    assert params['HEAT_EXP_OFF']['bind'] == {
        'input': 'checkbox', 'name': 'No contrast', 'element': '#heat_controls'}
    assert params['HEAT_EXP'] == {'name': 'HEAT_EXP', 'expr': 'HEAT_EXP_OFF ? 0 : pow(10, HEAT_EXP_LOG)'}
    at = names.index('HEAT_EXP_LOG')
    assert names[at:at + 3] == ['HEAT_EXP_LOG', 'HEAT_EXP_OFF', 'HEAT_EXP']
    # Nothing but the cells reads it, and the cells read no other contrast.
    # They read it for the scale's exponent and in the legend: its labels' box,
    # and the bar's stops, which undo the power.
    views, cells = json.dumps(spec['vconcat']), json.dumps(layer(spec, 'heat_filtered'))
    assert views.count('HEAT_EXP') == cells.count('HEAT_EXP') > 0
    assert 'COLOR_EXP' not in cells


def test_sliders_set_the_floor_of_size_and_of_opacity():
    """Where each scale's range starts, as a share of where it ends: 361 square
    pixels for size, which is Vega-Lite's own largest point, and fully opaque
    for opacity. Both scales run from the lowest value drawn, so a floor is the
    smallest quake on the map, or the faintest.

    Opacity opens at 0.01, the faintest point all but invisible, as it was
    before there was a slider. Size opens at 0.3: by magnitude that is about
    the size the smallest quake had when the scale ran from zero.
    """
    spec = load_template()
    params = params_of(spec)
    names = [p['name'] for p in spec['params']]
    for name, label, above, opens in (('SIZE_MIN', 'Size', 'SIZE_EXP', 0.02),
                                      ('OPACITY_MIN', 'Opacity', 'OPACITY_EXP', 0.1)):
        assert params[name]['value'] == opens
        assert params[name]['bind'] == {
            'input': 'range', 'name': f'{label} floor', 'min': 0, 'max': 1, 'step': 0.01,
            'element': '#point_controls'}
        # Last in its column of the Points block, under the contrast's slider
        # and box.
        assert names.index(name) == names.index(above) + 1


def test_a_slider_sets_how_far_down_its_scheme_the_colour_scale_starts():
    """The colour's floor, as size and opacity have theirs: the share of the
    scheme left out at its dark end. It opens at 0.2, where it was fixed before
    there was a slider, and goes down to 0, the whole scheme. At 1 every quake
    has the scheme's last colour. The heatmap's cells and the histograms' bars
    follow, since every colour scale takes its range from the one place.
    """
    spec = load_template()
    params = params_of(spec)
    names = [p['name'] for p in spec['params']]
    assert params['COLOR_MIN']['value'] == 0
    assert params['COLOR_MIN']['bind'] == {
        'input': 'range', 'name': 'Colour floor', 'min': 0, 'max': 1, 'step': 0.01,
        'element': '#point_controls'}
    # Last in the colour's column of the Points block, as the other floors are
    # in theirs.
    assert names.index('COLOR_MIN') == names.index('COLOR_EXP') + 1
    for ramp in spec['config']['range'].values():
        assert ramp['extent'] == [{'signal': 'COLOR_MIN'}, 1]


def test_a_picker_chooses_what_sets_each_points_shape():
    spec = load_template()
    params = params_of(spec)
    assert params['SHAPE_VAR']['value'] == 'alert'
    assert params['SHAPE_VAR']['bind'] == {
        'input': 'select', 'name': 'Point shape', 'element': '#point_controls',
        'options': SHAPE_VARS, 'labels': ['Tsunami', 'Alert', 'Significant']}
    # After the three pairs, so it heads a fourth column of the Points block.
    names = [p['name'] for p in spec['params']]
    assert names.index('SHAPE_VAR') == names.index('OPACITY_MIN') + 1
    unit = layer(spec, 'map_points')
    # A circle mark has one shape. A point mark is hollow unless told otherwise.
    assert {key: unit['mark'][key] for key in ('type', 'filled', 'strokeWidth')} == {
        'type': 'point', 'filled': True, 'strokeWidth': 1.5}
    calculated = {t.get('as'): t.get('calculate') for t in unit['transform']}
    # Booleans read yes and no; an alert reads as its level; a blank is its own kind.
    assert calculated['shape_value'] == (
        "datum[SHAPE_VAR] === true ? 'yes' : datum[SHAPE_VAR] === false ? 'no' : "
        "isValid(datum[SHAPE_VAR]) ? '' + datum[SHAPE_VAR] : 'none'")
    shape = unit['encoding']['shape']
    assert (shape['field'], shape['type']) == ('shape_value', 'nominal')
    # The levels in their own order, not the alphabet's, and all of them in the
    # legend whether or not a quake on screen has one.
    assert shape['scale']['domain'] == {
        'expr': "SHAPE_VAR === 'alert' ? ['green', 'yellow', 'orange', 'red'] : ['no', 'yes']"}
    assert shape['legend']['title'] == {'signal': 'VAR_LABEL[SHAPE_VAR]'}


def test_a_picker_chooses_how_much_of_each_point_is_filled():
    """By a boolean, a quake is filled where it is true and an outline where
    it is false. By a number, every quake has its outline and the fill's
    opacity runs from nothing at the variable's lowest to solid at its highest.
    "Always" draws every quake as a boolean draws a true one and "None" as it
    draws a false one, whatever the data says.

    Vega-Lite's `filled` belongs to the whole mark, not to a point, so every
    point carries a fill and an outline in the same colour and the two
    opacities decide how much of each shows.
    """
    spec = load_template()
    params = params_of(spec)
    # Opens on the yes-or-no of the score, Significant: filled where USGS
    # counts a quake significant, an outline where it does not.
    assert params['FILL_VAR']['value'] == 'is_sig'
    assert params['FILL_VAR']['bind'] == {
        'input': 'select', 'name': 'Point fill', 'element': '#point_controls',
        'options': ['always', 'none', 'tsunami', 'is_sig', *POINT_VARS],
        'labels': ['Always', 'None', 'Tsunami', 'Significant', *POINT_LABELS]}
    # Straight after the shape picker, so it sits under it in the fourth column.
    names = [p['name'] for p in spec['params']]
    assert names.index('FILL_VAR') == names.index('SHAPE_VAR') + 1
    # The two that read no column: a fill level of their own, or null.
    assert params['fillFixed']['expr'] == "FILL_VAR === 'always' ? 1 : FILL_VAR === 'none' ? 0 : null"
    assert names.index('fillFixed') > names.index('FILL_VAR')
    assert params['fillByFlag']['expr'] == "FILL_VAR === 'tsunami' || FILL_VAR === 'is_sig'"
    assert params['fillExtent']['expr'] == "extent(pluck(data('eq'), FILL_VAR))"
    assert params['fillSpan']['expr'] == '(fillExtent[1] - fillExtent[0]) || 1'
    unit = layer(spec, 'map_points')
    calculated = {t.get('as'): t.get('calculate') for t in unit['transform']}
    # How solid the fill is, from 0 to 1. A quake with no value has no fill.
    assert calculated['fill_level'] == (
        'isValid(fillFixed) ? fillFixed : '
        'fillByFlag ? (datum[FILL_VAR] === true ? 1 : 0) : '
        'isValid(datum[FILL_VAR]) ? (datum[FILL_VAR] - fillExtent[0]) / fillSpan : 0')
    # And the outline: only the unfilled ones by a boolean, every one by a
    # number, none of them for "Always" and all of them for "None".
    assert calculated['outline_level'] == (
        'isValid(fillFixed) ? 1 - fillFixed : fillByFlag && datum[FILL_VAR] === true ? 0 : 1')
    enc = unit['encoding']
    # The outline is the colour over again: same test, same field, same scale,
    # and no second legend for it.
    colour, outline = enc['color'], enc['stroke']
    assert outline['value'] == colour['value'] == 'grey'
    for key in ('test', 'field', 'type', 'scale'):
        assert outline['condition'][key] == colour['condition'][key], key
    assert outline['condition']['legend'] is None
    # Inside every brush at its own level, outside one at the filtered opacity
    # of it.
    brushed = {'and': [{'param': b} for b in BRUSHES]}
    assert enc['fillOpacity'] == {
        'condition': {'test': brushed, 'value': {'expr': 'datum.fill_level'}},
        'value': {'expr': 'datum.fill_level * FILTERED_OPACITY'}}
    assert enc['strokeOpacity'] == {
        'condition': {'test': brushed, 'value': {'expr': 'datum.outline_level'}},
        'value': {'expr': 'datum.outline_level * FILTERED_OPACITY'}}


def test_the_outline_is_one_width():
    """There was a picker for it; Jonathan had it taken out."""
    spec = load_template()
    assert not [p['name'] for p in spec['params'] if 'stroke' in p['name'].lower()]
    unit = layer(spec, 'map_points')
    assert 'strokeWidth' not in unit['encoding']
    assert unit['mark']['strokeWidth'] == 1.5
    assert 'stroke_value' not in {t.get('as') for t in unit['transform']}


def test_every_variable_a_picker_offers_has_a_label():
    spec = load_template()
    params = params_of(spec)
    labels = constants_of(spec)['VAR_LABEL']
    for name in ('SIZE_VAR', 'COLOR_VAR', 'OPACITY_VAR', 'SHAPE_VAR', 'HIST1', 'HIST2', 'HIST3', 'HEAT_X', 'HEAT_Y'):
        for option in params[name]['bind']['options']:
            assert labels.get(option), f'{name} offers {option}, which has no axis or legend title'
    # A legend's title is cut off at 112 px, about sixteen of these characters.
    assert {k: v for k, v in labels.items() if len(v) > 16} == {}


def test_no_picker_moves_a_plot():
    """The chart keeps the size it was first drawn at, and the page's controls
    are placed from where the plots were measured. So a legend or an axis that
    changes with a picker must not push anything: each has room set aside.
    """
    spec = load_template()
    top = spec['vconcat'][0]
    # The heatmap starts a fixed 200 px right of the map: the legends' column
    # and the heatmap's own axis go in between.
    assert (top['bounds'], top['spacing']) == ('flush', 200)
    # ...so a legend is kept to the column: a long title is cut short.
    assert spec['config']['legend'] == {'titleLimit': 112, 'labelLimit': 80}
    # And the four point legends are kept above the histograms: at most a
    # handful of sizes and opacities. The colour bar is left at its own length;
    # shortened, it labelled the raw ends of its range, not round numbers.
    enc = layer(spec, 'map_points')['encoding']
    assert enc['size']['legend']['tickCount'] == 4
    assert enc['opacity']['legend']['tickCount'] == 4
    assert 'gradientLength' not in enc['color']['condition']['legend']


def test_the_chart_is_a_top_row_over_the_histograms():
    """The map and the heatmap side by side, and under them the histograms,
    which are then free to be wider than the map.
    """
    top, bottom = load_template()['vconcat']
    assert [view['name'] for view in top['hconcat']] == ['map_view', 'heat_view']
    assert [view['name'] for view in bottom['vconcat']] == ['hist1_view', 'hist2_view', 'hist3_view']


def test_the_point_legends_stack_in_one_column():
    """Size, colour and opacity legends stand together beside the map.

    Vega stacks the legends that belong to one view. Opacity has to be the
    map's own, because the heatmap's opacity is a count; so the map is given
    its colour and size legends too, at both levels of the layout. The colour
    *scale* is still shared with the histograms, whose own copies of the
    legend are switched off.

    The heatmap's `fill` scale is its own in the same way, or its legend would
    be the whole chart's and stand to the right of everything, beside the
    heatmap's count legend instead of under it.
    """
    spec = load_template()
    own_legends = {
        'scale': {'opacity': 'independent', 'fill': 'independent', 'strokeWidth': 'independent'},
        'legend': {'color': 'independent', 'size': 'independent', 'shape': 'independent'},
    }
    assert spec['resolve'] == own_legends
    assert spec['vconcat'][0]['resolve'] == own_legends
    for name in ('hist1_filtered', 'hist2_filtered', 'hist3_filtered'):
        assert layer(spec, name)['encoding']['color']['legend'] is None, name
    for name in ('heat_all', 'heat_filtered'):
        opacity = layer(spec, name)['encoding']['opacity']
        assert opacity['legend']['title'] == {'signal': 'VAR_LABEL[HEAT_OPACITY]'}


# The point's tooltip: the place, the time, magnitude, depth, significance,
# coordinates to four places, and the link.
POINT_TIP = [
    {'field': 'place', 'type': 'nominal', 'title': 'Location'},
    {'field': '_utc_time', 'type': 'nominal', 'title': 'Time (UTC)'},
    {'field': 'mag', 'type': 'quantitative', 'title': 'Magnitude'},
    {'field': 'depth', 'type': 'quantitative', 'title': 'Depth (km)'},
    {'field': 'sig', 'type': 'quantitative', 'title': 'Significance'},
    {'field': 'lat', 'type': 'quantitative', 'title': 'Latitude', 'format': '.4f'},
    {'field': 'lon', 'type': 'quantitative', 'title': 'Longitude', 'format': '.4f'},
    {'field': 'url', 'type': 'nominal', 'title': 'USGS'},
]


def test_the_point_keeps_its_link_and_tooltip():
    unit = layer(load_template(), 'map_points')
    assert unit['encoding']['href']['field'] == 'url'
    assert unit['encoding']['tooltip'] == POINT_TIP
    assert unit['mark']['cursor'] == 'pointer' and 'tooltip' not in unit['mark']


def test_the_far_side_stays_in_the_map_unseen():
    """Jonathan: "The scales should not change when points on orthographic
    etc. are filtered because they are obscured by the earth. They should have
    their opacity set to zero instead of filtering them from the map. They
    should still be filtered from the histograms, just not the maps."

    So the map keeps every quake, and the scales its legends read hold them
    all however the globe turns: the map's points are the quakes in view, and
    under them a layer holds every quake, drawn clear and at no size where
    Vega-Lite sets a point it is given no place for, the middle of the view,
    through the same size, opacity, colour and outline scales and legends. A
    scale's domain is its rows', whatever a mark is drawn at, and the shape
    scale's is the variable's own. The layer reads no projection, so turning
    the globe does not redraw it. (In the view's corner its marks' outlines
    stood half a pixel outside the view, and a saved page's globe stood that
    much further from the middle of its map.)

    Not the points themselves: the map's brush takes in the points whose
    marks stand in its box, and an unseen quake had to stand somewhere a
    projection would not throw it, far outside the map on the gnomonic, so it
    stood in the middle of the view. A brush over the middle of the globe
    took in every unseen quake, and turning the globe showed them brushed.
    The brush is the points' alone, so the unseen layer has none, and no
    link, tooltip or pointer. And every quake, not the far side alone: on a
    flat map nothing lies beyond the horizon, and a layer of no rows had
    Vega warn of an infinite extent for each of its fields on every load.
    """
    spec = load_template()
    view = next(v for v in nodes(spec) if any(u.get('name') == 'map_points' for u in v.get('layer', [])))
    names = [u.get('name') for u in view['layer']]
    assert names.index('map_far') + 1 == names.index('map_points')
    points, far = layer(spec, 'map_points'), layer(spec, 'map_far')
    ts = points['transform']
    lat = next(t for t in ts if t.get('as') == 'transformed_lat')
    assert ts[ts.index(lat) + 1] == {'filter': VISIBLE}
    assert not {'facing', 'map_lon', 'map_lat'} & {t.get('as') for t in ts}
    enc = points['encoding']
    assert enc['longitude'] == {'field': 'lon', 'type': 'quantitative'}
    assert enc['latitude'] == {'field': 'lat', 'type': 'quantitative'}
    assert 'condition' not in enc['size']
    assert points['params'] == [{'name': 'BRUSH_MAP', 'select': {'type': 'interval'}}]
    # The unseen layer: every row, with the points' values.
    calculated = {t.get('as'): t for t in ts}
    assert far['transform'] == [calculated['size_value'], calculated['opacity_value'], calculated['color_value']]
    assert far['mark'] == {'type': 'point', 'filled': True}
    assert 'params' not in far
    # Every scale the points read from their rows, through the same channels
    # with the same legends, so that the legends are one: a size and an
    # opacity of nothing, and the points' colour and outline, unseen.
    unseen = {'test': 'true', 'value': 0}
    keep = ('field', 'type', 'scale', 'legend')
    assert far['encoding'] == {
        'size': {'condition': unseen, **{k: enc['size'][k] for k in keep}},
        'opacity': {'condition': unseen, **{k: enc['opacity'][k] for k in keep}},
        'color': enc['color'],
        'stroke': enc['stroke'],
    }


# Time and every quantitative variable.
HIST_VARS = ['time', 'mag', 'depth', 'sig', 'lat', 'lon', 'cdi', 'felt', 'mmi',
             'mag_sig', 'pager_sig', 'dyfi_sig']
HIST_LABELS = ['Time', 'Magnitude', 'Depth', 'Significance', 'Latitude', 'Longitude',
               'CDI', 'Felt reports', 'MMI', 'Mag sig', 'Pager sig', 'DYFI sig']
BRUSHES = ['BRUSH_MAP', 'BRUSH_HIST1', 'BRUSH_HIST2', 'BRUSH_HIST3']
HISTOGRAMS = ((1, 'time', 32), (2, 'sig', 10), (3, 'mmi', 10))
VISIBLE = 'datum.transformed_lat >= horizonLat'


def position(transforms, predicate):
    return next(i for i, t in enumerate(transforms) if predicate(t))


def test_three_histograms_each_pick_a_variable_and_a_bin_count():
    """All three are the same view. They open on time, significance and MMI."""
    spec = load_template()
    params = params_of(spec)
    for n, default, bins in HISTOGRAMS:
        assert params[f'HIST{n}']['value'] == default
        assert params[f'HIST{n}']['bind']['options'] == HIST_VARS
        assert params[f'HIST{n}']['bind']['labels'] == HIST_LABELS
        assert params[f'hist{n}_bins']['value'] == bins
        assert params[f'hist{n}_bins']['bind'] == {
            'input': 'range', 'name': 'Bins', 'min': 1, 'max': 100, 'step': 1,
            'element': f'#hist{n}_controls'}
        brush = layer(spec, f'hist{n}_brush')['params'][0]
        assert brush == {'name': f'BRUSH_HIST{n}', 'select': {
            'type': 'interval', 'encodings': ['x'], 'fields': [f'hist{n}_norm']}}
        # A fixed domain: switching the variable or the bins cannot move the brush.
        # Clamped, so a round tick past an end is drawn at it; see the log x test.
        # Vega-Lite pads a bar chart's axis 5 px either side, so the ends of the
        # range stand that far inside the ends of the axis, where a tick clamped
        # to an end is drawn; see the log x test for the ticks that stand there.
        scale = {'domain': [0, 1], 'nice': False, 'clamp': True}
        assert encoding_of(spec, f'hist{n}_brush')['x']['scale'] == scale
        # Grey, which is what the config makes a bar that no layer colours.
        assert 'color' not in encoding_of(spec, f'hist{n}_all')
        # The grey bars share the brush's axis, so their scale is fixed too.
        assert encoding_of(spec, f'hist{n}_all')['x']['scale'] == scale
        coloured = encoding_of(spec, f'hist{n}_filtered')
        assert coloured['color']['field'] == 'color_value'
        assert coloured['x']['scale'] == scale
        # A time axis is labelled with dates, any other with numbers.
        for part in ('brush', 'all', 'filtered'):
            axis = encoding_of(spec, f'hist{n}_{part}')['x']['axis']
            assert f"HIST{n} === 'time' ? utcFormat(" in axis['labelExpr']


def test_the_magnitude_only_histogram_is_gone():
    text = json.dumps(load_template())
    for gone in ('mag_bins', 'magExtent', 'BRUSH_MAG'):
        assert gone not in text


def test_every_coloured_layer_filters_by_visibility_then_all_four_brushes():
    """In this order, and before any aggregate: the map brush matches rows by
    Vega's internal id, which an aggregate throws away.
    """
    spec = load_template()
    for name in ('hist1_filtered', 'hist2_filtered', 'hist3_filtered', 'heat_filtered'):
        ts = transforms_of(spec, name)
        visible = position(ts, lambda t: t.get('filter') == VISIBLE)
        norms = [position(ts, lambda t, f=f: t.get('as') == f)
                 for f in ('hist1_norm', 'hist2_norm', 'hist3_norm')]
        brushes = [position(ts, lambda t, b=b: t.get('filter') == {'param': b}) for b in BRUSHES]
        assert visible < min(brushes) and max(norms) < min(brushes), name
        aggregates = [i for i, t in enumerate(ts) if 'aggregate' in t]
        assert all(i > max(brushes) for i in aggregates), name


def test_the_far_side_of_the_globe_is_cut_at_one_named_latitude():
    """How far round a projection shows, as the lowest latitude -- measured
    from the middle of the view -- that it still draws. The histograms and the
    heatmap leave out what lies beyond it, and so do the map's points; the map
    keeps every quake, unseen, in a layer of its own. The cutoff is worked out
    once.
    """
    spec = load_template()
    params = params_of(spec)
    # All of the globe, unless the projection is one the config names a cutoff for.
    assert params['horizonLat']['expr'] == 'isValid(HORIZON[PROJECTION]) ? HORIZON[PROJECTION] : -90'
    assert constants_of(spec)['HORIZON'] == {'orthographic': 0, 'gnomonic': 30, 'stereographic': -52}
    cut = [unit['name'] for unit in units(spec) if {'filter': VISIBLE} in unit.get('transform', [])]
    assert cut == ['map_points', 'heat_filtered', 'hist1_filtered', 'hist2_filtered', 'hist3_filtered']
    assert 'transformed_lat' not in json.dumps(layer(spec, 'map_far'))
    assert json.dumps(spec).count('HORIZON[PROJECTION]') == 2


def test_a_plain_axis_has_about_six_round_ticks():
    """A step of 1, 2, 5 or 10 times a power of ten, whichever comes nearest
    to a sixth of the range. The same arithmetic for each histogram and each
    axis of the heatmap, each step of it under a name.
    """
    params = params_of(load_template())
    for stem in ('hist1', 'hist2', 'hist3', 'heatX', 'heatY'):
        base, ratio = f'{stem}TickBase', f'{stem}TickRatio'
        assert params[base]['expr'] == f'pow(10, floor(log({stem}Span / TICK_TARGET) / LN10))'
        assert params[ratio]['expr'] == f'{stem}Span / TICK_TARGET / {base}'
        assert params[f'{stem}TickStep']['expr'] == (
            f'({ratio} < 1.5 ? 1 : {ratio} < 3.5 ? 2 : {ratio} < 7.5 ? 5 : 10) * {base}')


def test_a_point_is_coloured_only_inside_all_four_brushes():
    test = layer(load_template(), 'map_points')['encoding']['color']['condition']['test']
    assert sorted(p['param'] for p in test['and'] if isinstance(p, dict)) == sorted(BRUSHES)


def test_contrast_is_measured_from_the_bottom_of_a_range_below_zero():
    """A pow scale works outward from zero. Depth reaches the chart as a
    negative, so for depth alone the contrast sliders ran backwards. Each
    channel's values are therefore counted from the bottom of the variable's
    range when that is below zero -- magnitudes and significances are left as
    they are -- and its legend adds the offset back.
    """
    spec = load_template()
    params = params_of(spec)
    enc = layer(spec, 'map_points')['encoding']
    # The offset is the range's bottom rounded down to its leading digit --
    # -697 to -700 -- so that the legend's round ticks stay round in real units.
    # Never above the bottom itself: rounding -0.060000000000000005 down gave
    # -0.06, a hair above it, and a scale that started below zero, where the
    # colour bar's stops have no root to take.
    def rounded_down(floor):
        unit = f'{floor}Unit'
        assert params[unit]['expr'] == f'pow(10, floor(log(abs({floor})) / LN10))'
        return f'{floor} < 0 ? min({floor}, floor({floor} / {unit}) * {unit}) : 0'

    for channel, floor, shift in (('size', 'sizeFloor', 'sizeShift'),
                                  ('opacity', 'opacityFloor', 'opacityShift')):
        assert params[shift]['expr'] == rounded_down(floor)
        assert enc[channel]['legend']['labelExpr'] == REAL_UNITS.format(shift)
    assert params['colourShift']['expr'] == rounded_down('colourFloor')
    # The coloured bars are on the same scale, so the same offset; a quake
    # with no value still has none.
    for name in ('hist1_filtered', 'hist2_filtered', 'hist3_filtered'):
        calculated = {t.get('as'): t.get('calculate') for t in layer(spec, name)['transform']}
        assert calculated['color_value'] == 'isValid(datum[COLOR_VAR]) ? datum[COLOR_VAR] - colourShift : null'
    # The heatmap's cells have their own variable, and so their own offset. A
    # time is offset by the first one, so that the heatmap's contrast has
    # something to work on.
    # Count, which is no variable, starts at 0; see the test of Count below.
    assert params['heatColourFloor']['expr'] == (
        "HEAT_COLOR === 'count' ? 0 : extent(pluck(data('eq'), HEAT_COLOR))[0] || 0")
    assert params['heatColourCeil']['expr'] == (
        "HEAT_COLOR === 'count' ? domain('heat_view_strokeWidth')[1] || 0 : "
        "extent(pluck(data('eq'), HEAT_COLOR))[1] || 0")
    assert params['heatColourShift']['expr'] == (
        "HEAT_COLOR === 'time' ? heatColourFloor : " + rounded_down('heatColourFloor'))
    calculated = {t.get('as'): t.get('calculate') for t in layer(spec, 'heat_filtered')['transform']}
    assert calculated['color_value'] == 'isValid(datum[HEAT_COLOR]) ? datum[HEAT_COLOR] - heatColourShift : null'
    # ...and its tooltip reports the statistic in real units, a time as a time.
    assert calculated['tip_colour'] == (
        "HEAT_COLOR === 'count' ? 'count: ' + format(datum.n, ',') : "
        "CELL_METRIC + ' ' + VAR_LABEL[HEAT_COLOR] + ': ' + (HEAT_COLOR === 'time' ? "
        "utcFormat(datum.cell_value + heatColourShift, TIP_TIME_FORMAT) : "
        "format(datum.cell_value + heatColourShift, NUMBER_FORMAT))")


def test_a_point_outside_a_brush_fades_to_the_filtered_opacity():
    """Greyed out and faded: its fill opacity is multiplied by the Filtered
    opacity slider, on top of whatever opacity the picked variable gives it.
    For a hollow point it is the outline's.
    """
    enc = layer(load_template(), 'map_points')['encoding']
    for channel, level in (('fillOpacity', 'fill_level'), ('strokeOpacity', 'outline_level')):
        inside = enc[channel]['condition']
        assert sorted(t['param'] for t in inside['test']['and']) == sorted(BRUSHES)
        assert inside['value'] == {'expr': f'datum.{level}'}
        assert enc[channel]['value'] == {'expr': f'datum.{level} * FILTERED_OPACITY'}


def test_points_outside_a_brush_are_drawn_under_those_inside():
    """Jonathan asked for it: a point outside a brush, drawn after one inside,
    covered it. Vega-Lite makes an order given as a value each point's z-index,
    and Vega draws every point at 0, in row order, before any at 1, so a point
    inside every brush is drawn over any outside one. With no brush every point
    is inside, at 1, and the rows' order stands. docs/check_brush.mjs checks the
    drawn order in a browser.
    """
    enc = layer(load_template(), 'map_points')['encoding']
    assert enc['order'] == {
        'condition': {'test': enc['fillOpacity']['condition']['test'], 'value': 1},
        'value': 0}


def test_the_filtered_opacity_is_a_slider_by_the_points():
    """Jonathan asked for it: how faint a point outside a brush is drawn, from
    gone at 0 to as opaque as one inside at 1. It opened at a half, the fade
    the chart always had, until Jonathan set it to 0.15.
    """
    spec = load_template()
    params = params_of(spec)
    assert params['FILTERED_OPACITY']['value'] == 0.15
    assert params['FILTERED_OPACITY']['bind'] == {
        'input': 'range', 'name': 'Filtered opacity', 'min': 0, 'max': 1, 'step': 0.05,
        'element': '#point_controls'}
    # Under Point fill, in the fourth column of the Points block, which had
    # two rows to spare.
    names = [p['name'] for p in spec['params']]
    assert names.index('FILTERED_OPACITY') == names.index('FILL_VAR') + 1


def test_a_quake_with_a_blank_value_stays_on_the_map():
    """Vega-Lite drops a mark whose size, opacity or colour field is null, so a
    quake USGS lists with no depth vanished whenever depth drove one of them.
    Each field falls back to the bottom of its scale, and a quake with no
    colour value is drawn grey.
    """
    spec = load_template()
    params = params_of(spec)
    unit = layer(spec, 'map_points')
    calculated = {t.get('as'): t.get('calculate') for t in unit['transform']}
    for field, var, floor, shift in (('size_value', 'SIZE_VAR', 'sizeFloor', 'sizeShift'),
                                     ('opacity_value', 'OPACITY_VAR', 'opacityFloor', 'opacityShift'),
                                     ('color_value', 'COLOR_VAR', 'colourFloor', 'colourShift')):
        assert calculated[field] == f'(isValid(datum[{var}]) ? datum[{var}] : {floor}) - {shift}'
        assert params[floor]['expr'] == f"extent(pluck(data('eq'), {var}))[0] || 0"
    assert calculated['has_colour'] == 'isValid(datum[COLOR_VAR])'
    assert 'datum.has_colour' in unit['encoding']['color']['condition']['test']['and']


HEAT_VARS = HIST_VARS
CELL = ['heat_x0', 'heat_x1', 'heat_y0', 'heat_y1']


def aggregate_of(unit):
    return next(t for t in unit['transform'] if 'aggregate' in t)


def test_the_heatmap_picks_both_axes_and_their_bins():
    spec = load_template()
    params = params_of(spec)
    assert (params['HEAT_X']['value'], params['HEAT_Y']['value']) == ('mmi', 'depth')
    assert params['HEAT_X']['bind']['options'] == params['HEAT_Y']['bind']['options'] == HEAT_VARS
    assert params['HEAT_X']['bind']['labels'] == params['HEAT_Y']['bind']['labels'] == HIST_LABELS
    assert (params['heat_x_bins']['value'], params['heat_y_bins']['value']) == (30, 10)
    for axis in 'xy':
        bind = params[f'heat_{axis}_bins']['bind']
        assert (bind['min'], bind['max'], bind['step']) == (1, 100, 1)
    for name in ('heat_all', 'heat_filtered'):
        unit = layer(spec, name)
        enc = encoding_of(spec, name)
        # Binned from 0 to 1 along each axis; drawn where the axis puts that,
        # which on a log axis is somewhere else. See the log axes' test.
        assert [enc[c]['field'] for c in ('x', 'x2', 'y', 'y2')] == [
            'heat_xa0', 'heat_xa1', 'heat_ya0', 'heat_ya1']
        assert aggregate_of(unit)['groupby'] == CELL
    text = json.dumps(spec)
    assert 'timeUnit' not in text and 'maxbins' not in text
    # Down past the map's foot, into the room its controls left when they went
    # above the chart. See the next test.
    assert layer(spec, 'heat_view')['height'] == 500


def test_the_heatmap_controls_are_named_as_the_points_are():
    """They stand above the chart beside the points', in columns as wide, and
    a name wraps there as the points' do: no longer than theirs.
    """
    params = params_of(load_template())
    names = [params[name]['bind']['name'] for name in CONTAINERS['#heat_controls']]
    assert names == ['Heatmap X', 'X bins', 'Heatmap Y', 'Y bins', 'Colour', 'Statistic', 'Log X', 'Log Y',
                     'Colour contrast', 'No contrast', 'Opacity', 'Statistic', 'Opacity contrast']
    points = [params[name]['bind']['name'] for name in CONTAINERS['#point_controls']]
    assert max(map(len, names)) <= max(map(len, points))


HEAT_OPACITY_LABELS = ("HEAT_OPACITY === 'time' ? utcFormat(datum.value + heatOpacityShift, '%b %d') : "
                       "heatOpacityShift ? format(datum.value + heatOpacityShift, NUMBER_FORMAT) : datum.label")


def test_a_picker_chooses_what_sets_the_heatmaps_opacity():
    """Count, or a statistic of any of the colour's twelve variables, with a
    contrast of its own, as the colour has, in the fourth column of the
    heatmap's controls. Both layers of cells go through the one scale, the grey
    ones over every quake and the coloured ones over those in the brushes, so a
    grey cell and a coloured one are on the same footing.

    Count opens it, the opacity the heatmap had before it took a picker, on
    the scale it had: over the counts the cells hold, which the grey ones keep
    from moving under a brush. A variable's scale is its whole range, offset as
    the colour's is, so a brush does not rescale it either. A cell none of
    whose quakes has the variable stays, at the faintest, and says so: the grey
    layer holds every quake. No "No contrast" box, which was not asked for.
    """
    spec = load_template()
    params = params_of(spec)
    assert params['HEAT_OPACITY']['value'] == 'count'
    assert params['HEAT_OPACITY']['bind'] == {
        'input': 'select', 'name': 'Opacity', 'element': '#heat_controls',
        'options': ['count', *HEAT_VARS], 'labels': ['Count', *HIST_LABELS]}
    assert params['HEAT_OPACITY_METRIC']['value'] == 'mean'
    assert params['HEAT_OPACITY_METRIC']['bind'] == {
        'input': 'select', 'name': 'Statistic', 'element': '#heat_controls',
        'options': ['mean', 'max', 'min', 'median'], 'labels': ['Mean', 'Max', 'Min', 'Median']}
    assert params['HEAT_OPACITY_EXP_LOG']['value'] == 0
    assert params['HEAT_OPACITY_EXP_LOG']['bind'] == {
        'input': 'range', 'name': 'Opacity contrast', 'min': -1, 'max': 1, 'step': 0.1,
        'element': '#heat_controls'}
    assert params['HEAT_OPACITY_EXP'] == {'name': 'HEAT_OPACITY_EXP', 'expr': 'pow(10, HEAT_OPACITY_EXP_LOG)'}
    assert params['heatOpacityFloor']['expr'] == "extent(pluck(data('eq'), HEAT_OPACITY))[0] || 0"
    assert params['heatOpacityCeil']['expr'] == "extent(pluck(data('eq'), HEAT_OPACITY))[1] || 0"
    assert params['heatOpacityFloorUnit']['expr'] == 'pow(10, floor(log(abs(heatOpacityFloor)) / LN10))'
    assert params['heatOpacityShift']['expr'] == (
        "HEAT_OPACITY === 'time' ? heatOpacityFloor : heatOpacityFloor < 0 ? min(heatOpacityFloor, "
        "floor(heatOpacityFloor / heatOpacityFloorUnit) * heatOpacityFloorUnit) : 0")
    for name in ('heat_all', 'heat_filtered'):
        unit = layer(spec, name)
        calculated = {t.get('as'): t.get('calculate') for t in unit['transform']}
        assert calculated['opacity_value'] == (
            'isValid(datum[HEAT_OPACITY]) ? datum[HEAT_OPACITY] - heatOpacityShift : null'), name
        ops = {a['as']: a for a in aggregate_of(unit)['aggregate']}
        assert ops['n'] == {'op': 'count', 'as': 'n'}, name
        for op in ('mean', 'max', 'min', 'median'):
            assert ops[f'opacity_{op}'] == {'op': op, 'field': 'opacity_value', 'as': f'opacity_{op}'}, name
        assert calculated['opacity_cell'] == (
            "HEAT_OPACITY === 'count' ? datum.n : datum['opacity_' + HEAT_OPACITY_METRIC]"), name
        assert calculated['opacity_shown'] == (
            'isValid(datum.opacity_cell) ? datum.opacity_cell : heatOpacityFloor - heatOpacityShift'), name
        assert calculated['tip_opacity'] == (
            "HEAT_OPACITY === 'count' ? 'count: ' + format(datum.n, ',') : "
            "HEAT_OPACITY_METRIC + ' ' + VAR_LABEL[HEAT_OPACITY] + ': ' + (!isValid(datum.opacity_cell) ? 'none' : "
            "HEAT_OPACITY === 'time' ? utcFormat(datum.opacity_cell + heatOpacityShift, TIP_TIME_FORMAT) : "
            "format(datum.opacity_cell + heatOpacityShift, NUMBER_FORMAT))"), name
        assert unit['encoding']['opacity'] == {
            'field': 'opacity_shown', 'type': 'quantitative',
            'scale': {'type': 'pow', 'exponent': {'expr': 'HEAT_OPACITY_EXP'},
                      'domainRaw': {'expr': "HEAT_OPACITY === 'count' ? null : "
                                            "[heatOpacityFloor - heatOpacityShift, heatOpacityCeil - heatOpacityShift]"}},
            'legend': {'title': {'signal': 'VAR_LABEL[HEAT_OPACITY]'}, 'labelExpr': HEAT_OPACITY_LABELS},
        }, name


def test_the_cell_colour_is_the_picked_statistic_of_the_colour_variable():
    spec = load_template()
    metric = params_of(spec)['CELL_METRIC']
    assert metric['value'] == 'max'
    assert metric['bind']['options'] == ['mean', 'max', 'min', 'median']
    unit = layer(spec, 'heat_filtered')
    # The opacity's statistics are taken in the same aggregate, of its own field.
    ops = {a['op']: a for a in aggregate_of(unit)['aggregate'] if a.get('field') == 'color_value'}
    assert set(ops) == set(metric['bind']['options'])
    assert all(a['as'] == op for op, a in ops.items())
    after = unit['transform'][unit['transform'].index(aggregate_of(unit)) + 1:]
    assert {'calculate': "HEAT_COLOR === 'count' ? datum.n : datum[CELL_METRIC]", 'as': 'cell_value'} in after
    assert metric['bind']['name'] == 'Statistic'
    assert unit['encoding']['fill']['field'] == 'cell_value'


def test_each_colour_legend_works_out_which_labels_it_shows():
    """Each colour legend chooses its labels and thins them itself, so that at
    any contrast it shows at least three where its range has a span: Vega's own
    thinning left as few as one. Which values it labels and where each stands
    are worked out from the scale's range and contrast; the headless check
    holds them to the labels Vega draws, to the last bit. The params read the
    scales by the names Vega-Lite gives them, as the bars' stops do, and come
    in the order they are worked out in.
    """
    listed = [p['name'] for p in load_template()['params']]
    params = {p['name']: p for p in load_template()['params']}
    for prefix, scale, exponent, shift, time in (('colour', 'color', 'COLOR_EXP', 'colourShift', False),
                                                 ('heatColour', 'heat_view_fill', 'HEAT_EXP', 'heatColourShift', True)):
        wanted = colour_labels(prefix, scale, exponent, shift, time)
        for name, expr in wanted.items():
            assert params[name] == {'name': name, 'expr': expr}, name
        at = listed.index(f'{prefix}TickStep')
        assert listed[at:at + len(wanted)] == list(wanted), prefix
        assert f'{prefix}FirstLabel' not in params


def test_a_picker_chooses_what_colours_the_heatmap():
    """Its own variable, not the points': any of the twelve an axis can show,
    or Count, first.
    So the cells need a scale and a legend of their own. They get them through
    `fill`, a channel nothing else uses; `resolve` could only have split the
    map's colours from the histograms' along with them.
    """
    spec = load_template()
    params = params_of(spec)
    assert params['HEAT_COLOR']['value'] == 'sig'   # what the cells open on, as the points do
    assert params['HEAT_COLOR']['bind'] == {
        'input': 'select', 'name': 'Colour', 'element': '#heat_controls',
        'options': ['count', *HEAT_VARS], 'labels': ['Count', *HIST_LABELS]}
    enc = layer(spec, 'heat_filtered')['encoding']
    assert 'color' not in enc
    assert enc['fill'] == {
        'field': 'cell_value',
        'type': 'quantitative',
        # The points' scheme and floor, but a contrast of its own, not theirs.
        # Over the variable's whole range, not the cells on screen, so a brush
        # does not rescale the legend.
        'scale': {'type': 'pow', 'exponent': {'expr': 'HEAT_EXP'},
                  'domain': {'expr': '[heatColourFloor - heatColourShift, heatColourCeil - heatColourShift]'}},
        # With the contrast off the bar is one colour and bare, as the points' is.
        'legend': {
            'title': {'signal': 'VAR_LABEL[HEAT_COLOR]'},
            'labelExpr': colour_label_expr('heatColour', 'HEAT_EXP_OFF', 'heatColourShift', time=True),
            'values': {'expr': 'heatColourValues'},
            'labelOverlap': False,
            # And the heatmap's own, after the view and the channel.
            'encoding': exact_bar('heat_view_fill', 'HEAT_EXP')},
    }
    assert 'COLOR_VAR' not in json.dumps(layer(spec, 'heat_view'))
    assert 'fill' not in layer(spec, 'heat_all')['encoding']


def test_count_colours_each_cell_by_how_many_quakes_it_holds():
    """Count colours a cell by the quakes it holds inside the brushes, the
    number its opacity and its tooltip already show; the Statistic picker has
    nothing to work on and is passed over. The scale runs from 0 to the most
    quakes any cell holds with no brush at all, so a brush darkens cells instead
    of rescaling the legend, as it leaves a variable's legend alone. The legend
    and the tooltip name what is counted.

    That most is read off a scale of the grey cells' counts and of nothing
    else: a stroke width no cell draws, as the cells have no stroke. The
    opacity scale held it until the opacity took a picker of its own.
    """
    spec = load_template()
    params = params_of(spec)
    bind = params['HEAT_COLOR']['bind']
    assert (bind['options'][0], bind['labels'][0]) == ('count', 'Count')
    assert constants_of(spec)['VAR_LABEL']['count'] == 'Quakes per cell'
    assert params['heatColourFloor']['expr'].startswith("HEAT_COLOR === 'count' ? 0 : ")
    assert params['heatColourCeil']['expr'].startswith(
        "HEAT_COLOR === 'count' ? domain('heat_view_strokeWidth')[1] || 0 : ")
    assert encoding_of(spec, 'heat_all')['strokeWidth'] == {
        'field': 'n', 'type': 'quantitative', 'scale': {'range': [0, 0]}, 'legend': None}
    assert 'strokeWidth' not in encoding_of(spec, 'heat_filtered')
    assert 'stroke' not in json.dumps(layer(spec, 'heat_all')['mark'])
    calculated = {t.get('as'): t.get('calculate') for t in layer(spec, 'heat_filtered')['transform']}
    assert calculated['cell_value'] == "HEAT_COLOR === 'count' ? datum.n : datum[CELL_METRIC]"
    assert calculated['tip_colour'].startswith("HEAT_COLOR === 'count' ? 'count: ' + format(datum.n, ',') : ")


def symlog(x: str) -> str:
    return f'({x} < 0 ? -1 : 1) * log(1 + abs({x}))'


def unlog(t: str) -> str:
    return f'({t} < 0 ? -1 : 1) * (exp(abs({t})) - 1)'


def label_number(x: str) -> str:
    """How a log axis writes the value x: whole from 100, to a tenth from 10,
    to a hundredth below."""
    return f"format({x}, abs({x}) >= 100 ? ',.0f' : abs({x}) >= 10 ? '.1~f' : '.2~f')"


def end_labels(scale, ticks, start, end, own, start_label, end_label, across):
    """The test that hides a tick of an axis that labels both ends of its
    range, and the label it writes, as expressions over datum.value.

    The axis is handed `ticks`, some of which may stand past an end; the scale
    clamps those to it. The first past each end, the one whose neighbour
    towards the range is inside it, is labelled with that end's label; any
    other past an end is hidden. A tick inside the range is hidden too if its
    label would stand too near an end's: across, where an end's label is set
    flush against the end, nearer than the two labels' widths, in characters,
    allow; up and down, nearer than LABEL_GAP_Y. `own(v)` writes the label of
    a value v.
    """
    v = 'datum.value'
    pred, succ = f'{ticks}[indexof({ticks}, {v}) - 1]', f'{ticks}[indexof({ticks}, {v}) + 1]'
    past_end, past_start = f'{v} > {end} + EPS', f'{v} < {start} - EPS'
    inner = f'abs({v} - {end}) > EPS && abs({v} - {start}) > EPS'
    here, at_end, at_start = (f"scale('{scale}', {x})" for x in (v, end, start))
    if across:
        half = f'length({own(v)}) / 2'
        crowded = (f'({at_end} - {here} < (length({end_label}) + {half}) * LABEL_CHAR_PX + LABEL_SEP || '
                   f'{here} - {at_start} < (length({start_label}) + {half}) * LABEL_CHAR_PX + LABEL_SEP)')
    else:
        crowded = f'(abs({here} - {at_end}) < LABEL_GAP_Y || abs({here} - {at_start}) < LABEL_GAP_Y)'
    hidden = (f'({past_end} ? !({pred} < {end} - EPS) : {past_start} ? !({succ} > {start} + EPS) : '
              f'{inner} && {crowded})')
    label = f"{hidden} ? '' : {past_end} ? {end_label} : {past_start} ? {start_label} : {own(v)}"
    return hidden, label


def heat_own(upper):
    """How the heatmap's axis `upper` writes the value v it stands at: a time
    in that axis's format, a log value as a number, a linear one in four
    figures, a hair from zero as 0."""
    var, ext, span = f'HEAT_{upper}', f'heat{upper}Extent', f'heat{upper}Span'
    at = lambda v: f'{ext}[0] + {v} * {span}'  # noqa: E731
    return lambda v: (f"{var} === 'time' ? utcFormat({at(v)}, heat{upper}TimeFormat) : "
                      f"heat{upper}Log ? {label_number(unlog(v))} : "
                      f"format(abs({at(v)}) < {span} * EPS ? 0 : {at(v)}, NUMBER_FORMAT)")


def hist_own(p):
    """How histogram `p`'s axis writes the value v on its 0 to 1 field with
    Log X ticked."""
    return lambda v: label_number(unlog(f'{p}Lo + {v} * {p}Reach'))


def test_each_heatmap_axis_labels_both_ends_of_its_range():
    """Jonathan: "update axis labels so that the end of the range is always
    shown". Every heatmap axis, time, linear or log, labels both ends of its
    range: a linear axis's nice ticks run one step past each end, a log axis's
    round values all do, and the scale clamps those to the ends; the first
    past each end is labelled with that end's own value, written as the axis
    writes any. A tick too near an end to be read beside it is left bare, and
    so are its tick and grid line. Vega thins crowded labels greedily, keeping
    the first and then each that clears the last kept, so the low end's label
    is never thinned and, nothing standing too near it, nor is the high end's.
    """
    spec = load_template()
    params = params_of(spec)
    order = [p['name'] for p in spec['params']]
    for axis, upper in (('x', 'X'), ('y', 'Y')):
        var, ext, span = f'HEAT_{upper}', f'heat{upper}Extent', f'heat{upper}Span'
        log, lo, reach, step = f'heat{upper}Log', f'heat{upper}Lo', f'heat{upper}Reach', f'heat{upper}TickStep'
        start, end, ticks = f'heat{upper}From', f'heat{upper}To', f'heat{upper}Ticks'
        own = heat_own(upper)
        assert params[start]['expr'] == f'{log} ? {lo} : 0'
        assert params[end]['expr'] == f'{log} ? {lo} + {reach} : 1'
        assert params[f'heat{upper}Step']['expr'] == f'{step} / {span}'
        assert params[f'heat{upper}FromLabel']['expr'] == own(start)
        assert params[f'heat{upper}ToLabel']['expr'] == own(end)
        assert params[ticks]['expr'] == (
            f"{var} === 'time' ? sequence(0, 1 + EPS, 0.2) : heat{upper}Round ? LOG_TICKS : "
            f"{log} ? sequence({lo}, {lo} + {reach} * (1 + EPS), {reach} / 5) : "
            f"sequence((ceil({ext}[0] / {step} - EPS) * {step} - {ext}[0]) / {span} - heat{upper}Step, "
            f"1 + 1.5 * heat{upper}Step, heat{upper}Step)")
        chain = [lo, reach, start, end, step, f'heat{upper}Step', f'heat{upper}FromLabel', f'heat{upper}ToLabel', ticks]
        assert sorted(chain, key=order.index) == chain
        hidden, label = end_labels(f'heat_view_{axis}', ticks, start, end, own,
                                   f'heat{upper}FromLabel', f'heat{upper}ToLabel', across=axis == 'x')
        enc = encoding_of(spec, 'heat_filtered')[axis]
        assert enc['scale'] == {'domain': {'expr': f'[{start}, {end}]'}, 'nice': False, 'clamp': True}
        guide = enc['axis']
        assert guide['values'] == {'expr': ticks}
        assert guide['labelExpr'] == label
        assert guide['tickOpacity'] == guide['gridOpacity'] == {'condition': {'test': f'!{hidden}', 'value': 1}, 'value': 0}
        assert guide['labelOverlap'] == 'greedy'


def test_each_histogram_has_a_log_x_box_that_bins_in_the_logarithm():
    """Jonathan chose log-spaced bins: with Log X ticked a histogram bins its
    variable evenly in sign(v) * log(1 + |v|), as the heatmap's log axes do, so
    each bar covers an equal ratio of values and every bar is as wide. It still
    bins a field running from 0 to 1, so its brush, and the other views' tests
    of it, are as they were; unticked, that field is exactly what it was, the
    extent's start and span being Lo and Reach then. Time ignores the box.

    The axis stays 0 to 1, so the round values a log axis is labelled at are
    written out where they fall on it, each LOG_TICKS value less Lo, over
    Reach. The scale clamps those beyond an end to it, and the first beyond
    each end is labelled with the end of the range itself, so the end of the
    range is always shown; a round value too near an end to be read beside
    its label is left unlabelled, as on the heatmap's axes. With fewer than
    three round values in the range, six evenly spaced ticks from end to end,
    as the heatmap's. Unticked, the axis is labelled and thinned as it was.
    """
    spec = load_template()
    params = params_of(spec)
    order = [p['name'] for p in spec['params']]
    count = len(constants_of(spec)['LOG_TICKS'])
    for n in (1, 2, 3):
        p, var, ext = f'hist{n}', f'HIST{n}', f'hist{n}Extent'
        log, lo, reach = f'{p}Log', f'{p}Lo', f'{p}Reach'
        box = params[f'HIST{n}_X_LOG']
        assert box['value'] is False
        assert box['bind'] == {'input': 'checkbox', 'name': 'Log X', 'element': f'#hist{n}_controls'}
        assert params[log]['expr'] == f"HIST{n}_X_LOG && {var} !== 'time'"
        assert params[lo]['expr'] == f"{log} ? {symlog(ext + '[0]')} : {ext}[0]"
        assert params[reach]['expr'] == f"(({log} ? {symlog(ext + '[1]')} : {ext}[1]) - {lo}) || 1"
        norm = next(t for t in spec['transform'] if t.get('as') == f'{p}_norm')
        assert norm['calculate'] == (
            f"isValid(datum[{var}]) ? (({log} ? {symlog(f'datum[{var}]')} : datum[{var}]) - {lo}) / {reach} : NaN")
        # The round values in the range, counted as the heatmap counts them.
        for end, at in (('Low', 0), ('High', 1)):
            size, decade, lead = (f'{p}{end}{part}' for part in ('Abs', 'Decade', 'Lead'))
            assert params[size]['expr'] == f'abs({ext}[{at}])'
            assert params[decade]['expr'] == f'floor(log({size}) / LN10 + EPS)'
            assert params[lead]['expr'] == f'{size} / pow(10, {decade})'
            assert params[f'{p}{end}Rank']['expr'] == (
                f'{size} < 1 ? 0 : 3 * {decade} + ({lead} >= 5 ? 3 : {lead} >= 2 ? 2 : 1)')
            assert params[f'{p}{end}IsRound']['expr'] == (
                f'{size} >= 1 && ({lead} === 1 || {lead} === 2 || {lead} === 5)')
        low, high, rounds = f'{p}LowRank', f'{p}HighRank', f'{p}RoundCount'
        assert params[rounds]['expr'] == (
            f"{ext}[0] > 0 ? {high} - {low} + ({p}LowIsRound ? 1 : 0) : "
            f"{ext}[1] < 0 ? {low} - {high} + ({p}HighIsRound ? 1 : 0) : {low} + {high} + 1")
        assert params[f'{p}Round']['expr'] == f'{log} && {rounds} >= 3'
        # A round value at an end or past it is moved two whole axes further
        # out, each its own distance, so that the scale clamps it to the end of
        # the axis itself, 5 px outside the end of the range, where the label
        # of the end is set flush; and indexof still finds each one's place.
        ticks = f'{p}LogTicks'
        at = [f'(LOG_TICKS[{i}] - {lo}) / {reach}' for i in range(count)]
        assert params[ticks]['expr'] == '[' + ', '.join(
            f'({t} > 1 - EPS ? {t} + 2 : {t} < EPS ? {t} - 2 : {t})' for t in at) + ']'
        # Six even ticks, the two at the ends moved out the same way.
        assert params[f'{p}Ticks']['expr'].startswith(
            f"{var} === 'time' ? sequence(0, 1 + EPS, 0.2) : {p}Round ? {ticks} : "
            f"{log} ? [-2, 0.2, 0.4, 0.6, 0.8, 3] : sequence(")
        # Each reads only those above it.
        chain = [ext, f'{p}Span', log, lo, reach,
                 *[f'{p}{end}{part}' for end in ('Low', 'High')
                   for part in ('Abs', 'Decade', 'Lead', 'Rank', 'IsRound')],
                 rounds, f'{p}Round', ticks, f'{p}Ticks']
        assert sorted(chain, key=order.index) == chain
        # The label and the tick of each value on the axis, by the heatmap's rule.
        own = hist_own(p)
        assert params[f'{p}FromLabel']['expr'] == own('0')
        assert params[f'{p}ToLabel']['expr'] == own('1')
        assert sorted([reach, f'{p}FromLabel', f'{p}ToLabel', f'{p}Ticks'], key=order.index) == [
            reach, f'{p}FromLabel', f'{p}ToLabel', f'{p}Ticks']
        hidden, logged = end_labels(f'{p}_view_x', f'{p}Ticks', '0', '1', own,
                                    f'{p}FromLabel', f'{p}ToLabel', across=True)
        for part in ('brush', 'all', 'filtered'):
            axis = encoding_of(spec, f'{p}_{part}')['x']['axis']
            label = axis['labelExpr']
            assert label.startswith(f"{var} === 'time' ? utcFormat(") and f' : {log} ? ({logged}) : format(' in label
            shown = {'condition': {'test': f'!{log} || !{hidden}', 'value': 1}, 'value': 0}
            assert axis['tickOpacity'] == axis['gridOpacity'] == shown, f'{p}_{part}'
            # Thinned greedily with the box ticked, so that both ends' labels
            # stay; by every other one, Vega-Lite's way, as before, without.
            assert axis['labelOverlap'] == {'expr': f"{log} ? 'greedy' : true"}, f'{p}_{part}'


def test_with_log_x_the_rule_counts_bins_in_the_logarithm():
    """The Freedman-Diaconis rule over the logged values, whose count is the
    same in any logarithm's base; time ignores the box."""
    frame = spread_frame()
    rows = records(frame)
    depths = [row['depth'] for row in rows if row.get('depth') is not None]
    logged = [math.copysign(math.log1p(abs(v)), v) for v in depths]
    params = params_of(build_spec(frame, controls={'HIST2': 'depth', 'HIST2_X_LOG': True}))
    assert params['hist2_rule']['value'] == freedman_diaconis_bins(logged) == params['hist2_bins']['value']
    plain = params_of(build_spec(frame, controls={'HIST2': 'depth'}))
    assert plain['hist2_rule']['value'] == freedman_diaconis_bins(depths)
    timed = params_of(build_spec(frame, controls={'HIST1': 'time', 'HIST1_X_LOG': True}))
    assert timed['hist1_rule']['value'] == params_of(build_spec(frame, controls={'HIST1': 'time'}))['hist1_rule']['value']


def test_a_box_puts_each_heatmap_axis_on_a_log_scale():
    """Bins of equal width in sign(v) * log(1 + |v|): most of these variables
    have zeros, and depth is handed over negative, so a plain logarithm would
    have nothing to say about most quakes. A time axis stays as it is.

    The cells are still binned from 0 to 1 along each axis. A log axis is drawn
    in the logarithm's own units, so that the scale can place round ticks -- 0,
    1, 2, 5, 10, 20, 50 and so on, either side of zero -- which a Vega
    expression cannot do, having no way to work on each member of a list. All
    of them are handed to the axis; the scale clamps the ones outside the range
    to its ends, where they are given no label, tick or grid line.

    An axis with fewer than three round values in its range -- magnitude from
    2.5 to 7.5 has only the 5 -- keeps six evenly spaced ticks, labelled with
    where they stand. The round values in a range are counted, not guessed from
    its width: 0 to 8 spans less than a factor of ten and holds four of them.
    """
    spec = load_template()
    params = params_of(spec)
    round_values = [c * 10 ** k for k in range(7) for c in (1, 2, 5)] + [10 ** 7]
    assert round_values[:7] == [1, 2, 5, 10, 20, 50, 100]
    ticks = [math.log(1 + c) for c in round_values]
    assert constants_of(spec)['LOG_TICKS'] == pytest.approx([-t for t in reversed(ticks)] + [0] + ticks, abs=1e-12)
    for axis, upper in (('x', 'X'), ('y', 'Y')):
        var, ext = f'HEAT_{upper}', f'heat{upper}Extent'
        log, lo, reach = f'heat{upper}Log', f'heat{upper}Lo', f'heat{upper}Reach'
        assert params[f'{var}_LOG']['value'] is True
        assert params[f'{var}_LOG']['bind'] == {
            'input': 'checkbox', 'name': f'Log {upper}', 'element': '#heat_controls'}
        assert params[log]['expr'] == f"{var}_LOG && {var} !== 'time'"
        assert params[lo]['expr'] == f"{log} ? {symlog(ext + '[0]')} : {ext}[0]"
        assert params[reach]['expr'] == f"(({log} ? {symlog(ext + '[1]')} : {ext}[1]) - {lo}) || 1"
        round_ = f'heat{upper}Round'
        low, high, count = f'heat{upper}LowRank', f'heat{upper}HighRank', f'heat{upper}RoundCount'
        # Each end of the range, by its distance from zero. An expression can
        # name nothing of its own, so each step is a param the next one reads:
        # the end's power of ten, its leading digits, how many of 1, 2, 5, 10,
        # 20, 50... are no greater than it, and whether it is one of them.
        for end, at in (('Low', 0), ('High', 1)):
            size, decade, lead = (f'heat{upper}{end}{part}' for part in ('Abs', 'Decade', 'Lead'))
            assert params[size]['expr'] == f'abs({ext}[{at}])'
            assert params[decade]['expr'] == f'floor(log({size}) / LN10 + EPS)'
            assert params[lead]['expr'] == f'{size} / pow(10, {decade})'
            assert params[f'heat{upper}{end}Rank']['expr'] == (
                f'{size} < 1 ? 0 : 3 * {decade} + ({lead} >= 5 ? 3 : {lead} >= 2 ? 2 : 1)')
            assert params[f'heat{upper}{end}IsRound']['expr'] == (
                f'{size} >= 1 && ({lead} === 1 || {lead} === 2 || {lead} === 5)')
        # All above zero, all below, or either side of it, where zero is one more.
        # An end that is itself round is one the difference in ranks leaves out.
        assert params[count]['expr'] == (
            f"{ext}[0] > 0 ? {high} - {low} + (heat{upper}LowIsRound ? 1 : 0) : "
            f"{ext}[1] < 0 ? {low} - {high} + (heat{upper}HighIsRound ? 1 : 0) : {low} + {high} + 1")
        # A param reads only the ones above it, which is the order Vega needs.
        order = [p['name'] for p in spec['params']]
        steps = [f'heat{upper}{end}{part}' for end in ('Low', 'High')
                 for part in ('Abs', 'Decade', 'Lead', 'Rank', 'IsRound')]
        assert sorted(steps + [count, round_], key=order.index) == steps + [count, round_]
        assert params[round_]['expr'] == f'{log} && {count} >= 3'
        for name in ('heat_all', 'heat_filtered'):
            unit = layer(spec, name)
            calculated = {t.get('as'): t.get('calculate') for t in unit['transform']}
            assert calculated[f'heat_{axis}n'] == (
                f"isValid(datum[{var}]) ? (({log} ? {symlog(f'datum[{var}]')} : datum[{var}]) - {lo}) / {reach} : NaN")
            # What each edge of a cell stands at, for the tooltip.
            for edge in '01':
                at = f'({lo} + datum.heat_{axis}{edge} * {reach})'
                assert calculated[f'heat_{axis}v{edge}'] == f"{log} ? {unlog(at)} : {at}", name
                assert f'datum.heat_{axis}v{edge}' in calculated[f'tip_{axis}']
            assert f'{ext}[0] + datum.heat_{axis}0' not in calculated[f'tip_{axis}']
            # Where the axis draws each edge: in the logarithm's units, or from 0 to 1.
            for edge in '01':
                assert calculated[f'heat_{axis}a{edge}'] == (
                    f'{log} ? {lo} + datum.heat_{axis}{edge} * {reach} : datum.heat_{axis}{edge}')
            enc = encoding_of(spec, name)
            assert (enc[axis]['field'], enc[f'{axis}2']['field']) == (f'heat_{axis}a0', f'heat_{axis}a1')
            # In the logarithm's units, or from 0 to 1: see heatXFrom and heatXTo.
            assert params[f'heat{upper}From']['expr'] == f'{log} ? {lo} : 0'
            assert params[f'heat{upper}To']['expr'] == f'{log} ? {lo} + {reach} : 1'


def test_colour_inputs_set_the_canvas_and_every_part_of_the_basemap():
    """Borders and graticule open on the colours the Altair chart on main
    used; its graticule was Vega-Lite's default mark colour. That chart drew
    no water, so its sea was the #16121d canvas showing through. Here the two
    are that colour pulled apart; see the luminance test below.

    The canvas, the borders and the graticule each have a colour input. The
    water and the land have three sliders each; see the test after this one.
    """
    spec = load_template()
    params = params_of(spec)
    for name, default, label in (('CANVAS', '#09070e', 'Canvas'), ('BORDER', '#b58ce8', 'Borders'),
                                 ('GRATICULE', '#4c78a8', 'Graticule')):
        assert params[name]['value'] == default
        assert params[name]['bind'] == {'input': 'color', 'name': label, 'element': '#colour_controls'}
    assert spec['background'] == {'expr': 'CANVAS'}
    assert 'background' not in spec['config']
    marks = {u.get('description'): u['mark'] for u in units(spec)}
    assert marks['blue_marble']['fill'] == {'expr': 'WATER'}
    assert marks['Geoshape']['fill'] == {'expr': 'LAND'}
    assert marks['Geoshape']['stroke'] == {'expr': 'BORDER'}
    assert marks['graticule']['stroke'] == {'expr': 'GRATICULE'}


# Where the water's and the land's sliders open: a hue in degrees, then a
# saturation and a lightness in percent. And the colours their inputs opened on
# before there were sliders.
OPENS_AT = {'WATER': (230, 100, 95), 'LAND': (200, 75, 90)}


def hex_of(hue, saturation, lightness):
    """The sRGB hex colour of a hue in degrees and two percentages."""
    rgb = colorsys.hls_to_rgb(hue / 360, lightness / 100, saturation / 100)
    return '#' + ''.join(f'{round(c * 255):02x}' for c in rgb)


def test_water_and_land_are_each_set_by_a_hue_a_saturation_and_a_lightness():
    """Three sliders where a colour input was, for each of the two: a hue
    from 0 to 360 degrees, and a saturation and a lightness from 0 to 100
    percent. What the basemap is filled with is worked out from the three and
    has no control of its own. They open on the colours Jonathan set on
    2026-11-30; see test_the_map_opens_pale_on_the_dark_canvas.
    """
    spec = load_template()
    params = params_of(spec)
    names = [p['name'] for p in spec['params']]
    for name, label in (('WATER', 'Water'), ('LAND', 'Land')):
        parts = [f'{name}_H', f'{name}_S', f'{name}_L']
        for part, word, top, opens in zip(parts, ('hue', 'sat', 'light'), (360, 100, 100),
                                          OPENS_AT[name], strict=True):
            assert params[part]['value'] == opens
            assert params[part]['bind'] == {
                'input': 'range', 'name': f'{label} {word}', 'min': 0, 'max': top, 'step': 1,
                'element': '#colour_controls'}
        # A string, not the colour object hsl() returns: it is a mark's fill.
        assert params[name] == {
            'name': name, 'expr': f"'' + hsl({name}_H, {name}_S / 100, {name}_L / 100)"}
        # The three sliders, then what they make.
        at = names.index(parts[0])
        assert names[at:at + 4] == [*parts, name]


def luminance(colour):
    """Relative luminance of an sRGB hex colour, as WCAG defines it."""
    def linear(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_the_map_opens_pale_on_the_dark_canvas():
    """Jonathan's colours of 2026-11-30: a pale blue sea and a paler cyan land
    on the purple-black canvas, which stays #09070e. Until then the water was a
    dark blue four times as luminous as the canvas."""
    params = params_of(load_template())
    canvas = params['CANVAS']['value']
    assert canvas == '#09070e'
    water, land = (hex_of(*(params[f'{area}_{part}']['value'] for part in 'HSL'))
                   for area in ('WATER', 'LAND'))
    for colour, hue in ((water, 230), (land, 200)):
        at = colorsys.rgb_to_hls(*(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] * 360
        assert at == pytest.approx(hue, abs=3)
        assert luminance(colour) > 50 * luminance(canvas)


def test_axes_follow_the_graticule_and_text_follows_the_borders():
    """Two pickers colour the chart's furniture: every axis line, tick, grid
    line and view frame is the graticule's colour, and every label, title and
    the readout is the borders'.
    """
    spec = load_template()
    config = spec['config']
    lines, text = {'expr': 'GRATICULE'}, {'expr': 'BORDER'}
    assert [config['axis'][k] for k in ('domainColor', 'gridColor', 'tickColor')] == [lines] * 3
    assert config['view']['stroke'] == lines
    assert (config['style']['guide-label'], config['style']['guide-title']) == ({'fill': text}, {'fill': text})
    assert config['title'] == {'color': text, 'subtitleColor': text}
    assert layer(spec, 'map_readout')['mark']['fill'] == text


def test_the_globe_sits_in_the_middle_of_the_map():
    spec = load_template()
    view = layer(spec, 'map_view')
    assert spec['config']['projection']['translate'] == [view['width'] / 2, view['height'] / 2]


def test_the_map_says_how_many_quakes_the_table_holds():
    """The chart draws the table's filtered rows; this is their count."""
    unit = layer(load_template(), 'map_readout')
    assert unit['mark']['text'] == {'expr': "format(length(data('eq')), ',') + ' earthquakes'"}
    assert unit['data'] == {'values': [{}]}


def test_the_zoom_slider_is_logarithmic():
    """Each step of one doubles the map's scale, and zero is a zoom of 100.
    The slider sets the exponent; the camera reads `zoom`.
    """
    params = params_of(load_template())
    assert params['zoom_log']['bind'] == {
        'input': 'range', 'name': 'Zoom', 'min': -2, 'max': 8, 'step': 0.01,
        'element': '#map_controls'}
    assert params['zoom'] == {'name': 'zoom', 'expr': '100 * pow(2, zoom_log)'}


def count_scale(n):
    return {'type': 'symlog', 'constant': {'expr': f'HIST{n}_COUNTS_LOG ? 1 : LINEAR_COUNTS'}}


def test_each_histogram_has_its_own_log_counts_box():
    """One box put all three histograms' counts on a log scale; Jonathan asked
    for one each. A scale's type cannot follow a param, but symlog's constant
    can: at 1 it is a log scale that still has a zero, and at a billion it is a
    straight line over any count a query can return.
    """
    spec = load_template()
    params = params_of(spec)
    assert 'LOG_COUNTS' not in json.dumps(spec)
    for n in (1, 2, 3):
        box = params[f'HIST{n}_COUNTS_LOG']
        assert box['value'] is True  # counts are skewed; log is the better first look
        assert box['bind'] == {'input': 'checkbox', 'name': 'Log counts', 'element': f'#hist{n}_controls'}
        for part in ('brush', 'all', 'filtered'):
            y = encoding_of(spec, f'hist{n}_{part}')['y']
            assert y['scale'] == count_scale(n), f'hist{n}_{part}'
            assert y['axis']['values'] == {'expr': f'HIST{n}_COUNTS_LOG ? COUNT_TICKS : null'}, f'hist{n}_{part}'


def test_a_heatmap_cell_says_what_it_holds():
    """Hovering a cell names its two ranges in real units, its count, and --
    for a coloured cell -- the statistic behind its colour.
    """
    spec = load_template()
    grey = layer(spec, 'heat_all')['encoding']['tooltip']
    coloured = layer(spec, 'heat_filtered')['encoding']['tooltip']
    assert [(t['field'], t['title']) for t in grey] == [
        ('tip_x', 'X'), ('tip_y', 'Y'), ('n', 'Quakes'), ('tip_opacity', 'Opacity')]
    assert [(t['field'], t['title']) for t in coloured] == [
        ('tip_x', 'X'), ('tip_y', 'Y'), ('n', 'Quakes in selection'), ('tip_colour', 'Colour'),
        ('tip_opacity', 'Opacity')]


# --- layout: where the controls go, and how wide the chart is -----------------

# Where each control is drawn, in the order the template declares them. The
# histograms' and the heatmap's fill column by column, two rows deep, so the
# members of a pair sit one above the other at any width. The points' fill
# four rows deep: a picker, its contrast, the box that turns the contrast off
# and its floor.
CONTAINERS = {
    '#map_controls': ['PROJECTION', 'zoom_log', 'rotate0_deg', 'rotate0_min',
                      'rotate1_deg', 'rotate1_min', 'rotate2_deg'],
    '#hist1_controls': ['HIST1', 'hist1_bins', 'HIST1_X_LOG', 'HIST1_COUNTS_LOG'],
    '#hist2_controls': ['HIST2', 'hist2_bins', 'HIST2_X_LOG', 'HIST2_COUNTS_LOG'],
    '#hist3_controls': ['HIST3', 'hist3_bins', 'HIST3_X_LOG', 'HIST3_COUNTS_LOG'],
    '#heat_controls': ['HEAT_X', 'heat_x_bins', 'HEAT_Y', 'heat_y_bins', 'HEAT_COLOR', 'CELL_METRIC',
                       'HEAT_X_LOG', 'HEAT_Y_LOG', 'HEAT_EXP_LOG', 'HEAT_EXP_OFF',
                       'HEAT_OPACITY', 'HEAT_OPACITY_METRIC', 'HEAT_OPACITY_EXP_LOG'],
    '#point_controls': ['SIZE_VAR', 'SIZE_EXP_LOG', 'SIZE_EXP_OFF', 'SIZE_MIN',
                        'COLOR_VAR', 'COLOR_EXP_LOG', 'COLOR_EXP_OFF', 'COLOR_MIN',
                        'OPACITY_VAR', 'OPACITY_EXP_LOG', 'OPACITY_EXP_OFF', 'OPACITY_MIN',
                        'SHAPE_VAR', 'FILL_VAR', 'FILTERED_OPACITY'],
    '#colour_controls': ['CANVAS', 'BORDER', 'GRATICULE', 'WATER_H', 'WATER_S', 'WATER_L',
                         'LAND_H', 'LAND_S', 'LAND_L', 'COLOR_SCHEME'],
}
VIEW_WIDTHS = ('map_view', 'hist1_view', 'hist2_view', 'hist3_view', 'heat_view')


def test_every_control_is_drawn_in_its_group_in_this_order():
    """A paired container lays its controls out top then bottom, so the
    template's order is the layout: a selector, then its bin slider; a
    rotation, then its minutes. Every control names a container.
    """
    placed = {}
    for param in load_template()['params']:
        if 'bind' in param:
            placed.setdefault(param['bind'].get('element'), []).append(param['name'])
    assert placed == CONTAINERS


def test_spin_and_tilt_have_minutes_sliders_and_roll_does_not():
    """A whole degree is a long way at a zoom of thousands, so the two
    rotations that aim the camera turn by degrees plus sixtieths. Roll only
    levels the horizon and has the one slider.
    """
    params = params_of(load_template())
    for n, label in ((0, 'Spin'), (1, 'Tilt')):
        assert params[f'rotate{n}'] == {
            'name': f'rotate{n}', 'expr': f'rotate{n}_deg + rotate{n}_min / 60'}
        assert params[f'rotate{n}_min']['value'] == 0
        assert params[f'rotate{n}_min']['bind'] == {
            'input': 'range', 'name': f'{label} minutes', 'min': -180, 'max': 180, 'step': 1,
            'element': '#map_controls'}
    assert params['rotate2'] == {'name': 'rotate2', 'expr': 'rotate2_deg'}
    roll = params['rotate2_deg']['bind']
    assert (roll['min'], roll['max']) == (0, 180)
    assert 'rotate2_min' not in params
    for n in range(3):
        assert params[f'rotate{n}_deg']['bind']['step'] == 0.1


def test_the_map_controls_are_drawn_under_the_map():
    """The camera's controls go into a strip the page lays over the gap the
    chart leaves under the map, so the map is in view while they move.
    """
    spec = load_template()
    # The gap under the map: room for the camera's two-row strip. Measured
    # from the top of the map, not from the bottom of whatever hangs lowest in
    # the top row: with flush bounds the histograms start 560 px down, 160 px
    # under the 400 px map, however tall the legends beside it grow.
    assert (spec['bounds'], spec['spacing']) == ('flush', 560)
    # The heatmap's controls stand above the chart, so the heatmap reaches into
    # the room under it: 500 px from the map's top, its 33 px axis ending 27 px
    # above the first histogram, as a histogram's axis ends above the next.
    assert layer(spec, 'heat_view')['height'] == 500


def test_the_plots_widen_to_the_widths_they_are_given():
    """The page asks for two things: what the map and heatmap should add up
    to, and how wide the histograms can be beside their controls.
    """
    spec = build_spec(make_frame(), plot_width={'plots': 1100, 'hist': 640})
    assert {n: layer(spec, n)['width'] for n in VIEW_WIDTHS} == {
        'map_view': 682, 'heat_view': 418, 'hist1_view': 640, 'hist2_view': 640, 'hist3_view': 640}
    # The globe stays centred in the wider map.
    assert spec['config']['projection']['translate'] == [341, 200]
    assert params_of(spec)['PLOT_WIDTH']['value'] == 1100


def test_without_a_width_the_template_keeps_its_own():
    spec = build_spec(make_frame())
    assert plot_widths(None) == (500, 200, 500)
    assert {n: layer(spec, n)['width'] for n in VIEW_WIDTHS} == {
        'map_view': 500, 'hist1_view': 500, 'hist2_view': 500, 'hist3_view': 500, 'heat_view': 200}
    assert params_of(spec)['PLOT_WIDTH']['value'] == 700


@pytest.mark.parametrize('asked, plots, hist', [
    ({'plots': 100, 'hist': 50}, 560, 240),
    ({'plots': 5000, 'hist': 9000}, 2400, 2400),
    ({'plots': 901.6, 'hist': 333.3}, 902, 333),
    ({'plots': 'wide', 'hist': None}, 700, 500),
    ('wide', 700, 500),
    (900, 700, 500),
])
def test_widths_from_the_browser_are_kept_within_reason(asked, plots, hist):
    left, heat, histogram = plot_widths(asked)
    assert (left + heat, histogram) == (plots, hist)


def test_a_new_width_rebuilds_and_the_same_width_does_not():
    fit = {'plots': 900, 'hist': 500}
    first = refresh(records(make_frame()), None, None, plot_width=fit)
    again = refresh(records(make_frame()), {'rotate0_deg': 9}, first.digest, plot_width=dict(fit))
    wider = refresh(records(make_frame()), None, first.digest, plot_width={'plots': 1200, 'hist': 500})
    longer = refresh(records(make_frame()), None, first.digest, plot_width={'plots': 900, 'hist': 620})
    assert first.spec is not None
    assert again.spec is None and again.digest == first.digest
    assert wider.spec is not None and wider.digest != first.digest
    assert layer(wider.spec, 'map_view')['width'] == plot_widths({'plots': 1200, 'hist': 500})[0]
    assert longer.spec is not None and layer(longer.spec, 'hist2_view')['width'] == 620


def test_the_chart_reports_the_width_it_was_drawn_with():
    """The page measures the drawn chart against PLOT_WIDTH to learn how much
    room the axes and legends take.
    """
    assert set(BOUND_PARAMS) < set(OBSERVED_SIGNALS)
    assert 'PLOT_WIDTH' in OBSERVED_SIGNALS


def test_a_dropdown_picks_the_colour_scale():
    """It has the last of the colours' four rows to itself."""
    scheme = params_of(load_template())['COLOR_SCHEME']
    assert scheme['value'] == 'turbo'
    assert scheme['bind'] == {
        'input': 'select', 'name': 'Scale', 'element': '#colour_controls',
        'options': ['magma', 'inferno', 'plasma', 'viridis', 'cividis', 'turbo'],
        'labels': ['Magma', 'Inferno', 'Plasma', 'Viridis', 'Cividis', 'Turbo'],
    }

