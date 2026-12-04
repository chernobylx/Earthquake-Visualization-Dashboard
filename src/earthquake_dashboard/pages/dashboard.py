import json
import re
from datetime import datetime, timedelta, timezone

import dash
import dash_vega_components as dvc
import pandas as pd
from dash import (
    ClientsideFunction,
    Input,
    Output,
    State,
    callback,
    clientside_callback,
    dash_table,
    dcc,
    html,
    no_update,
)
from dash.exceptions import PreventUpdate
from plotly.utils import PlotlyJSONEncoder

from earthquake_dashboard.data_loader import (
    ALERT_LEVELS,
    CATALOGS,
    CDI_RANGE,
    DEFAULT_WINDOW_DAYS,
    DT_FORMAT,
    EVENT_TYPES,
    HIDDEN_COLUMNS,
    LIMIT_CAP,
    ORDERS,
    PRODUCT_TYPES,
    REVIEW_STATUSES,
    DataLoader,
    InvalidParamError,
    RequestParams,
    composer_filters,
    describe_count,
    utc_today,
)
from earthquake_dashboard.export import export_download
from earthquake_dashboard.spec import OBSERVED_SIGNALS, refresh

# What Matching Events says before anything is counted, and how it starts a
# query that cannot be made.
NO_COUNT = 'Press Preview Count'
REFUSED = "Can't query: "

dash.register_page(__name__)

# The redesign's palette, for the handful of places Dash insists on inline
# styles. Keep in step with the tokens at the top of assets/styles.css.
PANEL = '#1a1622'
FIELD = '#211b2b'
FIELD_EDGE = '#322a42'
RULE = '#241e30'
RULE_SOFT = '#201a2b'
INK_2 = '#d8cfe8'
INK_4 = '#938aa6'
MONO = "'JetBrains Mono', ui-monospace, monospace"

# The layout is assembled in one pass per page load (see the bottom of this file)
# rather than through a cascade of callbacks. The visualizer starts empty until
# the table has rows to chart.
def build_page():
    return [
        html.Div(build_loader(), id='loader', className='dashboard'),
        html.Div(build_visualizer(), id='visualizer', className='dashboard is-empty'),
    ]

def build_loader():
    return [
        # The catalog's status, laid over the right of the Query banner by
        # styles.css. The card's first child, not a tile: the panel fits its
        # tiles to the card's width, and this is no tile. mirror_status()
        # fills in the window and the count.
        html.Div(html.Div([
            html.Span([html.Span(className='live-dot'), 'catalog live'], className='status-live'),
            html.Span(id='header_range', className='status-range'),
            html.Span(id='header_count', className='status-count'),
        ], className='status'), className='query-status'),
        html.Div(build_loader_control_panel(), id='loader_control_panel', className='control-panel',
                 **{'data-section': 'Query'}),
        html.Div(build_loader_output(), id='loader_output', className='dashboard-output',
                 **{'data-section': 'Loaded records'}),
    ]

def build_loader_output():
    loader_output = []
    loader_output.append(dash_table.DataTable(
            id = 'data_table',
            page_size=50,
            filter_action = 'native',
            sort_action = 'native',
            # These land as inline styles on the table's own elements, so they
            # beat assets/styles.css and have to carry the palette themselves.
            # Zebra striping is gone on purpose: the redesign separates rows with
            # a single hairline and leans on the hover state instead.
            style_table={
                'height': '38vh',
                'overflowY': 'auto',
            },
            style_data={
                'whiteSpace': 'normal',
                'height': 'auto',
                'backgroundColor': PANEL,
                'color': INK_2,
                'border': 'none',
                'borderBottom': f'1px solid {RULE_SOFT}',
            },
            style_cell={
                'textAlign': 'left',
                'wordBreak': 'break-word',
                'fontFamily': MONO,
                'fontSize': '12px',
                'padding': '9px 16px',
            },
            style_as_list_view=True,
            style_header={
                'backgroundColor': PANEL,
                'color': INK_4,
                'fontSize': '10px',
                'letterSpacing': '0.12em',
                'textTransform': 'uppercase',
                'fontWeight': '400',
                'border': 'none',
                'borderBottom': f'1px solid {RULE}',
            },
            style_data_conditional=[
                {'if': {'state': 'active'},
                 'backgroundColor': '#1f1929',
                 'border': f'1px solid {FIELD_EDGE}'},
            ],
            style_filter={
                'backgroundColor': FIELD,
                'color': INK_2,
                'border': 'none',
                'borderBottom': f'1px solid {RULE}',
            },
        )
    )
    return loader_output


