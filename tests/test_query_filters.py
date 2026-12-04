"""The query composer's filters: the API parameters both query panels can send
beyond the date range and the five min/max pairs, each left out while its
control is off. See docs/superpowers/specs/2026-11-29-query-composer-filters-design.md.
"""
import math
from pathlib import Path

import pytest
import requests

from earthquake_dashboard.data_loader import (
    ALERT_LEVELS,
    CATALOGS,
    CDI_RANGE,
    COL_TYPES,
    EVENT_TYPES,
    LIMIT_CAP,
    ORDERS,
    PRODUCT_TYPES,
    REVIEW_STATUSES,
    DataLoader,
    InvalidParamError,
    RequestParams,
    clear_cache,
    composer_filters,
    describe_count,
)

NEW = ('minalertlevel', 'minfelt', 'mincdi', 'maxcdi', 'eventtype', 'reviewstatus',
       'catalog', 'producttype')


# --- the new parameters and their checks ------------------------------------

def test_a_default_request_sends_none_of_the_new_filters():
    """requests leaves a None out of the query string, so None is not sent."""
    params = RequestParams()
    assert all(getattr(params, name) is None for name in NEW)
    assert params.limit is None and params.orderby == 'time'
    assert params.validate()


@pytest.mark.parametrize('kwargs, named', [
    ({'minalertlevel': 'purple'}, 'minalertlevel'),
    ({'reviewstatus': 'pending'}, 'reviewstatus'),
    ({'orderby': 'depth'}, 'orderby'),
    ({'limit': 0}, 'limit'),
    ({'limit': LIMIT_CAP + 1}, 'limit'),
    ({'minfelt': 0}, 'minfelt'),
    ({'mincdi': -1}, 'mincdi'),
    ({'maxcdi': 12.5}, 'maxcdi'),
    ({'mincdi': 6, 'maxcdi': 3}, 'mincdi'),
    ({'latitude': 91, 'longitude': 0, 'maxradiuskm': 100}, 'latitude'),
    ({'latitude': -91, 'longitude': 0, 'maxradiuskm': 100}, 'latitude'),
    ({'latitude': 0, 'longitude': 181, 'maxradiuskm': 100}, 'longitude'),
    ({'latitude': 0, 'longitude': -181, 'maxradiuskm': 100}, 'longitude'),
    ({'latitude': 0, 'longitude': 0, 'maxradiuskm': 0}, 'maxradiuskm'),
    ({'latitude': 0, 'longitude': 0, 'maxradiuskm': 20002}, 'maxradiuskm'),
    ({'latitude': 0, 'longitude': 0, 'maxradius': 181}, 'maxradius'),
    ({'latitude': 0, 'longitude': 0}, 'circle'),
    ({'latitude': 0, 'maxradiuskm': 100}, 'circle'),
    ({'maxradiuskm': 100}, 'circle'),
    ({'latitude': 0, 'longitude': 0, 'maxradiuskm': 10, 'maxradius': 1}, 'maxradius'),
])
def test_a_value_the_api_or_this_app_refuses_is_refused_before_sending(kwargs, named):
    """Most are the API's own rules. Three are this app's, though the API
    takes them: minfelt 0, which USGS reads as any felt count (the panels'
    felt 0 sends nothing), and an intensity range upside down or a radius of
    0, which match nothing."""
    with pytest.raises(InvalidParamError, match=named):
        RequestParams(**kwargs).validate()


@pytest.mark.parametrize('kwargs', [
    *({'minalertlevel': level} for level in ALERT_LEVELS),
    *({'reviewstatus': status} for status in REVIEW_STATUSES),
    *({'orderby': order} for order in ORDERS),
    {'limit': 1}, {'limit': LIMIT_CAP}, {'minfelt': 1},
    {'mincdi': CDI_RANGE[0], 'maxcdi': CDI_RANGE[1]}, {'mincdi': 4, 'maxcdi': 4},
    {'latitude': -90, 'longitude': 180, 'maxradiuskm': 20001.6},
    {'latitude': 90, 'longitude': -180, 'maxradiuskm': 1},
    {'latitude': 35.7, 'longitude': 139.7, 'maxradius': 5},
    {'eventtype': 'quarry blast'}, {'catalog': 'ak'}, {'producttype': 'shakemap'},
])
def test_every_value_the_api_takes_passes(kwargs):
    assert RequestParams(**kwargs).validate()


