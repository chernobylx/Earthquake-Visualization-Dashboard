import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
from time import monotonic
from typing import Optional

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

#Datetime format for the project
DT_FORMAT = "%Y-%m-%d %H:%M:%S"

# How far back the default query window reaches, and the one place this package
# reads the current day.
#
# Both bounds used to be literals -- datetime(2025, 11, 20) and a week later --
# and a dataclass default is evaluated once, at class definition. So the window
# never moved: by the time anyone read it, it named a week already in the past.
# Both front-ends send dates of their own, so this only ever reached a library
# caller, and it reached them silently.
#
# The end bound is tomorrow rather than today because USGS reads a bare date as
# 00:00 UTC and therefore excludes the end date itself. A window ending today
# stops before today's events.
DEFAULT_WINDOW_DAYS = 30


def utc_today() -> date:
    """Today's date in UTC.

    Not ``date.today()``, which is the host's local day: on a host behind UTC
    the two disagree for part of every day, and every date this app shows or
    sends is UTC.
    """
    return datetime.now(timezone.utc).date()


def default_window() -> tuple[str, str]:
    """``(starttime, endtime)`` for the last month, ending tomorrow at 00:00 UTC."""
    today = utc_today()
    start = datetime.combine(today - timedelta(days=DEFAULT_WINDOW_DAYS), time.min)
    end = datetime.combine(today + timedelta(days=1), time.min)
    return start.strftime(DT_FORMAT), end.strftime(DT_FORMAT)


#columns and their types expected by the datavisuzlizer
COL_TYPES = {'place': 'object',
            'time': 'datetime64[ns, UTC]',
            'lat': 'float64',
            'lon': 'float64',
            'mag': 'float64',
            'sig': 'int64',
            'depth': 'float64',
            'tsunami': 'bool',
            'cdi': 'float64',
            'alert': 'object',
            # USGS's own count of "Did You Feel It?" reports and its instrumental
            # intensity, then the parts its significance score is made of. See
            # add_significance_parts.
            'felt': 'int64',
            'mmi': 'float64',
            'mag_sig': 'float64',
            'pager_sig': 'float64',
            'dyfi_sig': 'float64',
            'is_sig': 'bool',
            # The event's page on earthquake.usgs.gov. USGS ships it with every
            # feature, so it costs nothing to carry, and it is what lets the map
            # link a point to its source record.
            'url': 'object',
}

# Vega applies no type inference to a CSV source, and Vega-Lite only fills in a
# parse for fields it encodes itself -- the heatmap converts time with its own
# toDate() calculate, so that stream got none and every column arrived as text.
# A brush then compared an ISO string against epoch milliseconds (NaN, so the
# heatmap emptied) and max(mag) was a lexicographic max. Front-ends that serve
# the frame by URL declare this alongside the data; inline JSON is already typed.
VEGA_PARSE_KINDS = {'datetime64[ns, UTC]': 'date',
                    'float64': 'number',
                    'int64': 'number',
                    'bool': 'boolean',
}


# Columns that ride along for a chart to use rather than for anyone to read. A
# full USGS event URL is around sixty characters and both front-ends' tables wrap
# their cells, so showing it makes every row several lines tall and squeezes the
# columns somebody is actually looking at. The map links each point instead.
HIDDEN_COLUMNS = ('url',)


def vega_parse() -> dict[str, str]:
    """The Vega ``format.parse`` map implied by COL_TYPES.

    Text columns are left out: Vega reads CSV fields as strings already.
    """
    return {col: VEGA_PARSE_KINDS[dtype]
            for col, dtype in COL_TYPES.items()
            if dtype in VEGA_PARSE_KINDS}


# What a PAGER alert level adds to USGS's significance score. USGS's page on it
# (earthquake.usgs.gov/earthquakes/browse/significant.php) gives yellow as 500,
# but the scores in the feed are built with 650: of 203 yellow quakes from 2018
# to 2026 all 203 fit 650 and 44 fit 500, and a yellow quake nobody reported
# feeling scores exactly 650. dyfi_sig is what is left of the feed's sig, so
# this has to be the figure the feed used.
PAGER_SIG = {'red': 2000, 'orange': 1000, 'yellow': 650, 'green': 0}


