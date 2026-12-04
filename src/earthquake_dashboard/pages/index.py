"""Quick start — implements the guide route of the redesign.

The content is the same ground the old page covered; what changed is the shape.
The redesign turns six numbered steps into a ruled grid and the reference
material into four short key/value groups, so the page reads as a card you scan
rather than a page you read top to bottom.
"""

import dash
from dash import dcc, html

dash.register_page(__name__, path='/', name='Quick start')

STEPS = [
    ('01', 'Set the query',
     'Date, magnitude, significance, depth and a lat/lon box. Then, if you want them: '
     'a point and radius, PAGER alert, felt reports, felt intensity, event type, review '
     'status, network and product, each off until set, and the order and a limit. '
     'Defaults cover the past 30 days.'),
    ('02', 'Preview count',
     'Asks USGS how many events match and downloads nothing.'),
    ('03', 'Fetch data',
     'Pulls the matching records into the table and draws the linked views from them. '
     'With no limit, more than 20,000 are refused. The dashboard opens with the default '
     'query already fetched.'),
    ('04', 'Filter the table',
     'Type into the table’s filter row and the chart redraws from the narrowed rows, '
     'not the full download.'),
    ('05', 'Set up the views',
     'Move the map, pick what each view plots and how finely it bins. Every control '
     'redraws as you move it, without waiting on the server.'),
    ('06', 'Brush the views',
     'Drag across the map or any histogram — every other view narrows to the same '
     'selection.'),
]

GROUPS = [
    ('Map controls', [
        ('Projection', 'Fifteen, from orthographic and gnomonic to Mercator'),
        ('Spin / Tilt / Roll', 'Rotate the globe about each of its three axes; spin '
                               'and tilt have a minutes slider for fine aiming'),
        ('Zoom', 'Each step of 1 doubles the scale; 0 is a zoom of 100'),
        ('Colours', 'Canvas, water, land, borders and graticule, and the colour scale'),
    ]),
    ('The views', [
        ('Map', 'Pick what sets each point’s size, colour, opacity, shape and fill, how '
                'much contrast each gets, and how small or faint a point may be; a '
                'point outside a brush turns grey and fades to the Filtered opacity, '
                'a half until you move it and gone at 0'),
        ('Histograms', 'Three, each over a variable you pick with its own bin '
                       'count, which the Freedman–Diaconis rule sets until you '
                       'move it; they open on time, magnitude and depth. Grey bars '
                       'are the totals, and one box puts the counts on a log scale'),
        ('Heatmap', 'Any two variables on a grid you size, either axis on a log '
                    'scale; cells coloured by the mean, max, min or median of a '
                    'third. Hover a cell for its numbers'),
    ]),
    ('Filtering', [
        ('Brush', 'Drag any histogram to filter every other view'),
        ('Map select', 'Drag across the globe to filter by location'),
        ('Clear', 'Click outside a brushed area to release it'),
    ]),
    ('Fields', [
        ('mag / sig', 'Magnitude and USGS significance score'),
        ('depth', 'Kilometres below sea level in the table; the chart plots it '
                  'as a negative, so deeper quakes sit lower'),
        ('cdi / alert', 'Reported shaking and PAGER alert level'),
        ('felt / mmi', 'Felt reports received and instrumental shaking'),
        ('mag_sig / pager_sig / dyfi_sig', 'The magnitude, alert and felt-report '
                                          'parts that sig is made of'),
        ('is_sig', 'Whether sig is above 600'),
    ]),
]

layout = html.Div([
    html.P('Quick start', className='guide-eyebrow'),
    html.H1('Query the USGS catalog, then brush it from any angle.'),
    html.P('Every view shares one set of Vega-Lite selections, so a brush drawn on the map '
           'or any histogram filters all the others. A fetch loads up to 20,000 records; '
           'with no limit set, a query matching more is refused.', className='guide-lede'),

    html.Div([
        html.Div([
            html.Div(n, className='step-n'),
            html.Div(title, className='step-title'),
            html.Div(body, className='step-body'),
        ], className='step') for n, title, body in STEPS
    ], className='steps'),

    html.Div([
        html.Div([
            html.H3(title),
            *[html.Div([
                html.Span(k, className='guide-k'),
                html.Span(v, className='guide-v'),
            ], className='guide-row') for k, v in items],
        ]) for title, items in GROUPS
    ], className='guide-groups'),

    html.Div([
        dcc.Link(html.Button('Launch dashboard →', className='cta'), href='/dashboard'),
        html.Span(['data source · ',
                   html.A('USGS FDSN event API',
                          href='https://earthquake.usgs.gov/fdsnws/event/1/',
                          target='_blank')], className='guide-source'),
    ], className='guide-foot'),
], className='guide')