def build_loader_control_panel():
    # .control-panel fits as many 190 px tiles to a row as the width takes
    # (auto-fit), so a tile goes where it falls in this order; the buttons and
    # the count stay last.
    return [
        html.Div(build_date_range(), id='date_range', className='widget date-widget'),
        html.Div(build_mag_range(), id='mag_range', className='widget slider-widget'),
        html.Div(build_sig_range(), id='sig_range', className='widget slider-widget'),
        html.Div(build_depth_range(), id='depth_range', className='widget slider-widget'),
        html.Div(build_latitude_range(), id='latitude_range', className='widget slider-widget'),
        html.Div(build_longitude_range(), id='longitude_range', className='widget slider-widget'),
        html.Div(build_near_point(), id='near_point', className='widget'),
        html.Div(build_felt_alerts(), id='felt_alerts', className='widget'),
        html.Div(build_event_kind(), id='event_kind', className='widget'),
        html.Div(build_results(), id='results', className='widget'),
        html.Div(build_loader_buttons(), id='loader_button_widget', className='widget button-widget'),
        html.Div(count_says(NO_COUNT), id='count_output', className='widget output-widget'),
    ]

def build_date_range():
    # h4 is the panel title, h5 a widget heading. The panel's first tile
    # carries its title, which as a child of its own would take a tile's place
    # in the panel's grid.
    widget = []
    widget.append(html.H4('Query USGS'))
    widget.append(html.H5('Date Range (UTC)'))
    # Read at render, in UTC. date.today() is the host's local day, and this
    # widget is labelled UTC; more to the point, the layout used to be built once
    # at import, so whichever day the server started on was the day the picker
    # showed until it was restarted -- on the hosted app, the deploy date.
    today = utc_today()
    widget.append(dcc.DatePickerRange(
        start_date=today - timedelta(days=DEFAULT_WINDOW_DAYS),
        # Tomorrow, not today: both dates read as 00:00 UTC, so an end date of
        # today would stop before today's events.
        end_date=today + timedelta(days=1),
        start_date_placeholder_text='From',
        end_date_placeholder_text='Up To',
        stay_open_on_select=False,
        id='date_range_picker',
        className='date_range_picker')
    )
    widget.append(html.Div(
        'Both dates read as 00:00 UTC, so the end date itself is not included.',
        className='widget-help'))
    return widget

def build_mag_range():
    widget = []
    widget.append(html.H5('Magnitude',
        title="Filters the event's preferred magnitude, usually moment magnitude; with a "
              "network picked, that network's own."))
    widget.append(
        dcc.RangeSlider(
            min=0,
            max=10,
            step=.1,
            value=[2.0,9.1],
            marks=None,
            tooltip={'placement': 'bottom', 'always_visible': True, 'template': 'M {value}'},
            id='mag_range_slider',
            className='slider'
        )
    )
    return widget

def build_sig_range():
    widget = []
    widget.append(html.H5('Significance',
        title='USGS impact score combining magnitude, shaking and felt reports.'))
    widget.append(
        dcc.RangeSlider(
            min=0,
            max=3000,
            step=50,
            value=[0, 3000],
            marks=None,
            tooltip={'placement': 'bottom', 'always_visible': True, 'template': 'sig {value}'},
            id='sig_range_slider',
            className='slider'
        )
    )
    return widget

def build_depth_range():
    widget = []
    widget.append(html.H5('Depth',
        title='Kilometres below sea level; negative values sit above it.'))
    widget.append(
        dcc.RangeSlider(
            min=-100,
            max=1000,
            step=25,
            value=[-100, 1000],
            marks=None,
            tooltip={'placement': 'bottom', 'always_visible': True, 'template': '{value} km'},
            id='depth_range_slider',
            className='slider'
        )
    )
    return widget

def build_latitude_range():
    widget = []
    widget.append(html.H5('Latitude',
        title='South and north edges of the search box; pair it with Longitude.'))
    widget.append(
        dcc.RangeSlider(
            min=-90,
            max=90,
            step=1,
            value=[-90,90],
            marks=None,
            tooltip={'placement': 'bottom', 'always_visible': True, 'template': '{value}°'},
            id='latitude_range_slider',
            className='slider'
        )
    )
    return widget

