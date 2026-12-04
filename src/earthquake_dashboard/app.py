import os

import dash
from dash import Dash, dcc, html

# JetBrains Mono carries the whole redesign: every size, weight and letter-space
# in assets/styles.css is picked against it. The stack falls back to the browser's
# own monospace, so the layout survives the font failing to load.
FONTS = [
    'https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@300;400;500;600;700&display=swap',
]

app = Dash(__name__, use_pages=True, suppress_callback_exceptions=True,
           external_stylesheets=FONTS,
           title='USGS Earthquake Explorer')

# Page order in the nav follows the registry's own order, which is path order:
# '/' (Quick start) then '/dashboard'.
NAV = [('Quick start', '/'), ('Dashboard', '/dashboard')]


def build_header():
    """The site's name and its pages: a rail down the left side of the window.

    The catalog's status used to stand here too. It is the Query card's now
    (see pages/dashboard.py), which is the only page it says anything about.
    """
    return html.Header([
        html.Div([
            html.Div([
                html.Span(className='brand-dot'),
                html.Span('USGS Earthquake Explorer', className='brand-name'),
            ], className='brand'),
            html.Nav([
                dcc.Link(label, href=href, className='nav-link', id=f'nav-{href.strip("/") or "home"}')
                for label, href in NAV
            ], className='nav'),
        ], className='header-inner'),
    ], className='site-header')


app.layout = html.Div([
    # Sits behind everything at z-index 0; assets/backdrop.js animates it and
    # honours prefers-reduced-motion. Purely decorative, hence aria-hidden.
    html.Canvas(id='backdrop', className='backdrop', **{'aria-hidden': 'true'}),
    build_header(),
    html.Main(dash.page_container, className='page'),
], id='layout', className='shell')


if __name__ == '__main__':
    app.run(debug=os.environ.get('DASH_DEBUG', '').lower() in ('1', 'true'))
