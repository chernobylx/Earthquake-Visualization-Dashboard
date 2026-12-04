"""The default query window has to follow the clock, in UTC.

It stopped doing that in two places, for the same underlying reason: the window
was computed once, at import, and then never again.

``RequestParams`` spelled its bounds as literals evaluated at class-definition
time -- a fixed week in November 2025, which went stale the moment the calendar
moved past it and could not recover. The Dash page built its ``layout`` once at
import too, so ``date.today()`` froze at server start: the hosted app showed the
window as it stood on deploy day and drifted further from the present every day
the process stayed up.

The end bound is tomorrow rather than today because USGS reads both dates as
00:00 UTC and so excludes the end date itself. A window ending today would drop
today's events.
"""
import dataclasses
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from dash import Dash

from earthquake_dashboard import data_loader
from earthquake_dashboard.data_loader import (
    DEFAULT_WINDOW_DAYS,
    DT_FORMAT,
    RequestParams,
    default_window,
    utc_today,
)

# dash.register_page refuses to run before an app exists, and the page module
# calls it at import, so an app has to exist first. pages_folder='' turns off the
# auto-discovery that would then import the same page a second time.
Dash(__name__, use_pages=True, pages_folder='')

from earthquake_dashboard.pages import dashboard  # noqa: E402


def test_the_window_ends_tomorrow_so_that_today_is_included():
    _, end = default_window()
    assert datetime.strptime(end, DT_FORMAT).date() == utc_today() + timedelta(days=1)


def test_the_window_starts_a_month_back():
    # The literal, not DEFAULT_WINDOW_DAYS: reusing the constant on both sides
    # makes the test agree with whatever the window happens to be, and a month
    # is the documented default, not an implementation detail.
    assert DEFAULT_WINDOW_DAYS == 30
    start, _ = default_window()
    assert datetime.strptime(start, DT_FORMAT).date() == utc_today() - timedelta(days=30)


def test_both_bounds_land_on_midnight():
    # USGS reads a bare date as 00:00 UTC, and the widgets say so in their help
    # text; the window the loader sends has to mean the same thing.
    for bound in default_window():
        assert datetime.strptime(bound, DT_FORMAT).time() == datetime.min.time()


def test_the_day_is_read_in_utc_not_in_the_server_zone(monkeypatch):
    """The hour of the day when a host behind UTC disagrees about the date.

    date.today() is the host's local day, and every date this app shows or sends
    is UTC. Pinned against a frozen clock rather than by comparing utc_today()
    to its own body: that comparison restates the implementation, so it holds
    for date.today() too on any host whose clock is already UTC -- which is
    every CI runner this project uses.
    """
    utc_moment = datetime(2030, 3, 11, 1, 30, tzinfo=timezone.utc)
    # A fixed offset rather than a named zone: no tzdata to be missing, and the
    # only thing that matters is being far enough behind UTC to still be on the
    # 10th. Eastern daylight time, as it happens.
    local = timezone(timedelta(hours=-4))

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return utc_moment if tz else utc_moment.astimezone(local).replace(tzinfo=None)

    monkeypatch.setattr(data_loader, 'datetime', FrozenClock)

    # The premise: at this instant the two zones name different days.
    assert FrozenClock.now().date() == date(2030, 3, 10)
    assert utc_today() == date(2030, 3, 11)


def test_request_params_reads_the_clock_once_per_instance():
    """A plain default is evaluated at class definition and then frozen."""
    fields = {f.name: f for f in dataclasses.fields(RequestParams)}
    for name in ('starttime', 'endtime'):
        field = fields[name]
        assert field.default is dataclasses.MISSING, (
            f'{name} has the fixed default {field.default!r}, so it is computed '
            'once at import and goes stale'
        )
        assert field.default_factory is not dataclasses.MISSING


def test_request_params_defaults_to_the_default_window():
    params = RequestParams()
    assert (params.starttime, params.endtime) == default_window()


