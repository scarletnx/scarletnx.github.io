# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's history (about.html): one point a day, the last first-parent commit of the
branch on that day (UTC, the committer's date), measured as progress.py measures the working tree.
A commit's tree is taken with git archive into a scratch directory, never checked out. The points are
kept in history.json with a key of the tool's own sources, so a commit is measured once; a change of
the tool or of its rules measures every day again. In a partial clone (the site's workflow checks xspe
out with filter blob:none) the blobs a day needs are fetched in one batch first, not one by one."""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile

import render

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_FILES = ('sexp.py', 'scan.py', 'custom.py', 'machines.py', 'rules.py', 'progress.py', 'history.py')


def tool_key():
    """a hash of the tool's sources: the points measured with other rules are measured again"""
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
            seen.setdefault(date, commit)    # the log is newest first
    return sorted((d, c) for d, c in seen.items())


def prefetch(root, commit, paths):
    """in a partial clone, the blobs of PATHS at COMMIT that are not here, fetched in one batch (git archive
    would fetch each alone); nothing in a full clone"""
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
    """the parts of COMMIT's tree the map reads (src's Lisp and CMake files, the refusal goldens), under INTO"""
    paths = ['src']
    if subprocess.run(['git', '-C', root, 'cat-file', '-e', commit + ':tests/golden'],
                      capture_output=True).returncode == 0:
        paths.append('tests/golden')    # the refusal goldens of custom.hexagon
    prefetch(root, commit, paths)
    p = subprocess.Popen(['git', '-C', root, 'archive', '--format=tar', commit] + paths, stdout=subprocess.PIPE)
    with tarfile.open(fileobj=p.stdout, mode='r|') as t:
        for m in t:
            if m.isfile() and (m.name.endswith('.lisp') or m.name.endswith('.cmake')
                               or (m.name.startswith('tests/golden/') and 'refusals' in m.name)):
                t.extract(m, into, set_attrs=False)
    if p.wait() != 0:
        raise RuntimeError('git archive %s failed' % commit)


def point(data, date, commit):
    return {'date': date, 'commit': commit[:9],
            'isas': data['totals']['isas'], 'machines': data['totals']['machines'],
            'components': data['totals']['components'], 'functions': data['totals']['functions']}


def update(root, path, ref, scratch=None, measure=None):
    """the points of REF's days, those PATH (a history.json) holds for this tool's key kept, the others
    measured (MEASURE is progress.measure); PATH is written again"""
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
            print('history %s %s isas %d/%d machines %d/%d' % (date, commit[:9], p['isas'][0], p['isas'][1],
                                                                 p['machines'][0], p['machines'][1]))
        points.append(p)
    if path:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'tool': key, 'ref': ref, 'points': points}, f, indent=1)
            f.write('\n')
    return points


SERIES = (('isas', 'ISAs'), ('machines', 'Machines'))


def chart(points, w=960, h=320):
    """an SVG line chart of the two percentages, one point a day, with a hover title on each point"""
    left, right, top, bottom = 44, 130, 14, 52
    points = [p for p in points if p['isas'][1] or p['machines'][1]]   # a day before the descriptions
    pw, ph = w - left - right, h - top - bottom
    n = len(points)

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
    for k, (key, label) in enumerate(SERIES):
        vals = [render.pct(*p[key]) for p in points]
        o.append('<polyline class="s%d" fill="none" stroke-width="2" points="%s"/>'
                 % (k, ' '.join('%.1f,%.1f' % (px(i), py(v)) for i, v in enumerate(vals))))
        for i, (p, v) in enumerate(zip(points, vals)):
            o.append('<circle cx="%.1f" cy="%.1f" r="4" class="d%d"><title>%s %s (%s): %.2f%% (%d/%d)</title>'
                     '</circle>' % (px(i), py(v), k, label, p['date'], p['commit'], v, p[key][0], p[key][1]))
        if vals:
            o.append('<text x="%.1f" y="%.1f" class="lab">%s %.1f%%</text>'
                     % (px(n - 1) + 8, py(vals[-1]) + 4 + (10 if k else -2), label, vals[-1]))
    for k, (key, label) in enumerate(SERIES):
        # the legend, below the dates
        o.append('<line x1="%d" x2="%d" y1="%d" y2="%d" class="s%d" stroke-width="3"/><text x="%d" y="%d" class="lab">'
                 '%s</text>' % (left + 150 * k, left + 24 + 150 * k, h - 12, h - 12, k, left + 30 + 150 * k, h - 8,
                                label))
    o.append('</svg>')
    return '\n'.join(o) + '\n'


CHART_CSS = '''.bg{fill:#ffffff}.grid{stroke:#d1d9e0;stroke-width:1}.axis{fill:#59636e;font-size:12px}.lab{fill:#1f2328;font-size:13px}
.s0{stroke:#0969da}.s1{stroke:#bc4c00}.d0{fill:#0969da;stroke:#fff;stroke-width:2}.d1{fill:#bc4c00;stroke:#fff;stroke-width:2}
@media (prefers-color-scheme:dark){.bg{fill:#0d1117}.grid{stroke:#3d444d}.axis{fill:#9198a1}.lab{fill:#f0f6fc}.s0{stroke:#4493f8}
.s1{stroke:#f0883e}.d0{fill:#4493f8;stroke:#0d1117}.d1{fill:#f0883e;stroke:#0d1117}}'''
