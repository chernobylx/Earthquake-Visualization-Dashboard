"""The dashboard's Query card: the date range and five min/max pairs, and the
filters added on 2026-11-29, each off until it is set. See
docs/superpowers/specs/2026-11-29-query-composer-filters-design.md.
"""
import inspect

import pandas as pd
import pytest
from dash import Dash, no_update

from earthquake_dashboard.data_loader import (
    ALERT_LEVELS,
    CATALOGS,
    CDI_RANGE,
    EVENT_TYPES,
    ORDERS,
    PRODUCT_TYPES,
    REVIEW_STATUSES,
    InvalidParamError,
    RequestParams,
)

# dash.register_page refuses to run before an app exists, and the page module
# calls it at import; pages_folder='' keeps Dash from importing the page again.
Dash(__name__, use_pages=True, pages_folder='')

from earthquake_dashboard.pages import dashboard  # noqa: E402

# Building the card builds the table, whose deprecation notice says nothing here.
pytestmark = pytest.mark.filterwarnings(
    r'ignore:\s*The dash_table\.DataTable will be removed:DeprecationWarning')

TILES = ['date_range', 'mag_range', 'sig_range', 'depth_range', 'latitude_range',
         'longitude_range', 'near_point', 'felt_alerts', 'event_kind', 'results',
         'loader_button_widget', 'count_output']

# The controls as the card opens, in the order QUERY_STATES hands them over.
OPENING = ['2026-10-30', '2026-11-30', [2.0, 9.1], [0, 3000], [-100, 1000], [-90, 90],
           [-180, 180], None, None, None, None, None, [0, 12], None, None, None, None,
           'time', None]
NEW = slice(7, 19)

# Matching Events' heading as a callback reads it, as JSON, before its sentence.
H5 = {'props': {'children': 'Matching Events'}, 'type': 'H5', 'namespace': 'dash_html_components'}


def walk(node):
    """Every component in a Dash component tree, or a list of them, parents
    before children."""
    if isinstance(node, (list, tuple)):
        for child in node:
            yield from walk(child)
        return
    yield node
    children = getattr(node, 'children', None)
    if isinstance(children, (list, tuple)):
        for child in children:
            yield from walk(child)
    elif children is not None:
        yield from walk(children)


def control(id_):
    found = [c for c in walk(dashboard.build_loader()) if getattr(c, 'id', None) == id_]
    assert len(found) == 1, f'{len(found)} components are {id_!r}'
    return found[0]


def offered(id_):
    return [o['value'] if isinstance(o, dict) else o for o in control(id_).options]


def with_new(*values):
    controls = list(OPENING)
    controls[NEW] = values
    return controls


def test_the_card_holds_twelve_tiles_the_four_new_after_longitude():
    assert [tile.id for tile in dashboard.build_loader()[1].children] == TILES


def test_each_new_control_opens_off():
    for id_ in ('near_latitude', 'near_longitude', 'near_radius', 'felt_input', 'limit_input'):
        assert control(id_).type == 'number' and control(id_).value is None, id_
    for id_ in ('alert_dropdown', 'eventtype_dropdown', 'review_dropdown', 'catalog_dropdown',
                'product_dropdown'):
        assert control(id_).value is None and control(id_).placeholder == 'Any', id_
    assert control('cdi_range_slider').value == list(CDI_RANGE)
    assert control('order_dropdown').value == 'time'


def test_every_number_field_hands_over_whatever_is_typed():
    """A browser blanks a value that misses a field's step, and Dash then sends
    None: Felt by 2.5 with step 1 was dropped while the field still read 2.5.
    With any step the value arrives, and the server says what is wrong."""
    for id_ in ('near_latitude', 'near_longitude', 'near_radius', 'felt_input', 'limit_input'):
        field = control(id_)
        assert field.step == 'any' and getattr(field, 'min', None) is None, id_
        assert getattr(field, 'max', None) is None, id_


class NoRequest:
    """A DataLoader that fails the test if it is asked anything."""

    def __init__(self, params):
        raise AssertionError('a refused query reached USGS')


def test_a_fraction_of_a_report_or_a_limit_says_why_it_cannot_query(monkeypatch):
    monkeypatch.setattr(dashboard, 'DataLoader', NoRequest)
    felt = with_new(None, None, None, None, 2.5, [0, 12], None, None, None, None, 'time', None)
    limit = with_new(None, None, None, None, None, [0, 12], None, None, None, None, 'time', 2.5)
    for controls, reason in ((felt, 'felt reports'), (limit, 'limit')):
        said = f"Can't query: {reason} must be a whole number"
        assert dashboard.count_earthquakes(1, *controls)[1] == said
        assert dashboard.update_data_table(1, *controls)[2][1] == said


