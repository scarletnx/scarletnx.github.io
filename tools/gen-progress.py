#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's progress tracker: measured live from an xspe checkout, rendered as treemap SVGs/PNGs
(progress, isas, hosts, machines, devices, mame with all 43,616 MAME sets, detail, history, and
README badges) beside plain paginated HTML pages (no JS, no CSS, no inline SVG, < 16 KB each).

    tools/gen-progress.py XSPE OUT [--history FILE] [--ref main] [--scratch DIR]

Exit status: 0 for full map, 3 if history could not be made, 1 if XSPE lacks src/isa or src/sys.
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
import pages     # noqa: E402
import progress  # noqa: E402
import render    # noqa: E402
import rules     # noqa: E402


def write(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def png(svg_path):
    """render SVG_PATH to PNG beside it via rsvg-convert (+ optional gm PNG8 quantization)"""
    tool = shutil.which('rsvg-convert')
    if not tool:
        return None
    out = svg_path[:-4] + '.png'
    subprocess.run([tool, '-b', 'white', '-o', out, svg_path], check=True)
    gm = shutil.which('gm')
    if gm:
        subprocess.run([gm, 'convert', out, '+dither', '-colors', '64', 'PNG8:' + out + '.tmp'], check=True)
        os.replace(out + '.tmp', out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('xspe', help='an xspe checkout')
    ap.add_argument('out', help='the output folder')
    ap.add_argument('--history', metavar='FILE', help='history.json to read and write')
    ap.add_argument('--ref', default='main', help='the branch whose first-parent commits the history follows')
    ap.add_argument('--scratch', help='scratch dir for unpacking history commits')
    a = ap.parse_args(argv)
    if not (os.path.isdir(os.path.join(a.xspe, 'src', 'isa')) and os.path.isdir(os.path.join(a.xspe, 'src', 'sys'))):
        print('gen-progress: %s has no src/isa or src/sys' % a.xspe, file=sys.stderr)
        return 1
    os.makedirs(a.out, exist_ok=True)
    data = progress.measure(a.xspe)
    commit = progress.git(a.xspe, 'log', '-1', '--format=%h %cs', '--abbrev=9', 'HEAD', '--', 'src')
    stamp = commit or 'a tree of no git commit'

    for k in ('isas', 'hosts_rec', 'hosts_present', 'systems_native', 'systems_active', 'components', 'functions'):
        d, t = data['totals'][k]
        print('%-14s %6d/%-6d %6.2f%%' % (k, d, t, render.pct(d, t)))
    md_d = data['mame']['totals']['drivers']
    md_s = data['mame']['totals']['sets']
    print('%-14s %6d/%-6d %6.2f%% (%d/%d sets)' % (
        'mame_drivers', md_d[0], md_d[1], render.pct(*md_d), md_s[0], md_s[1]))

    # Generate SVG + PNG treemaps for overview and every category page (with real colour-swatch legends)
    ov_panels = progress.panels(data)
    svgs = (
        ('progress.svg', render.svg(ov_panels)),
        ('isas.svg', render.svg(progress.isas_panels(data))),
        ('hosts.svg', render.svg(progress.hosts_panels(data, compact=False))),
        ('machines.svg', render.svg(progress.machines_panels(data))),
        ('devices.svg', render.svg(progress.devices_panels(data, compact=False))),
        ('mame.svg', render.svg(progress.mame_panels(data), width=1200)),
        ('detail.svg', render.detail_svg(progress.panels(data, detail=True), progress.detail_panels(data))),
    )
    for fname, content in svgs:
        write(os.path.join(a.out, fname), content)

    note = ''
    try:
        have_png = png(os.path.join(a.out, 'progress.svg')) is not None
        if have_png:
            for fname, _ in svgs[1:]:
                png(os.path.join(a.out, fname))
        else:
            note = 'no rsvg-convert where the site was made'
            print('gen-progress: no rsvg-convert, no PNG: the pages show the SVGs', file=sys.stderr)
    except (OSError, subprocess.CalledProcessError) as e:
        have_png, note = False, 'rsvg-convert failed (%s)' % e
        print('gen-progress: %s' % note, file=sys.stderr)

    write(os.path.join(a.out, 'progress.json'),
          json.dumps(progress.export_json_data(data, stamp), indent=1, sort_keys=True) + '\n')

    # Compact SVG badges for external links / READMEs
    for key, label in (('isas', 'ISAs'), ('machines', 'components'), ('functions', 'OS HLE')):
        d, t = data['totals'][key]
        write(os.path.join(a.out, 'badge-%s.svg' % key),
              render.badge(label, '%.1f%% (%d/%d)' % (render.pct(d, t), d, t), render.pct(d, t)))
    mr_d, mr_t = data['mame']['totals']['drivers_ready']
    write(os.path.join(a.out, 'badge-mame.svg'),
          render.badge('MAME ready', '%.1f%% (%d/%d)' % (render.pct(mr_d, mr_t), mr_d, mr_t),
                       render.pct(mr_d, mr_t)))

    # Plain paginated HTML pages (strictly < 16 KB each, no CSS/JS/inline SVG)
    comp = {c['key']: c['label'] for c in rules.COMPONENTS}
    write(os.path.join(a.out, 'index.html'), pages.index(data, stamp, have_png, note))
    for fname, text in pages.isas_pages(data, stamp, have_png).items():
        write(os.path.join(a.out, fname), text)
    for rel, text in pages.isa_detail_pages(data, stamp).items():
        write(os.path.join(a.out, rel), text)
    write(os.path.join(a.out, 'hosts.html'), pages.hosts_page(data, stamp, have_png))
    for fname, text in pages.machines_pages(data, stamp, comp, have_png).items():
        write(os.path.join(a.out, fname), text)
    for fname, text in pages.devices_pages(data, stamp, have_png).items():
        write(os.path.join(a.out, fname), text)
    for rel, text in pages.mame_pages(data, stamp, have_png).items():
        write(os.path.join(a.out, rel), text)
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
