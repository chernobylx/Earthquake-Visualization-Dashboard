/* Fits the chart's width to its well, which is as wide as the table above it.

   Vega-Lite cannot size a concatenated chart to its container, so the page
   does the measuring. The chart is drawn from a spec whose plots add up to
   PLOT_WIDTH; what it needs beyond that -- axes, legends, the gaps between
   views -- is only known once a browser has laid the text out. So the first
   chart is drawn from a guess, measured, and redrawn once to fit. After that
   the measurement is remembered, and a chart is redrawn only when the window
   or the legends change enough to matter.

   A redraw is a new spec, which clears the brushes, so it may follow only a
   window resize or a chart that has just been drawn -- never a control.
   The template sets room aside for the legends and the heatmap's axis, so a
   control that relabels one moves no plot and should not change how wide the
   chart draws; if one ever did, the chart would be left a little over or
   under its well until the next resize or the next rows.

   It also tells the stylesheet where each view was drawn, so the groups of
   controls around and over the chart line up with the view each one changes.
   That is only ever a style, never a spec. */
(function () {
    'use strict';

    const GUESS = 420;      // overhead before any chart has been measured
    const SLACK = 2;        // a hair inside the well, so no scrollbar appears
    const TOLERANCE = 8;    // a difference this small is not worth a redraw
    const MOST_REFITS = 3;  // in a row, without settling
    // Beside each histogram the stylesheet lays its controls and, against the
    // chart's right edge, the colours: 18 px, 336 of controls, 18 px, 272 of
    // colours and 12 px between them and the edge. A histogram takes what is
    // left of the row. Keep in step with styles.css.
    const BESIDE_HIST = 18 + 336 + 18 + 272 + 12;
    const GUTTER = 54;      // the histograms' count axis, until it is measured
    const NARROWEST = 240;  // a histogram is never squeezed below this

    let overhead = null;      // measured when a spec was last drawn
    let measuredFor = null;   // the digest of that spec
    let lastResize = null;
    let refits = 0;
    let listening = false;

    function room() {
        const well = document.getElementById('visualizer_output');
        if (!well) return null;
        const style = getComputedStyle(well);
        const inner = well.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        return inner > 0 ? { well, inner } : null;
    }

    /* Where each view is, as custom properties on the well: --map-left,
       --map-top, --map-width, --map-height, the same for heat, hist1, hist2
       and hist3, and --chart-right and --chart-bottom. Vega draws each named view as a group with a
       background the size of its plot. Measured from the wrapper the overlaid
       controls are positioned against, which starts where the chart does. */
    const VIEWS = ['map', 'heat', 'hist1', 'hist2', 'hist3'];

    /* The chart, once it is drawn. A new spec is on the page for a moment as
       an empty svg 20 px square, before Vega has run it, and a resize can land
       in that moment. Measured then, the chart seemed to need 749 px less than
       nothing around its plots, and the page asked for plots wider than the
       window. So nothing is measured until the map's own plot is there. */
    function drawnChart(space) {
        const svg = space.well.querySelector('.linked-views svg');
        const plot = svg && svg.querySelector('.' + VIEWS[0] + '_view_group path.background');
        return plot && plot.getBoundingClientRect().width > 0 ? svg : null;
    }

    function place(space) {
        const stage = space.well.querySelector('.chart-stage');
        // While a chart is drawing, the places of the last one stand.
        if (!stage || !drawnChart(space)) return;
        // Everything is measured before anything is stored. Storing the map's
        // width resizes the points' controls above the chart, and when their
        // names wrap differently the stage moves down or up; a view measured
        // after that against where the stage had been is out by as much.
        const origin = stage.getBoundingClientRect();
        const places = {};
        for (const view of VIEWS) {
            const plot = stage.querySelector('.linked-views svg .' + view + '_view_group path.background');
            if (!plot) continue;
            const box = plot.getBoundingClientRect();
            if (!(box.width > 0)) continue;
            places[view + '-left'] = box.left - origin.left;
            places[view + '-top'] = box.top - origin.top;
            places[view + '-width'] = box.width;
            places[view + '-height'] = box.height;
        }
        // And where the chart itself ends, for the colours in its bottom right
        // corner. That is not the heatmap's corner: the heatmap's legend
        // stands to its right. Nor quite the wrapper's, which is as wide as
        // the well and a few pixels taller than the SVG.
        const svg = stage.querySelector('.linked-views svg');
        const whole = svg ? svg.getBoundingClientRect() : null;
        if (whole && whole.width > 0) {
            places['chart-right'] = whole.right - origin.left;
            places['chart-bottom'] = whole.bottom - origin.top;
        }
        for (const name in places) {
            space.well.style.setProperty('--' + name, Math.round(places[name]) + 'px');
        }
    }

    window.dash_clientside = Object.assign({}, window.dash_clientside, {
        chart: {
            /* Runs once when the page is built: from then on a window resize,
               once it has stopped, asks for a new fit. */
            watch: function () {
                if (!listening) {
                    listening = true;
                    let timer = null;
                    window.addEventListener('resize', function () {
                        clearTimeout(timer);
                        timer = setTimeout(function () {
                            window.dash_clientside.set_props('chart_resize', { data: Date.now() });
                        }, 200);
                    });
                }
                return Date.now();
            },

            /* The widths the chart should be drawn at, or no_update when the
               chart on screen already fits or it is not this function's place
               to say. `signals` is the chart's own report, so PLOT_WIDTH is
               the width the drawn chart was built with, whatever has been
               asked for since. `digest` names the spec on screen: it changes
               when, and only when, the server sends a new one. */
            fit: function (resized, signals, asked, digest) {
                const no_update = window.dash_clientside.no_update;
                const space = room();
                if (!space) return no_update;
                // Every time, a control move included: a legend that grew
                // may have nudged the heatmap along, or an axis a histogram.
                place(space);

                const resizedNow = resized !== lastResize;
                const redrawn = Boolean(digest) && digest !== measuredFor;
                // The chart's signals arrive here after every control move as
                // well. Those must change nothing.
                if (!resizedNow && !redrawn) return no_update;
                if (resizedNow) {
                    lastResize = resized;
                    refits = 0;
                }
                if (redrawn) {
                    const svg = drawnChart(space);
                    const drawn = svg ? svg.getBoundingClientRect().width : 0;
                    const built = signals && signals.PLOT_WIDTH;
                    // A chart is wider than its plots. If it is not, the
                    // signals are another chart's: leave the last measurement,
                    // and this spec unmeasured. Its own signals usually follow
                    // and measure it. Not always: when they are the same as the
                    // last chart's, Dash runs no callback for them, and the
                    // spec waits for a resize or a control. That is a known
                    // fault, older than this guard; see the design note.
                    if (built > 0 && drawn > built) {
                        overhead = drawn - built;
                        measuredFor = digest;
                    }
                }

                // Two widths: what the map and the heatmap should add up to,
                // and how wide a histogram can be beside its controls.
                const plots = Math.floor(space.inner - (overhead === null ? GUESS : overhead) - SLACK);
                const gutter = parseFloat(space.well.style.getPropertyValue('--hist1-left')) || GUTTER;
                const hist = Math.max(NARROWEST, Math.floor(space.inner - SLACK - gutter - BESIDE_HIST));
                if (asked && Math.abs(plots - asked.plots) <= TOLERANCE && Math.abs(hist - asked.hist) <= TOLERANCE) {
                    refits = 0;
                    return no_update;
                }
                // Axis labels move a little with the width; if that ever kept
                // two widths trading places, stop rather than redraw forever.
                if (++refits > MOST_REFITS) return no_update;
                return { plots, hist };
            },
        },
    });
})();