def test_request_params_follows_the_clock(monkeypatch):
    monkeypatch.setattr(data_loader, 'utc_today', lambda: date(2030, 3, 10))
    params = RequestParams()
    assert params.starttime == '2030-02-08 00:00:00'
    assert params.endtime == '2030-03-11 00:00:00'


def walk(node):
    """Every component in a Dash component tree, parents before children."""
    yield node
    children = getattr(node, 'children', None)
    if isinstance(children, (list, tuple)):
        for child in children:
            yield from walk(child)
    elif children is not None:
        yield from walk(children)


def date_picker(tree):
    """The date range picker inside a rendered page."""
    pickers = [c for c in walk(tree) if getattr(c, 'id', None) == 'date_range_picker']
    assert len(pickers) == 1, f'expected one date picker, found {len(pickers)}'
    return pickers[0]


def test_the_dash_layout_is_built_per_page_load():
    """A module-level layout object freezes the picker at server start."""
    assert callable(dashboard.layout), (
        'layout is a fixed component tree, so date.today() runs once when the '
        'process starts and the picker shows the deploy day from then on'
    )


def test_the_dash_picker_shows_todays_window(monkeypatch):
    monkeypatch.setattr(dashboard, 'utc_today', lambda: date(2030, 3, 10))
    picker = date_picker(dashboard.layout())
    assert picker.start_date == date(2030, 2, 8)
    assert picker.end_date == date(2030, 3, 11)


def test_the_dash_picker_moves_with_the_day(monkeypatch):
    # Two renders of the same process, a year apart: the second must not still
    # be showing the first one's window.
    monkeypatch.setattr(dashboard, 'utc_today', lambda: date(2030, 3, 10))
    first = date_picker(dashboard.layout()).end_date
    monkeypatch.setattr(dashboard, 'utc_today', lambda: date(2031, 1, 1))
    second = date_picker(dashboard.layout()).end_date
    assert (first, second) == (date(2030, 3, 11), date(2031, 1, 2))


def test_the_table_hides_the_event_url():
    """The URL rides along in the frame for the map's link, not for the table.

    A full USGS event URL is about sixty characters and the table's cells wrap,
    so showing it turns every row three lines tall and squeezes the columns
    somebody is actually reading.
    """
    df = pd.DataFrame({'place': ['x'], 'url': ['https://earthquake.usgs.gov/x'],
                       'mag': [1.0]})
    ids = [c['id'] for c in dashboard.table_columns(df)]
    assert ids == ['place', 'mag']


# --- the page loads its default query without being asked ---------------------

def test_opening_the_page_fetches_the_default_query(monkeypatch):
    """Fetch Data has not been clicked when the page is first built -- its
    n_clicks is 0 -- and the table and chart should fill anyway.
    """
    asked = {}

    class Loader:
        def __init__(self, params):
            asked['params'] = params

        def query(self):
            asked['queried'] = True

        def preprocess(self):
            return pd.DataFrame({'time': [pd.Timestamp('2026-11-01', tz='UTC')], 'mag': [5.1]})

    monkeypatch.setattr(dashboard, 'DataLoader', Loader)
    rows, columns, _count = dashboard.update_data_table(
        0, '2026-10-26', '2026-11-26', [2.5, 10], [0, 3000], [-10, 800], [-90, 90], [-180, 180],
        None, None, None, None, None, [0, 12], None, None, None, None, 'time', None)
    assert asked.get('queried') and len(rows) == 1
    assert asked['params'].minmagnitude == 2.5
    assert [c['id'] for c in columns] == ['time', 'mag']


def test_the_fetch_callback_is_allowed_to_run_when_the_page_opens():
    """Its table output is shared with Clear Table, and Dash runs a callback
    with a shared output at page load only if told to by name.
    """
    from dash._callback import GLOBAL_CALLBACK_LIST
    # The one in Python; the browser's, which empties Matching Events on a
    # press, must not run as the page opens.
    fetch = [c for c in GLOBAL_CALLBACK_LIST if not c.get('clientside_function')
             and any(i['id'] == 'load_button' for i in c['inputs'])]
    assert len(fetch) == 1
    # Dash records 'initial_duplicate' as "do not prevent the initial call".
    assert fetch[0]['prevent_initial_call'] is False


