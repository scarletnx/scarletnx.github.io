# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's history (about.html): one point a day, the last first-parent commit of the
branch on that day (UTC, the committer's date), measured as progress.py measures the working tree."""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile

import render

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_FILES = ('sources.py', 'sexp.py', 'scan.py', 'custom.py', 'devices.py', 'hosts.py',
              'machines.py', 'mame.py', 'rules.py', 'progress.py', 'history.py')


def tool_key():
    """a hash of the tool's sources: points measured with other rules are measured again"""
    h = hashlib.sha256()
    for f in TOOL_FILES:
        with open(os.path.join(HERE, f), 'rb') as fh:
            h.update(f.encode() + b'\0' + fh.read())
    return h.hexdigest()[:16]


def days(root, ref):
    """[(date, commit)], oldest first: the newest first-parent commit of REF on each day"""
    out = subprocess.run(['git', '-C', root, 'log', '--first-parent', '--format=%H %cd',
                          '--date=format-local:%Y-%m-%d', ref], check=True, capture_output=True, text=True,
                         env=dict(os.environ, TZ='UTC')).stdout.split('\n')
    seen = {}
    for line in out:
        if line.strip():
            commit, date = line.split()
            seen.setdefault(date, commit)
    return sorted((d, c) for d, c in seen.items())


def prefetch(root, commit, paths):
    """in a partial clone, fetch missing blobs of PATHS at COMMIT in one batch"""
    if subprocess.run(['git', '-C', root, 'config', '--get', 'remote.origin.promisor'],
                      capture_output=True, text=True).stdout.strip() != 'true':
        return
    tree = subprocess.run(['git', '-C', root, 'ls-tree', '-r', commit, '--'] + paths, check=True,
                          capture_output=True, text=True).stdout.split('\n')
    blobs = [l.split()[2] for l in tree if l.split()[1:2] == ['blob']
             and (l.endswith('.lisp') or l.endswith('.cmake') or 'refusals' in l)]
    check = subprocess.run(['git', '-C', root, 'cat-file', '--batch-check'], input='\n'.join(blobs) + '\n',
                           capture_output=True, text=True, env=dict(os.environ, GIT_NO_LAZY_FETCH='1')).stdout
    missing = [l.split()[0] for l in check.split('\n') if l.endswith(' missing')]
    if missing:
        subprocess.run(['git', '-C', root, '-c', 'fetch.negotiationAlgorithm=noop', 'fetch', '--no-tags',
                        '--no-write-fetch-head', '--filter=blob:none', '--stdin', 'origin'],
                       input='\n'.join(missing) + '\n', check=True, capture_output=True, text=True)


def extract(root, commit, into):
    """the parts of COMMIT's tree the map reads, under INTO"""
    paths = ['src']
    for extra in ('tests/golden', 'tools/ctil/resolute'):
        if subprocess.run(['git', '-C', root, 'cat-file', '-e', commit + ':' + extra],
                          capture_output=True).returncode == 0:
            paths.append(extra)
    prefetch(root, commit, paths)
    p = subprocess.Popen(['git', '-C', root, 'archive', '--format=tar', commit] + paths, stdout=subprocess.PIPE)
    with tarfile.open(fileobj=p.stdout, mode='r|') as t:
        for m in t:
            if m.isfile() and (m.name.endswith(('.lisp', '.cmake', '.c', '.m', '.h'))
                               or (m.name.startswith('tests/golden/') and 'refusals' in m.name)):
                t.extract(m, into, set_attrs=False)
    if p.wait() != 0:
        raise RuntimeError('git archive %s failed' % commit)


def point(data, date, commit):
    t = data['totals']
    return {'date': date, 'commit': commit[:9],
            'isas': t['isas'], 'machines': t['machines'],
            'components': t['components'], 'functions': t['functions']}


def update(root, path, ref, scratch=None, measure=None):
    """the points of REF's days, cached in PATH by tool_key()"""
    if measure is None:
        from progress import measure
    key = tool_key()
    old = {}
    if path and os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                h = json.load(f)
        except ValueError:
            h = {}
        if h.get('tool') == key:
            old = {(p['date'], p['commit']): p for p in h.get('points', [])}
    points = []
    for date, commit in days(root, ref):
        p = old.get((date, commit[:9]))
        if p is None:
            tmp = tempfile.mkdtemp(prefix='xspe-progress-', dir=scratch)
            try:
                extract(root, commit, tmp)
                p = point(measure(tmp), date, commit)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            print('history %s %s isas %d/%d components %d/%d hle %d/%d'
                  % (date, commit[:9], p['isas'][0], p['isas'][1],
                     p['components'][0], p['components'][1], p['functions'][0], p['functions'][1]))
        points.append(p)
    if path:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'tool': key, 'ref': ref, 'points': points}, f, indent=1)
            f.write('\n')
    return points


