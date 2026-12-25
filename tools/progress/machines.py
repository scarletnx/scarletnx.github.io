# SPDX-License-Identifier: GPL-3.0-or-later
"""The machines' half of the progress map: each machine's components, category, real end-to-end
maturity tier (multi-host native recomp, x86 native recomp, active interpreter, bring-up/partial,
or skeleton), OS layers (src/os/), and the known OS functions of systems with a committed table.
Supports both 1-level (src/sys/<board>/) and 2-level (src/sys/<family>/<board>/) layouts."""

import hashlib
import os
import re

import devices
import hosts
import scan
import sexp
from sexp import Str, symbol

SYSTEM_CATEGORIES = (
    ('console', 'Home Consoles'),
    ('handheld', 'Handhelds'),
    ('arcade', 'Arcade'),
    ('computer', 'Home Computers & PCs'),
    ('mainframe', 'Mainframes'),
    ('os_vm', 'OS Layers, VMs & DSPs'),
)

MATURITY_TIERS = (
    ('native_multi', 'Multi-host native recomp'),
    ('native_x86', 'x86 native recomp'),
    ('active_interp', 'Active interpreter'),
    ('partial', 'Bring-up / headless'),
    ('skeleton', 'Skeleton'),
)

_CALL_RE = re.compile(r'\(\s*([A-Za-z_!$%&*+./:<=>?@^~-][A-Za-z0-9_!$%&*+./:<=>?@^~-]*)')
_DEF_RE = re.compile(r'\(\s*(?:defun|defmacro)\s+([A-Za-z_!$%&*+./:<=>?@^~-][A-Za-z0-9_!$%&*+./:<=>?@^~-]*)', re.I)
_LINE_COMMENT_RE = re.compile(r';[^\n]*')
_REC_PAIR_RE = re.compile(r'^([a-z0-9]+?)(x86|a64|i386|ppc|rv64)(?:m)?\.lisp$')
_REC_CORE = {'emit', 'gen', 'space', 'vec'}


def cmake_commands(text):
    """the CMake commands of TEXT as (name, [arguments]), comments dropped, strings kept as one argument"""
    strings = []

    def hide(m):
        strings.append(m.group())
        return '\x00%d\x00' % (len(strings) - 1)

    text = re.sub(r'(?m)#[^\n]*$', '', re.sub(r'"(?:[^"\\]|\\.)*"', hide, text))
    out = []
    for m in re.finditer(r'([A-Za-z_][A-Za-z0-9_]*)\s*\(((?:[^()]|\([^()]*\))*)\)', text):
        args = re.findall(r'\x00\d+\x00|[^\s\x00]+', m.group(2))
        out.append((m.group(1).lower(), [re.sub(r'\x00(\d+)\x00', lambda k: strings[int(k.group(1))], a) for a in args]))
    return out


def is_skeleton(text):
    """a machine.cmake whose first command stops the configure step: a skeleton (docs/machines.md)"""
    cmds = cmake_commands(text)
    return bool(cmds) and cmds[0][0] == 'message' and cmds[0][1][:1] == ['FATAL_ERROR']


def machine_sets(text):
    """{variable: [values]} of every set() and list(APPEND) of TEXT, all switches together"""
    out = {}
    for name, args in cmake_commands(text):
        if name == 'set' and args:
            out.setdefault(args[0], []).extend(a for a in args[1:] if a not in ('CACHE', 'PARENT_SCOPE'))
        elif name == 'list' and len(args) >= 2 and args[0] == 'APPEND':
            out.setdefault(args[1], []).extend(args[2:])
    return out


def areas_of(text):
    """the areas (sys/..., dev/..., os/...) a machine.cmake names"""
    return sorted(set(re.findall(r'(?<![\w/])((?:sys|dev|os)/[A-Za-z0-9_/]+)', text)))


