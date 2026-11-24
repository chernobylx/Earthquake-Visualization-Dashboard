from datetime import datetime

import pytest
import requests
from pytest import raises

from earthquake_dashboard.data_loader import (
    COL_TYPES,
    DT_FORMAT,
    DataLoader,
    InvalidParamError,
)
from earthquake_dashboard.data_loader import RequestParams as RP


def usgs_reachable() -> bool:
    try:
        requests.head(DataLoader.url, timeout=10)
        return True
    except requests.exceptions.RequestException:
        return False


# The DataLoader tests query the live USGS API; skip them when it is unreachable.
needs_usgs = pytest.mark.skipif(not usgs_reachable(), reason="USGS API unreachable")

starttime = datetime(year=2025,month=11,day=20)
endtime = datetime(year=2025,month=11,day=21)
#convert them to strings
start = datetime.strftime(starttime, DT_FORMAT)
end = datetime.strftime(endtime, DT_FORMAT)
#construct params
TEST_PARAMS = RP(starttime=start, endtime=end, minmagnitude=5)



class TestRequestParams:
    invalid_format_params: RP = RP(format='goojson')
    invalid_date_params: RP = RP(starttime=datetime.strftime(datetime(year=2025,month=1,day=1), DT_FORMAT), 
                                 endtime=datetime.strftime(datetime(year=2024,month=1,day=1), DT_FORMAT))
    
    def test_validate_format(self):
        with raises(InvalidParamError, match='format must be "geojson" not "goojson"'):
            self.invalid_format_params.validate()

    def test_validate_times(self):
        with raises(InvalidParamError, match="starttime must be before endtime"):
            self.invalid_date_params.validate()
        


@needs_usgs
class TestDataLoader:
    #test DataLoader.count
    #The USGS catalog is revised over time, so assert a floor rather than an exact
    #count: this window held 6 M5+ events when the test was written.
    def test_count(self):
        dl = DataLoader(TEST_PARAMS)
        assert dl.count() >= 6

    #test DataLoader.query -- the query must return exactly what count promised
    def test_query(self):
        dl = DataLoader(TEST_PARAMS)
        assert len(dl.query()) == dl.count()
    
    def test_preprocess(self):
        #test that the dataframe has the correct columns and datatypes required by the visualizer
        dl = DataLoader(TEST_PARAMS)
        dl.query()
        df = dl.preprocess()
        
        assert not df.empty, "Input DataFrame must not be empty"
        for col in COL_TYPES.keys():
            assert col in df.columns, f"DataFrame must contain '{col}' column"
        
        
        for col, expected_type in COL_TYPES.items():
            assert df[col].dtype == expected_type, f"Column '{col}' must be of type {expected_type}"


class TestCountDoesNotSendLimit:
    #The USGS count endpoint honours 'limit', so sending it makes the count
    #saturate at the cap: any larger window reports exactly 20,000 and the
    #query() guard can never fire. Offline test -- it inspects the outgoing
    #request rather than the live catalogue.
    def test_count_omits_limit(self, monkeypatch):
        sent = {}

        class FakeResponse:
            status_code = 200
            text = '{"count": 21753}'

        def fake_get(url, params=None, **kwargs):
            sent['url'] = url
            sent['params'] = params
            return FakeResponse()

        monkeypatch.setattr(requests, 'get', fake_get)

        assert DataLoader(TEST_PARAMS).count() == 21753
        assert 'limit' not in sent['params'], \
            "count() must not send 'limit': the endpoint honours it and the count saturates"
        #every other query parameter still has to reach the API
        assert sent['params']['minmagnitude'] == TEST_PARAMS.minmagnitude
        assert sent['params']['format'] == 'geojson'


