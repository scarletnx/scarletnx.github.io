#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's progress map: how far xspe is, measured from an xspe checkout, as pictures and plain pages.

    tools/gen-progress.py XSPE OUT [--history FILE] [--ref main] [--scratch DIR]

OUT (manual/xspe-progress/ in the site) gets the overview progress.svg, the detail map detail.svg (the
overview, then every library, interface, module and instruction group, a cell each), their PNGs
(rsvg-convert, then GraphicsMagick's gm to 64 colours, each when installed), the badges, progress.json,
and the pages index.html, isas.html, machines.html, history.html and about.html (tools/progress/pages.py:
plain HTML, under 16 KB). With --history, FILE (history.json, kept between runs: the site's workflow
caches it) gives the days measured before and gets them all; history.svg and history.json are made in
OUT from it. The measures, the rules and the layout are tools/progress/ (about.html says what each panel
counts).

The exit status is 0 for the whole map, 3 for a map made in part (the history could not be made: its
page says why), and 1 when there is no map (no src/isa or src/sys in XSPE).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True   # no __pycache__ in tools/
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'progress'))

import history   # noqa: E402
import mame      # noqa: E402
import pages     # noqa: E402
import progress  # noqa: E402
import render    # noqa: E402
import rules     # noqa: E402


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def png(svg_path):
    """SVG_PATH's PNG beside it, by rsvg-convert, reduced to 64 colours by gm when there is one; None when
    there is no rsvg-convert, else the PNG's path"""
    tool = shutil.which('rsvg-convert')
    if not tool:
        return None
    out = svg_path[:-4] + '.png'
    subprocess.run([tool, '-b', 'white', '-o', out, svg_path], check=True)
    gm = shutil.which('gm')
    if gm:
        # the labels' anti-aliasing makes the 24-bit PNG three times larger; no dither, the cells stay exact
        subprocess.run([gm, 'convert', out, '+dither', '-colors', '64', 'PNG8:' + out + '.tmp'], check=True)
        os.replace(out + '.tmp', out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('xspe', help='an xspe checkout')
    ap.add_argument('out', help='the output folder')
    ap.add_argument('--history', metavar='FILE', help='history.json to read and write (the days measured before)')
    ap.add_argument('--ref', default='main', help="the branch whose first-parent commits the history follows")
    ap.add_argument('--scratch', help="where a commit's tree is unpacked for the history (default: the system's)")
    a = ap.parse_args(argv)
    if not (os.path.isdir(os.path.join(a.xspe, 'src', 'isa')) and os.path.isdir(os.path.join(a.xspe, 'src', 'sys'))):
        print('gen-progress: %s has no src/isa or src/sys' % a.xspe, file=sys.stderr)
        return 1
    os.makedirs(a.out, exist_ok=True)
    data = progress.measure(a.xspe)
    commit = progress.git(a.xspe, 'log', '-1', '--format=%h %cs', '--abbrev=9', 'HEAD', '--', 'src')
    stamp = commit or 'a tree of no git commit'
    for k, (d, t) in sorted(data['totals'].items()):
        print('%-10s %6d/%-6d %6.2f%%' % (k, d, t, render.pct(d, t)))

    ps = progress.panels(data)
    write(os.path.join(a.out, 'progress.svg'), render.svg(ps))
    write(os.path.join(a.out, 'detail.svg'), render.detail_svg(ps, progress.detail_panels(data)))
    write(os.path.join(a.out, 'mame.svg'), render.svg(mame.panels(data['mame'])))
    note = ''
    try:
        have_png = png(os.path.join(a.out, 'progress.svg')) is not None
        if have_png:
            png(os.path.join(a.out, 'detail.svg'))
            png(os.path.join(a.out, 'mame.svg'))
        else:
            note = 'no rsvg-convert where the site was made'
            print('gen-progress: no rsvg-convert, no PNG: the pages show the SVGs', file=sys.stderr)
    except (OSError, subprocess.CalledProcessError) as e:
        have_png, note = False, 'rsvg-convert failed (%s)' % e
        print('gen-progress: %s' % note, file=sys.stderr)
    write(os.path.join(a.out, 'progress.json'), json.dumps(dict(data, generated={'commit': stamp}), indent=1,
                                                           sort_keys=True) + '\n')
    for key, label in (('isas', 'ISAs'), ('machines', 'machines')):
        d, t = data['totals'][key]
        write(os.path.join(a.out, 'badge-%s.svg' % key),
              render.badge(label, '%.1f%% (%d/%d)' % (render.pct(d, t), d, t), render.pct(d, t)))
    md, mt = data['mame']['totals']['all']
    write(os.path.join(a.out, 'badge-mame.svg'),
          render.badge('MAME oracle', '%.1f%% (%d/%d)' % (render.pct(md, mt), md, mt), render.pct(md, mt)))
    comp = {c['key']: c['label'] for c in rules.COMPONENTS}
    write(os.path.join(a.out, 'index.html'), pages.index(data, stamp, have_png, note))
    write(os.path.join(a.out, 'isas.html'), pages.isas(data, stamp))
    write(os.path.join(a.out, 'machines.html'), pages.machines(data, stamp, comp))
    write(os.path.join(a.out, 'mame.html'), pages.mame_page(data, stamp, have_png))
    write(os.path.join(a.out, 'about.html'), pages.about())

    status = 0
    try:
        if not a.history:
            raise RuntimeError('no --history file given')
        points = history.update(a.xspe, a.history, a.ref, a.scratch, progress.measure)
        shutil.copyfile(a.history, os.path.join(a.out, 'history.json'))
        write(os.path.join(a.out, 'history.svg'), history.chart(points))
        hp = have_png and png(os.path.join(a.out, 'history.svg')) is not None
        write(os.path.join(a.out, 'history.html'), pages.history(points, hp))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
        why = str(e) if a.history else 'it is made only with --history'
        write(os.path.join(a.out, 'history.html'), pages.history_missing(why))
        if a.history:
            print('gen-progress: the history is not made: %s' % e, file=sys.stderr)
            status = 3
    return status


if __name__ == '__main__':
    sys.exit(main())
