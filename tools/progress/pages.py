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


def index(data, stamp, have_png=True, note=''):
    """Main overview: pure-HTML stacked bar charts for all 5 layers directly in the page (no images)."""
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
    dev_tot = data['devices']['total']
    dev_cats = len(data['devices']['categories'])

    p_full = sum(1 for x in h['present'] if x['tier'] == 'full')
    p_pres = sum(1 for x in h['present'] if x['tier'] == 'presenter')
    p_bu = sum(1 for x in h['present'] if x['tier'] == 'bringup')
    dc = data['devices']['counts']
    dev_other = sum(v for k, v in dc.items() if k not in ('audio', 'io', 'usb', 'timer', 'irq', 'storage', 'video', 'gpu'))

    rows = [
        '<tr><th colspan="3" align="left"><a href="isas.html">1. Guest ISAs</a> (<code>src/isa/</code>, %d ISAs)</th></tr>'
        % len(data['isas']),
        '<tr><td>Instruction semantics<td>%s<td><b>%.1f%%</b> (%d / %d forms)</tr>'
        % (html_bar([(id_d, 'g', 'with semantics'), (id_t - id_d, 'off', 'remaining')]),
           render.pct(id_d, id_t), id_d, id_t),

        '<tr><th colspan="3" align="left"><a href="hosts.html">2. Host Targets</a> (4 layers)</th></tr>',
        '<tr><td>Native recomp (<code>src/rec</code>)<td>%s<td><b>%d / %d</b> CPU hosts (%s)</tr>'
        % (html_bar([
            (sum(1 for x in h['rec'] if x['tier'] == 'full'), 'g', 'full native'),
            (sum(1 for x in h['rec'] if x['tier'] == 'active'), 'b', 'active native'),
            (sum(1 for x in h['rec'] if x['tier'] == 'isel_only'), 'off', 'isel only'),
        ]), rec_d, rec_t, esc(', '.join(x['id'] for x in h['rec'] if x['tier'] != 'isel_only') or 'none')),
        '<tr><td><code>isel</code> host tiles (CPU)<td>%s<td>%d SAT + %d scalar (%d total)</tr>'
        % (html_bar([(isel_d, 'g', 'SAT host'), (isel_t - isel_d, 'y', 'scalar tiles')]),
           isel_d, isel_t - isel_d, isel_t),
        '<tr><td>Host OS (<code>resolute</code>)<td>%s<td><b>%d / %d</b> (%s)</tr>'
        % (html_bar([(os_d, 'g', 'active'), (max(0, os_t - os_d), 'off', 'todo')]),
           os_d, os_t, esc(', '.join(x['id'] for x in h['resolute']['os']))),
        '<tr><td>GPU presenters (<code>present</code>)<td>%s<td><b>%d / %d</b> active (%d full+raster, %d pres., %d bring-up)</tr>'
        % (html_bar([(p_full, 'g', 'full + raster'), (p_pres, 'b', 'presenter'), (p_bu, 'o', 'bring-up')]),
           pr_d, pr_t, p_full, p_pres, p_bu),

        '<tr><th colspan="3" align="left"><a href="machines.html">3. Core Systems</a> (<code>src/sys/</code> + <code>src/os/</code>, %d machines, %d OS layer%s) vs OS HLE</th></tr>'
        % (n_sys, len(data['os_layers']), '' if len(data['os_layers']) == 1 else 's'),
        '<tr><td>Machines by maturity<td>%s<td><b>%d</b> multi-nat, <b>%d</b> x86-nat, %d interp, %d partial</tr>'
        % (html_bar([
            (tr['native_multi'], 'g', 'multi-host native'),
            (tr['native_x86'], 'b', 'x86 native'),
            (tr['active_interp'], 'y', 'active interpreter'),
            (tr['partial'], 'o', 'bring-up / headless'),
            (tr['skeleton'], 'sk', 'skeleton'),
        ]), tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial']),
        '<tr><td>Hardware components<td>%s<td><b>%.1f%%</b> (%d / %d checks)</tr>'
        % (html_bar([(cd, 'g', 'present'), (ct - cd, 'off', 'absent')]),
           render.pct(cd, ct), cd, ct),
        '<tr><td><a href="machines.html#hle">OS HLE function tables</a><td>%s<td><b>%.1f%%</b> (%d / %d funcs, tracked separately)</tr>'
        % (html_bar([(fd, 'b', 'answered'), (ft - fd, 'off', 'unimplemented')]),
           render.pct(fd, ft), fd, ft),

        '<tr><th colspan="3" align="left"><a href="devices.html">4. Shared Devices</a> (<code>src/dev/</code>)</th></tr>',
        '<tr><td>Reusable peripheral chips<td>%s<td><b>%d chips</b> across %d categories</tr>'
        % (html_bar([
            (dc.get('audio', 0), 'g', 'audio'),
            (dc.get('io', 0) + dc.get('usb', 0), 'b', 'io/usb'),
            (dc.get('timer', 0) + dc.get('irq', 0), 'y', 'timer/irq'),
            (dc.get('storage', 0), 'o', 'storage'),
            (dc.get('video', 0) + dc.get('gpu', 0), 'off', 'video/gpu'),
            (dev_other, 'sk', 'bus/soc/other'),
        ]), dev_tot, dev_cats),

        '<tr><th colspan="3" align="left"><a href="mame.html">5. Full MAME Oracle Catalog</a> (%d drivers, %d sets)</th></tr>'
        % (m_drv_tot, m_set_tot),
        '<tr><td>MAME driver families<td>%s<td><b>%d</b> active, <b>%d</b> ready / %d drivers</tr>'
        % (html_bar([
            (msd['active'], 'g', 'active in xspe'),
            (msd['ready'], 'b', 'ready (all chips in xspe)'),
            (msd['missing'], 'off', 'missing chips'),
            (msd['skeleton'], 'sk', 'MAME skeleton'),
        ]), msd['active'], msd['ready'], m_drv_tot),
        '<tr><td>MAME machine sets<td>%s<td><b>%d</b> active, <b>%d</b> ready / %d sets</tr>'
        % (html_bar([
            (mss['active'], 'g', 'active sets'),
            (mss['ready'], 'b', 'ready sets'),
            (mss['missing'], 'off', 'missing chips'),
            (mss['skeleton'], 'sk', 'MAME skeleton'),
        ]), mss['active'], mss['ready'], m_set_tot),
    ]

    multi_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                           if v['tier'] == 'native_multi') or 'none'
    x86_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                         if v['tier'] == 'native_x86') or 'none'

    legend = html_legend([
        ('g', 'Done / Multi-host Native / Active'),
        ('b', 'x86 Native / Ready / HLE'),
        ('y', 'Active Interpreter / Scalar Tiles'),
        ('o', 'Bring-up / Partial'),
        ('off', 'Remaining / Missing'),
        ('sk', 'Skeleton'),
    ])

    body = (
        '<h1>xspe progress</h1>\n'
        '<p>Measured live from <a href="https://github.com/scarletnx/xspe">xspe</a> at <code>%s</code> '
        'by <code>tools/gen-progress.py</code> (<a href="about.html">what it counts</a>, '
        '<a href="progress.json">progress.json</a>). Each layer is kept in its own denominator.</p>\n'
        '%s\n%s'
        '<table border="1" cellpadding="3" cellspacing="0">\n'
        '<tr><th>Layer</th><th>Progress</th><th>Counts</th></tr>\n%s\n</table>\n'
        '<p><b>Native recompiler targets (%d/%d machines):</b> multi-host (<code>x86</code>+<code>a64</code>+<code>i386</code>): '
        '%s; <code>x86</code>/<code>i386</code> native: %s. All other active machines run on the interpreter.</p>\n'
        '<p>Optional cell treemap: <a href="detail.png">detail.png</a> (<a href="detail.svg">detail.svg</a>).</p>\n%s'
        % (esc(stamp), nav(), legend, '\n'.join(rows), n_nat, n_sys, multi_list, x86_list,
           '' if have_png else '<p>No PNG this time: %s.</p>\n' % esc(note or 'no rsvg-convert where it was made'))
    )
    return page('xspe progress', body)


