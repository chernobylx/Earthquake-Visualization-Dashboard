"""The chart saved as a page of its own: one HTML file that draws when it is
double-clicked. See docs/superpowers/specs/2026-11-28-chart-export-design.md.

The rows travel inside the spec: a page opened from disk cannot read a file
beside it. The map's controls stay live; every other control is fixed where it
was when the file was saved. The heatmap becomes a right-hand column as tall as
the map and the histograms. The page's only styling places the map's controls,
above the chart and lined up with the map, and the map, the world with it, grows
into the room they have under it on the dashboard.
"""
import copy
import json
import re
from datetime import datetime, timedelta, timezone

import dash
import pandas as pd
import pytest
from dash import Dash, dcc

from earthquake_dashboard.export import (
    HIST_GAP,
    MAP_CONTROLS,
    MAP_GAP,
    SCRIPTS,
    export_download,
    export_filename,
    export_html,
    export_spec,
)
from earthquake_dashboard.spec import (
    BOUND_PARAMS,
    DEFAULTS,
    chart_rows,
    freedman_diaconis_bins,
    load_template,
    spec_from_rows,
)

# What the records table hands the page, as Dash sends it back: times as ISO strings,
# depth downwards in km, blanks as None.
TABLE = [
    {'place': '12 km SE of Somewhere', 'time': '2026-09-11T21:23:55.907Z', 'lat': -4.98, 'lon': 106.87,
     'mag': 6.5, 'sig': 657, 'depth': 372.0, 'tsunami': False, 'cdi': 3.4, 'alert': 'green', 'felt': 12,
     'mmi': 4.4, 'mag_sig': 650.0, 'pager_sig': 0.0, 'dyfi_sig': 7.0, 'is_sig': True,
     'url': 'https://earthquake.usgs.gov/a'},
    {'place': 'Off the coast', 'time': '2026-09-01T03:00:00Z', 'lat': 35.70, 'lon': -117.52,
     'mag': 4.1, 'sig': 271, 'depth': 8.0, 'tsunami': True, 'cdi': None, 'alert': None, 'felt': 0,
     'mmi': None, 'mag_sig': 259.0, 'pager_sig': 0.0, 'dyfi_sig': 12.0, 'is_sig': False,
     'url': 'https://earthquake.usgs.gov/b'},
]
ROWS = chart_rows(pd.DataFrame(TABLE))
WHEN = datetime(2026, 11, 28, 14, 5, 9, tzinfo=timezone.utc)

# dash.register_page refuses to run before an app exists, and the page module
# calls it at import; pages_folder='' keeps Dash from importing the page again.
Dash(__name__, use_pages=True, pages_folder='')

from earthquake_dashboard.pages import dashboard  # noqa: E402


def walk(node):
    """Every component in a Dash component tree, parents before children."""
    yield node
    children = getattr(node, 'children', None)
    if isinstance(children, (list, tuple)):
        for child in children:
            yield from walk(child)
    elif children is not None:
        yield from walk(children)


def views(node):
    """Every view in a spec, however deeply composed, by name."""
    if isinstance(node, dict):
        if node.get('name'):
            yield node
        for key in ('hconcat', 'vconcat', 'concat', 'layer'):
            for child in node.get(key, []):
                yield from views(child)


def view(spec, name):
    return next(v for v in views(spec) if v['name'] == name)


def opens(spec):
    return next(p['value'] for p in spec['config']['params'] if p['name'] == DEFAULTS)


def embedded(page):
    """The spec a saved page draws, read back out of its script."""
    found = re.search(r'const spec = (.*?);\nvegaEmbed\(', page, re.S)
    assert found, 'the page embeds no spec'
    return json.loads(found.group(1))


def test_the_map_controls_are_those_the_template_puts_under_the_map():
    """Read from the template, so a control added to the map's group is live in
    a saved page too.
    """
    under_map = [p['name'] for p in load_template()['params']
                 if isinstance(p.get('bind'), dict) and p['bind'].get('element') == '#map_controls']
    assert MAP_CONTROLS == tuple(under_map)
    assert MAP_CONTROLS == ('PROJECTION', 'zoom_log', 'rotate0_deg', 'rotate0_min',
                            'rotate1_deg', 'rotate1_min', 'rotate2_deg')


def test_the_saved_spec_carries_its_rows():
    spec = export_spec(ROWS)
    assert spec['datasets'] == {'eq': ROWS}
    # The basemap is the one thing it fetches, as the dashboard does.
    urls = [json.dumps(d) for d in [node.get('data', {}) for node in views(spec)] if 'url' in d]
    assert len(urls) == 1 and 'world-110m.json' in urls[0]