def _file_calls(tree, path):
    """cached fast scan of call-position heads and defun/defmacro names in PATH (skips gen/ data tables)"""
    cache = getattr(tree, '_call_cache', None)
    if cache is None:
        cache = tree._call_cache = {}
    res = cache.get(path)
    if res is not None:
        return res
    # Huge generated tables (gen/nids.lisp, gen/ifaces.lisp) hold data declarations, not runtime calls
    norm = path.replace('\\', '/')
    if '/gen/' in norm:
        res = (set(), set())
        cache[path] = res
        return res
    text = _LINE_COMMENT_RE.sub('', tree.text(path))
    calls = {symbol(m.lower()) for m in _CALL_RE.findall(text)}
    defined = {symbol(m.lower()) for m in _DEF_RE.findall(text)}
    calls.discard(None)
    defined.discard(None)
    res = (calls, defined)
    cache[path] = res
    return res


def _calls(tree, files):
    """the symbols in call position, and the names defined by DEFUN/DEFMACRO, in FILES"""
    calls, defined = set(), set()
    for p in files:
        c, d = _file_calls(tree, p)
        calls |= c
        defined |= d
    return calls, defined


def _rec_hosts_map(tree):
    """{guest_isa: sorted [host_isa]} discovered live from src/rec/, cmake/recpairs.cmake, and tools/cbcaot/"""
    out = {}
    for host, guests in hosts.rec_pairs_by_host(tree).items():
        for g in guests:
            out.setdefault(g, set()).add(host)
    return {k: sorted(v) for k, v in out.items()}


def _infer_category(name, mc_text, guests):
    """infer a machine's category from its name, machine.cmake header comment, and guest ISAs"""
    short = name.split('/')[-1]
    hdr = ' '.join(l.lstrip('# ').strip() for l in mc_text.splitlines()[:8]
                   if l.strip().startswith('#') and 'SPDX' not in l).lower()
    if short in ('gb', 'gbc', 'gba', 'nds', 'ctr', 'psp', 'vita', 'ngage', 'wswan', 'ngp', 'lynx') or 'handheld' in hdr:
        return 'handheld'
    if short in ('cdc1604', 'cdc3300', 'cdc3600', 'cdc6600', 'cy18', 'cy175', 'cy180', 'cy205', 'cy865') or \
            any(g in ('cdc12', 'cdc16', 'cdc48', 'cdc60', 'cy180', 'cy200') for g in guests):
        return 'mainframe'
    if 'arcade' in hdr or short in ('neogeo', 'cps1', 'cps2', 'cps3', 'midway8080', 'pacman', 'galaxian',
                                    'segas16', 'williams', 'dkong', 'taitof2', 'toaplan1', 'cave'):
        return 'arcade'
    if short in ('android', 'arm64', 'ios', 'win32', 'adsp', 'cdsp', 'cbc', 'flash', 'jvm', 'subleq', 'wasm') or \
            name.startswith('android/') or any(w in hdr for w in ('virtual machine', 'bytecode', 'snapdragon', 'el0 hle')):
        return 'os_vm'
    if any(w in hdr for w in ('home computer', 'personal computer', 'microcomputer', 'workstation', 'quadra',
                              'amiga', 'atari st', 'commodore 64', 'generic pc', 'fm towns', 'spectrum',
                              'color computer', 'mc-10', 'bbc micro', 'apple ii', 'amstrad cpc', 'ti-99', 'msx')) or \
            short in ('c64', 'amiga', 'st', 'quadra800', 'towns', 'q35', 'msx1', 'zxspec', 'cpc', 'apple2',
                      'bbcmicro', 'atari800', 'coco', 'mc10', 'ti99'):
        return 'computer'
    return 'console'


def _maturity_tier(skeleton, comps, rec_hosts):
    """honest end-to-end maturity tier derived purely from xspe's build/code signals"""
    if skeleton:
        return 'skeleton'
    has_io = bool(comps.get('loader')) and (bool(comps.get('video')) or bool(comps.get('audio')))
    if rec_hosts:
        if len(rec_hosts) >= 2 and (comps.get('video') or any(h in ('a64', 'rv64') for h in rec_hosts)):
            return 'native_multi'
        return 'native_x86'
    if has_io:
        return 'active_interp'
    return 'partial'


def _dynamic_dev_areas(tree):
    """dynamic dev/<chip> sets by functional category from src/dev/"""
    by_cat = {'audio': set(), 'video': set(), 'storage': set()}
    for d in devices.discover(tree):
        if d['category'] in by_cat:
            by_cat[d['category']].add(d['area'])
            by_cat[d['category']].add('dev/' + d['id'])
    return by_cat


