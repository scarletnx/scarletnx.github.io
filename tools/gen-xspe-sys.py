#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xspe's system interfaces, as manual pages beside its ISA models (tools/gen-xspe.py loads this and calls build).

    build(site, xspe) -> (rows, failed)

SITE is gen-xspe's Site, XSPE a checkout of xspe. Parts use the machine and OS packages when its sources are there, under
OUT/sys/ (OUT/sys/index.html lists them); ROWS are (href under OUT, title, entries, what) for the models' index, and
FAILED the parts that could not be read: each is a page that says so, the others are still made.

  Horizon IPC (sys/horizon/ipc/): the interface table tools/swipcgen writes, src/os/horizon/ipc/gen/ifaces.lisp
    (DEFIPC-INTERFACE: each command's id, the counts and raw sizes the request sends, each argument's place), a page
    for each .swipc file of src/os/horizon/service/ (its comments and decorators, read by gen-manual.py's
    parse_swipc: the files are ScarletNX's, unchanged) and one for each namespace of the interfaces that come from
    ScarletNX's own files; each command's body is the DEFSERVICE clause of src/os/horizon/service/*.lisp, else the
    answer dispatch.lisp gives (iface.lisp).
  3DS IPC (sys/ctr/ipc/): src/sys/ctr/service/*.swipc word by word, as gen-manual.py's ctr_wire lays them out (the
    same headers as gen/ifaces.lisp's :normal and :translate counts), the bodies (DEFCTR-SERVICE), and the commands
    written by hand (DEFCTR-COMMAND: the response's header from its counts).
  Horizon SVCs (sys/horizon/svc.html): src/os/horizon/gen/svc.lisp (DEFSVC-DECL, tools/svcgen's registers in both
    ABIs; xspe keeps no hos.svc, so gen-manual's parse_svcs has nothing to read) and the kernel's DEFSVC bodies.
  nn hooks (sys/horizon/nn/) and NVN (sys/nx/nvn/): src/os/horizon/nn/gen/hooks.lisp and src/sys/nx/nvn/hooks.lisp
    (DEFHOOK-DECL, DEFHOOK-STRUCT; xspe keeps tools/hookgen's output, not the .hook files, so parse_hookspec does
    not apply), by family, each C++ symbol demangled by gen-manual.py's demangler, with its DEFHOOK body and its
    prototype, NVN's types by name (types.html: DEFNVN-TYPE's). A family whose symbols are NVN's C functions (nvn...)
    is NVN's.
  NIDs: the PS3's PRX functions and lv2 syscalls (DEFHLE, DEFHLE-TODO, DEFLV2, DEFLV2-TODO under src/sys/ps3; a NID
    is SHA-1 of the name and src/sys/ps3/lv2/nid.lisp's suffix, as COMPUTE-NID; a DEFLV2 by name has its number in
    src/os/lv2's DEFSVC-DECL), the Vita's (src/sys/vita/gen/nid.lisp and nidmore.lisp's DEFVNID table,
    src/sys/vita/hle's DEFVHLE forms), the PS4's shared Orbis HLE (src/os/orbis/hle
    and src/sys/ps4/hle DEFHLE, their NIDs as src/os/orbis/nid.lisp computes them), the PS5's own (DEFHLE or legacy DEFPS5HLE), the
    PSP's (DEFPHLE) and the Xbox kernel's exports by ordinal (src/sys/xbox/kernel/gen/exports.lisp, DEFKERNEL,
    DEFKDATA). A function's status is what its definition says: a body; a body that is one value (it answers that);
    known with no body (the -TODO forms); in a table with no definition. A body that is one constant (a number, nil, t,
a +constant+) is a stub that answers it.

The wrappers that expand to those forms are read as their macros write them: the Orbis HLE's DEFPOSIX, DEFPTHREAD,
DEFPTHREAD-OK, DEFATTR-SET and DEFATTR-GET, the Vita's DEFVHLE-ANSWER and DEFVHLE-MP4-UNNAMED.
Pages are plain HTML with manual.css, no script, at most 64 KB (split into NAME-2.html ...).
"""
import collections
import hashlib
import html
import importlib.util
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = 'https://github.com/scarletnx/xspe'
PAGE_MAX = 60 * 1024
SECTION = 'System interfaces'
gx = gm = None  # gen-xspe.py (the Lisp reader, Site) and gen-manual.py (parse_swipc, ctr_wire, demangle)


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


index = _load('xspe_sources', 'progress/sources.py').index


def esc(x):
    return html.escape(str(x))


def kw(lst, start=0):
    """the :keyword value pairs of LST from START -> {':key': value}"""
    out, k = {}, start
    while k + 1 < len(lst):
        if isinstance(lst[k], gx.Sym) and str(lst[k]).startswith(':'):
            out[str(lst[k]).lower()] = lst[k + 1]
            k += 2
        else:
            k += 1
    return out


def text_of(x):
    return str(x) if isinstance(x, (gx.Str,)) else gx.lisp_text(x)


def hexw(v, n=8):
    return f'0x{v:0{n}X}' if isinstance(v, int) else esc(text_of(v))


class Src:
    """a source file of xspe: its text, top-level forms, and the line of a place in it"""
    cache = {}

    def __init__(self, root, rel):
        self.rel = rel
        self.text = open(os.path.join(root, rel), encoding='utf-8').read()
        self.forms = gx.read_forms(self.text)

    @classmethod
    def get(cls, root, rel):
        key = (root, rel)
        if key not in cls.cache:
            cls.cache[key] = Src(root, rel)
        return cls.cache[key]

    def line(self, pos):
        return self.text.count('\n', 0, pos) + 1

    def line_of(self, start, end, needle):
        """the line of NEEDLE's first place in START..END, else of START"""
        k = self.text.find(needle, start, end)
        return self.line(start if k < 0 else k)


def lisp_files(root, *dirs):
    sources = index(root)
    return sorted({rel for d in dirs for rel in sources.files(d)})


SKIP = {'defmacro', 'quasiquote', 'quote', 'function', 'defun'}


def walk(form, heads):
    """the forms under FORM whose head is in HEADS, not inside a macro's or function's definition or a quote"""
    if not isinstance(form, list):
        return
    h = gx.head(form)
    if h in heads:
        yield form
        return
    if h in SKIP:
        return
    for x in form:
        yield from walk(x, heads)


def defs(root, files, heads):
    """[(form, Src, start, end)] of every form with a head in HEADS in FILES"""
    out = []
    for rel in files:
        s = Src.get(root, rel)
        for f, start, end in s.forms:
            for g in walk(f, heads):
                out.append((g, s, start, end))
    return out


def body_status(body):
    """what a body is: one constant (it answers that), or a body"""
    rest = [b for b in body if not (isinstance(b, list) and b and isinstance(b[0], gx.Sym)
                                    and str(b[0]).startswith(':'))]
    one = rest[0] if len(rest) == 1 else None
    if isinstance(one, int) or (isinstance(one, gx.Sym) and (str(one).lower() in ('nil', 't')
                                                           or re.fullmatch(r'\+[^+]+\+', str(one)))):
        return 'stub', f'answers {esc(text_of(one))}'  # a number, nil, t or a +constant+
    if not rest:
        return 'stub', 'answers nil'
    return 'body', 'implemented'


class Part:
    def __init__(self, site, xspe, key, title):
        self.site, self.xspe, self.key, self.title = site, xspe, key, title
        self.root = os.path.join(xspe, 'src')

    def src(self, rel, line):
        return f'{REPO}/blob/{self.site.commit or "main"}/src/{rel}#L{line}'

    def link(self, rel, line, text=None):
        return f'<a class="src" href="{self.src(rel, line)}">{esc(text or rel.rsplit("/", 1)[-1] + ":" + str(line))}</a>'

    def crumbs(self, extra=()):
        return [('sys/', SECTION), (f'sys/{self.key}/', self.title)] + list(extra)

    def write(self, name, title, head, blocks, wrap=('', ''), crumbs=None):
        """NAME.html (NAME-2.html ...): HEAD then BLOCKS, each page under PAGE_MAX; WRAP each page's blocks
        (a table's start and end) -> each block's page"""
        crumbs = self.crumbs() if crumbs is None else crumbs
        pages, cur, size = [], [], len(head.encode())
        for b in blocks:
            n = len(b.encode()) + 1
            if cur and size + n > PAGE_MAX:
                pages.append(cur)
                cur, size = [], len(head.encode()) // 4
            cur.append(b)
            size += n
        pages.append(cur)
        for k, chunk in enumerate(pages):
            rel = f'{name}.html' if k == 0 else f'{name}-{k + 1}.html'
            base = name.rsplit('/', 1)[-1]
            nav = '' if len(pages) == 1 else '<p class="nav">Page ' + ' '.join(
                f'<b>{j + 1}</b>' if j == k else f'<a href="{base}{"" if j == 0 else f"-{j + 1}"}.html">{j + 1}</a>'
                for j in range(len(pages))) + '</p>'
            body = (head if k == 0 else f'<h1>{esc(title)} ({k + 1})</h1>') + nav + (
                wrap[0] + '\n'.join(chunk) + wrap[1] if chunk else '') + nav
            self.site.page(f'sys/{self.key}/{rel}', title, crumbs, body)
        base = name.rsplit('/', 1)[-1]
        return [f'{base}.html' if k == 0 else f'{base}-{k + 1}.html' for k, c in enumerate(pages) for _ in c]


def table(head, rows):
    return ('<table class="fields"><tr>' + ''.join(f'<th>{h}</th>' for h in head) + '</tr>',
            [f'<tr>{"".join(f"<td>{c}</td>" for c in r)}</tr>' for r in rows], '</table>')


def page_name(text):
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', text).strip('_') or 'x'


# ---- prototypes and the types they name -------------------------------------------------------------------
#
# A declaration's :ret and :args give each value's ABI class (src/core/hook.lisp: :u32, :addr ...). A platform may
# also name the types: :X-ret SYMBOL and :X-args (SYMBOL ...), and a table that says what each symbol is, a form
# (DEF<Y>-TYPE SYMBOL :hook CLASS :kind KIND :c "SPELLING" [:pointers N] [:values (("NAME" VALUE) ...)]). NVN's and
# win32's are such; X, Y and the symbols are read from the sources, so the next platform's need nothing here.

Type = collections.namedtuple('Type', 'sym c kind hook values table')
Table = collections.namedtuple('Table', 'rel note types')  # NOTE: the UNVERIFIED paragraph of its file's head, or ''
# a prototype: RET and each of ARGS ((type, name) ...) a Type or an ABI class's text; NAMED when every one is a Type;
# MISSING what its declaration names and no table has
Proto = collections.namedtuple('Proto', 'ret args variadic named missing')


def unverified(text):
    """the paragraph of a file's head comment that starts with UNVERIFIED, or ''"""
    head = re.match(r'(?:;[^\n]*\n)*', text)[0]
    for para in re.split(r'(?m)^;+[ \t]*\n', head):
        para = ' '.join(re.sub(r'(?m)^;+[ \t]*', '', para).split())
        if para.startswith('UNVERIFIED'):
            return para
    return ''


def types_of(root, *owners):
    """{symbol: Type} of the type tables among OWNERS' files, found by the shape of their forms"""
    src, out = index(root), {}
    heads = [h for h in src.heads if re.fullmatch(r'def[\w-]+-type', h)]
    for rel in sorted({r for o in owners for r in src.files(o, *heads)}):
        s = Src.get(root, rel)
        table = Table(rel, unverified(s.text), [])
        for f, _, _ in s.forms:
            if gx.head(f) not in heads or len(f) < 3 or not isinstance(f[1], gx.Sym):
                continue
            k = kw(f, 2)
            if not isinstance(k.get(':c'), gx.Str):
                continue
            c, n = str(k[':c']), k.get(':pointers') or 0
            values = [(str(v[0]), v[1]) for v in k.get(':values') or []]
            hook = k.get(':hook')
            # :c is the whole spelling (NVN's) or the words before the stars that :pointers counts (win32's)
            t = out[str(f[1]).lower()] = Type(
                str(f[1]).lower(), c + '*' * max(0, n - c.count('*')), str(k.get(':kind', '')).lstrip(':'),
                '' if str(hook).lower() in ('none', 'nil') else str(hook).lstrip(':'), values, table)
            table.types.append(t)
    return out


def abi_class(t):
    """an ABI class or a type a declaration spells itself, as text: :u32, u32, "Result", (out u64)"""
    return ' '.join(abi_class(x) for x in t) if isinstance(t, list) else str(t).lstrip(':')


def proto_of(plist, types=None):
    """the Proto that a declaration's PLIST ({':key': value}) gives with TYPES (types_of's), or None without one"""
    if plist.get(':ret') is None:
        return None
    types = types or {}
    args = plist[':args'] if isinstance(plist.get(':args'), list) else []
    ret, classes = abi_class(plist[':ret']), [abi_class(a[1]) for a in args]
    names = [str(a[0]).replace('-', '_') for a in args]
    variadic = plist.get(':variadic') not in (None, 0, gx.Sym('nil'))
    x = next((m[1] for m in (re.fullmatch(r':(.+)-args', k) for k in plist) if m and f':{m[1]}-ret' in plist), None)
    if x is None:
        return Proto(ret, list(zip(classes, names)), variadic, False, ())
    syms = plist[f':{x}-args'] if isinstance(plist[f':{x}-args'], list) else []
    if len(syms) != len(args):
        return Proto(ret, list(zip(classes, names)), variadic, False,
                     (f':{x}-args of {len(syms)} types for {len(args)} arguments',))
    syms = [plist[f':{x}-ret']] + syms
    got = [types.get(str(y).lower()) for y in syms]
    return Proto(got[0] or ret, list(zip([g or c for g, c in zip(got[1:], classes)], names)), variadic, all(got),
                 tuple(str(y).lower() for y, g in zip(syms, got) if not g))


def proto_html(p, links=None):
    """P as C writes it, the function's name left out: RESULT (TYPE NAME, ...); LINKS {symbol: href} its types'"""
    def one(t):
        if not isinstance(t, Type):
            return esc(t)
        href = (links or {}).get(t.sym)
        return f'<a href="{esc(href)}">{esc(t.c)}</a>' if href and t.hook != 'void' else esc(t.c)
    args = [f'{one(t)} {esc(n)}' for t, n in p.args] + (['...'] if p.variadic else [])
    return f'<code>{one(p.ret)} ({", ".join(args)})</code>'


def tables_of(protos):
    """the type tables that PROTOS' types are of"""
    got = {t.table.rel: t.table for p in protos if p for t in [p.ret] + [a[0] for a in p.args] if isinstance(t, Type)}
    return [got[rel] for rel in sorted(got)]


def types_page(protos):
    """(head, rows, (start, end), symbols) of the page of the types of PROTOS' tables: a row for each, its id the
    symbol, the enums with values first; None when PROTOS name none"""
    missing = collections.Counter(m for p in protos if p for m in p.missing)
    tables = tables_of(protos)
    if not tables and not missing:
        return None
    types = sorted((t for table in tables for t in table.types),
                   key=lambda t: (not t.values, t.c.lower().replace('const ', ''), t.sym))
    nv = sum(1 for t in types if t.values)
    rows = []
    for t in types:
        vals = '<ul class="cols">' + ''.join(
            f'<li><code>{esc(n)}</code> {f"0x{v:X}" if isinstance(v, int) and v >= 0 else esc(text_of(v))}</li>'
            for n, v in t.values) + '</ul>' if t.values else ''
        rows.append(f'<tr id="{esc(t.sym)}"><td><code>{esc(t.c)}</code></td><td>{esc(t.kind)}</td>'
                    f'<td>{esc(t.hook) or "not known"}</td>{f"<td>{vals}</td>" if nv else ""}</tr>')
    head = (f'<p>{len(types)} types' + (f', {nv} of them enums with their values' if nv else '') +
            ''.join(f', from <code>src/{esc(t.rel)}</code>' for t in tables) +
            '. Passed as: the ABI class of <code>src/core/hook.lisp</code> (<code>addr</code> a guest address).</p>' +
            ''.join(f'<p><b>{esc(t.note)}</b></p>' for t in tables if t.note))
    if missing:
        head += ('<p>Named by a prototype and in no table, so shown by their ABI class: ' + ', '.join(
            f'<code>{esc(m)}</code> ({n})' for m, n in sorted(missing.items())) + '.</p>')
    return head, rows, ('<table class="fields"><tr><th>Type</th><th>Kind</th><th>Passed as</th>' +
                        ('<th>Values</th></tr>' if nv else '</tr>'), '</table>'), [t.sym for t in types]


def unverified_note(protos, href):
    """the line of a page whose PROTOS name types of a table that says it is unverified"""
    return (f'<p><b>Unverified</b>: the types\' names and values (<a href="{href}">what was checked</a>).</p>'
            if any(t.note for t in tables_of(protos)) else '')


# ---- Horizon IPC ------------------------------------------------------------------------------------------




def command_pages(p, files):
    """Modern IPC definitions carry the interface, ID, signature and body together."""
    modules = {}
    for f, src, start, _ in defs(p.root, files, {'defipc-command'}):
        interface, cid, name = f[1:4]
        i = 4
        while i + 1 < len(f) and isinstance(f[i], gx.Sym) and str(f[i]).startswith(':'):
            i += 2
        status = body_status(f[i:]) if i < len(f) else (
            ('stub', 'stub') if ':stub' in kw(f[:i], 4) else ('none', 'no body'))
        cells = [esc(cid), esc(name), p.link(src.rel, src.line(start))]
        modules.setdefault(str(interface), []).append((cid, cells, status))
    if modules:
        n = nid_pages(p, modules, '<p>IPC commands by interface (DEFIPC-COMMAND).</p>', ['ID', 'Command', 'Source'])
        return n, f'{len(modules)} IPC interfaces'


def horizon_ipc(p):
    root = p.root
    commands = index(root).files('horizon', 'defipc-command')
    if commands:
        return command_pages(p, commands)
    H_IPC = index(root).find('horizon', 'defipc-interface')
    if not H_IPC:
        return None
    ifaces = []
    for f, start, end in Src.get(root, H_IPC).forms:
        if gx.head(f) == 'defipc-interface':
            ifaces.append((str(f[1]), kw(f, 2), Src.get(root, H_IPC).line(start)))
    # the schemas: comments and decorators, and which file each interface is from
    sdir = os.path.normpath(os.path.join(os.path.dirname(H_IPC), '../../service'))
    schema_of, cmd_info = {}, {}
    for n in sorted(os.listdir(os.path.join(root, sdir))) if os.path.isdir(os.path.join(root, sdir)) else []:
        if n.endswith('.swipc'):
            _, fs = gm.parse_swipc(os.path.join(root, sdir, n))
            for i in fs:
                schema_of[i['name']] = (n, i)
                for c in i['cmds']:
                    cmd_info[(i['name'], c['id'])] = c
    bodies, aliases, fallbacks = {}, {}, {}
    files = lisp_files(root, 'horizon')
    for f, s, start, end in defs(root, files, {'defservice', 'defipc-alias', 'defipc-fallback'}):
        h = gx.head(f)
        if h == 'defservice':
            for cl in f[3:]:
                if isinstance(cl, list) and cl and isinstance(cl[0], gx.Sym):
                    bodies[(str(f[2]), str(cl[0]).lower())] = (s.rel, s.line_of(start, end, f'({cl[0]}'))
        elif h == 'defipc-alias':
            aliases.setdefault(str(f[2]), []).append(str(f[1]))
        elif h == 'defipc-fallback':
            fallbacks[str(f[1])] = (s.rel, s.line(start))

    def group(name):
        if name in schema_of:
            return schema_of[name][0][:-6]
        parts = name.split('::')
        return parts[1] if len(parts) > 2 else parts[0]

    where = {name: group(name) for name, _, _ in ifaces}

    def iface_link(name, here):
        g = where.get(name)
        if not g:
            return f'<code>{esc(name)}</code>'
        return f'<a href="{"" if g == here else g + ".html"}#{gx.anchor(name)}"><code>{esc(name)}</code></a>'

    groups = {}
    for name, k, line in ifaces:
        groups.setdefault(where[name], []).append((name, k, line))
    total, rows = 0, []
    for g, items in sorted(groups.items()):
        blocks, ncmd, nbody = [], 0, 0
        for name, k, line in items:
            services = [str(x[0]) for x in k.get(':services', []) if isinstance(x, list)] + aliases.get(name, [])
            sch = schema_of.get(name)
            parts = [f'<h2 id="{gx.anchor(name)}"><code>{esc(name)}</code> '
                     f'{p.link(H_IPC, line, "gen/ifaces.lisp:" + str(line))}</h2>']
            say = ('Services ' + ', '.join(f'<code>{esc(x)}</code>' for x in services) if services
                   else 'A session another command opens (no service name)')
            if sch:
                say += f'; declared in {p.link(sdir + "/" + sch[0], sch[1]["line"], sch[0] + ":" + str(sch[1]["line"]))}'
            else:
                say += '; declared in ScarletNX\'s own .swipc files (gen/ifaces.lisp names them)'
            fb = k.get(':fallback')
            if fb:
                fl = fallbacks.get(str(fb))
                say += (f'. Other commands: the fallback <code>{esc(fb)}</code>'
                        + (f' ({p.link(*fl)})' if fl else ''))
            parts.append(f'<p>{say}.</p>')
            if sch and sch[1]['comment']:
                parts.append(f'<p>{esc(sch[1]["comment"])}</p>')
            blocks.append('\n'.join(parts))
            for c in k.get(':commands', []):
                cid, lname, cname = c[0], str(c[1]).lower(), str(c[2])
                ck = kw(c, 3)
                ncmd += 1
                info = cmd_info.get((name, cid))
                b = bodies.get((name, lname))
                if b:
                    nbody += 1
                    status = f'Body: {p.link(*b)}.'
                elif ck.get(':stub') == 1:
                    status = 'No body: a <code>@stub</code>, answered with success and zeros (dispatch.lisp).'
                else:
                    status = ('No body: answered with success and zeros, counted and said once '
                              '(dispatch.lisp, <code>*IPC-TODO*</code>).')
                counts = [f'{x} {ck[":" + x]}' for x in ('pid', 'na', 'nb', 'nx', 'ncopy', 'in-objs') if ck.get(':' + x)]
                sizes = (f'raw data in {ck.get(":in-size", 0)} bytes (TIPC {ck.get(":tipc-in-size", 0)}), '
                         f'out {ck.get(":out-size", 0)} bytes')
                cp = [f'<h3 id="{gx.anchor(name + "-" + cname)}">[{cid}] {esc(cname)}</h3>',
                      f'<p class="bits">{"; ".join(counts + [sizes])}</p>', f'<p>{status}</p>']
                if info and info['comment']:
                    cp.append(f'<p>{esc(info["comment"])}</p>')
                if info and info['decorators']:
                    cp.append(f'<p>Marked {esc(", ".join(info["decorators"]))}.</p>')
                args = []
                for a in ck.get(':args', []):
                    ak = kw(a, 4)
                    kind = str(a[3]).lstrip(':')
                    place = []
                    if ':offset' in ak:
                        place.append(f'offset {ak[":offset"]}' + (f' (TIPC {ak[":tipc-offset"]})' if ':tipc-offset' in ak else ''))
                    if ':size' in ak and kind != 'buffer':
                        place.append(f'{ak[":size"]} bytes' + (', signed' if ak.get(':signed') == 1 else ''))
                    if kind == 'handle':
                        place.append(('move' if ak.get(':move') == 1 else 'copy') + f' {ak.get(":index", 0)}')
                    if kind == 'object':
                        place.append(f'object {ak.get(":index", 0)}')
                    if kind == 'buffer':
                        place.append(f'{str(ak.get(":list", "")).lstrip(":").upper()} buffer {ak.get(":index", 0)}, '
                                     f'attribute 0x{ak.get(":attr", 0):X}'
                                     + (f', fixed size 0x{ak[":fixed-size"]:X}' if ak.get(':fixed-size') else '')
                                     + (f', element {ak[":element"]}' if ':element' in ak else ''))
                    place += [x for x in ('auto-in', 'auto-out') if ak.get(':' + x) not in (None, 0)]
                    typ = ak.get(':type') or ak.get(':interface')
                    typ = (iface_link(str(typ), g) if ':interface' in ak else f'<code>{esc(typ)}</code>') if typ else ''
                    args.append([f'<code>{esc(a[1])}</code>', str(a[2]).lstrip(':'), kind, typ, esc('; '.join(place))])
                if args:
                    h, r, t = table(['Argument', 'Way', 'Kind', 'Type', 'Place'], args)
                    cp.append(h + ''.join(r) + t)
                blocks.append('\n'.join(cp))
        total += ncmd
        head = (f'<h1>Horizon IPC: {esc(g)}</h1><p>{len(items)} interfaces, {ncmd} commands, {nbody} with a body. '
                'A command\'s counts are what the request must send (pid, A, B and X buffers, copied handles, '
                'objects in), its raw sizes those of the data it sends and gets back, as tools/swipcgen lays out '
                'gen/ifaces.lisp.</p><ul class="cols">' + ''.join(
                    f'<li><a href="#{gx.anchor(n)}">{esc(n)}</a></li>' for n, _, _ in items) + '</ul>')
        p.write(g, f'Horizon IPC: {g}', head, blocks)
        rows.append([f'<a href="{esc(g)}.html">{esc(g)}</a>', len(items), ncmd, nbody,
                     esc(schema_of[items[0][0]][0]) if items[0][0] in schema_of else 'ScarletNX\'s own'])
    h, r, t = table(['Page', 'Interfaces', 'Commands', 'With a body', 'Schema'], rows)
    p.write('index', 'Horizon IPC',
            f'<h1>Horizon IPC</h1><p>The Switch\'s services: {len(ifaces)} interfaces of {H_IPC} '
            f'(made by tools/swipcgen from ScarletNX\'s .swipc files and xspe\'s copies of them, src/os/horizon/'
            f'service/), {total} commands. A command with no body is answered by '
            f'src/os/horizon/ipc/dispatch.lisp.</p>' + h + ''.join(r) + t, [])
    return total, f'{len(ifaces)} interfaces of the Switch\'s services'


# ---- 3DS IPC ----------------------------------------------------------------------------------------------

def ctr_ipc(p):
    root, sdir = p.root, 'sys/ctr/service'
    if not os.path.isdir(os.path.join(root, sdir)):
        return None
    types, schema = {}, {}
    for n in sorted(os.listdir(os.path.join(root, sdir))):
        if n.endswith('.swipc'):
            t, fs = gm.parse_swipc(os.path.join(root, sdir, n))
            types.update(t)
            for i in fs:
                i['schema'] = n
                schema[i['name']] = i
    lisp = lisp_files(root, 'ctr')
    gen_names, own, bodies, proto, hand = {}, {}, {}, {}, {}
    for f, s, start, end in defs(root, lisp, {'defctr-interface', 'defctr-service', 'defctr-command',
                                              'defctr-raw-command', 'ctr-alias'}):
        h = gx.head(f)
        if h == 'defctr-interface':
            k = kw(f, 2)
            for c in k.get(':commands', []):
                gen_names[(str(f[1]), c[0])] = str(c[1]).lower()
            if '/gen/' not in s.rel:
                own[str(f[1])] = ([str(x) for x in k.get(':services', [])], s.rel, s.line(start))
            else:
                own.setdefault(str(f[1]) + '\0gen', ([str(x) for x in k.get(':services', [])], s.rel, s.line(start)))
        elif h == 'defctr-service':
            bodies[(str(f[1]), str(f[2]).lower())] = (s.rel, s.line(start))
        elif h == 'defctr-raw-command' or (h == 'defctr-command' and len(f) >= 4 and isinstance(f[3], list)):
            hand.setdefault(str(f[1]), []).append((f[2], f[3], s.rel, s.line(start)))
        elif h == 'defctr-command' and len(f) >= 4:
            # (defctr-command "interface" ID "Name" :args (...) :outs (...) :out-handles (...) body...)
            opts, i = {}, 4
            while i + 1 < len(f) and isinstance(f[i], str) and f[i].startswith(':'):
                opts[f[i]] = f[i + 1]
                i += 2
            has_body = i < len(f)
            proto.setdefault(str(f[1]), []).append((f[2], str(f[3]), opts, has_body, s.rel, s.line(start)))
        elif h == 'ctr-alias':
            own.setdefault(str(f[2]) + '\0alias', ([], s.rel, s.line(start)))[0].append(str(f[1]))
    names = list(schema) + [n for n in own if '\0' not in n and n not in schema] + \
        [n for n in proto if n not in schema and n not in own] + \
        [n for n in hand if n not in schema and n not in own and n not in proto]

    def ports(n):
        ps = schema[n]['ports'] if n in schema else own.get(n, ([], 0, 0))[0]
        return ps + [a for a in own.get(n + '\0alias', ([],))[0] if a not in ps]

    def key(n):
        ps = ports(n)
        return page_name(ps[0] if ps else n.split('::')[-1])

    def words(ws):
        h, r, t = table(['Word', 'Contents'], [['' if k is None else k, w] for k, w in ws])
        return h + ''.join(r) + t

    def fmt_params(items):
        parts = []
        for it in (items if isinstance(items, list) else []):
            if isinstance(it, list) and it:
                parts.append(' '.join(str(x) for x in it))
            else:
                parts.append(str(it))
        return ', '.join(f'<code>{esc(x)}</code>' for x in parts)

    total, rows = 0, []
    names = [n for n in names if n in schema or n in proto or n in hand or ports(n)]  # not ipc.lisp's stand-in (no service, no command)
    for n in names:
        i = schema.get(n)
        blocks, nbody = [], 0
        seen_cids = set()
        for c in (i['cmds'] if i else []):
            seen_cids.add(c['id'])
            rq, rs, req, resp, _ = gm.ctr_wire(c, types)
            lname = gen_names.get((n, c['id']))
            b = bodies.get((n, lname)) if lname else None
            nbody += bool(b)
            src = p.link(f'{sdir}/{i["schema"]}', c['line'], f'{i["schema"]}:{c["line"]}')
            blk = [f'<h2 id="{esc(c["name"])}">{esc(c["name"])} {src}</h2>',
                   f'<p class="bits">command 0x{c["id"]:x}: request 0x{rq:08x}, response 0x{rs:08x}</p>',
                   f'<p>Body: {p.link(*b)}.</p>' if b else
                   '<p>No body: answered with success and the result alone, said once (ipc.lisp, '
                   '<code>IPC-UNKNOWN</code>).</p>']
            if c['comment']:
                blk.append(f'<p>{esc(c["comment"])}</p>')
            if c['decorators']:
                blk.append(f'<p>Marked {esc(", ".join(c["decorators"]))}.</p>')
            blk.append('<h3>Request</h3>' + words(req) + '<h3>Response</h3>' + words(resp))
            blocks.append('\n'.join(blk))
        for cid, cname, opts, has_body, rel, line in sorted(
                proto.get(n, []), key=lambda x: x[0] if isinstance(x[0], int) else 0):
            if cid in seen_cids:
                continue
            nbody += bool(has_body)
            cid_s = f'0x{cid:x}' if isinstance(cid, int) else str(cid)
            parts = [f'<h2 id="{esc(cname)}">{esc(cname)} {p.link(rel, line)}</h2>',
                     f'<p class="bits">command {esc(cid_s)} (DEFCTR-COMMAND)</p>']
            if not has_body:
                parts.append('<p>No body: answered by <code>IPC-TODO</code>.</p>')
            for label, kwk in (('Arguments', ':args'), ('Outputs', ':outs'), ('Output handles', ':out-handles')):
                if opts.get(kwk):
                    parts.append(f'<p>{label}: {fmt_params(opts[kwk])}.</p>')
            blocks.append('\n'.join(parts))
        for cid, counts, rel, line in sorted(hand.get(n, []), key=lambda x: x[0] if isinstance(x[0], int) else 0):
            nbody += 1
            if (isinstance(cid, int) and isinstance(counts, list) and len(counts) >= 2
                    and isinstance(counts[0], int) and isinstance(counts[1], int)):
                normal, translate = counts[0], counts[1]
                hdr = cid << 16 | normal << 6 | translate
                blocks.append(f'<h2 id="cmd-{cid:x}">Command 0x{cid:x} {p.link(rel, line)}</h2>'
                              f'<p class="bits">response 0x{hdr:08x}: {normal} normal words (the result included), '
                              f'{translate} translated</p><p>Written by hand (DEFCTR-RAW-COMMAND): the body reads the request '
                              f'with <code>(in WORD)</code> and writes the reply with <code>(out WORD VALUE)</code>; no '
                              f'schema lays out its words.</p>')
            else:
                cid_s = f'0x{cid:x}' if isinstance(cid, int) else str(cid)
                blocks.append(f'<h2 id="cmd-{esc(cid_s)}">Command {esc(cid_s)} {p.link(rel, line)}</h2>'
                              f'<p>Written by hand (DEFCTR-RAW-COMMAND).</p>')
        ncmd = len(blocks)
        total += ncmd
        ps = ports(n)
        where = (p.link(f'{sdir}/{i["schema"]}', i['line'], i['schema']) if i else
                 p.link(own[n][1], own[n][2]) if n in own else 'its commands\' files')
        head = (f'<h1>3DS IPC: {esc(", ".join(ps) or n)}</h1><p>The interface <code>{esc(n)}</code> ({where})'
                + (', the service' + ('s ' if len(ps) > 1 else ' ') + ', '.join(f'<code>{esc(x)}</code>' for x in ps)
                   if ps else ', a session a service opens') + f'. {ncmd} commands, {nbody} with a body.</p>'
                + (f'<p>{esc(i["comment"])}</p>' if i and i['comment'] else ''))
        p.write(key(n), f'3DS IPC: {", ".join(ps) or n}', head, blocks)
        rows.append([f'<a href="{key(n)}.html">{esc(", ".join(ps) or n)}</a>', f'<code>{esc(n)}</code>', ncmd, nbody])
    h, r, t = table(['Service', 'Interface', 'Commands', 'With a body'], rows)
    p.write('index', '3DS IPC',
            '<h1>3DS IPC</h1><p>The 3DS services\' commands: the schemas of src/sys/ctr/service/*.swipc (ScarletNX\'s '
            'CTR schemas), each laid out word by word as tools/swipcgen --ctr lays it out (src/sys/ctr/ipc/gen/'
            'ifaces.lisp), and the commands written by hand. A command is up to 64 words at the thread\'s TLS + 0x80: '
            'the header (the command in bits 31:16, the normal words in 11:6, the translated in 5:0), then the words; '
            'the reply goes over it, its first normal word the result.</p>' + h + ''.join(r) + t, [])
    return total, f'{len(names)} interfaces of the 3DS\'s services'


# ---- Horizon SVCs -----------------------------------------------------------------------------------------




def horizon_svc(p):
    root = p.root
    H_SVC = index(root).find('horizon', 'defsvc-decl')
    if not H_SVC:
        return None
    s = Src.get(root, H_SVC)
    decls = [(f, s.line(start)) for f, start, end in s.forms if gx.head(f) == 'defsvc-decl']
    bodies = {}
    for f, src, start, end in defs(root, lisp_files(root, 'horizon'), {'defsvc'}):
        bodies[str(f[1]).lower()] = (src.rel, src.line(start))

    def regs(x, r):
        return ', '.join(f'{r}{n}' for n in x) if isinstance(x, list) and x else '-'

    rows = []
    for f, line in decls:
        k = kw(f, 4)
        flags = [str(x).lstrip(':') for x in k.get(':flags', [])]
        b = bodies.get(str(f[2]).lower())
        status = (f'body {p.link(*b)}' if b else 'stub (hos.svc)' if 'stub' in flags else 'no body')
        args = '<br>'.join(
            f'<code>{esc(a[0])}</code> {esc(a[1])} {str(a[2]).lstrip(":")}: {regs(a[3], "X")} / {regs(a[4], "R")}'
            for a in (k.get(':args') or []))
        rows.append([f'0x{f[1]:02X}', f'{esc(f[3])} {p.link(H_SVC, line, "decl")}',
                     f'{esc(k.get(":ret", ""))}: {regs(k.get(":ret64"), "X")} / {regs(k.get(":ret32"), "R")}',
                     args, esc(' '.join(flags)), status])
    h, r, t = table(['SVC', 'Name', 'Returns (64 / 32-bit ABI)', 'Arguments: type, way, registers (64 / 32-bit)',
                     'Flags', 'Kernel'], rows)
    nb = sum(1 for f, _ in decls if str(f[2]).lower() in bodies)
    p.write('index', 'Horizon SVCs',
            f'<h1>Horizon SVCs</h1><p>{len(decls)} SVCs of {H_SVC} (tools/svcgen from ScarletNX\'s hos.svc, the '
            f'declarations Eden\'s), {nb} with a body in the kernel (DEFSVC, src/os/horizon/kernel). Registers are '
            'X<i>n</i> in the 64-bit ABI and R<i>n</i> in the 32-bit one; an <code>out</code> argument goes out in '
            'its registers after the result, an <code>out-address</code> one is an address the SVC writes through.'
            '</p>', r, (h, t))
    return len(decls), 'the SVC table, registers in both ABIs'


# ---- nn hooks and NVN -------------------------------------------------------------------------------------

def hooks_read(p):
    root = p.root
    files = [f for owner in ('horizon', 'nx', 'ounce')
             for f in index(root).files(owner, 'defhook-decl', 'defhook-struct', 'defhook')]
    if not files:
        return None
    decls, structs = [], {}
    for rel in files:
        s = Src.get(root, rel)
        for f, start, end in s.forms:
            if gx.head(f) == 'defhook-decl':
                decls.append((f, s.rel, s.line(start)))
            elif gx.head(f) == 'defhook-struct':
                structs.setdefault(str(f[2]).lower(), []).append((f, s.rel, s.line(start)))
    bodies = {}
    legacy = bool(decls)
    for f, s, start, end in defs(root, files, {'defhook'}):
        i = 3
        while i + 1 < len(f) and isinstance(f[i], gx.Sym) and str(f[i]).startswith(':'):
            i += 2
        if legacy or i < len(f):
            bodies[str(f[1]).lower()] = (s.rel, s.line(start))
        if not legacy and isinstance(f[2], gx.Str):
            decl = [f[0], f[2], gx.Sym(':handler'), f[1], gx.Sym(':key'), gx.Sym(':any')] + f[3:i]
            decls.append((decl, s.rel, s.line(start)))
    return decls, structs, bodies


def hooks_part(p, nvn):
    got = getattr(p, 'hooks', None)
    if got is None:
        return None
    decls, structs, bodies = got
    types = types_of(p.root, 'horizon', 'nx', 'ounce')
    fams = {}
    for f, rel, line in decls:
        package = index(p.root).packages[rel]
        is_nvn = 'nvn' in package if package else str(f[1]).startswith('nvn')
        if is_nvn != nvn:
            continue
        k = kw(f, 2)
        fams.setdefault(str(k.get(':family', '?')).lower(), []).append((f, k, rel, line, proto_of(k, types)))
    if not fams:
        return None
    protos = [i[4] for items in fams.values() for i in items]
    links, tail, made = {}, '', types_page(protos)
    if made:
        head, trs, wrap, syms = made
        title = f'{p.title}: types'
        links = dict(zip(syms, (f'{page}#{y}' for page, y in zip(
            p.write('types', title, f'<h1>{esc(title)}</h1>{head}', trs, wrap), syms))))
        tail = ' <a href="types.html">The types</a> they name.'
    rows, total = [], 0
    for fam, items in sorted(fams.items()):
        blocks, nb = [], 0
        for f, k, rel, line, pr in items:
            sym = str(f[1])
            dm = gm.demangle(sym)
            handler = str(k.get(':handler', '')).lower()
            b = bodies.get(handler)
            nb += bool(b)
            ver = ('all versions' if str(k.get(':key')).lower() == ':any' else
                   f'{str(k.get(":key")).lstrip(":")} 0x{k.get(":lo", 0):06X} to 0x{k.get(":hi", 0):06X}')
            lay = ''.join(
                f'<br>layout {esc(l[0])} {l[1]}: ' + ', '.join(
                    f'{esc(x[0])} {esc(str(x[1]).lstrip(":"))} +0x{x[2]:X}' for sf, *_ in structs.get(str(l[0]).lower(), [])
                    if sf[3] == l[1] for x in kw(sf, 4).get(':fields', []))
                for l in k.get(':layouts', []) if isinstance(l, list) and len(l) == 2)
            flags = [x for x in ('pure', 'pattern', 'a32') if k.get(':' + x) == 1] + (
                ['check'] if k.get(':check') not in (None, gx.Sym('nil')) and str(k.get(':check')).lower() != 'nil' else [])
            name = f'<code>{esc(dm)}</code><br><small><code>{esc(sym)}</code></small>' if dm else f'<code>{esc(sym)}</code>'
            blocks.append(f'<tr><td>{name} {p.link(rel, line, "decl")}</td>'
                          f'<td>{proto_html(pr, links) if pr else "not declared"}{lay}</td>'
                          f'<td><code>{esc(handler)}</code> ' + (p.link(*b, 'body') if b else 'no body') +
                          f'</td><td>{esc(ver)}{"; " + esc(" ".join(flags)) if flags else ""}</td></tr>')
        total += len(items)
        h = ('<table class="fields"><tr><th>Function</th><th>Result (arguments)</th><th>Handler</th>'
             '<th>Versions</th></tr>')
        p.write(page_name(fam), f'{p.title}: {fam}',
                f'<h1>{esc(p.title)}: {esc(fam)}</h1><p>{len(items)} hooks, {nb} with a body (DEFHOOK). '
                'Arguments are read as AAPCS64 passes them (src/os/horizon/nn/hook.lisp).</p>' +
                unverified_note([i[4] for i in items], 'types.html'), blocks, (h, '</table>'))
        rows.append([f'<a href="{page_name(fam)}.html">{esc(fam)}</a>', len(items), nb])
    h, r, t = table(['Family', 'Hooks', 'With a body'], rows)
    what = ('NVN\'s functions that xspe hooks: the families of nvn.hook' if nvn else
            'The nn SDK functions that xspe hooks')
    p.write('index', p.title, f'<h1>{esc(p.title)}</h1><p>{what}, from the hook declarations. '
            f'{total} hooks; a C++ symbol is shown demangled.{tail}</p>' + unverified_note(protos, 'types.html') +
            h + ''.join(r) + t, [])
    return total, ('NVN\'s hooked functions by family' if nvn else 'the nn SDK\'s hooked functions by family')


# ---- NIDs -------------------------------------------------------------------------------------------------

STATUS = {'body': 'implemented', 'stub': 'stub', 'todo': 'todo', 'none': 'no HLE'}


def nid_pages(p, modules, intro, cols, extra=None):
    """a page per module of [(sort key, [cells...], (status, its text))], cols the cells' heads; -> entries"""
    rows, total = [], 0
    for mod, items in sorted(modules.items(), key=lambda kv: kv[0].lower()):
        items.sort(key=lambda x: (isinstance(x[0], str), x[0]))
        counts = {}
        for _, _, (st, _) in items:
            counts[st] = counts.get(st, 0) + 1
        h, r, t = table(cols + ['Status'], [cells + [text] for _, cells, (_, text) in items])
        name = page_name(mod)
        p.write(name, f'{p.title}: {mod}', f'<h1>{esc(p.title)}: {esc(mod)}</h1><p>{len(items)} functions.</p>', r, (h, t))
        total += len(items)
        rows.append([f'<a href="{name}.html">{esc(mod)}</a>', len(items)] + [counts.get(s, 0) for s in STATUS])
    h, r, t = table(['Module', 'Functions'] + list(STATUS.values()), rows)
    p.write('index', p.title, f'<h1>{esc(p.title)}</h1>{intro}' + (extra or ''), r, (h, t))
    return total


def sha_le(name, salt, n):
    return int.from_bytes(hashlib.sha1(name.encode() + bytes(salt)).digest()[:n], 'little')


def salt_of(root, rel, var):
    for f, _, _ in Src.get(root, rel).forms:
        for g in walk(f, {'defparameter'}):
            if str(g[1]).lower() == var and isinstance(g[2], list) and gx.head(g[2]) == 'quote':
                return [int(x) for x in g[2][1]]
    raise ValueError(f'no {var} in {rel}')


def opts_body(body):
    opts = {}
    while body and isinstance(body[0], list) and body[0] and isinstance(body[0][0], gx.Sym) and str(body[0][0]).startswith(':'):
        opts[str(body[0][0]).lower()] = body[0][1] if len(body[0]) > 1 else None
        body = body[1:]
    return opts, body


def lv2_parts(root, f):
    """a DEFLV2's number, name, {':ret', ':args'} and body: its own, (deflv2 NUMBER "name" ((arg type) ...) [(:returns
    type)] body...), or those of the DEFSVC-DECL of the name, (deflv2 "name" body...), as src/sys/ps3/lv2/abi.lisp's
    LV2-PARTS"""
    if not isinstance(f[1], gx.Str):
        opts, body = opts_body(f[4:])
        return f[1], str(f[2]), {':ret': opts.get(':returns', 's32'), ':args': f[3]}, body
    for rel in index(root).files('lv2', 'defsvc-decl'):
        for d, _, _ in Src.get(root, rel).forms:
            if gx.head(d) == 'defsvc-decl' and str(d[3]) == str(f[1]):
                return d[1], str(f[1]), kw(d, 4), f[2:]
    raise ValueError(f'DEFLV2 {f[1]}: no DEFSVC-DECL of os.lv2 has the name')


def ps3_nids(p):
    root = p.root
    if not index(root).find('ps3', '*nid-suffix*'):
        return None
    suffix = salt_of(root, index(root).find('ps3', '*nid-suffix*'), '*nid-suffix*')
    mods, sys_rows = {}, {}
    for f, s, start, end in defs(root, lisp_files(root, 'ps3'), {'defhle', 'defhle-todo', 'deflv2', 'deflv2-todo'}):
        h = gx.head(f)
        if h == 'defhle':
            opts, body = opts_body(f[4:])
            nid = opts.get(':nid') if isinstance(opts.get(':nid'), int) else sha_le(str(f[2]), suffix, 4)
            st = body_status(body)
            mods.setdefault(str(f[1]), {})[str(f[2])] = (nid, [f'0x{nid:08X}', f'<code>{esc(f[2])}</code>',
                                                              p.link(s.rel, s.line_of(start, end, f'"{f[2]}"'))],
                                                         (st[0], st[1] if st[0] == 'stub' else 'implemented'))
        elif h == 'defhle-todo':
            for e in f[2:]:
                name, nid = (str(e[1]), e[0]) if isinstance(e, list) else (str(e), sha_le(str(e), suffix, 4))
                mods.setdefault(str(f[1]), {})[name] = (nid, [f'0x{nid:08X}', f'<code>{esc(name)}</code>',
                                                             p.link(s.rel, s.line_of(start, end, f'"{name}"'))],
                                                        ('todo', 'todo: known, no body (DEFHLE-TODO)'))
        elif h == 'deflv2':
            number, name, _, body = lv2_parts(root, f)
            st = body_status(body)
            sys_rows[number] = [str(number), f'<code>{esc(name)}</code>', p.link(s.rel, s.line(start)),
                              st[1] if st[0] == 'stub' else 'implemented']
        elif h == 'deflv2-todo':
            for e in f[1:]:
                sys_rows[e[0]] = [str(e[0]), f'<code>{esc(e[1])}</code>', p.link(s.rel, s.line(start)),
                                  'todo: known, no body (DEFLV2-TODO)']
    modules = {m: [(v[0], v[1], v[2]) for v in d.values()] for m, d in mods.items()}
    h, r, t = table(['Number', 'Syscall', 'Source', 'Status'], [sys_rows[k] for k in sorted(sys_rows)])
    p.write('lv2', 'PS3 lv2 syscalls', f'<h1>PS3 lv2 syscalls</h1><p>{len(sys_rows)} syscalls (DEFLV2, DEFLV2-TODO).</p>',
            r, (h, t))
    n = nid_pages(p, modules, '<p>The PS3\'s PRX functions xspe answers (DEFHLE) or knows (DEFHLE-TODO), by module. '
                  'A NID is the first four bytes, little-endian, of SHA-1 of the name and the 16-byte suffix of '
                  'src/sys/ps3/lv2/nid.lisp (COMPUTE-NID), unless the definition gives one (:nid). '
                  '"answers X": the body is that one value.</p>', ['NID', 'Name', 'Source'],
                  f'<p>And the <a href="lv2.html">lv2 syscalls</a> ({len(sys_rows)}).</p>')
    return n + len(sys_rows), f'PRX NIDs by module and {len(sys_rows)} lv2 syscalls'


def vita_nids(p):
    root = p.root
    if not index(root).find('vita', 'defvnid'):
        return None
    table_ = {}
    for rel in index(root).files('vita', 'defvnid', 'defvnid-more'):
        if not os.path.isfile(os.path.join(root, rel)):
            continue
        s = Src.get(root, rel)
        for f, start, end in s.forms:
            h = gx.head(f)
            if h == 'defvnid':
                table_[f[1]] = (str(f[2]), str(f[3]), f, s.rel, s.line(start))
            elif h == 'defvnid-more' and f[1] not in table_:  # a NID the generated table names wins
                table_[f[1]] = (str(f[2]), str(f[3]), None, s.rel, s.line(start))
    by_name = {v[0]: k for k, v in table_.items()}
    hle = {}
    for f, s, start, end in defs(root, lisp_files(root, 'vita'),
                                 {'defvhle', 'defvhle-nid', 'defvhle-todo', 'defvhle-answer', 'defvhle-mp4-unnamed'}):
        h = gx.head(f)
        if h == 'defvhle':
            hle[by_name.get(str(f[1]), str(f[1]))] = (body_status(f[3:]), s.rel, s.line(start))
        elif h == 'defvhle-nid':
            hle[f[1]] = (body_status(f[4:]), s.rel, s.line(start), str(f[2]))
        elif h == 'defvhle-todo':
            for n in f[1:]:
                hle[by_name.get(str(n), str(n))] = (('todo', 'todo: logs its first call, returns 0'), s.rel, s.line(start))
        elif h == 'defvhle-answer':  # (defvhle n () VALUE) for each name
            for n in f[2:]:
                hle[by_name.get(str(n), str(n))] = (('stub', f'answers {esc(text_of(f[1]))}'), s.rel,
                                                     s.line_of(start, end, f'"{n}"'))
        elif h == 'defvhle-mp4-unnamed':  # (defvhle-nid n "SceMp4_N" () #x80010086)
            for n in f[1:]:
                hle[n] = (('stub', 'answers #x80010086'), s.rel, s.line(start), f'SceMp4_{n:08X}')
    mods = {}

    def sig(f):
        if f is None:
            return 'u32 (up to eight u32 arguments: nidmore.lisp)'
        return (f'{esc(str(f[4]).lstrip(":"))} {esc(text_of(f[5]))} (' + ', '.join(
            f'{esc(a[0])} {esc(str(a[1]).lstrip(":"))} {esc(text_of(a[2]))}' for a in f[6]) +
            (', ...' if kw(f, 7).get(':variadic') == gx.Sym('t') else '') + ')')
    for nid, (name, fam, f, rel, line) in table_.items():
        st = hle.get(nid)
        status = (st[0][0], (st[0][1] if st[0][0] != 'body' else 'implemented') + ' ' + p.link(st[1], st[2], 'hle')) \
            if st else ('none', 'no HLE')
        mods.setdefault(fam, []).append((nid, [f'0x{nid:08X}', f'<code>{esc(name)}</code>', sig(f),
                                               p.link(rel, line, 'table')], status))
    for nid, st in hle.items():
        if isinstance(nid, int) and nid not in table_:
            mods.setdefault('(not in the table)', []).append(
                (nid, [f'0x{nid:08X}', f'<code>{esc(st[3] if len(st) > 3 else "?")}</code>', 'u32 (u32 arguments)', ''],
                 (st[0][0], (st[0][1] if st[0][0] != 'body' else 'implemented') + ' ' + p.link(st[1], st[2], 'hle'))))
        elif not isinstance(nid, int):
            mods.setdefault('(not in the table)', []).append((0, ['', f'<code>{esc(nid)}</code>', '', ''],
                                                              (st[0][0], 'name not in the table')))
    n = nid_pages(p, mods, '<p>The Vita\'s system functions by family: the NID table (src/sys/vita/gen/nid.lisp, '
                  'tools/vnidgen from ScarletNX\'s .hook specs, and nidmore.lisp\'s names from vita-headers) with each '
                  'function\'s result and arguments where AAPCS32 puts them, and the HLE of src/sys/vita/hle '
                  '(DEFVHLE and its forms). "no HLE": in the table, answered by no definition.</p>',
                  ['NID', 'Name', 'Result (arguments)', 'Table'])
    return n, 'NIDs by family, signatures in AAPCS32'


def orbis_nids(p, platforms=('orbis', 'ps4')):
    """Use the same macro expansion, prototype parsing and status as the hook pages."""
    if not index(p.root).find('orbis', '*nid-salt*'):
        return None
    reader = _load('gen_xspe_hooks', 'gen-xspe-hooks.py')
    reader.gx, reader.gm, reader.xs = gx, gm, sys.modules[__name__]
    hooks, _ = reader.orbis(p.root, gx.core_forms(p.xspe), platforms)
    mods = {}
    for h in reader.once(hooks):
        mods.setdefault(h.group, []).append((h.name, [h.key, h.name, p.link(h.rel, h.line)], (h.status, h.note)))
    if not mods:
        return None
    label = 'Shared Orbis and PS4 functions' if 'orbis' in platforms else 'PS5-specific functions'
    n = nid_pages(p, mods, f'<p>{label} by library.</p>', ['NID', 'Name', 'Source'])
    return n, label


def ps5_nids(p):
    root = p.root
    current = orbis_nids(p, ('ps5',))
    if current:
        return current
    rel = index(root).find('ps5', 'defps5hle')
    if not os.path.isfile(os.path.join(root, rel)):
        return None
    mods = {}
    for f, s, start, end in defs(root, [rel], {'defps5hle'}):
        mods.setdefault(str(f[3]), []).append((str(f[1]), [f'<code>{esc(f[2])}</code>', f'<code>{esc(f[1])}</code>',
                                                            p.link(s.rel, s.line(start))],
                                               ('todo', 'declared: says it is not implemented, returns ENOSYS')))
    n = nid_pages(p, mods, '<p>The PS5\'s own HLE functions (DEFPS5HLE, src/sys/ps5/hle/nid.lisp): declarations so '
                  'far, each NID checked against the one src/os/orbis/nid.lisp computes.</p>', ['NID', 'Name', 'Source'])
    return n, 'the PS5\'s own NIDs'


def psp_nids(p):
    root = p.root
    files = lisp_files(root, 'psp')
    if not files:
        return None
    mods = {}
    for f, s, start, end in defs(root, files, {'defphle'}):
        mod = s.rel.rsplit('/', 1)[-1][:-5]
        st = body_status(f[4:])
        mods.setdefault(mod, []).append((f[1], [f'0x{f[1]:08X}', f'<code>{esc(f[2])}</code>',
                                                esc(' '.join(str(a) for a in f[3])), p.link(s.rel, s.line(start))],
                                         (st[0], st[1])))
    if not mods:
        return None
    n = nid_pages(p, mods, '<p>The PSP\'s kernel and library functions xspe answers (DEFPHLE, src/sys/psp/hle), by '
                  'file; names are pspsdk\'s stubs\'. Arguments in a0-a3, then t0-t3; an import with no HLE says so at '
                  'its first call and returns 0.</p>', ['NID', 'Name', 'Arguments', 'Source'])
    return n, 'NIDs by HLE file'


def xbox_kernel(p):
    root = p.root
    rel = index(root).find('xbox', '*kernel-exports*')
    if not os.path.isfile(os.path.join(root, rel)):
        return None
    exports = None
    for f, _, _ in Src.get(root, rel).forms:
        for g in walk(f, {'defparameter'}):
            if str(g[1]).lower() == '*kernel-exports*':
                exports = g[2][1]
    if exports is None:
        raise ValueError(f'no *kernel-exports* in {rel}')
    bodies = {}
    for f, s, start, end in defs(root, lisp_files(root, 'xbox'), {'defkernel', 'defkdata'}):
        st = body_status(f[3:]) if gx.head(f) == 'defkernel' else ('body', 'data: its contents')
        bodies[str(f[1])] = (st, s.rel, s.line(start))
    items = []
    for e in exports:
        b = bodies.get(str(e[1]))
        st = (b[0][0], b[0][1] + ' ' + p.link(b[1], b[2], 'body')) if b else ('none', 'no HLE')
        items.append((e[0], [str(e[0]), f'<code>{esc(e[1])}</code>', esc(str(e[2]).lstrip(':')), str(e[3])], st))
    n = nid_pages(p, {'xboxkrnl.exe': items}, f'<p>xboxkrnl.exe\'s exports by ordinal ({rel}, tools/xkgen from nxdk\'s '
                  'xboxkrnl.exe.def): calling convention, argument bytes, and xspe\'s body (DEFKERNEL, DEFKDATA).</p>',
                  ['Ordinal', 'Name', 'Convention', 'Argument bytes'])
    return n, 'the kernel\'s exports by ordinal'


# ---- the parts --------------------------------------------------------------------------------------------

PARTS = [
    ('horizon/ipc', 'Horizon IPC', horizon_ipc),
    ('horizon/svc', 'Horizon SVCs', horizon_svc),
    ('horizon/nn', 'nn hooks', lambda p: hooks_part(p, False)),
    ('nx/nvn', 'NVN hooks', lambda p: hooks_part(p, True)),
    ('ctr/ipc', '3DS IPC', ctr_ipc),
    ('ps3/nid', 'PS3 NIDs', ps3_nids),
    ('vita/nid', 'Vita NIDs', vita_nids),
    ('orbis/nid', 'PS4 NIDs', orbis_nids),
    ('ps5/nid', 'PS5 NIDs', ps5_nids),
    ('psp/nid', 'PSP NIDs', psp_nids),
    ('xbox/kernel', 'Xbox kernel exports', xbox_kernel),
]

NOT_COVERED = [
    ('src/os/horizon/service/hidlay.lisp', 'DEFHIDLAY: the hid shared memory\'s layout, not a command interface'),
    ('src/sys/ps2', 'DEFSRV and DEFITHR are the IOP\'s SIF RPC and thread tables (arrays), not an interface; the '
                    'EE and IOP calls are written as functions, with no declaration form to read'),
    ('src/sys/ps1, wii, gc, n64 and the others', 'no top-level forms that declare HLE functions, SVCs or service '
                                                 'commands were found under them'),
]


def build(site, xspe):
    global gx, gm
    gx = sys.modules.get(type(site).__module__)
    if not (gx and hasattr(gx, 'read_forms')):
        gx = _load('gen_xspe_reader', 'gen-xspe.py')
    if not any(os.path.isdir(os.path.join(xspe, 'src', d)) for d in ('sys', 'os')):
        return [], []
    gm = gm or _load('gen_manual_parsers', 'gen-manual.py')
    Src.cache = {}
    rows, failed, hooks = [], [], None
    for key, title, fn in PARTS:
        p = Part(site, xspe, key, title)
        try:
            if key in ('horizon/nn', 'nx/nvn'):
                if hooks is None:
                    hooks = hooks_read(p) or False
                p.hooks = hooks or None
            got = fn(p)
        except Exception as e:  # a part this can't read is a page saying so
            failed.append(key)
            print(f'gen-xspe: src/sys {key}: {type(e).__name__}: {e}', file=sys.stderr)
            site.page(f'sys/{key}/index.html', title, [('sys/', SECTION)],
                      f'<h1>{esc(title)}</h1><p>Not made this time: it could not be read '
                      f'(<code>{esc(type(e).__name__)}: {esc(str(e)[:200])}</code>).</p>')
            rows.append((f'sys/{key}/', title, None, 'not made this time'))
            continue
        if got is not None:
            rows.append((f'sys/{key}/', title, got[0], got[1]))
    if rows:
        body = (f'<h1>{SECTION}</h1><p>xspe\'s machines\' system interfaces: their services\' commands, SVCs, '
                'hooked functions and NIDs, from the declarations in the machine and OS packages, each with the Lisp '
                'that answers it.</p><table class="fields"><tr><th>Interface</th><th>Entries</th><th>What</th></tr>'
                + ''.join(f'<tr><td><a href="{h[4:]}">{esc(t)}</a></td><td>{"" if n is None else n}</td>'
                          f'<td>{esc(w)}</td></tr>' for h, t, n, w in rows) + '</table>'
                '<h2>Not covered</h2><table class="fields"><tr><th>Where</th><th>Why</th></tr>'
                + ''.join(f'<tr><td><code>{esc(a)}</code></td><td>{esc(b)}</td></tr>' for a, b in NOT_COVERED)
                + '</table>')
        site.page('sys/index.html', SECTION, [], body)
    return rows, failed
