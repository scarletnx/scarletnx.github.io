#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/pencil-data.py ASSET SITE: unpack Pencil's asset (pencil.tar.gz of the release "pencil" of DraChimeraVee/xspe-ci,
made daily from xspe's main) into SITE/manual/pencil/data/.

All of it or none: with no asset, or one that is broken or holds a file over its cap (check-site.py's PENCIL_DATA), nothing
is written, the page shows its example, and the run says why. That is no failure of the site: the exit status is 0.
Only .json and .svg files with plain names are written; the asset's other files (the followed instruction's own page) are
left in it."""
import importlib.util
import json
import os
import re
import shutil
import sys
import tarfile

PLAIN = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*\.(json|svg)')


def site_rules():
    sys.dont_write_bytecode = True  # no __pycache__ in tools/
    spec = importlib.util.spec_from_file_location('check_site', os.path.join(os.path.dirname(__file__), 'check-site.py'))
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    return rules


def read(asset, rules):
    """name -> bytes of every file the site takes; ValueError with the reason when the asset is not right"""
    out, total = {}, 0
    with tarfile.open(asset, 'r:gz') as tar:
        for member in tar:
            name = member.name.removeprefix('./')
            if not member.isfile() or not PLAIN.fullmatch(name):
                continue
            cap = rules.pencil_cap(name)
            if member.size > cap:
                raise ValueError(f'{name} is {member.size} bytes, over {cap}')
            total += member.size
            if total > rules.PENCIL_DATA_TOTAL:
                raise ValueError(f'its files are over {rules.PENCIL_DATA_TOTAL} bytes together')
            data = tar.extractfile(member).read()
            if name.endswith('.json'):
                json.loads(data)
            elif b'<script' in data.lower():
                raise ValueError(f'{name} holds a script')
            out[name] = data
    index = json.loads(out.get('index.json', b'null'))
    if not isinstance(index, dict) or not isinstance(index.get('kits'), list) or not index['kits']:
        raise ValueError('it has no index.json with kits')
    gone = [k.get('file') for k in index['kits'] if str(k.get('file')).removeprefix('data/') not in out]
    if gone:
        raise ValueError(f'index.json names files that are not in it: {gone[:3]}')
    return out


def main(argv):
    if len(argv) != 2:
        print('usage: tools/pencil-data.py ASSET SITE', file=sys.stderr)
        return 2
    asset, site = argv
    data = os.path.join(site, 'manual', 'pencil', 'data')
    try:
        files = read(asset, site_rules())
    except (OSError, EOFError, ValueError, tarfile.TarError) as e:
        why = f'manual/pencil/ keeps its example data: {asset} is not used ({type(e).__name__}: {e})'
        print(f'pencil-data: {why}', file=sys.stderr)
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            print(f'::warning title=pencil-data::{why}', file=sys.stderr)
        return 0
    shutil.rmtree(data, ignore_errors=True)
    os.makedirs(data)
    for name, content in files.items():
        with open(os.path.join(data, name), 'wb') as f:
            f.write(content)
    print(f'pencil-data: {len(files)} files in manual/pencil/data/')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