def add_significance_parts(df: pd.DataFrame) -> pd.DataFrame:
    """A copy of `df` with USGS's significance score taken apart.

    USGS scores a quake as the larger of a magnitude part and a PAGER alert
    part, plus a "Did You Feel It?" part. This fills in two columns USGS often
    leaves blank and works the parts back out:

    - `alert`: a blank one is green. USGS scores a quake PAGER never looked
      at with an alert part of 0, whatever its `sig`.
    - `mag_sig`: mag squared, times 100, over 6.5, to the nearest whole number.
    - `pager_sig`: red 2000, orange 1000, yellow 650, green 0.
    - `dyfi_sig`: what is left of `sig` above the larger of those two, and
      never less than 0.
    - `cdi` and `mmi`: a blank one takes the other, on the same scale, and
      is 0 where USGS sent neither. `felt`: blank is 0, and a whole number.
    - `is_sig`: `sig` above 600.

    `dyfi_sig` is taken from the rounded `mag_sig`, so it is a whole number
    too. A quake with no magnitude has no `mag_sig` or `dyfi_sig`, and one
    whose alert is not a PAGER level has no `pager_sig` or `dyfi_sig`: there
    is no saying which of the two parts was the larger when one is missing.
    """
    df = df.copy()

    def number(column: str) -> pd.Series:
        # A column USGS sent nothing in arrives as objects, all None.
        return pd.to_numeric(df[column], errors='coerce').astype('float64')

    alert = df['alert'].astype(object)
    df['alert'] = alert.where(alert.notna(), 'green')
    # To the nearest whole number, a half going up. Rounded to nine places
    # first: 5.85 squared, times 100, over 6.5 is 526.5, and floating point
    # puts some such halves a hair below.
    df['mag_sig'] = np.floor((number('mag') ** 2 * 100 / 6.5).round(9) + 0.5)
    df['pager_sig'] = df['alert'].map(PAGER_SIG).astype('float64')
    # np.maximum, not a row-wise max: that one skips a blank. Held at zero:
    # USGS sets some scores by hand, which leaves them below their own parts
    # (a red-alert quake scored 723 would come to -1277), and a felt part
    # below nothing means nothing.
    df['dyfi_sig'] = (df['sig'] - np.maximum(df['mag_sig'], df['pager_sig'])).clip(lower=0)
    # cdi and mmi are on the same Modified Mercalli scale, what people reported
    # and what instruments read, so a blank one takes the other as USGS sent
    # it, and where USGS sent neither both are 0. One USGS did send is kept.
    cdi, mmi = number('cdi'), number('mmi')
    df['cdi'] = cdi.fillna(mmi).fillna(0.0)
    df['mmi'] = mmi.fillna(cdi).fillna(0.0)
    df['felt'] = number('felt').fillna(0).astype('int64')
    df['is_sig'] = (df['sig'] > 600).astype(bool)
    return df


# What the query panels offer beyond the date range and the five min/max pairs.
# The values are the API's own (https://earthquake.usgs.gov/fdsnws/event/1/), from
# its application.json, whose lists hold duplicates ('quarry blast',
# 'quarry_blast') and internal names. Event types: those with 10 or more events
# in the year to 2026-11-30. Networks: USGS's own, the regional networks and the
# two tsunami warning centres, each with events in that year; the rest, such as
# ShakeAlert's 'ew' (66 that year), are left out. Products: eight a reader would
# ask for. See docs/superpowers/specs/2026-11-29-query-composer-filters-design.md.
ALERT_LEVELS = ('green', 'yellow', 'orange', 'red')
REVIEW_STATUSES = ('reviewed', 'automatic')
ORDERS = {'time': 'Newest first', 'time-asc': 'Oldest first',
          'magnitude': 'Largest first', 'magnitude-asc': 'Smallest first'}
CDI_RANGE = (0, 12)
# The most events the API returns for one query.
LIMIT_CAP = 20000
RADIUS_KM_MAX = 20001.6
EVENT_TYPES = ('earthquake', 'quarry blast', 'explosion', 'ice quake',
               'mining explosion', 'other event', 'landslide')
# A catalog does not narrow the preferred solutions to one network's: it returns
# that network's own, with its magnitude, time, depth, coordinates and id (the
# place name stays the same). The Peru quake USGS
# lists as M6.7 (us6000ucfm) comes back from 'pt' as M6.9 (pt26325050), about
# 40 km away, so it passes a 6.8 minimum that the preferred solution does not.
CATALOGS = {
    'us': 'USGS, worldwide', 'ak': 'Alaska', 'ci': 'Southern California',
    'nc': 'Northern California', 'hv': 'Hawaii', 'uw': 'Pacific Northwest',
    'nn': 'Nevada', 'uu': 'Utah', 'mb': 'Montana', 'nm': 'New Madrid',
    'se': 'Southeastern US', 'pr': 'Puerto Rico', 'ok': 'Oklahoma', 'tx': 'Texas',
    'av': 'Alaska volcanoes', 'pt': 'Pacific Tsunami Warning Center',
    'at': 'National Tsunami Warning Center'}