@pytest.mark.parametrize('near, felt, limit, said', [
    ((91, 0, 100), None, None, 'latitude must be from -90 to 90'),
    ((0, -181, 100), None, None, 'longitude must be from -180 to 180'),
    ((0, 0, -5), None, None, 'maxradiuskm must be more than 0'),
    ((None, None, None), -5, None, 'minfelt must be at least 1'),
    ((None, None, None), None, 0, 'limit must be from 1 to 20000'),
])
def test_preview_count_and_fetch_say_why_usgs_would_refuse(monkeypatch, near, felt, limit, said):
    """Refused by RequestParams.validate(), after composer_filters() let them
    through, and before any request."""
    monkeypatch.setattr(dashboard, 'DataLoader', NoRequest)
    controls = with_new(*near, None, felt, [0, 12], None, None, None, None, 'time', limit)
    assert dashboard.count_earthquakes(1, *controls)[1].startswith(f"Can't query: {said}")
    assert dashboard.update_data_table(1, *controls)[2][1].startswith(f"Can't query: {said}")


def test_each_list_offers_the_apis_own_values():
    assert offered('alert_dropdown') == list(ALERT_LEVELS)
    assert offered('eventtype_dropdown') == list(EVENT_TYPES)
    assert offered('review_dropdown') == list(REVIEW_STATUSES)
    assert offered('catalog_dropdown') == list(CATALOGS)
    assert offered('product_dropdown') == list(PRODUCT_TYPES)
    assert offered('order_dropdown') == list(ORDERS)


# Each control the buttons read, and the query_params() parameter it fills.
# Written out rather than read from QUERY_STATES: a list checked against itself
# misses a swapped pair, a misnamed id and a wrong property alike.
READS = [
    ('date_range_picker', 'start_date', 'start_date'),
    ('date_range_picker', 'end_date', 'end_date'),
    ('mag_range_slider', 'value', 'magrange'),
    ('sig_range_slider', 'value', 'sigrange'),
    ('depth_range_slider', 'value', 'depthrange'),
    ('latitude_range_slider', 'value', 'latrange'),
    ('longitude_range_slider', 'value', 'lonrange'),
    ('near_latitude', 'value', 'near_latitude'),
    ('near_longitude', 'value', 'near_longitude'),
    ('near_radius', 'value', 'near_radius'),
    ('alert_dropdown', 'value', 'alert'),
    ('felt_input', 'value', 'felt'),
    ('cdi_range_slider', 'value', 'cdi'),
    ('eventtype_dropdown', 'value', 'eventtype'),
    ('review_dropdown', 'value', 'review'),
    ('catalog_dropdown', 'value', 'catalog'),
    ('product_dropdown', 'value', 'product'),
    ('order_dropdown', 'value', 'order'),
    ('limit_input', 'value', 'limit'),
]


def on_the_server(button):
    """The callbacks a press of `button` runs in Python, not in the browser."""
    from dash._callback import GLOBAL_CALLBACK_LIST
    return [c for c in GLOBAL_CALLBACK_LIST
            if not c.get('clientside_function') and any(i['id'] == button for i in c['inputs'])]


def test_both_buttons_read_every_control_into_its_own_parameter():
    states = [(id_, prop) for id_, prop, _ in READS]
    assert [(s.component_id, s.component_property) for s in dashboard.QUERY_STATES] == states
    assert list(inspect.signature(dashboard.query_params).parameters) == [
        name for _, _, name in READS]
    assert len(READS) == len(OPENING)
    for button, first in (('load_button', []), ('count_button', [])):
        [read] = on_the_server(button)
        assert [(s['id'], s['property']) for s in read['state']] == first + states, button


def test_either_button_empties_matching_events_as_it_is_pressed():
    """The browser empties the box on the press, so nothing an earlier query
    left there stands while USGS answers this one; the button's own callback
    then says what USGS answered. The fetch Dash makes as the page opens is no
    press, and leaves the prompt where it is."""
    import json
    import re

    from dash._callback import GLOBAL_CALLBACK_LIST, GLOBAL_INLINE_SCRIPTS
    [empty] = [c for c in GLOBAL_CALLBACK_LIST if c.get('clientside_function')
               and c['output'].split('@')[0] == 'count_output.children']
    assert sorted((i['id'], i['property']) for i in empty['inputs']) == [
        ('count_button', 'n_clicks'), ('load_button', 'n_clicks')]
    assert empty['state'] == []
    assert empty['prevent_initial_call'] is True
    name = empty['clientside_function']['function_name']
    [script] = [s for s in GLOBAL_INLINE_SCRIPTS if name in s]
    returned = re.search(r'return (\[.*\]);', script, re.S)
    assert returned and json.loads(returned.group(1)) == [H5, '']