def measure_machine(tree, name, rules, isa_kinds, dev_areas=None, rec_map=None):
    """one machine (1-level or 2-level): its components, category, maturity tier, rec hosts, shared areas"""
    base = 'src/sys/' + name
    text = tree.text(base + '/machine.cmake')
    files_cmake = tree.text(base + '/files.cmake')
    skeleton = is_skeleton(text)
    comps = {c['key']: False for c in rules.COMPONENTS}
    file_os = ['os/' + m for m in re.findall(r'(?:\.\./|(?<![\w/]))os/([A-Za-z0-9_-]+)', files_cmake)]
    areas = areas_of(text) + file_os
    sets = machine_sets(text)
    os_layers = sets.get('XSPE_MACHINE_OS', [])
    for ol in os_layers:
        if ('os/' + ol) not in areas:
            areas.append('os/' + ol)
    areas = sorted(set(areas))
    guests = sets.get('XSPE_GUESTS', [])
    rec_guests = sets.get('XSPE_MACHINE_REC', [])
    rec_map = rec_map if rec_map is not None else _rec_hosts_map(tree)
    rec_hosts = sorted(set().union(*(rec_map.get(g, ()) for g in rec_guests))) if rec_guests else []
    category = _infer_category(name, text, guests)

    out = {
        'skeleton': skeleton,
        'components': comps,
        'areas': areas,
        'guests': guests,
        'os_layers': os_layers,
        'rec_guests': rec_guests,
        'rec_hosts': rec_hosts,
        'category': category,
        'tier': 'skeleton',
    }
    if skeleton:
        return out

    files = list(tree.files(base))
    for a in areas:
        if a != 'sys/' + name and tree.exists('src/' + a):
            files += tree.files('src/' + a)
    calls, defined = _calls(tree, files)
    paths = [p.split('/', 2)[2] for p in files if p.count('/') >= 2]
    dev_areas = dev_areas if dev_areas is not None else _dynamic_dev_areas(tree)

    for c in rules.COMPONENTS:
        key = c['key']
        hit = False
        for v in c.get('cmake', []):
            hit |= bool(sets.get(v))
        if key == 'os' and (os_layers or any(a.startswith('os/') for a in areas)):
            hit = True
        hit |= any(isa_kinds.get(g) in c.get('guest_kinds', ()) for g in guests)
        for pre in c.get('calls', []):
            hit |= any(s == pre or (pre.endswith('-') and s.startswith(pre)) for s in calls)
        hit |= any(d in defined for d in c.get('defines', []))
        allowed_areas = set(c.get('areas', ())) | dev_areas.get(key, set())
        hit |= any(a in allowed_areas for a in areas)
        hit |= any(scan._match(p, c.get('paths', [])) for p in paths)
        comps[key] = hit

    out['tier'] = _maturity_tier(skeleton, comps, rec_hosts)
    return out


def _num(x):
    if isinstance(x, str) and not isinstance(x, Str):
        try:
            if x.startswith('#x'):
                return int(x[2:], 16)
            return int(x)
        except ValueError:
            return None
    return None


def _plist(items):
    out = {}
    for i in range(0, len(items) - 1):
        k = items[i]
        if isinstance(k, str) and not isinstance(k, Str) and k.startswith(':'):
            out[k] = items[i + 1]
    return out


def _sources(tree, owners, heads):
    for owner in sorted(owners):
        for rel in tree.sources.files(owner, *heads):
            yield 'src/' + rel


def _forms(tree, owners, heads):
    heads = {heads} if isinstance(heads, str) else set(heads)
    for p in _sources(tree, owners, heads):
        for f in sexp.walk(tree.forms(p)):
            if f and isinstance(f[0], str) and f[0] in heads:
                yield f


def _group(spec, f, key):
    """the group (a detail map's tile) of one table entry"""
    g = spec.get('group')
    if g is None:
        return spec.get('fixed', '')
    if isinstance(g, int):
        v = f[g] if len(f) > g else None
    elif g == 'prefix':
        m = re.match(r'[A-Z][a-z]+|[A-Z]+(?=[A-Z][a-z])|[A-Za-z]+', key or '')
        return m.group(0) if m else ''
    else:
        v = _plist(f[1:]).get(g)
    if v is None:
        return ''
    return str(v) if isinstance(v, Str) else (symbol(v) or '')


