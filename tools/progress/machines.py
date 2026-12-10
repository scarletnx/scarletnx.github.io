# SPDX-License-Identifier: GPL-3.0-or-later
"""The machines' half of the progress map: each machine's components, and the known OS functions of
the systems that have a committed table of them (about.html). rules.py holds the lists."""

import hashlib
import re

import sexp
from sexp import Str, symbol
import scan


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
    """the areas (sys/..., dev/...) a machine.cmake names"""
    return sorted(set(re.findall(r'(?<![\w/])((?:sys|dev)/[A-Za-z0-9_/]+)', text)))


def _calls(tree, files):
    """the symbols in call position, and the names defined by DEFUN/DEFMACRO, in FILES"""
    calls, defined = set(), set()
    for p in files:
        for f in sexp.walk(tree.forms(p)):
            if f and isinstance(f[0], str) and not isinstance(f[0], Str):
                calls.add(symbol(f[0]))
                if f[0] in ('defun', 'defmacro') and len(f) > 1 and symbol(f[1]):
                    defined.add(symbol(f[1]))
    return calls, defined


def measure_machine(tree, name, rules, isa_kinds):
    """one machine: its components {key: bool}, whether it is a skeleton, the shared areas it uses"""
    base = 'src/sys/' + name
    text = tree.text(base + '/machine.cmake')
    skeleton = is_skeleton(text)
    comps = {c['key']: False for c in rules.COMPONENTS}
    out = {'skeleton': skeleton, 'components': comps, 'areas': areas_of(text), 'guests': []}
    if skeleton:
        return out
    sets = machine_sets(text)
    guests = sets.get('XSPE_GUESTS', [])
    out['guests'] = guests
    files = list(tree.files(base))
    for a in out['areas']:
        if a != 'sys/' + name and tree.exists('src/' + a):
            files += tree.files('src/' + a)
    calls, defined = _calls(tree, files)
    paths = [p.split('/', 2)[2] for p in files]
    for c in rules.COMPONENTS:
        hit = False
        for v in c.get('cmake', []):
            hit |= bool(sets.get(v))
        hit |= any(isa_kinds.get(g) in c.get('guest_kinds', ()) for g in guests)
        for pre in c.get('calls', []):
            hit |= any(s == pre or (pre.endswith('-') and s.startswith(pre)) for s in calls)
        hit |= any(d in defined for d in c.get('defines', []))
        hit |= any(a in out['areas'] for a in c.get('areas', []))
        hit |= any(scan._match(p, c.get('paths', [])) for p in paths)
        comps[c['key']] = hit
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


def _forms(tree, files, heads):
    heads = {heads} if isinstance(heads, str) else set(heads)
    for p in tree.files('src/sys', files):
        for f in sexp.walk(tree.forms(p)):
            if f and isinstance(f[0], str) and f[0] in heads:
                yield f