def test_every_control_read_is_on_the_card_with_that_property():
    for id_, prop, _ in READS:
        assert prop in control(id_).available_properties, (id_, prop)


def test_the_card_as_it_opens_asks_what_it_asked_before():
    """With every new control off the request is the card's old twelve."""
    assert dashboard.query_params(*OPENING) == RequestParams(
        starttime='2026-10-30 00:00:00', endtime='2026-11-30 00:00:00',
        minmagnitude=2.0, maxmagnitude=9.1, minsig=0, maxsig=3000, mindepth=-100,
        maxdepth=1000, minlatitude=-90, maxlatitude=90, minlongitude=-180, maxlongitude=180)


def test_the_new_controls_reach_the_request():
    params = dashboard.query_params(*with_new(35.68, 139.69, 500, 'orange', 10, [3, 12],
                                              'earthquake', 'reviewed', 'us', 'shakemap',
                                              'magnitude', 500))
    assert (params.latitude, params.longitude, params.maxradiuskm) == (35.68, 139.69, 500.0)
    assert (params.minalertlevel, params.minfelt, params.mincdi, params.maxcdi) == (
        'orange', 10, 3.0, 12.0)
    assert (params.eventtype, params.reviewstatus, params.catalog, params.producttype) == (
        'earthquake', 'reviewed', 'us', 'shakemap')
    assert (params.orderby, params.limit) == ('magnitude', 500)


def test_a_missing_date_is_refused_with_a_reason():
    controls = list(OPENING)
    controls[1] = None
    with pytest.raises(InvalidParamError, match='Pick a start and an end date'):
        dashboard.query_params(*controls)


def test_a_query_usgs_would_refuse_says_why_and_the_table_keeps_its_rows():
    half_a_circle = with_new(35.68, None, None, None, None, [0, 12], None, None, None, None,
                             'time', None)
    data, columns, said = dashboard.update_data_table(1, *half_a_circle)
    assert data is no_update and columns is no_update
    reason = "Can't query: Near a point needs a latitude, a longitude and a radius"
    assert said[1] == reason
    assert dashboard.count_earthquakes(1, *half_a_circle)[1] == reason


def test_a_fetch_over_the_cap_says_how_many_match_and_the_table_keeps_its_rows(monkeypatch):
    class Loader:
        def __init__(self, params):
            pass

        def query(self):
            raise InvalidParamError(
                '21,000 events match - over the 20,000 limit, narrow your filters or set a limit')

    monkeypatch.setattr(dashboard, 'DataLoader', Loader)
    data, columns, said = dashboard.update_data_table(1, *OPENING)
    assert data is no_update and columns is no_update
    assert said[1].startswith("Can't query: 21,000 events match")


def test_the_fetch_as_the_page_opens_fills_the_table_and_leaves_the_count_alone(monkeypatch):
    """n_clicks 0: nothing under Matching Events is false yet, and this fetch,
    the slowest, would be the likeliest to land after a Preview Count."""
    class Loader:
        def __init__(self, params):
            pass

        def query(self):
            pass

        def preprocess(self):
            return pd.DataFrame({'time': [pd.Timestamp('2026-11-01', tz='UTC')], 'mag': [5.1]})

    monkeypatch.setattr(dashboard, 'DataLoader', Loader)
    data, columns, said = dashboard.update_data_table(0, *OPENING)
    assert len(data) == 1 and [c['id'] for c in columns] == ['time', 'mag']
    assert said is no_update


def test_a_fetch_that_matches_nothing_empties_the_table_and_says_so(monkeypatch):
    class Loader:
        def __init__(self, params):
            self.params = params

        def query(self):
            pass

        def preprocess(self):
            return pd.DataFrame({'time': pd.Series(dtype='datetime64[ns, UTC]'),
                                 'mag': pd.Series(dtype='float64')})

    monkeypatch.setattr(dashboard, 'DataLoader', Loader)
    data, columns, said = dashboard.update_data_table(1, *OPENING)
    assert data == [] and [c['id'] for c in columns] == ['time', 'mag']
    assert said[1] == '0 events match'


