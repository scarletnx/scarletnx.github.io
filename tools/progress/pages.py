# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's pages, plain HTML as every page of the site (tools/check-site.py): no CSS, no
script, no inline svg, strictly under 16 KB each. Long tables auto-paginate cleanly by byte budget."""

import html
import os

import devices
import machines as machines_mod
import mame as mame_mod
import render

HISTORY_ROWS = 60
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
    """an <img> of NAME's PNG linking to its SVG, or the SVG when there is no PNG"""
    src = name + ('.png' if have_png else '.svg')
    return '<a href="%s.svg"><img src="%s" alt="%s" width="%d"></a>' % (name, src, esc(alt), width)


def nav(prefix=''):
    return ('<p><a href="%s./">Overview</a> | <a href="%sisas.html">ISAs</a> | '
            '<a href="%shosts.html">Hosts</a> | <a href="%smachines.html">Systems &amp; OS</a> | '
            '<a href="%sdevices.html">Devices</a> | <a href="%smame.html">MAME (%s)</a> | '
            '<a href="%sdetail.png">Detail map</a> | <a href="%shistory.html">History</a> | '
            '<a href="%sabout.html">What it counts</a></p>'
            % (prefix, prefix, prefix, prefix, prefix, prefix, '43k+', prefix, prefix, prefix))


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
    # Compact window around current page so pager itself stays small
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


def index(data, stamp, have_png, note=''):
    t = data['totals']
    tr = data['tiers']
    h = data['hosts']['totals']
    md = data['mame']
    msd = md['status_drivers']
    mss = md['status_sets']
    m_drv_tot = sum(msd.values())
    m_set_tot = sum(mss.values())
    n_sys = len(data['machines'])
    n_nat = tr['native_multi'] + tr['native_x86']

    rows = [
        '<tr><td><a href="isas.html">1. Guest ISAs</a> (<code>src/isa/</code>, %d ISAs)</td>'
        '<td align="right">%s</td><td align="right">%d/%d forms</td></tr>'
        % (len(data['isas']), pc(*t['isas']), t['isas'][0], t['isas'][1]),

        '<tr><td><a href="hosts.html">2. Host Targets</a> (<code>rec</code> / <code>isel</code> / <code>resolute</code> / <code>present</code>)</td>'
        '<td align="right">%d/%d rec, %d/%d GPU</td><td align="right">%d/%d OS</td></tr>'
        % (h['rec'][0], h['rec'][1], h['present'][0], h['present'][1], h['os'][0], h['os'][1]),

        '<tr><td><a href="machines.html">3a. Core Systems</a> (<code>src/sys/</code> + <code>src/os/</code>, %d machines)</td>'
        '<td align="right">%d multi-nat, %d x86-nat</td><td align="right">%d interp, %d partial</td></tr>'
        % (n_sys, tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial']),

        '<tr><td><a href="machines.html#components">3b. Core Hardware Components</a></td>'
        '<td align="right">%s</td><td align="right">%d/%d checks</td></tr>'
        % (pc(*t['components']), t['components'][0], t['components'][1]),

        '<tr><td><a href="machines.html#hle">3c. OS HLE Function Tables</a> (tracked separately)</td>'
        '<td align="right">%s</td><td align="right">%d/%d funcs</td></tr>'
        % (pc(*t['functions']), t['functions'][0], t['functions'][1]),

        '<tr><td><a href="devices.html">4. Shared Devices</a> (<code>src/dev/</code>, %d categories)</td>'
        '<td align="right">%d chips</td><td align="right">%d wired</td></tr>'
        % (len(data['devices']['categories']), data['devices']['total'],
           sum(1 for x in data['devices']['items'] if x['used_by'])),

        '<tr><td><a href="mame.html">5. Full MAME Oracle Catalog</a> (%d drivers, %d sets)</td>'
        '<td align="right">%d active, %d ready</td><td align="right">%d/%d sets active</td></tr>'
        % (m_drv_tot, m_set_tot, msd['active'], msd['ready'], mss['active'], m_set_tot),
    ]

    multi_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                           if v['tier'] == 'native_multi') or 'none'
    x86_list = ', '.join('<code>%s</code>' % esc(k) for k, v in sorted(data['machines'].items())
                         if v['tier'] == 'native_x86') or 'none'

    body = (
        '<h1>xspe progress</h1>\n'
        '<p>Measured live from <a href="https://github.com/scarletnx/xspe">xspe</a> at <code>%s</code> '
        'by <code>tools/gen-progress.py</code> (<a href="about.html">methodology</a>, '
        '<a href="progress.json">progress.json</a>). Each layer is separated so OS HLE tables or the '
        '43k+ MAME catalog never distort ISA or hardware progress.</p>\n'
        '%s\n'
        '<p>%s</p>\n'
        '<table border="1" cellpadding="3">\n'
        '<tr><th>Layer</th><th>Status / %%</th><th>Counts</th></tr>\n%s\n</table>\n'
        '<p><b>Native recompiler targets (%d/%d machines):</b> multi-host (<code>x86</code>+<code>a64</code>+<code>i386</code>): '
        '%s; <code>x86</code>/<code>i386</code> native: %s. All other active machines currently run on the interpreter.</p>\n'
        '<p>Dedicated charts: <a href="isas.html">Chart 1: Guest ISAs</a> | '
        '<a href="hosts.html">Chart 2: Host Targets</a> | '
        '<a href="machines.html">Chart 3: Core Systems &amp; OS</a> | '
        '<a href="devices.html">Chart 4: Shared Devices</a> | '
        '<a href="mame.html">Chart 5: Full MAME Oracle</a> | '
        '<a href="detail.png">Detail cell map</a> (<a href="detail.svg">SVG</a>)</p>\n%s'
        % (esc(stamp), nav(),
           picture('progress', have_png, 'xspe progress overview across Guest ISAs, Host Targets, Core Systems, OS HLE, Shared Devices and Full MAME Oracle', 960),
           '\n'.join(rows), n_nat, n_sys, multi_list, x86_list,
           '' if have_png else '<p>No PNG this time: %s.</p>\n' % esc(note or 'no rsvg-convert where it was made'))
    )
    return page('xspe progress', body)


