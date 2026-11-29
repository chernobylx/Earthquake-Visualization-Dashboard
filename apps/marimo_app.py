# /// script
# # Upper bound is load-bearing: uv takes the newest interpreter the range
# # allows, and on 3.14 altair 5.5 fails at import — its generated _config.py
# # builds a TypedDict with closed=True, which 3.14's typing rejects.
# requires-python = ">=3.11,<3.14"
# dependencies = [
#     "marimo",
#     "earthquake-dashboard",
# ]
#
# # molab mirrors this one file, not the repository around it, so the package
# # has to come from somewhere absolute — an earlier attempt used a "../" path
# # source and could not resolve it there (#31, reverted in #35). Installing
# # from git keeps molab on whatever main holds, with no release step. pixi
# # ignores this block; local work still uses the editable install in the alt
# # environment.
# [tool.uv.sources]
# earthquake-dashboard = { git = "https://github.com/chernobylx/Earthquake-Visualization-Dashboard", branch = "main" }
#
# # Dark, to match the Dash app. This has to live in the script block rather
# # than in pyproject.toml for the same reason the dependencies do: molab only
# # ever sees this one file. marimo.App() takes no theme argument and silently
# # ignores one, and .marimo.toml is per-machine.
# [tool.marimo.display]
# theme = "dark"
# ///
"""Earthquake dashboard as a marimo notebook.

Same two layers as the Dash app — earthquake_dashboard.DataLoader for the USGS
query and DataVisualizer for the linked chart — with marimo's reactive cells and
mo.ui widgets in place of Dash callbacks.

    pixi run -e alt marimo-app     # read-only app
    pixi run -e alt marimo-edit    # editable notebook

The script metadata above is what lets the notebook run away from this checkout:
`marimo edit --sandbox`, `uv run --script`, and molab all build an environment
from it.
"""

import marimo

__generated_with = "0.24.0"
app = marimo.App(
    width="full",
    app_title="Earthquake Dashboard",
    # Embedded rather than referenced: molab mirrors only this file, so a path
    # here resolves to nothing there — marimo logs "Layout file ... does not
    # exist", falls back to the vertical view, and the grid view comes up empty
    # because no cell has a position. marimo decodes a data: URI instead
    # (_runtime/layout/layout.py:63). apps/layouts/marimo_app.grid.json stays the
    # editable source; re-run `pixi run layout` after rearranging cells.
    layout_file="data:application/json;base64,eyJ0eXBlIjoiZ3JpZCIsImRhdGEiOnsiY29sdW1ucyI6MzAsInJvd0hlaWdodCI6MjAsIm1heFdpZHRoIjo1MDAwLCJib3JkZXJlZCI6ZmFsc2UsImNlbGxzIjpbeyJwb3NpdGlvbiI6bnVsbH0seyJwb3NpdGlvbiI6WzAsMCwxNCw4XSwic2lkZSI6ImxlZnQifSx7InBvc2l0aW9uIjpudWxsfSx7InBvc2l0aW9uIjpbMCw4LDgsNTVdfSx7InBvc2l0aW9uIjpudWxsfSx7InBvc2l0aW9uIjpbMCw2Myw4LDVdfSx7InBvc2l0aW9uIjpbMCw2OCw4LDVdfSx7InBvc2l0aW9uIjpbOCw4LDIyLDI0XX0seyJwb3NpdGlvbiI6WzAsNzMsMzAsMTJdfSx7InBvc2l0aW9uIjpbMCw4NSwzMCwxMF19LHsicG9zaXRpb24iOm51bGx9LHsicG9zaXRpb24iOm51bGx9LHsicG9zaXRpb24iOlszLDk1LDI1LDQ0XSwic2Nyb2xsYWJsZSI6dHJ1ZX1dfX0=",

)