def isas_pages(data, stamp, have_png=True):
    """returns {filename: html} for isas.html (pure-HTML kind chart + paginated ISA table, < 16 KB each)"""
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
        rows.append('<tr><td>%s<td>%s<td>%d<td>%d<td>%s<td>%s<td>%s'
                    % (esc(n), esc(v['kind']), v['done'], v['total'],
                       pc(v['done'], v['total']) if v['total'] else '-', groups or '-', tag))
    intro = ('<h1>xspe progress: Guest ISAs</h1>\n%s\n'
             '<p>%d ISAs in <code>src/isa/</code> at <code>%s</code>: forms with semantics vs declared forms '
             '(<code>rule</code> = explicit table rule, <code>auto</code> = AST auto-discovered). '
             'Remaining form names are in <a href="progress.json">progress.json</a>.</p>\n%s'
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
            bar = html_bar([(tb['done'], 'b', 'answered'), (tb['total'] - tb['done'], 'off', 'todo')], width=160)
            funcs.append('<tr><td>%s%s<td>%s<td>%s<td>%d/%d (%s)<td><code>%s</code>'
                         % (esc(system), ' (%s)' % esc(', '.join(by)) if by else '', esc(tb['name']),
                            bar, tb['done'], tb['total'], pc(tb['done'], tb['total']), esc(tb['source'])))

    hle_block = (
        '<h2 id="os">OS Layers (<code>src/os/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS layer<th>files<th>used by</tr>\n%s\n</table>\n'
        '<h2 id="hle">OS HLE Function Tables (tracked separately from hardware machines)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>system<th>table<th>coverage<th>done/total<th>source</tr>\n'
        '%s\n</table>\n'
        % ('\n'.join(os_rows) or '<tr><td colspan="3">none</td></tr>',
           '\n'.join(funcs) or '<tr><td colspan="5">none</td></tr>')
    )

    intro = (
        '<h1>xspe progress: Core Systems &amp; OS</h1>\n%s\n'
        '<p>At <code>%s</code>. Supports 1-level (<code>src/sys/&lt;board&gt;/</code>) and 2-level '
        '(<code>src/sys/&lt;family&gt;/&lt;board&gt;/</code>) layouts. Components: %s '
        '(<a href="about.html#components">how each is measured</a>).</p>\n%s'
        '<h2 id="components">Core Systems (%d machines)</h2>\n'
        % (nav(), esc(stamp), legend_comp, cat_chart, len(data['machines']))
    )
    tbl_hdr = ('<table border="1" cellpadding="2">\n'
               '<tr><th>machine<th>category<th>maturity<th>rec hosts<th>comp<th>done</tr>\n')

    total_single = len((intro + tbl_hdr + '\n'.join(rows) + '\n</table>\n' + hle_block).encode('utf-8')) + 600
    if total_single <= PAGE_BUDGET:
        body = intro + tbl_hdr + '\n'.join(rows) + '\n</table>\n' + hle_block
        return {'machines.html': page('xspe progress: Core Systems & OS', body)}

    chunks = _chunk_rows(rows, max(len(intro.encode('utf-8')) + 1000, 4200))
    last_size = len(('\n'.join(chunks[-1]) + hle_block).encode('utf-8')) + 1600
    if last_size > PAGE_BUDGET:
        chunks.append([])
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'machines.html' if i == 1 else 'machines-%d.html' % i
        pager = _pager('machines', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: Core Systems &amp; OS (page %d)</h1>\n%s\n' % (i, nav()))
        tbl = (tbl_hdr + '\n'.join(ch) + '\n</table>\n') if ch else ''
        tail = hle_block if i == len(chunks) else ''
        out[fname] = page('xspe progress: Core Systems & OS', '%s%s%s%s%s' % (head, pager, tbl, tail, pager))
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
            used = ', '.join(item['used_by'][:6]) + ('...' if len(item['used_by']) > 6 else '')
            rows.append('<tr><td><code>%s</code><td>%s<td>%d<td>%s<td>%s'
                        % (esc(item['id']), esc('%s/' % k), item['files'],
                           esc(used or 'unit-tested'), esc(item['desc'][:65])))
    intro = ('<h1>xspe progress: Shared Devices (<code>src/dev/</code>)</h1>\n%s\n'
             '<p>%d reusable hardware chips across %d categories at <code>%s</code> '
             '(1-level <code>src/dev/&lt;chip&gt;/</code> &amp; 2-level '
             '<code>src/dev/&lt;category&gt;/&lt;chip&gt;/</code>).</p>\n%s'
             % (nav(), dv['total'], len(dv['categories']), esc(stamp), chart_html))
    tbl_hdr = '<h2>All Shared Chips</h2>\n<table border="1" cellpadding="2">\n<tr><th>chip<th>cat<th>files<th>wired in<th>description</tr>\n'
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