def isas_pages(data, stamp, have_png):
    """returns {filename: html} for isas.html (auto-paginated if needed to stay < 16 KB)"""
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
             'Remaining form names are in <a href="progress.json">progress.json</a>.</p>\n'
             '<p>%s</p>\n'
             % (nav(), len(data['isas']), esc(stamp),
                picture('isas', have_png, 'Chart 1: Guest ISAs by kind and remaining forms', 960)))
    table_hdr = ('<table border="1" cellpadding="2">\n'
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
    """single-page convenience wrapper (returns isas.html)"""
    return isas_pages(data, stamp, have_png)['isas.html']


def hosts_page(data, stamp, have_png):
    h = data['hosts']
    rec_rows = []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        caps = ', '.join(k for k in ('emit', 'gen', 'vec', 'space') if x[k]) or 'none'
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

    os_rows = []
    for x in h['resolute']['os']:
        os_rows.append('<tr><td><code>%s</code><td>%d files<td>%s'
                       % (esc(x['id']), x['files'], 'yes' if x['hostisa'] else '-'))
    adapters = ', '.join('<code>%s</code>' % esc(x['id']) for x in h['resolute']['adapters']) or 'none'

    pres_rows = []
    for x in h['present']:
        pres_rows.append('<tr><td><code>%s</code><td>%s<td>%s<td>%s'
                         % (esc(x['id']), esc(x['tier']),
                            'raw' if x['raw'] else 'API',
                            'yes' if x['raster'] else '-'))

    body = (
        '<h1>xspe progress: Host Targets</h1>\n%s\n'
        '<p>Auto-discovered from <code>src/rec/</code>, <code>src/isel/</code>, '
        '<code>tools/ctil/resolute/</code>, <code>src/hostisa/</code> and <code>src/present/</code> at '
        '<code>%s</code>, kept strictly separate from guest ISAs.</p>\n'
        '<p>%s</p>\n'
        '<h2>1. Native Recompiler Backends (<code>src/rec/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>host<th>tier<th>modules<th>guest pairs</tr>\n%s\n</table>\n'
        '<h2>2. Instruction Selection Host Tiles (<code>src/isel/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>CPU host<th>cpuhost.cmake<th>tiles<th>vec<th>define-isel-host</tr>\n%s\n</table>\n'
        '<p><b>GPU/shader isel layers:</b> %s.<br><b>GRV lowerers:</b> %s.</p>\n'
        '<h2>3. Host OS &amp; Runtime Platforms (<code>tools/ctil/resolute/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS<th>resolute<th>src/hostisa</tr>\n%s\n</table>\n'
        '<p><b>Runtime adapters:</b> %s.</p>\n'
        '<h2>4. Host GPU Presenters (<code>src/present/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>XSPE_GPU<th>tier<th>mode<th>compute raster</tr>\n%s\n</table>'
        % (nav(), esc(stamp),
           picture('hosts', have_png, 'Chart 2: Host Targets across 4 host layers', 960),
           '\n'.join(rec_rows), '\n'.join(isel_rows), gpu_isel, grv_list,
           '\n'.join(os_rows), adapters, '\n'.join(pres_rows))
    )
    return page('xspe progress: Host Targets', body)


def machines_pages(data, stamp, comp_labels, have_png=True):
    """returns {filename: html} for machines.html (and machines-2.html if needed), < 16 KB each"""
    keys = list(comp_labels)
    letters = {k: comp_labels[k][0].upper() for k in keys}
    legend = ', '.join('%s %s' % (letters[k], esc(comp_labels[k])) for k in keys)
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

    os_rows = []
    for oname, ov in sorted(data.get('os_layers', {}).items()):
        os_rows.append('<tr><td><code>src/os/%s</code><td>%d .lisp<td>%s'
                       % (esc(oname), ov['files'], esc(', '.join(ov['used_by']) or 'shared')))

    funcs = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for tb in tables:
            funcs.append('<tr><td>%s%s<td>%s<td>%d<td>%d<td>%s<td>%d<td><code>%s</code>'
                         % (esc(system), ' (%s)' % esc(', '.join(by)) if by else '', esc(tb['name']),
                            tb['done'], tb['total'], pc(tb['done'], tb['total']),
                            len(tb.get('groups') or {}), esc(tb['source'])))

    hle_block = (
        '<h2 id="os">OS Layers (<code>src/os/</code>)</h2>\n'
        '<table border="1" cellpadding="2">\n<tr><th>OS layer<th>files<th>used by</tr>\n%s\n</table>\n'
        '<h2 id="hle">OS HLE Function Tables (separate from hardware machines)</h2>\n'
        '<p>Committed OS function tables (e.g. Orbis 36.7k NIDs). Tracked separately so they do not '
        'distort core machine readiness.</p>\n'
        '<table border="1" cellpadding="2">\n<tr><th>system<th>table<th>done<th>total<th>%%<th>groups<th>source</tr>\n'
        '%s\n</table>\n'
        % ('\n'.join(os_rows) or '<tr><td colspan="3">none</td></tr>',
           '\n'.join(funcs) or '<tr><td colspan="7">none</td></tr>')
    )

    intro = (
        '<h1>xspe progress: Core Systems &amp; OS</h1>\n%s\n'
        '<p>At <code>%s</code>. Supports 1-level (<code>src/sys/&lt;board&gt;/</code>) and 2-level '
        '(<code>src/sys/&lt;family&gt;/&lt;board&gt;/</code>) layouts. Components: %s '
        '(<a href="about.html#components">how each is measured</a>).</p>\n'
        '<p>%s</p>\n<h2 id="components">Core Systems (%d machines)</h2>\n'
        % (nav(), esc(stamp), legend,
           picture('systems', have_png, 'Chart 3: Core Systems by maturity tier and OS HLE tables', 960),
           len(data['machines']))
    )
    tbl_hdr = ('<table border="1" cellpadding="2">\n'
               '<tr><th>machine<th>category<th>maturity<th>rec hosts<th>comp<th>done</tr>\n')

    # Check if everything fits on 1 page; otherwise put HLE block on page 1 or paginate machine rows
    total_single = len((intro + tbl_hdr + '\n'.join(rows) + '\n</table>\n' + hle_block).encode('utf-8')) + 600
    if total_single <= PAGE_BUDGET:
        body = intro + tbl_hdr + '\n'.join(rows) + '\n</table>\n' + hle_block
        return {'machines.html': page('xspe progress: Core Systems & OS', body)}

    # Split cleanly: machines across machines.html / machines-2.html, with OS/HLE on the last page (or separate section)
    overhead = len(intro.encode('utf-8')) + len(hle_block.encode('utf-8')) + 1100
    chunks = _chunk_rows(rows, max(len(intro.encode('utf-8')) + 1000, 4000))
    # Ensure HLE block fits cleanly; if last chunk + hle_block exceeds budget, put HLE on its own page or page 1
    out = {}
    # Put HLE tables right below Chart 3 on page 1? No, check-site requires <=16 KB, so put HLE on last page if fits, else extra page
    last_size = len(('\n'.join(chunks[-1]) + hle_block).encode('utf-8')) + 1600
    if last_size > PAGE_BUDGET:
        chunks.append([])  # dedicated final page for OS layers + HLE tables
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


def devices_pages(data, stamp, have_png):
    """returns {filename: html} for devices.html (auto-paginated if needed, < 16 KB each)"""
    dv = data['devices']
    rows = []
    for k in dv['categories']:
        label = devices.category_label(k)
        for item in dv['by_category'].get(k, ()):
            used = ', '.join(item['used_by'][:6]) + ('...' if len(item['used_by']) > 6 else '')
            rows.append('<tr><td><code>%s</code><td>%s<td>%d<td>%s<td>%s'
                        % (esc(item['id']), esc('%s (%s/)' % (label, k)), item['files'],
                           esc(used or 'unit-tested'), esc(item['desc'][:70])))
    intro = ('<h1>xspe progress: Shared Devices (<code>src/dev/</code>)</h1>\n%s\n'
             '<p>%d reusable hardware chips across %d categories at <code>%s</code> '
             '(supports both 1-level <code>src/dev/&lt;chip&gt;/</code> and 2-level '
             '<code>src/dev/&lt;category&gt;/&lt;chip&gt;/</code>).</p>\n<p>%s</p>\n'
             % (nav(), dv['total'], len(dv['categories']), esc(stamp),
                picture('devices', have_png, 'Chart 4: Shared Devices by category', 960)))
    tbl_hdr = '<table border="1" cellpadding="2">\n<tr><th>chip<th>category<th>files<th>wired in<th>description</tr>\n'
    chunks = _chunk_rows(rows, len(intro.encode('utf-8')) + 1100)
    out = {}
    for i, ch in enumerate(chunks, 1):
        fname = 'devices.html' if i == 1 else 'devices-%d.html' % i
        pager = _pager('devices', i, len(chunks))
        head = intro if i == 1 else ('<h1>xspe progress: Shared Devices (page %d)</h1>\n%s\n' % (i, nav()))
        out[fname] = page('xspe progress: Shared Devices',
                          '%s%s%s%s\n</table>\n%s' % (head, pager, tbl_hdr, '\n'.join(ch), pager))
    return out


def mame_pages(data, stamp, have_png):
    """returns {relpath: html} for mame.html plus paginated category catalogs mame/<cat>-<p>.html"""
    md = data['mame']
    by_cat = md['by_category']
    tot_d = sum(md['status_drivers'].values())
    tot_s = sum(md['status_sets'].values())
    out = {}

    # 1. Paginate every category's drivers under mame/<cat>-<p>.html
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

    # 2. Main mame.html index (under 16 KB)
    cat_rows = []
    for ck, clabel in mame_mod.CATEGORIES:
        r = by_cat[ck]
        sd = r['status_drivers']
        ss = r['status_sets']
        cat_rows.append(
            '<tr><td><a href="mame/%s.html">%s</a> (%d p.)<td align="right">%d<td align="right">%d (%d+%d)'
            '<td align="right">%d<td align="right">%d<td align="right">%d<td align="right">%d'
            % (ck, esc(clabel), cat_pages[ck], r['drivers'], r['sets'], r['parents'], r['clones'],
               sd['active'], sd['ready'], sd['missing'], sd['skeleton'])
        )
    cat_rows.append(
        '<tr><td><b>Total</b><td align="right"><b>%d</b><td align="right"><b>%d (%d+%d)</b>'
        '<td align="right"><b>%d</b><td align="right"><b>%d</b><td align="right"><b>%d</b><td align="right"><b>%d</b>'
        % (tot_d, tot_s, md['totals']['parents'], md['totals']['clones'],
           md['status_drivers']['active'], md['status_drivers']['ready'],
           md['status_drivers']['missing'], md['status_drivers']['skeleton'])
    )

    top_cpus = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_cpus', [])[:12]) or 'none'
    top_devs = ', '.join('<code>%s</code> (%d)' % (esc(k), v) for k, v in md.get('top_missing_devs', [])[:12]) or 'none'

    body = (
        '<h1>xspe progress: Full MAME Oracle Coverage</h1>\n%s\n'
        '<p>Full catalog of <b>%d driver families</b> covering <b>%d machine sets</b> '
        '(%d parents + %d clones) from <code>%s</code>, cross-linked automatically against '
        '<code>xspe</code> <code>src/isa/</code>, <code>src/dev/</code> and active <code>src/sys/</code> '
        'at <code>%s</code>. Kept separate from Core Systems so the 43k+ catalog stays accurate without '
        'distorting active machine percentages.</p>\n'
        '<p>%s</p>\n'
        '<h2>By Category (click a category to browse every driver family)</h2>\n'
        '<table border="1" cellpadding="2">\n'
        '<tr><th>category<th>drivers<th>sets (P+C)<th>active<th>ready<th>missing<th>skeleton</tr>\n%s\n</table>\n'
        '<h2>Highest-Leverage Missing Silicon (by MAME driver count)</h2>\n'
        '<p><b>Top missing CPUs:</b> %s.</p>\n'
        '<p><b>Top missing shared chips:</b> %s.</p>'
        % (nav(), tot_d, tot_s, md['totals']['parents'], md['totals']['clones'],
           esc(md.get('source', '')), esc(stamp),
           picture('mame', have_png, 'Chart 5: Full MAME Oracle Coverage across 3,418 driver families and 43,616 sets', 960),
           '\n'.join(cat_rows), top_cpus, top_devs)
    )
    out['mame.html'] = page('xspe progress: Full MAME Oracle', body)
    return out


def mame_page(data, stamp, have_png):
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
