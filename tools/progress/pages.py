# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's pages, plain HTML as every page of the site (tools/check-site.py): no CSS, no
script, no inline svg, 16 KB at most. The pictures are files beside them (an <img> of the PNG where
there is one, a link to the SVG, whose tiles' titles show on hover)."""

import html
import os

import render

PAGES = ('index.html', 'isas.html', 'machines.html', 'history.html', 'about.html')
HISTORY_ROWS = 60     # the history page's table: the newest days (history.json has them all)


def esc(s):
    return html.escape(str(s), quote=True)


def page(title, body):
    return ('<!DOCTYPE html>\n<!-- SPDX-License-Identifier: GPL-3.0-or-later -->\n<html lang="en">\n<head>\n'
            '<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s - ScarletNX</title>\n</head>\n<body>\n<p><a href="../../">ScarletNX</a> / '
            '<a href="../xspe/">xspe models</a> / <a href="./">xspe progress</a></p>\n%s\n</body>\n</html>\n'
            % (esc(title), body))


def pc(d, t):
    return '%.2f%%' % render.pct(d, t)


def picture(name, have_png, alt, width):
    """an <img> of NAME's PNG (old browsers draw it) linking to its SVG, or the SVG when there is no PNG"""
    src = name + ('.png' if have_png else '.svg')
    return '<a href="%s.svg"><img src="%s" alt="%s" width="%d"></a>' % (name, src, esc(alt), width)


def nav():
    return ('<p><a href="./">Map</a> | <a href="detail.png">Detail map</a> (<a href="detail.svg">SVG</a>) | '
            '<a href="isas.html">ISAs</a> | <a href="machines.html">Machines</a> | <a href="history.html">History</a> | '
            '<a href="about.html">What it counts</a> | <a href="progress.json">progress.json</a></p>')


def index(data, stamp, have_png, note=''):
    t = data['totals']
    rows = ''.join('<tr><td>%s</td><td align="right">%s</td><td align="right">%d/%d</td></tr>\n'
                   % (label, pc(*t[k]), t[k][0], t[k][1])
                   for k, label in (('isas', 'ISAs: forms with semantics'), ('machines', 'Machines: both below'),
                                    ('components', 'Machines\' components'), ('functions', 'Known OS functions')))
    body = ('<h1>xspe progress</h1>\n<p>How far <a href="https://github.com/scarletnx/xspe">xspe</a> is, measured from '
            'its tree at <code>%s</code> by the site\'s <code>tools/gen-progress.py</code>, not typed by hand: '
            '<a href="about.html">what each panel counts</a>.</p>\n'
            '<p><img src="badge-isas.svg" alt="ISAs %s"> <img src="badge-machines.svg" alt="machines %s"></p>\n'
            '%s\n<table border="1" cellpadding="3">\n<tr><th>panel</th><th>%%</th><th>done/total</th></tr>\n%s</table>\n'
            '<p>%s</p>\n<p>The <a href="detail.png">detail map</a> (<a href="detail.svg">SVG</a>): the same, then every '
            'library, interface, module and instruction group, a cell each.</p>\n%s%s'
            % (esc(stamp), pc(*t['isas']), pc(*t['machines']), nav(), rows,
               picture('progress', have_png, 'The progress map: the ISAs\' forms with semantics, the machines\' '
                       'components and known OS functions', 1000),
               '' if have_png else '<p>No PNG this time: %s.</p>\n' % esc(note or 'no rsvg-convert where it was made'),
               ''))
    return page('xspe progress', body)


def isas(data, stamp):
    rows = []
    for n, v in sorted(data['isas'].items()):
        groups = len(v.get('groups') or {}) if v['total'] else 0
        rows.append('<tr><td>%s<td>%s<td>%d<td>%d<td>%s<td>%s'
                    % (esc(n), esc(v['kind']), v['done'], v['total'], pc(v['done'], v['total']) if v['total'] else '-',
                       groups or '-'))
    notes = ''.join('<li><b>%s</b>: %s</li>\n' % (esc(n), esc(v['note']))
                    for n, v in sorted(data['isas'].items()) if v['note'])
    body = ('<h1>xspe progress: ISAs</h1>\n%s\n<p>Each ISA of <code>src/isa</code> at <code>%s</code>: its forms '
            '(the table\'s encodings, commands or methods) and those with semantics; the groups are its tiles in the '
            '<a href="detail.png">detail map</a>. The forms left are in <a href="progress.json">progress.json</a>.</p>\n'
            '<table border="1" cellpadding="2">\n<tr><th>ISA</th><th>kind</th><th>done</th><th>total</th><th>%%</th>'
            '<th>groups</th></tr>\n%s\n</table>\n<h2>Notes</h2>\n<ul>\n%s</ul>'
            % (nav(), esc(stamp), '\n'.join(rows), notes))
    return page('xspe progress: ISAs', body)


def machines(data, stamp, comp_labels):
    keys = [k for k in comp_labels]
    letters = {k: comp_labels[k][0].upper() for k in keys}
    legend = ', '.join('%s %s' % (letters[k], esc(comp_labels[k])) for k in keys)
    rows = []
    for n, v in sorted(data['machines'].items()):
        have = ''.join(letters[k] if v['components'].get(k) else '-' for k in keys)
        rows.append('<tr><td>%s%s<td><code>%s</code><td>%d/%d' % (esc(n), ' (skeleton)' if v['skeleton'] else '', have,
                                                                 sum(v['components'].values()), len(keys)))
    funcs = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for t in tables:
            funcs.append('<tr><td>%s%s<td>%s<td>%d<td>%d<td>%s<td>%d<td><code>%s</code>'
                         % (esc(system), ' (%s)' % esc(', '.join(by)) if by else '', esc(t['name']), t['done'],
                            t['total'], pc(t['done'], t['total']), len(t.get('groups') or {}), esc(t['source'])))
    gaps = ''.join('<li>%s</li>\n' % esc(g) for g in data['gaps'] if not g.startswith('ISA '))
    body = ('<h1>xspe progress: machines</h1>\n%s\n<p>At <code>%s</code>. A machine is a directory of '
            '<code>src/sys</code> with a <code>machine.cmake</code>; its components, a letter each when it has it, '
            'a - when not: %s (<a href="about.html#components">how each is told</a>).</p>\n'
            '<h2>Components</h2>\n<table border="1" cellpadding="2">\n<tr><th>machine<th>components<th>done</tr>\n'
            '%s\n</table>\n'
            '<h2>OS functions</h2>\n<p>Each committed table of a system\'s functions; a function is done when an HLE '
            'answers it. Its groups are its tiles in the <a href="detail.png">detail map</a>.</p>\n'
            '<table border="1" cellpadding="2">\n<tr><th>system</th><th>table</th><th>done</th><th>total</th><th>%%</th>'
            '<th>groups</th><th>source</th></tr>\n%s\n</table>\n<h2>Not counted</h2>\n<ul>\n%s</ul>'
            % (nav(), esc(stamp), legend, '\n'.join(rows), '\n'.join(funcs), gaps))
    return page('xspe progress: machines', body)


def history(points, have_png):
    rows = []
    for p in list(reversed(points))[:HISTORY_ROWS]:
        cells = ''.join('<td align="right">%s</td><td align="right">%d/%d</td>' % (pc(*p[k]), p[k][0], p[k][1])
                        for k in ('isas', 'machines'))
        rows.append('<tr><td>%s</td><td><code>%s</code></td>%s</tr>' % (p['date'], p['commit'], cells))
    more = (' The table has the newest %d days; <a href="history.json">history.json</a> has them all.' % HISTORY_ROWS
            if len(points) > HISTORY_ROWS else '')
    body = ('<h1>xspe progress by day</h1>\n%s\n<p>One point a day: the last first-parent commit of xspe\'s main that '
            'day (UTC), measured as the map is.%s</p>\n<p>%s</p>\n<table border="1" cellpadding="2">\n<tr><th>day</th>'
            '<th>commit</th><th colspan="2">ISAs</th><th colspan="2">Machines</th></tr>\n%s\n</table>'
            % (nav(), more, picture('history', have_png, 'ISAs and machines, percent by day', 960), '\n'.join(rows)))
    return page('xspe progress by day', body)


def history_missing(why):
    return page('xspe progress by day', '<h1>xspe progress by day</h1>\n%s\n<p>Not made this time: %s.</p>'
                % (nav(), esc(why)))


def about():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'about.html'), encoding='utf-8') as f:
        return page('xspe progress: what it counts', '%s\n%s' % (nav(), f.read()))