def build_longitude_range():
    widget = []
    widget.append(html.H5('Longitude',
        title='West and east edges of the box; it cannot cross the date line.'))
    widget.append(
        dcc.RangeSlider(
            min=-180,
            max=180,
            step=1,
            value=[-180,180],
            marks=None,
            tooltip={'placement': 'bottom', 'always_visible': True, 'template': '{value}°'},
            id='longitude_range_slider',
            className='slider'
        )
    )
    return widget




# The filters added on 2026-11-29 (docs/superpowers/specs/2026-11-29-query-
# composer-filters-design.md). Each is off, and sends nothing, until it is set: a
# blank field, a dropdown on Any (cleared to None), the whole intensity range.
# A tile is a heading over a .field-grid of small labels and their fields.

def field(label, control, title=None):
    return [html.Label(label, htmlFor=control.id, title=title), control]


def number_input(id_, placeholder):
    # No min, max or step: a browser blanks a value that misses one, and Dash
    # then sends None, so a filter would be dropped while the field still shows
    # it. Out of range or a fraction, the value reaches composer_filters() and
    # RequestParams.validate(), whose reason Matching Events then shows. What
    # the browser cannot read as a number at all still arrives blank, so
    # styles.css marks such a field.
    return dcc.Input(id=id_, type='number', step='any', value=None, placeholder=placeholder,
                     className='text_input', debounce=True)


def choice(id_, options, value=None, clearable=True, searchable=False):
    return dcc.Dropdown(id=id_, options=options, value=value, placeholder='Any',
                        clearable=clearable, searchable=searchable)


def build_near_point():
    return [
        html.H5('Near a point',
            title='Quakes within a radius of a point. With the latitude and longitude box, '
                  'a quake must be in both. The circle reaches across the date line while '
                  'the longitude slider spans the whole world.'),
        html.Div([*field('Lat', number_input('near_latitude', '-90 to 90')),
                  *field('Lon', number_input('near_longitude', '-180 to 180')),
                  *field('Km', number_input('near_radius', 'radius'))],
                 className='field-grid'),
        html.Div('Blank searches the box alone.', className='widget-help'),
    ]


def build_felt_alerts():
    alert_options = [{'label': 'Red' if level == 'red' else f'{level.title()} or above',
                      'value': level} for level in ALERT_LEVELS]
    return [
        html.H5('Felt and alerts',
            title='A PAGER alert level, a number of Did You Feel It? reports, and the '
                  'strongest shaking those reports describe (CDI). Each keeps only quakes '
                  'USGS has rated that way. The table shows a blank alert as green and a '
                  'blank intensity as 0, so "Green or above" leaves out quakes it shows '
                  'as green.'),
        html.Div([*field('Alert', choice('alert_dropdown', alert_options)),
                  *field('Felt by', number_input('felt_input', 'min reports'))],
                 className='field-grid'),
        html.Label('Felt intensity', htmlFor='cdi_range_slider', className='field-label'),
        dcc.RangeSlider(
            min=CDI_RANGE[0], max=CDI_RANGE[1], step=0.5, value=list(CDI_RANGE), marks=None,
            tooltip={'placement': 'bottom', 'always_visible': True, 'template': 'CDI {value}'},
            id='cdi_range_slider', className='slider'),
        html.Div('Each keeps only quakes USGS has rated.', className='widget-help'),
    ]


def build_event_kind():
    return [
        html.H5('Event',
            title='What kind of event, whether a seismologist has reviewed it, which '
                  "network's own solution to show, and what USGS has published for it."),
        html.Div([
            *field('Type', choice('eventtype_dropdown', list(EVENT_TYPES))),
            *field('Review', choice('review_dropdown',
                [{'label': status.title(), 'value': status} for status in REVIEW_STATUSES])),
            *field('Network', choice('catalog_dropdown',
                [{'label': f'{name} ({code})', 'value': code} for code, name in CATALOGS.items()],
                searchable=True),
                title="That network's own solution for each quake: its magnitude, time, depth "
                      'and coordinates, which can differ from those shown under Any, and can '
                      'let in quakes Any leaves out.'),
            *field('Product', choice('product_dropdown',
                [{'label': name, 'value': code} for code, name in PRODUCT_TYPES.items()])),
        ], className='field-grid'),
    ]