def test_preprocess_keeps_the_event_url():
    """The map links each point to its USGS event page through this field.

    preprocess() selects exactly COL_TYPES, so an undeclared column is dropped
    before any chart sees it -- the href would read nothing and the tooltip
    would show a blank. Driven through preprocess itself rather than asserting
    the COL_TYPES entry, which would restate the declaration instead of
    exercising what depends on it. Offline: the loader is handed a frame rather
    than fetching one.
    """
    import geopandas as gpd
    from shapely.geometry import Point

    url = 'https://earthquake.usgs.gov/earthquakes/eventpage/us7000abcd'
    loader = DataLoader(RP(starttime=start, endtime=end))
    loader.gdf = gpd.GeoDataFrame(
        {
            'place': ['3 km SE of Perry, Oklahoma'],
            # USGS ships the instant as epoch milliseconds.
            'time': [1_789_654_792_210],
            'mag': [4.5], 'sig': [311], 'tsunami': [0], 'cdi': [3.4],
            'alert': ['green'], 'url': [url],
        },
        # preprocess reads lon, lat and depth off the geometry's x, y and z.
        geometry=[Point(-97.2576, 36.2709, 7.28)],
    )

    df = loader.preprocess()

    assert list(df.columns) == list(COL_TYPES)
    assert df['url'].iloc[0] == url


# --- being polite to USGS: the same question is not asked twice in ten minutes ---

class FakeUSGS:
    """Stands in for requests.get and counts what reaches the network."""

    def __init__(self, status=200):
        self.status = status
        self.calls = []

    def __call__(self, url, params=None, **kwargs):
        self.calls.append((url, dict(params or {})))
        fake = self

        class Response:
            status_code = fake.status
            text = ('{"count": 6}' if url.endswith('count')
                    else '{"type": "FeatureCollection", "features": []}')

        return Response()


@pytest.fixture
def usgs(monkeypatch):
    fake = FakeUSGS()
    monkeypatch.setattr(requests, 'get', fake)
    return fake


def test_the_same_question_is_asked_of_usgs_once(usgs):
    assert DataLoader(TEST_PARAMS).count() == 6
    assert DataLoader(TEST_PARAMS).count() == 6
    assert len(usgs.calls) == 1


def test_a_different_question_is_asked(usgs):
    DataLoader(TEST_PARAMS).count()
    DataLoader(RP(starttime=start, endtime=end, minmagnitude=6)).count()
    assert len(usgs.calls) == 2


def test_an_answer_goes_stale_after_ten_minutes(usgs, monkeypatch):
    """The catalogue gains quakes by the minute; a cached answer is a courtesy
    to USGS, not a reason to show an hour-old table.
    """
    from earthquake_dashboard import data_loader
    assert data_loader.CACHE_SECONDS == 600
    now = [1000.0]
    monkeypatch.setattr(data_loader, 'monotonic', lambda: now[0])
    DataLoader(TEST_PARAMS).count()
    now[0] += 599
    DataLoader(TEST_PARAMS).count()
    assert len(usgs.calls) == 1
    now[0] += 2
    DataLoader(TEST_PARAMS).count()
    assert len(usgs.calls) == 2


def test_a_failed_request_is_not_remembered(usgs):
    usgs.status = 503
    with raises(Exception, match='HTTP Request Error: 503'):
        DataLoader(TEST_PARAMS).count()
    usgs.status = 200
    assert DataLoader(TEST_PARAMS).count() == 6
    assert len(usgs.calls) == 2


def test_only_the_latest_answers_are_kept(usgs):
    """A full query can run to megabytes, so the memory is short."""
    from earthquake_dashboard import data_loader
    for magnitude in range(data_loader.CACHE_ENTRIES + 1):
        DataLoader(RP(starttime=start, endtime=end, minmagnitude=magnitude)).count()
    asked = len(usgs.calls)
    DataLoader(RP(starttime=start, endtime=end, minmagnitude=data_loader.CACHE_ENTRIES)).count()
    assert len(usgs.calls) == asked          # the newest is still remembered
    DataLoader(RP(starttime=start, endtime=end, minmagnitude=0)).count()
    assert len(usgs.calls) == asked + 1      # the oldest was dropped


def test_reloading_a_query_costs_usgs_nothing(usgs):
    """A query is a count and then the download: two requests the first time,
    none the second -- which is every reload of the dashboard's default query.
    """
    DataLoader(TEST_PARAMS).query()
    assert [url.rsplit('/', 1)[1] for url, _ in usgs.calls] == ['count', 'query']
    DataLoader(TEST_PARAMS).query()
    assert len(usgs.calls) == 2