def test_only_the_map_controls_stay_live():
    spec = export_spec(ROWS)
    bound = {p['name']: p['bind'] for p in spec['params'] if 'bind' in p}
    assert set(bound) == set(MAP_CONTROLS)
    assert all(b['element'] == '#map_controls' for b in bound.values())


def test_every_other_control_is_fixed_where_it_was_saved():
    """A control without its input still reads its value from DEFAULTS, where
    the dashboard writes what the chart reported. So the saved page draws what
    the dashboard showed, and nothing but the map can change it.
    """
    reported = {'COLOR_VAR': 'felt', 'COLOR_EXP_LOG': 0.7, 'COLOR_EXP_OFF': True, 'HEAT_COLOR': 'time',
                'CELL_METRIC': 'max', 'HIST2': 'depth', 'hist2_bins': 33, 'LAND_H': 120,
                'PROJECTION': 'mercator', 'rotate0_deg': 30.5}
    spec = export_spec(ROWS, reported)
    table, params = opens(spec), {p['name']: p for p in spec['params']}
    for name, value in reported.items():
        assert table[name] == value, name
    for name in set(BOUND_PARAMS) - set(MAP_CONTROLS):
        assert 'bind' not in params[name], name
        assert params[name]['expr'] == f'DEFAULTS.{name}', name
    # What the chart did not report opens where the dashboard opens it.
    untouched = opens(spec_from_rows(ROWS, reported))
    assert table == untouched


def test_a_bin_slider_left_alone_saves_the_bins_on_screen():
    """A histogram's picker changes the variable without a redraw, and its bin
    slider, and the bins drawn, stay at the rule's count for the last variable
    until the next one. The chart then reports the slider and the rule's count
    alike, which to the dashboard's next redraw means nobody has moved it, so
    that redraw starts the slider at the rule's count for the new variable. A
    saved page has no redraw and no slider: it keeps the bins on screen.
    """
    bind = next(p['bind'] for p in load_template()['params'] if p['name'] == 'hist1_bins')
    rule = freedman_diaconis_bins((row['mag'] for row in ROWS), bind['min'], bind['max'])
    on_screen = rule + 3
    assert bind['min'] <= on_screen <= bind['max']
    reported = {'HIST1': 'mag', 'hist1_bins': on_screen, 'hist1_rule': on_screen}
    sent = copy.deepcopy(reported)
    spec = export_spec(ROWS, reported)
    params = {p['name']: p for p in spec['params']}
    assert opens(spec)['hist1_bins'] == on_screen
    assert params['hist1_bins']['value'] == on_screen
    assert opens(spec_from_rows(ROWS, reported))['hist1_bins'] == rule
    # What the chart reported is the dashboard's, and stays as it was.
    assert reported == sent


def test_with_nothing_reported_every_control_opens_where_the_dashboard_does():
    assert opens(export_spec(ROWS, None)) == opens(spec_from_rows(ROWS, None))
    assert opens(export_spec(ROWS, {})) == opens(spec_from_rows(ROWS, {}))


def test_the_heatmap_stands_beside_the_map_and_the_histograms():
    """On the dashboard the heatmap stops above the histograms' rows, where
    their controls and the colours stand, which a saved page does not have. So
    the map stands over
    the three histograms, on the left, and the heatmap beside them all, from the
    map's top to the last histogram's foot. The histograms are HIST_GAP apart,
    room for each one's axis, and the heatmap stands as far right as on the
    dashboard.
    """
    fit = {'plots': 980, 'hist': 610}
    dashboard, spec = spec_from_rows(ROWS, None, fit), export_spec(ROWS, None, fit)
    assert 'vconcat' not in spec
    left, heat = spec['hconcat']
    the_map, column = left['vconcat']
    assert the_map['name'] == 'map_view'
    assert [v['name'] for v in column['vconcat']] == ['hist1_view', 'hist2_view', 'hist3_view']
    assert left['bounds'] == column['bounds'] == 'flush' and column['spacing'] == HIST_GAP
    hists = column['vconcat']
    assert heat['name'] == 'heat_view'
    assert heat['height'] == (the_map['height'] + left['spacing']
                              + sum(h['height'] for h in hists) + HIST_GAP * (len(hists) - 1))
    top_row = dashboard['vconcat'][0]
    assert spec['spacing'] == the_map['width'] + top_row['spacing']
    # The map and the heatmap as wide as on the dashboard.
    for name in ('map_view', 'heat_view'):
        assert view(spec, name)['width'] == view(dashboard, name)['width'], name
    # And nothing else is lost or moved: the same views, layers and all.
    assert sorted(v['name'] for v in views(spec)) == sorted(v['name'] for v in views(dashboard))