def build_results():
    return [
        html.H5('Results',
            title='Which events a fetch takes, and the order the table first lists them in.'),
        html.Div([
            *field('Order', choice('order_dropdown',
                [{'label': label, 'value': order} for order, label in ORDERS.items()],
                value='time', clearable=False)),
            *field('Limit', number_input('limit_input', 'every match'),
                   title=f'Blank takes every match, and a fetch of more than {LIMIT_CAP:,} '
                         'is refused. A limit takes the first that many in this order.'),
        ], className='field-grid'),
        html.Div('A limit takes the first that many in this order, however many match.',
                 className='widget-help'),
    ]


def build_loader_buttons():
    widget = []
    # No heading here: .button-widget wraps these three buttons onto as many
    # lines as the tile's width needs.
    widget.append(html.Button('Preview Count', id='count_button', className='button', n_clicks=0,
        title='Asks USGS how many events match. Downloads nothing.'))
    widget.append(html.Button('Fetch Data', id='load_button', className='button', n_clicks=0,
        title=f'Downloads the matching events. With no limit, more than {LIMIT_CAP:,} '
              'are refused.'))
    widget.append(html.Button('Clear Table', id='clear_button', className='button', n_clicks=0,
        title='Empties the table and resets the count.'))

    return widget

def build_visualizer():
    # The chart is a hand-written Vega-Lite template (specs/linked_views.vl.json)
    # rendered by one persistent component. Its own params -- the camera, the
    # colours, what each view plots and how finely it bins -- are inputs that
    # vega-embed draws into the containers the template names and wires straight
    # to the view, so moving them redraws in the browser without a round trip.
    # Dash only ever sends new rows.
    #
    # Each group of controls sits by the view it changes: the points' over the
    # map and the heatmap's beside them, over the heatmap; the camera's under
    # the map, in a gap the chart leaves; each histogram's beside it; the
    # colours' in the bottom right corner. All but the first two are laid over
    # the chart, which is one SVG and cannot hold them. assets/chart_fit.js
    # reads where each view was drawn and styles.css lines the groups up with
    # them.
    return [
        html.Div(build_visualizer_control_panel(), id='visualizer_control_panel',
                 className='control-panel', **{'data-section': 'Linked views'}),
        html.Div([
            html.Div('No rows to chart. Fetch Data, or loosen the table filter.',
                     className='chart-empty'),
            # Above the chart, in the flow of the page: the points' controls over
            # the map and the heatmap's beside them, out to the chart's right
            # edge, where there is room for both to stand four deep.
            html.Div([
                html.Div(control_group('Points', 'point_controls', 'paired-controls'),
                         className='over-map'),
                html.Div(control_group('Heatmap', 'heat_controls', 'paired-controls'),
                         className='over-heat'),
            ], className='chart-top'),
            # The chart, and everything laid over it. This wrapper is what those
            # are positioned against.
            html.Div([
                dvc.Vega(
                    id='map',
                    # The Dash id never reaches the DOM -- dash-vega-components
                    # renders into a div with its own generated id -- so styles
                    # and figure scripts find the chart by this class instead.
                    className='linked-views',
                    # Reported back on every change, so a data refresh -- which
                    # makes dash-vega-components rebuild the view from scratch --
                    # can reopen it with every control where the user left it.
                    # PLOT_WIDTH rides along so the page can tell how wide the
                    # drawn chart was built.
                    signalsToObserve=list(OBSERVED_SIGNALS),
                    # Every slider tick otherwise reaches Dash 10 ms later, and
                    # each one makes the component JSON-compare its whole spec --
                    # megabytes at the 20,000-row cap. Only the value a slider
                    # stops at matters.
                    debounceWait=250,
                    opt={'renderer': 'svg', 'actions': False, 'bind': '#chart_controls'},
                ),
                html.Div(id='map_controls', className='map-controls'),
                # One row per histogram, beside it and as tall: its variable, its
                # bins, and the boxes that put its axis and its counts on log
                # scales.
                *[html.Div(id=f'hist{n}_controls', className=f'beside-hist beside-hist{n}')
                  for n in (1, 2, 3)],
                html.Div(control_group('Colours', 'colour_controls',
                                       'paired-controls swatch-controls'),
                         className='bottom-right'),
            ], className='chart-stage'),
        ], id='visualizer_output', className='dashboard-output visualization'),
        # A digest of the rows and width on screen, so a refresh that changes
        # neither sends nothing. Compared on the server so the spec never
        # travels back up.
        dcc.Store(id='chart_rows_digest'),
        # assets/chart_fit.js keeps these: when the window last changed size,
        # and the widths to draw the chart at so that it fills the well, as the
        # table above it does -- what the map and heatmap should add up to, and
        # how wide a histogram can be beside its controls.
        dcc.Store(id='chart_resize'),
        dcc.Store(id='chart_plot_width'),
    ]


