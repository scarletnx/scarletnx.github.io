# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's pages, pure plain HTML as every page of the site (tools/check-site.py):
no CSS, no style attributes, no JavaScript, no inline SVG, strictly under 16 KB each.
The overview and all 5 category charts are rendered directly as HTML stacked bar tables
(classic bgcolor cells with clickable links and selectable text), never as images."""

import html
import os

import devices
import machines as machines_mod
import mame as mame_mod
import render

HISTORY_ROWS = 60
PAGE_BUDGET = 14800   # safely below check-site.py's 16,384-byte limit
BAR_PX = 240          # fixed HTML bar width in px (clean on desktop & mobile, no CSS)

# Flat high-contrast HTML bgcolor palette (readable on both light and dark browser defaults)
COLORS = {
    'g': '#2da44e',     # Done / Multi-host Native / Active / Full
    'b': '#0969da',     # x86 Native / Ready / Presenter / OS HLE
    'y': '#bf8700',     # Active Interpreter / Scalar isel
    'o': '#bc4c00',     # Bring-up / Partial / Headless
    'off': '#c9d1d9',   # Remaining / Missing chips / Unimplemented
    'sk': '#8b949e',    # MAME Skeleton
    'tr': '#eaeef2',    # Empty proportional track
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


def picture(name, have_png, alt, width):
    """an <img> of NAME's PNG linking to its SVG, or the SVG when there is no PNG (used for history line chart)"""
    src = name + ('.png' if have_png else '.svg')
    return '<a href="%s.svg"><img src="%s" alt="%s" width="%d"></a>' % (name, src, esc(alt), width)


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