PRODUCT_TYPES = {
    'shakemap': 'ShakeMap', 'dyfi': 'Did You Feel It?', 'losspager': 'PAGER',
    'moment-tensor': 'Moment tensor', 'focal-mechanism': 'Focal mechanism',
    'finite-fault': 'Finite fault', 'oaf': 'Aftershock forecast',
    'ground-failure': 'Ground failure'}


#A custom error class for validating GeoJSONRequestParams
class InvalidParamError(Exception):
    def __init__(self, message: str):
        self.message: str
        self.message = message
        super().__init__(self.message)

@dataclass 
class RequestParams:
    #a dataclass for storing geojson api request params for the usgs api at https://earthquake.usgs.gov/fdsnws/event/1/
    format: str = 'geojson' #format must be geojson

    #starttime must be before endtime if both are specified.
    #Read per instance through a factory, not written as a literal: a plain
    #dataclass default is computed once when this class is defined, which is how
    #the old hardcoded November 2025 window got stuck there. See default_window.
    starttime: Optional[str] = field(default_factory=lambda: default_window()[0])
    endtime: Optional[str] = field(default_factory=lambda: default_window()[1])

    #minmagnitude must be less than maxmagnitude if both are specified
    minmagnitude: Optional[float] = 6.0
    maxmagnitude: Optional[float] = None

    #define a rectangle of coordinates to filter earthquakes
    minlatitude: Optional[float] = -90.0
    maxlatitude: Optional[float] = 90.0
    minlongitude: Optional[float] = -180.0
    maxlongitude: Optional[float] = 180.0

    #define a circle centered at latitude and longitude with radius maxradius or maxradiuskm
    #if both rectangle and circle are used the intersection is returned which may be empty;
    #see sent() for the date line
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    #maxradius and maxradiuskm cannot be used together
    maxradiuskm: Optional[float] = None #radius in km, more than 0 and at most RADIUS_KM_MAX
    maxradius: Optional[float] = None #radius in degrees, more than 0 and at most 180

    #Up to how many events a query returns, in `orderby`'s order, at most
    #LIMIT_CAP. None: every match, which DataLoader.query() refuses over
    #LIMIT_CAP rather than cut short.
    limit: Optional[int] = None
    offset: int = 1
    orderby: str = 'time' #one of ORDERS

    mindepth: float = -100
    maxdepth: float = 1000

    minsig: Optional[int] = None
    maxsig: Optional[int] = None

    #Each filter below keeps only events that carry its data: a quake with no
    #DYFI intensity fails mincdi=0, and one with no PAGER alert fails any level.
    #None is not sent (requests leaves it out of the query string).
    minalertlevel: Optional[str] = None #one of ALERT_LEVELS, or higher
    minfelt: Optional[int] = None #at least this many DYFI responses, from 1
    mincdi: Optional[float] = None #DYFI community intensity, within CDI_RANGE
    maxcdi: Optional[float] = None
    eventtype: Optional[str] = None #e.g. one of EVENT_TYPES
    reviewstatus: Optional[str] = None #one of REVIEW_STATUSES
    catalog: Optional[str] = None #e.g. one of CATALOGS
    producttype: Optional[str] = None #e.g. one of PRODUCT_TYPES

    def validate(self):
        try:
            assert self.format == 'geojson', f'format must be "geojson" not "{self.format}"'
            
            if (self.starttime is not None) and (self.endtime is not None):
                start = datetime.strptime(self.starttime, DT_FORMAT)
                end = datetime.strptime(self.endtime, DT_FORMAT)
                assert start < end, "starttime must be before endtime"


            #TODO: if min{param} and max{param} assert min{param} < max{param}
            for param in ['latitude', 'longitude', 'magnitude', 'sig', 'depth']:
                if (self.__getattribute__(f'min{param}') is not None) and (self.__getattribute__(f'max{param}') is not None):
                   assert self.__getattribute__(f'min{param}') < self.__getattribute__(f'max{param}'), f'min{param} must be less than max{param}'

            if self.limit is not None:
                assert 1 <= self.limit <= LIMIT_CAP, f'limit must be from 1 to {LIMIT_CAP}'
            assert self.orderby in ORDERS, f'orderby must be one of {", ".join(ORDERS)}'
            if self.minalertlevel is not None:
                assert self.minalertlevel in ALERT_LEVELS, \
                    f'minalertlevel must be one of {", ".join(ALERT_LEVELS)}'
            if self.reviewstatus is not None:
                assert self.reviewstatus in REVIEW_STATUSES, \
                    f'reviewstatus must be one of {", ".join(REVIEW_STATUSES)}'
            if self.minfelt is not None:
                assert self.minfelt >= 1, 'minfelt must be at least 1'
            for name in ('mincdi', 'maxcdi'):
                value = getattr(self, name)
                if value is not None:
                    assert CDI_RANGE[0] <= value <= CDI_RANGE[1], \
                        f'{name} must be from {CDI_RANGE[0]} to {CDI_RANGE[1]}'
            if (self.mincdi is not None) and (self.maxcdi is not None):
                assert self.mincdi <= self.maxcdi, 'mincdi must not be more than maxcdi'

            #A circle is a centre and one radius, or none of them.
            radii = [r for r in (self.maxradiuskm, self.maxradius) if r is not None]
            assert len(radii) < 2, 'maxradius and maxradiuskm cannot be used together'
            parts = (self.latitude is not None, self.longitude is not None, bool(radii))
            assert all(parts) or not any(parts), \
                'a circle needs latitude, longitude and maxradiuskm or maxradius'
            if all(parts):
                assert -90 <= self.latitude <= 90, 'latitude must be from -90 to 90'
                assert -180 <= self.longitude <= 180, 'longitude must be from -180 to 180'
                if self.maxradiuskm is not None:
                    assert 0 < self.maxradiuskm <= RADIUS_KM_MAX, \
                        f'maxradiuskm must be more than 0 and at most {RADIUS_KM_MAX}'
                if self.maxradius is not None:
                    assert 0 < self.maxradius <= 180, 'maxradius must be more than 0 and at most 180'

        except AssertionError as e:
            raise InvalidParamError(str(e)) from e
        else:
            return True

    def sent(self) -> dict:
        """The parameters a request with these params sends; requests leaves
        out the None ones. Sent with any longitude range, USGS keeps only a
        circle's own side of the date line (Fiji, -18, 178, 1,000 km: 119 quakes
        alone, 39 with longitudes -180 to 180), so a longitude range that spans the
        whole world, which leaves nothing out, stays home when there is a circle.
        The latitude range cuts no circle and is sent."""
        sent = dict(self.__dict__)
        if self.latitude is not None and (self.minlongitude, self.maxlongitude) == (-180, 180):
            del sent['minlongitude'], sent['maxlongitude']
        return sent