def _group(spec, f, key):
    """the group (a detail map's tile) of one table entry: spec's 'group', an argument index, a plist key,
    'prefix' (a kernel name's leading capitalized word, Ke of KeBugCheck) or a fixed string"""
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
    """the universe of one function table: [(key, links, group)], links the names an implementation may
    give, group the detail map's tile of the entry"""
    kind = spec.get('kind', 'def')
    out = []
    if kind == 'def':
        arg = spec.get('arg', 1)
        for f in _forms(tree, spec['files'], spec.get('def_', spec.get('def'))):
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
        for f in _forms(tree, spec['files'], spec.get('def_', spec.get('def'))):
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
        for f in _forms(tree, spec['files'], ('defparameter', 'defvar')):
            if len(f) > 2 and symbol(f[1]) == spec['var'] and isinstance(f[2], list) and f[2][:1] == ['quote']:
                for item in f[2][1]:
                    if isinstance(item, list) and len(item) > spec.get('item', 1):
                        key = item[spec.get('item', 1)]
                        key = str(key) if isinstance(key, Str) else symbol(key)
                        out.append((key, {key}, _group(spec, item, key)))
    elif kind == 'library':
        # (def "library" ("NID" "name"-or-nil) ...): linked by NID (an implementation's names are hashed)
        for f in _forms(tree, spec['files'], spec.get('def_', spec.get('def'))):
            if len(f) < 2 or not isinstance(f[1], Str):
                continue
            for e in f[2:]:
                if isinstance(e, list) and e and isinstance(e[0], Str):
                    name = e[1] if len(e) > 1 and isinstance(e[1], Str) else None
                    out.append(('%s %s' % (f[1], name or e[0]), {str(e[0])}, str(f[1])))
    elif kind == 'module':
        # (def "module" "name" ...)
        for f in _forms(tree, spec['files'], spec.get('def_', spec.get('def'))):
            if len(f) < 2 or not isinstance(f[1], Str):
                continue
            for e in f[2:]:
                if isinstance(e, Str):
                    out.append(('%s %s' % (f[1], e), {str(e)}, str(f[1])))
    elif kind == 'numbered':
        # (def (number "name") ...)
        for f in _forms(tree, spec['files'], spec.get('def_', spec.get('def'))):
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
    for f in _forms(tree, spec['files'], spec.get('def_', spec.get('def'))):
        if kind == 'def':
            arg = spec.get('arg', 1)
            if len(f) > arg:
                k = f[arg]
                out.add(str(k) if isinstance(k, Str) else symbol(k))
        elif kind == 'service':
            # (defservice prefix "Interface" (command body...) ...)
            if len(f) > 3 and isinstance(f[2], Str):
                for c in f[3:]:
                    if isinstance(c, list) and c and symbol(c[0]):
                        out.add((str(f[2]), symbol(c[0])))
        elif kind == 'strings':
            # the strings at spec's 'args' (an index, a list of them, or 'rest' from 'from'), a list's
            # strings included: (defhle "lib" "name" ...), (defpthread ("sce" "posix") ...)
            if spec.get('args') == 'rest':
                items = f[spec.get('from', 1):]
            else:
                idx = spec.get('args', 1)
                items = [f[i] for i in ([idx] if isinstance(idx, int) else idx) if len(f) > i]
            for it in items:
                for x in (it if isinstance(it, list) else [it]):
                    if isinstance(x, Str):
                        x = str(x)
                        if spec.get('nid'):
                            # "#" and eleven characters is the NID itself (src/sys/orbis/hle/hle.lisp)
                            x = x[1:] if len(x) == 12 and x[0] == '#' else orbis_nid(x)
                        out.add(x)
        elif kind == 'iface-cmd':
            # (def "Interface" command-or-id ...)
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


def measure_functions(tree, tables):
    """[{'name', 'cells': [(key, done)], 'groups': [group of each cell]}] for one system's tables"""
    out = []
    for t in tables:
        if t.get('source') and not tree.exists(t['source']):
            continue    # a table this tree has not got yet (an older commit's): not counted
        entries = table_entries(tree, t['table'])
        impl = set()
        for spec in t['impl']:
            impl |= implemented(tree, spec)
        out.append({'name': t['name'], 'source': t.get('source', ''),
                    'cells': [(k, bool(links & impl)) for k, links, _ in entries],
                    'groups': [g or t['name'] for _, _, g in entries]})
    return out


def measure_machines(tree, rules, isa_kinds):
    """every directory of src/sys: a machine (it has a machine.cmake) or a shared area"""
    machines, shared = {}, {}
    names = tree.dirs('src/sys')
    for n in names:
        if tree.exists('src/sys/%s/machine.cmake' % n):
            machines[n] = measure_machine(tree, n, rules, isa_kinds)
    for n in names:
        if n not in machines:
            shared[n] = {'shared_by': sorted(m for m, v in machines.items() if 'sys/' + n in v['areas'])}
    functions = {}
    for system, tables in rules.FUNCTIONS.items():
        if tree.exists('src/sys/' + system):
            m = measure_functions(tree, tables)
            if m:
                functions[system] = m
    return machines, shared, functions
