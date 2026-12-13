# SPDX-License-Identifier: GPL-3.0-or-later
"""Full MAME oracle coverage measurement against a live xspe source tree.

Loads the compact MAME driver catalog (mame_catalog.json.gz, extracted from MAME's official
mame.lst + driver sources: 3,418 driver families covering 43,616 machine sets) and cross-links
every driver's required CPUs against xspe's src/isa/, required silicon chips against src/dev/,
and board families against active (non-skeleton) 1-level & 2-level machines in src/sys/.
"""

import gzip
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(HERE, 'mame_catalog.json.gz')

CATEGORIES = (
    ('arcade', 'Arcade'),
    ('computer', 'Home Computers'),
    ('console', 'Consoles'),
    ('handheld', 'Handhelds'),
    ('pinball', 'Pinball'),
    ('mech', 'Mechanical / Gambling'),
    ('embedded', 'Calculators / Embedded'),
)

STATUSES = (
    ('active', 'Implemented / Active'),
    ('ready', 'Ready (all CPUs + devs in xspe)'),
    ('missing', 'Missing chips'),
    ('skeleton', 'MAME skeleton'),
)

# Prevent accidental basename collisions between unrelated MAME drivers and xspe machines
_BASENAME_BLOCKLIST = {
    'pc/ps2',        # IBM PS/2, not PlayStation 2
    'saturn/st17xx', # Saturn vendor IC, not Sega Saturn
}

_CATALOG_CACHE = None


def load_catalog():
    """load and cache mame_catalog.json.gz"""
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        if os.path.isfile(CATALOG_PATH):
            with gzip.open(CATALOG_PATH, 'rt', encoding='utf-8') as f:
                _CATALOG_CACHE = json.load(f)
        else:
            _CATALOG_CACHE = {'source': 'none', 'total_drivers': 0, 'total_sets': 0,
                              'total_parents': 0, 'total_clones': 0, 'drivers': []}
    return _CATALOG_CACHE


def _active_machines(tree):
    """active (non-skeleton) machine names in src/sys/, supporting both 1-level and 2-level layouts"""
    out = set()
    sys_root = os.path.join(tree.root, 'src', 'sys')
    if not os.path.isdir(sys_root):
        return out
    for first in tree.dirs('src/sys'):
        rel1 = 'src/sys/' + first
        if tree.exists(rel1 + '/machine.cmake'):
            if tree.files(rel1):
                out.add(first)
            continue
        for second in tree.dirs(rel1):
            rel2 = rel1 + '/' + second
            if tree.exists(rel2 + '/machine.cmake') and tree.files(rel2):
                out.add(first + '/' + second)
                out.add(second)
    return out


def _active_devs(tree, isas):
    """all shared device IDs under src/dev/ (1-level and 2-level) plus GPU ISAs like voodoo"""
    out = set()
    dev_root = os.path.join(tree.root, 'src', 'dev')
    if os.path.isdir(dev_root):
        for first in tree.dirs('src/dev'):
            rel1 = 'src/dev/' + first
            if tree.exists(rel1 + '/files.cmake') or any(
                    f.endswith('.lisp') for f in os.listdir(os.path.join(tree.root, rel1))):
                out.add(first)
            else:
                for second in tree.dirs(rel1):
                    out.add(second)
    if 'voodoo' in isas:
        out.add('voodoo')
    return out


def measure(tree):
    """cross-link all MAME drivers & sets against live xspe src/isa, src/dev, and active src/sys"""
    cat = load_catalog()
    isas = set(tree.dirs('src/isa'))
    devs = _active_devs(tree, isas)
    boards = _active_machines(tree)

    by_cat = {
        k: {
            'label': label,
            'drivers': 0, 'sets': 0, 'parents': 0, 'clones': 0,
            'status_drivers': {s: 0 for s, _ in STATUSES},
            'status_sets': {s: 0 for s, _ in STATUSES},
        }
        for k, label in CATEGORIES
    }
    tot_status_d = {s: 0 for s, _ in STATUSES}
    tot_status_s = {s: 0 for s, _ in STATUSES}
    missing_cpu_drivers = {}
    missing_dev_drivers = {}
    drivers_out = []

    for e in cat.get('drivers', ()):
        drv = e['d']
        c = e['c']
        t_sets = e['t']
        p_sets = e['p']
        c_sets = t_sets - p_sets
        cpus = e.get('cpu', ())
        dvs = e.get('dev', ())
        miss_cpu = [x for x in cpus if x not in isas]
        miss_dev = [x for x in dvs if x not in devs]

        aliases = list(e.get('x', ()))
        if drv not in _BASENAME_BLOCKLIST:
            aliases.append(drv)
            aliases.append(drv.split('/')[-1])
        matched = [a for a in aliases if a in boards]

        if matched:
            st = 'active'
        elif e.get('sk'):
            st = 'skeleton'
        elif cpus and not miss_cpu and not miss_dev:
            st = 'ready'
        else:
            st = 'missing'

        for mc in miss_cpu:
            missing_cpu_drivers[mc] = missing_cpu_drivers.get(mc, 0) + 1
        for md in miss_dev:
            missing_dev_drivers[md] = missing_dev_drivers.get(md, 0) + 1

        row = by_cat[c]
        row['drivers'] += 1
        row['sets'] += t_sets
        row['parents'] += p_sets
        row['clones'] += c_sets
        row['status_drivers'][st] += 1
        row['status_sets'][st] += t_sets
        tot_status_d[st] += 1
        tot_status_s[st] += t_sets

        drivers_out.append({
            'd': drv,
            'c': c,
            't': t_sets,
            'p': p_sets,
            'cl': c_sets,
            'y': e.get('y'),
            'cpu': list(cpus),
            'dev': list(dvs),
            'miss_cpu': miss_cpu,
            'miss_dev': miss_dev,
            'st': st,
            'xspe': matched[0] if matched else '',
        })

    # Compact summary stats (drivers_out is kept for page generation, omitted from progress.json to stay small)
    n_drv = len(drivers_out)
    n_sets = sum(r['sets'] for r in by_cat.values())
    n_parents = sum(r['parents'] for r in by_cat.values())
    n_clones = sum(r['clones'] for r in by_cat.values())
    top_missing_cpus = sorted(missing_cpu_drivers.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    top_missing_devs = sorted(missing_dev_drivers.items(), key=lambda kv: (-kv[1], kv[0]))[:15]

    return {
        'source': cat.get('source', ''),
        'by_category': by_cat,
        'status_drivers': tot_status_d,
        'status_sets': tot_status_s,
        'top_missing_cpus': top_missing_cpus,
        'top_missing_devs': top_missing_devs,
        'totals': {
            'drivers': [tot_status_d['active'], n_drv],
            'drivers_ready': [tot_status_d['active'] + tot_status_d['ready'], n_drv],
            'sets': [tot_status_s['active'], n_sets],
            'sets_ready': [tot_status_s['active'] + tot_status_s['ready'], n_sets],
            'parents': n_parents,
            'clones': n_clones,
        },
        '_drivers': drivers_out,  # internal for paginated HTML generation (stripped in progress.json)
    }
