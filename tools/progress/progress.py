#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's progress map (about.html): measures an xspe tree into plain data (measure) and lays it out
as the overview's panels (panels) and the detail map's (detail_panels). tools/gen-progress.py writes
the pictures and the pages. Python 3 and its standard library only."""

import os
import subprocess
import sys

sys.dont_write_bytecode = True   # no __pycache__ in tools/
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import machines      # noqa: E402
import mame          # noqa: E402
import render        # noqa: E402
import rules         # noqa: E402
import scan          # noqa: E402

# the ISA size classes of the map: a tile of each class is drawn in its own treemap, so a small ISA
# stays readable beside A64's or RDNA's thousands of forms
LARGE, MEDIUM = 700, 100


# a function table larger than this lists no names left, only its groups' counts
TODO_MAX = 5000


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
    """everything the map shows, from the tree at ROOT, as plain data (progress.json)"""
    tree = scan.Tree(root)
    isas = {}
    for name, m in scan.measure_isas(tree, rules.ISAS).items():
        r = rules.ISAS.get(name, {})
        forms = m['forms']
        isas[name] = {'kind': r.get('kind', 'cpu'), 'done': len(m['done']), 'total': len(forms),
                      'note': r.get('note', '') if not m.get('missing') else 'no rule in tools/progress/rules.py',
                      'todo': [f for f in forms if f not in m['done']],
                      'groups': _groups(forms, [f in m['done'] for f in forms],
                                        [m.get('groups', {}).get(f, '') for f in forms])}
    kinds = {n: v['kind'] for n, v in isas.items()}
    ms, shared, funcs = machines.measure_machines(tree, rules, kinds)
    out_m = {}
    for n, v in ms.items():
        out_m[n] = {'skeleton': v['skeleton'], 'components': v['components'],
                    'shared_areas': sorted(a.split('/')[1] for a in v['areas']
                                           if a.startswith('sys/') and a.split('/')[1] in shared)}
    out_f = {}
    for system, tables in funcs.items():
        out_f[system] = []
        for t in tables:
            row = {'name': t['name'], 'source': t['source'], 'done': sum(1 for _, d in t['cells'] if d),
                   'total': len(t['cells']),
                   'groups': _groups([k for k, _ in t['cells']], [d for _, d in t['cells']], t['groups'])}
            # the names left: listed for a table up to TODO_MAX entries (progress.json and the page stay
            # small); a larger one (orbis's NIDs) by group only
            row['todo'] = [k for k, d in t['cells'] if not d] if len(t['cells']) <= TODO_MAX else []
            out_f[system].append(row)
    with_tables = set(out_f)
    gaps = []
    for n, v in sorted(isas.items()):
        if v['total'] == 0:
            gaps.append('ISA %s: no table of its forms (%s)' % (n, v['note'] or 'no rule'))
    for n, v in sorted(out_m.items()):
        if v['skeleton']:
            continue
        if n not in with_tables and not (set(v['shared_areas']) & with_tables):
            gaps.append('machine %s: no committed table of its OS functions; its components only' % n)
    for n, v in sorted(shared.items()):
        if n not in with_tables:
            gaps.append('shared area %s (shared by %s): no committed table of its OS functions'
                        % (n, ', '.join(v['shared_by']) or 'no machine'))
    d = sum(v['done'] for v in isas.values())
    t = sum(v['total'] for v in isas.values())
    cd = sum(sum(v['components'].values()) for v in out_m.values())
    ct = sum(len(v['components']) for v in out_m.values())
    fd = sum(x['done'] for ts in out_f.values() for x in ts)
    ft = sum(x['total'] for ts in out_f.values() for x in ts)
    return {'isas': isas, 'machines': out_m, 'shared': shared, 'functions': out_f, 'gaps': gaps,
            'mame': mame.measure(tree),
            'totals': {'isas': [d, t], 'components': [cd, ct], 'functions': [fd, ft],
                       'machines': [cd + fd, ct + ft]}}


def panels(data):
    """the map's panels and sections from measure()'s data"""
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
        title = '%s: %d/%d components%s' % (n, len(have), len(v['components']),
                                            ' (a skeleton)' if v['skeleton'] else '')
        if have:
            title += '\nhas: ' + ', '.join(have)
        if lack:
            title += '\nnot yet: ' + ', '.join(lack)
        if v['shared_areas']:
            title += '\nwith the shared area ' + ', '.join(v['shared_areas'])
        comp_tiles.append({'label': n, 'done': len(have), 'total': len(v['components']), 'title': title,
                           'todo': lack, 'note': 'a skeleton' if v['skeleton'] else ''})
    fn_tiles = []
    for system, tables in sorted(data['functions'].items()):
        by = data['shared'].get(system, {}).get('shared_by')
        for t in tables:
            label = '%s %s%s' % (system, t['name'], ' (%s)' % ', '.join(by) if by else '')
            title = '%s: %d/%d answered (%.1f%%)\ntable: %s' % (label, t['done'], t['total'],
                                                               render.pct(t['done'], t['total']), t['source'])
            note = ('shared by ' + ', '.join(by)) if by else ''
            if note:
                title += '\n' + note
            fn_tiles.append({'label': label, 'done': t['done'], 'total': t['total'], 'title': title,
                             'todo': t['todo'], 'note': note})
    return [
        {'title': 'ISAs', 'sections': [
            {'title': 'Large ISAs', 'tiles': isa_tiles['large'], 'half': True, 'what': 'ISA'},
            {'title': 'Medium ISAs', 'tiles': isa_tiles['medium'], 'half': True, 'what': 'ISA'},
            {'title': 'Small ISAs', 'tiles': isa_tiles['small'], 'what': 'ISA', 'height': 150}]},
        {'title': 'Machines', 'sections': [
            {'title': 'Components', 'tiles': comp_tiles, 'layout': 'grid', 'tile': (111, 30), 'what': 'machine',
             'note': 'one cell each: ' + ', '.join(c['label'] for c in rules.COMPONENTS)},
            {'title': 'OS functions', 'tiles': fn_tiles, 'what': 'table', 'height': 300,
             'note': 'the systems with a committed table of their functions; the others: their components only'}]},
    ]


def detail_panels(data):
    """the detail map's panels: each function table's groups (a library, an interface, a module), then
    each ISA's groups (an encoding class, a unit, a table file); an ISA of one group is a tile of the
    last section"""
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