def test_the_lists_offered_are_those_seen_in_use():
    """From the API's application.json, by the rules written beside them in
    data_loader; see the design."""
    assert ALERT_LEVELS == ('green', 'yellow', 'orange', 'red')
    assert REVIEW_STATUSES == ('reviewed', 'automatic')
    assert list(ORDERS) == ['time', 'time-asc', 'magnitude', 'magnitude-asc']
    assert CDI_RANGE == (0, 12) and LIMIT_CAP == 20000
    assert EVENT_TYPES == ('earthquake', 'quarry blast', 'explosion', 'ice quake',
                           'mining explosion', 'other event', 'landslide')
    assert list(CATALOGS) == ['us', 'ak', 'ci', 'nc', 'hv', 'uw', 'nn', 'uu', 'mb', 'nm',
                              'se', 'pr', 'ok', 'tx', 'av', 'pt', 'at']
    assert list(PRODUCT_TYPES) == ['shakemap', 'dyfi', 'losspager', 'moment-tensor',
                                   'focal-mechanism', 'finite-fault', 'oaf', 'ground-failure']
    assert all(isinstance(label, str) and label for label in
               [*ORDERS.values(), *CATALOGS.values(), *PRODUCT_TYPES.values()])


# --- from the controls to the request ---------------------------------------

def test_every_control_off_sends_nothing_new():
    """Blank is None, '' or spaces; no felt reports and the whole intensity
    range are off too."""
    assert composer_filters() == {}
    assert composer_filters(near=(None, '', '  '), alert='', felt=0, cdi=[0, 12],
                            eventtype=None, reviewstatus='', catalog=None, producttype='',
                            orderby=None, limit='') == {}


def test_a_full_circle_is_sent_as_numbers():
    assert composer_filters(near=('35.68', 139.69, 500)) == {
        'latitude': 35.68, 'longitude': 139.69, 'maxradiuskm': 500.0}


@pytest.mark.parametrize('near', [(35, 139, None), (None, 139, 500), (35, None, ''), ('', '', 5)])
def test_a_half_filled_circle_is_refused_not_sent_as_the_world(near):
    with pytest.raises(InvalidParamError, match='Near a point needs a latitude, a longitude and a radius'):
        composer_filters(near=near)


def test_the_intensity_range_is_sent_once_it_is_narrowed():
    """Even the whole range keeps only quakes with a DYFI intensity: one week's
    494 quakes became 64. So the whole range sends nothing."""
    assert composer_filters(cdi=list(CDI_RANGE)) == {}
    assert composer_filters(cdi=[0.0, 12.0]) == {}
    assert composer_filters(cdi=(2, 12)) == {'mincdi': 2.0, 'maxcdi': 12.0}
    assert composer_filters(cdi=[0, 5.5]) == {'mincdi': 0.0, 'maxcdi': 5.5}


def test_each_control_that_is_set_sends_its_parameter():
    assert composer_filters(alert='orange', felt='10', eventtype='quarry blast',
                            reviewstatus='reviewed', catalog='ak', producttype='shakemap',
                            orderby='magnitude', limit=500.0) == {
        'minalertlevel': 'orange', 'minfelt': 10, 'eventtype': 'quarry blast',
        'reviewstatus': 'reviewed', 'catalog': 'ak', 'producttype': 'shakemap',
        'orderby': 'magnitude', 'limit': 500}


@pytest.mark.parametrize('felt, limit', [(10, 500), ('10', '500'), (10.0, 500.0), ('10.0', '5e2')])
def test_felt_reports_and_a_limit_are_sent_as_whole_numbers(felt, limit):
    """USGS refuses minfelt=10.0 (HTTP 400, 'Bad minfelt value'), and in
    Python 10.0 == 10, so the type is what is checked. A widget may hand over
    a float."""
    sent = composer_filters(felt=felt, limit=limit)
    assert sent == {'minfelt': 10, 'limit': 500}
    assert type(sent['minfelt']) is int and type(sent['limit']) is int


@pytest.mark.parametrize('kwargs, named', [
    ({'felt': 2.5}, 'felt reports must be a whole number'),
    ({'felt': '0.5'}, 'felt reports must be a whole number'),
    ({'limit': 2.5}, 'limit must be a whole number'),
    ({'limit': '99.9'}, 'limit must be a whole number'),
])
def test_a_fraction_of_a_report_or_of_a_limit_is_refused_not_rounded(kwargs, named):
    with pytest.raises(InvalidParamError, match=named):
        composer_filters(**kwargs)


def test_a_number_that_is_not_one_is_refused():
    with pytest.raises(InvalidParamError, match='limit must be a number'):
        composer_filters(limit='many')
    with pytest.raises(InvalidParamError, match='latitude must be a number'):
        composer_filters(near=('north', 139, 500))


