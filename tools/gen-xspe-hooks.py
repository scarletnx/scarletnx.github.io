#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's HLE hooks: what each system hooks, and how far each hook is, as manual pages beside its ISA models.

    tools/gen-xspe-hooks.py XSPE [OUT]       OUT is _site/manual/xspe-hooks when not named

xspe's HLE replaces a program's library, SDK, BIOS or kernel functions by bodies in Lisp. Each is declared once, by
a top-level form of its platform, and most platforms declare them in core's shared grammar (src/core/hook.lisp:
HOOK-DECLARE, a prototype as a keyword plist after the data that names the function, then its body if it has one;
:via how its site is found, :install how it is taken over, :selector for a syscall-like hook). This reads those
forms from the checkout, as the Lisp would see them, never from a list kept here:

  Switch (Horizon) nn and NVN: DEFHOOK (handler "symbol" plist [body]) under src/os/horizon, nx and ounce, by
    :family; NVN's are those of src/sys/nx/nvn. A DEFHOOK with no body is answered by its handler's body when
    another DEFHOOK gives it, else the program's own code runs.
  Horizon SVCs: src/os/horizon/gen/svc.lisp's DEFSVC-DECL table, answered by the kernel's DEFSVC (svc #imm: a
    syscall-like hook, selected by the instruction's immediate).
  PS1 BIOS: DEFBIOS (table numbers "name" plist body), src/sys/ps1/bios: :via :address, the A0h/B0h/C0h entries
    selecting by t1 (R9).
  N64 libultra: DEFULTRA ("name" plist body), :via :match (found by its code's :pattern).
  Vita: DEFVHLE, DEFVHLE-NID, DEFVHLE-TODO (src/sys/vita/hle), each function's NID and family from the NID table
    (src/sys/vita/gen/nid.lisp DEFVNID, nidmore.lisp DEFVNID-MORE); a NID of the table no form answers is "no HLE".
  PS4 and PS5 (Orbis): DEFHLE, DEFHLE-FP, DEFHLE-TODO, DEFHLE-OBJECT, DEFHLE-NAMED, DEFHLE-ALIAS under
    src/os/orbis/hle (shared), src/sys/ps4/hle and src/sys/ps5/hle, by library; a NID is src/os/orbis/nid.lisp's
    (SHA-1 of the name and its salt, eleven characters).
  Xbox Series X|S: DEFXHLE, DEFXHLE-TODO over the export table (gen/exports.lisp, DEFXDLL), both under src/os/xbox or
    src/sys/xsx: an export no form defines is the dispatch's stub.
  Windows (win32): DEFWIN32-STDCALL, -CDECL, -THISCALL, -FASTCALL and -STUB (src/os/win32), by the DLL of the
    file's DEFWIN32-DLL.
  PS3: DEFHLE and DEFHLE-TODO by PRX module (a NID is SHA-1 of the name and src/sys/ps3/lv2/nid.lisp's suffix), and
    the lv2 syscalls (DEFLV2, DEFLV2-TODO: sc, selected by r11; a DEFLV2 by name has its number and prototype in
    src/os/lv2's DEFSVC-DECL).
  PSP: DEFPHLE (nid "name" (args) body), src/sys/psp/hle, by file.
  Xbox: the kernel's exports by ordinal (src/sys/xbox/kernel/gen/exports.lisp) and their DEFKERNEL and DEFKDATA.

A hook's prototype is its declaration's: RESULT (TYPE NAME, ...), each type by the name its platform's own keys and type
table give it (NVN's :nvn-ret, :nvn-args and DEFNVN-TYPE, win32's :win-ret, :win-args and DEFWIN32-TYPE; found by their
shape, gen-xspe-sys.py's PROTO_OF and TYPES_OF), else the ABI class of :ret and :args. OUT/PART/types.html has the
tables' types: kind, class, an enum's values, and the UNVERIFIED paragraph of a table's file when it has one.

A form whose head is a macro of its platform that writes one of those forms (a wrapper: the Orbis HLE's DEFPOSIX,
DEFPTHREAD, DEFATTR-SET, the Vita's DEFVHLE-ANSWER, the PS5's DEFHLE-AS ...) is expanded as the Lisp expands it, by
gen-xspe.py's small evaluator; one it cannot expand is counted as not read. Every machine or OS macro that declares a
hook (that reaches HOOK-DECLARE) and that this does not read is listed on the index, so a new kind shows.

A hook's status is what its form says: implemented (a body), stub (a body that is one constant, or returns one:
(ret 0), (ret-void); a -STUB form; a table's export the dispatch answers), todo (a -TODO form: known, no body), no
HLE (declared or in the table, answered by nothing). OUT/index.html is the view by system, OUT/PART/ each system's
groups, and a page of each group's hooks (NAME-2.html ... over 60 KB); hooks.json has the counts. The pages are
plain HTML with the manuals' manual.css (copied beside OUT when it is not there), no script, at most 64 KB
(tools/check-site.py). A system that can't be read is a page that says so and the others are made: the exit
status is then 3; no src/sys or src/os at all is status 1.
"""
import collections
import html
import importlib.util
import json
import os
import re
import subprocess
import shutil
import sys

sys.dont_write_bytecode = True  # no __pycache__ in tools/
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = 'https://github.com/scarletnx/xspe'
PAGE_MAX = 60 * 1024
SECTION = 'xspe hooks'
STATUS = (('body', 'implemented'), ('stub', 'stub'), ('todo', 'todo'), ('none', 'no HLE'))
RETURNS = {'ret': 1, 'ret-void': 0}  # the PS1 BIOS's returns (bios/kernel.lisp): (ret 0) answers 0
gx = gm = xs = None  # gen-xspe.py (reader, evaluator, Site), gen-manual.py (demangle), gen-xspe-sys.py (helpers)


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def esc(x):
    return html.escape(str(x))


def low(x):
    return str(x).lower()


# PROTO is gen-xspe-sys.py's Proto of its declaration, None where the declaration has no prototype
Hook = collections.namedtuple('Hook', 'group name key status note rel line way proto', defaults=(None,))


def split(items):
    """core's HOOK-SPLIT: the keyword plist at the head of ITEMS and the rest (the body) -> ({':key': v}, body)"""
    plist, k = {}, 0
    while k < len(items) and isinstance(items[k], gx.Sym) and str(items[k]).startswith(':'):
        plist[low(items[k])] = items[k + 1] if k + 1 < len(items) else None
        k += 2
    return plist, list(items[k:])


def proto_body(items, cls=None):
    """a platform's (... plist body) or (... (params) body) -> (plist, body); PARAMS alone are each a CLS, or, with
    none, said elsewhere (the Vita's NID table)"""
    if items and isinstance(items[0], gx.Sym) and str(items[0]).startswith(':'):
        return split(items)
    if items and isinstance(items[0], list):
        return words(items[0], cls) if cls else {}, list(items[1:])
    return {}, list(items)


def words(params, cls, ret=None):
    """the prototype of a form whose PARAMS are names alone, or (name type): each a CLS, as its macro reads it"""
    return {':ret': ret or cls, ':args': [a if isinstance(a, list) else [a, cls] for a in params]}


def const_p(x):
    return isinstance(x, int) or (isinstance(x, gx.Sym) and (low(x) in ('nil', 't') or
                                                               re.fullmatch(r'\+[^+]+\+', str(x))))


def status_of(body):
    """(status, note) of a body: none, one constant or a return of one (a stub), else implemented"""
    body = [b for b in body if not isinstance(b, gx.Str) or len(body) == 1]  # a docstring
    body = [b for b in body if not (isinstance(b, list) and b and isinstance(b[0], gx.Sym)
                                    and str(b[0]).startswith(':'))]  # an option, (:returns u64)
    if not body:
        return None
    if len(body) == 1:
        one = body[0]
        if const_p(one):
            return 'stub', f'answers {esc(gx.lisp_text(one))}'
        if isinstance(one, list) and gx.head(one) in RETURNS and len(one) == RETURNS[gx.head(one)] + 1 and \
                all(const_p(x) for x in one[1:]):
            return 'stub', 'answers ' + (esc(gx.lisp_text(one[1])) if len(one) > 1 else 'nothing')
    return 'body', 'implemented'


def way(plist, via, install):
    return f'{low(plist.get(":via", via)).lstrip(":")}, {low(plist.get(":install", install)).lstrip(":")}'


# ---- reading a platform's forms -----------------------------------------------------------------------------

class Reader:
    """one system's forms: READERS (head -> fn(form, src, start, end) -> [Hook]) over the files of DIRS, and the
    wrappers among the macros of those files and of MORE's (the platform's shared folders), expanded until they are
    such forms"""

    def __init__(self, root, dirs, readers, core, more=()):
        self.start(root, xs.lisp_files(root, *dirs), readers, core, xs.lisp_files(root, *more))

    def start(self, root, files, readers, core, more):
        """FILES are read; MORE's macros and values are known besides"""
        self.root, self.readers, self.files = root, readers, files
        self.hooks, self.unread = [], []
        self.lisp = gx.Lisp()
        for f in core:
            self.lisp.define(f)
        own = set()
        for rel in sorted(set(more) - set(self.files)) + self.files:
            for f, _, _ in xs.Src.get(root, rel).forms:
                self.lisp.define(f)
                for g in walk_defs(f, 'defmacro'):
                    own.add(low(g[1]))
        # a wrapper writes a form read here or another wrapper's
        toks = {m: set(tokens(gx.lisp_text(self.lisp.macros[m][1])))
                for m in own - set(readers) if m in self.lisp.macros}
        reach, self.wrappers = set(readers), set()
        while True:
            more = {m for m, t in toks.items() if m not in self.wrappers and t & reach}
            if not more:
                break
            self.wrappers |= more
            reach |= more

    def run(self):
        heads = set(self.readers) | self.wrappers
        for rel in self.files:
            s = xs.Src.get(self.root, rel)
            for f, start, end in s.forms:
                for g in xs.walk(f, heads):
                    self.read(g, s, start, end, 0)
        return self

    def read(self, f, s, start, end, depth):
        h = gx.head(f)
        if h in self.readers:
            self.hooks += self.readers[h](f, s, start, end)
            return
        try:
            if depth > 8:
                raise gx.Unread('expands too deep')
            self.lisp.steps = 0
            x = self.lisp.expand1(f)
        except Exception as e:  # noqa: BLE001 - a wrapper this can't expand is counted, not guessed
            self.unread.append((h, s.rel, s.line(start), f'{type(e).__name__}: {str(e)[:120]}'))
            return
        for g in xs.walk(x, set(self.readers) | self.wrappers):
            self.read(g, s, start, end, depth + 1)


def walk_defs(f, head):
    if gx.head(f) == head and len(f) > 1:
        yield f
    elif gx.head(f) in ('eval-when', 'progn'):
        for x in f[1:]:
            yield from walk_defs(x, head)


TOKEN = re.compile(r'[a-z0-9*+%/<>=!?&$^~.-]+')


def tokens(text):
    return TOKEN.findall(text.lower())


def name_line(s, start, end, name):
    return s.line_of(start, end, f'"{name}"')


# ---- the systems --------------------------------------------------------------------------------------------

def horizon(root, core, nvn):
    """the nn hooks (NVN's: nvn true), DEFHOOK: a body, else its handler's, else the program's code runs"""
    raw = []

    def defhook(f, s, start, end):
        plist, body = split(f[3:])
        raw.append((f, plist, body, s, start, end))
        return []
    Reader(root, ['horizon', 'nx', 'ounce'], {'defhook': defhook}, core).run()
    bodies = {}
    for f, plist, body, s, start, end in raw:
        st = status_of(body)
        if st:
            bodies.setdefault(low(f[1]), (st, s.rel, s.line(start)))
    types = xs.types_of(root, 'horizon', 'nx', 'ounce')
    out = []
    for f, plist, body, s, start, end in raw:
        if ('nvn' in xs.index(root).packages[s.rel] or '/nvn/' in s.rel) != nvn:
            continue
        sym = str(f[2])
        own = status_of(body)
        if own:
            st, note = own
        elif low(f[1]) in bodies:
            (st, note), rel, line = bodies[low(f[1])]
            note = f'{note}: {esc(low(f[1]))}\'s body ({rel.rsplit("/", 1)[-1]}:{line})'
        else:
            st, note = 'none', 'no body: the program\'s own code runs'
        ver = '' if low(plist.get(':key', ':any')) == ':any' else (
            f'{low(plist.get(":key")).lstrip(":")} 0x{plist.get(":lo", 0):06X}-0x{plist.get(":hi", 0xFFFFFFFF):06X}')
        dm = gm.demangle(sym)
        name = f'<code>{esc(dm)}</code><br><small><code>{esc(sym)}</code></small>' if dm else f'<code>{esc(sym)}</code>'
        out.append(Hook(low(plist.get(':family', '?')), name, esc(ver), st, note, s.rel, s.line(start),
                        way(plist, ':any', ':thunk'), xs.proto_of(plist, types)))
    return out, None


def horizon_svc(root, core):
    rel = xs.index(root).find('horizon', 'defsvc-decl')
    if not os.path.isfile(os.path.join(root, rel)):
        return [], None
    bodies = {}
    for f, s, start, end in xs.defs(root, xs.lisp_files(root, 'horizon'), {'defsvc'}):
        bodies[low(f[1])] = (status_of(f[2:]) or ('none', ''), s.rel, s.line(start))
    s, out = xs.Src.get(root, rel), []
    for f, start, end in s.forms:
        if gx.head(f) != 'defsvc-decl':
            continue
        plist = split(f[4:])[0]
        flags = [low(x).lstrip(':') for x in plist.get(':flags') or []]
        # an argument that goes out: (out "Type"), in its registers or through its address
        args = [[a[0], a[1] if low(a[2]) == ':in' else [gx.Sym('out'), a[1]]] for a in plist.get(':args') or []]
        b = bodies.get(low(f[2]))
        st = (b[0][0], f'{b[0][1]} (DEFSVC {b[1].rsplit("/", 1)[-1]}:{b[2]})') if b else \
            ('stub', 'a stub (hos.svc)') if 'stub' in flags else ('none', 'no DEFSVC')
        out.append(Hook('svc', f'<code>{esc(f[3])}</code>', f'svc #0x{f[1]:02X}', st[0], st[1], rel,
                        s.line(start), 'address (svc #imm), thunk', xs.proto_of({**plist, ':args': args})))
    return out, None


def ps1_bios(root, core):
    decls = {}  # (table, name) -> [(num, plist, rel, line), ...]
    for rel in xs.index(root).files('ps1', 'defsvc-decl'):
        s = xs.Src.get(root, rel)
        for d, start, _ in s.forms:
            if gx.head(d) == 'defsvc-decl' and len(d) >= 4 and isinstance(d[1], int):
                num = d[1]
                tbl = {0xA: 'a', 0xB: 'b', 0xC: 'c', 0x0: 'sys'}.get(num >> 8)
                if tbl:
                    decls.setdefault((tbl, str(d[3])), []).append((num & 0xFF, split(d[4:])[0], rel, s.line(start)))

    seen_decls = set()

    def defbios(f, s, start, end):
        table = low(f[1]).lstrip(':')
        entry = {'a': 'A0h', 'b': 'B0h', 'c': 'C0h'}.get(table, table)
        # Legacy form: (defbios :a #x2A "memcpy" [plist] body...) or (defbios :b (#x3D #x3E) "putchar" ...)
        arg2 = f[2]
        is_legacy = isinstance(arg2, int) or (isinstance(arg2, list) and arg2 and all(isinstance(x, int) for x in arg2))
        if is_legacy:
            plist, body = split(f[4:])
            nums = arg2 if isinstance(arg2, list) else [arg2]
            st = status_of(body) or ('none', 'no body')
            return [Hook(entry, f'<code>{esc(f[3])}</code>', f'{entry} t1=' + ' '.join(f'0x{n:02X}' for n in nums),
                         st[0], st[1], s.rel, s.line(start),
                         'address (t1), ' + low(plist.get(':install', ':thunk')).lstrip(':'), xs.proto_of(plist))]
        # Modern form: (defbios :a "memcpy" [plist] body...) or (defbios :a ("strtoul" "strtol") [plist] body...)
        names = [str(x) for x in arg2] if isinstance(arg2, list) else [str(arg2)]
        plist, body = split(f[3:])
        st = status_of(body) or ('none', 'no body')
        out = []
        for nm in names:
            infos = decls.get((table, nm))
            if infos:
                for num, dplist, _, _ in infos:
                    seen_decls.add((table, nm, num))
                    merged = {**dplist, **plist}
                    out.append(Hook(entry, f'<code>{esc(nm)}</code>', f'{entry} t1=0x{num:02X}', st[0], st[1],
                                    s.rel, s.line(start),
                                    'address (t1), ' + low(merged.get(':install', ':thunk')).lstrip(':'),
                                    xs.proto_of(merged)))
            else:
                out.append(Hook(entry, f'<code>{esc(nm)}</code>', f'{entry} t1=?', st[0], st[1], s.rel, s.line(start),
                                'address (t1), ' + low(plist.get(':install', ':thunk')).lstrip(':'), xs.proto_of(plist)))
        return out

    def defps1_sc(f, s, start, end):
        nm = str(f[1])
        plist, body = split(f[2:])
        st = status_of(body) or ('none', 'no body')
        infos = decls.get(('sys', nm))
        if infos:
            out = []
            for num, dplist, _, _ in infos:
                seen_decls.add(('sys', nm, num))
                merged = {**dplist, **plist}
                out.append(Hook('SYS', f'<code>{esc(nm)}</code>', f'SYS r4=0x{num:02X}', st[0], st[1],
                                s.rel, s.line(start),
                                'address (r4), ' + low(merged.get(':install', ':thunk')).lstrip(':'),
                                xs.proto_of(merged)))
            return out
        return [Hook('SYS', f'<code>{esc(nm)}</code>', 'SYS r4=?', st[0], st[1], s.rel, s.line(start),
                     'address (r4), ' + low(plist.get(':install', ':thunk')).lstrip(':'), xs.proto_of(plist))]

    r = Reader(root, ['ps1'], {'defbios': defbios, 'defps1-sc': defps1_sc}, core).run()
    # Any declared PS1 BIOS/SYS calls in src/os/ps1/svc.lisp without a body show as no HLE
    out = list(r.hooks)
    for (tbl, nm), infos in decls.items():
        entry = {'a': 'A0h', 'b': 'B0h', 'c': 'C0h', 'sys': 'SYS'}.get(tbl, tbl)
        for num, dplist, rel, line in infos:
            if (tbl, nm, num) not in seen_decls:
                key = f'SYS r4=0x{num:02X}' if tbl == 'sys' else f'{entry} t1=0x{num:02X}'
                note = 'in svc.lisp, no DEFPS1-SC' if tbl == 'sys' else 'in svc.lisp, no DEFBIOS'
                out.append(Hook(entry, f'<code>{esc(nm)}</code>', key, 'none', note, rel, line,
                                'address (r4), thunk' if tbl == 'sys' else 'address (t1), thunk', xs.proto_of(dplist)))
    return out, r


def n64(root, core):
    def defultra(f, s, start, end):
        plist, body = split(f[2:])
        st = status_of(body) or ('none', 'no body')
        n = len(plist.get(':patterns') or [1])
        return [Hook('libultra', f'<code>{esc(f[1])}</code>', f'{n} pattern{"s" if n > 1 else ""}', st[0], st[1],
                     s.rel, s.line(start), way(plist, ':match', ':any'), xs.proto_of(plist))]
    r = Reader(root, ['n64'], {'defultra': defultra}, core).run()
    return r.hooks, r


def vita(root, core):
    table = {}
    for rel in xs.index(root).files('vita', 'defvnid', 'defvnid-more'):
        if os.path.isfile(os.path.join(root, rel)):
            s = xs.Src.get(root, rel)
            for f, start, end in s.forms:
                if gx.head(f) == 'defvnid' or (gx.head(f) == 'defvnid-more' and f[1] not in table):
                    # DEFVNID: NID "name" "family" ret place ((name type place) ...); -MORE has the name alone
                    table[f[1]] = (str(f[2]), str(f[3]), rel, s.line(start), xs.proto_of(
                        {':ret': f[4], ':args': f[6], **split(f[7:])[0]}) if gx.head(f) == 'defvnid' else None)
    by_name = {v[0]: k for k, v in table.items()}
    found = {}

    def add(nid, name, st, s, line, plist):
        found.setdefault(nid if nid is not None else name, (name, st, s.rel, line, way(plist, ':import', ':thunk'),
                                                           xs.proto_of(plist)))
        return []

    def defvhle(f, s, start, end):
        plist, body = proto_body(f[2:])
        return add(by_name.get(str(f[1])), str(f[1]), status_of(body) or ('none', 'no body'), s, s.line(start), plist)

    def defvhle_nid(f, s, start, end):
        plist, body = proto_body(f[3:])
        return add(f[1], str(f[2]), status_of(body) or ('none', 'no body'), s, s.line(start), plist)

    def defvhle_todo(f, s, start, end):
        for n in f[1:]:
            if isinstance(n, gx.Str):
                add(by_name.get(str(n)), str(n), ('todo', 'todo: logs its first call, returns 0'), s,
                    name_line(s, start, end, n), {})
        return []
    r = Reader(root, ['vita'], {'defvhle': defvhle, 'defvhle-nid': defvhle_nid, 'defvhle-todo': defvhle_todo},
               core).run()
    out = []
    for nid, (name, fam, rel, line, pr) in table.items():
        h = found.pop(nid, None)
        if h:
            out.append(Hook(fam, f'<code>{esc(name)}</code>', f'0x{nid:08X}', h[1][0], h[1][1], h[2], h[3], h[4],
                            h[5] or pr))
        else:
            out.append(Hook(fam, f'<code>{esc(name)}</code>', f'0x{nid:08X}', 'none', 'in the NID table, no HLE',
                            rel, line, 'import, thunk', pr))
    for k, (name, st, rel, line, w, pr) in found.items():
        out.append(Hook('(not in the table)', f'<code>{esc(name)}</code>', f'0x{k:08X}' if isinstance(k, int) else '',
                        st[0], st[1], rel, line, w, pr))
    return out, r


def orbis(root, core, dirs):
    sources = xs.index(root)
    if not any(sources.owners.get(owner) for owner in dirs):
        return [], None
    salt = xs.salt_of(root, sources.find('orbis', '*nid-salt*'), '*nid-salt*')
    alpha = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+-'

    def nid(name):
        if len(name) == 12 and name[0] == '#':
            return name[1:]
        v = xs.sha_le(name, salt, 8)
        return ''.join(alpha[(v >> (58 - 6 * i)) & 63] for i in range(10)) + alpha[4 * (v & 15)]

    def hook(lib, name, st, s, line, plist, shown=None):
        return Hook(str(lib), f'<code>{esc(shown or name)}</code>', f'<code>{esc(nid(str(name)))}</code>', st[0], st[1],
                    s.rel, line, way(plist, ':import', ':thunk'), xs.proto_of(plist))

    def defhle(f, s, start, end):
        plist, body = proto_body(f[3:], 'u64')
        return [hook(f[1], f[2], status_of(body) or ('none', 'no body'), s, name_line(s, start, end, f[2]), plist)]

    def defhle_fp(f, s, start, end):
        def cls(t):
            return ':u64' if low(t) == ':int' else t
        return [hook(f[1], f[2], status_of(f[5:]) or ('none', 'no body'), s, name_line(s, start, end, f[2]),
                     {':ret': cls(f[3]), ':args': [[a[0], cls(a[1])] for a in f[4]]})]

    def defhle_todo(f, s, start, end):
        out, items = [], list(f[2:])
        while items:
            n = items.pop(0)
            plist = {}
            while items and isinstance(items[0], gx.Sym) and str(items[0]).startswith(':'):
                plist[low(items.pop(0))] = items.pop(0) if items else None
            if isinstance(n, gx.Str):
                st = ('none', 'declared, :via :none') if low(plist.get(':via', '')) == ':none' else \
                    ('todo', 'todo: logs, returns 0')
                out.append(hook(f[1], n, st, s, name_line(s, start, end, n), plist))
        return out

    def defhle_object(f, s, start, end):
        return [hook(f[1], f[2], ('body', 'data: an object of ' + esc(gx.lisp_text(f[3])) + ' bytes'), s,
                     name_line(s, start, end, f[2]), {})]

    def defhle_named(f, s, start, end):
        plist, body = proto_body(f[4:], 'u64')
        return [hook(f[1], f[2], status_of(body) or ('none', 'no body'), s, name_line(s, start, end, f[2]), plist,
                     f'{f[3]} {f[2]}')]

    def defhle_alias(f, s, start, end):
        return [hook(f[1], f[2], ('body', f'runs {esc(f[3])}\'s'), s, name_line(s, start, end, f[2]), {},
                     f'{f[3]} {f[2]}')]
    readers = {'defhle': defhle, 'defhle-fp': defhle_fp, 'defhle-todo': defhle_todo, 'defhle-object': defhle_object,
               'defhle-named': defhle_named, 'defhle-alias': defhle_alias}
    r = Reader(root, dirs, readers, core, ['orbis', 'ps4', 'ps5']).run()
    return r.hooks, r


def xsx(root, core):
    exports = {}
    owners = ('xsx', 'xbox')  # the console's machine and, since it has a layer of its own, src/os/xbox
    for rel in (r for o in owners for r in xs.index(root).files(o, 'defxdll')):
        s = xs.Src.get(root, rel)
        for f, start, end in s.forms:
            if gx.head(f) == 'defxdll':
                for e in f[2:]:
                    exports[(low(f[1]), str(e[0]))] = (str(f[1]), e[1], rel, s.line_of(start, end, f'"{e[0]}"'),
                                                          xs.proto_of(split(e[2:])[0]))
    found = {}

    def defxhle(f, s, start, end):
        plist, body = split(f[3:])
        st = status_of(body) or ('none', 'no body')
        for dll in (f[1] if isinstance(f[1], list) else [f[1]]):
            found.setdefault((low(dll), str(f[2])), (str(dll), st, s.rel, name_line(s, start, end, f[2]),
                                                     xs.proto_of(plist)))
        return []

    def defxhle_todo(f, s, start, end):
        for n in f[2:]:
            if isinstance(n, gx.Str):
                found.setdefault((low(f[1]), str(n)), (str(f[1]), ('todo', 'todo: a stub that says it'), s.rel,
                                                         name_line(s, start, end, n), None))
        return []
    r = Reader(root, owners, {'defxhle': defxhle, 'defxhle-todo': defxhle_todo}, core).run()
    out = []
    for k, (dll, st, rel_, line, pr) in found.items():
        e = exports.pop(k, None)  # a form with no :ret takes the table's prototype
        out.append(Hook(dll, f'<code>{esc(k[1])}</code>', '' if not e or e[1] is None or low(e[1]) == 'nil'
                        else str(e[1]), st[0], st[1], rel_, line, 'import, thunk', pr or (e and e[4])))
    for (_, name), (dll, ordinal, rel_, line, pr) in exports.items():
        out.append(Hook(dll, f'<code>{esc(name)}</code>',
                        '' if ordinal is None or low(ordinal) == 'nil' else str(ordinal),
                        'stub', 'in the export table: the dispatch\'s stub', rel_, line, 'import, thunk', pr))
    return out, r


def win32(root, core):
    files = xs.lisp_files(root, 'win32')
    types = xs.types_of(root, 'win32')
    out = []
    conv = {'defwin32-stdcall': 'stdcall', 'defwin32-cdecl': 'cdecl', 'defwin32-thiscall': 'thiscall',
            'defwin32-fastcall': 'fastcall', 'defwin32-stub': 'stub'}
    for rel in files:
        s, dll = xs.Src.get(root, rel), None
        for f, start, end in s.forms:
            h = gx.head(f)
            if h == 'defwin32-dll':
                dll = str(f[1])
            elif h in conv and len(f) > 1:
                plist, body = split(f[2:])
                st = ('stub', 'DEFWIN32-STUB') if h == 'defwin32-stub' else \
                    status_of(body) or ('none', 'declared, no body')
                o = plist.get(':ordinal')
                out.append(Hook(dll or rel.rsplit('/', 1)[-1][:-5], f'<code>{esc(f[1])}</code>',
                                '' if o is None else str(o), st[0], conv[h] if st[0] == 'none' else st[1], rel,
                                s.line(start),
                                way(plist, ':import', ':thunk'), xs.proto_of(plist, types)))
    return out, None


def ps3(root, core):
    if not xs.index(root).find('ps3', '*nid-suffix*'):
        return [], None
    suffix = xs.salt_of(root, xs.index(root).find('ps3', '*nid-suffix*'), '*nid-suffix*')

    def defhle(f, s, start, end):
        opts, body = xs.opts_body(f[4:])
        nid = opts.get(':nid') if isinstance(opts.get(':nid'), int) else xs.sha_le(str(f[2]), suffix, 4)
        st = status_of(body) or ('none', 'no body')
        return [Hook(str(f[1]), f'<code>{esc(f[2])}</code>', f'0x{nid:08X}', st[0], st[1], s.rel,
                     name_line(s, start, end, f[2]), 'import, thunk',
                     xs.proto_of(words(f[3], 'u64', opts.get(':returns', 's32'))))]

    def defhle_todo(f, s, start, end):
        out = []
        for e in f[2:]:
            name, nid = (str(e[1]), e[0]) if isinstance(e, list) else (str(e), xs.sha_le(str(e), suffix, 4))
            out.append(Hook(str(f[1]), f'<code>{esc(name)}</code>', f'0x{nid:08X}', 'todo',
                            'todo: known, no body (DEFHLE-TODO)', s.rel, name_line(s, start, end, name),
                            'import, thunk'))
        return out

    def deflv2(f, s, start, end):
        number, name, plist, body = xs.lv2_parts(root, f)
        st = status_of(body) or ('none', 'no body')
        return [Hook('lv2 syscalls', f'<code>{esc(name)}</code>', f'sc r11={number}', st[0], st[1], s.rel,
                     s.line(start), 'address (r11), thunk', xs.proto_of(plist))]

    def deflv2_todo(f, s, start, end):
        return [Hook('lv2 syscalls', f'<code>{esc(e[1])}</code>', f'sc r11={e[0]}', 'todo',
                     'todo: known, no body (DEFLV2-TODO)', s.rel, s.line(start), 'address (r11), thunk')
                for e in f[1:] if isinstance(e, list)]
    r = Reader(root, ['ps3'], {'defhle': defhle, 'defhle-todo': defhle_todo, 'deflv2': deflv2,
                                   'deflv2-todo': deflv2_todo}, core).run()
    return r.hooks, r


def psp(root, core):
    def defphle(f, s, start, end):
        st = status_of(f[4:]) or ('none', 'no body')
        return [Hook(s.rel.rsplit('/', 1)[-1][:-5], f'<code>{esc(f[2])}</code>', f'0x{f[1]:08X}', st[0], st[1],
                     s.rel, s.line(start), 'import, thunk', xs.proto_of(words(f[3], 'u32')))]
    r = Reader(root, ['psp'], {'defphle': defphle}, core).run()
    return r.hooks, r


def xbox(root, core):
    rel = xs.index(root).find('xbox', '*kernel-exports*')
    if not os.path.isfile(os.path.join(root, rel)):
        return [], None
    s, exports = xs.Src.get(root, rel), None
    for f, start, end in s.forms:
        for g in xs.walk(f, {'defparameter'}):
            if low(g[1]) == '*kernel-exports*':
                exports, line0 = g[2][1], s.line(start)
    if exports is None:
        raise ValueError(f'no *kernel-exports* in {rel}')
    bodies = {}
    for f, s2, start, end in xs.defs(root, xs.lisp_files(root, 'xbox'), {'defkernel', 'defkdata'}):
        st = (status_of(f[3:]) or ('none', 'no body')) if gx.head(f) == 'defkernel' else ('body', 'data: its contents')
        bodies[str(f[1])] = (st, s2.rel, s2.line(start),
                             xs.proto_of(words(f[2], 'u32')) if gx.head(f) == 'defkernel' else None)
    out = []
    for e in exports:
        b = bodies.get(str(e[1]))
        if b:
            out.append(Hook('xboxkrnl.exe', f'<code>{esc(e[1])}</code>', str(e[0]), b[0][0], b[0][1], b[1], b[2],
                            f'import ({low(e[2]).lstrip(":")}), thunk', b[3]))
        else:
            out.append(Hook('xboxkrnl.exe', f'<code>{esc(e[1])}</code>', str(e[0]), 'none',
                            'no body: refused, the run stops', rel, s.line_of(0, len(s.text), f'"{e[1]}"'),
                            f'import ({low(e[2]).lstrip(":")}), thunk'))
    return out, None


# (key, title, the key's column, what, reader)
PARTS = [
    ('horizon-nn', 'Switch: nn', 'Versions', 'DEFHOOK: the SDK\'s and C library\'s functions, by family',
     lambda r, c: horizon(r, c, False)),
    ('horizon-nvn', 'Switch: NVN', 'Versions', 'DEFHOOK: NVN\'s functions, by family',
     lambda r, c: horizon(r, c, True)),
    ('horizon-svc', 'Switch: SVCs', 'SVC', 'DEFSVC-DECL and DEFSVC: svc #imm', horizon_svc),
    ('ps1-bios', 'PS1: BIOS', 'Entry, number', 'DEFBIOS: the A0h, B0h and C0h functions, t1 their number', ps1_bios),
    ('n64-libultra', 'N64: libultra', 'Found by', 'DEFULTRA: found by its code', n64),
    ('vita', 'Vita', 'NID', 'DEFVHLE and its forms over the NID table, by family', vita),
    ('orbis', 'PS4 and PS5: shared (Orbis)', 'NID', 'DEFHLE and its forms, by library',
     lambda r, c: orbis(r, c, ['orbis'])),
    ('ps4', 'PS4', 'NID', 'DEFHLE and its forms, by library',
     lambda r, c: orbis(r, c, ['ps4'])),
    ('ps5', 'PS5', 'NID', 'DEFHLE and its forms, by library',
     lambda r, c: orbis(r, c, ['ps5'])),
    ('ps3', 'PS3', 'NID or syscall', 'DEFHLE by PRX module, DEFLV2: sc, r11 its number', ps3),
    ('psp', 'PSP', 'NID', 'DEFPHLE, by file', psp),
    ('xbox', 'Xbox: kernel', 'Ordinal', 'the kernel\'s exports, DEFKERNEL and DEFKDATA', xbox),
    ('xsx', 'Xbox Series X|S', 'Ordinal', 'DEFXHLE over the export table (DEFXDLL), by DLL', xsx),
    ('win32', 'Windows (win32)', 'Ordinal', 'DEFWIN32-STDCALL, -CDECL ... and -STUB, by DLL', win32),
]
READ = {'defhook', 'defsvc-decl', 'defsvc', 'defbios', 'defps1-sc', 'defultra', 'defvhle', 'defvhle-nid', 'defvhle-todo', 'defhle',
        'defhle-fp', 'defhle-todo', 'defhle-object', 'defhle-named', 'defhle-alias', 'defxhle', 'defxhle-todo',
        'defxdll', 'defwin32-stdcall', 'defwin32-cdecl', 'defwin32-thiscall', 'defwin32-fastcall', 'defwin32-stub',
        'deflv2', 'deflv2-todo', 'defphle', 'defkernel', 'defkdata'}


def declarers(root):
    """the machine and OS macros that declare a hook: those that reach core's HOOK-DECLARE, through the functions and
    macros of their system's folder -> {name: (rel, line)}"""
    dirs = xs.index(root).owners
    out = {}
    for d in sorted(dirs):
        defs = {}
        for rel in dirs[d]:
            s = xs.Src.get(root, rel)
            if 'hook-declare' not in s.text and 'defmacro' not in s.text:
                continue
            for f, start, end in s.forms:
                for h in ('defmacro', 'defun'):
                    for g in walk_defs(f, h):
                        defs[low(g[1])] = (h, set(tokens(gx.lisp_text(g[2:]))), rel, s.line(start))
        reach = {'hook-declare'}
        while True:
            more = {n for n, (_, toks, _, _) in defs.items() if n not in reach and toks & reach}
            if not more:
                break
            reach |= more
        out.update({n: (rel, line) for n, (h, _, rel, line) in defs.items() if h == 'defmacro' and n in reach})
    return out


# ---- the pages ----------------------------------------------------------------------------------------------

def pct(d, t):
    return 100.0 * d / t if t else 0.0


def bar(c, n):
    """the counts C as a bar of 20 cells: # implemented, + stub, ~ todo, . no HLE"""
    cells, acc = [], 0
    for k, ch in (('body', '#'), ('stub', '+'), ('todo', '~'), ('none', '.')):
        acc += c.get(k, 0)
        cells.append((ch, round(20 * acc / n) if n else 0))
    s, prev = '', 0
    for ch, upto in cells:
        s += ch * (upto - prev)
        prev = upto
    return f'<code>[{s}]</code>'


class Pages:
    def __init__(self, site):
        self.site = site

    def src(self, rel, line):
        return f'{REPO}/blob/{self.site.commit or "main"}/src/{rel}#L{line}'

    def write(self, rel, title, crumbs, head, sections):
        """REL.html (REL-2.html ...): HEAD then SECTIONS, each (start, end, blocks): the blocks between START and
        END (a table's), cut over pages under PAGE_MAX, each page opening and closing the sections it has -> each
        block's page"""
        pages, cur, size = [], [], len(head.encode())
        for k, (start, end, blocks) in enumerate(sections):
            around = len(start.encode()) + len(end.encode())
            for b in blocks:
                n = len(b.encode()) + 1
                if cur and size + n + (around if cur[-1][0] != k else 0) > PAGE_MAX:
                    pages.append(cur)
                    cur, size = [], 2048
                size += n + (around if not cur or cur[-1][0] != k else 0)
                cur.append((k, b))
        pages.append(cur)
        base = rel.rsplit('/', 1)[-1]
        for k, chunk in enumerate(pages):
            nav = '' if len(pages) == 1 else '<p class="nav">Page ' + ' '.join(
                f'<b>{j + 1}</b>' if j == k else f'<a href="{base}{"" if j == 0 else f"-{j + 1}"}.html">{j + 1}</a>'
                for j in range(len(pages))) + '</p>'
            parts, last = [], None
            for s, b in chunk:
                if s != last:
                    if last is not None:
                        parts.append(sections[last][1])
                    parts.append(sections[s][0])
                    last = s
                parts.append(b)
            if last is not None:
                parts.append(sections[last][1])
            body = (head if k == 0 else f'<h1>{esc(title)} ({k + 1})</h1>') + nav + '\n'.join(parts) + nav
            self.site.page(f'{rel if k == 0 else f"{rel}-{k + 1}"}.html', title, crumbs, body)
        return [f'{base}.html' if k == 0 else f'{base}-{k + 1}.html' for k, chunk in enumerate(pages) for _ in chunk]


def page_name(text):
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', text).strip('_') or 'x'


def counts(hooks):
    c = collections.Counter(h.status for h in hooks)
    return [c.get(k, 0) for k, _ in STATUS], c


def name_key(h):
    return re.sub('<[^>]+>', '', h.name).lower()


def group_page(P, rel, title, crumbs, col, items, links):
    """a group's hooks: a table of those with HLE (implemented, stub, todo), then those with none, a table where they
    have prototypes, else a list; what the group's hooks share (how they are found, their file) is said once above.
    LINKS {type symbol: href}"""
    cs, _ = counts(items)
    ways, files = {h.way for h in items}, {h.rel for h in items}
    one_way, one_file = len(ways) == 1, len(files) == 1
    said = dict(STATUS)
    protos = [h.proto for h in items]
    sig, none_sig = any(protos), any(h.proto for h in items if h.status == 'none')

    def proto(h):
        return f'<td>{xs.proto_html(h.proto, links) if h.proto else "not declared"}</td>'

    def where(h):
        return str(h.line) if one_file else \
            f'<a class="src" href="{P.src(h.rel, h.line)}">{esc(h.rel.rsplit("/", 1)[-1])}:{h.line}</a>'
    rows = [f'<tr><td>{h.name}</td><td>{h.key}</td>' + (proto(h) if sig else '') +
            ('' if one_way else f'<td>{esc(h.way)}</td>') +
            f'<td>{said[h.status]}{": " + h.note if h.note and h.note != said[h.status] else ""}</td>'
            f'<td>{where(h)}</td></tr>' for h in sorted(items, key=name_key) if h.status != 'none']
    none = sorted((h for h in items if h.status == 'none'), key=name_key)
    notes = collections.Counter(h.note for h in none)
    common = notes.most_common(1)[0][0] if notes else ''
    rest = [f'<tr><td>{h.name}' + (f' ({h.note})' if h.note != common else '') + f'</td><td>{h.key}</td>{proto(h)}'
            f'<td>{where(h)}</td></tr>' for h in none] if none_sig else [
            f'<li>{h.name}{" " + h.key if h.key else ""}' + (f' ({h.note})' if h.note != common else '') +
            f' <small>{where(h)}</small></li>' for h in none]
    head = (f'<h1>{esc(title)}</h1><p>{len(items)} hooks: ' + ', '.join(f'{n} {t}' for n, (_, t) in zip(cs, STATUS)) +
            '.' + (f' Found by, taken over by: {esc(next(iter(ways)))}.' if one_way else '') +
            (f' All in <a class="src" href="{P.src(next(iter(files)), 1)}">{esc(next(iter(files)))}</a>, at the '
             'lines given.' if one_file else '') + '</p>' + xs.unverified_note(protos, 'types.html'))
    heads = f'<table class="fields"><tr><th>Function</th><th>{esc(col)}</th>'
    result = '<th>Result (arguments)</th>'
    sections = [(heads + (result if sig else '') +
                 ('' if one_way else '<th>Found by, taken over by</th>') + '<th>Status</th><th>Line</th></tr>',
                 '</table>', rows)] if rows else []
    if rest:
        start, end = (f'{heads}{result}<th>Line</th></tr>', '</table>') if none_sig else ('<ul class="cols">', '</ul>')
        sections.append((f'<h2>No HLE</h2><p>{esc(common)}.</p>{start}', end, rest))
    P.write(rel, title, crumbs, head, sections)


def once(hooks):
    """a function declared again in its group (a -TODO form, then its body) is one hook, the first unless a later
    one has a body where it has none (REGISTER-HLE and its kind)"""
    out = {}
    for h in hooks:
        k = (h.group, h.name, h.key)
        if k not in out or (out[k].status in ('todo', 'none') and h.status in ('body', 'stub')):
            out[k] = h
    return list(out.values())


def part_pages(P, key, title, col, what, hooks, reader):
    crumbs = [(f'{key}/', title)]
    groups = collections.defaultdict(list)
    for h in hooks:
        groups[h.group].append(h)
    protos = [h.proto for h in hooks if h.proto]
    links, made = {}, xs.types_page(protos)
    if made:
        head, trs, (start, end), syms = made
        name = f'{title}: types'
        links = {y: f'{page}#{y}' for page, y in zip(
            P.write(f'{key}/types', name, crumbs, f'<h1>{esc(name)}</h1>{head}', [(start, end, trs)]), syms)}
    rows, names = [], {'index': None, 'types': None}
    for g in sorted(groups, key=lambda x: x.lower()):
        name = page_name(g)
        while name.lower() in names:
            name += '_'
        names[name.lower()] = g
        items = groups[g]
        cs, c = counts(items)
        group_page(P, f'{key}/{name}', f'{title}: {g}', crumbs, col, items, links)
        rows.append(f'<tr><td><a href="{name}.html">{esc(g)}</a></td><td>{len(items)}</td>' +
                    ''.join(f'<td>{n}</td>' for n in cs) + f'<td>{pct(c["body"], len(items)):.0f}%</td>'
                    f'<td>{bar(c, len(items))}</td></tr>')
    cs, c = counts(hooks)
    sections = [('<table class="fields"><tr><th>Group</th><th>Hooks</th>' +
                 ''.join(f'<th>{t}</th>' for _, t in STATUS) + '<th>%</th><th></th></tr>', '</table>', rows)]
    if reader is not None and reader.unread:
        sections.append(('<h2>Not read</h2><p>Forms of a wrapper macro that could not be expanded here, so their '
                         'hooks are not counted:</p><table class="fields"><tr><th>Form</th><th>Where</th><th>Why</th>'
                         '</tr>', '</table>', [
                             f'<tr><td><code>{esc(h)}</code></td><td><a class="src" href="{P.src(rel, line)}">'
                             f'{esc(rel)}:{line}</a></td><td>{esc(why)}</td></tr>'
                             for h, rel, line, why in reader.unread]))
    P.write(f'{key}/index', title, [],
            f'<h1>{esc(title)}</h1><p>{esc(what)}. {len(hooks)} hooks in {len(groups)} groups: ' +
            ', '.join(f'{n} {t}' for n, (_, t) in zip(cs, STATUS)) + f' ({pct(c["body"], len(hooks)):.1f}% '
            'implemented). The bar: <code>#</code> implemented, <code>+</code> stub, <code>~</code> todo, '
            '<code>.</code> no HLE.</p>' + said_types(protos, len(hooks), made) +
            xs.unverified_note(protos, 'types.html'), sections)
    return cs, c, dict(prototypes=len(protos), typed=sum(p.named for p in protos))


def said_types(protos, n, made):
    """the sentence of a system's index on its hooks' prototypes"""
    if not protos:
        return ''
    named = sum(p.named for p in protos)
    return (f'<p>{len(protos)} of the {n} have a prototype' +
            (f', {named} of them with each type by its name (<a href="types.html">the types</a>)' if made else '') +
            '; the other types are ABI classes: <code>u32</code>, <code>addr</code> (a guest address) ...</p>')


class Site:
    """OUT's pages: the crumbs from the main page through the xspe models, and the manuals' stylesheet. PART is OUT's
    folder in manual/, SECTION its name, TOOL what makes it (tools/gen-xspe-machines.py's are other ones)"""

    def __init__(self, out, commit, part='xspe-hooks', section=SECTION, tool='gen-xspe-hooks.py'):
        self.out, self.commit, self.part, self.section, self.tool = out, commit, part, section, tool

    def page(self, rel, title, crumbs, body):
        up = '../' * (rel.count('/') + 1)  # to manual/
        nav = (f'<p class="nav"><a href="{up}../">ScarletNX</a> / <a href="{up}xspe/">xspe models</a> / '
               f'<a href="{up}{self.part}/">{self.section}</a>' +
               ''.join(f' / <a href="{up}{self.part}/{h}">{esc(t)}</a>' for h, t in crumbs) + '</p>')
        src = f'<a href="{REPO}/tree/{self.commit}">{self.commit[:12]}</a>' if self.commit else 'its checkout'
        doc = (f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
               f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
               f'<meta name="color-scheme" content="light dark">\n<title>{esc(title)} - {self.section}</title>\n'
               f'<link rel="stylesheet" href="{up}manual.css">\n</head>\n<body>\n{nav}\n{body}\n<hr>\n'
               f'<p class="foot">Made from <a href="{REPO}">xspe</a> at {src} by tools/{self.tool}. xspe is '
               f'GPL-3.0-or-later.</p>\n</body>\n</html>\n')
        path = os.path.join(self.out, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(doc)


def build(site, xspe):
    """SITE's pages of XSPE's hooks -> (the summary, or None when XSPE has no src/sys or src/os; the systems not read)"""
    global gx, gm, xs
    root = os.path.join(xspe, 'src')
    if not any(os.path.isdir(os.path.join(root, d)) for d in ('sys', 'os')):
        return None, []
    gx = gx or _load('gen_xspe_reader', 'gen-xspe.py')
    gm = gm or _load('gen_manual_parsers', 'gen-manual.py')
    xs = xs or _load('gen_xspe_sys_helpers', 'gen-xspe-sys.py')
    xs.gx, xs.gm = gx, gm
    xs.Src.cache = {}
    core = gx.core_forms(xspe)
    P = Pages(site)
    rows, failed, data, wrappers = [], [], {}, set()
    for key, title, col, what, fn in PARTS:
        try:
            hooks, reader = fn(root, core)
            hooks = once(hooks)
            wrappers |= getattr(reader, 'wrappers', set())
            if not hooks:
                continue
            cs, c, typed = part_pages(P, key, title, col, what, hooks, reader)
        except Exception as e:  # a part this can't read is a page saying so
            failed.append(key)
            print(f'gen-xspe-hooks: {key}: {type(e).__name__}: {e}', file=sys.stderr)
            site.page(f'{key}/index.html', title, [],
                      f'<h1>{esc(title)}</h1><p>Not made this time: it could not be read '
                      f'(<code>{esc(type(e).__name__)}: {esc(str(e)[:200])}</code>).</p>')
            rows.append(f'<tr><td><a href="{key}/">{esc(title)}</a></td><td colspan="8">not made this time</td>'
                        f'<td>{esc(what)}</td></tr>')
            continue
        n = sum(cs)
        data[key] = dict(title=title, hooks=n, **typed, **{k: v for (k, _), v in zip(STATUS, cs)})
        rows.append(f'<tr><td><a href="{key}/">{esc(title)}</a></td><td>{n}</td>' +
                    ''.join(f'<td>{v}</td>' for v in cs) + f'<td>{pct(c["body"], n):.1f}%</td><td>{bar(c, n)}</td>'
                    f'<td>{esc(what)}</td></tr>')
    if not rows:
        site.page('index.html', SECTION, [], f'<h1>{SECTION}</h1><p>No hooks were found in the checkout.</p>')
        return 'no hooks', failed
    # a declaring macro neither read nor a wrapper of a read one; the dispatches (DEFINE-...) declare a table's
    # functions, read from the table
    left = sorted((n, w) for n, w in declarers(root).items()
                  if n not in READ and n not in wrappers and not n.startswith('define-'))
    tot = collections.Counter()
    for d in data.values():
        tot.update({k: d[k] for k in [s for s, _ in STATUS] + ['prototypes', 'typed']})
    n = sum(tot[k] for k, _ in STATUS)
    body = (f'<h1>{SECTION}</h1><p>The functions xspe\'s HLE takes over, by system: each declared once by a form of '
            'its platform (most in the grammar of <code>src/core/hook.lisp</code>: a prototype, how the site is found, '
            '<code>:via</code>, and taken over, <code>:install</code>; a syscall-like hook\'s <code>:selector</code>), '
            'read here from those forms, with the status its form says. <b>implemented</b>: a body; <b>stub</b>: a '
            'body that answers one constant, a stub form, an export the dispatch answers; <b>todo</b>: known, no body '
            '(a -TODO form); <b>no HLE</b>: declared or in the system\'s table, answered by nothing. The bar: '
            '<code>#</code> implemented, <code>+</code> stub, <code>~</code> todo, <code>.</code> no HLE. '
            f'{n} hooks, {tot["body"]} implemented ({pct(tot["body"], n):.1f}%); {tot["prototypes"]} have a prototype, '
            f'{tot["typed"]} with each type by its name. The counts are also in '
            '<a href="hooks.json">hooks.json</a>; how far each machine is otherwise: the '
            '<a href="../xspe-progress/">progress map</a>.</p>'
            '<table class="fields"><tr><th>System</th><th>Hooks</th>' + ''.join(f'<th>{t}</th>' for _, t in STATUS) +
            '<th>%</th><th></th><th>Declared by</th></tr>' + ''.join(rows) + '</table>')
    if left:
        body += ('<h2>Not read</h2><p>Machine and OS macros that declare a hook (they reach '
                 '<code>HOOK-DECLARE</code>) and whose forms this does not read yet, unless a wrapper\'s expansion '
                 'reached them:</p><ul>' + ''.join(
                     f'<li><code>{esc(m)}</code> <a class="src" href="{P.src(rel, line)}">{esc(rel)}:{line}</a></li>'
                     for m, (rel, line) in left) + '</ul>')
    site.page('index.html', SECTION, [], body)
    with open(os.path.join(site.out, 'hooks.json'), 'w', encoding='utf-8') as fh:
        json.dump({'commit': site.commit, 'systems': data}, fh, indent=1, sort_keys=True)
        fh.write('\n')
    return (f'{n} hooks, {len(data)} systems, {tot["body"]} implemented ({pct(tot["body"], n):.1f}%), '
            f'{tot["stub"]} stubs, {tot["todo"]} todo; {tot["prototypes"]} prototypes, {tot["typed"]} with the '
            'types\' names'), failed


def main(argv):
    if not argv or len(argv) > 2:
        print(__doc__.split('\n\n')[1], file=sys.stderr)
        return 2
    xspe = argv[0]
    out = argv[1] if len(argv) > 1 else os.path.join(HERE, '..', '_site', 'manual', 'xspe-hooks')
    if not any(os.path.isdir(os.path.join(xspe, 'src', d)) for d in ('sys', 'os')):
        print(f'gen-xspe-hooks: no src/sys or src/os in {xspe}', file=sys.stderr)
        return 1
    try:
        commit = subprocess.run(['git', '-C', xspe, 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = ''
    css = os.path.join(out, '..', 'manual.css')
    if not os.path.exists(css):
        os.makedirs(os.path.dirname(css), exist_ok=True)
        shutil.copy(os.path.join(HERE, 'manual', 'manual.css'), css)
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    summary, failed = build(Site(out, commit), xspe)
    print(f'gen-xspe-hooks: {summary}')
    return 3 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