@app.cell
def _():
    import hashlib
    from datetime import timedelta

    import altair as alt
    import marimo as mo
    import pandas as pd

    from earthquake_dashboard.data_loader import (
        ALERT_LEVELS,
        CATALOGS,
        COL_TYPES,
        DEFAULT_WINDOW_DAYS,
        DT_FORMAT,
        EVENT_TYPES,
        HIDDEN_COLUMNS,
        ORDERS,
        PRODUCT_TYPES,
        REVIEW_STATUSES,
        DataLoader,
        InvalidParamError,
        RequestParams,
        composer_filters,
        describe_count,
        utc_today,
        vega_parse,
    )
    from earthquake_dashboard.visualizer import DataVisualizer

    # Serve the chart's data as a file instead of inlining it in the spec.
    # visualizer.py calls alt.data_transformers.disable_max_rows() at import,
    # which leaves altair's *default* transformer active, so the whole frame
    # is embedded in the spec and marimo ships the cell output as one ~1.1 MiB
    # websocket message — the only message in the app within two orders of
    # magnitude of that, and over the 1 MiB per-message ceiling common to edge
    # proxies. Measured on a 30-day query: 1,153,816 bytes inline against
    # 15,048 with this enabled, for a pixel-identical chart.
    #
    # It has to be enabled globally, not around create_chart: the frame is
    # serialised later, when marimo formats the cell output, so a `with` block
    # here changes nothing. It stays in the notebook rather than in
    # visualizer.py because Dash and Panel import that too, and marimo only
    # registers this transformer inside its own runtime — hence the guard,
    # which keeps `uv run --script` working, where it is absent.
    if "marimo_csv" in alt.data_transformers.names():
        alt.data_transformers.enable("marimo_csv")

        # A CSV carries no types, and Vega infers none without format.parse.
        # Vega-Lite supplies one only for fields it encodes itself, so the
        # heatmap's stream -- which converts time with its own toDate()
        # calculate -- got none: every column arrived as text, brushing the
        # time histogram compared an ISO string against epoch milliseconds and
        # emptied the heatmap, and max(mag) was a lexicographic max over
        # strings. Declaring the frame's own types fixes both, in every stream.
        _marimo_csv = alt.data_transformers.get()

        # marimo mints a fresh virtual file every time the transformer runs, and
        # create_chart builds one alt.Chart per view, so the eight views of one
        # figure got eight different URLs -- and therefore eight separate Vega
        # source nodes. Vega numbers rows with a single global counter across
        # those nodes, so each one holds a disjoint range of _vgsid_ ids (the
        # map's quakes ran 179-3528 while the heatmap's stream had none at all).
        # The map brush is compiled to vlSelectionIdTest -- Vega-Lite cannot
        # project an interval over a projection onto lon/lat values, in any
        # spelling -- so it matched nothing outside the map and dragging on the
        # globe emptied the heatmap. Handing back one URL per distinct frame
        # puts every view on one identified source, which is what makes the
        # cross-filter work. Dash never hit this: it inlines the frame, and
        # altair already dedupes identical inline data into one dataset.
        _url_cache: dict[str, dict] = {}

        def _frame_key(data) -> str:
            rows = pd.util.hash_pandas_object(data, index=True).values.tobytes()
            return hashlib.sha1(rows + repr(list(data.columns)).encode()).hexdigest()

        def _marimo_csv_typed(data, **kwargs):
            try:
                key = _frame_key(data)
            except Exception:  # not a pandas frame; fall back to per-call
                key = None
            if key is None or key not in _url_cache:
                spec = _marimo_csv(data, **kwargs)
                # A CSV carries no types, and Vega infers none without
                # format.parse. Vega-Lite supplies one only for fields it
                # encodes itself, so the heatmap's stream -- which converts time
                # with its own toDate() calculate -- got none: every column
                # arrived as text, brushing the time histogram compared an ISO
                # string against epoch milliseconds and emptied the heatmap, and
                # max(mag) was a lexicographic max over strings.
                spec.setdefault("format", {})["parse"] = vega_parse()
                if key is None:
                    return spec
                # Only the newest frame is worth keeping; the rest are stale
                # filter states nothing will ask for again.
                _url_cache.clear()
                _url_cache[key] = spec
            return _url_cache[key]

        # register() takes the value as an argument; it is not a decorator.
        alt.data_transformers.register("marimo_csv_typed", _marimo_csv_typed)
        alt.data_transformers.enable("marimo_csv_typed")

    # The loaded frame lives in state rather than being a cell's return value.
    # mo.stop aborts the cell it is called in, so a guarded cell that returned
    # `df` un-defined it on every unrelated rerun: moving a query slider re-ran
    # the fetch cell, the button had already reset to False, and the table and
    # chart vanished with it (issue #17). State survives a stopped cell.
    get_df, set_df = mo.state(None)

    # The rendered chart lives in state for the same reason: the chart cell is
    # gated on a Render chart button, and a gated cell that returned the chart
    # would blank it on every control change (issue #18).
    get_chart, set_chart = mo.state(None)

    # Encoding options come from the column contract, not from the loaded
    # frame. Deriving them from `df` made every control cell depend on the
    # data, so fetching rebuilt all fourteen widgets at their defaults and
    # discarded the user's settings (issue #15). Fixed because
    # DataLoader.preprocess always returns exactly these columns.
    NUMERIC_COLS = [
        c for c, t in COL_TYPES.items() if t.startswith(("float", "int", "datetime"))
    ]

    # DataVisualizer asserts every one of these; mo.ui.dataframe transforms can
    # drop columns, so the chart cell checks before handing the frame over.
    REQUIRED_COLS = list(COL_TYPES)

    return (
        ALERT_LEVELS,
        CATALOGS,
        DEFAULT_WINDOW_DAYS,
        DT_FORMAT,
        DataLoader,
        DataVisualizer,
        EVENT_TYPES,
        HIDDEN_COLUMNS,
        InvalidParamError,
        NUMERIC_COLS,
        ORDERS,
        PRODUCT_TYPES,
        REVIEW_STATUSES,
        RequestParams,
        REQUIRED_COLS,
        composer_filters,
        describe_count,
        get_chart,
        get_df,
        mo,
        set_chart,
        set_df,
        timedelta,
        utc_today,
    )