def test_what_the_controls_send_passes_the_checks():
    sent = composer_filters(near=(35.68, 139.69, 500), alert='yellow', felt=1, cdi=(3, 12),
                            reviewstatus='automatic', orderby='time-asc', limit=1)
    assert RequestParams(**sent).validate()


def test_the_count_says_what_a_fetch_would_take():
    assert describe_count(3210, RequestParams()) == '3,210 events match'
    assert describe_count(1, RequestParams()) == '1 event matches'
    assert describe_count(52013, RequestParams()) == (
        '52,013 events match - over the 20,000 limit, narrow your filters or set a limit')
    assert describe_count(52013, RequestParams(limit=500, orderby='magnitude')) == (
        '52,013 events match - Fetch takes the 500 largest')
    assert describe_count(52013, RequestParams(limit=20000, orderby='time-asc')) == (
        '52,013 events match - Fetch takes the 20,000 oldest')
    assert describe_count(400, RequestParams(limit=500, orderby='magnitude')) == '400 events match'
    # As many as one request returns is not over the cap.
    assert describe_count(LIMIT_CAP, RequestParams()) == '20,000 events match'


# --- a circle across the date line ------------------------------------------
# Sent with any longitude box, USGS keeps only a circle's own side of the date
# line. Fiji, (-18, 178), 1,000 km, September 2026, M2 and up: 119 quakes
# alone, 80 of them past 180; 39 with the box -180 to 180, and 0 with
# -180 to -170, where those 80 are.

FIJI = (-18, 178, 1000)


@pytest.mark.parametrize('world', [(-180, 180), (-180.0, 180.0)])
def test_a_circle_goes_without_a_longitude_box_that_spans_the_world(world):
    sent = RequestParams(minlongitude=world[0], maxlongitude=world[1],
                         **composer_filters(near=FIJI)).sent()
    assert 'minlongitude' not in sent and 'maxlongitude' not in sent
    assert (sent['latitude'], sent['longitude'], sent['maxradiuskm']) == FIJI
    assert (sent['minlatitude'], sent['maxlatitude']) == (-90, 90)


def test_without_a_circle_the_whole_box_is_sent():
    sent = RequestParams().sent()
    assert (sent['minlatitude'], sent['maxlatitude'], sent['minlongitude'],
            sent['maxlongitude']) == (-90, 90, -180, 180)


def test_a_narrowed_longitude_box_goes_with_the_circle():
    """What was asked: the circle within the box, on the circle's side."""
    sent = RequestParams(minlongitude=170, maxlongitude=180, **composer_filters(near=FIJI)).sent()
    assert (sent['minlongitude'], sent['maxlongitude']) == (170, 180)


# --- a limit the fetch honours ----------------------------------------------

# What USGS answered on 2026-11-29 for a query that matched nothing.
NO_MATCHES = (Path(__file__).parent / 'fixtures' / 'usgs_no_matches.geojson').read_text()


class FakeUSGS:
    """Stands in for requests.get: a count answers `matching`, a query no
    events, as USGS does, and each request is kept as (method, params)."""

    def __init__(self, matching):
        self.matching = matching
        self.calls = []

    def __call__(self, url, params=None, **kwargs):
        self.calls.append((url.rsplit('/', 1)[-1], dict(params or {})))
        fake = self

        class Response:
            status_code = 200
            text = f'{{"count": {fake.matching}}}' if url.endswith('count') else NO_MATCHES

        return Response()


@pytest.fixture
def usgs(monkeypatch):
    """Installs a FakeUSGS with so many matching events; answers kept from
    other tests are forgotten first."""
    clear_cache()

    def install(matching):
        fake = FakeUSGS(matching)
        monkeypatch.setattr(requests, 'get', fake)
        return fake

    yield install
    clear_cache()


def test_with_no_limit_a_fetch_over_the_cap_is_refused_and_says_why(usgs):
    fake = usgs(21000)
    with pytest.raises(InvalidParamError, match='21,000 events match - over the 20,000 limit'):
        DataLoader(RequestParams()).query()
    assert [method for method, _ in fake.calls] == ['count']


def test_with_no_limit_exactly_the_cap_is_fetched(usgs):
    fake = usgs(LIMIT_CAP)
    DataLoader(RequestParams()).query()
    assert [method for method, _ in fake.calls] == ['count', 'query']


def test_with_no_limit_a_fetch_asks_for_every_match_up_to_the_cap(usgs):
    fake = usgs(6)
    DataLoader(RequestParams()).query()
    (_, count), (method, query) = fake.calls
    assert 'limit' not in count
    assert method == 'query' and query['limit'] == LIMIT_CAP