def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value, name: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise InvalidParamError(f'{name} must be a number') from None


def _whole(value, name: str) -> int:
    """`value` as an int: 3.0 is 3, and 2.5 is refused rather than rounded.
    USGS refuses minfelt=10.0, so the int is what is sent."""
    number = _number(value, name)
    if not number.is_integer():
        raise InvalidParamError(f'{name} must be a whole number')
    return int(number)


def composer_filters(near=(None, None, None), alert=None, felt=None, cdi=None,
                     eventtype=None, reviewstatus=None, catalog=None, producttype=None,
                     orderby=None, limit=None) -> dict:
    """The RequestParams keywords the query panels' optional controls ask for.

    Each control is off, and sends nothing, while it is blank (None, '' or
    spaces); felt reports are off at 0 too, and the intensity range at the
    whole of CDI_RANGE, since even the whole range keeps only quakes with a DYFI
    intensity. `near` is (latitude, longitude, radius in km): all three or none,
    a half-filled circle is refused rather than dropped, which would search the
    whole world. Numbers may arrive as text, as an input hands them over.
    """
    sent = {}
    blanks = [_blank(part) for part in near]
    if not all(blanks):
        if any(blanks):
            raise InvalidParamError('Near a point needs a latitude, a longitude and a radius')
        latitude, longitude, radius = near
        sent.update(latitude=_number(latitude, 'latitude'), longitude=_number(longitude, 'longitude'),
                    maxradiuskm=_number(radius, 'the radius'))
    if not _blank(felt) and _whole(felt, 'felt reports') != 0:
        sent['minfelt'] = _whole(felt, 'felt reports')
    if cdi is not None:
        low, high = (_number(end, 'intensity') for end in cdi)
        if (low, high) != CDI_RANGE:
            sent.update(mincdi=low, maxcdi=high)
    for name, value in (('minalertlevel', alert), ('eventtype', eventtype),
                        ('reviewstatus', reviewstatus), ('catalog', catalog),
                        ('producttype', producttype), ('orderby', orderby)):
        if not _blank(value):
            sent[name] = value
    if not _blank(limit):
        sent['limit'] = _whole(limit, 'limit')
    return sent