def control_group(name, container_id, layout):
    """A group's name over the container vega-embed fills with its controls.

    The name is its own element because Vega empties a container before it
    fills it. A 'paired-controls' container fills column by column, so the
    second control of each pair in the template lands under the first: a bin
    slider under its selector, a minutes slider under its degrees. It is two
    rows deep, but for the points' and the heatmap's, which the stylesheet
    makes four: the points' a picker, its contrast, the box that turns the
    contrast off and its floor; the heatmap's an axis's picker, its bins and
    its log box, and the colour's picker, its statistic, its contrast and the
    box. 'swatch-controls', the colours, fills row by row instead, three narrow
    columns across: three swatches, the water's three sliders, the land's, and
    the scale across the last row.
    """
    return html.Div([
        html.Div(name, className='group-name'),
        html.Div(id=container_id, className=layout),
    ], className='control-block')


def build_visualizer_control_panel():
    return [
        html.Div([
            html.H5('How To Read'),
            html.Div('Drag across the map or any histogram to filter every panel. '
                     'Each group of controls sits by the view it changes.',
                     className='widget-help'),
            html.Div('Every control here redraws as you move it; new rows from the '
                     'table reset the brushes but keep every control.',
                     className='widget-help'),
        ], id='visualizer_help', className='widget'),
        # The chart as a page of its own; see the package's export.py. A
        # heading and a button, no taller than the help beside it, so in a
        # window 960 px or wider the chart sits no lower for it (narrower, the
        # help wraps; see styles.css); what it saves is the button's tooltip.
        html.Div([
            html.H5('Export'),
            html.Div(html.Button('Save as HTML', id='export_button', className='button', n_clicks=0,
                                 title="Saves the chart as one HTML file, earthquakes-<date>-<time>.html "
                                       "(UTC): the rows on show, the map's controls live, every other "
                                       'control as it is now. It opens with a double-click, online.'),
                     className='button-widget'),
            dcc.Download(id='chart_export'),
        ], id='visualizer_export', className='widget'),
        # Where vega-embed puts a bound param that names no container. None
        # does today; one added to the template without one shows up here.
        html.Div(id='chart_controls', className='chart-controls'),
    ]

def table_columns(df) -> list[dict]:
    """The DataTable columns for a loaded frame."""
    return [{'name': col, 'id': col} for col in df.columns
            if col not in HIDDEN_COLUMNS]


# What both query callbacks read: every control on the Query card, in the order
# query_params() takes them.
QUERY_STATES = [
    State('date_range_picker', 'start_date'),
    State('date_range_picker', 'end_date'),
    State('mag_range_slider', 'value'),
    State('sig_range_slider', 'value'),
    State('depth_range_slider', 'value'),
    State('latitude_range_slider', 'value'),
    State('longitude_range_slider', 'value'),
    State('near_latitude', 'value'),
    State('near_longitude', 'value'),
    State('near_radius', 'value'),
    State('alert_dropdown', 'value'),
    State('felt_input', 'value'),
    State('cdi_range_slider', 'value'),
    State('eventtype_dropdown', 'value'),
    State('review_dropdown', 'value'),
    State('catalog_dropdown', 'value'),
    State('product_dropdown', 'value'),
    State('order_dropdown', 'value'),
    State('limit_input', 'value'),
]


def query_params(start_date, end_date, magrange, sigrange, depthrange, latrange, lonrange,
                 near_latitude, near_longitude, near_radius, alert, felt, cdi,
                 eventtype, review, catalog, product, order, limit) -> RequestParams:
    """The request the Query card's controls make. Raises InvalidParamError,
    with the reason, for one USGS or this app would refuse."""
    if not start_date or not end_date:
        raise InvalidParamError('Pick a start and an end date')
    day = '%Y-%m-%d'
    params = RequestParams(
        starttime=datetime.strptime(start_date, day).strftime(DT_FORMAT),
        endtime=datetime.strptime(end_date, day).strftime(DT_FORMAT),
        minmagnitude=magrange[0], maxmagnitude=magrange[1],
        minsig=sigrange[0], maxsig=sigrange[1],
        mindepth=depthrange[0], maxdepth=depthrange[1],
        minlatitude=latrange[0], maxlatitude=latrange[1],
        minlongitude=lonrange[0], maxlongitude=lonrange[1],
        **composer_filters(near=(near_latitude, near_longitude, near_radius), alert=alert,
                           felt=felt, cdi=cdi, eventtype=eventtype, reviewstatus=review,
                           catalog=catalog, producttype=product, orderby=order, limit=limit))
    params.validate()
    return params