def test_with_a_limit_a_fetch_takes_that_many_in_order_without_counting(usgs):
    fake = usgs(52013)
    DataLoader(RequestParams(limit=500, orderby='magnitude')).query()
    [(method, query)] = fake.calls
    assert method == 'query' and query['limit'] == 500 and query['orderby'] == 'magnitude'


def test_a_count_never_sends_the_limit(usgs):
    """The count endpoint honours a limit, and the count would stop at it."""
    fake = usgs(52013)
    assert DataLoader(RequestParams(limit=500)).count() == 52013
    [(method, count)] = fake.calls
    assert method == 'count' and 'limit' not in count


def test_a_fetch_that_matches_nothing_gives_an_empty_table_of_every_column(usgs):
    """USGS answers no matches with an empty collection, which reads as a
    frame of geometry alone."""
    usgs(0)
    loader = DataLoader(RequestParams(**composer_filters(near=(0, 0, 1))))
    loader.query()
    df = loader.preprocess()
    assert df.empty
    assert {column: str(dtype) for column, dtype in df.dtypes.items()} == COL_TYPES


def test_count_and_fetch_send_a_circle_without_the_world_box(usgs):
    fake = usgs(119)
    DataLoader(RequestParams(**composer_filters(near=FIJI))).query()
    assert [method for method, _ in fake.calls] == ['count', 'query']
    for _, sent in fake.calls:
        assert 'minlongitude' not in sent and 'maxlongitude' not in sent
        assert sent['maxradiuskm'] == 1000


def test_the_request_spells_felt_reports_and_a_limit_as_whole_numbers(usgs):
    fake = usgs(52013)
    DataLoader(RequestParams(**composer_filters(felt=10.0, limit='500'))).query()
    [(_, sent)] = fake.calls
    assert (str(sent['minfelt']), str(sent['limit'])) == ('10', '500')


def test_count_and_fetch_send_the_box_when_there_is_no_circle(usgs):
    fake = usgs(6)
    DataLoader(RequestParams()).query()
    for _, sent in fake.calls:
        assert (sent['minlongitude'], sent['maxlongitude']) == (-180, 180)


# --- against the live API ---------------------------------------------------

def usgs_reachable() -> bool:
    try:
        requests.head(DataLoader.url, timeout=10)
        return True
    except requests.exceptions.RequestException:
        return False


# The catalogue is revised over time, so these assert what every event returned
# must be and that some came back, never how many the catalogue holds.
needs_usgs = pytest.mark.skipif(not usgs_reachable(), reason='USGS API unreachable')
MONTH = {'starttime': '2026-10-01 00:00:00', 'endtime': '2026-11-01 00:00:00'}


def km_between(lat1, lon1, lat2, lon2):
    """Great-circle distance on a 6,371 km sphere."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


@needs_usgs
def test_a_circle_returns_only_quakes_inside_it():
    """Around Tokyo, far from the date line. The API measures on its own
    sphere, so a kilometre of slack."""
    params = RequestParams(**MONTH, minmagnitude=2.5, **composer_filters(near=(35.68, 139.69, 1000)))
    found = DataLoader(params).query()
    assert len(found) > 0
    assert max(km_between(35.68, 139.69, p.y, p.x) for p in found.geometry) <= 1001


@needs_usgs
def test_a_circle_across_the_date_line_returns_both_sides():
    """Around Fiji, with the panels' whole-world box: Tonga, past 180, too."""
    params = RequestParams(**MONTH, minmagnitude=2.5, **composer_filters(near=FIJI))
    found = DataLoader(params).query()
    lons = [p.x for p in found.geometry]
    assert any(lon < 0 for lon in lons) and any(lon > 0 for lon in lons)
    assert max(km_between(-18, 178, p.y, p.x) for p in found.geometry) <= 1001


@needs_usgs
def test_felt_reports_return_only_quakes_felt_that_often():
    found = DataLoader(RequestParams(**MONTH, minmagnitude=2.5, minfelt=10)).query()
    assert len(found) > 0 and (found['felt'] >= 10).all()


@needs_usgs
def test_an_event_type_returns_only_that_type():
    params = RequestParams(**MONTH, minmagnitude=None, eventtype='quarry blast', limit=50)
    found = DataLoader(params).query()
    assert len(found) > 0 and set(found['type']) == {'quarry blast'}


@needs_usgs
def test_a_limit_takes_the_largest_first():
    params = RequestParams(**MONTH, minmagnitude=4, orderby='magnitude', limit=5)
    found = DataLoader(params).query()
    assert len(found) == 5 and list(found['mag']) == sorted(found['mag'], reverse=True)
    # Nothing left out is larger than the smallest taken.
    rest = DataLoader(RequestParams(**MONTH, minmagnitude=found['mag'].min() + 0.01)).count()
    assert rest <= 5