def describe_count(n: int, params: 'RequestParams') -> str:
    """What Preview Count says of `n` matching events, and of what a fetch with
    `params` then takes."""
    matched = '1 event matches' if n == 1 else f'{n:,} events match'
    if params.limit is not None and n > params.limit:
        # 'Largest first' -> 'largest'
        order = ORDERS[params.orderby].split()[0].lower()
        return f'{matched} - Fetch takes the {params.limit:,} {order}'
    if params.limit is None and n > LIMIT_CAP:
        return f'{matched} - over the {LIMIT_CAP:,} limit, narrow your filters or set a limit'
    return matched


# Being polite to USGS: the answer to a request is kept for ten minutes, and the
# same request inside that time is served from memory. The dashboard loads its
# default query whenever a page opens, so without this every reload and every
# visitor would ask USGS for the same month again. Ten minutes because the
# catalogue gains quakes by the minute and the table should not sit an hour old;
# eight answers because a full query runs to megabytes.
CACHE_SECONDS = 600
CACHE_ENTRIES = 8
_answers: 'OrderedDict[tuple, tuple[float, str]]' = OrderedDict()
_answers_lock = threading.Lock()


def clear_cache() -> None:
    """Forget every remembered answer."""
    with _answers_lock:
        _answers.clear()


def fetch(url: str, params: dict) -> str:
    """The body USGS returns for `url` with `params`, asked for at most once
    every CACHE_SECONDS. A response that is not a 200 raises and is not kept.
    """
    key = (url, tuple(sorted((k, str(v)) for k, v in params.items())))
    now = monotonic()
    with _answers_lock:
        kept = _answers.get(key)
        if kept is not None and now - kept[0] < CACHE_SECONDS:
            _answers.move_to_end(key)
            return kept[1]
    response = requests.get(url, params)
    if response.status_code != 200:
        raise Exception(f'HTTP Request Error: {response.status_code}')
    with _answers_lock:
        _answers[key] = (now, response.text)
        _answers.move_to_end(key)
        while len(_answers) > CACHE_ENTRIES:
            _answers.popitem(last=False)
    return response.text


class DataLoader:
    url: str = 'https://earthquake.usgs.gov/fdsnws/event/1/'
    count_url: str = url + 'count'
    query_url: str = url + 'query'
    def __init__(self, params: RequestParams) -> None:
        assert params.validate()
        self.params = params

    def count(self)->int:
        #performs a get request using count_url and params
        #returns the number of records that would be returned in a query
        try:
            #The count endpoint honours 'limit': sent one, it counts no further.
            #Preview Count needs every match ("52,013 events match - Fetch takes
            #the 500 largest"), so the count leaves the limit out.
            count_params = {k: v for k, v in self.params.sent().items() if k != 'limit'}
            text = fetch(self.count_url, count_params)
        except Exception as e:
            raise Exception(str(e)) from e
        else:
            self.body = json.loads(text)
            return self.body['count']
    
    def query(self)->gpd.GeoDataFrame:
        #With no limit every match is asked for, so more than LIMIT_CAP is
        #refused here, saying how many match, rather than cut short at the
        #first LIMIT_CAP in `orderby`'s order. With a limit the API takes the first that many in
        #`orderby`'s order however many match, so there is nothing to count.
        if self.params.limit is None:
            count = self.count()
            if count > LIMIT_CAP:
                raise InvalidParamError(describe_count(count, self.params))
        params = dict(self.params.sent(), limit=self.params.limit or LIMIT_CAP)
        try:
            text = fetch(self.query_url, params)
        except Exception as e:
            raise Exception(str(e)) from e
        self.gdf = gpd.read_file(StringIO(text))
        return self.gdf
    
    def preprocess(self):
        # No match comes back as an empty collection, a frame of geometry alone:
        # the table's columns, empty, as they would be typed.
        if self.gdf.empty:
            return pd.DataFrame({col: pd.Series(dtype=dtype) for col, dtype in COL_TYPES.items()})
        self.gdf['lon'] = self.gdf.geometry.x
        self.gdf['lat'] = self.gdf.geometry.y
        self.gdf['depth'] = self.gdf.geometry.z
        self.gdf.rename({'magnitude': 'mag', 'significance': 'sig'}, inplace=True)
        self.gdf['sig'] = self.gdf['sig'].astype(int)
        self.gdf['time'] = pd.to_datetime(self.gdf['time'], unit = 'ms', utc = True)
        self.gdf['tsunami'] = self.gdf['tsunami'].astype(bool)
        return add_significance_parts(self.gdf)[list(COL_TYPES)]

