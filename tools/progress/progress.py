#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's progress map (about.html): measures an xspe tree into plain data (measure) and renders
clear, separated flat SVG charts (overview, Guest ISAs, Host Targets, Core Systems & OS, Shared
Devices, Full MAME Oracle Coverage) plus the optional detail cell map. Python 3 stdlib only."""

import os
import subprocess
import sys

sys.dont_write_bytecode = True   # no __pycache__ in tools/
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import devices       # noqa: E402
import hosts         # noqa: E402
import machines      # noqa: E402
import mame          # noqa: E402
import render        # noqa: E402
import rules         # noqa: E402
import scan          # noqa: E402

LARGE, MEDIUM = 700, 100
TODO_MAX = 5000

ISA_KINDS = (
    ('cpu', 'CPUs'),
    ('gpu', 'GPUs'),
    ('dsp', 'DSPs & TPUs'),
    ('vm', 'VMs & Bytecodes'),
    ('api', 'Graphics & Compute APIs'),
)


def _groups(names, done, groups):
    """{group: [done, total]} of parallel lists"""
    out = {}
    for _, d, g in zip(names, done, groups):
        v = out.setdefault(g, [0, 0])
        v[0] += 1 if d else 0
        v[1] += 1
    return out


def git(root, *args):
    try:
        return subprocess.run(['git', '-C', root] + list(args), check=True, capture_output=True,
                              text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ''


def measure(root):
    """everything the progress tracker shows, measured live from the xspe tree at ROOT"""
    tree = scan.Tree(root)
    isas = {}
    for name, m in scan.measure_isas(tree, rules.ISAS).items():
        r = rules.ISAS.get(name)
        forms = m['forms']
        kind = r.get('kind', 'cpu') if r is not None else m.get('kind', 'cpu')
        if r is not None:
            note = r.get('note', '')
            source = 'rule'
        elif m.get('auto'):
            note = 'auto-discovered (%s)' % m['auto']
            source = 'auto'
        else:
            note = 'no forms discovered'
            source = 'missing'
        isas[name] = {
            'kind': kind,
            'done': len(m['done']),
            'total': len(forms),
            'source': source,
            'note': note,
            'todo': [f for f in forms if f not in m['done']],
            'groups': _groups(forms, [f in m['done'] for f in forms],
                              [m.get('groups', {}).get(f, '') for f in forms]),
        }

    kinds = {n: v['kind'] for n, v in isas.items()}
    ms, shared, funcs = machines.measure_machines(tree, rules, kinds)
    os_layers = machines.discover_os_layers(tree, ms)
    out_m = {}
    for n, v in ms.items():
        out_m[n] = {
            'skeleton': v['skeleton'],
            'components': v['components'],
            'category': v['category'],
            'tier': v['tier'],
            'guests': v['guests'],
            'rec_guests': v['rec_guests'],
            'rec_hosts': v['rec_hosts'],
            'os_layers': v['os_layers'],
            'areas': v['areas'],
            'shared_areas': sorted(a.split('/')[1] for a in v['areas']
                                   if a.startswith('sys/') and a.split('/')[1] in shared),
        }

    out_f = {}
    for system, tables in funcs.items():
        out_f[system] = []
        for t in tables:
            row = {
                'name': t['name'],
                'source': t['source'],
                'done': sum(1 for _, d in t['cells'] if d),
                'total': len(t['cells']),
                'groups': _groups([k for k, _ in t['cells']], [d for _, d in t['cells']], t['groups']),
            }
            row['todo'] = [k for k, d in t['cells'] if not d] if len(t['cells']) <= TODO_MAX else []
            out_f[system].append(row)

    hosts_data = hosts.measure(tree)
    devs_data = devices.measure(tree, out_m)
    mame_data = mame.measure(tree)

    with_tables = set(out_f)
    gaps = []
    for n, v in sorted(isas.items()):
        if v['total'] == 0:
            gaps.append('ISA %s: no forms discovered' % n)
    for n, v in sorted(out_m.items()):
        if v['skeleton']:
            continue
        if n not in with_tables and not (set(v['shared_areas']) & with_tables):
            gaps.append('machine %s: no committed OS function table (hardware components only)' % n)

    d = sum(v['done'] for v in isas.values())
    t = sum(v['total'] for v in isas.values())
    cd = sum(sum(v['components'].values()) for v in out_m.values())
    ct = sum(len(v['components']) for v in out_m.values())
    fd = sum(x['done'] for ts in out_f.values() for x in ts)
    ft = sum(x['total'] for ts in out_f.values() for x in ts)

    tier_counts = {k: 0 for k, _ in machines.MATURITY_TIERS}
    for v in out_m.values():
        tier_counts[v['tier']] = tier_counts.get(v['tier'], 0) + 1
    n_sys = len(out_m)
    n_native = tier_counts['native_multi'] + tier_counts['native_x86']
    n_active = n_native + tier_counts['active_interp']

    return {
        'isas': isas,
        'hosts': hosts_data,
        'machines': out_m,
        'os_layers': os_layers,
        'shared': shared,
        'functions': out_f,
        'devices': devs_data,
        'mame': mame_data,
        'gaps': gaps,
        'tiers': tier_counts,
        'totals': {
            'isas': [d, t],
            'hosts_rec': hosts_data['totals']['rec'],
            'hosts_present': hosts_data['totals']['present'],
            'hosts_os': hosts_data['totals']['os'],
            'hosts_isel': hosts_data['totals']['isel_cpu'],
            'systems_native': [n_native, n_sys],
            'systems_active': [n_active, n_sys],
            'components': [cd, ct],
            'functions': [fd, ft],
            'machines': [cd, ct],   # hardware components only (OS HLE tables kept separate)
            'devices': [devs_data['total'], devs_data['total']],
        },
    }


def export_json_data(data, stamp):
    """strip internal MAME driver array so progress.json stays compact and clean"""
    out = dict(data)
    m = dict(data['mame'])
    m.pop('_drivers', None)
    out['mame'] = m
    out['generated'] = {'commit': stamp}
    return out


# ---- Clean, direct flat SVG charts (no opaque green-square walls, no visual clutter) ----

def overview_svg(data, stamp=''):
    """Main overview chart: 6 cleanly separated bars showing real maturity at a glance."""
    t = data['totals']
    tr = data['tiers']
    h = data['hosts']
    md = data['mame']
    n_sys = len(data['machines'])
    n_isas = len(data['isas'])
    dev_tot = data['devices']['total']

    id_done, id_tot = t['isas']
    rec_d, rec_t = h['totals']['rec']
    isel_d, isel_t = h['totals']['isel_cpu']
    os_d, os_t = h['totals']['os']
    pr_d, pr_t = h['totals']['present']
    fd, ft = t['functions']
    cd, ct = t['components']

    m_sd = md['status_drivers']
    m_ss = md['status_sets']
    m_drv_tot = sum(m_sd.values())
    m_set_tot = sum(m_ss.values())

    sections = [
        {
            'title': '1. Guest ISAs (src/isa)',
            'right': '%d ISAs' % n_isas,
            'rows': [{
                'label': 'Instruction semantics',
                'segments': [(id_done, 'g', 'with semantics'), (id_tot - id_done, 'off', 'remaining')],
                'value': '%.1f%% (%d / %d forms)' % (render.pct(id_done, id_tot), id_done, id_tot),
                'title': 'Guest ISAs: %d/%d forms with semantics across %d ISAs' % (id_done, id_tot, n_isas),
            }],
        },
        {
            'title': '2. Host Targets (4 layers)',
            'rows': [
                {
                    'label': 'Native recomp (src/rec)',
                    'segments': [
                        (sum(1 for x in h['rec'] if x['tier'] == 'full'), 'g', 'full'),
                        (sum(1 for x in h['rec'] if x['tier'] == 'active'), 'b', 'active'),
                        (sum(1 for x in h['rec'] if x['tier'] == 'isel_only'), 'off', 'isel only'),
                    ],
                    'value': '%d / %d CPU hosts (%s)' % (
                        rec_d, rec_t, ', '.join(x['id'] for x in h['rec'] if x['tier'] != 'isel_only') or 'none'),
                },
                {
                    'label': 'isel host tiles (CPU)',
                    'segments': [(isel_d, 'g', 'SAT host'), (isel_t - isel_d, 'y', 'scalar tiles')],
                    'value': '%d SAT + %d scalar (%d total)' % (isel_d, isel_t - isel_d, isel_t),
                },
                {
                    'label': 'Host OS (resolute)',
                    'segments': [(os_d, 'g', 'active'), (max(0, os_t - os_d), 'off', 'todo')],
                    'value': '%d / %d (%s)' % (os_d, os_t, ', '.join(x['id'] for x in h['resolute']['os'])),
                },
                {
                    'label': 'GPU presenters (present)',
                    'segments': [
                        (sum(1 for x in h['present'] if x['tier'] == 'full'), 'g', 'full + raster'),
                        (sum(1 for x in h['present'] if x['tier'] == 'presenter'), 'b', 'presenter'),
                        (sum(1 for x in h['present'] if x['tier'] == 'bringup'), 'o', 'bring-up'),
                    ],
                    'value': '%d / %d active (%d bring-up)' % (
                        pr_d, pr_t, sum(1 for x in h['present'] if x['tier'] == 'bringup')),
                },
            ],
        },
        {
            'title': '3. Core Systems (src/sys + src/os) vs OS HLE Tables',
            'right': '%d machines, %d OS layer%s' % (n_sys, len(data['os_layers']), '' if len(data['os_layers']) == 1 else 's'),
            'rows': [
                {
                    'label': 'Machines by maturity',
                    'segments': [
                        (tr['native_multi'], 'g', 'multi-host native'),
                        (tr['native_x86'], 'b', 'x86 native'),
                        (tr['active_interp'], 'y', 'active interpreter'),
                        (tr['partial'], 'o', 'bring-up / headless'),
                        (tr['skeleton'], 'sk', 'skeleton'),
                    ],
                    'value': '%d multi, %d x86 nat, %d interp, %d part.' % (
                        tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial']),
                    'title': 'Multi-host native: %d | x86 native: %d | Active interpreter: %d | Bring-up/headless: %d | Skeleton: %d'
                             % (tr['native_multi'], tr['native_x86'], tr['active_interp'], tr['partial'], tr['skeleton']),
                },
                {
                    'label': 'Hardware components',
                    'segments': [(cd, 'g', 'present'), (ct - cd, 'off', 'absent')],
                    'value': '%.1f%% (%d / %d checks)' % (render.pct(cd, ct), cd, ct),
                },
                {
                    'label': 'OS HLE function tables',
                    'segments': [(fd, 'b', 'answered'), (ft - fd, 'off', 'unimplemented')],
                    'value': '%.1f%% (%d / %d functions)' % (render.pct(fd, ft), fd, ft),
                    'title': 'Committed OS HLE tables (separate from hardware machines; dominated by Orbis 36.7k NIDs)',
                },
            ],
        },
        {
            'title': '4. Shared Devices (src/dev)',
            'rows': [{
                'label': 'Reusable peripheral chips',
                'segments': [
                    (data['devices']['counts'].get('audio', 0), 'g', 'audio'),
                    (data['devices']['counts'].get('io', 0) + data['devices']['counts'].get('usb', 0), 'b', 'io/usb'),
                    (data['devices']['counts'].get('timer', 0) + data['devices']['counts'].get('irq', 0), 'y', 'timer/irq'),
                    (data['devices']['counts'].get('storage', 0), 'o', 'storage'),
                    (data['devices']['counts'].get('video', 0) + data['devices']['counts'].get('gpu', 0), 'off', 'video/gpu'),
                    (sum(v for k, v in data['devices']['counts'].items()
                         if k not in ('audio', 'io', 'usb', 'timer', 'irq', 'storage', 'video', 'gpu')), 'sk', 'bus/soc/other'),
                ],
                'value': '%d chips across %d categories' % (dev_tot, len(data['devices']['categories'])),
            }],
        },
        {
            'title': '5. Full MAME Oracle Catalog (%d drivers, %d sets)' % (m_drv_tot, m_set_tot),
            'rows': [
                {
                    'label': 'MAME driver families',
                    'segments': [
                        (m_sd['active'], 'g', 'active'),
                        (m_sd['ready'], 'b', 'ready'),
                        (m_sd['missing'], 'off', 'missing chips'),
                        (m_sd['skeleton'], 'sk', 'MAME skeleton'),
                    ],
                    'value': '%d active, %d ready / %d drivers' % (m_sd['active'], m_sd['ready'], m_drv_tot),
                },
                {
                    'label': 'MAME machine sets',
                    'segments': [
                        (m_ss['active'], 'g', 'active'),
                        (m_ss['ready'], 'b', 'ready'),
                        (m_ss['missing'], 'off', 'missing chips'),
                        (m_ss['skeleton'], 'sk', 'MAME skeleton'),
                    ],
                    'value': '%d active, %d ready / %d sets' % (m_ss['active'], m_ss['ready'], m_set_tot),
                },
            ],
        },
    ]

    legend = [
        ('g', 'Done / Multi-host Native / Active'),
        ('b', 'x86 Native / Ready / HLE'),
        ('y', 'Active Interpreter / Scalar Tiles'),
        ('o', 'Bring-up / Partial'),
        ('off', 'Remaining / Missing Chips'),
        ('sk', 'Skeleton'),
    ]
    sub = 'Measured live from xspe (%s) — each layer kept separate, no mixed denominators' % (stamp or 'working tree')
    return render.bars_svg('xspe progress overview', sub, sections, legend=legend)


def isas_svg(data, stamp=''):
    """Chart 1: Guest ISAs by kind + incomplete ISAs."""
    by_kind = {k: [0, 0, 0] for k, _ in ISA_KINDS}  # [done, total, count]
    incomplete = []
    for n, v in data['isas'].items():
        k = v['kind'] if v['kind'] in by_kind else 'cpu'
        by_kind[k][0] += v['done']
        by_kind[k][1] += v['total']
        by_kind[k][2] += 1
        if v['total'] > 0 and v['done'] < v['total']:
            incomplete.append((v['total'] - v['done'], n, v))

    kind_rows = []
    for k, label in ISA_KINDS:
        d, tot, cnt = by_kind[k]
        if cnt == 0:
            continue
        kind_rows.append({
            'label': '%s (%d)' % (label, cnt),
            'segments': [(d, 'g', 'done'), (tot - d, 'off', 'todo')],
            'value': '%.1f%% (%d / %d)' % (render.pct(d, tot), d, tot),
        })

    incomplete.sort(key=lambda x: (-x[0], x[1]))
    inc_rows = []
    for rem, n, v in incomplete[:16]:
        inc_rows.append({
            'label': '%s (%s)' % (n, v['kind']),
            'segments': [(v['done'], 'g', 'done'), (rem, 'off', 'todo')],
            'value': '%.1f%% (%d / %d, -%d)' % (render.pct(v['done'], v['total']), v['done'], v['total'], rem),
        })

    id_done, id_tot = data['totals']['isas']
    secs = [{'title': 'By ISA kind', 'right': '%.2f%% (%d/%d)' % (render.pct(id_done, id_tot), id_done, id_tot),
             'rows': kind_rows}]
    if inc_rows:
        secs.append({'title': 'ISAs with remaining forms (top %d by forms left)' % len(inc_rows),
                     'note': '%d of %d ISAs are at 100%% of their declared table' % (
                         len(data['isas']) - len(incomplete), len(data['isas'])),
                     'rows': inc_rows})
    return render.bars_svg(
        'Chart 1: Guest ISAs (src/isa)',
        'Semantics implemented vs declared forms (%d ISAs at %s)' % (len(data['isas']), stamp or 'HEAD'),
        secs,
        legend=[('g', 'Forms with semantics'), ('off', 'Remaining / refused')],
    )


def hosts_svg(data, stamp=''):
    """Chart 2: Host Targets across the 4 separated host layers."""
    h = data['hosts']
    max_g = max([len(x['guests']) for x in h['rec']] + [1])
    rec_rows = []
    for x in sorted(h['rec'], key=lambda r: (-len(r['guests']), r['id'])):
        cls = 'g' if x['tier'] == 'full' else ('b' if x['tier'] == 'active' else 'off')
        g_cnt = len(x['guests'])
        segs = [(g_cnt, cls, x['tier'])] if g_cnt else []
        rec_rows.append({
            'label': x['id'],
            'segments': segs,
            'max_scale': max_g,
            'value': ('%d guests (%s)' % (g_cnt, ', '.join(x['guests'][:5]) + ('...' if g_cnt > 5 else ''))
                      if g_cnt else 'isel tiles only (0 rec pairs)'),
            'title': '%s: %s — guests: %s' % (x['id'], x['tier'], ', '.join(x['guests']) or 'none'),
        })

    isel_cpu = h['isel']['cpu']
    isel_gpu = h['isel']['gpu']
    isel_rows = [
        {
            'label': 'CPU host tile layers',
            'segments': [
                (sum(1 for x in isel_cpu if x['sat_host'] and x['vec']), 'g', 'SAT + vec'),
                (sum(1 for x in isel_cpu if x['sat_host'] and not x['vec']), 'b', 'SAT scalar'),
                (sum(1 for x in isel_cpu if not x['sat_host']), 'y', 'scalar tiles'),
            ],
            'value': '%d SAT+vec, %d SAT, %d scalar (%d)' % (
                sum(1 for x in isel_cpu if x['sat_host'] and x['vec']),
                sum(1 for x in isel_cpu if x['sat_host'] and not x['vec']),
                sum(1 for x in isel_cpu if not x['sat_host']),
                len(isel_cpu)),
        },
        {
            'label': 'GPU / shader tile layers',
            'segments': [
                (sum(1 for x in isel_gpu if x['sat_host']), 'g', 'define-isel-host'),
                (sum(1 for x in isel_gpu if not x['sat_host']), 'y', 'direct tiles'),
            ],
            'value': '%d SAT-backed / %d GPU isel (+%d grv)' % (
                sum(1 for x in isel_gpu if x['sat_host']), len(isel_gpu), len(h['isel']['grv'])),
        },
    ]

    os_rows = []
    max_f = max([x['files'] for x in h['resolute']['os']] + [1])
    for x in h['resolute']['os']:
        os_rows.append({
            'label': x['id'],
            'segments': [(x['files'] or 1, 'g', 'active')],
            'max_scale': max_f,
            'value': '%d C/ObjC files%s' % (x['files'], ' + hostisa' if x['hostisa'] else ''),
        })

    pres = h['present']
    p_full = [x['id'] for x in pres if x['tier'] == 'full']
    p_pres = [x['id'] for x in pres if x['tier'] == 'presenter']
    p_bu = [x['id'] for x in pres if x['tier'] == 'bringup']
    pres_rows = [
        {
            'label': 'GPU presenters (XSPE_GPU)',
            'segments': [(len(p_full), 'g', 'full + raster'), (len(p_pres), 'b', 'presenter'), (len(p_bu), 'o', 'bring-up')],
            'value': '%d full+raster, %d presenter, %d bring-up' % (len(p_full), len(p_pres), len(p_bu)),
            'title': 'Full+raster: %s | Presenter: %s | Bring-up: %s' % (', '.join(p_full), ', '.join(p_pres), ', '.join(p_bu)),
        },
    ]

    secs = [
        {'title': 'Native Recompiler Backends (src/rec/)', 'rows': rec_rows},
        {'title': 'Instruction Selection Host Layers (src/isel/)', 'rows': isel_rows},
        {'title': 'Host OS Platforms (tools/ctil/resolute/ + src/hostisa/)', 'rows': os_rows},
        {'title': 'Host GPU Presenters (src/present/)', 'rows': pres_rows},
    ]
    return render.bars_svg(
        'Chart 2: Host Targets (4 layers)',
        'Auto-discovered separately from guest ISAs (%s)' % (stamp or 'HEAD'),
        secs,
        legend=[('g', 'Full Native / SAT+Vec / Full+Raster'), ('b', 'Active Native / Presenter'),
                ('y', 'Scalar isel only'), ('o', 'Bring-up / Refused'), ('off', 'No rec backend yet')],
    )


def systems_svg(data, stamp=''):
    """Chart 3: Core Systems by Category & Maturity Tier + Separate OS HLE Function Tables."""
    by_cat = {k: {t: 0 for t, _ in machines.MATURITY_TIERS} for k, _ in machines.SYSTEM_CATEGORIES}
    for v in data['machines'].values():
        c = v['category']
        if c in by_cat:
            by_cat[c][v['tier']] += 1

    cat_rows = []
    max_c = max([sum(d.values()) for d in by_cat.values()] + [1])
    for k, label in machines.SYSTEM_CATEGORIES:
        d = by_cat[k]
        tot = sum(d.values())
        if tot == 0:
            continue
        nat = d['native_multi'] + d['native_x86']
        cat_rows.append({
            'label': label,
            'segments': [
                (d['native_multi'], 'g', 'multi-host native'),
                (d['native_x86'], 'b', 'x86 native'),
                (d['active_interp'], 'y', 'active interpreter'),
                (d['partial'], 'o', 'bring-up / headless'),
                (d['skeleton'], 'sk', 'skeleton'),
            ],
            'max_scale': max_c,
            'value': '%d total (%d native, %d interp, %d partial)' % (tot, nat, d['active_interp'], d['partial']),
        })

    fn_rows = []
    for system, tables in sorted(data['functions'].items()):
        for tb in tables:
            fn_rows.append({
                'label': '%s %s' % (system, tb['name']),
                'segments': [(tb['done'], 'b', 'answered'), (tb['total'] - tb['done'], 'off', 'todo')],
                'value': '%.1f%% (%d / %d)' % (render.pct(tb['done'], tb['total']), tb['done'], tb['total']),
            })

    tr = data['tiers']
    secs = [
        {
            'title': 'Core Systems in src/sys/ (%d machines, %d OS layer%s in src/os/)' % (
                len(data['machines']), len(data['os_layers']), '' if len(data['os_layers']) == 1 else 's'),
            'note': 'Multi-host native: %s' % (
                ', '.join(sorted(k for k, v in data['machines'].items() if v['tier'] == 'native_multi')) or 'none'),
            'rows': cat_rows,
        },
    ]
    if fn_rows:
        fd, ft = data['totals']['functions']
        secs.append({
            'title': 'OS HLE Function Tables (tracked separately from hardware machines)',
            'right': '%.1f%% (%d / %d)' % (render.pct(fd, ft), fd, ft),
            'rows': fn_rows,
        })

    return render.bars_svg(
        'Chart 3: Core Systems & OS Layers',
        'End-to-end maturity from xspe src/sys/, src/os/ and src/rec/ (%s)' % (stamp or 'HEAD'),
        secs,
        legend=[('g', 'Multi-host native'), ('b', 'x86 native / OS HLE'), ('y', 'Active interpreter'),
                ('o', 'Bring-up / headless'), ('off', 'Unimplemented HLE'), ('sk', 'Skeleton')],
    )


def devices_svg(data, stamp=''):
    """Chart 4: Shared Machine Components / Devices (src/dev/) by official category."""
    dv = data['devices']
    cats = dv.get('categories') or [k for k, _ in devices.CATEGORIES if dv['by_category'].get(k)]
    max_n = max([dv['counts'].get(k, 0) for k in cats] + [1])
    rows = []
    for k in cats:
        label = devices.category_label(k)
        items = dv['by_category'].get(k, [])
        if not items:
            continue
        wired = sum(1 for x in items if x['used_by'])
        unwired = len(items) - wired
        rows.append({
            'label': '%s (%s/)' % (label, k),
            'segments': [(wired, 'g', 'wired in src/sys'), (unwired, 'b', 'standalone / tested')],
            'max_scale': max_n,
            'value': '%d chip%s (%d wired)' % (len(items), '' if len(items) == 1 else 's', wired),
            'title': '%s (%s/): %s' % (label, k, ', '.join(x['id'] for x in items)),
        })
    return render.bars_svg(
        'Chart 4: Shared Devices (src/dev/)',
        '%d reusable hardware chips across %d active categories (%s)' % (dv['total'], len(rows), stamp or 'HEAD'),
        [{'title': 'Devices by src/dev/ category', 'rows': rows}],
        legend=[('g', 'Wired into >=1 src/sys machine'), ('b', 'Implemented & unit-tested chip')],
    )


def mame_svg(data, stamp=''):
    """Chart 5: Full MAME Oracle Coverage (all 3,418 driver families & all 43,616 machine sets)."""
    md = data['mame']
    by_cat = md['by_category']
    tot_d = sum(md['status_drivers'].values())
    tot_s = sum(md['status_sets'].values())

    max_d = max([r['drivers'] for r in by_cat.values()] + [1])
    max_s = max([r['sets'] for r in by_cat.values()] + [1])
    drv_rows = []
    set_rows = []
    for k, label in mame.CATEGORIES:
        r = by_cat[k]
        sd = r['status_drivers']
        ss = r['status_sets']
        drv_rows.append({
            'label': label,
            'segments': [(sd['active'], 'g', 'active'), (sd['ready'], 'b', 'ready'),
                         (sd['missing'], 'off', 'missing'), (sd['skeleton'], 'sk', 'skeleton')],
            'max_scale': max_d,
            'value': '%d active, %d ready / %d' % (sd['active'], sd['ready'], r['drivers']),
        })
        set_rows.append({
            'label': label,
            'segments': [(ss['active'], 'g', 'active'), (ss['ready'], 'b', 'ready'),
                         (ss['missing'], 'off', 'missing'), (ss['skeleton'], 'sk', 'skeleton')],
            'max_scale': max_s,
            'value': '%d active, %d ready / %d' % (ss['active'], ss['ready'], r['sets']),
        })

    secs = [
        {'title': 'By MAME Driver Family (%d drivers total)' % tot_d,
         'right': '%d active, %d ready' % (md['status_drivers']['active'], md['status_drivers']['ready']),
         'rows': drv_rows},
        {'title': 'By MAME Machine Sets (%d sets: %d parents + %d clones)' % (
            tot_s, md['totals']['parents'], md['totals']['clones']),
         'right': '%d active, %d ready' % (md['status_sets']['active'], md['status_sets']['ready']),
         'rows': set_rows},
    ]
    return render.bars_svg(
        'Chart 5: Full MAME Oracle Coverage',
        'Catalog %s cross-linked live against xspe (%s)' % (md.get('source', ''), stamp or 'HEAD'),
        secs,
        legend=[('g', 'Implemented / Active in xspe'), ('b', 'Ready (all CPUs + tracked chips in xspe)'),
                ('off', 'Missing CPU or peripheral chips'), ('sk', 'MAME skeleton')],
    )


# ---- Legacy overview panels & detail map panels (used by detail.svg and test-progress.py) ----

def panels(data):
    """treemap panels for detail.svg"""
    comp_labels = {c['key']: c['label'] for c in rules.COMPONENTS}
    isa_tiles = {'large': [], 'medium': [], 'small': []}
    for n, v in sorted(data['isas'].items()):
        title = '%s (%s): %d/%d forms with semantics (%.1f%%)' % (n, v['kind'], v['done'], v['total'],
                                                                 render.pct(v['done'], v['total']))
        if v['note']:
            title += '\n' + v['note']
        tile = {'label': n, 'done': v['done'], 'total': v['total'], 'title': title, 'note': v['note'],
                'todo': v['todo']}
        isa_tiles['large' if v['total'] >= LARGE else 'medium' if v['total'] >= MEDIUM else 'small'].append(tile)
    comp_tiles = []
    for n, v in sorted(data['machines'].items()):
        have = [comp_labels[k] for k, ok in v['components'].items() if ok]
        lack = [comp_labels[k] for k, ok in v['components'].items() if not ok]
        title = '%s (%s): %d/%d components' % (n, v.get('tier', ''), len(have), len(v['components']))
        comp_tiles.append({'label': n, 'done': len(have), 'total': len(v['components']), 'title': title,
                           'todo': lack, 'note': 'a skeleton' if v['skeleton'] else ''})
    fn_tiles = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for t in tables:
            label = '%s %s%s' % (system, t['name'], ' (%s)' % ', '.join(by) if by else '')
            title = '%s: %d/%d answered (%.1f%%)\ntable: %s' % (label, t['done'], t['total'],
                                                               render.pct(t['done'], t['total']), t['source'])
            fn_tiles.append({'label': label, 'done': t['done'], 'total': t['total'], 'title': title,
                             'todo': t['todo'], 'note': ''})
    return [
        {'title': 'ISAs', 'sections': [
            {'title': 'Large ISAs', 'tiles': isa_tiles['large'], 'half': True, 'what': 'ISA'},
            {'title': 'Medium ISAs', 'tiles': isa_tiles['medium'], 'half': True, 'what': 'ISA'},
            {'title': 'Small ISAs', 'tiles': isa_tiles['small'], 'what': 'ISA', 'height': 150}]},
        {'title': 'Core Systems (Components)', 'sections': [
            {'title': 'Hardware components', 'tiles': comp_tiles, 'layout': 'grid', 'tile': (111, 30), 'what': 'machine',
             'note': 'one cell each: ' + ', '.join(c['label'] for c in rules.COMPONENTS)}]},
        {'title': 'OS HLE Functions', 'sections': [
            {'title': 'Committed OS tables', 'tiles': fn_tiles, 'what': 'table', 'height': 260}]},
    ]


def detail_panels(data):
    """the detail map's panels: each function table's groups, then each ISA's groups"""
    fn_secs = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for t in tables:
            tiles = []
            for g, (d, n) in sorted(t['groups'].items()):
                tiles.append({'label': g or t['name'], 'done': d, 'total': n,
                              'title': '%s %s, %s: %d/%d answered (%.1f%%)' % (system, t['name'], g or t['name'],
                                                                             d, n, render.pct(d, n))})
            fn_secs.append({'title': '%s %s%s' % (system, t['name'], ' (%s)' % ', '.join(by) if by else ''),
                            'note': 'table: %s' % t['source'], 'tiles': tiles})
    isa_secs, single = [], []
    for n, v in sorted(data['isas'].items(), key=lambda kv: (-kv[1]['total'], kv[0])):
        if not v['total']:
            continue
        groups = v.get('groups') or {'': [v['done'], v['total']]}
        if len(groups) == 1:
            single.append({'label': n, 'done': v['done'], 'total': v['total'],
                           'title': '%s (%s): %d/%d forms with semantics (%.1f%%)' % (n, v['kind'], v['done'],
                                                                                    v['total'],
                                                                                    render.pct(v['done'], v['total']))})
            continue
        tiles = [{'label': g or 'other', 'done': d, 'total': t,
                  'title': '%s, %s: %d/%d forms with semantics (%.1f%%)' % (n, g or 'other', d, t, render.pct(d, t))}
                 for g, (d, t) in sorted(groups.items())]
        isa_secs.append({'title': '%s (%s)' % (n, v['kind']), 'tiles': tiles})
    isa_secs.append({'title': 'ISAs of one group', 'tiles': single,
                     'note': 'the tables give these no class or encoding family: a tile each'})
    return [{'title': 'OS functions in detail', 'sections': fn_secs,
             'note': 'a cell a function, IPC command, SVC or hook; a tile a library, interface, module or family'},
            {'title': 'ISAs in detail', 'sections': isa_secs,
             'note': 'a cell a form; a tile an encoding class, unit, extension or table file, as the tables give'}]