def table_entries(tree, spec):
    """the universe of one function table: [(key, links, group)]"""
    kind = spec.get('kind', 'def')
    out = []
    if kind == 'def':
        arg = spec.get('arg', 1)
        for f in _forms(tree, spec['owners'], spec.get('def_', spec.get('def'))):
            if len(f) <= arg:
                continue
            key = f[arg]
            key = str(key) if isinstance(key, Str) else symbol(key)
            if not key:
                continue
            link = key
            if spec.get('link'):
                v = _plist(f[arg + 1:]).get(spec['link'])
                link = symbol(v) if v is not None and not isinstance(v, Str) else v
            out.append((key, {link}, _group(spec, f, key)))
    elif kind == 'commands':
        for f in _forms(tree, spec['owners'], spec.get('def_', spec.get('def'))):
            iface = f[1] if len(f) > 1 and isinstance(f[1], Str) else None
            cmds = _plist(f[2:]).get(':commands')
            if not iface or not isinstance(cmds, list):
                continue
            for c in cmds:
                if not isinstance(c, list) or len(c) < 3:
                    continue
                cid, sym, label = _num(c[0]), symbol(c[1]), c[2]
                out.append(('%s %s' % (iface, label if isinstance(label, Str) else sym),
                            {(str(iface), sym), (str(iface), cid)}, str(iface)))
    elif kind == 'quoted':
        for f in _forms(tree, spec['owners'], ('defparameter', 'defvar')):
            if len(f) > 2 and symbol(f[1]) == spec['var'] and isinstance(f[2], list) and f[2][:1] == ['quote']:
                for item in f[2][1]:
                    if isinstance(item, list) and len(item) > spec.get('item', 1):
                        key = item[spec.get('item', 1)]
                        key = str(key) if isinstance(key, Str) else symbol(key)
                        out.append((key, {key}, _group(spec, item, key)))
    elif kind == 'library':
        for f in _forms(tree, spec['owners'], spec.get('def_', spec.get('def'))):
            if len(f) < 2 or not isinstance(f[1], Str):
                continue
            for e in f[2:]:
                if isinstance(e, list) and e and isinstance(e[0], Str):
                    name = e[1] if len(e) > 1 and isinstance(e[1], Str) else None
                    out.append(('%s %s' % (f[1], name or e[0]), {str(e[0])}, str(f[1])))
    elif kind == 'module':
        for f in _forms(tree, spec['owners'], spec.get('def_', spec.get('def'))):
            if len(f) < 2 or not isinstance(f[1], Str):
                continue
            for e in f[2:]:
                if isinstance(e, Str):
                    out.append(('%s %s' % (f[1], e), {str(e)}, str(f[1])))
    elif kind == 'numbered':
        for f in _forms(tree, spec['owners'], spec.get('def_', spec.get('def'))):
            for e in f[1:]:
                if isinstance(e, list) and len(e) > 1 and isinstance(e[1], Str):
                    out.append((str(e[1]), {str(e[1])}, spec.get('fixed', '')))
    seen, uniq = set(), []
    for key, links, group in out:
        if key not in seen:
            seen.add(key)
            uniq.append((key, links, group))
    return uniq


def implemented(tree, spec):
    """the links the implementations of one table give"""
    kind = spec.get('kind', 'def')
    out = set()
    for f in _forms(tree, spec['owners'], spec.get('def_', spec.get('def'))):
        if kind == 'def':
            arg = spec.get('arg', 1)
            if len(f) > arg:
                k = f[arg]
                out.add(str(k) if isinstance(k, Str) else symbol(k))
        elif kind == 'service':
            if len(f) > 3 and isinstance(f[2], Str):
                for c in f[3:]:
                    if isinstance(c, list) and c and symbol(c[0]):
                        out.add((str(f[2]), symbol(c[0])))
        elif kind == 'strings':
            if spec.get('args') == 'rest':
                items = f[spec.get('start', 1):]
            else:
                idx = spec.get('args', 1)
                items = [f[i] for i in ([idx] if isinstance(idx, int) else idx) if len(f) > i]
            for it in items:
                for x in (it if isinstance(it, list) else [it]):
                    if isinstance(x, Str):
                        x = str(x)
                        if spec.get('nid'):
                            x = x[1:] if len(x) == 12 and x[0] == '#' else orbis_nid(x)
                        out.add(x)
        elif kind == 'iface-cmd':
            if len(f) > 2 and isinstance(f[1], Str):
                n = _num(f[2])
                out.add((str(f[1]), n if n is not None else symbol(f[2])))
    out.discard(None)
    return out


