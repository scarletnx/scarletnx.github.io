#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the xspe models: a manual of every ISA xspe describes, from its sources.

    tools/gen-xspe.py XSPE [OUT]        OUT is _site/manual/xspe when not named

xspe (https://github.com/scarletnx/xspe) describes each instruction set once, in Common Lisp, in its own folder
of src/isa/ (ppc, spu, x86, mips, rv64, vu, gs, psxgpu, rsx, spirv, vk...). Each folder is a manual here:
OUT/ISA/index.html is its README.md and the list of its files, and OUT/ISA/FILE.html (FILE-2.html ... when a file
is longer than a page) is every definition in that file: for an instruction its name, assembler syntax and
description, the diagram of its encoding where the description gives one, and the Lisp that is its encoding and
semantics, with a link to the line in xspe's repository. OUT/index.html lists the models.

Encodings are read the way xspe's macros build them: an encoding string (definsn, defgp0/defgp1, deflower,
defupper with its fixed prefix), the generated tables (defrvenc, defmipsenc: one diagram per CPU model that has
the instruction), PowerPC's opcode pieces (defppu, defvx, defva), the SPU's forms (defspu), and the GS's register
fields (defgsreg). x86 forms show their opcode notation and operands; the RSX's methods their address; a form
whose encoding is computed elsewhere (the RSX's programs, SPIR-V) shows its Lisp only.

The pages link the manuals' stylesheet (manual.css, copied beside OUT when it is not there) and have no script.
A page may be 64 KB (tools/check-site.py). A model that can't be read is a page that says so and the others are
made: the exit status is then 3; no src/isa/ at all is status 1.
"""
import html
import importlib.util
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True  # no __pycache__ in tools/
_spec = importlib.util.spec_from_file_location('gen_docs', os.path.join(os.path.dirname(__file__), 'gen-docs.py'))
docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(docs)

REPO = 'https://github.com/scarletnx/xspe'
TITLE = 'xspe models'
PAGE_MAX = 60 * 1024  # a page's body before it is cut (check-site.py allows 64 KB here)
FAILED = []

# forms that define an instruction, a method, a register or a command: an entry each
ENTRY_HEADS = {'definsn', 'defrv', 'defmips', 'defppu', 'defvx', 'defvx2', 'defvx3', 'defva', 'defva-acb',
               'defspu', 'defx86', 'defgp0', 'defgp1', 'defupper', 'deflower', 'defvp', 'deffp',
               'defmethod-rsx', 'defspv', 'defgsreg', 'defvk', 'def-ppu-alias'}
# forms shown as the file's other definitions (helpers): their names, and their Lisp on request
HELPER_HEADS = {'defmacro', 'defun', 'defmipsmacro', 'defstruct', 'defisa', 'defmodel', 'defmipsmodel',
                'defppcmodel', 'defregs', 'defexceptions', 'defcontrol', 'defmem', 'define-executor',
                'define-decoder', 'defconstant', 'defparameter', 'defvar'}


# ---- a Lisp reader, enough for xspe's sources ---------------------------------------------------------------

class Sym(str):
    pass


class Str(str):
    pass


DELIM = set('()";\'`,') | set(' \t\r\n')


def read_forms(text):
    """[(form, start, end)] of the top-level forms; a form is a list, Sym, Str or int"""
    pos, n, out = 0, len(text), []

    def skip():
        nonlocal pos
        while pos < n:
            c = text[pos]
            if c in ' \t\r\n':
                pos += 1
            elif c == ';':
                while pos < n and text[pos] != '\n':
                    pos += 1
            elif text.startswith('#|', pos):
                depth = 0
                while pos < n:
                    if text.startswith('#|', pos):
                        depth, pos = depth + 1, pos + 2
                    elif text.startswith('|#', pos):
                        depth, pos = depth - 1, pos + 2
                        if depth == 0:
                            break
                    else:
                        pos += 1
            else:
                return

    def atom():
        nonlocal pos
        start = pos
        while pos < n and text[pos] not in DELIM:
            if text[pos] == '|':
                pos = text.index('|', pos + 1) + 1
                continue
            if text[pos] == '\\':
                pos += 1
            pos += 1
        tok = text[start:pos]
        try:
            return int(tok)
        except ValueError:
            return Sym(tok)

    def form():
        nonlocal pos
        skip()
        if pos >= n:
            raise EOFError
        c = text[pos]
        if c == '(':
            pos += 1
            items = []
            while True:
                skip()
                if pos >= n:
                    raise ValueError('unclosed (')
                if text[pos] == ')':
                    pos += 1
                    return items
                if text[pos] == '.' and pos + 1 < n and text[pos + 1] in DELIM:
                    pos += 1
                    continue
                items.append(form())
        if c == ')':
            raise ValueError(f'unexpected ) at {pos}')
        if c == '"':
            pos += 1
            buf = []
            while text[pos] != '"':
                if text[pos] == '\\':
                    pos += 1
                buf.append(text[pos])
                pos += 1
            pos += 1
            return Str(''.join(buf))
        if c in "'`":
            pos += 1
            return [Sym('quote' if c == "'" else 'quasiquote'), form()]
        if c == ',':
            pos += 2 if text.startswith(',@', pos) else 1
            return [Sym('unquote'), form()]
        if c == '#':
            d = text[pos + 1] if pos + 1 < n else ''
            if d == '\\':
                start = pos
                pos += 3
                while pos < n and text[pos] not in DELIM:
                    pos += 1
                return Sym(text[start:pos])
            if d == "'":
                pos += 2
                return [Sym('function'), form()]
            if d in '+-':
                pos += 2
                return [Sym('#' + d), form(), form()]
            if d == '.':
                pos += 2
                return [Sym('#.'), form()]
            if d == '(':
                pos += 1
                return form()
            if d in 'xXbBoO':
                pos += 2
                tok = atom()
                base = {'x': 16, 'b': 2, 'o': 8}[d.lower()]
                return int(str(tok), base) if not isinstance(tok, int) else int(str(tok), base)
        return atom()

    while True:
        skip()
        if pos >= n:
            return out
        start = pos
        out.append((form(), start, pos))


def head(f):
    return str(f[0]).lower() if isinstance(f, list) and f and isinstance(f[0], Sym) else ''


def options(f):
    """the (:keyword ...) lists among a form's arguments"""
    return {str(x[0]).lower(): x[1:] for x in f if isinstance(x, list) and x and isinstance(x[0], Sym)
            and str(x[0]).startswith(':')}


def lisp_text(x):
    if isinstance(x, list):
        return '(' + ' '.join(lisp_text(y) for y in x) + ')'
    if isinstance(x, Str):
        return '"' + x + '"'
    return str(x)


# ---- encodings ----------------------------------------------------------------------------------------------

class Enc:
    def __init__(self, width, fields, bits):
        self.width, self.fields, self.bits, self.should = width, fields, bits, {}


def parse_encoding(s):
    """xspe's encoding strings (src/core/isa.lisp, definsn): MSB first; runs of 0/1 fixed bits, . or - a bit not
    decoded, name:width a field -> Enc, or None when S is not one"""
    toks = [t for t in re.split(r'[\s|]+', s) if t]
    if not toks:
        return None
    parts, width = [], 0
    for t in toks:
        m = re.fullmatch(r'([A-Za-z][A-Za-z0-9_]*):(\d+)', t)
        if m:
            parts.append((m.group(1), int(m.group(2))))
            width += int(m.group(2))
        elif re.fullmatch(r'[01.\-]+', t):
            parts.append((None, t))
            width += len(t)
        else:
            return None
    fields, bits, b = [], {}, width
    for name, v in parts:
        if name:
            b -= v
            fields.append((name, b, v))
        else:
            for ch in v:
                b -= 1
                if ch in '01':
                    bits[b] = ch
    return Enc(width, fields, bits)


def binary(value, width):
    return format(int(value) & ((1 << width) - 1), f'0{width}b')


def ppu_pieces(pieces):
    """PowerPC's (defppu name PIECES): (value width) a fixed opcode, a string fields (src/isa/ppc/util.lisp)"""
    out = []
    for p in pieces:
        if isinstance(p, Str):
            out.append(str(p))
        elif isinstance(p, list) and len(p) == 2 and all(isinstance(x, int) for x in p):
            out.append(binary(p[0], p[1]))
        else:
            return None
    return ' '.join(out)


SPU_FORMS = {':rr': (11, 'rb:7 ra:7 rt:7'), ':rrr': (4, 'rt:7 rb:7 ra:7 rc:7'), ':ri7': (11, 'i7:7 ra:7 rt:7'),
             ':ri8': (10, 'i8:8 ra:7 rt:7'), ':ri10': (8, 'i10:10 ra:7 rt:7'), ':ri16': (9, 'i16:16 rt:7'),
             ':ri18': (7, 'i18:18 rt:7')}  # spu-encoding, src/isa/spu/state.lisp


def encodings(f, tables):
    """[(label, Enc)] of an entry, and [(name, value)] facts to show"""
    h, args = head(f), f[1:]
    s = None
    facts = []
    try:
        if h == 'definsn' and len(args) > 2 and isinstance(args[2], Str):
            s = args[2]
        elif h in ('defgp0', 'defgp1', 'deflower') and isinstance(args[1], Str):
            s = args[1]
        elif h == 'defupper' and isinstance(args[1], Str):
            s = '....... dest:4 ft:5 fs:5 ' + args[1]  # defupper, src/isa/vu/micro.lisp
        elif h == 'defppu':
            s = ppu_pieces(args[1])
        elif h == 'defvx':
            s = f'{binary(4, 6)} {args[2]} {binary(args[1], 11)}'
        elif h in ('defvx3', 'defvx2'):
            s = f'{binary(4, 6)} {"vd:5 va:5 vb:5" if h == "defvx3" else "vd:5 00000 vb:5"} {binary(args[1], 11)}'
        elif h in ('defva', 'defva-acb'):
            s = f'{binary(4, 6)} vd:5 va:5 vb:5 vc:5 {binary(args[1], 6)}'
        elif h == 'defspu' and str(args[1]).lower() in SPU_FORMS:
            opw, rest = SPU_FORMS[str(args[1]).lower()]
            s = f'{binary(args[2], opw)} {rest}'
        elif h in ('defrv', 'defmips'):
            only = options(f).get(':only')
            only = {str(x).lower() for x in only} if only else None
            out = []
            for enc, models in tables.get(str(args[0]).lower(), []):
                ms = [m for m in models if only is None or m in only]
                if ms:
                    e = parse_encoding(enc)
                    if e:
                        out.append((', '.join(m.lstrip(':') for m in ms), e))
            return out, facts
        elif h == 'defgsreg':
            addrs = args[1] if isinstance(args[1], list) else [args[1]]
            facts.append(('Address', ', '.join(f'0x{a:02X}' for a in addrs if isinstance(a, int))))
            fields = [(str(x[0]), int(x[1]), int(x[2])) for x in args[2]
                      if isinstance(x, list) and len(x) >= 3 and isinstance(x[1], int) and isinstance(x[2], int)]
            if fields:
                width = 64 if max(lo + w for _, lo, w in fields) > 32 else 32
                return [('', Enc(width, sorted(fields, key=lambda t: -t[1]), {}))], facts
            return [], facts
        elif h == 'defx86':
            facts.append(('Opcode', str(args[1])))
            ops = [lisp_text(o) for o in args[2]] if isinstance(args[2], list) else []
            if ops:
                facts.append(('Operands', '; '.join(ops)))
            return [], facts
        elif h == 'defmethod-rsx':
            a = args[1]
            facts.append(('Method', f'0x{a:04X}' if isinstance(a, int) else lisp_text(a)))
            return [], facts
    except (IndexError, ValueError, TypeError):
        return [], facts
    e = parse_encoding(str(s)) if s is not None else None
    return ([('', e)] if e else []), facts


def cell(text, box, kind, span=1):
    cls = ' '.join(c for c in (box, kind) if c)
    return (f'<td colspan="{span}"' if span > 1 else '<td') + (f' class="{cls}">' if cls else '>') + f'{text}</td>'


def diagram(c):
    """the encoding as the ARM manual draws it (tools/gen-manual.py's diagram): bit numbers, the bits (fields
    boxed), field names; a word wider than 32 bits in rows of 32, its high bits first"""
    field_at = {}
    for name, lo, w in c.fields:
        for b in range(lo, lo + w):
            field_at.setdefault(b, (name, lo, w))
    rows = []
    for row_hi in range(c.width - 1, -1, -32):
        row_lo = max(0, row_hi - 31)
        first, second = [], []
        b = row_hi
        while b >= row_lo:
            if b in field_at:
                name, lo, w = field_at[b]
                end = max(lo, row_lo)
                span = b - end + 1
                first.append(cell(html.escape(name), 'lr', 'f', span))
                second.append((span, ''))
                b = end - 1
                continue
            run = []
            while b >= row_lo and b not in field_at:
                run.append(b)
                b -= 1
            for k in run:
                cls = 'lr' if len(run) == 1 else 'l' if k == run[0] else 'r' if k == run[-1] else ''
                v = c.bits.get(k)
                first.append(cell(v or '', cls, 'b' if v else 'x'))
            second.append((len(run), ''))
        nums = ''.join(f'<td>{k}</td>' for k in range(row_hi, row_lo - 1, -1))
        rows.append(f'<tr class="nums">{nums}</tr><tr class="firstrow">{"".join(first)}</tr>')
    return f'<table class="regdiagram" border="1" cellspacing="0">{"".join(rows)}</table>'


LEGEND = ('<p class="legend"><span class="b">0/1</span> a fixed bit, <span class="f">name</span> a field, '
          '<span class="x">&nbsp;</span> a bit the decoder ignores</p>')


# ---- a model's files --------------------------------------------------------------------------------------

def load_order(isa_dir):
    """the files in files.cmake's order, then the others"""
    files = []
    try:
        cm = open(os.path.join(isa_dir, 'files.cmake'), encoding='utf-8').read()
        files = re.findall(r'\$\{CMAKE_CURRENT_LIST_DIR\}/([A-Za-z0-9_./-]+\.lisp)', cm)
    except OSError:
        pass
    seen = []
    for f in files:
        if f not in seen and os.path.exists(os.path.join(isa_dir, f)):
            seen.append(f)
    for root, _, names in sorted(os.walk(isa_dir)):
        for name in sorted(names):
            rel = os.path.relpath(os.path.join(root, name), isa_dir).replace(os.sep, '/')
            if name.endswith('.lisp') and rel not in seen:
                seen.append(rel)
    return seen


def comment_above(lines, line0):
    """the ;; comment lines just above line LINE0 (0-based), without the semicolons"""
    out, i = [], line0 - 1
    while i >= 0 and lines[i].lstrip().startswith(';') and not lines[i].startswith(';;;;'):
        out.append(re.sub(r'^\s*;+ ?', '', lines[i]))
        i -= 1
    return '\n'.join(reversed(out))


def tables_of(isa_dir, files):
    """defrvenc / defmipsenc: name -> [(encoding, [models])]"""
    t = {}
    for rel in files:
        text = open(os.path.join(isa_dir, rel), encoding='utf-8').read()
        if 'defrvenc' not in text and 'defmipsenc' not in text:
            continue
        for f, _, _ in read_forms(text):
            h = head(f)
            if h in ('defrvenc', 'defmipsenc') and len(f) > 2 and isinstance(f[2], Str):
                kw = {str(f[k]).lower(): f[k + 1] for k in range(3, len(f) - 1, 2) if isinstance(f[k], Sym)}
                models = [str(m).lower() for m in kw[':in']] if ':in' in kw else [str(kw.get(':ext', 'all')).lower()]
                t.setdefault(str(f[1]).lower(), []).append((str(f[2]), models))
    return t


class Site:
    def __init__(self, out, commit):
        self.out, self.commit = out, commit

    def page(self, rel, title, crumbs, body):
        depth = rel.count('/')
        up = '../' * (depth + 1)  # to manual/
        nav = f'<p class="nav"><a href="{up}../">ScarletNX</a> / <a href="{up}xspe/">{TITLE}</a>' + ''.join(
            f' / <a href="{up}xspe/{h}">{html.escape(t)}</a>' for h, t in crumbs) + '</p>'
        src = f'<a href="{REPO}/tree/{self.commit}">{self.commit[:12]}</a>' if self.commit else 'its checkout'
        doc = (f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
               f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
               f'<meta name="color-scheme" content="light dark">\n<title>{html.escape(title)} - {TITLE}</title>\n'
               f'<link rel="stylesheet" href="{up}manual.css">\n</head>\n<body>\n{nav}\n{body}\n<hr>\n'
               f'<p class="foot">Made from <a href="{REPO}">xspe</a> at {src} by tools/gen-xspe.py. xspe is '
               f'GPL-3.0-or-later.</p>\n</body>\n</html>\n')
        path = os.path.join(self.out, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(doc)

    def src(self, isa, rel, line):
        return f'{REPO}/blob/{self.commit or "main"}/src/isa/{isa}/{rel}#L{line}'


CODE_LINES = 60  # a definition's Lisp shown up to this many lines; the rest is a link to the source


def code_block(code, src):
    lines = code.split('\n')
    if len(lines) <= CODE_LINES:
        return f'<pre><code>{html.escape(code)}</code></pre>'
    return (f'<pre><code>{html.escape(chr(10).join(lines[:CODE_LINES]))}\n...</code></pre>'
            f'<p>{len(lines) - CODE_LINES} more lines: <a href="{src}">the source</a>.</p>')


def anchor(name):
    return re.sub(r'[^A-Za-z0-9_.-]', '_', name)


def readme_html(isa_dir):
    path = os.path.join(isa_dir, 'README.md')
    if not os.path.exists(path):
        return '', ''
    text = docs.strip_comments(open(path, encoding='utf-8').read())
    bs = docs.blocks(text.split('\n'))
    ids = []

    def walk(blocks):
        for kind, d in blocks:
            if kind == 'h':
                ids.append(docs.slug(d[1]))
            elif kind == 'list':
                for item in d[3]:
                    walk(item)
    walk(bs)
    first = next((d for k, d in bs if k == 'p'), '')
    link = lambda u: u if re.match(r'[a-z]+:|#', u) else f'{REPO}/blob/main/src/isa/{os.path.basename(isa_dir)}/{u}'
    return docs.render(bs, link, ids), re.sub(r'<[^>]+>', '', docs.inline(first, lambda u: u))


def entry_html(site, isa, rel, f, start, text, lines, tables):
    line0 = text.count('\n', 0, start)
    k = 2 if head(f) == 'definsn' else 1  # (definsn ISA NAME ...), (defppu NAME ...)
    name = str(f[k]) if len(f) > k else '?'
    opts = options(f)
    parts = [f'<h3 id="{anchor(name)}">{html.escape(name)} <a class="src" href="{site.src(isa, rel, line0 + 1)}">'
             f'source</a></h3>']
    if ':asm' in opts:
        parts.append(f'<p class="bits">{html.escape(" ".join(lisp_text(x) if not isinstance(x, Str) else str(x) for x in opts[":asm"]))}</p>')
    doc = opts.get(':doc')
    if doc and isinstance(doc[0], Str):
        parts.append(f'<p>{html.escape(doc[0])}</p>')
    elif head(f) in ('defvx3', 'defvx2', 'defva', 'defva-acb', 'defgsreg') and len(f) > 3:
        d = next((x for x in f[2:5] if isinstance(x, Str)), None)
        if d:
            parts.append(f'<p>{html.escape(d)}</p>')
    above = comment_above(lines, line0)
    if above:
        parts.append(f'<pre class="comment">{html.escape(above)}</pre>')
    encs, facts = encodings(f, tables)
    if facts:
        parts.append('<table class="fields">' + ''.join(f'<tr><th>{html.escape(k)}</th><td class="bits">{html.escape(v)}</td></tr>'
                                                         for k, v in facts) + '</table>')
    for label, e in encs:
        if label:
            parts.append(f'<p>{html.escape(label)}:</p>')
        parts.append(diagram(e))
    parts.append(code_block(text[start:f.end], site.src(isa, rel, line0 + 1)))
    return name, '\n'.join(parts), bool(encs)


def model(site, xspe, isa):
    isa_dir = os.path.join(xspe, 'src', 'isa', isa)
    files = load_order(isa_dir)
    tables = tables_of(isa_dir, files)
    readme, first = readme_html(isa_dir)
    rows, total, drawn = [], 0, 0
    for rel in files:
        if rel.startswith('gen/') and ('defrvenc' in open(os.path.join(isa_dir, rel), encoding='utf-8').read()[:4000]
                                       or 'defmipsenc' in open(os.path.join(isa_dir, rel), encoding='utf-8').read()[:4000]):
            rows.append((rel, None, 0, 0, 'the encodings table, shown with each instruction'))
            continue
        text = open(os.path.join(isa_dir, rel), encoding='utf-8').read()
        lines = text.split('\n')
        forms = read_forms(text)
        entries, helpers = [], []
        for f, start, end in forms:
            h = head(f)
            if h in ENTRY_HEADS and len(f) > 1:
                name, body, has = entry_html(site, isa, rel, Entry(f, end), start, text, lines, tables)
                entries.append((name, body))
                drawn += has
            elif h in HELPER_HEADS and len(f) > 1:
                n = lisp_text(f[1]) if not isinstance(f[1], list) else lisp_text(f[1][0] if f[1] else f[1])
                line0 = text.count('\n', 0, start)
                src = site.src(isa, rel, line0 + 1)
                helpers.append((n, h, f'<details><summary><code>({h} {html.escape(n)})</code> '
                                     f'<a class="src" href="{src}">source</a></summary>'
                                     f'{code_block(text[start:end], src)}</details>'))
        total += len(entries)
        base = rel[:-5].replace('/', '-')
        desc = re.sub(r'^;+\s*\S+\.lisp\s*-\s*', '', lines[0]).strip() if lines and lines[0].startswith(';') else ''
        pages = cut(entries, helpers)
        for k, (chunk, helper_chunk) in enumerate(pages):
            prel = f'{isa}/{base}.html' if k == 0 else f'{isa}/{base}-{k + 1}.html'
            nav = ''
            if len(pages) > 1:
                nav = '<p class="nav">Page ' + ' '.join(
                    (f'<b>{j + 1}</b>' if j == k else
                     f'<a href="{base}.html">{j + 1}</a>' if j == 0 else f'<a href="{base}-{j + 1}.html">{j + 1}</a>')
                    for j in range(len(pages))) + '</p>'
            index = ''
            if chunk:
                index = '<ul class="cols">' + ''.join(
                    f'<li><a href="#{anchor(n)}">{html.escape(n)}</a></li>' for n, _ in chunk) + '</ul>'
            body = [f'<h1>{html.escape(isa)}: {html.escape(rel)}</h1>', f'<p>{html.escape(desc)}</p>' if desc else '',
                    nav, index]
            if any(b for _, b in chunk if 'regdiagram' in b):
                body.append(LEGEND)
            body += [b for _, b in chunk]
            if helper_chunk:
                body.append('<h2>Other definitions</h2>' + ''.join(h for _, _, h in helper_chunk))
            body.append(nav)
            site.page(prel, f'{isa}: {rel}', [(f'{isa}/', isa)], '\n'.join(x for x in body if x))
        rows.append((rel, base, len(entries), len(helpers), desc))
    def file_cell(r, b):
        return f'<a href="{b}.html">{html.escape(r)}</a>' if b else html.escape(r)
    table = ('<table class="fields"><tr><th>File</th><th>Definitions</th><th>Other</th><th>What</th></tr>' + ''.join(
        f'<tr><td>{file_cell(r, b)}</td><td>{n}</td><td>{h}</td><td>{html.escape(d)}</td></tr>'
        for r, b, n, h, d in rows) + '</table>')
    body = (f'<h1>{html.escape(isa)}</h1>\n<p>{total} definitions in {len(rows)} files, {drawn} with an encoding '
            f'diagram. <a href="{REPO}/tree/{site.commit or "main"}/src/isa/{isa}">src/isa/{isa}</a></p>\n'
            f'<h2>Files</h2>\n{table}\n<h2>README</h2>\n{readme}')
    site.page(f'{isa}/index.html', isa, [], body)
    return total, drawn, first


class Entry(list):
    def __init__(self, f, end):
        super().__init__(f)
        self.end = end


def cut(entries, helpers):
    """pages of entries, then the helpers, each page's body under PAGE_MAX"""
    pages, cur, size = [], [], 0
    for e in entries:
        n = len(e[1].encode()) + 120
        if cur and size + n > PAGE_MAX:
            pages.append((cur, []))
            cur, size = [], 0
        cur.append(e)
        size += n
    hcur = []
    for h in helpers:
        n = len(h[2].encode()) + 40
        if (cur or hcur) and size + n > PAGE_MAX:
            pages.append((cur, hcur))
            cur, hcur, size = [], [], 0
        hcur.append(h)
        size += n
    if cur or hcur or not pages:
        pages.append((cur, hcur))
    return pages


def main(argv):
    if not argv or len(argv) > 2:
        print(__doc__.split('\n\n')[1], file=sys.stderr)
        return 2
    xspe = argv[0]
    out = argv[1] if len(argv) > 1 else os.path.join(os.path.dirname(__file__), '..', '_site', 'manual', 'xspe')
    isa_root = os.path.join(xspe, 'src', 'isa')
    if not os.path.isdir(isa_root):
        print(f'gen-xspe: no src/isa in {xspe}', file=sys.stderr)
        return 1
    try:
        commit = subprocess.run(['git', '-C', xspe, 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = ''
    site = Site(out, commit)
    css = os.path.join(out, '..', 'manual.css')
    if not os.path.exists(css):
        os.makedirs(os.path.dirname(css), exist_ok=True)
        shutil.copy(os.path.join(os.path.dirname(__file__), 'manual', 'manual.css'), css)
    rows = []
    for isa in sorted(os.listdir(isa_root)):
        if not os.path.isdir(os.path.join(isa_root, isa)):
            continue
        try:
            total, drawn, first = model(site, xspe, isa)
            rows.append(f'<tr><td><a href="{isa}/">{html.escape(isa)}</a></td><td>{total}</td><td>{drawn}</td>'
                        f'<td>{html.escape(first[:220] + ("..." if len(first) > 220 else ""))}</td></tr>')
        except Exception as e:  # a model this can't read is a page saying so
            FAILED.append(isa)
            print(f'gen-xspe: src/isa/{isa}: {type(e).__name__}: {e}', file=sys.stderr)
            site.page(f'{isa}/index.html', isa, [], f'<h1>{html.escape(isa)}</h1><p>Not made this time: it could not '
                      f'be read (<code>{html.escape(type(e).__name__)}: {html.escape(str(e)[:200])}</code>).</p>')
            rows.append(f'<tr><td><a href="{isa}/">{html.escape(isa)}</a></td><td></td><td></td>'
                        f'<td>not made this time</td></tr>')
    body = (f'<h1>{TITLE}</h1>\n<p><a href="{REPO}">xspe</a> is a kit for emulators: each machine is a behaviour '
            f'description in Common Lisp, lowered to C99 at build time. Every instruction set is described once, '
            f'from its specification, in its own folder of <code>src/isa/</code>; these are those models, each '
            f'definition with its encoding and its Lisp.</p>\n'
            f'<table class="fields"><tr><th>Model</th><th>Definitions</th><th>Diagrams</th><th>What</th></tr>'
            f'{"".join(rows)}</table>')
    site.page('index.html', TITLE, [], body)
    return 3 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
