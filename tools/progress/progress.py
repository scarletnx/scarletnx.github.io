#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's progress map (about.html): measures an xspe tree into plain data (measure) — Guest ISAs,
4-layer Host Targets, 1/2-level Core Systems & OS layers, 3-state OS HLE (with deferred WebKit
separated), Shared Devices, unverified test coverage, and Full MAME Oracle Coverage (43k+ sets) —
and builds treemap panels (progress.svg, detail.svg, mame.svg) plus plain HTML pages. Stdlib only."""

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

# WebKit / browser engine libraries deferred (not targeted now) — excluded from the active OS HLE
# denominator and reported transparently alongside it so game-facing OS HLE counts stay honest.
_DEFERRED_HLE_SUBSTR = ('webkit', 'webcore', 'javascriptcore', 'nkweb', 'webrtc')
_DEFERRED_HLE_EXACT = {'libscejsc', 'libkernel_web'}


def is_deferred_hle_group(group_name):
    """True for WebKit / JSC / WebRTC browser engine libraries deferred from active OS HLE counts."""
    low = (group_name or '').lower()
    if low in _DEFERRED_HLE_EXACT:
        return True
    return any(tok in low for tok in _DEFERRED_HLE_SUBSTR)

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
    has_tests_isa = os.path.isdir(os.path.join(root, 'tests', 'isa'))
    has_tests_sys = os.path.isdir(os.path.join(root, 'tests', 'sys'))
    has_tests_dev = os.path.isdir(os.path.join(root, 'tests', 'dev'))
    tested_isas = set(tree.dirs('tests/isa')) if has_tests_isa else set()
    tested_sys = set(tree.dirs('tests/sys')) if has_tests_sys else set()
    tested_devs = set()
    if has_tests_dev:
        for entry in os.listdir(os.path.join(root, 'tests', 'dev')):
            tested_devs.add(os.path.splitext(entry)[0])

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
            'tested': (name in tested_isas) if has_tests_isa else None,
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
        short = n.split('/')[0]
        is_tested = (n in tested_sys or short in tested_sys or tree.exists('tests/sys/' + n)) if has_tests_sys else None
        out_m[n] = {
            'skeleton': v['skeleton'],
            'components': v['components'],
            'category': v['category'],
            'tier': v['tier'],
            'tested': is_tested,
            'guests': v['guests'],
            'rec_guests': v['rec_guests'],
            'rec_hosts': v['rec_hosts'],
            'os_layers': v['os_layers'],
            'areas': v['areas'],
            'shared_areas': sorted(a.split('/')[1] for a in v['areas']
                                   if a.startswith('sys/') and a.split('/')[1] in shared),
        }

    out_f = {}
    deferred_funcs = 0
    deferred_libs = []
    for system, tables in funcs.items():
        out_f[system] = []
        for t in tables:
            states = t.get('states') or [('impl' if ok else 'unimpl') for _, ok in t['cells']]
            active_cells = []
            active_states = []
            active_groups = []
            def_done, def_tot = 0, 0
            def_grps = {}
            for (k, ok), st, g in zip(t['cells'], states, t['groups']):
                if is_deferred_hle_group(g):
                    def_tot += 1
                    if st == 'impl':
                        def_done += 1
                    v = def_grps.setdefault(g, [0, 0])
                    v[0] += 1 if st == 'impl' else 0
                    v[1] += 1
                else:
                    active_cells.append((k, st == 'impl'))
                    active_states.append(st)
                    active_groups.append(g)
            row = {
                'name': t['name'],
                'source': t['source'],
                'done': sum(1 for st in active_states if st == 'impl'),
                'stub': sum(1 for st in active_states if st == 'stub'),
                'total': len(active_cells),
                'groups': _groups([k for k, _ in active_cells], [st == 'impl' for st in active_states], active_groups),
                'deferred_done': def_done,
                'deferred_total': def_tot,
                'deferred_groups': def_grps,
            }
            row['todo'] = [k for (k, _), st in zip(active_cells, active_states) if st != 'impl'] if len(active_cells) <= TODO_MAX else []
            out_f[system].append(row)
            deferred_funcs += def_tot
            for dg, (_, dtot) in sorted(def_grps.items(), key=lambda kv: (-kv[1][1], kv[0])):
                deferred_libs.append((system, dg, dtot))

    hosts_data = hosts.measure(tree)
    devs_data = devices.measure(tree, out_m)
    for item in devs_data['items']:
        item['tested'] = (item['id'] in tested_devs or tree.exists('tests/dev/' + item['id'])) if has_tests_dev else None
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
    fs = sum(x.get('stub', 0) for ts in out_f.values() for x in ts)
    ft = sum(x['total'] for ts in out_f.values() for x in ts)

    unverified = {
        'isas': sorted(n for n, v in isas.items() if v['tested'] is False),
        'machines': sorted(n for n, v in out_m.items() if v['tested'] is False),
        'devices': sorted(x['id'] for x in devs_data['items'] if x['tested'] is False),
        'checked': has_tests_isa or has_tests_sys or has_tests_dev,
    }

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
        'deferred_hle': {'total': deferred_funcs, 'libs': deferred_libs},
        'unverified': unverified,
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
            'functions_stub': [fs, ft],
            'functions_deferred': [0, deferred_funcs],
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


# ---- Treemap panels (progress.svg, detail.svg, mame.svg) ----

def panels(data):
    """overview treemap panels for progress.svg (and top of detail.svg)"""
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

    h = data['hosts']
    host_tiles = [
        {'label': 'Native rec', 'done': h['totals']['rec'][0], 'total': h['totals']['rec'][1],
         'title': 'Native recompiler backends: %d/%d active' % tuple(h['totals']['rec'])},
        {'label': 'isel CPU', 'done': h['totals']['isel_cpu'][0], 'total': h['totals']['isel_cpu'][1],
         'title': 'CPU isel SAT backends: %d/%d' % tuple(h['totals']['isel_cpu'])},
        {'label': 'Host OS', 'done': h['totals']['os'][0], 'total': h['totals']['os'][1],
         'title': 'Host OS platforms (resolute): %d/%d' % tuple(h['totals']['os'])},
        {'label': 'GPU present', 'done': h['totals']['present'][0], 'total': h['totals']['present'][1],
         'title': 'Host GPU presenters: %d/%d active' % tuple(h['totals']['present'])},
    ]

    comp_tiles = []
    for n, v in sorted(data['machines'].items()):
        have = [comp_labels[k] for k, ok in v['components'].items() if ok]
        lack = [comp_labels[k] for k, ok in v['components'].items() if not ok]
        title = '%s (%s): %d/%d components' % (n, v.get('tier', ''), len(have), len(v['components']))
        comp_tiles.append({'label': n, 'done': len(have), 'total': len(v['components']), 'title': title,
                           'todo': lack, 'note': 'a skeleton' if v['skeleton'] else ''})

    dev_tiles = []
    for k in data['devices']['categories']:
        items = data['devices']['by_category'].get(k, [])
        wired = sum(1 for x in items if x['used_by'])
        dev_tiles.append({'label': '%s/' % k, 'done': wired, 'total': len(items),
                          'title': 'src/dev/%s/: %d/%d wired' % (k, wired, len(items))})

    fn_tiles = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for t in tables:
            label = '%s %s%s' % (system, t['name'], ' (%s)' % ', '.join(by) if by else '')
            title = '%s: %d impl, %d stub / %d (%.1f%%)\ntable: %s' % (
                label, t['done'], t.get('stub', 0), t['total'], render.pct(t['done'], t['total']), t['source'])
            fn_tiles.append({'label': label, 'done': t['done'], 'total': t['total'], 'title': title,
                             'todo': t['todo'], 'note': ''})

    out = [
        {'title': 'ISAs', 'sections': [
            {'title': 'Large ISAs', 'tiles': isa_tiles['large'], 'half': True, 'what': 'ISA'},
            {'title': 'Medium ISAs', 'tiles': isa_tiles['medium'], 'half': True, 'what': 'ISA'},
            {'title': 'Small ISAs', 'tiles': isa_tiles['small'], 'what': 'ISA', 'height': 150}]},
        {'title': 'Host Targets', 'sections': [
            {'title': 'Host layers', 'tiles': host_tiles, 'layout': 'grid', 'tile': (248, 34),
             'note': 'src/rec/, src/isel/, tools/ctil/resolute/ and src/present/'}]},
        {'title': 'Core Systems (Components)', 'sections': [
            {'title': 'Hardware components', 'tiles': comp_tiles, 'layout': 'grid', 'tile': (111, 30), 'what': 'machine',
             'note': 'one cell each: ' + ', '.join(c['label'] for c in rules.COMPONENTS)}]},
        {'title': 'Shared Devices (src/dev/)', 'sections': [
            {'title': 'Wired peripheral chips by category', 'tiles': dev_tiles, 'layout': 'grid', 'tile': (165, 32)}]},
        {'title': 'OS HLE Functions (Active)', 'sections': [
            {'title': 'Committed game-facing OS tables', 'tiles': fn_tiles, 'what': 'table', 'height': 260}]},
    ]
    def_hle = data.get('deferred_hle') or {'total': 0, 'libs': []}
    if def_hle['total']:
        wk_tiles = [{'label': lib, 'done': 0, 'total': cnt,
                     'title': '%s (%s): 0/%d deferred (not targeted now)' % (lib, sysn, cnt)}
                    for sysn, lib, cnt in def_hle['libs']]
        out.append({'title': 'Deferred: WebKit / Browser Engine', 'sections': [
            {'title': 'Browser runtime libraries (excluded from active OS HLE)', 'tiles': wk_tiles, 'height': 140}]})
    return out


def mame_panels(data):
    """MAME Oracle treemap panels for mame.svg: all 43,616 machine sets (1 square per set) and all
    3,418 driver families (1 square per driver), green = active in xspe, blue = ready, grey = remaining."""
    md = data['mame']
    by_cat = md['by_category']
    set_tiles = []
    drv_tiles = []
    for ck, clabel in mame.CATEGORIES:
        r = by_cat[ck]
        ss = r['status_sets']
        sd = r['status_drivers']
        set_tiles.append({
            'label': clabel,
            'done': ss['active'],
            'ready': ss['ready'],
            'total': r['sets'],
            'title': '%s: %d active, %d ready, %d remaining / %d sets (%d parents + %d clones)'
                     % (clabel, ss['active'], ss['ready'], ss['missing'] + ss['skeleton'],
                        r['sets'], r['parents'], r['clones']),
        })
        drv_tiles.append({
            'label': clabel,
            'done': sd['active'],
            'ready': sd['ready'],
            'total': r['drivers'],
            'title': '%s: %d active, %d ready, %d missing, %d skeleton / %d drivers'
                     % (clabel, sd['active'], sd['ready'], sd['missing'], sd['skeleton'], r['drivers']),
        })
    return [
        {'title': 'MAME Oracle: Machine Sets (1 cell = 1 set)', 'sections': [
            {'title': 'All machine sets by category (green = active in xspe, blue = ready, grey = remaining)',
             'tiles': set_tiles, 'height': 700}]},
        {'title': 'MAME Oracle: Driver Families (1 cell = 1 driver)', 'sections': [
            {'title': 'All driver families by category (green = active in xspe, blue = ready, grey = remaining)',
             'tiles': drv_tiles, 'height': 260}]},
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
