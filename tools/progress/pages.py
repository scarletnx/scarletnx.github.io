# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's pages, pure plain HTML as every page of the site (tools/check-site.py):
no CSS, no style attributes, no JavaScript, no inline SVG, no chart images, strictly under 16 KB.
Every visual map uses genuine 1:1 pure-HTML square-cell grids (no scaled 1=N grids anywhere),
plus a pure-HTML daily history square chart; SVG/PNG exports remain generated and linked."""

import html
import os

import devices
import machines as machines_mod
import mame as mame_mod
import render

HISTORY_ROWS = 60
PAGE_BUDGET = 14800   # safely below check-site.py's 16,384-byte limit

# Flat high-contrast HTML bgcolor palette (readable on both light and dark browser defaults)
COLORS = {
    'g': '#2da44e',     # Done / 100% / Multi-host Native / Active / Full / Wired
    'b': '#0969da',     # >=50% / x86 Native / Ready / Presenter / HLE Impl
    'y': '#bf8700',     # Active Interpreter / Components / HLE Stub-Unverified
    'o': '#bc4c00',     # <50% / Bring-up / Partial
    'off': '#c9d1d9',   # 0% / Remaining / Missing
    'sk': '#8b949e',    # Skeleton / Deferred
    'tr': '#eaeef2',    # Empty chart track
}


def esc(s):
    return html.escape(str(s), quote=True)


def page(title, body, up='../../'):
    return ('<!DOCTYPE html>\n<!-- SPDX-License-Identifier: GPL-3.0-or-later -->\n<html lang="en">\n<head>\n'
            '<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s - ScarletNX</title>\n</head>\n<body>\n<p><a href="%s">ScarletNX</a> / '
            '<a href="%smanual/xspe/">xspe models</a> / <a href="%smanual/xspe-progress/">xspe progress</a></p>\n'
            '%s\n</body>\n</html>\n' % (esc(title), up, up, up, body))


def pc(d, t):
    return '%.2f%%' % render.pct(d, t)


def nav(prefix=''):
    return ('<p><a href="%s./">Overview</a> | <a href="%sisas.html">ISAs</a> | '
            '<a href="%shosts.html">Hosts</a> | <a href="%smachines.html">Systems &amp; OS</a> | '
            '<a href="%sdevices.html">Devices</a> | <a href="%smame.html">MAME (43k+)</a> | '
            '<a href="%sdetail.png">Detail map</a> (<a href="%sdetail.svg">SVG</a>) | '
            '<a href="%shistory.html">History</a> | <a href="%sabout.html">What it counts</a></p>'
            % (prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix))


def html_legend(items):
    """compact pure-HTML colour legend using classic bgcolor cells (no CSS)"""
    cells = ''.join('<td bgcolor="%s">&nbsp;&nbsp;</td><td>%s&nbsp;</td>'
                    % (COLORS[k], esc(lbl)) for k, lbl in items)
    return '<table cellspacing="2" cellpadding="1" border="0"><tr>%s</tr></table>\n' % cells


def html_square_grid(cells, cols=30, cell_pad=4, table_title=''):
    """pure-HTML 1:1 grid of crisp square cells ('quadradinhos') using classic bgcolor table cells.
    CELLS: list of (color_key, title_or_empty). Zero CSS, zero JS, zero images."""
    if not cells:
        return ''
    rows = []
    for i in range(0, len(cells), cols):
        tds = []
        for ck, tip in cells[i:i + cols]:
            if tip:
                tds.append('<td bgcolor="%s" title="%s">' % (COLORS[ck], esc(tip)))
            else:
                tds.append('<td bgcolor="%s">' % COLORS[ck])
        rows.append('<tr>' + ''.join(tds))
    t_attr = ' title="%s"' % esc(table_title) if table_title else ''
    return '<table border="0" cellspacing="2" cellpadding="%d"%s>\n%s\n</table>\n' % (
        cell_pad, t_attr, '\n'.join(rows))


def html_history_chart(points, max_cols=20, rows=8, cell_pad=3):
    """pure-HTML layered square-matrix history chart (ISAs green, Components amber, OS HLE blue).
    Zero CSS, zero JS, zero SVG, zero images."""
    if not points:
        return ''
    if len(points) <= max_cols:
        pts = list(points)
    else:
        idxs = sorted({int(round(i * (len(points) - 1) / float(max_cols - 1))) for i in range(max_cols)})
        pts = [points[i] for i in idxs]
    series = []
    for p in pts:
        ip = render.pct(*p['isas'])
        cp = render.pct(*p.get('components', p.get('machines', [0, 0])))
        fp = render.pct(*p.get('functions', [0, 0]))
        series.append((p['date'], ip, cp, fp))

    step = 100.0 / rows
    mid = rows // 2
    trows = []
    for r in range(rows):
        lvl = (rows - r - 0.5) * step
        lbl = '100%' if r == 0 else ('50%' if r == mid else ('0%' if r == rows - 1 else ''))
        tds = ['<td align="right"><small>%s</small></td>' % lbl]
        for _, ip, cp, fp in series:
            hit = [(v, ck) for v, ck in ((ip, 'g'), (cp, 'y'), (fp, 'b')) if v >= lvl]
            ck = min(hit, key=lambda x: x[0])[1] if hit else 'tr'
            tds.append('<td bgcolor="%s">' % COLORS[ck])
        trows.append('<tr>' + ''.join(tds))

    d0, ip0, cp0, fp0 = series[0]
    d1, ip1, cp1, fp1 = series[-1]
    tip = '%s..%s (%d pts) | latest: ISAs %.1f%%, Comp %.1f%%, HLE %.1f%%' % (
        d0, d1, len(points), ip1, cp1, fp1)
    return '<table border="0" cellspacing="1" cellpadding="%d" title="%s">\n%s\n</table>\n' % (
        cell_pad, esc(tip), '\n'.join(trows))


def _chunk_rows(rows, overhead, budget=PAGE_BUDGET, cont_overhead=1800):
    """split HTML table rows into chunks whose UTF-8 byte length stays below BUDGET"""
    chunks, cur, cur_b = [], [], overhead
    for r in rows:
        rb = len(r.encode('utf-8')) + 1
        if cur and cur_b + rb > budget:
            chunks.append(cur)
            cur, cur_b = [r], cont_overhead + rb
        else:
            cur.append(r)
            cur_b += rb
    if cur or not chunks:
        chunks.append(cur)
    return chunks


def _pager(base, idx, total, suffix='.html'):
    if total <= 1:
        return ''
    parts = []
    if idx > 1:
        prev_href = '%s%s' % (base, suffix) if idx == 2 else '%s-%d%s' % (base, idx - 1, suffix)
        parts.append('<a href="%s">Prev</a>' % prev_href)
    shown = sorted({1, total} | set(range(max(1, idx - 3), min(total, idx + 3) + 1)))
    last = 0
    for i in shown:
        if last and i > last + 1:
            parts.append('...')
        href = '%s%s' % (base, suffix) if i == 1 else '%s-%d%s' % (base, i, suffix)
        parts.append('<b>%d</b>' % i if i == idx else '<a href="%s">%d</a>' % (href, i))
        last = i
    if idx < total:
        parts.append('<a href="%s-%d%s">Next</a>' % (base, idx + 1, suffix))
    return '<p>Page %d of %d: %s</p>\n' % (idx, total, ' | '.join(parts))


def _isa_cell(name, v):
    d, tot = v['done'], v['total']
    if tot <= 0 or d <= 0:
        rank, ck = 3, 'off'
    elif d >= tot:
        rank, ck = 0, 'g'
    elif d * 2 >= tot:
        rank, ck = 1, 'b'
    else:
        rank, ck = 2, 'o'
    return (rank, name, ck, '%s (%d/%d)' % (name, d, tot))


def _isa_cells(data, kind=None):
    """1:1 square cells for Guest ISAs (all, or filtered by KIND), sorted by completion bucket."""
    cells = [_isa_cell(n, v) for n, v in data['isas'].items()
             if kind is None or (v['kind'] if v['kind'] in ('cpu', 'gpu', 'dsp', 'vm', 'api') else 'cpu') == kind]
    cells.sort(key=lambda x: (x[0], x[1]))
    return [(ck, tip) for _, _, ck, tip in cells]


def _host_cells(data):
    """1:1 square cells for all Host Targets (recompiler, OS, GPU)."""
    h = data['hosts']
    cells = []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        ck = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'active' else 'off')
        cells.append((ck, 'rec:%s' % x['id']))
    for x in h['resolute']['os']:
        cells.append(('g', 'os:%s' % x['id']))
    for x in h['present']:
        ck = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'presenter' else 'o')
        cells.append((ck, 'gpu:%s' % x['id']))
    return cells


def _sys_cells(data, category=None):
    """1:1 square cells for Core Systems (all, or filtered by CATEGORY), sorted by maturity tier."""
    tier_color = {'native_multi': 'g', 'native_x86': 'b', 'active_interp': 'y', 'partial': 'o', 'skeleton': 'sk'}
    tier_order = {k: i for i, (k, _) in enumerate(machines_mod.MATURITY_TIERS)}
    return [(tier_color.get(v['tier'], 'off'), n)
            for n, v in sorted(data['machines'].items(), key=lambda kv: (tier_order.get(kv[1]['tier'], 9), kv[0]))
            if category is None or v['category'] == category]


def _dev_cells(data, category=None):
    """1:1 square cells for Shared Devices (all, or filtered by CATEGORY), grouped by status."""
    cats = [category] if category is not None else data['devices']['categories']
    cells = []
    for k in cats:
        for item in data['devices']['by_category'].get(k, ()):
            wired = bool(item['used_by'])
            tip = item['id'] if category is not None else '%s (%s/)' % (item['id'], k)
            cells.append((0 if wired else 1, k, item['id'], 'g' if wired else 'b', tip))
    cells.sort(key=lambda x: (x[0], x[1], x[2]))
    return [(ck, tip) for _, _, _, ck, tip in cells]


def _hle_cells(data):
    """1:1 square cells for Active OS HLE tables (1 square per OS HLE table/subsystem)."""
    cells = []
    for system, tables in sorted(data['functions'].items()):
        for tb in tables:
            d, tot = tb['done'], tb['total']
            st = tb.get('stub', 0)
            if tot <= 0 or (d <= 0 and st <= 0):
                rank, ck = 3, 'off'
            elif d >= tot:
                rank, ck = 0, 'g'
            elif d * 2 >= tot:
                rank, ck = 1, 'b'
            else:
                rank, ck = 2, 'y'
            cells.append((rank, system, tb['name'], ck,
                          '%s %s (%d impl, %d stub / %d)' % (system, tb['name'], d, st, tot)))
    cells.sort(key=lambda x: (x[0], x[1], x[2]))
    return [(ck, tip) for _, _, _, ck, tip in cells]


def _webkit_cells(data):
    """1:1 square cells for Deferred WebKit / Browser libraries (1 square per library)."""
    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    return [('sk', '%s (0/%d)' % (lib, cnt)) for _, lib, cnt in def_hle['libs']]


def _mame_cat_cells(data):
    """1:1 square cells for MAME Oracle categories (1 square per category)."""
    by_cat = data['mame']['by_category']
    cells = []
    for ck, clabel in mame_mod.CATEGORIES:
        r = by_cat[ck]
        sd = r['status_drivers']
        if sd['active'] > 0:
            rank, col = 0, 'g'
        elif sd['ready'] > 0:
            rank, col = 1, 'b'
        elif sd['missing'] > 0:
            rank, col = 2, 'off'
        else:
            rank, col = 3, 'sk'
        cells.append((rank, clabel, col, '%s: %d act, %d rdy / %d drvs' % (clabel, sd['active'], sd['ready'], r['drivers'])))
    cells.sort(key=lambda x: (x[0], x[1]))
    return [(col, tip) for _, _, col, tip in cells]


def index(data, stamp, have_png=True, note='', points=None):
    """Main overview: Top Summary (compact rollup table + pure-HTML history chart) followed by
    Body (genuine 1:1 square-cell grids + incomplete ISAs list).
    Zero progress bars, zero 1=N scaling, zero duplicated info, zero CSS/JS/images, strictly < 16 KB."""
    t = data['totals']
    tr = data['tiers']
    h = data['hosts']
    md = data['mame']
    msd = md['status_drivers']
    mss = md['status_sets']
    m_drv_tot = sum(msd.values())
    m_set_tot = sum(mss.values())
    n_sys = len(data['machines'])
    n_nat = tr['native_multi'] + tr['native_x86']

    id_d, id_t = t['isas']
    rec_d, rec_t = h['totals']['rec']
    os_d, os_t = h['totals']['os']
    pr_d, pr_t = h['totals']['present']
    cd, ct = t['components']
    fd, ft = t['functions']
    fs = t.get('functions_stub', [0, 0])[0]
    fu = max(0, ft - fd - fs)
    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    def_done_sum = sum(tb.get('deferred_done', 0) for ts in data['functions'].values() for tb in ts)
    unv = data.get('unverified') or {'isas': [], 'machines': [], 'devices': [], 'checked': False}
    dev_tot = data['devices']['total']
    dev_cats = len(data['devices']['categories'])
    wired_devs = sum(1 for x in data['devices']['items'] if x['used_by'])

    # ---- TOP: SUMMARY (quick-scan table without progress bars or 'left', plus pure-HTML history chart)
    sum_rows = [
        '<tr><td><a href="isas.html">1. Guest ISAs</a> (%d)<td align="right"><b>%.1f%%</b><td>%d/%d forms</tr>'
        % (len(data['isas']), render.pct(id_d, id_t), id_d, id_t),
        '<tr><td><a href="hosts.html">2. Host Targets</a> (%d)<td align="right"><b>%d/%d</b> rec<td>%d/%d GPU, %d/%d OS</tr>'
        % (len(h['rec']) + len(h['resolute']['os']) + len(h['present']), rec_d, rec_t, pr_d, pr_t, os_d, os_t),
        '<tr><td><a href="machines.html">3a. Core Systems</a> (%d)<td align="right"><b>%.1f%%</b> nat.<td>%d multi, %d x86, %d interp, %d part.</tr>'
        % (n_sys, render.pct(n_nat, n_sys), tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial']),
        '<tr><td><a href="machines.html#components">3b. Components</a><td align="right"><b>%.1f%%</b><td>%d/%d checks</tr>'
        % (render.pct(cd, ct), cd, ct),
        '<tr><td><a href="machines.html#hle">3c. OS HLE (Active)</a><td align="right"><b>%.1f%%</b><td>%d impl, %d stub / %d</tr>'
        % (render.pct(fd, ft), fd, fs, ft),
    ]
    if def_hle['total']:
        sum_rows.append(
            '<tr><td><a href="machines.html#webkit">3d. Deferred: WebKit / Browser</a>'
            '<td align="right"><b>%.1f%%</b><td>%d/%d (%d libs — not targeted now)</tr>'
            % (render.pct(def_done_sum, def_hle['total']), def_done_sum, def_hle['total'], len(def_hle['libs']))
        )
    sum_rows += [
        '<tr><td><a href="devices.html">4. Shared Devices</a> (%d)<td align="right"><b>%d</b> wired<td>%d categories</tr>'
        % (dev_tot, wired_devs, dev_cats),
        '<tr><td><a href="mame.html">5. MAME Oracle</a><td align="right"><b>%d</b> act.<td>%d ready / %d drivers (%d sets)</tr>'
        % (msd['active'], msd['ready'], m_drv_tot, m_set_tot),
    ]

    isa_cells = _isa_cells(data)
    host_cells = _host_cells(data)
    sys_cells = _sys_cells(data)
    hle_cells = _hle_cells(data)
    wk_cells = _webkit_cells(data)
    dev_cells = _dev_cells(data)
    mame_cells = _mame_cat_cells(data)

    incomplete = sorted(((v['total'] - v['done'], n, v) for n, v in data['isas'].items()
                         if v['total'] > 0 and v['done'] < v['total']),
                        key=lambda x: (-x[0], x[1]))
    n_full_isas = len(data['isas']) - len(incomplete)
    if incomplete:
        inc_rows = []
        for _, n, v in incomplete[:15]:
            inc_rows.append('<tr><td><a href="isa/%s.html"><code>%s</code></a> (%s)'
                            '<td align="right">%d/%d<td align="right">%s</tr>'
                            % (esc(n), esc(n), esc(v['kind']), v['done'], v['total'],
                               pc(v['done'], v['total'])))
        inc_block = (
            '<h2>ISAs with remaining instructions (%d of %d)</h2>\n'
            '<table border="1" cellpadding="2" cellspacing="0">\n'
            '<tr><th>ISA<th>done/total<th>%%</tr>\n%s\n</table>\n'
            % (len(incomplete), len(data['isas']), '\n'.join(inc_rows))
        )
    else:
        inc_block = ''

    unv_html = ''
    if unv.get('checked'):
        unv_html = ('<p><b>Unverified (no <code>tests/&lt;area&gt;/</code>):</b> '
                    '%d ISAs, %d machines, %d devices.</p>\n'
                    % (len(unv['isas']), len(unv['machines']), len(unv['devices'])))

    multi_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                           if v['tier'] == 'native_multi') or 'none'
    x86_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                         if v['tier'] == 'native_x86') or 'none'

    legend = html_legend([
        ('g', 'Done / Multi-host / Active / Wired'),
        ('b', '>=50% / x86 Native / Ready / HLE Impl'),
        ('y', 'Interp / Comp / HLE Stub'),
        ('o', '<50% / Partial'),
        ('off', 'Remaining / Missing'),
        ('sk', 'Skeleton / Deferred'),
    ])

    def build_body(title_mode='all', hist_cols=20, hist_rows=8):
        def prep(cells, mode):
            if mode == 'full':
                return cells
            if mode == 'short':
                return [(ck, tip.split(' ', 1)[0]) for ck, tip in cells]
            return [(ck, '') for ck, _ in cells]

        hist_block = ''
        if points and hist_cols > 0:
            d0, d1 = points[0]['date'], points[-1]['date']
            hist_block = (
                '<h2><a href="history.html">History</a> (%s .. %s)</h2>\n%s'
                % (esc(d0), esc(d1), html_history_chart(points, max_cols=hist_cols, rows=hist_rows, cell_pad=3))
            )

        wk_block = ''
        if wk_cells:
            wk_block = ('<p><b>3d. <a href="machines.html#webkit">Deferred: WebKit / Browser</a></b></p>\n%s'
                        % html_square_grid(prep(wk_cells, 'full' if title_mode != 'none' else 'none'), cols=30, cell_pad=4))

        m_isa = 'full' if title_mode == 'all' else ('short' if title_mode == 'short' else 'none')
        m_host = 'full' if title_mode in ('all', 'short', 'sys') else 'none'
        m_sys = 'full' if title_mode in ('all', 'short', 'sys') else 'none'
        m_dev = 'full' if title_mode == 'all' else ('short' if title_mode == 'short' else 'none')
        m_small = 'full' if title_mode != 'none' else 'none'

        grids = (
            '<h2>Map</h2>\n%s'
            '<p><b>1. <a href="isas.html">Guest ISAs</a></b></p>\n%s'
            '<p><b>2. <a href="hosts.html">Host Targets</a></b></p>\n%s'
            '<p><b>3a. <a href="machines.html">Core Systems</a></b></p>\n%s'
            '<p><b>3c. <a href="machines.html#hle">OS HLE (Active)</a></b></p>\n%s'
            '%s'
            '<p><b>4. <a href="devices.html">Shared Devices</a></b></p>\n%s'
            '<p><b>5. <a href="mame.html">MAME Oracle</a></b></p>\n%s'
            % (legend,
               html_square_grid(prep(isa_cells, m_isa), cols=30, cell_pad=4),
               html_square_grid(prep(host_cells, m_host), cols=30, cell_pad=4),
               html_square_grid(prep(sys_cells, m_sys), cols=30, cell_pad=4),
               html_square_grid(prep(hle_cells, m_small), cols=30, cell_pad=4),
               wk_block,
               html_square_grid(prep(dev_cells, m_dev), cols=30, cell_pad=4),
               html_square_grid(prep(mame_cells, m_small), cols=30, cell_pad=4))
        )

        return (
            '<h1>xspe progress</h1>\n'
            '<p>Measured live from <a href="https://github.com/scarletnx/xspe">xspe</a> at <code>%s</code> '
            '(<a href="about.html">what it counts</a>, <a href="progress.json">progress.json</a>).</p>\n'
            '%s\n'
            '<table border="1" cellpadding="2" cellspacing="0">\n'
            '<tr><th>Layer<th>Coverage<th>Counts</tr>\n%s\n</table>\n'
            '%s%s%s%s'
            '<p><b>Native recomp:</b> multi-host (<code>x86</code>+<code>a64</code>+<code>i386</code>): %s; '
            '<code>x86</code>/<code>i386</code>: %s.</p>\n'
            '<p><b>Images:</b> <a href="progress.png">overview</a> (<a href="progress.svg">SVG</a>) | '
            '<a href="detail.png">detail map</a> (<a href="detail.svg">SVG</a>) | '
            '<a href="history.html">daily history</a> (<a href="history.png">PNG</a> / <a href="history.svg">SVG</a>).</p>\n%s'
            % (esc(stamp), nav(), '\n'.join(sum_rows), hist_block, grids, inc_block, unv_html,
               multi_list, x86_list,
               '' if have_png else '<p>No PNG this time: %s.</p>\n' % esc(note or 'no rsvg-convert where it was made'))
        )

    for cfg in (('all', 20, 8), ('short', 20, 8), ('sys', 18, 6), ('none', 16, 6), ('none', 12, 5), ('none', 0, 0)):
        out_html = page('xspe progress', build_body(*cfg))
        if len(out_html.encode('utf-8')) <= 15900:
            break
    return out_html


def isa_detail_pages(data, stamp):
    """returns {relpath: html} for isa/<name>[-N].html for every incomplete ISA (< 100%),
    with a 1:1 square map of instruction groups + paginated group and remaining-instruction tables."""
    out = {}
    legend = html_legend([('g', '100%'), ('b', '>=50%'), ('o', '<50%'), ('off', '0%')])
    for n, v in sorted(data['isas'].items()):
        if not (v['total'] > 0 and v['done'] < v['total']):
            continue
        groups = v.get('groups') or {}
        grp_cells = []
        grp_rows = []
        for g, (gd, gt) in sorted(groups.items(), key=lambda kv: (-(kv[1][1] - kv[1][0]), kv[0])):
            if gt <= 0:
                continue
            gname = g or '(all)'
            ck = 'g' if gd >= gt else ('off' if gd <= 0 else ('b' if gd * 2 >= gt else 'o'))
            grp_cells.append((ck, '%s (%d/%d)' % (gname, gd, gt)))
            grp_rows.append('<tr><td>%s<td align="right">%d/%d<td align="right">%s</tr>'
                            % (esc(gname), gd, gt, pc(gd, gt)))
        grp_map = html_square_grid(grp_cells, cols=30, cell_pad=4) if len(grp_cells) <= 150 else ''
        note_html = '<p><b>Note:</b> %s.</p>\n' % esc(v['note']) if v.get('note') else ''
        base_intro = (
            '<h1>xspe progress: ISA <code>%s</code> (%s)</h1>\n%s\n'
            '<p><a href="../isas.html">All ISAs</a> | <a href="../../xspe/">xspe models</a> — '
            'at <code>%s</code>: <b>%d / %d</b> forms with semantics (<b>%s</b>).</p>\n%s%s%s'
            % (esc(n), esc(v['kind']), nav('../'), esc(stamp), v['done'], v['total'],
               pc(v['done'], v['total']), note_html, legend if grp_map else '', grp_map)
        )
        todo = list(v.get('todo') or [])
        todo_rows = []
        for i in range(0, len(todo), 6):
            todo_rows.append('<tr><td>' + '</td><td>'.join('<code>%s</code>' % esc(x) for x in todo[i:i + 6]) + '</td></tr>')

        grp_hdr = (
            '<h2>Instruction groups (%d)</h2>\n'
            '<table border="1" cellpadding="2" cellspacing="0">\n'
            '<tr><th>group<th>done / total<th>%%</tr>\n'
            % len(grp_rows)
        )
        todo_hdr = '<h2>Remaining instructions (%d)</h2>\n<table border="1" cellpadding="2">\n' % len(todo)

        pages_spec = []
        first_lim = PAGE_BUDGET - len(base_intro.encode('utf-8')) - 1000
        cont_lim = PAGE_BUDGET - 1700
        cur_g, cur_t, cur_sz = [], [], 0
        lim = first_lim

        def flush_page():
            nonlocal cur_g, cur_t, cur_sz, lim
            pages_spec.append((cur_g, cur_t))
            cur_g, cur_t, cur_sz = [], [], 0
            lim = cont_lim

        if grp_rows:
            cur_sz += len(grp_hdr.encode('utf-8')) + 16
            for row in grp_rows:
                rsz = len(row.encode('utf-8')) + 1
                if cur_g and cur_sz + rsz > lim:
                    flush_page()
                    cur_sz = len(grp_hdr.encode('utf-8')) + 16
                cur_g.append(row)
                cur_sz += rsz

        if todo_rows:
            th_sz = len(todo_hdr.encode('utf-8')) + 16
            if cur_g and cur_sz + th_sz + len(todo_rows[0].encode('utf-8')) + 1 > lim:
                flush_page()
            cur_sz += th_sz
            for row in todo_rows:
                rsz = len(row.encode('utf-8')) + 1
                if cur_t and cur_sz + rsz > lim:
                    flush_page()
                    cur_sz = th_sz
                cur_t.append(row)
                cur_sz += rsz

        if cur_g or cur_t or not pages_spec:
            pages_spec.append((cur_g, cur_t))

        for i, (g_ch, t_ch) in enumerate(pages_spec, 1):
            rel = 'isa/%s.html' % n if i == 1 else 'isa/%s-%d.html' % (n, i)
            pager = _pager(n, i, len(pages_spec))
            head = base_intro if i == 1 else (
                '<h1>xspe progress: ISA <code>%s</code> (page %d)</h1>\n%s\n'
                '<p><a href="%s.html">Back to %s summary</a> | <a href="../isas.html">All ISAs</a></p>\n'
                % (esc(n), i, nav('../'), esc(n), esc(n)))
            parts = []
            if g_ch:
                parts.append(grp_hdr + '\n'.join(g_ch) + '\n</table>\n')
            if t_ch:
                parts.append(todo_hdr + '\n'.join(t_ch) + '\n</table>\n')
            out[rel] = page('xspe progress: ISA %s' % n, '%s%s%s%s' % (head, pager, ''.join(parts), pager), up='../../../')
    return out


def isas_pages(data, stamp, have_png=True):
    """Top Summary (kind rollup with 1:1 ISA squares per kind) + Body (paginated All ISAs table, < 16 KB)."""
    by_kind = {'cpu': [0, 0, 0], 'gpu': [0, 0, 0], 'dsp': [0, 0, 0], 'vm': [0, 0, 0], 'api': [0, 0, 0]}
    kind_labels = (('cpu', 'CPUs'), ('gpu', 'GPUs'), ('dsp', 'DSPs & TPUs'),
                   ('vm', 'VMs & Bytecodes'), ('api', 'Graphics & Compute APIs'))
    for v in data['isas'].values():
        k = v['kind'] if v['kind'] in by_kind else 'cpu'
        by_kind[k][0] += v['done']
        by_kind[k][1] += v['total']
        by_kind[k][2] += 1

    kind_rows = []
    for k, lbl in kind_labels:
        d, tot, cnt = by_kind[k]
        if cnt:
            grid = html_square_grid(_isa_cells(data, kind=k), cols=24, cell_pad=4)
            kind_rows.append('<tr><td>%s (%d)<td>%s<td align="right">%.1f%% (%d/%d)</tr>'
                             % (esc(lbl), cnt, grid, render.pct(d, tot), d, tot))
    id_d, id_t = data['totals']['isas']
    isa_legend = html_legend([('g', '100%'), ('b', '>=50%'), ('o', '<50%'), ('off', '0%')])
    summary_html = (
        isa_legend +
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Kind<th>ISAs<th>Semantics (%s)</tr>\n%s\n</table>\n'
        % (pc(id_d, id_t), '\n'.join(kind_rows))
    )

    rows = []
    for n, v in sorted(data['isas'].items()):
        groups = len(v.get('groups') or {}) if v['total'] else 0
        tag = 'auto' if v.get('source') == 'auto' else 'rule'
        inc = v['total'] > 0 and v['done'] < v['total']
        # Keep exact <tr><td>NAME<td>KIND<td>DONE<td>TOTAL<td>PCT<td>GROUPS prefix on 100% ISAs (check-progress.sh)
        name_cell = '<a href="isa/%s.html">%s</a>' % (esc(n), esc(n)) if inc else esc(n)
        rows.append('<tr><td>%s<td>%s<td>%d<td>%d<td>%s<td>%s<td>%s'
                    % (name_cell, esc(v['kind']), v['done'], v['total'],
                       pc(v['done'], v['total']) if v['total'] else '-', groups or '-', tag))
    intro = ('<h1>xspe progress: Guest ISAs</h1>\n%s\n'
             '<p>%d ISAs in <code>src/isa/</code> at <code>%s</code> '
             '(<code>rule</code> = table rule, <code>auto</code> = AST auto-discovered). '
             'Click any incomplete ISA for its groups and remaining instructions.</p>\n%s'
             % (nav(), len(data['isas']), esc(stamp), summary_html))
    table_hdr = ('<h2>All ISAs</h2>\n<table border="1" cellpadding="2">\n'
                 '<tr><th>ISA<th>kind<th>done<th>total<th>%%<th>groups<th>src</tr>\n')
    chunks = _chunk_rows(rows, len(intro.encode('utf-8')) + 1100)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'isas.html' if i == 1 else 'isas-%d.html' % i
        pager = _pager('isas', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: Guest ISAs (page %d)</h1>\n%s\n' % (i, nav()))
        body = '%s%s%s%s\n</table>\n%s' % (head, pager, table_hdr, '\n'.join(ch), pager)
        out[fname] = page('xspe progress: ISAs', body)
    return out


def isas(data, stamp, have_png=True):
    return isas_pages(data, stamp, have_png)['isas.html']


def hosts_page(data, stamp, have_png=True):
    """Top Summary (4-layer rollup with 1:1 host squares) + Body (4 detail tables, zero progress bars)."""
    h = data['hosts']
    rec_cells, rec_rows = [], []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        ck = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'active' else 'off')
        rec_cells.append((ck, x['id']))
        caps = ', '.join(k for k in ('emit', 'gen', 'vec', 'space') if x[k]) or 'none'
        rec_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%d (%s)'
                        % (esc(x['id']), esc(x['tier']), esc(caps), len(x['guests']),
                           esc(', '.join(x['guests']) or '-')))

    isel_cells, isel_rows = [], []
    for x in h['isel']['cpu']:
        ck = 'g' if x['sat_host'] and x['vec'] else ('b' if x['sat_host'] else 'y')
        isel_cells.append((ck, x['id']))
        isel_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%s<td>%s'
                         % (esc(x['id']), 'yes' if x['cpuhost'] else '-',
                            'SAT' if x['sat_host'] else 'scalar',
                            'yes' if x['vec'] else '-',
                            esc(', '.join(x['tags']) or '-')))
    gpu_isel = ', '.join('<code>%s</code>%s' % (esc(x['id']), ' (SAT)' if x['sat_host'] else '')
                         for x in h['isel']['gpu']) or 'none'
    grv_list = ', '.join('<code>%s</code>' % esc(x['id']) for x in h['isel']['grv']) or 'none'

    os_cells, os_rows = [], []
    for x in h['resolute']['os']:
        os_cells.append(('g', x['id']))
        os_rows.append('<tr><td><code>%s</code><td>%d files<td>%s'
                       % (esc(x['id']), x['files'], 'yes' if x['hostisa'] else '-'))
    adapters = ', '.join('<code>%s</code>' % esc(x['id']) for x in h['resolute']['adapters']) or 'none'

    pres_cells, pres_rows = [], []
    for x in h['present']:
        ck = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'presenter' else 'o')
        pres_cells.append((ck, x['id']))
        pres_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%s'
                         % (esc(x['id']), esc(x['tier']),
                            'raw' if x['raw'] else 'API',
                            'yes' if x['raster'] else '-'))

    legend = html_legend([
        ('g', 'Full / SAT+vec / OS / Full+Raster'),
        ('b', 'Active / SAT / Presenter'),
        ('y', 'Scalar isel'),
        ('o', 'Bring-up'),
        ('off', 'isel only'),
    ])
    rec_d, rec_t = h['totals']['rec']
    isel_d, isel_t = h['totals']['isel_cpu']
    os_d, os_t = h['totals']['os']
    pr_d, pr_t = h['totals']['present']
    sum_tbl = (
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Layer<th>Hosts<th>Counts</tr>\n'
        '<tr><td>1. Native Recompiler<td>%s<td>%d/%d active</tr>\n'
        '<tr><td>2. isel CPU Tiles<td>%s<td>%d/%d SAT</tr>\n'
        '<tr><td>3. Host OS<td>%s<td>%d/%d platforms</tr>\n'
        '<tr><td>4. GPU Presenters<td>%s<td>%d/%d active</tr>\n'
        '</table>\n'
        % (html_square_grid(rec_cells, cols=20, cell_pad=4), rec_d, rec_t,
           html_square_grid(isel_cells, cols=20, cell_pad=4), isel_d, isel_t,
           html_square_grid(os_cells, cols=20, cell_pad=4), os_d, os_t,
           html_square_grid(pres_cells, cols=20, cell_pad=4), pr_d, pr_t)
    )

    body = (
        '<h1>xspe progress: Host Targets</h1>\n%s\n'
        '<p>Auto-discovered from <code>src/rec/</code>, <code>src/isel/</code>, '
        '<code>tools/ctil/resolute/</code>, <code>src/hostisa/</code> and <code>src/present/</code> at '
        '<code>%s</code>.</p>\n%s%s'
        '<h2>1. Native Recompiler Backends (<code>src/rec/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>host<th>tier<th>modules<th>guest pairs</tr>\n%s\n</table>\n'
        '<h2>2. Instruction Selection Host Tiles (<code>src/isel/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>CPU host<th>cpuhost.cmake<th>tiles<th>vec<th>define-isel-host</tr>\n%s\n</table>\n'
        '<p><b>GPU/shader isel:</b> %s.<br><b>GRV lowerers:</b> %s.</p>\n'
        '<h2>3. Host OS Platforms (<code>tools/ctil/resolute/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS<th>resolute<th>hostisa</tr>\n%s\n</table>\n'
        '<p><b>Runtime adapters:</b> %s.</p>\n'
        '<h2>4. Host GPU Presenters (<code>src/present/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>XSPE_GPU<th>tier<th>mode<th>compute raster</tr>\n%s\n</table>'
        % (nav(), esc(stamp), legend, sum_tbl,
           '\n'.join(rec_rows), '\n'.join(isel_rows), gpu_isel, grv_list,
           '\n'.join(os_rows), adapters, '\n'.join(pres_rows))
    )
    return page('xspe progress: Host Targets', body)


def machines_pages(data, stamp, comp_labels, have_png=True):
    """Top Summary (category rollup with 1:1 system squares per category) + Body (OS layers,
    3-state OS HLE, separate WebKit category, and paginated Core Systems table, < 16 KB each)."""
    keys = list(comp_labels)
    letters = {k: comp_labels[k][0].upper() for k in keys}
    legend_comp = ', '.join('%s %s' % (letters[k], esc(comp_labels[k])) for k in keys)
    tier_label = dict(machines_mod.MATURITY_TIERS)
    cat_label = dict(machines_mod.SYSTEM_CATEGORIES)

    by_cat = {k: {t: 0 for t, _ in machines_mod.MATURITY_TIERS} for k, _ in machines_mod.SYSTEM_CATEGORIES}
    for v in data['machines'].values():
        if v['category'] in by_cat:
            by_cat[v['category']][v['tier']] += 1
    cat_rows = []
    for k, lbl in machines_mod.SYSTEM_CATEGORIES:
        d = by_cat[k]
        tot = sum(d.values())
        if not tot:
            continue
        nat = d['native_multi'] + d['native_x86']
        grid = html_square_grid(_sys_cells(data, category=k), cols=20, cell_pad=4)
        cat_rows.append('<tr><td>%s (%d)<td>%s<td>%d nat, %d interp, %d part.</tr>'
                        % (esc(lbl), tot, grid, nat, d['active_interp'], d['partial']))

    legend = html_legend([
        ('g', 'Multi-host native'),
        ('b', 'x86 native / HLE impl'),
        ('y', 'Active interp / HLE stub'),
        ('o', 'Bring-up / partial'),
        ('off', 'HLE missing'),
        ('sk', 'Skeleton / deferred'),
    ])
    cat_summary = (
        legend +
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Category<th>Machines<th>Counts</tr>\n%s\n</table>\n' % '\n'.join(cat_rows)
    )

    tier_order = {k: i for i, (k, _) in enumerate(machines_mod.MATURITY_TIERS)}
    rows = []
    for n, v in sorted(data['machines'].items(), key=lambda kv: (tier_order.get(kv[1]['tier'], 9), kv[0])):
        have = ''.join(letters[k] if v['components'].get(k) else '-' for k in keys)
        rh = ','.join(v.get('rec_hosts') or ()) or '-'
        rows.append('<tr><td>%s<td>%s<td>%s<td><code>%s</code><td><code>%s</code><td>%d/%d'
                    % (esc(n), esc(cat_label.get(v['category'], v['category'])),
                       esc(tier_label.get(v['tier'], v['tier'])), esc(rh), have,
                       sum(v['components'].values()), len(keys)))

    os_rows = []
    for oname, ov in sorted(data.get('os_layers', {}).items()):
        os_rows.append('<tr><td><code>src/os/%s</code><td>%d .lisp<td>%s'
                       % (esc(oname), ov['files'], esc(', '.join(ov['used_by']) or 'shared')))

    hle_grid = html_square_grid(_hle_cells(data), cols=30, cell_pad=4)
    funcs = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for tb in tables:
            st_cnt = tb.get('stub', 0)
            funcs.append('<tr><td>%s%s<td>%s<td align="right">%d impl, %d stub / %d<td align="right">%s<td><code>%s</code>'
                         % (esc(system), ' (%s)' % esc(', '.join(by)) if by else '', esc(tb['name']),
                            tb['done'], st_cnt, tb['total'], pc(tb['done'], tb['total']), esc(tb['source'])))

    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    def_hle_block = ''
    if def_hle['total']:
        wk_grid = html_square_grid(_webkit_cells(data), cols=30, cell_pad=4)
        wk_rows = ['<tr><td>%s<td><code>%s</code><td align="right">0 / %d (0.00%%)</tr>'
                   % (esc(sysn), esc(lib), cnt) for sysn, lib, cnt in def_hle['libs']]
        def_hle_block = (
            '<h2 id="webkit">Deferred: WebKit / Browser Engine (%d funcs, %d libs — not targeted now)</h2>\n%s'
            '<table border="1" cellpadding="2">\n<tr><th>system<th>library<th>done / total</tr>\n%s\n</table>\n'
            % (def_hle['total'], len(def_hle['libs']), wk_grid, '\n'.join(wk_rows))
        )

    hle_block = (
        '<h2 id="os">OS Layers (<code>src/os/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS layer<th>files<th>used by</tr>\n%s\n</table>\n'
        '<h2 id="hle">OS HLE (Active, game-facing)</h2>\n%s'
        '<table border="1" cellpadding="2">\n<tr><th>system<th>table<th>impl / stub / total<th>%%<th>source</tr>\n'
        '%s\n</table>\n%s'
        % ('\n'.join(os_rows) or '<tr><td colspan="3">none</td></tr>',
           hle_grid,
           '\n'.join(funcs) or '<tr><td colspan="5">none</td></tr>',
           def_hle_block)
    )

    intro = (
        '<h1>xspe progress: Core Systems &amp; OS</h1>\n%s\n'
        '<p>At <code>%s</code>. Supports 1-level and 2-level <code>src/sys/</code> layouts. Components: %s '
        '(<a href="about.html#components">how measured</a>).</p>\n%s%s'
        '<h2 id="components">Core Systems (%d machines)</h2>\n'
        % (nav(), esc(stamp), legend_comp, cat_summary, hle_block, len(data['machines']))
    )
    tbl_hdr = ('<table border="1" cellpadding="2">\n'
               '<tr><th>machine<th>category<th>maturity<th>rec hosts<th>comp<th>done</tr>\n')

    intro_b = len(intro.encode('utf-8')) + 1100
    chunks = _chunk_rows(rows, intro_b) if intro_b < PAGE_BUDGET - 2000 else [[]] + _chunk_rows(rows, 1800)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'machines.html' if i == 1 else 'machines-%d.html' % i
        pager = _pager('machines', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: Core Systems &amp; OS (page %d)</h1>\n%s\n' % (i, nav()))
        tbl = (tbl_hdr + '\n'.join(ch) + '\n</table>\n') if ch else ''
        out[fname] = page('xspe progress: Core Systems & OS', '%s%s%s%s' % (head, pager, tbl, pager))
    return out


def machines(data, stamp, comp_labels, have_png=True):
    return machines_pages(data, stamp, comp_labels, have_png)['machines.html']


def devices_pages(data, stamp, have_png=True):
    """Top Summary (category rollup with 1:1 chip squares per category) + Body (paginated chip table, < 16 KB)."""
    dv = data['devices']
    cat_rows = []
    for k in dv['categories']:
        items = dv['by_category'].get(k, [])
        wired = sum(1 for x in items if x['used_by'])
        grid = html_square_grid(_dev_cells(data, category=k), cols=20, cell_pad=4)
        cat_rows.append('<tr><td>%s (<code>%s/</code>)<td>%s<td>%d (%d wired)</tr>'
                        % (esc(devices.category_label(k)), esc(k), grid, len(items), wired))
    summary_html = (
        html_legend([('g', 'Wired into >=1 src/sys machine'), ('b', 'Standalone / unit-tested')]) +
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Category<th>Chips<th>Counts</tr>\n%s\n</table>\n' % '\n'.join(cat_rows)
    )

    rows = []
    for k in dv['categories']:
        for item in dv['by_category'].get(k, ()):
            used = ', '.join(item['used_by'][:5]) + ('...' if len(item['used_by']) > 5 else '')
            t_col = 'ok' if item.get('tested') is True else ('unverified' if item.get('tested') is False else '-')
            rows.append('<tr><td><code>%s</code><td>%s<td>%d<td>%s<td>%s<td>%s'
                        % (esc(item['id']), esc('%s/' % k), item['files'], t_col,
                           esc(used or 'standalone'), esc(item['desc'][:55])))
    intro = ('<h1>xspe progress: Shared Devices (<code>src/dev/</code>)</h1>\n%s\n'
             '<p>%d reusable hardware chips across %d categories at <code>%s</code>.</p>\n%s'
             % (nav(), dv['total'], len(dv['categories']), esc(stamp), summary_html))
    tbl_hdr = '<h2>All Shared Chips</h2>\n<table border="1" cellpadding="2">\n<tr><th>chip<th>cat<th>files<th>tests<th>wired in<th>description</tr>\n'
    chunks = _chunk_rows(rows, len(intro.encode('utf-8')) + 1100)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'devices.html' if i == 1 else 'devices-%d.html' % i
        pager = _pager('devices', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: Shared Devices (page %d)</h1>\n%s\n' % (i, nav()))
        out[fname] = page('xspe progress: Shared Devices',
                          '%s%s%s%s\n</table>\n%s' % (head, pager, tbl_hdr, '\n'.join(ch), pager))
    return out


def mame_pages(data, stamp, have_png=True):
    """Full MAME Oracle page: single unified category table with (1 sq = 1k) set grids (no duplicated
    Driver/Sets tables, no progress bars) + paginated per-category driver catalogs (< 16 KB each)."""
    md = data['mame']
    by_cat = md['by_category']
    tot_d = sum(md['status_drivers'].values())
    tot_s = sum(md['status_sets'].values())
    out = {}

    all_drvs = md.get('_drivers', [])
    cat_pages = {}
    st_rank = {'active': 0, 'ready': 1, 'missing': 2, 'skeleton': 3}
    st_short = {'active': 'Active', 'ready': 'Ready', 'missing': 'Missing', 'skeleton': 'Skeleton'}

    for ck, clabel in mame_mod.CATEGORIES:
        drvs = [e for e in all_drvs if e['c'] == ck]
        drvs.sort(key=lambda e: (st_rank.get(e['st'], 9), -e['t'], e['d']))
        rows = []
        for e in drvs:
            miss_c = set(e['miss_cpu'])
            miss_d = set(e['miss_dev'])
            cpus_s = ', '.join(('*' + c) if c in miss_c else c for c in e['cpu'][:5])
            if len(e['cpu']) > 5:
                cpus_s += ',...'
            devs_s = ', '.join(('*' + d) if d in miss_d else d for d in e['dev'][:5])
            if len(e['dev']) > 5:
                devs_s += ',...'
            st_txt = '%s (%s)' % (st_short[e['st']], e['xspe']) if e['xspe'] else st_short[e['st']]
            rows.append('<tr><td><code>%s</code><td align="right">%d (%d+%d)<td>%s<td>%s<td>%s'
                        % (esc(e['d']), e['t'], e['p'], e['cl'], esc(st_txt),
                           esc(cpus_s or '-'), esc(devs_s or '-')))
        hdr = ('<h1>MAME Oracle: %s</h1>\n%s\n'
               '<p><a href="../mame.html">Back to MAME overview</a> — %d driver families, %d sets '
               '(%d parents + %d clones). Chips marked <code>*</code> are not yet in <code>xspe</code>.</p>\n'
               % (esc(clabel), nav('../'), by_cat[ck]['drivers'], by_cat[ck]['sets'],
                  by_cat[ck]['parents'], by_cat[ck]['clones']))
        tbl_hdr = '<table border="1" cellpadding="2">\n<tr><th>driver<th>sets (P+C)<th>status<th>CPUs<th>devices</tr>\n'
        chunks = _chunk_rows(rows, len(hdr.encode('utf-8')) + 1100)
        cat_pages[ck] = len(chunks)
        for i, ch in enumerate(chunks, 1):
            rel = 'mame/%s.html' % ck if i == 1 else 'mame/%s-%d.html' % (ck, i)
            pager = _pager(ck, i, len(chunks))
            body = '%s%s%s%s\n</table>\n%s' % (hdr, pager, tbl_hdr, '\n'.join(ch), pager)
            out[rel] = page('MAME Oracle: %s (%d/%d)' % (clabel, i, len(chunks)), body, up='../../../')

    cat_rows = []
    for ck, clabel in mame_mod.CATEGORIES:
        r = by_cat[ck]
        sd = r['status_drivers']
        cat_rows.append(
            '<tr><td><a href="mame/%s.html">%s</a> (%d p.)'
            '<td align="right">%d (%d/%d/%d/%d)<td align="right">%d (%d+%d)'
            % (ck, esc(clabel), cat_pages[ck],
               r['drivers'], sd['active'], sd['ready'], sd['missing'], sd['skeleton'],
               r['sets'], r['parents'], r['clones'])
        )
    msd = md['status_drivers']
    cat_rows.append(
        '<tr><td><b>Total</b><td align="right"><b>%d (%d/%d/%d/%d)</b>'
        '<td align="right"><b>%d (%d+%d)</b>'
        % (tot_d, msd['active'], msd['ready'], msd['missing'], msd['skeleton'],
           tot_s, md['totals']['parents'], md['totals']['clones'])
    )

    active_cells = [('g', '%s (%s)' % (e['d'], e['xspe']))
                    for e in sorted(all_drvs, key=lambda x: x['d']) if e['st'] == 'active']
    active_block = (
        '<h2>Active MAME drivers in <code>xspe</code> (%d)</h2>\n%s'
        % (len(active_cells), html_square_grid(active_cells, cols=30, cell_pad=4))
        if active_cells else ''
    )

    top_cpus = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_cpus', [])[:12]) or 'none'
    top_devs = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_devs', [])[:12]) or 'none'
    legend = html_legend([('g', 'Active in xspe'), ('b', 'Ready (CPUs+chips in xspe)'),
                          ('off', 'Missing chips'), ('sk', 'MAME skeleton')])
    cat_grid = html_square_grid(_mame_cat_cells(data), cols=30, cell_pad=4)

    body = (
        '<h1>xspe progress: Full MAME Oracle Coverage</h1>\n%s\n'
        '<p><b>%d driver families</b> covering <b>%d machine sets</b> (%d parents + %d clones) from '
        '<code>%s</code>, cross-linked live against <code>xspe</code> at <code>%s</code>.</p>\n%s%s'
        '<h2>By Category</h2>\n'
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>category<th>drivers (act/rdy/miss/skel)<th>sets (P+C)</tr>\n%s\n</table>\n'
        '%s'
        '<h2>Highest-Leverage Missing Silicon (by driver count)</h2>\n'
        '<p><b>Top missing CPUs:</b> %s.<br><b>Top missing shared chips:</b> %s.</p>'
        % (nav(), tot_d, tot_s, md['totals']['parents'], md['totals']['clones'],
           esc(md.get('source', '')), esc(stamp), legend, cat_grid,
           '\n'.join(cat_rows), active_block, top_cpus, top_devs)
    )
    out['mame.html'] = page('xspe progress: Full MAME Oracle', body)
    return out


def mame_page(data, stamp, have_png=True):
    return mame_pages(data, stamp, have_png)['mame.html']


def history(points, have_png):
    """Top Summary (pure-HTML square history chart) + Body (daily log table, zero <img>, < 16 KB)."""
    legend = html_legend([('g', 'ISAs'), ('y', 'Components'), ('b', 'OS HLE')])
    chart = html_history_chart(points, max_cols=24, rows=8, cell_pad=3)
    svg_link = ('<a href="history.png">PNG</a> / <a href="history.svg">SVG</a>'
                if have_png else '<a href="history.svg">SVG</a>')
    all_rows = []
    for p in list(reversed(points))[:HISTORY_ROWS]:
        c_pair = p.get('components', p.get('machines', [0, 0]))
        f_pair = p.get('functions', [0, 0])
        cells = ''.join('<td align="right">%s<td align="right">%d/%d' % (pc(*pair), pair[0], pair[1])
                        for pair in (p['isas'], c_pair, f_pair))
        all_rows.append('<tr><td>%s<td><code>%s</code>%s</tr>' % (p['date'], p['commit'], cells))

    def render_hist(rows):
        more = (' Newest %d days shown; <a href="history.json">history.json</a> has all.' % len(rows)
                if len(points) > len(rows) else '')
        body = ('<h1>xspe progress by day</h1>\n%s\n<p>One point a day: last first-parent commit of xspe\'s main '
                '(UTC).%s (%s)</p>\n%s%s'
                '<table border="1" cellpadding="2">\n<tr><th>day<th>commit'
                '<th colspan="2">ISAs<th colspan="2">Components<th colspan="2">OS HLE</tr>\n%s\n</table>'
                % (nav(), more, svg_link, legend, chart, '\n'.join(rows)))
        return page('xspe progress by day', body)

    shown = list(all_rows)
    out = render_hist(shown)
    while len(out.encode('utf-8')) > 15800 and len(shown) > 10:
        shown.pop()
        out = render_hist(shown)
    return out


def history_missing(why):
    return page('xspe progress by day', '<h1>xspe progress by day</h1>\n%s\n<p>Not made this time: %s.</p>'
                % (nav(), esc(why)))


def about():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'about.html'), encoding='utf-8') as f:
        return page('xspe progress: what it counts', '%s\n%s' % (nav(), f.read()))