@app.cell
def _(mo):
    mo.md("""
    # Earthquake Visualization Dashboard

    Live data from the [USGS Earthquake Catalog](https://earthquake.usgs.gov/fdsnws/event/1/).
    Set a query below, **Preview count** to see how many events match, then **Fetch data**.
    """)
    return


@app.cell
def _(
    ALERT_LEVELS,
    CATALOGS,
    DEFAULT_WINDOW_DAYS,
    EVENT_TYPES,
    ORDERS,
    PRODUCT_TYPES,
    REVIEW_STATUSES,
    mo,
    timedelta,
    utc_today,
):
    # --- query controls -------------------------------------------------
    # Nothing here hits the network. Cells that do are gated on the buttons
    # below, so dragging a slider never fires a request.
    #
    # utc_today(), not date.today(): both labels say UTC, and on a host behind
    # UTC the local day disagrees for part of every day.
    _today = utc_today()
    start_date = mo.ui.date(
        value=_today - timedelta(days=DEFAULT_WINDOW_DAYS), label="From (UTC)"
    )
    # Tomorrow, not today: USGS reads both dates as 00:00 UTC and so excludes the
    # end date itself, which means ending at today drops today's events.
    end_date = mo.ui.date(value=_today + timedelta(days=1), label="Up to (UTC)")

    magnitude = mo.ui.range_slider(
        start=0, stop=10, step=0.1, value=[2.0, 9.1], label="Magnitude", show_value=True
    )
    significance = mo.ui.range_slider(
        start=0, stop=3000, step=50, value=[0, 3000], label="Significance", show_value=True
    )
    depth = mo.ui.range_slider(
        start=-100, stop=1000, step=25, value=[-100, 1000], label="Depth (km)", show_value=True
    )
    latitude = mo.ui.range_slider(
        start=-90, stop=90, step=1, value=[-90, 90], label="Latitude", show_value=True
    )
    longitude = mo.ui.range_slider(
        start=-180, stop=180, step=1, value=[-180, 180], label="Longitude", show_value=True
    )

    # The filters added on 2026-11-29 (see the design in docs/superpowers/specs).
    # Each is off, and sends nothing, until it is set: a blank number, a
    # dropdown left empty, the whole intensity range. A number given no bounds
    # opens blank; a value out of range is refused with its reason.
    near_latitude = mo.ui.number(step=0.01, label="Latitude")
    near_longitude = mo.ui.number(step=0.01, label="Longitude")
    near_radius = mo.ui.number(step=1, label="Radius (km)")
    alert = mo.ui.dropdown(
        {("Red" if _l == "red" else f"{_l.title()} or above"): _l for _l in ALERT_LEVELS},
        allow_select_none=True, label="PAGER alert",
    )
    felt = mo.ui.number(step=1, label="Felt by, at least")
    cdi = mo.ui.range_slider(
        start=0, stop=12, step=0.5, value=[0, 12], label="Felt intensity", show_value=True
    )
    event_type = mo.ui.dropdown(list(EVENT_TYPES), allow_select_none=True, label="Type")
    review = mo.ui.dropdown(
        {_s.title(): _s for _s in REVIEW_STATUSES}, allow_select_none=True, label="Review"
    )
    network = mo.ui.dropdown(
        {f"{_n} ({_c})": _c for _c, _n in CATALOGS.items()},
        allow_select_none=True, searchable=True, label="Network",
    )
    product = mo.ui.dropdown(
        {_n: _c for _c, _n in PRODUCT_TYPES.items()}, allow_select_none=True, label="Product"
    )
    order = mo.ui.dropdown(
        {_label: _o for _o, _label in ORDERS.items()}, value="Newest first", label="Order"
    )
    limit = mo.ui.number(step=1, label="Limit")
    return (
        alert,
        cdi,
        depth,
        end_date,
        event_type,
        felt,
        latitude,
        limit,
        longitude,
        magnitude,
        near_latitude,
        near_longitude,
        near_radius,
        network,
        order,
        product,
        review,
        significance,
        start_date,
    )