_NID_SALT = bytes([0x51, 0x8D, 0x64, 0xA6, 0x35, 0xDE, 0xD8, 0xC1, 0xE6, 0xB0, 0x39, 0xB1, 0xC3, 0xE5, 0x52, 0x30])
_NID_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+-'


def orbis_nid(name):
    """the eleven characters of NAME's Orbis NID (src/sys/orbis/nid.lisp, [SHADPS4])"""
    v = int.from_bytes(hashlib.sha1(name.encode() + _NID_SALT).digest()[:8], 'little')
    return ''.join(_NID_ALPHABET[(v >> (58 - 6 * i)) & 63] for i in range(10)) + _NID_ALPHABET[4 * (v & 15)]


_TRIVIAL_STUB_ATOMS = {'0', 'nil', '+ok+', 'rc-ok', 'ok', '+rc-ok+', 't'}


def _self_table_entries(tree, spec):
    """3-state self-declared OS HLE tables (e.g. Horizon defipc-command, defhook, 3DS defctr-command):
    returns [(key, state, group)] where state is 'impl', 'stub', or 'unimpl'."""
    kind = spec['kind']
    heads = spec.get('def_', spec.get('def'))
    heads = {heads} if isinstance(heads, str) else set(heads)
    seen, out = set(), []

    for f in _forms(tree, spec['owners'], heads):
        if kind == 'ipc-cmd':
            # (defipc-command "Interface" id "Name" :key val ... body...)
            # (defctr-command "Interface" id "Name" :key val ... body...)
            # (defctr-raw-command "Interface" id (in out) body...)
            if len(f) < 4 or not isinstance(f[1], Str):
                continue
            iface = str(f[1])
            cid = str(f[2])
            if isinstance(f[3], Str):
                label = str(f[3])
            else:
                label = cid
            key = '%s %s (%s)' % (iface, label, cid)
            tail = f[4:]
            has_stub = False
            i = 0
            while i < len(tail) - 1 and type(tail[i]) is str and tail[i].startswith(':'):
                if tail[i] == ':stub' and tail[i + 1] not in ('nil', '0'):
                    has_stub = True
                i += 2
            body = [x for x in tail[i:] if not isinstance(x, Str)]
            if not body:
                st = 'stub' if has_stub else 'unimpl'
            elif len(body) == 1 and type(body[0]) is str and body[0].lower() in _TRIVIAL_STUB_ATOMS:
                st = 'stub'
            elif len(body) == 1 and body[0] in (['values', '0'], ['return', '0'], ['progn', '0'], ['progn', 'rc-ok']):
                st = 'stub'
            else:
                st = 'impl'
            grp = iface
        elif kind == 'hook-cmd':
            # (defhook lisp-name "symbol" :family fam :ret ... :args (...) body...)
            if len(f) < 4:
                continue
            if not (isinstance(f[2], Str) or (isinstance(f[2], list) and f[2] and isinstance(f[2][0], Str))):
                continue
            hname = symbol(f[1]) or str(f[1])
            sym = str(f[2]) if isinstance(f[2], Str) else str(f[2][0])
            key = '%s (%s)' % (hname, sym)
            tail = f[3:]
            i = 1 if (tail and isinstance(tail[0], list)) else 0
            has_stub = False
            grp = 'hooks'
            while i < len(tail) - 1 and type(tail[i]) is str and tail[i].startswith(':'):
                if tail[i] == ':stub' and tail[i + 1] not in ('nil', '0'):
                    has_stub = True
                elif tail[i] == ':family':
                    fv = tail[i + 1]
                    grp = str(fv) if isinstance(fv, Str) else (symbol(fv) or grp)
                i += 2
            body = [x for x in tail[i:] if not isinstance(x, Str)]
            if has_stub or not body:
                st = 'stub'
            elif len(body) == 1 and type(body[0]) is str and body[0].lower() in _TRIVIAL_STUB_ATOMS:
                st = 'stub'
            elif len(body) == 1 and body[0] in (['values', '0'], ['return', '0'], ['progn', '0']):
                st = 'stub'
            else:
                st = 'impl'
        else:
            continue
        if key not in seen:
            seen.add(key)
            out.append((key, st, grp))
    return out


