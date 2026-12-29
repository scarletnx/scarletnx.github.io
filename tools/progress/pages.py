# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's pages, plain HTML as every page of the site (tools/check-site.py): no CSS, no
script, no inline svg, 16 KB at most. The pictures are files beside them (an <img> of the PNG where
there is one, a link to the SVG, whose tiles' titles show on hover)."""

import html
import os

import devices
import machines as machines_mod
import mame as mame_mod
import render

HISTORY_ROWS = 60     # the history page's table: the newest days (history.json has them all)
PAGE_BUDGET = 14800   # safely below check-site.py's 16,384-byte limit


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
    """an <img> of NAME's PNG (old browsers draw it) linking to its SVG, or the SVG when there is no PNG"""
    src = name + ('.png' if have_png else '.svg')
    return '<a href="%s.svg"><img src="%s" alt="%s" width="%d"></a>' % (name, src, esc(alt), width)


def nav(prefix=''):
    return ('<p><a href="%s./">Map</a> | <a href="%sdetail.png">Detail map</a> (<a href="%sdetail.svg">SVG</a>) | '
            '<a href="%sisas.html">ISAs</a> | <a href="%shosts.html">Hosts</a> | '
            '<a href="%smachines.html">Machines</a> | <a href="%sdevices.html">Devices</a> | '
            '<a href="%smame.html">MAME</a> | <a href="%shistory.html">History</a> | '
            '<a href="%sabout.html">What it counts</a> | <a href="%sprogress.json">progress.json</a></p>'
            % (prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix))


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


def index(data, stamp, have_png=True, note=''):
    """Main overview faithful to the original design: badges, nav, clean separated summary table,
    and progress.png (linked to progress.svg) treemap. History belongs on history.html."""
    t = data['totals']
    h = data['hosts']['totals']
    md = data['mame']
    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    def_done = sum(tb.get('deferred_done', 0) for ts in data['functions'].values() for tb in ts)
    dev_tot = data['devices']['total']
    wired_devs = sum(1 for x in data['devices']['items'] if x['used_by'])
    ms_d, ms_t = md['totals']['sets']
    mr_d, mr_t = md['totals']['drivers_ready']

    panel_rows = [
        ('<a href="isas.html">ISAs: forms with semantics</a>', t['isas']),
        ('<a href="hosts.html">Host targets: native recompilers</a>', h['rec']),
        ('<a href="hosts.html">Host targets: GPU presenters</a>', h['present']),
        ('<a href="machines.html">Core systems: native recomp</a>', t['systems_native']),
        ('<a href="machines.html#components">Core systems: hardware components</a>', t['components']),
        ('<a href="devices.html">Shared devices: wired chips</a>', [wired_devs, dev_tot]),
        ('<a href="machines.html#hle">OS HLE (active, game-facing)</a>', t['functions']),
    ]
    if def_hle['total']:
        panel_rows.append(('<a href="machines.html#webkit">Deferred: WebKit / Browser (%d libs)</a>' % len(def_hle['libs']),
                           [def_done, def_hle['total']]))
    panel_rows.append(('<a href="mame.html">MAME oracle: active machine sets</a>', [ms_d, ms_t]))
    panel_rows.append(('<a href="mame.html">MAME oracle: ready drivers (CPUs+chips in xspe)</a>', [mr_d, mr_t]))

    rows = ''.join('<tr><td>%s</td><td align="right">%s</td><td align="right">%d/%d</td></tr>\n'
                   % (label, pc(*pair), pair[0], pair[1]) for label, pair in panel_rows)

    unv = data.get('unverified') or {'isas': [], 'machines': [], 'devices': [], 'checked': False}
    unv_p = ('<p>Unverified (no standalone <code>tests/&lt;area&gt;/</code>): %d ISAs, %d machines, %d devices.</p>\n'
             % (len(unv['isas']), len(unv['machines']), len(unv['devices'])) if unv.get('checked') else '')

    body = (
        '<h1>xspe progress</h1>\n'
        '<p>How far <a href="https://github.com/scarletnx/xspe">xspe</a> is, measured from its tree at '
        '<code>%s</code> by the site\'s <code>tools/gen-progress.py</code>, not typed by hand: '
        '<a href="about.html">what each panel counts</a>.</p>\n'
        '<p><img src="badge-isas.svg" alt="ISAs %s"> '
        '<img src="badge-machines.svg" alt="components %s"> '
        '<img src="badge-functions.svg" alt="OS HLE %s"> '
        '<img src="badge-mame.svg" alt="MAME ready %s"></p>\n'
        '%s\n'
        '<table border="1" cellpadding="3">\n'
        '<tr><th>panel</th><th>%%</th><th>done/total</th></tr>\n%s</table>\n'
        '<p>%s</p>\n'
        '<p>The <a href="detail.png">detail map</a> (<a href="detail.svg">SVG</a>): the same, then every library, '
        'interface, module and instruction group, a cell each. '
        'The <a href="mame.html">MAME oracle</a> (<a href="mame.png">PNG</a> / <a href="mame.svg">SVG</a>): '
        'all %d machine sets across %d driver families.</p>\n%s%s'
        % (esc(stamp), pc(*t['isas']), pc(*t['components']), pc(*t['functions']), pc(mr_d, mr_t),
           nav(), rows,
           picture('progress', have_png, 'The progress map: guest ISAs, host targets, core systems, shared devices, '
                   'active OS HLE and deferred WebKit', 1000),
           ms_t, mr_t, unv_p,
           '' if have_png else '<p>No PNG this time: %s.</p>\n' % esc(note or 'no rsvg-convert where it was made'))
    )
    return page('xspe progress', body)


def isa_detail_pages(data, stamp):
    """returns {relpath: html} for isa/<name>[-N].html for every incomplete ISA (< 100%),
    explicitly listing its instruction groups and every remaining instruction name (< 16 KB each)."""
    out = {}
    for n, v in sorted(data['isas'].items()):
        if not ((v['total'] > 0 and v['done'] < v['total']) or v.get('apart')):
            continue
        groups = v.get('groups') or {}
        grp_rows = []
        for g, (gd, gt) in sorted(groups.items(), key=lambda kv: (-(kv[1][1] - kv[1][0]), kv[0])):
            if gt <= 0:
                continue
            grp_rows.append('<tr><td>%s<td align="right">%d/%d<td align="right">%s</tr>'
                            % (esc(g or '(all)'), gd, gt, pc(gd, gt)))
        note_html = '<p><b>Note:</b> %s.</p>\n' % esc(v['note']) if v.get('note') else ''
        base_intro = (
            '<h1>xspe progress: ISA <code>%s</code> (%s)</h1>\n%s\n'
            '<p><a href="../isas.html">All ISAs</a> | <a href="../../xspe/">xspe models</a> — '
            'at <code>%s</code>: <b>%d / %d</b> forms with semantics (<b>%s</b>).</p>\n%s'
            % (esc(n), esc(v['kind']), nav('../'), esc(stamp), v['done'], v['total'],
               pc(v['done'], v['total']), note_html)
        )
        todo = list(v.get('todo') or [])
        todo_rows = []
        for i in range(0, len(todo), 6):
            todo_rows.append('<tr><td>' + '</td><td>'.join('<code>%s</code>' % esc(x) for x in todo[i:i + 6]) + '</td></tr>')
        for a in v.get('apart') or []:
            todo_rows.append('<tr><th colspan="6">Counted apart, %s: %d/%d with semantics; the rest:</th></tr>'
                             % (esc(a['label']), a['done'], a['total']))
            for i in range(0, len(a['todo']), 6):
                todo_rows.append('<tr><td>' + '</td><td>'.join('<code>%s</code>' % esc(x)
                                                               for x in a['todo'][i:i + 6]) + '</td></tr>')

        grp_hdr = (
            '<h2>Instruction groups (%d)</h2>\n'
            '<table border="1" cellpadding="2">\n'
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
    """Plain HTML ISA table (auto-paginated < 16 KB), linking incomplete ISAs to isa/<name>.html."""
    rows = []
    for n, v in sorted(data['isas'].items()):
        groups = len(v.get('groups') or {}) if v['total'] else 0
        tag = 'auto' if v.get('source') == 'auto' else 'rule'
        apart = v.get('apart') or []
        inc = (v['total'] > 0 and v['done'] < v['total']) or bool(apart)
        # Keep exact <tr><td>NAME<td>KIND<td>DONE<td>TOTAL<td>PCT<td>GROUPS prefix on 100% ISAs (check-progress.sh)
        name_cell = '<a href="isa/%s.html">%s</a>' % (esc(n), esc(n)) if inc else esc(n)
        more = ''.join('<td>apart: %d/%d %s' % (a['done'], a['total'], esc(a['label'])) for a in apart)
        rows.append('<tr><td>%s<td>%s<td>%d<td>%d<td>%s<td>%s<td>%s%s'
                    % (name_cell, esc(v['kind']), v['done'], v['total'],
                       pc(v['done'], v['total']) if v['total'] else '-', groups or '-', tag, more))
    intro = ('<h1>xspe progress: ISAs</h1>\n%s\n'
             '<p>Each ISA of <code>src/isa/</code> at <code>%s</code> (%d total): forms with semantics vs declared '
             'forms (<code>rule</code> = table rule, <code>auto</code> = AST auto-discovered). Click any incomplete '
             'ISA to see its groups and remaining instructions; all groups are tiles in the '
             '<a href="detail.png">detail map</a>.</p>\n'
             '<p>%s</p>\n'
             % (nav(), esc(stamp), len(data['isas']),
                picture('isas', have_png, 'Guest ISAs treemap by role: CPUs, GPUs, APIs, DSPs and VMs', 1000)))
    table_hdr = ('<table border="1" cellpadding="2">\n'
                 '<tr><th>ISA<th>kind<th>done<th>total<th>%%<th>groups<th>src</tr>\n')
    chunks = _chunk_rows(rows, len(intro.encode('utf-8')) + 1100)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'isas.html' if i == 1 else 'isas-%d.html' % i
        pager = _pager('isas', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: ISAs (page %d)</h1>\n%s\n' % (i, nav()))
        body = '%s%s%s%s\n</table>\n%s' % (head, pager, table_hdr, '\n'.join(ch), pager)
        out[fname] = page('xspe progress: ISAs', body)
    return out


def isas(data, stamp, have_png=True):
    return isas_pages(data, stamp, have_png)['isas.html']


def hosts_page(data, stamp, have_png=True):
    """Plain HTML tables for all 4 host target layers."""
    h = data['hosts']
    rec_rows = []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        caps = ', '.join(k for k in ('emit', 'gen', 'vec', 'space', 'aot') if x.get(k)) or 'none'
        rec_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%d (%s)'
                        % (esc(x['id']), esc(x['tier']), esc(caps), len(x['guests']),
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
    os_rows = ['<tr><td><code>%s</code><td>%d files<td>%s'
               % (esc(x['id']), x['files'], 'yes' if x['hostisa'] else '-') for x in h['resolute']['os']]
    adapters = ', '.join('<code>%s</code>' % esc(x['id']) for x in h['resolute']['adapters']) or 'none'
    pres_rows = ['<tr><td><code>%s</code><td>%s<td>%s<td>%s'
                 % (esc(x['id']), esc(x['tier']), 'raw' if x['raw'] else 'API', 'yes' if x['raster'] else '-')
                 for x in h['present']]
    decl = data.get('declarative') or {}
    decl_block = ''
    if any(decl.get(k) for k in ('deflayers', 'layer_rows', 'steps', 'kernels', 'libc_deflibc', 'libc_defcfun', 'xcc_frontends')):
        drows = []
        if decl.get('deflayers') or decl.get('layer_rows'):
            drows.append('<tr><td>Layered pictures<td><code>DEFLAYERS</code> / <code>DEFINE-LAYER-ROWS</code>'
                         '<td>%d pictures, %d machine row bindings'
                         % (decl.get('deflayers', 0), decl.get('layer_rows', 0)))
        if decl.get('steps') or decl.get('kernels'):
            klist = ', '.join('<code>%s</code>' % esc(k) for k in decl.get('kernels', ()))
            drows.append('<tr><td>Unified step kernels<td><code>src/core/step.lisp</code>'
                         '<td>%d steps, %d kernels%s'
                         % (decl.get('steps', 0), len(decl.get('kernels', ())),
                            ' (%s)' % klist if klist else ''))
        if decl.get('libc_deflibc') or decl.get('libc_defcfun'):
            drows.append('<tr><td>Built-in C library<td><code>src/lib/libc/</code>'
                         '<td>%d <code>deflibc</code> + %d <code>defcfun</code> across %d header modules'
                         % (decl.get('libc_deflibc', 0), decl.get('libc_defcfun', 0),
                            len(decl.get('libc_modules', ()))))
        if decl.get('xcc_frontends'):
            drows.append('<tr><td>Compiler front ends<td><code>tools/xcc/</code> (shared IR)'
                         '<td>%s' % esc(', '.join(decl['xcc_frontends'])))
        if drows:
            decl_block = ('\n<h2>Declarative kernels, libraries &amp; compiler front ends</h2>\n'
                          '<table border="1" cellpadding="2">\n<tr><th>subsystem<th>source<th>discovered</tr>\n%s\n</table>'
                          % '\n'.join(drows))
    body = (
        '<h1>xspe progress: host targets</h1>\n%s\n'
        '<p>Auto-discovered from <code>src/rec/</code>, <code>src/isel/</code>, '
        '<code>tools/ctil/resolute/</code>, <code>src/hostisa/</code> and <code>src/present/</code> at '
        '<code>%s</code>.</p>\n'
        '<p>%s</p>\n'
        '<h2>Native recompiler backends (<code>src/rec/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>host<th>tier<th>modules<th>guest pairs</tr>\n%s\n</table>\n'
        '<h2>Instruction selection host tiles (<code>src/isel/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>CPU host<th>cpuhost.cmake<th>tiles<th>vec<th>define-isel-host</tr>\n%s\n</table>\n'
        '<p><b>GPU/shader isel:</b> %s.<br><b>GRV lowerers:</b> %s.</p>\n'
        '<p>DEFHOST functions by package: %s.</p>\n'
        '<h2>Host OS platforms (<code>tools/ctil/resolute/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS<th>resolute<th>hostisa</tr>\n%s\n</table>\n'
        '<p><b>Runtime adapters:</b> %s.</p>\n'
        '<h2>Host GPU presenters (<code>src/present/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>XSPE_GPU<th>tier<th>mode<th>compute raster</tr>\n%s\n</table>%s'
        % (nav(), esc(stamp),
           picture('hosts', have_png, 'Host targets map: native recompilers, CPU isel, host OS and GPU presenters', 1000),
           '\n'.join(rec_rows), '\n'.join(isel_rows), gpu_isel, grv_list,
           ', '.join('%s (%d)' % (esc(k), v) for k, v in sorted(h['bindings'].items())) or 'none',
           '\n'.join(os_rows), adapters, '\n'.join(pres_rows), decl_block)
    )
    return page('xspe progress: host targets', body)


def machines_pages(data, stamp, comp_labels, have_png=True):
    """Plain HTML tables for Core Systems, OS Layers, Active OS HLE, and Deferred WebKit (< 16 KB)."""
    keys = list(comp_labels)
    letters = {k: comp_labels[k][0].upper() for k in keys}
    legend_comp = ', '.join('%s %s' % (letters[k], esc(comp_labels[k])) for k in keys)
    tier_label = dict(machines_mod.MATURITY_TIERS)
    cat_label = dict(machines_mod.SYSTEM_CATEGORIES)
    tier_order = {k: i for i, (k, _) in enumerate(machines_mod.MATURITY_TIERS)}

    rows = []
    for n, v in sorted(data['machines'].items(), key=lambda kv: (tier_order.get(kv[1]['tier'], 9), kv[0])):
        have = ''.join(letters[k] if v['components'].get(k) else '-' for k in keys)
        rh = ','.join(v.get('rec_hosts') or ()) or '-'
        rows.append('<tr><td>%s<td>%s<td>%s<td><code>%s</code><td><code>%s</code><td>%d/%d'
                    % (esc(n), esc(cat_label.get(v['category'], v['category'])),
                       esc(tier_label.get(v['tier'], v['tier'])), esc(rh), have,
                       sum(v['components'].values()), len(keys)))

    os_rows = ['<tr><td><code>src/os/%s</code><td>%d .lisp<td>%s'
               % (esc(oname), ov['files'], esc(', '.join(ov['used_by']) or 'shared'))
               for oname, ov in sorted(data.get('os_layers', {}).items())]

    funcs = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for tb in tables:
            funcs.append('<tr><td>%s%s<td>%s<td align="right">%d<td align="right">%d<td align="right">%d'
                         '<td align="right">%s<td align="right">%d<td><code>%s</code>'
                         % (esc(system), ' (%s)' % esc(', '.join(by)) if by else '', esc(tb['name']),
                            tb['done'], tb.get('stub', 0), tb['total'], pc(tb['done'], tb['total']),
                            len(tb.get('groups') or {}), esc(tb['source'])))

    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    def_hle_block = ''
    if def_hle['total']:
        wk_rows = ['<tr><td>%s<td><code>%s</code><td align="right">0<td align="right">%d<td align="right">0.00%%</tr>'
                   % (esc(sysn), esc(lib), cnt) for sysn, lib, cnt in def_hle['libs']]
        def_hle_block = (
            '<h2 id="webkit">Deferred: WebKit / Browser Engine (%d funcs, %d libs — not targeted now)</h2>\n'
            '<p>Excluded from the active OS HLE denominator so browser-engine libraries do not distort it.</p>\n'
            '<table border="1" cellpadding="2">\n<tr><th>system<th>library<th>done<th>total<th>%%</tr>\n%s\n</table>\n'
            % (def_hle['total'], len(def_hle['libs']), '\n'.join(wk_rows))
        )

    hle_block = (
        '<h2 id="os">OS layers (<code>src/os/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS layer<th>files<th>used by</tr>\n%s\n</table>\n'
        '<h2 id="hle">OS HLE (active, game-facing)</h2>\n'
        '<p>Each committed table of a system\'s functions: real handlers (<code>impl</code>), '
        'stubs/unverified (<code>stub</code>), and total. Groups are tiles in the '
        '<a href="detail.png">detail map</a>.</p>\n'
        '<table border="1" cellpadding="2">\n'
        '<tr><th>system<th>table<th>impl<th>stub<th>total<th>%%<th>groups<th>source</tr>\n%s\n</table>\n%s'
        % ('\n'.join(os_rows) or '<tr><td colspan="3">none</td></tr>',
           '\n'.join(funcs) or '<tr><td colspan="8">none</td></tr>',
           def_hle_block)
    )

    intro = (
        '<h1>xspe progress: machines</h1>\n%s\n'
        '<p>At <code>%s</code>. Supports 1-level (<code>src/sys/&lt;board&gt;/</code>) and 2-level '
        '(<code>src/sys/&lt;family&gt;/&lt;board&gt;/</code>) layouts. Components: %s '
        '(<a href="about.html#components">how each is told</a>).</p>\n'
        '<p>%s</p>\n%s'
        '<h2 id="components">Core systems (%d machines)</h2>\n'
        % (nav(), esc(stamp), legend_comp,
           picture('machines', have_png, 'Core systems by category, active OS HLE and deferred WebKit', 1000),
           hle_block, len(data['machines']))
    )
    tbl_hdr = ('<table border="1" cellpadding="2">\n'
               '<tr><th>machine<th>category<th>maturity<th>rec hosts<th>components<th>done</tr>\n')

    intro_b = len(intro.encode('utf-8')) + 1100
    chunks = _chunk_rows(rows, intro_b) if intro_b < PAGE_BUDGET - 2000 else [[]] + _chunk_rows(rows, 1800)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'machines.html' if i == 1 else 'machines-%d.html' % i
        pager = _pager('machines', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: machines (page %d)</h1>\n%s\n' % (i, nav()))
        tbl = (tbl_hdr + '\n'.join(ch) + '\n</table>\n') if ch else ''
        out[fname] = page('xspe progress: machines', '%s%s%s%s' % (head, pager, tbl, pager))
    return out


def machines(data, stamp, comp_labels, have_png=True):
    return machines_pages(data, stamp, comp_labels, have_png)['machines.html']


def devices_pages(data, stamp, have_png=True):
    """Plain HTML table for Shared Devices under src/dev/ (auto-paginated < 16 KB)."""
    dv = data['devices']
    rows = []
    for k in dv['categories']:
        for item in dv['by_category'].get(k, ()):
            used = ', '.join(item['used_by'][:5]) + ('...' if len(item['used_by']) > 5 else '')
            t_col = 'ok' if item.get('tested') is True else ('unverified' if item.get('tested') is False else '-')
            rows.append('<tr><td><code>%s</code><td>%s<td>%d<td>%s<td>%s<td>%s'
                        % (esc(item['id']), esc('%s/' % k), item['files'], t_col,
                           esc(used or 'standalone'), esc(item['desc'][:55])))
    intro = ('<h1>xspe progress: shared devices</h1>\n%s\n'
             '<p>%d reusable chips across %d categories under <code>src/dev/</code> at <code>%s</code> '
             '(1-level and 2-level layouts).</p>\n'
             '<p>%s</p>\n'
             % (nav(), dv['total'], len(dv['categories']), esc(stamp),
                picture('devices', have_png, 'Shared devices map grouped by category', 1000)))
    tbl_hdr = '<table border="1" cellpadding="2">\n<tr><th>chip<th>cat<th>files<th>tests<th>wired in<th>description</tr>\n'
    chunks = _chunk_rows(rows, len(intro.encode('utf-8')) + 1100)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'devices.html' if i == 1 else 'devices-%d.html' % i
        pager = _pager('devices', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: shared devices (page %d)</h1>\n%s\n' % (i, nav()))
        out[fname] = page('xspe progress: shared devices',
                          '%s%s%s%s\n</table>\n%s' % (head, pager, tbl_hdr, '\n'.join(ch), pager))
    return out


def mame_pages(data, stamp, have_png=True):
    """MAME Oracle page: mame.png (linked to mame.svg, showing all 43,616 machine-set squares and
    3,418 driver squares in the treemap style) + clean category table + paginated driver catalogs."""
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
        hdr = ('<h1>MAME oracle: %s</h1>\n%s\n'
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
            out[rel] = page('MAME oracle: %s (%d/%d)' % (clabel, i, len(chunks)), body, up='../../../')

    cat_rows = []
    for ck, clabel in mame_mod.CATEGORIES:
        r = by_cat[ck]
        sd = r['status_drivers']
        cat_rows.append(
            '<tr><td><a href="mame/%s.html">%s</a> (%d p.)'
            '<td align="right">%d<td align="right">%d<td align="right">%d'
            '<td align="right">%d<td align="right">%d<td align="right">%d (%d+%d)'
            % (ck, esc(clabel), cat_pages[ck], r['drivers'],
               sd['active'], sd['ready'], sd['missing'], sd['skeleton'],
               r['sets'], r['parents'], r['clones'])
        )
    msd = md['status_drivers']
    cat_rows.append(
        '<tr><td><b>Total</b><td align="right"><b>%d</b><td align="right"><b>%d</b>'
        '<td align="right"><b>%d</b><td align="right"><b>%d</b><td align="right"><b>%d</b>'
        '<td align="right"><b>%d (%d+%d)</b>'
        % (tot_d, msd['active'], msd['ready'], msd['missing'], msd['skeleton'],
           tot_s, md['totals']['parents'], md['totals']['clones'])
    )

    top_cpus = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_cpus', [])[:12]) or 'none'
    top_devs = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_devs', [])[:12]) or 'none'

    body = (
        '<h1>xspe progress: MAME oracle</h1>\n%s\n'
        '<p><b>%d driver families</b> covering <b>%d machine sets</b> (%d parents + %d clones) from '
        '<code>%s</code>, cross-linked live against <code>xspe</code> at <code>%s</code>.</p>\n'
        '<p>%s</p>\n'
        '<h2>By category</h2>\n'
        '<table border="1" cellpadding="2">\n'
        '<tr><th>category<th>drivers<th>active<th>ready<th>missing<th>skeleton<th>sets (P+C)</tr>\n%s\n</table>\n'
        '<h2>Highest-leverage missing silicon (by driver count)</h2>\n'
        '<p><b>Top missing CPUs:</b> %s.<br><b>Top missing shared chips:</b> %s.</p>'
        % (nav(), tot_d, tot_s, md['totals']['parents'], md['totals']['clones'],
           esc(md.get('source', '')), esc(stamp),
           picture('mame', have_png, 'MAME oracle treemap: all %d machine sets and %d driver families' % (tot_s, tot_d), 1000),
           '\n'.join(cat_rows), top_cpus, top_devs)
    )
    out['mame.html'] = page('xspe progress: MAME oracle', body)
    return out


def mame_page(data, stamp, have_png=True):
    return mame_pages(data, stamp, have_png)['mame.html']


def history(points, have_png):
    """Original history page design: history.png (linked to history.svg) line chart + daily table."""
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
            'day (UTC), measured as the map is.%s</p>\n<p>%s</p>\n'
            '<table border="1" cellpadding="2">\n<tr><th>day</th><th>commit</th>'
            '<th colspan="2">ISAs</th><th colspan="2">Components</th><th colspan="2">OS HLE</th></tr>\n%s\n</table>'
            % (nav(), more, picture('history', have_png, 'ISAs, components and OS HLE, percent by day', 960),
               '\n'.join(rows)))
    return page('xspe progress by day', body)


def history_missing(why):
    return page('xspe progress by day', '<h1>xspe progress by day</h1>\n%s\n<p>Not made this time: %s.</p>'
                % (nav(), esc(why)))


def about():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'about.html'), encoding='utf-8') as f:
        return page('xspe progress: what it counts', '%s\n%s' % (nav(), f.read()))
