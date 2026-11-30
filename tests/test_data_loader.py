from datetime import datetime

import pandas as pd
import pytest
import requests
from pytest import raises

from earthquake_dashboard.data_loader import (
    COL_TYPES,
    DT_FORMAT,
    DataLoader,
    InvalidParamError,
    add_significance_parts,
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
    #The USGS count endpoint honours 'limit': sent one, it counts no further
    #(with limit=500, at most 500), and Preview Count needs every match.
    #Offline test -- it inspects the outgoing request rather than the live
    #catalogue.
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
            'felt': [12], 'mmi': [3.9],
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


# --- taking significance apart -------------------------------------------------
# USGS's score is the larger of a magnitude part and a PAGER alert part, plus a
# "Did You Feel It?" part. The loader fills in what USGS leaves blank and works
# the parts back out. One hand-made frame, a row per case.

def parts_frame():
    return pd.DataFrame({
        #         blank    blank       red     orange    yellow    green    blank mag  unknown
        'alert': [None,    None,       'red',  'orange', 'yellow', 'green', 'green',   'purple'],
        'sig':   [499,     500,        2100,   1000,     601,      600,     300,       50],
        'mag':   [5.0,     5.5,        7.8,    6.5,      6.0,      6.2,     None,      2.0],
        'cdi':   [None,    3.1,        9.0,    None,     4.2,      0.0,     2.0,       None],
        'felt':  [None,    12.0,       5000.0, None,     39.0,     1.0,     None,      None],
        'mmi':   [None,    4.4,        9.1,    6.0,      None,     3.2,     None,      None],
    })


def parts():
    return add_significance_parts(parts_frame())


NAN = float('nan')


def same(column, expected):
    """Equal, to a thousandth, with blanks in the same places."""
    assert list(column.isna()) == [e != e for e in expected]
    assert [v for v in column if v == v] == pytest.approx([e for e in expected if e == e], abs=1e-3)


def test_a_blank_alert_is_green():
    alert = parts()['alert']
    # Whatever the score: USGS scores a quake PAGER never looked at with an
    # alert part of 0, even above 500. What USGS did say is left alone.
    assert list(alert) == ['green', 'green', 'red', 'orange', 'yellow', 'green', 'green', 'purple']
    assert alert.dtype == object


def test_mag_sig_is_a_whole_number():
    # mag squared, times 100, over 6.5, to the nearest whole number: 384.6 is
    # 385 and 465.4 is 465. Still a float column, for the quake with no magnitude.
    mag_sig = parts()['mag_sig']
    assert [None if v != v else v for v in mag_sig] == [385, 465, 936, 650, 554, 591, None, 62]
    assert mag_sig.dtype == 'float64'


def test_a_half_rounds_up():
    """Magnitudes USGS can publish land exactly on a half: 0.65 squared, times
    100, over 6.5 is 6.5, and 5.85 gives 526.5. Those go up, whichever side of
    the half the floating point happens to fall."""
    halves = pd.DataFrame({'alert': ['green'] * 4, 'sig': [7, 59, 319, 527], 'mag': [0.65, 1.95, 4.55, 5.85],
                           'cdi': [None] * 4, 'felt': [None] * 4, 'mmi': [None] * 4})
    assert list(add_significance_parts(halves)['mag_sig']) == [7, 59, 319, 527]


def test_pager_sig():
    # From the alert as filled in, so a blank one is 0. An alert PAGER does
    # not have is no figure. Yellow is 650: USGS's page on significance says 500, but the
    # scores in its feed are built with 650.
    same(parts()['pager_sig'], [0, 0, 2000, 1000, 650, 0, 0, NAN])
    assert parts()['pager_sig'].dtype == 'float64'


def test_dyfi_sig():
    # What is left of sig above the larger of the other two. A blank on either
    # side leaves a blank: there is no saying which was the larger.
    # Above the whole-number mag_sig, so it is a whole number as well.
    dyfi_sig = parts()['dyfi_sig']
    # The yellow row scores 601, under its own alert part of 650. USGS sets
    # some scores by hand (a red-alert quake at 723), and what is left over is
    # then far below zero and means nothing: it is held at 0.
    assert [None if v != v else v for v in dyfi_sig] == [114, 35, 100, 0, 0, 9, None, None]
    assert parts()['dyfi_sig'].dtype == 'float64'


def test_a_blank_felt_is_zero():
    df = parts()
    assert list(df['felt']) == [0, 12, 5000, 0, 39, 1, 0, 0]
    assert df['felt'].dtype == 'int64'


def test_cdi_and_mmi_each_fill_the_others_blank():
    """The two are on the same Modified Mercalli scale: what people reported
    and what instruments read. So a blank one takes the other's value, as USGS
    sent it, and where USGS sent neither both are 0. One USGS did send is kept,
    whatever the other.

    USGS sent cdi    -    3.1  9    -    4.2  0    2    -
    and mmi          -    4.4  9.1  6    -    3.2  -    -
    """
    df = parts()
    same(df['cdi'], [0, 3.1, 9.0, 6.0, 4.2, 0, 2.0, 0])
    same(df['mmi'], [0, 4.4, 9.1, 6.0, 4.2, 3.2, 2.0, 0])
    assert df['cdi'].dtype == df['mmi'].dtype == 'float64'


def test_is_sig_is_above_600():
    is_sig = parts()['is_sig']
    assert list(is_sig) == [False, False, True, True, True, False, False, False]
    assert is_sig.dtype == bool


def test_columns_with_nothing_in_them_keep_their_types():
    """A quiet window: USGS sends no alert, cdi, felt or mmi for any quake, and
    the columns arrive holding nothing but None."""
    df = add_significance_parts(pd.DataFrame({
        'alert': [None, None], 'sig': [10, 700], 'mag': [1.0, 6.0],
        'cdi': [None, None], 'felt': [None, None], 'mmi': [None, None],
    }))
    assert list(df['alert']) == ['green', 'green']
    for column in ('alert', 'cdi', 'felt', 'mmi', 'mag_sig', 'pager_sig', 'dyfi_sig', 'is_sig'):
        assert df[column].dtype == COL_TYPES[column], column
    assert list(df['felt']) == [0, 0] and list(df['cdi']) == [0.0, 0.0]
    assert list(df['mmi']) == [0.0, 0.0]


def test_the_parts_leave_the_frame_they_were_given_alone():
    frame = parts_frame()
    add_significance_parts(frame)
    assert 'mag_sig' not in frame.columns and frame['alert'].isna().sum() == 2