@app.cell
def _(
    alert,
    cdi,
    depth,
    end_date,
    event_type,
    felt,
    latitude,
    limit,
    longitude,
    magnitude,
    mo,
    near_latitude,
    near_longitude,
    near_radius,
    network,
    order,
    product,
    review,
    significance,
    start_date,
):
    count_button = mo.ui.run_button(label="Preview count")
    fetch_button = mo.ui.run_button(label="Fetch data")

    query_panel = mo.vstack(
        [
            mo.md("### Query USGS"),
            mo.hstack([start_date, end_date], justify="start", gap=1),
            magnitude,
            significance,
            depth,
            latitude,
            longitude,
            mo.md("**Near a point.** Blank searches the box alone."),
            mo.hstack([near_latitude, near_longitude, near_radius], justify="start", gap=1, wrap=True),
            mo.md("**Felt and alerts.** Each keeps only quakes USGS has rated."),
            mo.hstack([alert, felt], justify="start", gap=1, wrap=True),
            cdi,
            mo.md("**Event.**"),
            mo.hstack([event_type, review], justify="start", gap=1, wrap=True),
            mo.hstack([network, product], justify="start", gap=1, wrap=True),
            mo.md("**Results.** A limit takes the first that many in this order."),
            mo.hstack([order, limit], justify="start", gap=1, wrap=True),
            mo.hstack([count_button, fetch_button], justify="start", gap=1),
        ]
    )
    query_panel
    return count_button, fetch_button


@app.cell
def _(
    DT_FORMAT,
    RequestParams,
    alert,
    cdi,
    composer_filters,
    depth,
    end_date,
    event_type,
    felt,
    latitude,
    limit,
    longitude,
    magnitude,
    near_latitude,
    near_longitude,
    near_radius,
    network,
    order,
    product,
    review,
    significance,
    start_date,
):
    from datetime import datetime as _dt

    def current_params():
        """The widget values as a validated RequestParams. Raises
        InvalidParamError, with the reason, for a query USGS or this app would
        refuse."""
        params = RequestParams(
            starttime=_dt.combine(start_date.value, _dt.min.time()).strftime(DT_FORMAT),
            endtime=_dt.combine(end_date.value, _dt.min.time()).strftime(DT_FORMAT),
            minmagnitude=magnitude.value[0],
            maxmagnitude=magnitude.value[1],
            minsig=significance.value[0],
            maxsig=significance.value[1],
            mindepth=depth.value[0],
            maxdepth=depth.value[1],
            minlatitude=latitude.value[0],
            maxlatitude=latitude.value[1],
            minlongitude=longitude.value[0],
            maxlongitude=longitude.value[1],
            **composer_filters(
                near=(near_latitude.value, near_longitude.value, near_radius.value),
                alert=alert.value, felt=felt.value, cdi=cdi.value,
                eventtype=event_type.value, reviewstatus=review.value,
                catalog=network.value, producttype=product.value,
                orderby=order.value, limit=limit.value,
            ),
        )
        params.validate()
        return params

    return (current_params,)


@app.cell
def _(
    DataLoader,
    InvalidParamError,
    count_button,
    current_params,
    describe_count,
    mo,
):
    # Gated on the button: marimo re-runs this cell whenever any input changes,
    # so without the guard every slider drag would query the API.
    mo.stop(not count_button.value, mo.md("*Press **Preview count** to check the query.*"))

    try:
        _params = current_params()
        _said = describe_count(DataLoader(_params).count(), _params)
    except InvalidParamError as _error:
        _said = f":warning: Can't query: {_error.message}"
    mo.md(f"**{_said}**")
    return