def test_no_histogram_is_wider_than_the_map():
    """On the dashboard a histogram can be wider than the map, under the map's
    row. In a saved page the heatmap stands beside the histograms, its axis
    200 px past the map's edge, and at the dashboard's widest a histogram's
    last label was drawn into it. So a histogram as wide as on the dashboard,
    up to the map's width.
    """
    wide = {'plots': 1257, 'hist': 929}     # a 1920 px window's
    dashboard, spec = spec_from_rows(ROWS, None, wide), export_spec(ROWS, None, wide)
    width = view(spec, 'map_view')['width']
    assert view(dashboard, 'hist1_view')['width'] > width
    assert [view(spec, f'hist{n}_view')['width'] for n in (1, 2, 3)] == [width] * 3
    narrow = {'plots': 769, 'hist': 441}    # a 1366 px window's
    dashboard, spec = spec_from_rows(ROWS, None, narrow), export_spec(ROWS, None, narrow)
    assert view(dashboard, 'hist1_view')['width'] < view(spec, 'map_view')['width']
    for n in (1, 2, 3):
        assert view(spec, f'hist{n}_view')['width'] == view(dashboard, f'hist{n}_view')['width']


def test_the_map_takes_the_room_its_controls_have_on_the_dashboard():
    """On the dashboard the map's controls stand under the map, over the
    histograms. A saved page has them above the chart, so the map grows down
    into their room, to MAP_GAP above the first histogram. That histogram
    stands where it does on the dashboard: the map's legends reach as far
    down from the map's top as they do there, 520 to 585 px on real rows by
    what sizes and fades the points, and a time histogram's last label reaches
    up to 32 px past its right end, into the column they stand in. The dashboard's rows stand
    `spacing` apart, top to top: under flush bounds a row of views has no
    height of its own.
    """
    fit = {'plots': 844, 'hist': 515}       # a 1440 px window's
    dashboard, spec = spec_from_rows(ROWS, None, fit), export_spec(ROWS, None, fit)
    left, the_map = spec['hconcat'][0], view(spec, 'map_view')
    assert the_map['height'] + left['spacing'] == dashboard['spacing']
    assert left['spacing'] == MAP_GAP
    assert the_map['height'] > view(dashboard, 'map_view')['height']
    for n in (1, 2, 3):
        assert view(spec, f'hist{n}_view')['layer'] == view(dashboard, f'hist{n}_view')['layer'], n


def scale_at(map_view, zoom):
    """The map's projection scale at a zoom: its expression is arithmetic on
    the zoom, which Python reads as Vega does."""
    return eval(map_view['projection']['scale']['expr'], {'__builtins__': {}}, {'zoom': zoom})


