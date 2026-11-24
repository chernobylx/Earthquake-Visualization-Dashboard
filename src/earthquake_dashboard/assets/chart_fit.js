/* Fits the chart's width to its well, which is as wide as the table above it.

   Vega-Lite cannot size a concatenated chart to its container, so the page
   does the measuring. The chart is drawn from a spec whose plots add up to
   PLOT_WIDTH; what it needs beyond that -- axes, legends, the gaps between
   views -- is only known once a browser has laid the text out. So the first
   chart is drawn from a guess, measured, and redrawn once to fit. After that
   the measurement is remembered, and a chart is redrawn only when the window
   or the legends change enough to matter.

   A redraw is a new spec, which clears the brushes. It never follows a
   control: the controls do not change the chart's size. */
(function () {
    'use strict';

    const GUESS = 420;      // overhead before any chart has been measured
    const SLACK = 2;        // a hair inside the well, so no scrollbar appears
    const TOLERANCE = 8;    // a difference this small is not worth a redraw
    const MOST_REFITS = 3;  // in a row, without settling

    let overhead = null;
    let refits = 0;
    let listening = false;

    function room() {
        const well = document.getElementById('visualizer_output');
        if (!well) return null;
        const style = getComputedStyle(well);
        const inner = well.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        return inner > 0 ? { well, inner } : null;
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

            /* The width the plots should add up to, or no_update when the
               chart on screen already fits. `signals` is the chart's own
               report, so PLOT_WIDTH is the width the drawn chart was built
               with, whatever has been asked for since. */
            fit: function (resized, signals, asked) {
                const no_update = window.dash_clientside.no_update;
                const space = room();
                if (!space) return no_update;

                const svg = space.well.querySelector('.linked-views svg');
                const drawn = svg ? svg.getBoundingClientRect().width : 0;
                const built = signals && signals.PLOT_WIDTH;
                if (drawn > 0 && built > 0) overhead = drawn - built;

                const want = Math.floor(space.inner - (overhead === null ? GUESS : overhead) - SLACK);
                if (asked && Math.abs(want - asked) <= TOLERANCE) {
                    refits = 0;
                    return no_update;
                }
                // Axis labels move a little with the width; if that ever kept
                // two widths trading places, stop rather than redraw forever.
                if (++refits > MOST_REFITS) return no_update;
                return want;
            },
        },
    });
})();