def measure_functions(tree, tables):
    """[{'name', 'source', 'cells': [(key, done)], 'states': [state], 'groups': [group]}] for one system's tables"""
    out = []
    for t in tables:
        table = t['table']
        head = table.get('def_', table.get('def', table.get('var')))
        paths = _sources(tree, table['owners'], [head] if isinstance(head, str) else head)
        source = next(paths, None)
        if not source:
            continue
        tkind = t['table'].get('kind', 'def')
        if tkind in ('ipc-cmd', 'hook-cmd'):
            rows = _self_table_entries(tree, t['table'])
            if not rows:
                continue
            out.append({
                'name': t['name'],
                'source': source,
                'cells': [(k, st == 'impl') for k, st, _ in rows],
                'states': [st for _, st, _ in rows],
                'groups': [g or t['name'] for _, _, g in rows],
            })
            continue
        entries = table_entries(tree, t['table'])
        if not entries:
            continue
        impl = set()
        for spec in t.get('impl', ()):
            impl |= implemented(tree, spec)
        stubs = set()
        for spec in t.get('stub_impl', ()):
            stubs |= implemented(tree, spec)
        states = []
        cells = []
        for k, links, _ in entries:
            if links & impl:
                cells.append((k, True))
                states.append('impl')
            elif links & stubs:
                cells.append((k, False))
                states.append('stub')
            else:
                cells.append((k, False))
                states.append('unimpl')
        out.append({'name': t['name'], 'source': source,
                    'cells': cells, 'states': states,
                    'groups': [g or t['name'] for _, _, g in entries]})
    return out


def discover_os_layers(tree, machines_map):
    """discover ISA-parametric OS layers under src/os/<os>/"""
    out = {}
    for name in tree.dirs('src/os'):
        rel = 'src/os/' + name
        files = tree.files(rel)
        pref = 'os/' + name
        used_by = sorted(m for m, v in machines_map.items()
                         if name in v.get('os_layers', ())
                         or any(a == pref or a.startswith(pref + '/') for a in v.get('areas', ())))
        out[name] = {'files': len(files), 'used_by': used_by}
    return out


def measure_machines(tree, rules, isa_kinds):
    """every machine of src/sys (both 1-level src/sys/<board>/ and 2-level src/sys/<family>/<board>/),
    shared areas, and OS function tables"""
    machines, shared = {}, {}
    dev_areas = _dynamic_dev_areas(tree)
    rec_map = _rec_hosts_map(tree)
    family_dirs = set()

    for first in tree.dirs('src/sys'):
        if tree.exists('src/sys/%s/machine.cmake' % first):
            machines[first] = measure_machine(tree, first, rules, isa_kinds, dev_areas, rec_map)
        else:
            subs = [s for s in tree.dirs('src/sys/' + first)
                    if tree.exists('src/sys/%s/%s/machine.cmake' % (first, s))]
            if subs:
                family_dirs.add(first)
                for s in subs:
                    key = first + '/' + s
                    machines[key] = measure_machine(tree, key, rules, isa_kinds, dev_areas, rec_map)

    for first in tree.dirs('src/sys'):
        if first not in machines and first not in family_dirs:
            shared[first] = {'shared_by': sorted(m for m, v in machines.items() if 'sys/' + first in v['areas'])}

    functions = {}
    for system, tables in rules.FUNCTIONS.items():
        if system in tree.sources.owners:
            m = measure_functions(tree, tables)
            if m:
                functions[system] = m
    return machines, shared, functions