@app.cell
def _(
    DataLoader,
    InvalidParamError,
    build_chart,
    current_params,
    describe_count,
    fetch_button,
    mo,
    set_chart,
    set_df,
):
    # This cell reruns whenever a query widget or a chart control moves, because
    # current_params and build_chart reference them all. The stop below is what
    # keeps a slider drag from hitting the API — and because the frame goes to
    # state rather than being returned, stopping no longer destroys it.
    mo.stop(not fetch_button.value, mo.md("*Press **Fetch data** to download.*"))

    # A query that cannot be made says why, and the table keeps what it had.
    try:
        _loader = DataLoader(current_params())
        _loader.query()
    except InvalidParamError as _error:
        mo.stop(True, mo.md(f":warning: **Can't query: {_error.message}**"))
    _frame = _loader.preprocess()
    set_df(_frame)

    # Draw once here, so arriving data always puts something on screen; the
    # Render chart button governs every redraw after this. Without it the whole
    # dashboard hangs on that one button working, and on molab it does not
    # (#36) — a dead button should cost you a stale chart, not the entire view.
    set_chart(build_chart(_frame))

    # One that matches nothing empties the table and says so. The cell shows
    # its last expression, so the choice is made before it.
    _said = (f"**{describe_count(0, _loader.params)}.** The table is empty." if _frame.empty
             else f"Loaded **{len(_frame):,}** events.")
    mo.md(_said)
    return


@app.cell
def _(HIDDEN_COLUMNS, get_df, mo):
    _frame = get_df()
    if _frame is None:
        _out = mo.md("*No data loaded yet.*")
    else:
        # marimo 0.24 parses a filter value with a naive datetime.fromisoformat
        # and compares it straight against the column, so filtering a tz-aware
        # column raises "Invalid comparison between dtype=datetime64[ns, UTC]
        # and Timestamp" (issue #12) — and `time` is the first column anyone
        # filters here. Hand the table a tz-naive copy; times are UTC either
        # way. The frame the chart uses keeps its tz, which COL_TYPES requires
        # and DataVisualizer asserts.
        _out = mo.ui.table(
            _frame.assign(time=_frame["time"].dt.tz_localize(None)).drop(
                columns=list(HIDDEN_COLUMNS), errors="ignore"
            ),
            page_size=10,
            selection=None,
        )
    _out
    return


@app.cell
def _(get_df, mo):
    # The table above is for browsing; this is what the chart reads. Filtering
    # or transforming here flows straight through to the map, histograms and
    # heatmap (issues #14 and #16).
    #
    # tz-naive for the same reason as the table — marimo compares filter values
    # as naive Timestamps. It matters more here: mo.ui.dataframe wraps its
    # filtering in `except Exception`, so on a tz-aware column it would swallow
    # the TypeError and hand back the UNFILTERED frame with no visible error.
    _frame = get_df()
    if _frame is None:
        chart_source = None
        _out = mo.md("*Fetch data to enable filtering.*")
    else:
        chart_source = mo.ui.dataframe(
            _frame.assign(time=_frame["time"].dt.tz_localize(None))
        )
        _out = chart_source
    _out
    return (chart_source,)


@app.cell
def _(NUMERIC_COLS, mo):
    # --- chart controls -------------------------------------------------
    # Deliberately does NOT reference the loaded frame. Taking df as an input
    # made marimo rerun this cell on every fetch, rebuilding all fourteen
    # widgets at their defaults and throwing away the user's settings
    # (issue #15). The option set is fixed by the column contract anyway.
    _numeric = NUMERIC_COLS

    projection = mo.ui.dropdown(
        options={
            "Natural Earth": "naturalEarth1",
            "Azimuthal Equal-Area": "azimuthalEqualArea",
            "Mercator": "mercator",
        },
        value="Natural Earth",
        label="Projection",
    )
    spin = mo.ui.slider(-179.9, 179.9, 1, value=0, label="Spin E-W", show_value=True)
    tilt = mo.ui.slider(-89.9, 89.9, 1, value=0, label="Tilt N-S", show_value=True)
    zoom = mo.ui.slider(10, 1000, 10, value=100, label="Zoom", show_value=True)

    canvas_color = mo.ui.text(value="rgb(26,26,26)", label="Canvas")
    land_color = mo.ui.text(value="#444488", label="Land")
    border_color = mo.ui.text(value="darkblue", label="Border")

    point_size = mo.ui.dropdown(_numeric, value="sig", label="Point size")
    point_color = mo.ui.dropdown(_numeric, value="mag", label="Point color")
    point_opacity = mo.ui.dropdown(_numeric, value="mag", label="Point opacity")

    heat_x = mo.ui.dropdown(_numeric, value="time", label="Bin across (X)")
    heat_y = mo.ui.dropdown(_numeric, value="depth", label="Bin down (Y)")
    heat_metric = mo.ui.dropdown(
        {"Max magnitude": "max(mag)", "Mean depth": "mean(depth)", "Magnitude": "mag"},
        value="Max magnitude",
        label="Cell metric",
    )
    histograms = mo.ui.multiselect(
        _numeric, value=[c for c in ("time", "mag", "depth") if c in _numeric],
        label="Histograms",
    )

    # Lives in this cell, not one of its own: a cell defining only the button
    # would need its own grid slot, and this cell is the one that never reruns
    # on a widget move, so the button survives alongside the settings.
    render_button = mo.ui.run_button(label="Render chart")

    mo.hstack(
        [
            mo.vstack([mo.md("**Map**"), projection, spin, tilt, zoom]),
            mo.vstack([mo.md("**Colors**"), canvas_color, land_color, border_color]),
            mo.vstack([mo.md("**Points**"), point_size, point_color, point_opacity]),
            mo.vstack([mo.md("**Heatmap**"), heat_x, heat_y, heat_metric, histograms]),
            mo.vstack([mo.md("**Draw**"), render_button]),
        ],
        justify="start",
        gap=2,
        widths="equal",
    )
    return (
        border_color,
        canvas_color,
        heat_metric,
        heat_x,
        heat_y,
        histograms,
        land_color,
        point_color,
        point_opacity,
        point_size,
        projection,
        render_button,
        spin,
        tilt,
        zoom,
    )


