"""The dashboard's Query card: the date range and five min/max pairs, and the
filters added on 2026-11-29, each off until it is set. See
docs/superpowers/specs/2026-11-29-query-composer-filters-design.md.
"""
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


def test_each_list_offers_the_apis_own_values():
    assert offered('alert_dropdown') == list(ALERT_LEVELS)
    assert offered('eventtype_dropdown') == list(EVENT_TYPES)
    assert offered('review_dropdown') == list(REVIEW_STATUSES)
    assert offered('catalog_dropdown') == list(CATALOGS)
    assert offered('product_dropdown') == list(PRODUCT_TYPES)
    assert offered('order_dropdown') == list(ORDERS)


def test_both_buttons_read_every_control():
    from dash._callback import GLOBAL_CALLBACK_LIST
    wanted = [(s.component_id, s.component_property) for s in dashboard.QUERY_STATES]
    assert len(wanted) == len(OPENING)
    for button in ('load_button', 'count_button'):
        [read] = [c for c in GLOBAL_CALLBACK_LIST if any(i['id'] == button for i in c['inputs'])]
        assert [(s['id'], s['property']) for s in read['state']] == wanted, button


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


def test_a_fetch_that_works_fills_the_table_and_leaves_the_count_alone(monkeypatch):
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