def test_the_world_grows_with_the_map_and_stands_in_its_middle():
    """The world fills as much of the taller map as of the dashboard's: its
    scale grows as the map does, so the Zoom slider reads what it read on the
    dashboard and draws a world that much larger. And the world stands in the
    middle of the map.
    """
    fit = {'plots': 844, 'hist': 515}
    dashboard, spec = spec_from_rows(ROWS, None, fit), export_spec(ROWS, None, fit)
    the_map, on_dashboard = view(spec, 'map_view'), view(dashboard, 'map_view')
    for zoom in (25, 100, 151.6, 25600):
        assert scale_at(the_map, zoom) == pytest.approx(
            scale_at(on_dashboard, zoom) * the_map['height'] / on_dashboard['height']), zoom
    assert opens(spec)['zoom_log'] == opens(dashboard)['zoom_log']
    rest = {key: value for key, value in the_map['projection'].items() if key != 'scale'}
    assert rest == {key: value for key, value in on_dashboard['projection'].items() if key != 'scale'}
    assert spec['config']['projection']['translate'] == [the_map['width'] // 2, the_map['height'] // 2]
    # The dashboard's world stays as it was, in the middle of the dashboard's map.
    assert scale_at(on_dashboard, 100) == 100
    assert dashboard['config']['projection']['translate'] == [on_dashboard['width'] // 2, on_dashboard['height'] // 2]


def test_saving_leaves_the_dashboards_spec_alone():
    before = spec_from_rows(ROWS, {'COLOR_VAR': 'felt'})
    copied = copy.deepcopy(before)
    export_spec(ROWS, {'COLOR_VAR': 'felt'})
    assert spec_from_rows(ROWS, {'COLOR_VAR': 'felt'}) == copied


def test_the_page_loads_the_versions_the_dashboard_draws_with():
    page = export_html(export_spec(ROWS), 'Earthquakes')
    assert SCRIPTS == ('https://cdn.jsdelivr.net/npm/vega@5.30.0',
                       'https://cdn.jsdelivr.net/npm/vega-lite@5.20.1',
                       'https://cdn.jsdelivr.net/npm/vega-embed@6.26.0')
    assert re.findall(r'<script src="([^"]+)"></script>', page) == list(SCRIPTS)


def test_the_page_styles_only_where_the_map_controls_go():
    """One stylesheet, every rule about the map's controls, and nothing in it
    that colours, fonts or frames anything: placement only.
    """
    spec = export_spec(ROWS, None, {'plots': 980, 'hist': 610})
    page = export_html(spec, 'Earthquakes')
    sheets = re.findall(r'<style>(.*?)</style>', page, re.S)
    assert len(sheets) == 1
    rules = re.findall(r'([^{}]+)\{([^{}]*)\}', sheets[0])
    assert rules
    for selector, body in rules:
        for each in selector.split(','):
            assert each.strip().startswith('#map_controls'), each
        properties = {line.split(':')[0].strip() for line in body.split(';') if line.strip()}
        assert not {p for p in properties if re.match(r'(color|background|font|border|text-|letter-|accent)', p)}, properties
    # Lined up with the map, as wide as it. How far in the map stands depends on
    # the histograms' axes, which Vega lays out by their labels, so the page
    # reads it once the chart is drawn; until then, the chart's padding.
    padding, width = spec['config']['padding'], view(spec, 'map_view')['width']
    assert f'margin-left: var(--map-left, {padding}px)' in sheets[0]
    assert f'width: {width}px' in sheets[0]


def test_the_page_lines_the_map_controls_up_with_the_map_once_it_is_drawn():
    page = export_html(export_spec(ROWS), 'Earthquakes')
    script = page[page.index('const spec = '):]
    script = script[script.index(';\nvegaEmbed('):script.index('</script>')]
    assert ".then(function () {" in script
    assert "'#vis svg .map_view_group path.background'" in script
    assert "setProperty('--map-left'" in script


def test_the_page_puts_the_map_controls_above_the_chart():
    page = export_html(export_spec(ROWS), 'Earthquakes')
    body = page[page.index('<body>'):]
    assert body.index('<div id="map_controls"></div>') < body.index('<div id="vis"></div>')


def test_the_page_draws_the_spec_it_was_given():
    spec = export_spec(ROWS, {'COLOR_VAR': 'felt'})
    page = export_html(spec, 'Earthquakes, saved 2026-11-28 14:05 UTC')
    assert embedded(page) == spec
    assert '<title>Earthquakes, saved 2026-11-28 14:05 UTC</title>' in page
    assert page.startswith('<!doctype html>')
    assert '<meta charset="utf-8">' in page


def test_the_saved_spec_is_laid_out_to_be_read():
    """Jonathan asked for it: the spec was written on one line, about a
    megabyte long for a month of quakes. It is indented two spaces a level;
    whatever fits in 100 columns stays on one line; and each quake, a record
    of plain values, keeps one line of its own, so a month of them is a few
    thousand lines rather than tens of thousands.
    """
    spec = export_spec(ROWS)
    page = export_html(spec, 'Earthquakes')
    assert embedded(page) == spec
    text = page[page.index('const spec = ') + len('const spec = '):page.index(';\nvegaEmbed(')]
    lines = text.split('\n')
    assert lines[0] == '{' and lines[-1] == '}'
    # Two spaces a level, and nothing indented by anything else.
    assert all(re.match(r'(  )*[^ ]', line) for line in lines)
    assert '\n  "datasets": {' in text and '\n    "eq": [' in text
    # One quake a line, in order, each as it is.
    first = lines.index('    "eq": [') + 1
    rows = spec['datasets']['eq']
    for line, row in zip(lines[first:first + len(rows)], rows, strict=True):
        assert line.startswith('      {') and json.loads(line.strip().rstrip(',')) == row
    assert lines[first + len(rows)] == '    ]'
    # Something short stays on one line.
    translate = spec['config']['projection']['translate']
    assert f'"translate": [{translate[0]}, {translate[1]}]' in text
    # And a line runs past 100 columns only to hold a record or one long value.
    for line in lines:
        if len(line) > 100:
            assert holds_a_record_or_one_value(line.strip().rstrip(',')), line[:120]


def holds_a_record_or_one_value(body):
    """A line of laid-out JSON: a record of plain values, one member with a
    plain value, or a plain value."""
    try:
        value = json.loads(body)
    except ValueError:
        member = json.loads('{' + body + '}')
        if len(member) != 1:
            return False
        value = next(iter(member.values()))
        return not isinstance(value, (dict, list))
    if isinstance(value, dict):
        return all(not isinstance(item, (dict, list)) for item in value.values())
    return not isinstance(value, list)


def test_no_text_in_the_rows_can_end_the_script():
    """A place name is free text. Written into a script as it stands, a
    "</script>" in one would end the script there, and the rest of the page
    would run as HTML.
    """
    hostile = '</script><script>alert(1)</script><!-- &     >'
    rows = copy.deepcopy(ROWS)
    rows[0]['place'] = hostile
    page = export_html(export_spec(rows), 'Earthquakes & <friends>')
    assert page.count('</script>') == len(SCRIPTS) + 1
    assert '<!--' not in page and '<friends>' not in page
    script = page[page.index('const spec = '):]
    assert not re.search('[<>&  ]', script[:script.index('</script>')])
    assert embedded(page)['datasets']['eq'][0]['place'] == hostile


def test_the_file_is_named_for_when_it_was_saved():
    assert export_filename(WHEN) == 'earthquakes-2026-11-28-1405.html'
    # In UTC, whatever the clock it was read from.
    eastern = WHEN.astimezone(timezone(timedelta(hours=-5)))
    assert export_filename(eastern) == 'earthquakes-2026-11-28-1405.html'


def test_the_button_saves_the_rows_on_show():
    saved = export_download(1, TABLE, {'COLOR_VAR': 'felt'}, {'plots': 980, 'hist': 610}, WHEN)
    assert saved['filename'] == 'earthquakes-2026-11-28-1405.html'
    assert saved['type'] == 'text/html'
    spec = embedded(saved['content'])
    assert spec == export_spec(ROWS, {'COLOR_VAR': 'felt'}, {'plots': 980, 'hist': 610})
    assert '<title>Earthquakes, saved 2026-11-28 14:05 UTC</title>' in saved['content']


def test_nothing_is_saved_without_rows():
    assert export_download(1, [], {}, None, WHEN) is None
    assert export_download(1, None, {}, None, WHEN) is None


def test_the_charts_panel_has_a_button_that_saves_the_chart():
    """In the chart's own panel, with the download it fills."""
    found = {getattr(c, 'id', None): c for panel in dashboard.build_visualizer_control_panel() for c in walk(panel)}
    assert found['export_button'].children == 'Save as HTML'
    assert isinstance(found['chart_export'], dcc.Download)


# Building the page builds the records table, and Dash says at every build that
# its DataTable will leave the built-in components.
@pytest.mark.filterwarnings(r'ignore:\s*The dash_table\.DataTable will be removed:DeprecationWarning')
def test_the_button_is_wired_to_the_rows_on_show_the_chart_and_its_width():
    """By id, property and order, as export_chart takes them: a misspelt id is
    a button that does nothing, the table's `data` is every row whatever its
    filter, and two States swapped save the width as the controls.
    """
    from dash._callback import GLOBAL_CALLBACK_LIST
    saves = [c for c in GLOBAL_CALLBACK_LIST if c['output'] == 'chart_export.data']
    assert len(saves) == 1
    assert [(i['id'], i['property']) for i in saves[0]['inputs']] == [('export_button', 'n_clicks')]
    assert [(s['id'], s['property']) for s in saves[0]['state']] == [
        ('data_table', 'derived_virtual_data'), ('map', 'signalData'), ('chart_plot_width', 'data')]
    on_page = {getattr(c, 'id', None) for c in walk(dashboard.layout())}
    assert {'export_button', 'chart_export', 'data_table', 'map', 'chart_plot_width'} <= on_page


def test_the_button_saves_what_the_chart_shows():
    """The table's rows on show, the controls the chart reports and the width
    the page measured: what the dashboard's own chart is drawn from."""
    controls, width = {'COLOR_VAR': 'felt'}, {'plots': 980, 'hist': 610}
    assert dashboard.export_chart(1, TABLE, controls, width, now=WHEN) == export_download(1, TABLE, controls, width, WHEN)
    assert dashboard.export_chart(1, [], controls, width, now=WHEN) is dash.no_update