@app.cell
def _(
    DataVisualizer,
    REQUIRED_COLS,
    border_color,
    canvas_color,
    heat_metric,
    heat_x,
    heat_y,
    histograms,
    land_color,
    mo,
    point_color,
    point_opacity,
    point_size,
    projection,
    spin,
    tilt,
    zoom,
):
    def build_chart(frame):
        """The chart for `frame`, or a message saying why there isn't one.

        Two cells draw: the fetch, which renders once so the dashboard is never
        blank, and the Render chart button, which redraws on demand. Sharing one
        implementation is what stops those two paths drifting apart.
        """
        if frame is None:
            return mo.md("*Fetch data to draw the chart.*")
        if not histograms.value:
            return mo.md(":warning: Pick at least one histogram variable.")

        # A transform can drop a column, and DataVisualizer asserts on all of
        # them — say so plainly rather than surfacing an AssertionError.
        missing = [c for c in REQUIRED_COLS if c not in frame.columns]
        if missing:
            return mo.md(
                f":warning: The chart needs `{'`, `'.join(missing)}` — a transform removed it."
            )
        if frame.empty:
            return mo.md(":warning: The filters match no events.")

        # The filtering widget is handed a tz-naive copy, so put the timezone
        # back; a frame straight from the loader already has it. Checking beats
        # a flag, because either caller can pass either shape.
        if frame["time"].dt.tz is None:
            frame = frame.assign(time=frame["time"].dt.tz_localize("UTC"))

        return DataVisualizer(frame).create_chart(
            width=1200,
            height=800,
            projection=projection.value,
            phi=spin.value,
            theta=tilt.value,
            scale=zoom.value,
            map_fill=land_color.value,
            map_stroke=border_color.value,
            background=canvas_color.value,
            size_var=point_size.value,
            color_var=point_color.value,
            opacity_var=point_opacity.value,
            heatmap_x=heat_x.value,
            heatmap_y=heat_y.value,
            heatmap_color=heat_metric.value,
            filter_vars=histograms.value,
        )

    return (build_chart,)


@app.cell
def _(build_chart, chart_source, mo, render_button, set_chart):
    # Redraw on demand. This cell reruns on every control tweak, because
    # build_chart closes over all of them — dragging Zoom re-encoded thousands
    # of rows per intermediate value (issue #18). The button is the gate, and
    # stopping leaves whatever was rendered last on screen, because the result
    # goes to state instead of being this cell's output. The cell shows nothing.
    mo.stop(not render_button.value)

    # Whatever survives the dataframe widget's filters, not the whole download.
    set_chart(build_chart(chart_source.value if chart_source is not None else None))
    return


@app.cell
def _(get_chart, mo):
    # Reads the state and nothing else, so it reruns only when a render
    # actually stored something new. Never calls set_chart: a cell that both
    # read the getter and called the setter would rerun itself.
    _chart = get_chart()
    _chart if _chart is not None else mo.md("*Press **Render chart** to draw.*")
    return


if __name__ == "__main__":
    app.run()