class Rows:
    """A DataLoader whose fetch finds `n` quakes; its count, if asked, says
    `matching`, or fails when `matching` is an exception."""
    asked = []

    def __init__(self, n, matching=None):
        self.n, self.matching = n, matching

    def __call__(self, params):
        self.params = params
        return self

    def query(self):
        pass

    def preprocess(self):
        return pd.DataFrame({'time': [pd.Timestamp('2026-11-01', tz='UTC')] * self.n,
                             'mag': [5.1] * self.n})

    def count(self):
        Rows.asked.append(self.n)
        if isinstance(self.matching, Exception):
            raise self.matching
        assert self.matching is not None, 'a fetch under its limit asked for a count'
        return self.matching


ONE_ROW = Rows(1)
LIMIT_5 = with_new(None, None, None, None, None, [0, 12], None, None, None, None, 'time', 5)


def test_a_fetch_says_how_many_match_its_own_query(monkeypatch):
    """Whatever stood under Matching Events before: a refusal, the "0 events
    match" of an empty fetch (found in verification beside the rows of the
    next), or a count of another query."""
    monkeypatch.setattr(dashboard, 'DataLoader', ONE_ROW)
    data, _, said = dashboard.update_data_table(2, *OPENING)
    assert len(data) == 1 and said[1] == '1 event matches'


def test_a_fetch_that_stops_at_its_limit_asks_how_many_match(monkeypatch):
    monkeypatch.setattr(dashboard, 'DataLoader', Rows(5, matching=3231))
    data, _, said = dashboard.update_data_table(1, *LIMIT_5)
    assert len(data) == 5 and said[1] == '3,231 events match - Fetch takes the 5 newest'


def test_a_fetch_under_its_limit_asks_no_count(monkeypatch):
    """Fewer rows than the limit are every match."""
    Rows.asked.clear()
    monkeypatch.setattr(dashboard, 'DataLoader', Rows(3))
    said = dashboard.update_data_table(1, *LIMIT_5)[2]
    assert said[1] == '3 events match' and Rows.asked == []


def test_a_kept_count_below_the_rows_loaded_is_not_believed(monkeypatch):
    """USGS's answers are kept ten minutes, so a count can be older than the
    rows; the fetch never says fewer match than it loaded."""
    monkeypatch.setattr(dashboard, 'DataLoader', Rows(5, matching=4))
    assert dashboard.update_data_table(1, *LIMIT_5)[2][1] == '5 events match'


def test_a_fetch_whose_count_fails_still_loads_its_rows(monkeypatch):
    monkeypatch.setattr(dashboard, 'DataLoader', Rows(5, matching=Exception('HTTP Request Error: 503')))
    data, _, said = dashboard.update_data_table(1, *LIMIT_5)
    assert len(data) == 5 and said[1] == 'Press Preview Count'


# --- the banner over the card ---------------------------------------------

@pytest.mark.parametrize('sentence, count', [
    ('3,218 events match - Fetch takes the 5 newest', '3,218'),
    ('52,013 events match - over the 20,000 limit, narrow your filters or set a limit', '52,013'),
    ('52,013 events match - Fetch takes the 20,000 newest', '52,013'),
    ('1 event matches', '1'),
    ('0 events match', '0'),
])
def test_the_banner_shows_the_count_a_sentence_starts_with(sentence, count):
    """With the table empty; it once joined every digit ('3,2185 matching')."""
    for shown in (dashboard.count_says(sentence), [H5, sentence]):
        _, said = dashboard.mirror_status(shown, [], '2026-10-30', '2026-11-30')
        assert said[0].children == count and said[1] == ' matching'


@pytest.mark.parametrize('sentence', [
    "Can't query: limit must be from 1 to 20000",
    "Can't query: latitude must be from -90 to 90",
    "Can't query: maxradiuskm must be more than 0 and at most 20001.6",
    "Can't query: Near a point needs a latitude, a longitude and a radius",
    'Press Preview Count',
])
def test_a_sentence_that_starts_with_no_count_leaves_the_banner_unasked(sentence):
    _, said = dashboard.mirror_status([H5, sentence], [], '2026-10-30', '2026-11-30')
    assert said == 'no query yet'


def test_rows_on_the_table_beat_any_sentence():
    _, said = dashboard.mirror_status([H5, '9 events match'], [{}] * 29, None, None)
    assert said[0].children == '29' and said[1] == ' loaded'


def test_preview_count_says_what_a_fetch_would_take(monkeypatch):
    class Loader:
        def __init__(self, params):
            pass

        def count(self):
            return 52013

    monkeypatch.setattr(dashboard, 'DataLoader', Loader)
    controls = with_new(None, None, None, None, None, [0, 12], None, None, None, None,
                        'magnitude', 500)
    assert dashboard.count_earthquakes(1, *controls)[1] == (
        '52,013 events match - Fetch takes the 500 largest')