def count_says(text):
    """What Matching Events shows."""
    return [html.H5('Matching Events'), text]


def refusal(error: InvalidParamError):
    """What Matching Events shows for a query that cannot be made."""
    return count_says(f'{REFUSED}{error.message}')


def count_text(children) -> str:
    """The sentence Matching Events shows, from its children as a callback
    reads them: the heading, as a component or as its JSON, then the text."""
    if isinstance(children, str):
        return children
    texts = [c for c in children or [] if isinstance(c, str)]
    return texts[-1] if texts else ''


def fetched(loaded: int, loader, params: RequestParams) -> str:
    """What Matching Events says after a fetch of `params` loaded `loaded`
    rows, in Preview Count's words. The rows are every match, unless the
    fetch stopped at its limit; then the count says how many. USGS's answers
    are kept ten minutes, so a count below the rows is not believed; one that
    fails leaves the number to Preview Count."""
    if params.limit is None or loaded < params.limit:
        return describe_count(loaded, params)
    try:
        matched = loader.count()
    except Exception:
        return NO_COUNT
    return describe_count(max(matched, loaded), params)


@callback(
    Output('data_table', 'data', allow_duplicate=True),
    Output('data_table', 'columns'),
    Output('count_output', 'children', allow_duplicate=True),
    Input('load_button', 'n_clicks'),
    *QUERY_STATES,
    # Runs when the page opens as well as on Fetch Data, so the dashboard
    # arrives with its default query already loaded. The table's data is also
    # written by Clear Table, and Dash runs a callback with a shared output at
    # page load only under this name.
    prevent_initial_call='initial_duplicate',
)
def update_data_table(n_clicks, *controls):
    # No check on n_clicks: it is 0 on the call Dash makes as the page opens,
    # which is the proactive load. A query that cannot be made says why under
    # Matching Events, and the table keeps the rows it had. A pressed fetch
    # that works says there how many match its own query, so nothing an
    # earlier press left there, a refusal, an empty fetch's "0 events match"
    # or another query's count, stands beside its rows. The fetch as the page
    # opens leaves "Press Preview Count" where it is.
    try:
        params = query_params(*controls)
        dl = DataLoader(params)
        dl.query()
    except InvalidParamError as error:
        return no_update, no_update, refusal(error)
    df = dl.preprocess()
    said = count_says(fetched(len(df), dl, params)) if n_clicks else no_update
    return df.to_dict('records'), table_columns(df), said

@callback(
    Output('data_table', 'data', allow_duplicate=True),
    Output('count_output', 'children', allow_duplicate=True),
    Input('clear_button', 'n_clicks'),
    prevent_initial_call=True,
    allow_duplicate = True
)
def clear_output(n_clicks):
    if not n_clicks or n_clicks ==0:
        raise PreventUpdate
    else:
        return pd.DataFrame().to_dict('records'), count_says(NO_COUNT)

@callback(
    Output('count_output', 'children', allow_duplicate=True),
    Input('count_button', 'n_clicks'),
    *QUERY_STATES,
    prevent_initial_call=True,
)
def count_earthquakes(n_clicks, *controls):
    if not n_clicks:
        raise PreventUpdate
    try:
        params = query_params(*controls)
        matched = DataLoader(params).count()
    except InvalidParamError as error:
        return refusal(error)
    return count_says(describe_count(matched, params))


# A press of Preview Count or Fetch Data empties Matching Events in the browser
# at once, so nothing an earlier query left there stands while USGS answers this
# one; the button's own callback above then says what USGS answered. The fetch
# Dash makes as the page opens is no press, and leaves the prompt.
clientside_callback(
    f'function () {{ return {json.dumps(count_says(""), cls=PlotlyJSONEncoder)}; }}',
    Output('count_output', 'children', allow_duplicate=True),
    Input('count_button', 'n_clicks'),
    Input('load_button', 'n_clicks'),
    prevent_initial_call=True,
)