def html_square_grid(cells, cols=28, cell_pad=5):
    """pure-HTML grid of crisp square cells ('quadradinhos') using classic <table cellpadding=N> + bgcolor.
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
    return '<table border="0" cellspacing="2" cellpadding="%d">\n%s\n</table>\n' % (cell_pad, '\n'.join(rows))


def html_waffle(segments, total_cells=50, cols=25, cell_pad=5):
    """proportional pure-HTML square-cell waffle grid (e.g. 50 squares = 2% each) for huge catalogs."""
    tot = sum(c for c, _, _ in segments)
    if tot <= 0:
        return ''
    nonzero = [(c, ck, lbl) for c, ck, lbl in segments if c > 0]
    counts = []
    used = 0
    for i, (c, ck, lbl) in enumerate(nonzero):
        n = int(round(total_cells * c / float(tot)))
        if n < 1:
            n = 1
        counts.append([n, ck, '%s: %d' % (lbl, c)])
        used += n
    # Adjust largest bucket so total squares == total_cells exactly
    while used > total_cells:
        idx = max(range(len(counts)), key=lambda j: counts[j][0])
        if counts[idx][0] <= 1:
            break
        counts[idx][0] -= 1
        used -= 1
    while used < total_cells and counts:
        idx = max(range(len(counts)), key=lambda j: counts[j][0])
        counts[idx][0] += 1
        used += 1
    cells = []
    for n, ck, tip in counts:
        cells.extend([(ck, tip)] * n)
    return html_square_grid(cells, cols=cols, cell_pad=cell_pad)


def html_bar(segments, max_scale=None, width=BAR_PX):
    """pure-HTML horizontal stacked bar using proportional pixel-width <td bgcolor=...> cells.
    SEGMENTS: list of (count, color_key, tooltip_label)."""
    tot = sum(c for c, _, _ in segments)
    scale = max_scale if max_scale is not None else (tot or 1)
    scale = max(scale, 1)
    cells = []
    used = 0
    nonzero = [(c, k, lbl) for c, k, lbl in segments if c > 0]
    for i, (cnt, ck, lbl) in enumerate(nonzero):
        rem = width - used
        if rem <= 0:
            break
        w = int(round(width * cnt / float(scale)))
        if w < 2:
            w = 2
        if i == len(nonzero) - 1 and tot >= scale:
            w = rem
        elif w > rem:
            w = rem
        cells.append('<td width="%d" bgcolor="%s" title="%s: %d">&nbsp;</td>'
                     % (w, COLORS[ck], esc(lbl), cnt))
        used += w
    if used < width:
        cells.append('<td width="%d" bgcolor="%s">&nbsp;</td>' % (width - used, COLORS['tr']))
    return '<table width="%d" cellspacing="0" cellpadding="0" border="0"><tr>%s</tr></table>' % (
        width, ''.join(cells))


def _chunk_rows(rows, overhead, budget=PAGE_BUDGET):
    """split HTML table rows into chunks whose UTF-8 byte length stays below BUDGET"""
    chunks, cur, cur_b = [], [], overhead
    for r in rows:
        rb = len(r.encode('utf-8')) + 1
        if cur and cur_b + rb > budget:
            chunks.append(cur)
            cur, cur_b = [r], overhead + rb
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


def html_scale_grid(segments, unit, cols=30, cell_pad=4, table_title=''):
    """proportional-area pure-HTML square grid where 1 square = UNIT items (showing relative scale/size).
    SEGMENTS: list of (count, color_key, label). Compact HTML (<td bgcolor=...>) with summary title on table."""
    cells = []
    for cnt, ck, _ in segments:
        if cnt <= 0:
            continue
        n = max(1, int(round(cnt / float(unit))))
        cells.extend([(ck, '')] * n)
    if not cells:
        return ''
    rows = []
    for i in range(0, len(cells), cols):
        tds = ''.join('<td bgcolor="%s">' % COLORS[ck] for ck, _ in cells[i:i + cols])
        rows.append('<tr>' + tds)
    t_attr = ' title="%s"' % esc(table_title) if table_title else ''
    return '<table border="0" cellspacing="2" cellpadding="%d"%s>\n%s\n</table>\n' % (
        cell_pad, t_attr, '\n'.join(rows))


def index(data, stamp, have_png=True, note=''):
    """Main overview: pure-HTML stacked progress bars + proportional square-cell grids ('quadradinhos')
    + explicit incomplete ISAs list linking to isa/<name>.html (zero CSS/JS/images, strictly < 16 KB)."""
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
    isel_d, isel_t = h['totals']['isel_cpu']
    os_d, os_t = h['totals']['os']
    pr_d, pr_t = h['totals']['present']
    cd, ct = t['components']
    fd, ft = t['functions']
    fs = t.get('functions_stub', [0, 0])[0]
    fu = max(0, ft - fd - fs)
    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    unv = data.get('unverified') or {'isas': [], 'machines': [], 'devices': [], 'checked': False}
    dev_tot = data['devices']['total']
    dev_cats = len(data['devices']['categories'])
    wired_devs = sum(1 for x in data['devices']['items'] if x['used_by'])
    p_full = sum(1 for x in h['present'] if x['tier'] == 'full')
    p_pres = sum(1 for x in h['present'] if x['tier'] == 'presenter')
    p_bu = sum(1 for x in h['present'] if x['tier'] == 'bringup')
    dc = data['devices']['counts']
    dev_other = sum(v for k, v in dc.items() if k not in ('audio', 'io', 'usb', 'timer', 'irq', 'storage', 'video', 'gpu'))

    # 1. Pure-HTML stacked progress bar summary table (WebKit kept in its own separate deferred category!)
    sum_rows = [
        '<tr><td><a href="isas.html">1. Guest ISAs</a> (%d)<td>%s<td><b>%.1f%%</b> (%d/%d forms)</tr>'
        % (len(data['isas']), html_bar([(id_d, 'g', 'done'), (id_t - id_d, 'off', 'left')], width=180),
           render.pct(id_d, id_t), id_d, id_t),
        '<tr><td><a href="hosts.html">2. Host Targets</a><td>%s<td><b>%d/%d</b> rec, <b>%d/%d</b> GPU, %d/%d OS</tr>'
        % (html_bar([(p_full + sum(1 for x in h['rec'] if x['tier'] == 'full') + os_d, 'g', 'full'),
                     (p_pres + sum(1 for x in h['rec'] if x['tier'] == 'active'), 'b', 'active'),
                     (p_bu, 'o', 'bring-up'),
                     (sum(1 for x in h['rec'] if x['tier'] == 'isel_only'), 'off', 'isel only')], width=180),
           rec_d, rec_t, pr_d, pr_t, os_d, os_t),
        '<tr><td><a href="machines.html">3a. Core Systems</a> (%d)<td>%s<td><b>%d</b> multi, <b>%d</b> x86 nat, %d interp, %d part.</tr>'
        % (n_sys, html_bar([(tr['native_multi'], 'g', 'multi-host native'), (tr['native_x86'], 'b', 'x86 native'),
                            (tr['active_interp'], 'y', 'active interpreter'), (tr['partial'], 'o', 'partial'),
                            (tr['skeleton'], 'sk', 'skeleton')], width=180),
           tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial']),
        '<tr><td><a href="machines.html#components">3b. Components</a><td>%s<td><b>%.1f%%</b> (%d/%d checks)</tr>'
        % (html_bar([(cd, 'g', 'present'), (ct - cd, 'off', 'absent')], width=180),
           render.pct(cd, ct), cd, ct),
        '<tr><td><a href="machines.html#hle">3c. OS HLE (Active)</a><td>%s<td><b>%.1f%%</b> (%d impl, %d stub / %d)</tr>'
        % (html_bar([(fd, 'b', 'implemented'), (fs, 'y', 'stub / unverified'), (fu, 'off', 'missing')], width=180),
           render.pct(fd, ft), fd, fs, ft),
    ]
    if def_hle['total']:
        def_done_sum = sum(tb.get('deferred_done', 0) for ts in data['functions'].values() for tb in ts)
        sum_rows.append(
            '<tr><td><a href="machines.html#webkit">3d. Deferred: WebKit / Browser</a><td>%s'
            '<td><b>%.1f%%</b> (%d/%d funcs, %d libs — not targeted now)</tr>'
            % (html_bar([(def_done_sum, 'b', 'implemented'), (def_hle['total'] - def_done_sum, 'sk', 'deferred')], width=180),
               render.pct(def_done_sum, def_hle['total']), def_done_sum, def_hle['total'], len(def_hle['libs']))
        )
    sum_rows += [
        '<tr><td><a href="devices.html">4. Shared Devices</a> (%d)<td>%s<td><b>%d chips</b> (%d wired, %d cats)</tr>'
        % (dev_tot, html_bar([(dc.get('audio', 0), 'g', 'audio'), (dc.get('io', 0) + dc.get('usb', 0), 'b', 'io/usb'),
                              (dc.get('timer', 0) + dc.get('irq', 0), 'y', 'timer/irq'), (dc.get('storage', 0), 'o', 'storage'),
                              (dc.get('video', 0) + dc.get('gpu', 0), 'off', 'video'), (dev_other, 'sk', 'other')], width=180),
           dev_tot, wired_devs, dev_cats),
        '<tr><td><a href="mame.html">5. MAME Oracle</a><td>%s<td><b>%d</b> act., <b>%d</b> ready / %d drvs (%d sets)</tr>'
        % (html_bar([(msd['active'], 'g', 'active'), (msd['ready'], 'b', 'ready'),
                     (msd['missing'], 'off', 'missing'), (msd['skeleton'], 'sk', 'skeleton')], width=180),
           msd['active'], msd['ready'], m_drv_tot, m_set_tot),
    ]

    # 2. Proportional square-cell overview grids ('quadradinhos' showing relative sizes!)
    host_cells = []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        ck = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'active' else 'off')
        host_cells.append((ck, 'rec:%s' % x['id']))
    for x in h['resolute']['os']:
        host_cells.append(('g', 'os:%s' % x['id']))
    for x in h['present']:
        ck = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'presenter' else 'o')
        host_cells.append((ck, 'gpu:%s' % x['id']))

    tier_color = {'native_multi': 'g', 'native_x86': 'b', 'active_interp': 'y', 'partial': 'o', 'skeleton': 'sk'}
    tier_order = {k: i for i, (k, _) in enumerate(machines_mod.MATURITY_TIERS)}
    sys_cells = []
    for n, v in sorted(data['machines'].items(), key=lambda kv: (tier_order.get(kv[1]['tier'], 9), kv[0])):
        sys_cells.append((tier_color.get(v['tier'], 'off'), n))

    dev_cells = []
    for k in data['devices']['categories']:
        for item in data['devices']['by_category'].get(k, ()):
            dev_cells.append(('g' if item['used_by'] else 'b', item['id']))

    def_hle_html = ''
    if unv.get('checked'):
        def_hle_html = ('<p><b>Unverified (no standalone <code>tests/&lt;area&gt;/</code>):</b> '
                        '%d ISAs, %d machines, %d devices.</p>\n'
                        % (len(unv['isas']), len(unv['machines']), len(unv['devices'])))

    def build_grids(title_mode='all', unit=1000):
        def prep(cells, keep):
            return cells if keep else [(ck, '') for ck, _ in cells]
        isa_grid = html_scale_grid(
            [(id_d, 'g', 'with semantics'), (id_t - id_d, 'off', 'remaining')],
            unit=unit, cols=30, cell_pad=4,
            table_title='Guest ISAs: %d/%d forms (1 sq = %d forms)' % (id_d, id_t, unit),
        )
        hle_grid = html_scale_grid(
            [(fd, 'b', 'implemented'), (fs, 'y', 'stub / unverified'), (fu, 'off', 'missing')],
            unit=unit, cols=30, cell_pad=4,
            table_title='Active OS HLE: %d impl, %d stub, %d missing (1 sq = %d funcs; WebKit deferred)' % (fd, fs, fu, unit),
        )
        mame_grid = html_scale_grid(
            [(mss['active'], 'g', 'active sets'), (mss['ready'], 'b', 'ready sets'),
             (mss['missing'], 'off', 'missing chips'), (mss['skeleton'], 'sk', 'MAME skeleton')],
            unit=unit, cols=30, cell_pad=4,
            table_title='MAME Oracle: %d active, %d ready, %d missing, %d skel sets (1 sq = %d sets)'
                        % (mss['active'], mss['ready'], mss['missing'], mss['skeleton'], unit),
        )
        keep_host = title_mode in ('all', 'sys')
        keep_sys = title_mode in ('all', 'sys')
        keep_dev = title_mode == 'all'
        return (
            '<h2>Relative size map (proportional squares)</h2>\n'
            '<p><b>1. <a href="isas.html">Guest ISAs</a></b> (%d/%d forms, 1 sq = %d forms):</p>\n%s'
            '<p><b>2. <a href="hosts.html">Host Targets</a></b> (%d: %d rec, %d OS, %d GPU; 1 sq = 1 host):</p>\n%s'
            '<p><b>3a. <a href="machines.html">Core Systems</a></b> (%d: %d multi, %d x86 nat, %d interp, %d part.; 1 sq = 1 machine):</p>\n%s'
            '<p><b>3c. <a href="machines.html#hle">OS HLE</a></b> (%d impl, %d stub / %d; 1 sq = %d funcs):</p>\n%s'
            '<p><b>4. <a href="devices.html">Shared Devices</a></b> (%d chips; 1 sq = 1 chip):</p>\n%s'
            '<p><b>5. <a href="mame.html">MAME Oracle</a></b> (%d sets / %d drivers; 1 sq = %d sets):</p>\n%s'
            % (id_d, id_t, unit, isa_grid,
               len(host_cells), len(h['rec']), len(h['resolute']['os']), len(h['present']),
               html_square_grid(prep(host_cells, keep_host), cols=30, cell_pad=4),
               len(sys_cells), tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial'],
               html_square_grid(prep(sys_cells, keep_sys), cols=30, cell_pad=4),
               fd, fs, ft, unit, hle_grid,
               len(dev_cells), html_square_grid(prep(dev_cells, keep_dev), cols=30, cell_pad=4),
               m_set_tot, m_drv_tot, unit, mame_grid)
        )

    # 3. Explicitly list incomplete ISAs (< 100%) right on index.html linking to isa/<name>.html
    incomplete = sorted(((v['total'] - v['done'], n, v) for n, v in data['isas'].items()
                         if v['total'] > 0 and v['done'] < v['total']),
                        key=lambda x: (-x[0], x[1]))
    n_full_isas = len(data['isas']) - len(incomplete)
    if incomplete:
        inc_rows = []
        for rem, n, v in incomplete[:15]:
            inc_rows.append('<tr><td><a href="isa/%s.html"><code>%s</code></a> (%s)'
                            '<td align="right">%d/%d<td align="right">-%d<td align="right">%s</tr>'
                            % (esc(n), esc(n), esc(v['kind']), v['done'], v['total'], rem,
                               pc(v['done'], v['total'])))
        inc_block = (
            '<h2>ISAs with remaining instructions (%d of %d; %d at 100%%)</h2>\n'
            '<p>Click an ISA for its instruction groups and exact remaining instruction names (<a href="isas.html">all ISAs</a>).</p>\n'
            '<table border="1" cellpadding="2" cellspacing="0">\n'
            '<tr><th>ISA<th>done/total<th>left<th>%%</tr>\n%s\n</table>\n'
            % (len(incomplete), len(data['isas']), n_full_isas, '\n'.join(inc_rows))
        )
    else:
        inc_block = '<p>All %d ISAs in <code>src/isa/</code> are at 100%% (<a href="isas.html">full list</a>).</p>\n' % len(data['isas'])

    multi_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                           if v['tier'] == 'native_multi') or 'none'
    x86_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                         if v['tier'] == 'native_x86') or 'none'

    legend = html_legend([
        ('g', 'Done / Multi-host Native / Active / Wired'),
        ('b', 'x86 Native / Ready / Presenter / HLE Impl'),
        ('y', 'Active Interp / HLE Stub-Unverified'),
        ('o', 'Bring-up / Partial'),
        ('off', 'Remaining / Missing'),
        ('sk', 'Skeleton'),
    ])

    def assemble(grids_html):
        return (
            '<h1>xspe progress</h1>\n'
            '<p>Measured live from <a href="https://github.com/scarletnx/xspe">xspe</a> at <code>%s</code> '
            'by <code>tools/gen-progress.py</code> (<a href="about.html">what it counts</a>, '
            '<a href="progress.json">progress.json</a>).</p>\n'
            '%s\n%s'
            '<table border="1" cellpadding="2" cellspacing="0">\n'
            '<tr><th>Layer<th>Progress<th>Counts</tr>\n%s\n</table>\n'
            '%s%s%s'
            '<p><b>Native recomp (%d/%d machines):</b> multi-host (<code>x86</code>+<code>a64</code>+<code>i386</code>): %s; '
            '<code>x86</code>/<code>i386</code>: %s. Others run on the interpreter.</p>\n'
            '<p><b>Detail cell map:</b> <a href="detail.png">detail.png</a> (<a href="detail.svg">SVG</a>) — '
            'every ISA group and OS HLE library at 1 cell per form. <a href="history.html">Daily history</a>.</p>\n%s'
            % (esc(stamp), nav(), legend, '\n'.join(sum_rows), def_hle_html, grids_html, inc_block,
               n_nat, n_sys, multi_list, x86_list,
               '' if have_png else '<p>No PNG this time: %s.</p>\n' % esc(note or 'no rsvg-convert where it was made'))
        )

    for title_mode, unit in (('all', 1000), ('sys', 1000), ('none', 1000), ('none', 2000)):
        out_html = page('xspe progress', assemble(build_grids(title_mode=title_mode, unit=unit)))
        if len(out_html.encode('utf-8')) <= 15900:
            break
    return out_html


def isa_detail_pages(data, stamp):
    """returns {relpath: html} for isa/<name>[-N].html for every incomplete ISA (< 100%),
    explicitly showing its instruction groups (done/total + bar) and every remaining instruction name."""
    out = {}
    for n, v in sorted(data['isas'].items()):
        if not (v['total'] > 0 and v['done'] < v['total']):
            continue
        rem = v['total'] - v['done']
        groups = v.get('groups') or {}
        grp_rows = []
        for g, (gd, gt) in sorted(groups.items(), key=lambda kv: (-(kv[1][1] - kv[1][0]), kv[0])):
            if gt <= 0:
                continue
            bar = html_bar([(gd, 'g', 'done'), (gt - gd, 'off', 'remaining')], width=160)
            grp_rows.append('<tr><td>%s<td>%s<td align="right">%d/%d (-%d, %s)</tr>'
                            % (esc(g or '(all)'), bar, gd, gt, gt - gd, pc(gd, gt)))
        note_html = '<p><b>Note:</b> %s.</p>\n' % esc(v['note']) if v.get('note') else ''
        base_intro = (
            '<h1>xspe progress: ISA <code>%s</code> (%s)</h1>\n%s\n'
            '<p><a href="../isas.html">All ISAs</a> | <a href="../../xspe/">xspe models</a> — '
            'at <code>%s</code>: <b>%d / %d</b> forms with semantics (<b>%s</b>), '
            '<b>%d remaining</b>.</p>\n%s'
            % (esc(n), esc(v['kind']), nav('../'), esc(stamp), v['done'], v['total'],
               pc(v['done'], v['total']), rem, note_html)
        )
        todo = list(v.get('todo') or [])
        # Group todo items into compact rows of 6 codes so pagination stays crisp & < 16 KB
        todo_rows = []
        for i in range(0, len(todo), 6):
            todo_rows.append('<tr><td>' + '</td><td>'.join('<code>%s</code>' % esc(x) for x in todo[i:i + 6]) + '</td></tr>')

        grp_hdr = (
            '<h2>Instruction groups (%d)</h2>\n'
            '<table border="1" cellpadding="2" cellspacing="0">\n'
            '<tr><th>group<th>coverage<th>done / total</tr>\n'
            % len(grp_rows)
        )
        todo_hdr = '<h2>Remaining instructions (%d)</h2>\n<table border="1" cellpadding="2">\n' % len(todo)

        # Pack BOTH grp_rows and todo_rows cleanly across pages so even 100+ groups (e.g. dx12) stay < 16 KB
        pages_spec = []   # list of (grp_slice, todo_slice)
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
    """returns {filename: html} for isas.html (pure-HTML kind chart + paginated ISA table + notes, < 16 KB each)"""
    by_kind = {'cpu': [0, 0, 0], 'gpu': [0, 0, 0], 'dsp': [0, 0, 0], 'vm': [0, 0, 0], 'api': [0, 0, 0]}
    kind_labels = (('cpu', 'CPUs'), ('gpu', 'GPUs'), ('dsp', 'DSPs & TPUs'),
                   ('vm', 'VMs & Bytecodes'), ('api', 'Graphics & Compute APIs'))
    for v in data['isas'].values():
        k = v['kind'] if v['kind'] in by_kind else 'cpu'
        by_kind[k][0] += v['done']
        by_kind[k][1] += v['total']
        by_kind[k][2] += 1

    chart_rows = []
    for k, lbl in kind_labels:
        d, tot, cnt = by_kind[k]
        if cnt:
            chart_rows.append('<tr><td>%s (%d)<td>%s<td>%.1f%% (%d / %d)</tr>'
                              % (esc(lbl), cnt, html_bar([(d, 'g', 'done'), (tot - d, 'off', 'todo')]),
                                 render.pct(d, tot), d, tot))
    id_d, id_t = data['totals']['isas']
    chart_html = (
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Kind<th>Semantics (%s)<th>Done / Total</tr>\n%s\n</table>\n'
        % (pc(id_d, id_t), '\n'.join(chart_rows))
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
             '<p>%d ISAs in <code>src/isa/</code> at <code>%s</code>: forms with semantics vs declared forms '
             '(<code>rule</code> = explicit table rule, <code>auto</code> = AST auto-discovered). '
             'Click any incomplete ISA to see its instruction groups and exact remaining instruction names.</p>\n%s'
             % (nav(), len(data['isas']), esc(stamp), chart_html))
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
    """Host Targets page with inline pure-HTML bars across all 4 host layers (no images)."""
    h = data['hosts']
    max_g = max([len(x['guests']) for x in h['rec']] + [1])
    rec_rows = []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        cls = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'active' else 'off')
        g_cnt = len(x['guests'])
        bar = html_bar([(g_cnt, cls, x['tier'])] if g_cnt else [], max_scale=max_g, width=180)
        caps = ', '.join(k for k in ('emit', 'gen', 'vec', 'space') if x[k]) or 'none'
        rec_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%s<td>%d (%s)'
                        % (esc(x['id']), esc(x['tier']), bar, esc(caps), g_cnt,
                           esc(', '.join(x['guests']) or '-')))

    isel_rows = []
    for x in h['isel']['cpu']:
        isel_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%s<td>%s'
                         % (esc(x['id']), 'yes' if x['cpuhost'] else '-',
                            'SAT' if x['sat_host'] else 'scalar',
                            'yes' if x['vec'] else '-',
                            esc(', '.join(x['tags']) or '-')))
    gpu_isel = ', '.join('<code>%s</code>%s' % (esc(x['id']), ' (SAT)' if x['sat_host'] else '')
                         for x in h['isel']['gpu']) or 'none'
    grv_list = ', '.join('<code>%s</code>' % esc(x['id']) for x in h['isel']['grv']) or 'none'

    max_f = max([x['files'] for x in h['resolute']['os']] + [1])
    os_rows = []
    for x in h['resolute']['os']:
        bar = html_bar([(x['files'] or 1, 'g', 'resolute files')], max_scale=max_f, width=180)
        os_rows.append('<tr><td><code>%s</code><td>%s<td>%d files<td>%s'
                       % (esc(x['id']), bar, x['files'], 'yes' if x['hostisa'] else '-'))
    adapters = ', '.join('<code>%s</code>' % esc(x['id']) for x in h['resolute']['adapters']) or 'none'

    p_full = [x['id'] for x in h['present'] if x['tier'] == 'full']
    p_pres = [x['id'] for x in h['present'] if x['tier'] == 'presenter']
    p_bu = [x['id'] for x in h['present'] if x['tier'] == 'bringup']
    pres_bar = html_bar([(len(p_full), 'g', 'full + raster'), (len(p_pres), 'b', 'presenter'),
                         (len(p_bu), 'o', 'bring-up')])
    pres_rows = []
    for x in h['present']:
        pres_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%s'
                         % (esc(x['id']), esc(x['tier']),
                            'raw' if x['raw'] else 'API',
                            'yes' if x['raster'] else '-'))

    legend = html_legend([
        ('g', 'Full Native / Full+Raster'),
        ('b', 'Active Native / Presenter'),
        ('o', 'Bring-up'),
        ('off', 'isel only'),
    ])

    body = (
        '<h1>xspe progress: Host Targets</h1>\n%s\n'
        '<p>Auto-discovered from <code>src/rec/</code>, <code>src/isel/</code>, '
        '<code>tools/ctil/resolute/</code>, <code>src/hostisa/</code> and <code>src/present/</code> at '
        '<code>%s</code>, separate from guest ISAs.</p>\n%s'
        '<h2>1. Native Recompiler Backends (<code>src/rec/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>host<th>tier<th>coverage<th>modules<th>guest pairs</tr>\n%s\n</table>\n'
        '<h2>2. Instruction Selection Host Tiles (<code>src/isel/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>CPU host<th>cpuhost.cmake<th>tiles<th>vec<th>define-isel-host</tr>\n%s\n</table>\n'
        '<p><b>GPU/shader isel:</b> %s.<br><b>GRV lowerers:</b> %s.</p>\n'
        '<h2>3. Host OS Platforms (<code>tools/ctil/resolute/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS<th>coverage<th>resolute<th>hostisa</tr>\n%s\n</table>\n'
        '<p><b>Runtime adapters:</b> %s.</p>\n'
        '<h2>4. Host GPU Presenters (<code>src/present/</code>)</h2>\n'
        '<p>%s %d full+raster, %d presenter, %d bring-up.</p>\n'
        '<table border="1" cellpadding="2">\n<tr><th>XSPE_GPU<th>tier<th>mode<th>compute raster</tr>\n%s\n</table>'
        % (nav(), esc(stamp), legend,
           '\n'.join(rec_rows), '\n'.join(isel_rows), gpu_isel, grv_list,
           '\n'.join(os_rows), adapters,
           pres_bar, len(p_full), len(p_pres), len(p_bu), '\n'.join(pres_rows))
    )
    return page('xspe progress: Host Targets', body)


def machines_pages(data, stamp, comp_labels, have_png=True):
    """Core Systems & OS Layers with pure-HTML category & HLE stacked bar charts (auto-paginated, < 16 KB each)."""
    keys = list(comp_labels)
    letters = {k: comp_labels[k][0].upper() for k in keys}
    legend_comp = ', '.join('%s %s' % (letters[k], esc(comp_labels[k])) for k in keys)
    tier_label = dict(machines_mod.MATURITY_TIERS)
    cat_label = dict(machines_mod.SYSTEM_CATEGORIES)

    # Pure-HTML category maturity chart
    by_cat = {k: {t: 0 for t, _ in machines_mod.MATURITY_TIERS} for k, _ in machines_mod.SYSTEM_CATEGORIES}
    for v in data['machines'].values():
        if v['category'] in by_cat:
            by_cat[v['category']][v['tier']] += 1
    max_c = max([sum(d.values()) for d in by_cat.values()] + [1])
    cat_chart_rows = []
    for k, lbl in machines_mod.SYSTEM_CATEGORIES:
        d = by_cat[k]
        tot = sum(d.values())
        if not tot:
            continue
        nat = d['native_multi'] + d['native_x86']
        bar = html_bar([
            (d['native_multi'], 'g', 'multi-host native'),
            (d['native_x86'], 'b', 'x86 native'),
            (d['active_interp'], 'y', 'active interpreter'),
            (d['partial'], 'o', 'bring-up / headless'),
            (d['skeleton'], 'sk', 'skeleton'),
        ], max_scale=max_c)
        cat_chart_rows.append('<tr><td>%s<td>%s<td>%d (%d native, %d interp, %d partial)</tr>'
                              % (esc(lbl), bar, tot, nat, d['active_interp'], d['partial']))

    cat_chart = (
        html_legend([('g', 'Multi-host native'), ('b', 'x86 native'), ('y', 'Active interpreter'),
                     ('o', 'Bring-up / headless'), ('sk', 'Skeleton')]) +
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Category<th>Maturity<th>Counts</tr>\n%s\n</table>\n' % '\n'.join(cat_chart_rows)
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

    funcs = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for tb in tables:
            st_cnt = tb.get('stub', 0)
            un_cnt = max(0, tb['total'] - tb['done'] - st_cnt)
            bar = html_bar([(tb['done'], 'b', 'implemented'), (st_cnt, 'y', 'stub / unverified'),
                            (un_cnt, 'off', 'missing')], width=150)
            funcs.append('<tr><td>%s%s<td>%s<td>%s<td>%d impl, %d stub / %d (%s)<td><code>%s</code>'
                         % (esc(system), ' (%s)' % esc(', '.join(by)) if by else '', esc(tb['name']),
                            bar, tb['done'], st_cnt, tb['total'], pc(tb['done'], tb['total']), esc(tb['source'])))

    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    def_hle_block = ''
    if def_hle['total']:
        wk_rows = []
        for sysn, lib, cnt in def_hle['libs']:
            wk_rows.append('<tr><td>%s<td><code>%s</code><td>%s<td align="right">0 / %d (0.00%%)</tr>'
                           % (esc(sysn), esc(lib), html_bar([(cnt, 'sk', 'deferred')], width=150), cnt))
        def_hle_block = (
            '<h2 id="webkit">Deferred: WebKit / Browser Engine (%d funcs, %d libs — not targeted now)</h2>\n'
            '<p>Tracked in its own separate category so browser-engine libraries do not inflate active OS HLE.</p>\n'
            '<table border="1" cellpadding="2">\n<tr><th>system<th>library<th>status<th>done / total</tr>\n%s\n</table>\n'
            % (def_hle['total'], len(def_hle['libs']), '\n'.join(wk_rows))
        )

    hle_block = (
        '<h2 id="os">OS Layers (<code>src/os/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS layer<th>files<th>used by</tr>\n%s\n</table>\n'
        '<h2 id="hle">OS HLE (Active, game-facing — impl vs stub/unverified vs missing)</h2>\n'
        '<p>Blue = real handler, Amber = stub / trivial <code>rc-ok</code> / <code>defhle-todo</code> (unverified), '
        'Grey = unimplemented.</p>\n'
        '<table border="1" cellpadding="2">\n<tr><th>system<th>table<th>coverage<th>impl / stub / total<th>source</tr>\n'
        '%s\n</table>\n%s'
        % ('\n'.join(os_rows) or '<tr><td colspan="3">none</td></tr>',
           '\n'.join(funcs) or '<tr><td colspan="5">none</td></tr>',
           def_hle_block)
    )

    intro = (
        '<h1>xspe progress: Core Systems &amp; OS</h1>\n%s\n'
        '<p>At <code>%s</code>. Supports 1-level (<code>src/sys/&lt;board&gt;/</code>) and 2-level '
        '(<code>src/sys/&lt;family&gt;/&lt;board&gt;/</code>) layouts. Components: %s '
        '(<a href="about.html#components">how each is measured</a>).</p>\n%s%s'
        '<h2 id="components">Core Systems (%d machines)</h2>\n'
        % (nav(), esc(stamp), legend_comp, cat_chart, hle_block, len(data['machines']))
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
    """Shared Devices page with pure-HTML category bar chart + chip table (auto-paginated, < 16 KB each)."""
    dv = data['devices']
    max_n = max([dv['counts'].get(k, 0) for k in dv['categories']] + [1])
    cat_rows = []
    for k in dv['categories']:
        items = dv['by_category'].get(k, [])
        wired = sum(1 for x in items if x['used_by'])
        bar = html_bar([(wired, 'g', 'wired in src/sys'), (len(items) - wired, 'b', 'standalone')],
                       max_scale=max_n)
        cat_rows.append('<tr><td>%s (<code>%s/</code>)<td>%s<td>%d chip%s (%d wired)</tr>'
                        % (esc(devices.category_label(k)), esc(k), bar, len(items),
                           '' if len(items) == 1 else 's', wired))
    chart_html = (
        html_legend([('g', 'Wired into >=1 src/sys machine'), ('b', 'Implemented & unit-tested')]) +
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>Category<th>Chips<th>Counts</tr>\n%s\n</table>\n' % '\n'.join(cat_rows)
    )

    rows = []
    for k in dv['categories']:
        label = devices.category_label(k)
        for item in dv['by_category'].get(k, ()):
            used = ', '.join(item['used_by'][:5]) + ('...' if len(item['used_by']) > 5 else '')
            t_col = 'ok' if item.get('tested') is True else ('unverified' if item.get('tested') is False else '-')
            rows.append('<tr><td><code>%s</code><td>%s<td>%d<td>%s<td>%s<td>%s'
                        % (esc(item['id']), esc('%s/' % k), item['files'], t_col,
                           esc(used or 'standalone'), esc(item['desc'][:55])))
    intro = ('<h1>xspe progress: Shared Devices (<code>src/dev/</code>)</h1>\n%s\n'
             '<p>%d reusable hardware chips across %d categories at <code>%s</code> '
             '(1-level <code>src/dev/&lt;chip&gt;/</code> &amp; 2-level '
             '<code>src/dev/&lt;category&gt;/&lt;chip&gt;/</code>).</p>\n%s'
             % (nav(), dv['total'], len(dv['categories']), esc(stamp), chart_html))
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
    """Full MAME Oracle page with pure-HTML category bar charts + paginated driver catalogs (< 16 KB each)."""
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

    max_d = max([r['drivers'] for r in by_cat.values()] + [1])
    max_s = max([r['sets'] for r in by_cat.values()] + [1])
    cat_rows = []
    set_rows = []
    for ck, clabel in mame_mod.CATEGORIES:
        r = by_cat[ck]
        sd = r['status_drivers']
        ss = r['status_sets']
        dbar = html_bar([(sd['active'], 'g', 'active'), (sd['ready'], 'b', 'ready'),
                         (sd['missing'], 'off', 'missing'), (sd['skeleton'], 'sk', 'skeleton')],
                        max_scale=max_d, width=180)
        sbar = html_bar([(ss['active'], 'g', 'active'), (ss['ready'], 'b', 'ready'),
                         (ss['missing'], 'off', 'missing'), (ss['skeleton'], 'sk', 'skeleton')],
                        max_scale=max_s, width=180)
        cat_rows.append(
            '<tr><td><a href="mame/%s.html">%s</a> (%d p.)<td>%s<td align="right">%d'
            '<td align="right">%d<td align="right">%d<td align="right">%d<td align="right">%d'
            % (ck, esc(clabel), cat_pages[ck], dbar, r['drivers'],
               sd['active'], sd['ready'], sd['missing'], sd['skeleton'])
        )
        set_rows.append(
            '<tr><td><a href="mame/%s.html">%s</a><td>%s<td align="right">%d (%d+%d)'
            '<td align="right">%d<td align="right">%d'
            % (ck, esc(clabel), sbar, r['sets'], r['parents'], r['clones'], ss['active'], ss['ready'])
        )
    cat_rows.append(
        '<tr><td><b>Total</b><td>%s<td align="right"><b>%d</b><td align="right"><b>%d</b>'
        '<td align="right"><b>%d</b><td align="right"><b>%d</b><td align="right"><b>%d</b>'
        % (html_bar([(md['status_drivers']['active'], 'g', 'active'), (md['status_drivers']['ready'], 'b', 'ready'),
                     (md['status_drivers']['missing'], 'off', 'missing'), (md['status_drivers']['skeleton'], 'sk', 'skeleton')],
                    width=180),
           tot_d, md['status_drivers']['active'], md['status_drivers']['ready'],
           md['status_drivers']['missing'], md['status_drivers']['skeleton'])
    )
    set_rows.append(
        '<tr><td><b>Total</b><td>%s<td align="right"><b>%d (%d+%d)</b><td align="right"><b>%d</b><td align="right"><b>%d</b>'
        % (html_bar([(md['status_sets']['active'], 'g', 'active'), (md['status_sets']['ready'], 'b', 'ready'),
                     (md['status_sets']['missing'], 'off', 'missing'), (md['status_sets']['skeleton'], 'sk', 'skeleton')],
                    width=180),
           tot_s, md['totals']['parents'], md['totals']['clones'],
           md['status_sets']['active'], md['status_sets']['ready'])
    )

    top_cpus = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_cpus', [])[:12]) or 'none'
    top_devs = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_devs', [])[:12]) or 'none'
    legend = html_legend([('g', 'Active in xspe'), ('b', 'Ready (all CPUs + tracked chips in xspe)'),
                          ('off', 'Missing chips'), ('sk', 'MAME skeleton')])

    body = (
        '<h1>xspe progress: Full MAME Oracle Coverage</h1>\n%s\n'
        '<p><b>%d driver families</b> covering <b>%d machine sets</b> (%d parents + %d clones) from '
        '<code>%s</code>, cross-linked live against <code>xspe</code> at <code>%s</code>. '
        'Click any category to browse every driver family.</p>\n%s'
        '<h2>By Driver Family (%d drivers)</h2>\n'
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>category<th>coverage<th>drivers<th>active<th>ready<th>missing<th>skeleton</tr>\n%s\n</table>\n'
        '<h2>By Machine Sets (%d sets)</h2>\n'
        '<table border="1" cellpadding="2" cellspacing="0">\n'
        '<tr><th>category<th>coverage<th>sets (P+C)<th>active<th>ready</tr>\n%s\n</table>\n'
        '<h2>Highest-Leverage Missing Silicon (by driver count)</h2>\n'
        '<p><b>Top missing CPUs:</b> %s.<br><b>Top missing shared chips:</b> %s.</p>'
        % (nav(), tot_d, tot_s, md['totals']['parents'], md['totals']['clones'],
           esc(md.get('source', '')), esc(stamp), legend,
           tot_d, '\n'.join(cat_rows), tot_s, '\n'.join(set_rows), top_cpus, top_devs)
    )
    out['mame.html'] = page('xspe progress: Full MAME Oracle', body)
    return out


def mame_page(data, stamp, have_png=True):
    return mame_pages(data, stamp, have_png)['mame.html']


def history(points, have_png):
    rows = []
    for p in list(reversed(points))[:HISTORY_ROWS]:
        c_pair = p.get('components', p.get('machines', [0, 0]))
        f_pair = p.get('functions', [0, 0])
        cells = ''.join('<td align="right">%s</td><td align="right">%d/%d</td>' % (pc(*pair), pair[0], pair[1])
                        for pair in (p['isas'], c_pair, f_pair))
        rows.append('<tr><td>%s</td><td><code>%s</code></td>%s</tr>' % (p['date'], p['commit'], cells))
    more = (' The table has the newest %d days; <a href="history.json">history.json</a> has them all.' % HISTORY_ROWS
            if len(points) > HISTORY_ROWS else '')
    body = ('<h1>xspe progress by day</h1>\n%s\n<p>One point a day: the last first-parent commit of xspe\'s main that '
            'day (UTC), measured with ISAs, core hardware components and OS HLE functions separated.%s</p>\n'
            '<p>%s</p>\n<table border="1" cellpadding="2">\n<tr><th>day</th><th>commit</th>'
            '<th colspan="2">ISAs</th><th colspan="2">Components</th><th colspan="2">OS HLE</th></tr>\n%s\n</table>'
            % (nav(), more, picture('history', have_png, 'ISAs, hardware components and OS HLE percent by day', 960),
               '\n'.join(rows)))
    return page('xspe progress by day', body)


def history_missing(why):
    return page('xspe progress by day', '<h1>xspe progress by day</h1>\n%s\n<p>Not made this time: %s.</p>'
                % (nav(), esc(why)))


def about():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'about.html'), encoding='utf-8') as f:
        return page('xspe progress: what it counts', '%s\n%s' % (nav(), f.read()))