def test_the_page_has_every_container_the_chart_draws_controls_into():
    """The template names a container per group of controls; Vega logs an
    error and drops the group into the panel if the page lacks one.
    """
    from earthquake_dashboard.spec import load_template

    ids = set()

    def collect(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                collect(child)
        elif hasattr(node, 'to_plotly_json'):
            if getattr(node, 'id', None):
                ids.add(node.id)
            collect(getattr(node, 'children', None))

    collect(dashboard.build_visualizer())
    wanted = {p['bind']['element'].lstrip('#') for p in load_template()['params']
              if p.get('bind', {}).get('element')}
    assert wanted == {'map_controls', 'heat_controls', 'point_controls', 'colour_controls',
                      'hist1_controls', 'hist2_controls', 'hist3_controls'}
    assert wanted <= ids


def test_each_group_of_controls_sits_by_the_view_it_changes():
    """The points' over the map and the heatmap's beside them, over the
    heatmap, both in the flow of the page above the chart, where there is room
    for the heatmap's to stand four deep as the points' do. Everything else is
    laid over the chart, in the wrapper those are positioned against: the
    camera's under the map, each histogram's beside it, the colours' in the
    bottom right corner.
    """
    order, parents, layouts = [], {}, {}

    def collect(node, inside):
        if isinstance(node, (list, tuple)):
            for child in node:
                collect(child, inside)
        elif hasattr(node, 'to_plotly_json'):
            name = getattr(node, 'className', None) or ''
            if getattr(node, 'id', None):
                order.append(node.id)
                parents[node.id] = inside
                layouts[node.id] = name
            collect(getattr(node, 'children', None), inside + [name])

    collect(dashboard.build_visualizer(), [])
    assert order.index('point_controls') < order.index('heat_controls') < order.index('map')
    assert 'over-map' in parents['point_controls'] and 'over-heat' in parents['heat_controls']
    for name in ('point_controls', 'heat_controls'):
        assert 'chart-top' in parents[name] and 'chart-stage' not in parents[name], name
    over_chart = {'map_controls': None, 'colour_controls': 'bottom-right',
                  'hist1_controls': None, 'hist2_controls': None, 'hist3_controls': None}
    for name, wrapper in over_chart.items():
        assert 'chart-stage' in parents[name], name
        assert wrapper is None or wrapper in parents[name], name
    for n in (1, 2, 3):
        assert layouts[f'hist{n}_controls'] == f'beside-hist beside-hist{n}'
    assert layouts['colour_controls'] == 'paired-controls swatch-controls'
    assert layouts['point_controls'] == layouts['heat_controls'] == 'paired-controls'
    # All of it inside the well, so it scrolls sideways with the chart.
    for name in ('point_controls', 'heat_controls', *over_chart):
        assert any('dashboard-output' in c for c in parents[name]), name


def test_the_heatmap_controls_carry_a_title_as_the_points_do():
    """Above the chart the two blocks stand side by side, and each says whose
    controls it holds."""
    titles = []

    def collect(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                collect(child)
        elif hasattr(node, 'to_plotly_json'):
            if getattr(node, 'className', None) == 'group-name':
                titles.append(node.children)
            collect(getattr(node, 'children', None))

    collect(dashboard.build_visualizer())
    assert titles == ['Points', 'Heatmap', 'Colours']



def test_the_query_card_carries_the_catalog_status():
    """Whether the catalog is live, the window asked for and how many quakes
    are loaded stand in the Query card's banner, not in the site's nav.

    They are the card's first child, above the panel, not a tile in it.
    """
    loader = dashboard.build_loader()
    assert [getattr(c, 'id', None) or c.className for c in loader] == [
        'query-status', 'loader_control_panel', 'loader_output']
    status = loader[0].children
    assert status.className == 'status'
    live, span, count = status.children
    assert live.className == 'status-live' and live.children[-1] == 'catalog live'
    assert (span.id, count.id) == ('header_range', 'header_count')
    assert 'catalog live' not in str(loader[1].children)