@callback(
    Output('header_range', 'children'),
    Output('header_count', 'children'),
    Input('count_output', 'children'),
    Input('data_table', 'data'),
    State('date_range_picker', 'start_date'),
    State('date_range_picker', 'end_date'),
)
def mirror_status(count_children, rows, start_date, end_date):
    """Echo the query's date span and event count into the Query card's banner.

    Rows actually downloaded beat a preview count, so a fetch without a preview
    still reads as loaded rather than "no query yet". Driven off the two outputs
    rather than the buttons so the banner follows whatever the page already
    decided to show, including its initial prompt. Only a count the sentence
    starts with is read: the rest of a sentence holds numbers of its own ("Fetch
    takes the 5 newest", "limit must be from 1 to 20000").
    """
    span = '—'
    if start_date and end_date:
        span = f'{str(start_date)[:10]} → {str(end_date)[:10]}'

    if rows:
        return span, [html.Span(f'{len(rows):,}', className='count-n'), ' loaded']

    count = re.match(r'\d[\d,]*', count_text(count_children))
    if count is None:
        return span, 'no query yet'
    return span, [html.Span(count.group(), className='count-n'), ' matching']


clientside_callback(
    ClientsideFunction('chart', 'watch'),
    Output('chart_resize', 'data'),
    Input('visualizer_output', 'id'),
)

# Not a chart control reaching the server. The chart's signals are how the page
# learns a chart has been drawn, so this runs after every control move too --
# and answers only for a window resize or a spec it has not measured yet, which
# the digest tells apart. A control must never lead to a new spec.
clientside_callback(
    ClientsideFunction('chart', 'fit'),
    Output('chart_plot_width', 'data'),
    Input('chart_resize', 'data'),
    Input('map', 'signalData'),
    State('chart_plot_width', 'data'),
    State('chart_rows_digest', 'data'),
)


@callback(
    Output('map', 'spec'),
    Output('visualizer', 'className'),
    Output('chart_rows_digest', 'data'),
    Input('data_table', 'derived_virtual_data'),
    Input('chart_plot_width', 'data'),
    State('map', 'signalData'),
    State('chart_rows_digest', 'data'),
)
def update_visualizer(data, plot_width, controls, last_digest):
    """Send the table's current rows to the chart, if they or its width changed.

    derived_virtual_data is the table after its filter row and sort, so this
    fires on Fetch Data, Clear Table, and every filter or sort. Any new spec
    makes dash-vega-components rebuild the view and drop the brushes, so a sort
    -- same rows, new order -- must send nothing; see spec.refresh.
    """
    r = refresh(data, controls, last_digest, plot_width)
    if r.empty:
        # dash-vega-components ignores an empty spec rather than clearing the
        # old view, so an emptied table hides the chart instead.
        return dash.no_update, 'dashboard is-empty', None
    if r.spec is None:
        return dash.no_update, 'dashboard', dash.no_update
    return r.spec, 'dashboard', r.digest


@callback(
    Output('chart_export', 'data'),
    Input('export_button', 'n_clicks'),
    State('data_table', 'derived_virtual_data'),
    State('map', 'signalData'),
    State('chart_plot_width', 'data'),
    prevent_initial_call=True,
)
def export_chart(n_clicks, data, controls, plot_width, now=None):
    """Save the chart as the table, the controls and the page's width have it.

    The same three things the chart on screen is drawn from, so the saved page
    shows what the dashboard does; see export.export_download. With no rows on
    show there is nothing to save.
    """
    saved = export_download(n_clicks, data, controls, plot_width, now or datetime.now(timezone.utc))
    return dash.no_update if saved is None else saved


# A function, not a component. Dash Pages accepts either and calls this one on
# every page load, which is the whole point: as a module-level object it was
# evaluated once when the process started, and the date picker then showed that
# day's window for as long as the server lived. The browser still receives the
# whole control panel in the first response -- the builders all run here, not
# through a chain of callback round trips.
#
# id='layout' is load-bearing, not a leftover from the old callback chain:
# styles.css keys the page's outer header/loader/viz grid off it, along with
# the monospace font and the light text color every widget inherits.
#
# Dash passes the URL's query string as keyword arguments; this page reads none.
def layout(**_query_params):
    return html.Div(build_page(), id='layout')