SERIES = (('isas', 'ISAs'), ('components', 'Components'), ('functions', 'OS HLE'))


def chart(points, w=960, h=320):
    """an SVG line chart of ISAs, hardware components and OS HLE percentages by day"""
    left, right, top, bottom = 44, 155, 14, 52
    points = [p for p in points if p['isas'][1] or p.get('components', p['machines'])[1]]
    pw, ph = w - left - right, h - top - bottom
    n = len(points)
    active_series = [(k, lbl) for k, lbl in SERIES if any(p.get(k, [0, 0])[1] > 0 for p in points)]
    if not active_series:
        active_series = [('isas', 'ISAs'), ('components', 'Components')]

    def px(i):
        return left + (pw * i / float(n - 1) if n > 1 else pw / 2.0)

    def py(v):
        return top + ph * (1 - v / 100.0)

    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" '
         'aria-label="progress by day">' % (w, h, w, h),
         '<style>%s\ntext{font-family:sans-serif}</style>' % CHART_CSS,
         '<rect width="%d" height="%d" class="bg"/>' % (w, h)]
    for v in range(0, 101, 25):
        o.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="grid"/>' % (left, left + pw, py(v), py(v)))
        o.append('<text x="%d" y="%.1f" class="axis" text-anchor="end">%d%%</text>' % (left - 6, py(v) + 4, v))
    step = max(1, n // 8)
    for i in range(0, n, step):
        o.append('<text x="%.1f" y="%d" class="axis" text-anchor="middle">%s</text>'
                 % (px(i), h - 32, points[i]['date'][5:]))
    end_labels = []
    for k, (key, label) in enumerate(active_series):
        vals = [render.pct(*p.get(key, [0, 0])) for p in points]
        o.append('<polyline class="s%d" fill="none" stroke-width="2" points="%s"/>'
                 % (k, ' '.join('%.1f,%.1f' % (px(i), py(v)) for i, v in enumerate(vals))))
        for i, (p, v) in enumerate(zip(points, vals)):
            pair = p.get(key, [0, 0])
            o.append('<circle cx="%.1f" cy="%.1f" r="4" class="d%d"><title>%s %s (%s): %.2f%% (%d/%d)</title>'
                     '</circle>' % (px(i), py(v), k, label, p['date'], p['commit'], v, pair[0], pair[1]))
        if vals:
            end_labels.append([py(vals[-1]) + 4, label, vals[-1]])
    # Prevent end labels from overlapping
    end_labels.sort(key=lambda x: x[0])
    for i in range(1, len(end_labels)):
        if end_labels[i][0] - end_labels[i - 1][0] < 15:
            end_labels[i][0] = end_labels[i - 1][0] + 15
    for ly, label, val in end_labels:
        o.append('<text x="%.1f" y="%.1f" class="lab">%s %.1f%%</text>'
                 % (px(n - 1) + 8, min(ly, top + ph + 4), label, val))
    for k, (key, label) in enumerate(active_series):
        o.append('<line x1="%d" x2="%d" y1="%d" y2="%d" class="s%d" stroke-width="3"/><text x="%d" y="%d" class="lab">'
                 '%s</text>' % (left + 150 * k, left + 24 + 150 * k, h - 12, h - 12, k, left + 30 + 150 * k, h - 8,
                                label))
    o.append('</svg>')
    return '\n'.join(o) + '\n'


CHART_CSS = '''.bg{fill:#ffffff}.grid{stroke:#d1d9e0;stroke-width:1}.axis{fill:#59636e;font-size:12px}.lab{fill:#1f2328;font-size:13px}
.s0{stroke:#2da44e}.s1{stroke:#0969da}.s2{stroke:#bc4c00}
.d0{fill:#2da44e;stroke:#fff;stroke-width:2}.d1{fill:#0969da;stroke:#fff;stroke-width:2}.d2{fill:#bc4c00;stroke:#fff;stroke-width:2}
@media (prefers-color-scheme:dark){.bg{fill:#0d1117}.grid{stroke:#3d444d}.axis{fill:#9198a1}.lab{fill:#f0f6fc}
.s0{stroke:#2ea043}.s1{stroke:#4493f8}.s2{stroke:#f0883e}
.d0{fill:#2ea043;stroke:#0d1117}.d1{fill:#4493f8;stroke:#0d1117}.d2{fill:#f0883e;stroke:#0d1117}}'''
