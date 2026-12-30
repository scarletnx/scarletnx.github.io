#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the pages of xspe's machines and chips from what their sources declare.

    tools/gen-xspe-machines.py XSPE [OUT]        OUT is _site/manual/xspe-machines when not named

xspe (https://github.com/scarletnx/xspe) says once, in a form, what is true of a machine's hardware, and makes its code
of it. These are those forms, read as src/core and src/lib document them at the head of each one's file:

  DEFBUSMAP (core/busmap.lisp)       what lies at each address, in the order in which it is asked
  DEFDEVICE, DEFDEVREG, DEFINE-DEVICE-ACCESS, DEFINE-QUIET-READS (core/devreg.lisp)    a device's registers
  DEFCOMMANDS and its DEFINSNs (core/commands.lisp)      a card's, drive's or unit's commands and answers
  DEFSOUNDCHIP, DEFVOICE, DEFVOICES (core/soundchip.lisp), DEFFM (dev/audio/fm)          a sound chip and its voices
  DEFINE-MACHINE-SOUND, DEFINE-SOUND-OUT (lib/sound.lisp)       a machine's chips, their clocks and the mix
  DEFLAYERS (core/layers.lisp), DEFINE-LAYER-ROWS (lib/layerrows.lisp)  a picture of layers and sprites and a machine's row bindings
  DEFINE-STEP, DEFINE-KERNEL (core/step.lisp)       unified step kernels (hashes, checksums, decompression)
  DEFUNIT (core/unit.lisp)           a processor beside the main one
  DEFSPACE (core/addrspace.lisp)     who placed what in an address space

A page is a folder's that declares some: a machine's (its folder has a machine.cmake) at OUT/NAME/, any other's (a
shared chip, dev/audio/sn76489) at OUT/ITS/PATH/; a machine's page links those of the folders its .cmake files name. A
macro of the folder that writes such forms is expanded by gen-xspe.py's evaluator, as gen-xspe-hooks.py's wrappers are.
What the kit derives is derived here too: which rows answer an address (BUS-SEGMENTS), which bits a write reaches
(REG-STORED), and from which rows of a map a device is reached, by the calls of the folder's functions.

Nothing is dropped without a word. A word of a form that this doesn't know is shown on its page as it stands, and said
on stderr (a warning of the run in GitHub's Actions). A form that can't be expanded is on its page with the reason. What
else a folder declares by a macro is named at its page's end, and the index lists the forms of src/core and src/lib that
no page here shows. A checkout that has none of these forms yet gives an index that says so: status 0. Status 3 is a
folder that could not be read (its page says why), 1 no src/sys in XSPE.
"""
import collections
import os
import re
import subprocess
import shutil
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'progress'))

import importlib.util  # noqa: E402

import machines  # noqa: E402  progress/machines.py: a machine.cmake's commands


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gx = _load('gen_xspe_reader', 'gen-xspe.py')            # the Lisp reader, its evaluator, encodings and diagrams
xs = _load('gen_xspe_sys_helpers', 'gen-xspe-sys.py')   # Src
hooks = _load('gen_xspe_hooks_pages', 'gen-xspe-hooks.py')  # Reader (wrappers), Pages, Site
xs.gx = hooks.gx = gx
hooks.xs = xs
REPO, esc, low, head = hooks.REPO, hooks.esc, hooks.low, gx.head
SECTION = 'xspe machines'

DEVICE = {'defdevice', 'defdevreg', 'define-device-access', 'define-quiet-reads'}
COMMANDS = {'defcommands', 'define-commands', 'definsn'}
SOUND = {'defsoundchip', 'defvoice', 'defvoices', 'deffm', 'define-machine-sound', 'define-sound-out'}
STEP = {'define-step', 'define-kernel'}
READ = {'defbusmap', 'deflayers', 'define-layer-rows', 'defunit', 'define-unit-regmap', 'defspace'} | DEVICE | COMMANDS | SOUND | STEP
# tables that later macros look things up in: run first, for what they set
STATE = {'define-spu-channels'}
MAKER = re.compile(r'\bnintendo\b', re.I)   # a name that says the maker's is left out: the folder's alone stands
KNOWN = re.compile(r'\((?:' + '|'.join(sorted(READ - {'definsn'})) + r')(?![^\s()])', re.I)
# Common Lisp's own definers: code, not a declaration of a machine
LISP = {'defun', 'defmacro', 'defparameter', 'defvar', 'defconstant', 'defstruct', 'deftype', 'defpackage', 'defsetf',
        'define-modify-macro', 'define-compiler-macro', 'define-setf-expander', 'define-symbol-macro'}


# ---- text -----------------------------------------------------------------------------------------------------

def said(x):
    """X as the source writes it: a number in its base"""
    if isinstance(x, gx.Radix):
        return x.said
    if isinstance(x, list):
        if len(x) == 2 and isinstance(x[0], gx.Sym) and str(x[0]) in gx.QUOTES:
            return gx.QUOTES[str(x[0])] + said(x[1])
        if len(x) == 2 and gx.is_sym(x[0], '#.'):
            return '#.' + said(x[1])
        return '(' + ' '.join(said(y) for y in x) + ')'
    return gx.lisp_text(x)


def code(*xs_, limit=240):
    t = ' '.join(said(x) for x in xs_)
    if len(t) > limit:
        t = t[:limit].rsplit(' ', 1)[0] + ' ...'
    return f'<code>{esc(t)}</code>'


def null(x):
    return gx.null(x) or (isinstance(x, list) and not x)


def yes(x):
    return x is not None and not null(x)


def key_p(x):
    return isinstance(x, gx.Sym) and str(x).startswith(':')


def plist(items):
    """a form's words -> ([(':word', value)], what is left when they don't come in pairs)"""
    out, k = [], 0
    while k + 1 < len(items) and key_p(items[k]):
        out.append((low(items[k]), items[k + 1]))
        k += 2
    return out, list(items[k:])


def size_text(n):
    for unit, shift in (('GiB', 30), ('MiB', 20), ('KiB', 10)):
        if n >= 1 << shift and n % (1 << shift - 1) == 0:
            v = n / (1 << shift)
            return f'{v:g}&nbsp;{unit}'
    return f'{n}&nbsp;byte' + ('' if n == 1 else 's')


def hexa(v, digits=0):
    return f'0x{v:0{digits}X}'


def span(lo, hi, digits):   # .. as xspe's comments write a range: no browser breaks a line in it
    return hexa(lo, digits) + ('' if hi - lo == 1 else f'..{hexa(hi - 1, digits)}')


def ranges(mask):
    """the runs of 1s of MASK, the highest first: 23:3, 1"""
    out, b = [], mask.bit_length() - 1
    while b >= 0:
        if mask >> b & 1:
            hi = b
            while b > 0 and mask >> (b - 1) & 1:
                b -= 1
            out.append(gx.bits_text(b, hi))
        b -= 1
    return ', '.join(out)


def facts(rows):
    return '<table class="fields">' + ''.join(f'<tr><th>{k}</th><td>{v}</td></tr>' for k, v in rows if v) + '</table>'


def comment_text(lines):
    """comment lines without their semicolons, and without a file's dividers (;;; ---- x ----)"""
    lines = [re.sub(r'^\s*;+ ?', '', x).strip() for x in lines]
    return ' '.join(x for x in lines if x and not re.match(r'-{4}', x))


def rows_of(text, start, end):
    """the forms directly inside the form at START..END -> [(start, end, the comment above, the comments in or beside)]"""
    items, notes, k = [], [], start + 1
    while k < end - 1:
        c = text[k]
        if c.isspace():
            k += 1
        elif c == ';':
            e = text.find('\n', k)
            e = end if e < 0 else e
            notes.append((k, text[k:e]))
            k = e
        else:
            s = k
            k = form_end(text, k, end, notes)
            items.append((s, k))
    out = []
    for n, (s, e) in enumerate(items):
        before = items[n - 1][1] if n else start
        same = text.find('\n', before)   # what stands beside the form before is its own
        above = [t for p, t in notes if before <= p < s and (p > same >= 0)]
        after = items[n + 1][0] if n + 1 < len(items) else end
        eol = text.find('\n', e)
        beside = [t for p, t in notes if s <= p < e or (e <= p < after and (eol < 0 or p < eol))]
        out.append((s, e, comment_text(above), comment_text(beside)))
    return out


def form_end(text, k, end, notes):
    """the end of the form that begins at K; the comments inside go to NOTES"""
    depth = 0
    while k < end:
        c = text[k]
        if c == '"':
            k += 1
            while text[k] != '"':
                k += 2 if text[k] == '\\' else 1
            k += 1
        elif c == ';':
            e = text.find('\n', k)
            e = end if e < 0 else e
            notes.append((k, text[k:e]))
            k = e
            continue
        elif text.startswith('#\\', k):
            k += 3
            while k < end and text[k] not in gx.DELIM:
                k += 1
        elif c == '(':
            depth += 1
            k += 1
        elif c == ')':
            depth -= 1
            k += 1
        elif c.isspace():
            k += 1
            continue
        elif c in "'`,":
            k += 1
            continue
        else:
            while k < end and text[k] not in gx.DELIM:
                k += 1
            if text[k - 1] == '.' and text[k - 2] == '#':   # #.(...)
                continue
        if depth == 0:
            return k
    return end


# ---- the sources ------------------------------------------------------------------------------------------------

class Decl:
    """a form that was read: its F, where it stands, NOTE what is said above it, BESIDE what is said in or beside it"""

    def __init__(self, f, src, start, end):
        self.f, self.src, self.start, self.end = f, src, start, end
        self.head, self.name = head(f), low(said(f[1])) if len(f) > 1 else ''   # a macro's INTERN writes capitals
        self.label = f'{self.head} {self.name}' + (f' {low(said(f[2]))}' if self.head in ('defdevreg', 'definsn') else '')
        self.line = src.line(start)
        self.whole = head(self.at()) == self.head   # not a macro's expansion: the rows below are the text's
        lines = src.text.split('\n')
        self.note = comment_text(gx.comment_above(lines, self.line - 1).split('\n'))
        eol = src.text.find('\n', end)
        beside = src.text[end:eol if eol >= 0 else None].strip()
        inner = [] if self.head != 'defdevreg' else [t for _, t in self.inside()]
        self.beside = comment_text(inner + ([beside] if beside.startswith(';') else []))

    def at(self):
        return next((f for f, s, _ in self.src.forms if s == self.start), None)

    def inside(self):
        notes = []
        form_end(self.src.text, self.start, self.end, notes)
        return notes

    def rows(self):
        return rows_of(self.src.text, self.start, self.end) if self.whole else []


class Folder:
    """a folder of src/ and what it declares"""

    def __init__(self, tree, rel):
        self.tree, self.rel, self.files = tree, rel, []
        self.machine = os.path.isfile(os.path.join(tree.root, rel, 'machine.cmake'))
        self.sets = {}
        self.uses = []        # the folders that its .cmake files name
        self.decls = []
        self.unread = []      # (macro, rel, line, why)
        self.odd = []         # (Decl, the words that are not known here)
        self.others = {}      # another macro's forms: head -> count

    @property
    def out(self):
        return self.rel[4:] if self.rel.startswith('sys/') else self.rel

    @property
    def title(self):
        name = ' '.join(self.sets.get('XSPE_MACHINE_NAME', [])).strip('"')
        return f'{self.out}: {name}' if name and not MAKER.search(name) else self.out

    def of(self, *heads):
        return [d for d in self.decls if d.head in heads]


class Tree:
    def __init__(self, xspe):
        self.root = os.path.join(xspe, 'src')
        self.index = xs.index(self.root)
        self.core = gx.core_forms(xspe)
        self.folders = {}
        for rel in sorted(self.index.packages):
            self.folder(self.owner(rel)).files.append(rel)
        for d in sorted(self.folders):
            self.scope(self.folders[d])
        self.defined = collections.defaultdict(list)   # macro -> [(rel, line)]
        self.texts, bodies = {}, {}
        for rel in sorted(self.index.packages):
            with open(os.path.join(self.root, rel), encoding='utf-8', errors='replace') as fh:
                text = self.texts[rel] = fh.read()
            for m in re.finditer(r'(?mi)^[ \t]*\(defmacro\s+([^\s()]+)', text):
                self.defined[m[1].lower()].append((rel, text.count('\n', 0, m.start()) + 1))
                if KNOWN.search(text, m.end()) or 'def' in m[1].lower():
                    start = m.end(0) - len(m[0].lstrip())
                    bodies[m[1].lower()] = text[m.end():form_end(text, start, len(text), [])].lower()
        # the heads that lead to a form read here: its own, and those of the macros that write one
        self.heads, more = set(READ - {'definsn'}), True
        while more:
            told = re.compile(r'\((?:' + '|'.join(re.escape(h) for h in sorted(self.heads)) + r')(?![^\s()])')
            more = {m for m, t in bodies.items() if m not in self.heads and told.search(t)}
            self.heads |= more
        self.told = re.compile(told.pattern, re.I)

    def bus_bits(self, isa, name):
        """how wide the addresses of the instruction set ISA's bus NAME are, as its DEFBUS says, else None"""
        for rel, text in self.texts.items():
            if f'/{isa}/' in rel:
                for m in re.finditer(r'^\(defbus ' + re.escape(name) + r'\s[^()]*?:addr-width (\d+)', text, re.M):
                    return int(m[1])
        return None

    def folder(self, rel):
        if rel not in self.folders:
            self.folders[rel] = Folder(self, rel)
        return self.folders[rel]

    def owner(self, rel):
        """the folder that a source file belongs to: the nearest that is built by itself (it has a machine.cmake or a
        files.cmake), else its first two levels"""
        d = os.path.dirname(rel)
        while '/' in d:
            if any(os.path.isfile(os.path.join(self.root, d, x)) for x in ('machine.cmake', 'files.cmake')):
                return d
            d = os.path.dirname(d)
        return '/'.join(os.path.dirname(rel).split('/')[:2])

    def scope(self, folder):
        """FOLDER's machine.cmake (its set()s), and the folders that its .cmake files name"""
        here = os.path.join(self.root, folder.rel)
        found = []
        for name in ('machine.cmake', 'files.cmake'):
            path = os.path.join(here, name)
            if not os.path.isfile(path):
                continue
            text = open(path, encoding='utf-8').read()
            if name == 'machine.cmake':
                folder.sets = machines.machine_sets(text)
            for _, args in machines.cmake_commands(text):
                for a in args:
                    a = a.strip('"')
                    if a.startswith('${CMAKE_CURRENT_LIST_DIR}/..'):
                        a = os.path.normpath(folder.rel + a[len('${CMAKE_CURRENT_LIST_DIR}'):])
                    if re.match(r'(dev|sys|os|isa|hostisa)/', a) and os.path.exists(os.path.join(self.root, a)):
                        found.append(a if os.path.isdir(os.path.join(self.root, a)) else os.path.dirname(a))
        found += [self.index.isas[g] for g in folder.sets.get('XSPE_GUESTS', []) if g in self.index.isas]
        for a in found:
            while a not in self.folders and '/' in a:
                a = os.path.dirname(a)
            if a in self.folders and a != folder.rel and a not in folder.uses:
                folder.uses.append(a)

    def near(self, folder, seen=None):
        """FOLDER and the folders it uses, those they use after them"""
        out, k = [folder.rel], 0
        while k < len(out):
            out += [u for u in self.folders[out[k]].uses if u not in out]
            k += 1
        return [self.folders[x] for x in out]


def read_folder(tree, folder):
    """FOLDER's declarations"""
    if not any(tree.told.search(tree.texts[rel]) for rel in folder.files):
        return
    texts = {rel: xs.Src.get(tree.root, rel) for rel in folder.files}
    # an ISA's folder is a model's page already (gen-xspe.py), and may be large: only for its own forms of these
    around = [f for f in tree.near(folder)[1:] if not f.rel.startswith('isa/')]
    more = [rel for f in around for rel in f.files]
    readers = {h: lambda f, src, start, end: [Decl(f, src, start, end)] for h in READ}
    r = hooks.Reader.__new__(hooks.Reader)
    r.start(tree.root, folder.files, readers, tree.core, more)
    if not any('(defcommands' in tree.texts[rel].lower() for rel in folder.files):
        r.wrappers &= tree.heads   # not an instruction set's macros, which write DEFINSNs
    state = []
    for rel in folder.files:
        for f, start, _ in texts[rel].forms:
            if head(f) in STATE:
                try:
                    r.lisp.steps = 0
                    # the table is the expansion's SETQ; its constants are not asked for
                    for g in xs.walk(r.lisp.expand1(f), {'setq'}):
                        r.lisp.eval(g, gx.Env())
                except Exception as e:  # noqa: BLE001 - said, as a wrapper that can't be expanded is
                    state.append((head(f), rel, texts[rel].line(start), f'{type(e).__name__}: {str(e)[:120]}'))
    r.run()
    r.unread[:0] = state
    folder.lisp, folder.unread = r.lisp, r.unread
    for f in tree.near(folder)[1:]:   # an instruction set's constants (a port's address)
        for rel in f.files if f.rel.startswith('isa/') else ():
            text = tree.texts[rel]
            for m in re.finditer(r'(?mi)^\(defconstant\s', text):
                r.lisp.define(gx.read_forms(text[m.start():form_end(text, m.start(), len(text), [])])[0][0])
    sets = {low(said(d.f[1])) for d in r.hooks if d.head == 'defcommands'}
    for d in r.hooks:
        if d.head == 'definsn' and low(d.name) not in sets:
            continue   # an ISA's instruction: the models' pages
        folder.decls.append(d)
    if not folder.decls and not folder.unread:
        return
    count = collections.Counter()
    for rel in folder.files:
        for f, _, _ in texts[rel].forms:
            for g in definers(f):
                count[head(g)] += 1
    folder.others = {h: n for h, n in count.items() if h not in READ and h not in LISP and h not in r.wrappers}


def definers(f):
    """the forms under a file's form F that define something: a DEF..., not inside another one"""
    h = head(f)
    if h in ('progn', 'eval-when', 'macrolet', 'locally'):
        for x in f[1:]:
            yield from definers(x)
    elif h.startswith('def') and ':' not in h:
        yield f


# ---- a page ---------------------------------------------------------------------------------------------------

class Page:
    """a folder's page: sections of blocks (hooks.Pages.write's), with links to what other sections and pages show"""

    def __init__(self, book, folder):
        self.book, self.folder, self.sections = book, folder, []

    def add(self, start, end, blocks):
        self.sections.append((start, end, list(blocks)))

    def text(self, html_):
        self.add('', '', [html_])

    def src(self, d, text=None):
        return f'<a class="src" href="{self.book.pages.src(d.src.rel, d.line)}">' \
               f'{esc(text or d.src.rel.rsplit("/", 1)[-1] + ":" + str(d.line))}</a>'

    def heading(self, d, kind, name, anchor):
        """a declaration's heading, and what the source says above it"""
        return (f'<h3 id="{anchor}">{esc(kind)} {esc(name)} {self.src(d)}</h3>' +
                (f'<p>{esc(d.note)}</p>' if d.note else ''))

    def value(self, x):
        """a number that X is, computed where it is a constant of the sources, else None"""
        if isinstance(x, int):
            return int(x)
        if isinstance(x, list) and len(x) == 2 and gx.is_sym(x[0], '#.'):
            x = x[1]
        if null(x) or key_p(x):
            return None
        self.folder.lisp.steps = 0
        try:
            v = self.folder.lisp.eval(x, gx.Env())
        except (gx.Unread, gx.Return, ArithmeticError, TypeError, ValueError, IndexError, AttributeError, KeyError,
                RecursionError):
            return None
        return int(v) if isinstance(v, int) and not isinstance(v, bool) else None

    def number(self, x):
        """X, and its value where it is a constant's name"""
        v = self.value(x)
        return code(x) + ('' if v is None or isinstance(x, int) else f' = {hexa(v)}')

    def hertz(self, x):
        v = self.value(x)
        return code(x) if v is None else f'{v:,} Hz' + ('' if isinstance(x, int) else f' ({code(x)})')

    def odd(self, d, *what):
        """a word that is not known here: on the page as it stands, and said by the build"""
        self.folder.odd.append((d, ' '.join(said(x) for x in what)))
        return '<b>not read here:</b> ' + code(*what)

    def link(self, kind, name, text=None):
        """a link to the declaration NAME of KIND, the nearest folder's, or its name alone"""
        to = self.book.find(self.folder, kind, name)
        text = f'<code>{esc(text or name)}</code>'
        if not to:
            return text
        return f'<a href="{self.book.href(self.folder, to, kind, name)}">{text}</a>'


def anchor(kind, name):
    return gx.anchor(f'{kind}-{low(name)}')


# ---- the address maps -----------------------------------------------------------------------------------------

Row = collections.namedtuple('Row', 'name lo hi test props count stride lisp comment beside')


def map_parts(d):
    """DEFBUSMAP's prefix, options, lines and what the source says of each; also of the form as core/bus.lisp had it,
    (defbusmap PREFIX STATE [:addr-mask M] ... :devices (LINE ...))"""
    f, notes = d.f, d.rows()
    if len(f) > 2 and isinstance(f[2], gx.Sym) and not null(f[2]):
        words, left = plist(f[3:])
        options, lines = [gx.Sym(':state'), f[2]] + left, []
        for k, v in words:
            if k == ':devices':
                lines = v
            else:
                options[2:2] = [gx.Sym(':mask' if k == ':addr-mask' else k), v]
        s, e = notes[-1][:2] if notes else (0, 0)
        return said(f[1]), options, lines, rows_of(d.src.text, s, e) if low(said(f[-2])) == ':devices' and notes else []
    options = f[2] if len(f) > 2 and isinstance(f[2], list) else []
    return said(f[1]), options, f[3:], notes[3:]


def map_rows(page, d, bits, lines, notes):
    out = []
    for n, line in enumerate(lines):
        if not isinstance(line, list) or len(line) < 2:
            page.odd(d, line)
            continue
        above, beside = notes[n][2:] if n < len(notes) else ('', '')
        if gx.is_sym(line[0], ':lines'):
            src_map = said(line[1])
            out.append(Row(f'lines of {src_map}', None, None, None, {':lines-from': line[1], ':lines-pick': line[2:]},
                           1, 0, line, above, beside))
            continue
        name, test = said(line[0]), None
        if isinstance(line[1], list) and gx.is_sym(line[1][0] if line[1] else None, ':decode'):
            mask, value = (page.value(x) or 0 for x in (line[1] + [0, 0])[1:3])
            run = 0
            while run < bits and mask >> (bits - 1 - run) & 1:
                run += 1
            size = 1 << (bits - run)   # the unbroken run of high bits is a range, the rest a test inside it
            lo, hi, rest = value & ~(size - 1), (value & ~(size - 1)) + size, line[2:]
            if mask & (size - 1):
                test = (mask, value)
        else:
            lo, size = page.value(line[1]), page.value(line[2]) if len(line) > 2 else None
            if lo is None or size is None:   # shown as it stands, and in no range
                page.odd(d, line)
            hi, rest = None if lo is None or size is None else lo + size, line[3:]
        props, left = plist(rest)
        if left:
            page.odd(d, *left)
        p = dict(props)
        count = page.value(p.pop(':count')) if ':count' in p else 1
        stride = page.value(p.pop(':stride')) if ':stride' in p else 0 if hi is None else hi - lo
        if count is None or stride is None:
            page.odd(d, line)
            count = 1
        out.append(Row(name, lo, hi, test, p, count, stride, line, above, beside))
    return out


def answers(row, way):
    """has ROW the direction WAY, ':read' or ':write'? (BL-ANSWERS-P)"""
    p = row.props
    if low(p.get(':access', '')) == (':wo' if way == ':read' else ':ro'):
        return False
    return yes(p.get(':ram')) or yes(p.get(':map')) or yes(p.get(':lines-from')) or \
        (yes(p.get(':rom')) and way == ':read') or \
        (not yes(p.get(':rom')) and (yes(p.get(':value')) or yes(p.get(way))))


def condition(row):
    """what may keep ROW from answering an address that is its own (BL-ALWAYS-P)"""
    return any(yes(row.props.get(k)) for k in (':when', ':window', ':sizes', ':limit', ':lane')) or row.test is not None


def segments(rows, space):
    """the space cut where the rows that answer change: [(lo, hi, readers, writers)] (BUS-SEGMENTS)"""
    all_ = [r._replace(lo=r.lo + i * r.stride, hi=r.hi + i * r.stride) for r in rows if r.hi is not None
            for i in range(r.count)]
    edges = sorted({0, space} | {r.lo for r in all_} | {r.hi for r in all_})
    if len(edges) > 1500:
        return []

    def chain(at, way):
        out = []
        for r in all_:
            if r.lo <= at < r.hi and answers(r, way):
                out.append(r)
                if not condition(r) and not (way == ':write' and yes(r.props.get(':also'))):
                    break
        return out
    out = []
    for lo, hi in zip(edges, edges[1:]):
        new = (chain(lo, ':read'), chain(lo, ':write'))
        same = out and [[r.name for r in c] for c in out[-1][2:]] == [[r.name for r in c] for c in new]
        if same:
            out[-1] = (out[-1][0], hi) + new
        else:
            out.append((lo, hi) + new)
    return out


def chain_text(rows, way, open_):
    """the rows that answer an access here, in their order"""
    out = ''
    for k, r in enumerate(rows):
        if k:
            out += ' and ' if way == ':write' and yes(rows[k - 1].props.get(':also')) else ', else '
        out += esc(r.name) + (' (if)' if condition(r) else '')
    last = rows[-1] if rows else None
    if last is None:
        return f'<i>{open_}</i>'
    if condition(last):
        out += f', else <i>{open_}</i>'
    return out


def bus_names(page, prefix):
    """a CPU's bus by its name: PACKAGE::NAME, the package an instruction set's"""
    m = re.match(r'isa\.([\w-]+)::?(.*)', low(prefix))
    return f'{page.book.model(page.folder, m[1])} <code>{esc(m[2])}</code>' if m else f'<code>{esc(prefix)}</code>'


# what a map's row or a CPU of its :FOR does besides at each access
AROUND = {':before': 'before an access {}', ':before-read': 'before a read {}', ':before-write': 'before a write {}',
          ':after': 'after an access {}', ':after-read': 'after a read {}', ':after-write': 'after a write {}'}


def map_facts(page, d, prefix, options, bits):
    rows, rest = [], []
    opts, left = plist(options)
    o = dict(opts)
    if left:
        rest.append(page.odd(d, *left))
    by = []
    for x in o.get(':for') or ([[prefix]] if '::' in prefix else []):
        name, words = (said(x[0]), plist(x[1:])[0]) if isinstance(x, list) else (said(x), [])
        t = bus_names(page, name)
        for k, v in words:
            say = {':bits': f'{said(v)} address bits', ':width': f'{said(v)} bits wide',
                   ':sizes': f'accesses of {", ".join(map(said, v)) if isinstance(v, list) else said(v)} bits',
                   ':translate': f'translated by {code(v)}',
                   ':none': f'refuses {code(v)}'}.get(k)
            t += ', ' + (say or (AROUND[k].format(code(v)) if k in AROUND else page.odd(d, gx.Sym(k), v)))
        by.append(t)
    rows.append(('Reached by', '<br>'.join(by)))
    old = gx.is_sym(d.f[2]) and ':bits' not in o and ':mask' not in o
    count = f', of which {code(o[":mask"])} count' if ':mask' in o else ''
    rows.append(('Address', 'as wide as its CPU has it' if old else f'{bits} bits{count}'))
    sizes = o.get(':sizes')
    rows.append(('Accesses', (f'{", ".join(map(said, sizes))} bits' if isinstance(sizes, list) else 'of any size') +
                 {':be': ', big-endian', ':le': ', little-endian'}.get(low(o.get(':order', '')), '') +
                 (f', on a bus of {said(o[":width"])} bits' if ':width' in o else '') +
                 (', read only' if low(o.get(':access', '')) == ':ro' else '')))
    if ':aligned' in o:
        rows.append(('Alignment', {
            't': 'an access is at a multiple of its size', ':even': 'no address bit 0: an access of more than a byte '
            'drops it', ':own': 'an access drops the address bits below its own size'}.get(low(o[':aligned'])) or
            page.odd(d, gx.Sym(':aligned'), o[':aligned'])))
    if ':default' in o:
        words, _ = plist(o[':default']) if isinstance(o[':default'], list) else ([], [])
        rows.append(('Where no row answers', '; '.join(f'{k[1:]}: {code(v)}' for k, v in words) or code(o[':default'])))
    if ':open' in o:
        rows.append(('Where no row answers', f'each byte reads {code(o[":open"])}, a write is lost'))
    if ':fetch' in o:
        x = o[':fetch']
        x, words = ([x], []) if not isinstance(x, list) else (x[:2], plist(x[2:])[0])
        say = {**AROUND, ':default': 'where none lies {}'}
        rows.append(('Instructions are read by', ', '.join(
            [code(x[0])] + [f'{said(n)} bits' for n in x[1:]] +
            [say[k].format(code(v)) if k in say else page.odd(d, gx.Sym(k), v) for k, v in words])))
    if ':let' in o and isinstance(o[':let'], list):
        rows.append(('Taken once an access', '<br>'.join(f'{code(x[0])}: {code(*x[1:])}' for x in o[':let'])))
    if ':stop' in o:
        rows.append(('An access made in halves', f'ends after the first where {code(o[":stop"])}'))
    if ':state' in o:
        rows.append(('State', f'{code(o[":state"])}, its window compared in place'))
    if yes(o.get(':lanes')):
        rows.append(('Lanes', 'byte-lane masks select which bytes of a word are written'))
    if ':translate' in o:
        rows.append(('Address translation', code(o[':translate'])))
    if ':none' in o:
        rows.append(('Refused accesses', code(o[':none'])))
    if ':there' in o:
        rows.append(('Present predicate', code(o[':there'])))
    kit = [f'{gx.Sym(k)} {code(o[k])}' for k in (':peek', ':rom-p', ':flat') if k in o]
    rows.append(('For the kit besides', '; '.join(kit)))
    known = {':for', ':bits', ':mask', ':sizes', ':order', ':width', ':access', ':aligned', ':default', ':open', ':let',
             ':stop', ':state', ':lanes', ':translate', ':none', ':there', ':peek', ':rom-p', ':flat', ':fetch'}
    rest += [page.odd(d, gx.Sym(k), v) for k, v in opts if k not in known]
    rows.append(('Besides', '<br>'.join(rest)))
    return facts(rows)


def row_address(r, bits):
    digits = (bits + 3) // 4
    if ':lines-from' in r.props:
        return '<i>copied</i>', ''
    if r.hi is None:
        return code(*r.lisp[1:3]), ''
    if r.test:
        mask, value = r.test
        tests = ', '.join(f'A{b}&nbsp;=&nbsp;{value >> b & 1}' for b in range(bits - 1, -1, -1) if mask >> b & 1)
        return f'{hexa(value, digits)}, wherever {tests}', f'{1 << bits - mask.bit_count()}&nbsp;addresses'
    lane = r.props.get(':lane')
    t = span(r.lo, r.hi, digits)
    if r.count > 1:
        t += f', and {r.count - 1} more, each {hexa(r.stride)} on (I = 0 to {r.count - 1})'
    if isinstance(lane, list) and len(lane) == 2:
        t += f', byte {said(lane[0])} of each {said(lane[1])}'
    return t, size_text(r.hi - r.lo)


def row_what(page, d, r):
    """what lies at a row, what an access of it does -> (text, when it answers)"""
    p, out, when = dict(r.props), [], []

    def take(k):
        return p.pop(k, None)
    if yes(p.get(':lines-from')):
        src_map = take(':lines-from')
        picks = take(':lines-pick') or []
        out.append(f'rows from map {page.link("map", said(src_map))}: ' + ', '.join(code(x) for x in picks))
    if yes(p.get(':map')):
        sub_map = take(':map')
        out.append(f'delegates to map {page.link("map", said(sub_map))}')
    for k, what in ((':ram', 'RAM'), (':rom', 'ROM')):
        if yes(p.get(k)):
            place = take(k)
            wide = ' of the wide space' if yes(take(':wide')) else ''
            out.append(f'{what}{wide} ' + (code(place) if not gx.is_sym(place, 't') else 'at its own address'))
    if yes(p.get(':value')):
        out.append(f'the register {code(take(":value"))}' +
                   (f', of which a write keeps {code(take(":store-mask"))}' if ':store-mask' in p else ''))
    fns = [p[k] for k in (':read', ':write') if yes(p.get(k)) and not gx.is_sym(p[k], ':ignored')]
    for k, what in ((':read', 'read'), (':write', 'write')):
        if yes(p.get(k)):
            v = take(k)
            if isinstance(v, gx.Sym) and not key_p(v):   # a function's name is its call
                v = [v] + [gx.Sym(x) for x in ('off', 'bytes', 'v')[:2 + (k == ':write')]]
            out.append('a write is dropped' if gx.is_sym(v, ':ignored') else f'{what}: {code(v)}')
    reached = page.book.devices_from(page.folder, fns)
    if reached:
        out.append('registers of ' + ', '.join(page.link('device', n) for n in reached))
    for k, say in ((':from', 'from {} on (the bank)'), (':mirror', 'the same {} bytes again and again'),
                   (':wraps', 'begins again after {} bytes'), (':width', '{} bits wide: a wider access is made in halves'),
                   *AROUND.items(),
                   (':peek', 'a peek gives {}'), (':flat', 'in guest memory at {}')):
        if k in p:
            v = take(k)
            out.append(say.format(code(v)) if yes(v) else say.format('nothing'))
    part = take(':part')
    if gx.is_sym(part, ':lines'):
        out.append('whole words only: the device takes all the data lines, <code>lines</code>')
    elif yes(part):
        out.append('whole words only: a narrower ' + ('read' if gx.is_sym(part, ':read') else 'access') +
                   ' takes its bytes of the word')
    if ':fetch' in p:
        out.append('instructions are read from it' if yes(take(':fetch')) else 'no instructions are read from it')
    if yes(take(':quiet')):
        out.append('a read changes nothing')
    if yes(take(':also')):
        out.append('a write goes on to the rows below too')
    share = take(':share')
    if share is not None:
        n = page.value(share)
        out.append(f'share {code(share)}' if n is None else 'rarely accessed' if n < 1000 else   # in a million
                   f'about {n / 10000:g}&nbsp;% of the accesses')
    for k, say in ((':when', 'while {}'), (':limit', 'the first {} bytes alone'), (':sizes', 'accesses of {} bits alone'),
                   (':window', 'where a register says: {} (base, bytes)')):
        if yes(p.get(k)):
            when.append(say.format(code(take(k))))
    for k in (':lane', ':access'):
        take(k)
    out += [page.odd(d, gx.Sym(k), v) for k, v in p.items() if v is not None and not null(v)]
    return '; '.join(out), '; '.join(when)


def map_section(page, d):
    prefix, options, lines, notes = map_parts(d)
    o = dict(plist(options)[0])
    if ':state' in o and ':mask' not in o and gx.is_sym(d.f[2]):   # the older form: the address is as the CPU's bus has it
        m = re.match(r'isa\.([\w-]+)::?(.*)', low(prefix))
        wide = m and page.book.tree.bus_bits(m[1], m[2])
        options = options + ([gx.Sym(':bits'), wide] if wide else [])
        o[':bits'] = wide or 32
    mask = page.value(o[':mask']) if ':mask' in o else None
    bits = page.value(o[':bits']) if ':bits' in o else mask.bit_length() if mask else 32
    rows = map_rows(page, d, bits, lines, notes)
    body, ids = [], set()
    for r in rows:
        where, size = row_address(r, bits)
        what, when = row_what(page, d, r)
        ways = ',&nbsp;'.join(w for w, k in (('read', ':read'), ('write', ':write')) if answers(r, k))
        if r.comment:
            body.append(f'<tr><td colspan="6"><i>{esc(r.comment)}</i></td></tr>')
        i = anchor('row-' + prefix, r.name)   # two rows may have one name: links go to the first
        body.append(('<tr>' if i in ids else f'<tr id="{i}">') + f'<td class="bits">{where}</td><td>{size}</td>'
                    f'<td><code>{esc(r.name)}</code></td><td>{ways}</td><td>{what}' +
                    (f'<br><i>{esc(r.beside)}</i>' if r.beside else '') + f'</td><td>{when}</td></tr>')
        ids.add(i)
    page.add(page.heading(d, 'Address map', prefix, anchor('map', prefix)) +
             map_facts(page, d, prefix, options, bits) +
             '<p>The first row answers that has the address and the direction, and whose condition holds.</p>'
             '<table class="fields"><tr><th>Address</th><th>Size</th><th>Name</th><th>Access</th><th>What lies there</th>'
             '<th>When</th></tr>', '</table>', body)
    segs = segments(rows, 1 << bits)
    plain = all(len(a) < 2 and len(b) < 2 for _, _, a, b in segs) and [r.lo or 0 for r in rows] == sorted(r.lo or 0 for r in rows)
    if len(segs) > 1 and not plain:
        digits = (bits + 3) // 4
        page.add(f'<h4>{esc(prefix)} by address</h4><p>Who answers where, in the order in which they are asked; '
                 '(if): only while its condition holds.</p><table class="fields"><tr><th>Address</th><th>Size</th>'
                 '<th>A read</th><th>A write</th></tr>', '</table>', [
                     f'<tr><td class="bits">{span(lo, hi, digits)}</td>'
                     f'<td>{size_text(hi - lo)}</td><td>{chain_text(a, ":read", "nobody")}</td>'
                     f'<td>{chain_text(b, ":write", "nobody")}</td></tr>' for lo, hi, a, b in segs])
    return len(rows)


# ---- the devices ------------------------------------------------------------------------------------------------

Field = collections.namedtuple('Field', 'name low width kind arg both')
REG_WORDS = {':reset', ':var', ':place', ':when', ':sizes', ':keep', ':access', ':ones', ':slot', ':fields', ':read',
             ':read-acts', ':moves', ':write', ':replaces'}


class Device:
    def __init__(self, d):
        self.d, self.name = d, d.name
        opts, self.left = plist(d.f[2:])
        self.options = dict(opts)
        self.regs, self.access, self.windows = [], None, []

    def accessors(self):
        """the names of the functions that reach its registers -> what each is"""
        words = dict(plist(self.access.f[2:])[0]) if self.access else {}
        out = {low(said(words.get(':read', gx.Sym(self.name + '-read')))),
               low(said(words.get(':write', gx.Sym(self.name + '-write'))))}
        parts = words.get(':parts')
        return out | ({low(said(x)) for x in parts} if isinstance(parts, list) else set())


def devices(folder):
    """FOLDER's devices, each with its registers. A name declared again is another device from there on, as in xspe: the
    second is NAME (2) here"""
    out, now = {}, {}
    for d in folder.of(*sorted(DEVICE)):
        name = low(d.name)
        if d.head == 'defdevice':
            dev = now[name] = Device(d)
            n = sum(x.name == d.name for x in out.values())
            d.name += f' ({n + 1})' if n else ''
            out[low(d.name)] = dev
            continue
        if d.head == 'define-quiet-reads':
            for w in d.f[2:]:
                if isinstance(w, list) and len(w) == 3 and low(said(w[0])) in now:
                    now[low(said(w[0]))].windows.append((w, d))
            continue
        dev = now.get(name)
        if dev is None:
            continue   # Book.write lists it as a stray
        d.name = dev.d.name
        if d.head == 'defdevreg':
            dev.regs.append(d)
        elif d.head == 'define-device-access':
            dev.access = d
    return out


def field_of(page, d, x):
    name, lo, width, kind, arg, both = (list(x) + [None] * 6)[:6]
    width = 1 if width is None else page.value(width)
    kind = None if kind is None or null(kind) else low(kind)
    if page.value(lo) is None or width is None:
        page.odd(d, x)
        return None
    return Field(said(name), page.value(lo), width, kind, arg, both)


def field_ways(page, d, f):
    """what a read of the field F gives, and what a write of it does"""
    bits = gx.bits_text
    a = page.value(f.arg) if f.kind in (':clear-by', ':clear-set') else None
    if f.kind is None:
        return 'what was written', 'stored'
    if f.kind == ':clear-by' and a is not None:
        return 'what the device set', f'a 1 at bit {bits(a, a + f.width - 1)} clears it'
    if f.kind == ':clear-set' and a is not None:
        each = '' if f.width == 1 else ', two bits for each one'
        both = 'it stays' if f.both is not None and gx.is_sym(f.both, ':keep') else 'it is set'
        return 'the bit', (f'a 1 at bit {a} clears it, at bit {a + 1} sets it' if f.width == 1 else
                           f'at bits {bits(a, a + 2 * f.width - 1)}{each}: a 1 at the lower clears it, at the upper '
                           'sets it') + f'; both 1: {both}'
    if f.kind == ':is':
        return code(f.arg), 'nothing'
    if f.kind == ':act':
        forms = f.arg if isinstance(f.arg, list) and f.arg and isinstance(f.arg[0], list) else [f.arg]
        return 'not this field', 'a 1 does ' + code(*forms)
    says = {':ro': 'nothing', ':w1c': 'a 1 clears the bit', ':w1s': 'a 1 sets the bit',
            ':w1t': 'a 1 turns the bit over', ':w0c': 'a 0 clears the bit, a 1 leaves it'}
    if f.kind in says:
        return 'what the device set', says[f.kind]
    return page.odd(d, gx.Sym(f.kind), *([f.arg] if f.arg is not None else [])), ''


def field_blocks(page, d, reg, fields, width):
    """a register's bits: its diagram as it is read and, where that is another one, as it is written; its fields"""
    def draw(cells):
        enc = gx.field_enc(width, cells)
        return gx.diagram(enc) if enc and cells else ''
    read = [(f.name, f.low, f.width) for f in fields if f.kind != ':act']
    write = []
    for f in fields:
        a = page.value(f.arg) if f.kind in (':clear-by', ':clear-set') else None
        if f.kind == ':clear-by' and a is not None:
            write.append((f'clear {f.name}', a, f.width))
        elif f.kind == ':clear-set' and a is not None:
            write += [(f'clear {f.name}', a, 1), (f'set {f.name}', a + 1, 1)] if f.width == 1 else [
                (f'clear, set {f.name}', a, 2 * f.width)]
        elif f.kind not in (':ro', ':is'):
            write.append((f.name, f.low, f.width))
    r, w = draw(read), draw(write)
    if len(fields) == 1 and fields[0].width == width:
        r = w = ''
    pics = r if set(read) == set(write) else (f'<p>Read:</p>{r}' if r else '') + (f'<p>Written:</p>{w}' if w else '')
    rows = ''
    for f in sorted(fields, key=lambda f: -f.low):
        a, b = field_ways(page, d, f)
        rows += (f'<tr><td class="bits">{gx.bits_text(f.low, f.low + f.width - 1)}</td><td><code>{esc(f.name)}</code></td>'
                 f'<td>{a}</td><td>{b}</td></tr>')
    return (f'<h5 id="{anchor("reg-" + d.name, reg)}">{esc(reg)}</h5>{pics}'
            f'<table class="fields"><tr><th>Bits</th><th>Field</th><th>A read gives</th><th>A write</th></tr>{rows}</table>')


def reg_offset(page, d, at, unit, digits):
    """where a register is: OFFSET, or (OFFSET :count N :stride S), N and S lists for rows of rows"""
    if not isinstance(at, list) or gx.is_sym(at[0] if at else None, '#.'):
        v = page.value(at)
        return (code(at) if v is None else hexa(v, digits)), v
    base = page.value(at[0])
    words, left = plist(at[1:])
    w = dict(words)
    count, stride = w.pop(':count', 1), w.pop(':stride', unit)
    odd = [page.odd(d, gx.Sym(k), v) for k, v in w.items()] + ([page.odd(d, *left)] if left else [])
    counts = [page.value(x) for x in (count if isinstance(count, list) else [count])]
    strides = [page.value(x) for x in (stride if isinstance(stride, list) else [stride])]
    if base is None or None in counts + strides or len(counts) != len(strides):
        return code(at), base
    if counts == [1]:
        return hexa(base, digits) + ''.join(odd), base
    if len(counts) == 1 and counts[0] <= 4:
        t = ', '.join(hexa(base + k * strides[0], digits) for k in range(counts[0]))
    else:
        last = base + sum((n - 1) * s for n, s in zip(counts, strides))
        by = ' and '.join(f'{n}, {hexa(s)} apart' for n, s in zip(counts, strides))
        t = f'{span(base, last + 1, digits)} ({by})'
    return t + ''.join(odd), base


def reg_row(page, dev, d, width, unit, digits):
    """a register's row of its device's table -> (offset, html, its fields' block or '')"""
    f = d.f
    words, left = plist(f[4:])
    p = dict(words)
    name = low(said(f[2]))
    where, base = reg_offset(page, d, f[3], unit, digits)
    fields = [x for x in (field_of(page, d, x) for x in p[':fields']) if x] if isinstance(p.get(':fields'), list) else []
    access = low(p.get(':access', ':rw'))
    ways = {':rw': 'read,&nbsp;write', ':ro': 'read', ':wo': 'write'}.get(access) or page.odd(d, p[':access'])
    if access == ':ro' and yes(p.get(':write')):
        ways = 'read; a write acts'
    whole = (1 << width) - 1
    if access == ':ro':
        kept = ''
    elif fields:
        home = page.book.tree.folders[page.book.tree.owner(d.src.rel)]   # an included device's may be another folder's
        kept = f'<a href="{page.book.href(page.folder, home, "reg-" + d.name, name)}">fields</a>'
    elif ':keep' in p:
        v = page.value(p[':keep'])
        kept = code(p[':keep']) if v is None else ranges(v & whole) or 'none'
    else:
        kept = gx.bits_text(0, width - 1)
    slot = kept not in ('', 'none') or yes(p.get(':place')) or yes(p.get(':slot')) or \
        any(x.kind in (':ro', ':w1c', ':w1s', ':w1t', ':w0c', ':clear-by', ':clear-set') for x in fields) or \
        (access == ':ro' and ':read' not in p and not fields)
    reset = page.number(p[':reset']) if ':reset' in p else hexa(0) if slot and ':place' not in p else ''
    out = []
    if yes(p.get(':when')):
        out.append(f'there only while {code(p[":when"])}')
    if yes(p.get(':sizes')):
        out.append(f'accesses of {", ".join(map(said, p[":sizes"]))} bytes alone')
    if ':read' in p:
        out.append(f'a read gives {code(p[":read"])}' +
                   (', and changes something' if yes(p.get(':read-acts')) else ''))
    if yes(p.get(':moves')):
        out.append('moves with time alone')
    if yes(p.get(':write')):
        forms = p[':write'] if isinstance(p[':write'], list) and isinstance(p[':write'][0], list) else [p[':write']]
        out.append(f'a write does {code(*forms)}')
    if ':ones' in p:
        v = page.value(p[':ones'])
        out.append(f'bits {ranges(v)} read 1' if v else f'the bits of {code(p[":ones"])} read 1')
    if yes(p.get(':place')):
        out.append(f'kept in {code(p[":place"])}')
    elif yes(p.get(':var')):
        out.append(f'kept in {code(p[":var"])}')
    if yes(p.get(':replaces')):
        out.append('in the place of the included one')
    out += [page.odd(d, gx.Sym(k), v) for k, v in words if k not in REG_WORDS]
    if left:
        out.append(page.odd(d, *left))
    note = f'<tr><td colspan="6"><i>{esc(d.note)}</i></td></tr>' if d.note else ''
    row = (f'{note}<tr><td class="bits">{where}</td><td><a class="src" href="{page.book.pages.src(d.src.rel, d.line)}">'
           f'<code>{esc(name)}</code></a></td><td>{ways}</td><td>{reset}</td><td class="bits">{kept}</td>'
           f'<td>{"; ".join(out)}' + (f'<br><i>{esc(d.beside)}</i>' if d.beside else '') + '</td></tr>')
    return base if base is not None else 1 << 64, row, field_blocks(page, d, name, fields, width) if fields else ''


def device_facts(page, dev, width, size):
    d, o = dev.d, dev.options
    rows = [('Window', 'an offset is the address' if size == 1 << 32 else size_text(size) if size else ''),
            ('Registers', f'{width} bits wide' + {':be': ', big-endian', ':le': ', little-endian'}.get(
                low(o.get(':order', '')), '') + (', each a port of its own' if yes(o.get(':ports')) else '')),
            ]
    ways = page.book.rows_to(page.folder, dev)
    at = [f'<a href="{page.book.href(page.folder, f, "row-" + m, r)}"><code>{esc(r)}</code></a> of ' +
          f'{esc(m)}{"" if f is page.folder else " (" + esc(f.out) + ")"}' for f, m, r in ways]
    rows.append(('Reached from', ', '.join(at)))
    rows.append(('Lies at', '; '.join(f'{page.number(w[1])}, over {size_text(page.value(w[2]) or 0)}'
                                      for w, _ in dev.windows)))
    if ':include' in o:
        rows.append(('Has also', f'the registers of {page.link("device", said(o[":include"]))}'))
    if yes(o.get(':lanes')):
        rows.append(('Lanes', 'a write names the bits that it writes' +
                     (', a read those that it asks for' if gx.is_sym(o[':lanes'], ':both') else '')))
    if yes(o.get(':aligned')):
        rows.append(('Alignment', 'a word at an offset inside another has no register'))
    rest = [f'reads {code(o[":rest"])}' + (', which moves with time' if yes(o.get(':rest-moves')) else '')
            if ':rest' in o else 'reads 0']
    if yes(o.get(':rest-write')):
        rest.append(f'a write does {code(*o[":rest-write"])}')
    rows.append(('An offset without a register', '; '.join(rest)))
    if ':state' in o and isinstance(o[':state'], list):
        rows.append(('Kept in', f'the structure {code(o[":state"][0])}'))
    if ':with' in o:
        rows.append(('Takes besides', code(o[':with'])))
    known = {':size', ':width', ':order', ':lanes', ':ports', ':aligned', ':with', ':state', ':include', ':rest',
             ':rest-write', ':rest-moves'}
    odd = [page.odd(d, gx.Sym(k), v) for k, v in o.items() if k not in known] + ([page.odd(d, *dev.left)] if dev.left else [])
    rows.append(('Besides', '<br>'.join(odd)))
    return facts(rows)


def device_section(page, dev):
    d, o = dev.d, dev.options
    width = page.value(o.get(':width', 32)) or 32
    size = page.value(o.get(':size'))
    unit = 1 if yes(o.get(':ports')) else width // 8
    top = [reg.f[3] for reg in dev.regs]
    most = max([page.value(x[0] if isinstance(x, list) and not gx.is_sym(x[0], '#.') else x) or 0 for x in top] + [0])
    digits = max(2, (most.bit_length() + 3) // 4)
    rows = [reg_row(page, dev, r, width, unit, digits) for r in dev.regs]
    own = {low(said(r.f[2])) for r in dev.regs}
    up = page.book.device(page.folder, said(o[':include'])) if ':include' in o else None
    if up:   # a derived device has the other's registers, but for those that it replaces
        for r in up.regs:
            if low(said(r.f[2])) not in own:
                rows.append(reg_row(page, up, r, width, unit, digits)[:2] + ('',))
    rows.sort(key=lambda x: x[0])
    page.add(page.heading(d, 'Device', d.name, anchor('device', d.name)) + device_facts(page, dev, width, size) +
             f'<h4>Registers of {esc(d.name)}</h4>'
             '<table class="fields"><tr><th>Offset</th><th>Register</th><th>Access</th><th>Reset</th>'
             '<th>Bits written</th><th>What</th></tr>', '</table>', [r[1] for r in rows])
    page.add('', '', [r[2] for r in rows if r[2]])
    return len(dev.regs)


# ---- commands -----------------------------------------------------------------------------------------------------

def command_items(page, d, then, answered):
    """the rows of a command's :then: which items after the command, and what each does"""
    out, at = [], 1

    def does(forms):
        if not answered:
            return 'does ' + code(*forms) if forms else ''
        what = 'answers ' + code(forms[-1]) if forms else 'answers nothing'
        return ('does ' + code(*forms[:-1]) + ', ' if len(forms) > 1 else '') + what
    for x in then:
        h = low(x[0]) if isinstance(x, list) and x and key_p(x[0]) else ''
        if h == ':times':
            n = page.value(x[1])
            if gx.is_sym(x[1], 't'):
                where, at = (f'{at}' if at else 'then') + ' and all after', None
            elif n is not None and at:
                where, at = f'{at} to {at + n - 1}', at + n
            else:
                where, at = f'the next {code(x[1])}', None
            out.append((where, does(x[2:])))
        elif h == ':end':
            out.append(('after the last', does(x[1:])))
        elif h:
            out.append(('', page.odd(d, x)))
        else:
            forms = [x] if not isinstance(x, list) or not x or not isinstance(x[0], list) else x
            out.append((str(at) if at else 'the next', does(forms)))
            at = at + 1 if at else None
    return ''.join(f'<tr><td>{a}</td><td>{b}</td></tr>' for a, b in out)


def commands_section(page, d):
    folder = page.folder
    f, name = d.f, d.name
    words, left = plist(f[2:])
    o = dict(words)
    width = page.value(o.get(':width', 32)) or 32
    answered = yes(o.get(':answers'))
    labels = ((':items', 'Items kept in'), (':word', 'The command kept in'), (':left', 'Items to come'), (':at', 'The next item'),
              (':step', 'Where in a command'), (':state', 'State'), (':with', 'Takes besides'), (':item', 'An item is called'),
              (':begin', 'Before each command'), (':done', 'After its last item'), (':unknown', 'An unknown command'))
    rows = [('An item', f'{width} bits' + {':be': ', the high part first', ':le': ', the low part first'}.get(
        low(o.get(':order', '')), '')),
            ('Answers', f'{code(o[":answers"])}, one to each item' +
             (f', and {code(o[":more"])} more while the command goes on' if ':more' in o else '') if answered else '')]
    rows += [(t, code(o[k])) for k, t in labels if k in o]
    known = {k for k, _ in labels} | {':width', ':order', ':answers', ':more', ':doc'}
    rows.append(('Besides', '<br>'.join([page.odd(d, gx.Sym(k), v) for k, v in words if k not in known] +
                                        ([page.odd(d, *left)] if left else []))))
    page.text(page.heading(d, 'Commands of', name, anchor('commands', name)) +
              (f'<p>{esc(o[":doc"])}</p>' if ':doc' in o else '') + facts(rows))
    cmds = [c for c in folder.of('definsn') if low(c.name) == low(name)]
    table, details = [], []
    for c in cmds:
        cname, enc_s = said(c.f[2]), c.f[3] if len(c.f) > 3 else ''
        opts = [x for x in c.f[4:] if isinstance(x, list) and x and key_p(x[0])]
        body = [x for x in c.f[4:] if x not in opts and not isinstance(x, gx.Str)]
        op = {low(x[0]): x[1:] for x in opts}
        enc = gx.parse_encoding(enc_s) if isinstance(enc_s, gx.Str) else None
        first = {b - (enc.width - width): v for b, v in enc.bits.items() if b >= enc.width - width} if enc else {}
        opcode = code(enc_s)
        if enc and len(first) == width:
            opcode = f'<code>{hexa(sum(int(v) << b for b, v in first.items()), (width + 3) // 4)}</code>'
        doc = ' '.join(str(x) for x in op.get(':doc', []))
        what = [esc(doc)] if doc else []
        if ':when' in op:
            what.append(f'there only while {code(*op[":when"])}')
        if body:
            what.append('does ' + code(*body))
        what += [page.odd(c, x) for x in opts if low(x[0]) not in (':doc', ':asm', ':when', ':takes', ':then')]
        if c.note:
            what.append(f'<i>{esc(c.note)}</i>')
        more = ''
        if ':takes' in op:
            more = code(*op[':takes']) + ' items'
        elif enc and enc.width > width:
            more = f'{enc.width // width - 1} items'
        then = command_items(page, c, op.get(':then', []), answered)
        fields = enc and enc.fields
        if then:
            more = (more + ', ' if more else '') + f'<a href="{page.book.href(folder, folder, "command-" + name, cname)}">each</a>'
        if then or fields:
            details.append(f'<h5 id="{anchor("command-" + name, cname)}">{esc(cname)}</h5>' + (gx.diagram(enc) if fields else '') +
                           (f'<table class="fields"><tr><th>Item</th><th>What</th></tr>{then}</table>' if then else ''))
        table.append(f'<tr><td>{opcode}</td><td><a class="src" href="{page.book.pages.src(c.src.rel, c.line)}">'
                     f'<code>{esc(cname)}</code></a></td><td>{"; ".join(what)}</td><td>{more or "none"}</td></tr>')
    made = [c for c in folder.of('define-commands') if low(c.name) == low(name)]
    for c in made:
        page.text(words_table(page, c, c.f[2:], [(':run', 'A command is run by'), (':takes', 'Its items are counted by'),
                                                (':item', 'An item is taken by'), (':take', 'The stream is taken by'),
                                                (':release', 'Released by')]))
    page.add(f'<h4>Codes of {esc(name)}</h4>'
             '<table class="fields"><tr><th>Code</th><th>Command</th><th>What</th><th>Items after it</th></tr>',
             '</table>', table)
    page.add('', '', details)
    return len(cmds)


# ---- sound ----------------------------------------------------------------------------------------------------------

# a voice's lines in words: {N} the Nth thing after the word; what a line has besides stands behind it as it is. A key of
# two words is the line whose second thing is the second word
VOICE = {
    ':while': 'the clock passes while {0}',
    ':while :silent': 'the clock passes while {0}, else the voice gives 0',
    ':from': 'its clock is, by the first condition that holds,',
    ':held': 'while {0}, {1} is {2} and the clock stops',
    ':every :down': 'one clock in {0} passes; {2} counts them down',
    ':every :through': 'one clock in ({0} + 1) passes; {2} counts them down to 0',
    ':every :up': 'one clock in {0} passes; {2} counts them up',
    ':every :match': 'one clock in ({0} + 1) passes; {2}, of {3} bits, counts them up',
    ':every :by': '{3} goes up by {2}; as often as it reaches {0}, a clock passes',
    ':every :less': '{3} goes down by {2}; below 0 a clock passes and {0} is added',
    ':every :at': 'a clock passes at the time {2}, until {3}, and the next one {0} later',
    ':toggle': '{0} turns over',
    ':toggle :rising': '{0} turns over, and the clock passes when it becomes 1',
    ':toggle :falling': '{0} turns over, and the clock passes when it becomes 0',
    ':shift :right': '{0}, of {2} bits, shifts right, and {3} comes in at the top',
    ':shift :left': '{0}, of {2} bits, shifts left, and {3} comes in at the bottom',
    ':add': '{1} is added to the phase {0} of {2} bits',
    ':ramp': '{0} goes a step from {1} to {2}',
    ':choose': '{0} is fed, by the first condition that holds, from',
    ':fm': '{0} is what the operators {1} give',
    ':call': '{0} is what {1} gives',
    ':sample': '{1} brings the next sample into {0}',
    ':envelope': 'the envelope, by its phase {0}:',
    ':lasts': '{0} goes down by one, and at 0 {1} becomes 0',
    ':set': '{0} takes {1}',
    ':let': 'with',
    ':branch': 'on a branch:',
    ':pulse': 'a pulse on {0} for the voices after it',
    ':keep': '{0} is the level now, for a mixer',
    ':send': 'sends {1} to {0}',
    ':and': '{0} is the bitwise AND of',
    ':gain': 'gain by {0}',
    ':reflect': 'reverb reflection into {0}',
    ':taps': 'reverb comb taps into {0}',
    ':allpass': 'reverb allpass on {0} with gain {1}',
    ':do': 'the rest of the chip: {0}',
    ':square': 'level: {1} while {0}, else its negative',
    ':on-off': 'level: {1} while {0}, else 0',
    ':wave': 'level: the sample {0} times {1}',
    ':level': 'level: {0}',
}
LEVELS = {':square': 'square', ':on-off': 'on and off', ':wave': 'wave', ':level': 'DAC'}


def voice_line(page, d, line):
    if not isinstance(line, list) or not line or not key_p(line[0]):
        return page.odd(d, line)
    word, args = low(line[0]), line[1:]
    second = low(args[1]) if len(args) > 1 and key_p(args[1]) else ''
    say = VOICE.get(f'{word} {second}') or VOICE.get(word)
    if say is None:
        return page.odd(d, line)
    if word == ':branch':
        return say + '<ul>' + ''.join(f'<li>{voice_line(page, d, x)}</li>' for x in args) + '</ul>'
    used = {int(n) for n in re.findall(r'{(\d)}', say)} | ({1} if f'{word} {second}' in VOICE else set())
    out = re.sub(r'{(\d)}', lambda m: code(args[int(m[1])]) if int(m[1]) < len(args) else '?', say)
    rest = [x for k, x in enumerate(args) if k not in used]
    return out + (' ' + code(*rest) if rest else '')


def voice_kind(lines):
    """a voice's kind, by its level's line, and what its lines feed it from"""
    words = [head2(x) for x in flat_lines(lines)]
    kind = next((LEVELS[w] for w in words if w in LEVELS), 'no level of its own')
    more = [t for w, t in ((':shift', 'a shift register (noise)'), (':fm', 'FM operators'), (':sample', 'samples'),
                           (':ramp', 'a ramp'), (':envelope', 'an envelope'), (':choose', 'one of several waves')) if w in words]
    return kind + (', of ' + ' and '.join(more) if more else '')


def flat_lines(lines):
    """a voice's lines, a branch's among them"""
    return [x for line in lines for x in ([line] + (line[1:] if head2(line) == ':branch' else []))]


def voice_numbers(lines):
    """(how many of its clocks a period is, its level) as the lines say them, for the table of a chip's voices"""
    periods, levels = [], []
    for x in flat_lines(lines):
        way = low(x[2]) if head2(x) == ':every' and len(x) > 2 else ''
        if way in (':down', ':up'):
            periods.append(code(x[1]))
        elif way in (':through', ':match'):
            periods.append(f'{code(x[1])} + 1')
        elif way in (':by', ':less') and len(x) > 3:
            periods.append(f'{code(x[1])} / {code(x[3])}')
        elif way == ':at':
            periods.append(f'{code(x[1])} of time')
        elif head2(x) in LEVELS:
            n = 1 if head2(x) == ':level' else 2
            levels.append(', '.join(code(y) for y in x[n:n + 2] if not key_p(y)))
    return '<br>'.join(periods), '<br>'.join(levels)


def head2(x):
    return low(x[0]) if isinstance(x, list) and x and isinstance(x[0], gx.Sym) else ''


def voice_section(page, d):
    f = d.f
    index = f[2] if len(f) > 2 else []
    lines = [x for x in f[3:]]
    n = page.value(index[1]) if isinstance(index, list) and len(index) == 2 else None
    alike = f', {n} alike' if n else f', {code(index[1])} alike' if isinstance(index, list) and len(index) == 2 else ''
    notes = d.rows()[3:]
    items = []
    for k, line in enumerate(lines):
        above, beside = notes[k][2:] if k < len(notes) else ('', '')
        note = ' '.join(x for x in (above, beside) if x)
        items.append(f'<li>{voice_line(page, d, line)}' + (f' <i>({esc(note)})</i>' if note else '') + '</li>')
    page.add(page.heading(d, 'Voice', d.name, anchor('voice', d.name)) +
             f'<p>{esc(voice_kind(lines)[0].upper() + voice_kind(lines)[1:])}{alike}' +
             (f'; {code(index[0])} is the number of the voice' if alike else '') +
             (f'. <i>{esc(d.beside)}</i>' if d.beside else '.') +
             ' At each clock, first to last:</p><ol>', '</ol>', items)


def words_table(page, d, items, labels, pairs=True):
    """a form's words by their LABELS [(word, label)]: a plist, or clauses (:word x ...); one that is not known is
    shown as it stands"""
    rows, names = [], dict(labels)
    for k, args in ([(k, [v]) for k, v in plist(items)[0]] if pairs else
                    [(head2(x), x[1:]) if head2(x).startswith(':') else ('', [x]) for x in items]):
        if k in names:
            say = names[k]
            rows.append((say, 'yes' if not args or args == [gx.Sym('t')] else code(*args)) if isinstance(say, str) else say(args))
        elif k or args:
            rows.append(('Besides', page.odd(d, *([gx.Sym(k)] if k else []), *args)))
    left = plist(items)[1] if pairs else []
    if left:
        rows.append(('Besides', page.odd(d, *left)))
    return facts(rows)


def chip_section(page, d):
    def voices(args):
        out = []
        for v in args[0] if isinstance(args[0], list) else []:
            if isinstance(v, list):
                out.append(f'{code(v[0], v[1])} ({", ".join(page.link("voice", said(x)) for x in v[2:])})')
            else:
                out.append(page.link('voice', said(v)))
        return 'Voices', ', '.join(out)

    def names(x):
        return [n for y in x for n in (names(y[2:]) if isinstance(y, list) else [low(said(y))])]
    given = dict(plist(d.f[2:])[0]).get(':voices')
    known = {v.name: v.f for v in page.folder.of('defvoice')}
    rows = ''
    for n in names(given) if isinstance(given, list) else ():
        if n in known:
            f = known[n]
            period, amp = voice_numbers(f[3:])
            alike = code(f[2][1]) if isinstance(f[2], list) and len(f[2]) == 2 else '<code>1</code>'
            rows += (f'<tr><td>{page.link("voice", n)}</td><td>{alike}</td><td>{esc(voice_kind(f[3:]))}</td><td>{period}</td>'
                     f'<td>{amp}</td></tr>')

    def level(args):
        a = args[0] if isinstance(args[0], list) else [args[0]]
        return 'Gives', (f'one level, {code(a[0])}' if len(a) == 1 else f'left {code(a[0])}, right {code(*a[1:])}')
    page.text(page.heading(d, 'Sound chip', d.name, anchor('chip', d.name)) + words_table(page, d, d.f[2:], [
        (':divider', 'Input clocks a step'), (':reset', 'A reset'), (':step', 'A step'), (':out', level),
        (':voices', voices), (':gate', 'Sounds while'), (':latch', 'The sum is taken into'), (':shift', 'The sum shifted by'),
        (':clip', 'and held within, bits')]) + (
            f'<h4>Voices of {esc(d.name)}</h4><table class="fields"><tr><th>Voice</th><th>How many</th><th>Kind</th>'
            f'<th>Period, in its clocks</th><th>Level</th></tr>{rows}</table>' if rows else ''))


def voice_said(page, x):
    """a voice by its name, or (NAME N), one of several alike"""
    return page.link('voice', low(said(x[0]))) + f' number {code(*x[1:])}' if isinstance(x, list) and x else \
        page.link('voice', low(said(x)))


def voices_section(page, d):
    names = d.f[2] if len(d.f) > 2 and isinstance(d.f[2], list) else []
    page.text(page.heading(d, 'Voices together,', d.name, anchor('voices', d.name)) +
              f'<p>A clock of each, in this order: {", ".join(voice_said(page, x) for x in names)}.</p>' +
              words_table(page, d, d.f[3:], [(':args', 'Takes')]))


def fm_section(page, d):
    f = d.f
    page.text(page.heading(d, 'FM operators', d.name, anchor('fm', d.name)) + f'<p>Channels and operators: {code(f[2])}.</p>' +
              words_table(page, d, f[3:], [
                  (':algorithm', 'How they are connected'), (':feedback', 'Operator 0 on itself'), (':phase', 'Phase, step, shift'),
                  (':wave', 'Waveform'), (':level', 'Level, envelope, silent from'), (':envelope', 'Envelope'),
                  (':envelope-while', 'Envelope steps while'), (':gate', 'Gate')], pairs=False))


def machine_sound_section(page, d):
    f = d.f
    c = {head2(x): x[1:] for x in f[2:] if isinstance(x, list)}
    clock = page.value(c[':clock'][0]) if c.get(':clock') else None
    lines = c.get(':clock') and gx.is_sym(c[':clock'][0], ':line')
    rate = c.get(':frames')
    rows = [('Clock', ('the lines of the picture' if lines else page.hertz(c[':clock'][0])) + ''.join(
        f'; {page.hertz(x[1])} while {code(x[0])}' if isinstance(x, list) and len(x) == 2 else '; ' + code(x)
        for x in c[':clock'][1:]) if c.get(':clock') else ''),
            ('Frames for the host', ((f'{said(rate[0])} a second' if not gx.is_sym(rate[0], ':step') else 'one a step') + (
                ', taken at the steps of ' + code(rate[2]) if len(rate) > 2 else '')) if rate else ''),
            ('Mix', (', '.join(code(x) for x in c[':mix'])) if c.get(':mix') else ''),
            ('The level that is 1.0 for the host', code(*c[':full']) if c.get(':full') else ''),
            ('A power-on besides', code(*c[':power-on']) if c.get(':power-on') else ''),
            ('One clock at a time by', code(*c[':tick']) if c.get(':tick') else '')]
    known = {':clock', ':frames', ':mix', ':full', ':power-on', ':tick', ':chips'}
    if d.head == 'define-sound-out':
        known = {':rate', ':full'}
        rows.append(('Samples a second', code(*c[':rate']) if c.get(':rate') else ''))
    rows.append(('Besides', '<br>'.join(page.odd(d, x) for x in f[2:] if head2(x) not in known)))
    chips = []
    for x in c.get(':chips', []):
        name, rest = said(x[0]), x[1:]
        chip, words = ('', rest) if rest and key_p(rest[0]) else (said(rest[0]) if rest else '', rest[1:])
        w, left = plist(words)
        w = dict(w)
        clk, src = clock, 'the machine\'s'
        if ':div' in w:
            n = page.value(w[':div'])
            clk, src = (clk / n if clk and n else None), f'the machine\'s / {said(w.pop(":div"))}'
        elif ':hz' in w:
            clk, src = page.value(w[':hz']), page.hertz(w.pop(':hz')) + ', its own'
        steps = None
        for k, say in ((':every', 'a step every {} of the machine\'s clocks'),
                       (':per', '{} steps a line' if lines else '{} steps for each of the machine\'s clocks')):
            if k in w:
                n = page.value(w[k])
                steps = clock and n and (clock / n if k == ':every' else clock * n)
                src = say.format(said(w.pop(k)))
                clk = None
        if ':with' in w:
            v = w.pop(':with')
            src, clk = 'a step before each frame' if gx.is_sym(v, ':frame') else page.odd(d, gx.Sym(':with'), v), None
        found = page.book.find(page.folder, 'chip', chip) if chip else None
        cd = next((y for y in found.of('defsoundchip') if low(y.name) == low(chip)), None) if found else None
        div = page.value(dict(plist(cd.f[2:])[0]).get(':divider', 1)) if cd else None
        if clk and div:
            steps = clk / div
        what = page.link('chip', chip) if chip else 'no chip: ' + (
            f'the voice {page.link("voice", said(w.pop(":voice")))}' if ':voice' in w else
            f'the level {code(w.pop(":level"))}' if ':level' in w else '')
        more = [page.odd(d, gx.Sym(k), v) for k, v in w.items()] + ([page.odd(d, *left)] if left else [])
        chips.append(f'<tr><td><code>{esc(name)}</code></td><td>{what}{" ".join(more)}</td><td>{src if chip else "the frames"}</td>'
                     f'<td>{f"{steps:,.0f}" if steps else ""}</td></tr>')
    page.text(page.heading(d, 'Sound of the machine,' if d.head == 'define-machine-sound' else 'Sound out,', d.name,
                           anchor('sound', d.name)) + facts(rows) +
              ('<h4>What sounds</h4>'
               '<table class="fields"><tr><th>Name</th><th>What</th><th>Clock</th><th>Steps a second</th></tr>' +
               ''.join(chips) + '</table>' if chips else ''))


# ---- the picture ------------------------------------------------------------------------------------------------------

LAYER = [(':when', 'Shown while'), (':at', 'Its place at the dot'), (':cell', 'Cell'), (':shows', 'Has a colour where'),
         (':colour', 'Colour'), (':rank', 'Rank (the least is in front)'),
         (':end', 'The table ends where'), (':skip', 'No sprite where'),
         (':next', 'The next sprite'), (':size', 'Size'), (':row', 'Its row on the line'), (':most', 'At most on a line'),
         (':order', 'Order on the line'), (':meet', 'Two meet'),
         (':carry', 'Carried from sprite to sprite'), (':tell', 'Tells the machine'),
         (':left', 'Begins at the dot'), (':around', 'Dots are counted round'),
         (':dot', 'Its dot'), (':drawn', 'Its colour is seen where'),
         (':along', lambda a: ('Goes along the table',
                               f'{code(a[0])}, 0 to {said(a[1])}: 0 before the first entry, then at each {code(a[2])}')
                    if len(a) == 3 else ('Goes along the table', code(*a))),
         (':value', 'A value for the mix')]


def lets(items):
    return '<br>'.join(f'{code(x[0])} = {code(*x[1:])}' if isinstance(x, list) and x else code(x) for x in items)


def layers_section(page, d):
    f = d.f
    doc = str(f[2]) if len(f) > 2 and isinstance(f[2], gx.Str) else ''
    items = f[3:] if doc else f[2:]
    parts = [x for x in items if head2(x) in (':layer', ':sprites')]

    def size(args):
        return 'Size', f'{said(args[0])} x {said(args[1])} dots' if len(args) == 2 else code(*args)

    def memory(what):
        return lambda a: (what, f'{code(a[0])}, {said(a[1])} words of {said(a[2])} bits' if len(a) == 3 else code(*a))

    def many(args):
        return 'Names', lets(args)
    def beam(args):
        return 'What the clocked part gives at each dot', ', '.join(
            f'{code(x[0])} 0 to {said(x[1])}' if isinstance(x, list) and len(x) == 2 else code(x) for x in args[1:]) + (
                f'; the registers may change {said(args[0])} times in a line' if args else '')

    def pairs(args):
        return 'Two at one dot', f'{code(args[0])}, while {code(args[1])}: ' + ', '.join(
            f'{n}&nbsp;{code(x)}' for n, x in enumerate(args[2:]) if not null(x)) if len(args) > 2 else code(*args)
    page.text(page.heading(d, 'Picture', d.name, anchor('picture', d.name)) + (f'<p>{esc(doc)}</p>' if doc else '') +
              words_table(page, d, [x for x in items if x not in parts], [
                  (':size', size), (':memory', memory('Memory')), (':chip', memory('Registers and tables of the chip')),
                  (':colours', 'Colour numbers'), (':let', many), (':cells', 'Cells'), (':backdrop', 'Behind all'),
                  (':mix', 'The colour that is seen'), (':beam', beam), (':pairs', pairs)], pairs=False))
    for x in parts:
        kind = head2(x)[1:]
        rest = x[2:]
        table = ''
        if kind == 'sprites' and rest and not head2(rest[0]).startswith(':'):
            t = rest.pop(0) if isinstance(rest, list) else []
            table = f' {code(t)}: ' + (f'{said(t[1])} of them, {said(t[0])} the number' if len(t) > 1 else '') + (
                ', the last is in front' if any(gx.is_sym(y, ':last') for y in t) else '')
        page.text(f'<h4 id="{anchor("picture-" + d.name, said(x[1]))}">{"Layer" if kind == "layer" else "Sprites"} '
                  f'{esc(said(x[1]))}</h4>' + (f'<p>{table}</p>' if table else '') +
                  words_table(page, d, rest, LAYER + [(':let', many)], pairs=False))


def layer_rows_section(page, d):
    """DEFINE-LAYER-ROWS (src/lib/layerrows.lisp): a machine's or device's binding to a DEFLAYERS picture."""
    f = d.f
    pic_sym = said(f[2]) if len(f) > 2 else ''
    m = re.match(r'(?:isa\.)?([\w-]+)::?(.*)', low(pic_sym))
    if m:
        pkg, pic_name = m[1], m[2]
        target = page.book.tree.folders.get(f'isa/{pkg}') or page.book.tree.folders.get(pkg)
        if target and any(low(x.name) == low(pic_name) for x in target.of('deflayers')):
            pic_link = f'<a href="{page.book.href(page.folder, target, "picture", pic_name)}"><code>{esc(pic_sym)}</code></a>'
        else:
            pic_link = page.link('picture', pic_name, pic_sym)
    else:
        pic_link = code(pic_sym)
    now_size = ''
    rows = []
    for item in f[3:]:
        if not isinstance(item, list) or not item:
            continue
        if gx.is_sym(item[0], ':now'):
            now_size = f'{code(item[1])} x {code(item[2])}' if len(item) >= 3 else code(*item[1:])
            continue
        bname = said(item[0])
        var = said(item[1]) if len(item) > 1 else ''
        expr = item[2] if len(item) > 2 else []
        props, _ = plist(item[3:]) if len(item) > 3 else ([], [])
        p = dict(props)
        extra = []
        if ':page' in p:
            extra.append(f'page {code(p[":page"])}')
        if ':marks' in p:
            extra.append(f'marks {code(p[":marks"])}')
        if ':copies' in p:
            extra.append(f'copies {code(p[":copies"])}')
        rows.append(f'<tr><td><code>{esc(bname)}</code></td><td><code>{esc(var)}</code></td>'
                    f'<td>{code(expr)}</td><td>{", ".join(extra)}</td></tr>')
    head_html = page.heading(d, 'Layer rows', d.name, anchor('layer-rows', d.name)) + facts([
        ('Picture', pic_link),
        ('Active size', now_size),
    ])
    if rows:
        page.add(head_html + '<table class="fields"><tr><th>Binding</th><th>Index</th><th>Form</th><th>Tracking</th></tr>',
                 '</table>', rows)
    else:
        page.text(head_html)


# ---- unified step kernels ----------------------------------------------------------------------------------------------

def step_section(page, d):
    """DEFINE-STEP (src/core/step.lisp): a pure word-lane step matched against host DEFINSNs at build time."""
    f = d.f
    sig = f[2] if len(f) > 2 and isinstance(f[2], list) else []
    width = said(sig[0]) if sig else ''
    params = ', '.join(code(x) for x in sig[1:]) if len(sig) > 1 else ''
    doc = str(f[3]) if len(f) > 4 and isinstance(f[3], gx.Str) else ''
    body = f[4:] if doc else f[3:]
    page.text(page.heading(d, 'Step', d.name, anchor('step', d.name)) + (f'<p>{esc(doc)}</p>' if doc else '') +
              facts([('Word width', f'{esc(width)} bits' if width else ''),
                     ('Parameters', params),
                     ('Body', code(*body, limit=260) if body else '')]))


def kernel_section(page, d):
    """DEFINE-KERNEL (src/core/step.lisp): a host-neutral kernel whose steps are lowered to host instructions."""
    f = d.f
    params = f[2] if len(f) > 2 and isinstance(f[2], list) else []
    doc = str(f[3]) if len(f) > 4 and isinstance(f[3], gx.Str) else ''
    body = f[4:] if doc else f[3:]
    steps = sorted(n for n in names_called(body) if page.book.find(page.folder, 'step', n))
    page.text(page.heading(d, 'Kernel', d.name, anchor('kernel', d.name)) + (f'<p>{esc(doc)}</p>' if doc else '') +
              facts([('Parameters', ', '.join(code(x) for x in params)),
                     ('Steps used', ', '.join(page.link('step', s) for s in steps))]))


# ---- units, spaces -----------------------------------------------------------------------------------------------------

SYNC = {':wait-ns': 'waits {} ns', ':wait-p99-ns': 'waits {} ns at the 99th percentile', ':waiters': '{} waiters',
        ':late-weight': 'late weighs {}', ':fd-mux-p': 'waits on a file descriptor: {}'}


def unit_section(page, d):
    def syncs(args):
        out = []
        for x in args[0] if isinstance(args[0], list) else [args[0]]:
            if not isinstance(x, list) or not x:
                out.append(page.odd(d, x))
                continue
            words, left = plist(x[1:])
            more = [SYNC[w].format(code(v)) if w in SYNC else page.odd(d, gx.Sym(w), v) for w, v in words]
            more += [page.odd(d, *left)] if left else []
            out.append(f'{code(x[0])}: {", ".join(more)}')
        return 'Waited for at', '<br>'.join(out)

    def memory(args):
        rows = args[0] if isinstance(args[0], list) and args[0] and isinstance(args[0][0], list) else [args[0]]
        return 'Memory', '<br>'.join(
            f'{page.number(r[0])}, {size_text(page.value(r[1]) or 0) if page.value(r[1]) else code(r[1])}: '
            f'{", ".join(said(k).lstrip(":") for k in r[2:])}' for r in rows)

    def program(args):
        r = args[0]
        more = plist(r[3:])[0]
        return 'Program', (f'{page.number(r[0])}, {size_text(page.value(r[1])) if page.value(r[1]) else code(r[1])}' +
                           ''.join(f'; {code(v)} says that it changed' if k == ':new' else '; ' + page.odd(d, gx.Sym(k), v)
                                   for k, v in more))

    def registers(args):
        r = args[0]
        return 'Registers by number', f'by {code(*r[0])}<br>' + '<br>'.join(
            f'from {said(x[0])}: the device {page.link("device", said(x[1]))}' for x in r[1:])

    def isa(args):
        m = re.match(r'(?:isa\.)?([\w-]+)(?:::?(.*))?', low(said(args[0])))
        return 'Instruction set', f'{page.book.model(page.folder, m[1])} {code(args[0])}' if m else code(args[0])
    page.text(page.heading(d, 'Unit', d.name, anchor('unit', d.name)) + words_table(page, d, d.f[2:], [
        (':isa', isa), (':cpu', 'State'), (':step', 'One instruction'), (':code', program), (':memory', memory),
        (':registers', registers), (':ran', 'Instructions run'), (':pages', 'Guest memory for the way there and back'),
        (':lost', 'When the other processor is lost'), (':clock', 'Clock'), (':window', 'Window, clocks'),
        (':span', 'Runs a window by'), (':idle', 'Idle while'), (':apart', 'Runs on a thread of its own while'),
        (':leaves', 'Events left for the machine'),
        # a unit of queued items (:body), and what the scheduler and the pass planner are told of either kind
        (':body', 'One item'), (':batch-body', 'A batch at once'), (':items', 'Items the ring holds'),
        (':batch', 'Items taken at a time, at most'), (':arity', 'Words of an item'),
        (':worked', 'An item counts as work when'), (':role', 'Placement'), (':switches', 'Switches in a turn'),
        (':reads', 'Reads'), (':writes', 'Writes'), (':pass-op', 'Pass operation'), (':pass-item', 'Work is counted in'),
        (':syncs', syncs)]))


def unit_regmap_section(page, d):
    """DEFINE-UNIT-REGMAP (src/rec/spumap.lisp): the registers of a second host for the unit a kit declares; the map is
    derived when the kit is built, so it is shown by its host and the units it can be made for"""
    host = low(said(d.f[1])).lstrip(':') if len(d.f) == 2 else ''
    units = []
    for f in sorted(page.book.tree.folders.values(), key=lambda f: f.rel):
        for u in f.of('defunit'):
            isa = dict(plist(u.f[2:])[0]).get(':isa')
            if isa is not None:
                units.append(f'<a href="{page.book.href(page.folder, f, "unit", u.name)}"><code>{esc(u.name)}</code></a> '
                             f'({code(isa)})')
    page.text(page.heading(d, 'Unit register map', d.name.lstrip(':'), anchor('unit-regmap', d.name)) + facts([
        ('Host', code(d.f[1]) if host else page.odd(d, *d.f[1:])),
        ('Made for', 'the instruction set of the unit the kit declares: ' + ', '.join(units) if units else
         'the instruction set of the unit the kit declares (none here has one)'),
        ('Which register holds what', 'derived when the kit is built; not shown here')]))


WHO = {':fixed': 'the hardware or the program\'s file', ':told': 'the system, which tells the guest', ':ours': 'the kit',
       ':asked': 'the guest, at run time', ':kept': 'the system\'s own'}


def space_section(page, d):
    options = d.f[2] if len(d.f) > 2 and isinstance(d.f[2], list) else []
    o = dict(plist(options)[0])
    bits = page.value(o.get(':bits', 32)) or 32
    digits, notes, rows = (bits + 3) // 4, d.rows()[3:], []
    for k, x in enumerate(d.f[3:]):
        if not isinstance(x, list) or len(x) < 4:
            page.odd(d, x)
            continue
        at, size = page.value(x[1]), page.value(x[2])
        words, left = plist(x[4:])
        more = [{':align': 'at a multiple of {}', ':least': 'may be as small as {}', ':is': 'the same memory as {}'}[w].format(
            code(v)) if w in (':align', ':least', ':is') else page.odd(d, gx.Sym(w), v) for w, v in words]
        more += [page.odd(d, *left)] if left else []
        above, beside = notes[k][2:] if k < len(notes) else ('', '')
        more += [f'<i>{esc(t)}</i>' for t in (above, beside) if t]
        where = 'anywhere' if null(x[1]) else code(x[1]) if at is None else span(at, at + (size or 1), digits)
        rows.append(f'<tr><td class="bits">{where}</td><td>{size_text(size) if size else code(x[2])}</td>'
                    f'<td><code>{esc(said(x[0]))}</code></td><td>{WHO.get(low(x[3])) or page.odd(d, x[3])}</td>'
                    f'<td>{"; ".join(more)}</td></tr>')
    page.add(page.heading(d, 'Address space', d.name, anchor('space', d.name)) + words_table(page, d, options, [
        (':bits', 'Address bits'), (':page', 'A mapping is a multiple of'), (':sum', 'Registers added for nothing in an access'),
        (':disp', 'A constant added too'), (':twice', 'One memory at two places')]) + (
            '<h4>Places</h4><table class="fields"><tr><th>Address</th><th>Size</th><th>Name</th><th>Placed by</th><th></th></tr>'
            if rows else ''),
        '</table>' if rows else '', rows or [''])


# ---- the book -------------------------------------------------------------------------------------------------------------

KINDS = (('map', 'Address maps', ('defbusmap',)), ('device', 'Devices', ('defdevice',)),
         ('commands', 'Commands', ('defcommands',)),
         ('sound', 'Sound', ('define-machine-sound', 'define-sound-out')), ('chip', 'Sound chips', ('defsoundchip',)),
         ('voice', 'Voices', ('defvoice',)), ('voices', 'Voices together', ('defvoices',)),
         ('fm', 'FM operators', ('deffm',)), ('picture', 'Pictures', ('deflayers',)),
         ('layer-rows', 'Layer rows', ('define-layer-rows',)),
         ('step', 'Steps', ('define-step',)), ('kernel', 'Step kernels', ('define-kernel',)),
         ('unit', 'Units', ('defunit',)), ('unit-regmap', 'Unit register maps', ('define-unit-regmap',)),
         ('space', 'Address spaces', ('defspace',)))
LEGEND = {
    'map': '<p>In the code <code>a</code> is the address, <code>off</code> the offset in the row, <code>bytes</code> the access\'s '
           'size, <code>v</code> what is written and <code>lines</code> the word on the CPU\'s data lines.</p>',
    'device': '<p>In the code <code>off</code> is the offset, <code>i</code> which one of a row of registers, <code>v</code> the '
              'word written and <code>old</code> the register before.</p>'}
HREF = '\x00{}\x00'   # a link, filled in when every page's blocks are placed


class Book:
    def __init__(self, site, tree):
        self.site, self.tree, self.pages = site, tree, hooks.Pages(site)
        self.devs, self.reach, self.fns = {}, {}, {}
        self.links = {}    # (folder, id) -> the page's file that has it

    # -- who is where --
    def device(self, folder, name):
        for f in self.tree.near(folder):
            if low(name) in self.devs.get(f.rel, {}):
                return self.devs[f.rel][low(name)]
        return None

    def find(self, folder, kind, name):
        heads = next((h for k, _, h in KINDS if k == kind), ())
        near = self.tree.near(folder)
        for f in near + [f for f in self.tree.folders.values() if f not in near and kind in ('chip', 'picture', 'step')]:
            if any(low(d.name) == low(name) for d in f.of(*heads)):
                return f
        return None

    def href(self, here, to, kind, name):
        return HREF.format(f'{here.out}|{to.out}|{anchor(kind, name)}')

    def model(self, here, isa):
        if isa in self.tree.index.isas:
            return f'<a href="{"../" * (here.out.count("/") + 2)}xspe/{isa}/">{esc(isa)}</a>'
        return esc(isa)

    # -- from a map's rows to the devices --
    def calls(self, folder):
        """the functions of FOLDER and of those it uses -> the names that each calls; and the devices' accessors"""
        if folder.rel not in self.fns:
            fns, acc = {}, {}
            for f in reversed([x for x in self.tree.near(folder) if not x.rel.startswith('isa/') or x is folder]):
                for rel in f.files:
                    for form, _, _ in xs.Src.get(self.tree.root, rel).forms:
                        for g in hooks.walk_defs(form, 'defun'):
                            fns[low(gx.lname(g[1]))] = names_called(g[3:])
                for dev in self.devs.get(f.rel, {}).values():
                    for a in dev.accessors():
                        if dev.access or a not in acc:
                            acc[a] = dev.d.name
            self.fns[folder.rel] = (fns, acc)
        return self.fns[folder.rel]

    def devices_from(self, folder, forms):
        """the devices whose registers the FORMS of a map's row reach, by the calls of the folder's functions, three deep"""
        fns, acc = self.calls(folder)
        names = set()
        for x in forms:
            names |= {low(gx.lname(x))} if isinstance(x, gx.Sym) else names_called([x])
        out, seen = [], set()
        for _ in range(4):
            more = set()
            for n in sorted(names - seen):
                if n in acc:
                    if acc[n] not in out:
                        out.append(acc[n])
                else:
                    more |= fns.get(n, set())
            seen |= names
            names = more
        return out

    def rows_to(self, folder, dev):
        """the rows of maps from which DEV is reached: [(folder, map, row)]"""
        out = []
        for f in self.tree.folders.values():
            for m in f.of('defbusmap'):
                if folder not in self.tree.near(f):
                    continue
                for line in map_parts(m)[2]:
                    if not isinstance(line, list):
                        continue
                    p = dict(plist(line[2 if isinstance(line[1], list) else 3:])[0])
                    forms = [p[k] for k in (':read', ':write') if yes(p.get(k)) and not gx.is_sym(p[k], ':ignored')]
                    if forms and any(low(n) == low(dev.d.name) for n in self.devices_from(f, forms)) and \
                            self.device(f, dev.d.name) is dev:
                        out.append((f, said(m.f[1]), said(line[0])))
        return out

    # -- the pages --
    def write(self, folder):
        page = Page(self, folder)
        kinds = [(k, t, folder.of(*heads)) for k, t, heads in KINDS]
        numbers = collections.Counter()
        toc = [f'<li>{t}: ' + ', '.join(f'<a href="{self.href(folder, folder, k, d.name)}">{esc(d.name)}</a>' for d in ds) +
               '</li>' for k, t, ds in kinds if ds]
        for k, t, ds in kinds:
            if ds and k not in ('voice', 'voices', 'fm'):
                page.text(f'<h2>{t}</h2>' + LEGEND.get(k, ''))
            for d in ds:
                if k == 'map':
                    numbers['rows'] += map_section(page, d)
                elif k == 'device':
                    numbers['regs'] += device_section(page, self.devs[folder.rel][low(d.name)])
                elif k == 'commands':
                    numbers['commands'] += commands_section(page, d)
                else:
                    {'sound': machine_sound_section, 'chip': chip_section, 'voice': voice_section, 'voices': voices_section,
                     'fm': fm_section, 'picture': layers_section, 'layer-rows': layer_rows_section,
                     'step': step_section, 'kernel': kernel_section, 'unit': unit_section, 'unit-regmap': unit_regmap_section,
                     'space': space_section}[k](page, d)
            numbers[k] = len(ds)
        stray = [d for d in folder.of('defdevreg', 'define-device-access') if low(d.name) not in self.devs[folder.rel]]
        stray += [d for d in folder.of('define-commands') if low(d.name) not in {c.name for c in folder.of('defcommands')}]
        self.rest(page, stray)
        head_ = self.intro(folder) + (f'<ul>{"".join(toc)}</ul>' if toc else '')
        placed = self.pages.write(f'{folder.out}/index', folder.title, [], head_, page.sections)
        blocks = [(a if n == 0 else '') + x for a, _, c in page.sections for n, x in enumerate(c)]
        for file, x in zip(placed, blocks):
            for i in re.findall(r' id="([^"]+)"', x):
                self.links.setdefault((folder.out, i), file)
        folder.numbers = numbers

    def resolve(self, folder):
        """the links of FOLDER's pages, now that every declaration has its page"""
        d = os.path.join(self.site.out, folder.out)

        def to(m):
            here, there, i = m[1].split('|')
            file = self.links.get((there, i))
            path = os.path.relpath(there, here).replace(os.sep, '/') + '/' if there != here else ''
            if file is None:
                return path or 'index.html'
            return f'{path}{file}#{i}'
        for name in sorted(os.listdir(d)):
            if name.endswith('.html'):
                p = os.path.join(d, name)
                with open(p, encoding='utf-8') as fh:
                    text = fh.read()
                with open(p, 'w', encoding='utf-8') as fh:
                    fh.write(re.sub('\x00([^\x00]*)\x00', to, text))

    def intro(self, folder):
        _, first = gx.readme_html(os.path.join(self.tree.root, folder.rel), folder.rel)
        out = f'<h1>{esc(folder.title)}</h1>' + (f'<p>{first}</p>' if first else '')
        guests = folder.sets.get('XSPE_GUESTS', [])
        shared = [f for f in self.tree.near(folder)[1:] if f.decls]
        users = [f for f in self.tree.folders.values() if f.machine and folder in self.tree.near(f)[1:]] \
            if not folder.machine else []
        ups = '../' * (folder.out.count('/') + 1)
        link = lambda f: f'<a href="{ups}{f.out}/">{esc(f.title)}</a>' if f.decls else esc(f.title)  # noqa: E731
        return out + facts([
            ('Instruction sets', ', '.join(self.model(folder, g) for g in guests)),
            ('Parts from other folders', ', '.join(link(f) for f in shared)),
            ('In the machines', ', '.join(link(f) for f in users)),
            ('Wiring', f'<a href="{ups}../pencil/?kit={esc(folder.out)}">xspe pencil map</a>' if folder.machine else ''),
            ('Sources', f'<a class="src" href="{REPO}/tree/{self.site.commit or "main"}/src/{folder.rel}">src/{esc(folder.rel)}'
                        '</a>')])

    def rest(self, page, stray):
        """what the folder has that the page doesn't show"""
        folder = page.folder
        rows = [f'<tr><td><code>{esc(h)}</code></td><td><a class="src" href="{self.pages.src(rel, line)}">{esc(rel)}:{line}'
                f'</a></td><td>{esc(why)}</td></tr>' for h, rel, line, why in folder.unread]
        rows += [f'<tr><td><code>{esc(d.label)}</code></td><td>{page.src(d)}</td><td>what it belongs to is not '
                 'declared in this folder</td></tr>' for d in stray]
        for d, what in folder.odd:
            rows.append(f'<tr><td><code>{esc(d.label)}</code></td><td>{page.src(d)}</td><td>has '
                        f'<code>{esc(what[:200])}</code>, which this site does not know yet: it stands in its place as the source '
                        'has it</td></tr>')
        if rows:
            page.add('<h2 id="unread">Not read</h2><table class="fields"><tr><th>Form</th><th>Where</th><th>Why</th></tr>',
                     '</table>', rows)
        if folder.others:
            shown = sorted(folder.others)
            shared = [h for h in shown if any(not self.own(folder, rel) for rel, _ in self.tree.defined.get(h, []))]
            own = [h for h in shown if h not in shared]
            up = '../' * (folder.out.count('/') + 2)

            def names(hs):
                out = []
                for h in hs:
                    at = self.tree.defined.get(h)
                    name = f'<code>{esc(h)}</code>'
                    if h in hooks.READ:
                        name = f'<a href="{up}xspe-hooks/">{name}</a>'
                    elif at:
                        name = f'<a href="{self.pages.src(*at[0])}">{name}</a>'
                    out.append(f'{name} ({folder.others[h]})')
                return ', '.join(out)
            page.text('<h2 id="others">Declared besides</h2>' +
                      (f'<p>Forms of xspe\'s that this page does not show: {names(shared)}.</p>' if shared else '') +
                      (f'<p>Forms of the folder\'s own macros: {names(own)}.</p>' if own else ''))

    def own(self, folder, rel):
        return rel in folder.files


def names_called(forms):
    """the names in call position under FORMS"""
    out, stack = set(), list(forms)
    while stack:
        x = stack.pop()
        if isinstance(x, list) and x:
            if isinstance(x[0], gx.Sym):
                if gx.is_sym(x[0], 'quote'):
                    continue
                out.add(low(gx.lname(x[0])))
            stack += x
    return out


def index_page(book, made, failed):
    tree, site = book.tree, book.site
    counts = (('rows', 'map', 'Map rows'), ('regs', 'device', 'Registers'), ('commands', 'commands', 'Commands'))

    def row(f):
        n = f.numbers
        cells = [f'{n[a]} <small>({n[b]})</small>' if n[b] else '' for a, b, _ in counts]
        more = [f'{n[k]} {t.lower() if n[k] != 1 else t.lower()[:-1]}' for k, t in
                (('sound', 'sounds'), ('chip', 'sound chips'), ('voice', 'voices'), ('picture', 'pictures'),
                 ('layer-rows', 'layer rows'), ('step', 'steps'), ('kernel', 'kernels'), ('unit', 'units'),
                 ('space', 'address spaces')) if n[k]]
        bad = len(f.unread) + len(f.odd)
        return (f'<tr><td><a href="{f.out}/">{esc(f.title)}</a></td>' + ''.join(f'<td>{c}</td>' for c in cells) +
                f'<td>{", ".join(more)}</td><td>{f"<a href={chr(34)}{f.out}/#unread{chr(34)}>{bad}</a>" if bad else ""}</td></tr>')

    def parts(f):
        has = [f'<a href="{x.out}/">{esc(x.out)}</a>' for x in tree.near(f)[1:] if x.decls]
        return f' (with {", ".join(has)})' if has else ''
    header = '<tr><th>Folder</th>' + ''.join(f'<th>{t}</th>' for _, _, t in counts) + '<th>Besides</th><th>Not read</th></tr>'
    machines, chips = [f for f in made if f.machine], [f for f in made if not f.machine]
    none = [f for f in tree.folders.values() if f.machine and f not in made and f.rel not in failed]
    unread = collections.Counter()
    for f in made:
        for h, n in f.others.items():
            if any(rel.startswith(('core/', 'lib/')) for rel, _ in tree.defined.get(h, [])):
                unread[h] += n
    body = (f'<h1>{SECTION}</h1><p>What xspe\'s sources declare of each machine\'s hardware, read here from the forms that its '
            'code is made of: the address maps (<code>DEFBUSMAP</code>), the devices\' registers (<code>DEFDEVICE</code>), the '
            'commands of cards and units (<code>DEFCOMMANDS</code>), the sound (<code>DEFSOUNDCHIP</code>, <code>DEFVOICE</code>, '
            '<code>DEFINE-MACHINE-SOUND</code>), the pictures (<code>DEFLAYERS</code>, <code>DEFINE-LAYER-ROWS</code>), '
            'unified step kernels (<code>DEFINE-STEP</code>, <code>DEFINE-KERNEL</code>), units (<code>DEFUNIT</code>) and address '
            'spaces (<code>DEFSPACE</code>). A shared chip has a page of its own, which the machines link. The numbers in brackets '
            'are the maps, devices and sets. How far each machine is otherwise: the <a href="../xspe-progress/">progress map</a>; '
            'what its software calls: the <a href="../xspe-hooks/">hooks</a>; how each console is wired together: '
            'the <a href="../pencil/">xspe pencil map</a>.</p>')
    # the folders' tables are cut over pages (check-site.py's 64 KB), what follows them stands after the last row
    sections = [(f'<h2>{t}</h2><table class="fields">{header}', '</table>', [row(f) for f in fs])
                for t, fs in (('Machines', machines), ('Shared parts', chips)) if fs]
    if failed:
        sections.append(('<h2>Not made</h2><ul>', '</ul>', [
            f'<li><a href="{tree.folders[r].out}/">{esc(r)}</a>: {esc(why)}</li>' for r, why in sorted(failed.items())]))
    if none:
        sections.append(('', '', [
            f'<h2>Not declared yet</h2><p>Machines with none of these forms, whose maps and registers are code ({len(none)}): '
            + ', '.join(esc(f.out) + parts(f) for f in none) + '.</p>']))
    if unread:
        sections.append(('', '', [
            '<h2>Forms not shown</h2><p>Other forms of <code>src/core</code> and <code>src/lib</code> in these folders, '
            'which no page here shows (how often):</p><p>' + ', '.join(
                f'<a href="{book.pages.src(*tree.defined[h][0])}"><code>{esc(h)}</code></a> ({n})'
                for h, n in sorted(unread.items())) + '</p>']))
    book.pages.write('index', SECTION, [], body, sections)
    return unread


def build(site, xspe):
    """SITE's pages of XSPE's machines -> (the summary, the folders not read)"""
    tree = Tree(xspe)
    book = Book(site, tree)
    failed = {}
    for f in tree.folders.values():
        try:
            read_folder(tree, f)
            book.devs[f.rel] = devices(f)
        except Exception as e:  # noqa: BLE001 - a folder this can't read is a page saying so
            failed[f.rel] = f'{type(e).__name__}: {str(e)[:200]}'
            f.decls = []
    made = [f for f in tree.folders.values() if f.decls or f.unread]
    for f in list(made):
        try:
            book.write(f)
        except Exception as e:  # noqa: BLE001
            if os.environ.get('GEN_XSPE_TRACE'):
                raise
            failed[f.rel] = f'{type(e).__name__}: {str(e)[:200]}'
            made.remove(f)
    for rel, why in failed.items():
        print(f'gen-xspe-machines: src/{rel}: {why}', file=sys.stderr)
        f = tree.folders[rel]
        shutil.rmtree(os.path.join(site.out, f.out), ignore_errors=True)
        site.page(f'{f.out}/index.html', f.title, [], f'<h1>{esc(f.title)}</h1><p>Not made this time: it could not be read '
                  f'(<code>{esc(why)}</code>).</p>')
    for f in made:
        book.resolve(f)
    unread = index_page(book, made, failed)
    odd = [f'{d.src.rel}:{d.line}: {d.label}: {what[:120]}' for f in made for d, what in f.odd]
    odd += [f'{rel}:{line}: {h}: {why}' for f in made for h, rel, line, why in f.unread]
    for x in odd:
        print(f'gen-xspe-machines: not read: src/{x}', file=sys.stderr)
    if odd and os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::warning title=gen-xspe-machines::{len(odd)} forms or words of forms are not read yet, the first: src/{odd[0]}',
              file=sys.stderr)
    if unread:
        print('gen-xspe-machines: forms of src/core and src/lib that no page shows: ' +
              ', '.join(f'{h} ({n})' for h, n in sorted(unread.items())), file=sys.stderr)
    tot = collections.Counter()
    for f in made:
        tot.update(f.numbers)
    n = sum(f.machine for f in made)
    return (f'{n} machines, {len(made) - n} shared parts: {tot["map"]} address maps of {tot["rows"]} rows, '
            f'{tot["device"]} devices of '
            f'{tot["regs"]} registers, {tot["commands"]} sets of commands, {tot["chip"]} sound chips, {tot["voice"]} voices, '
            f'{tot["sound"]} machine sounds, {tot["picture"]} pictures, {tot["layer-rows"]} layer rows, '
            f'{tot["step"]} steps, {tot["kernel"]} kernels, {tot["unit"]} units, {tot["space"]} address spaces; '
            f'{len(odd)} not read'), failed


def main(argv):
    if not argv or len(argv) > 2:
        print(__doc__.split('\n\n')[1], file=sys.stderr)
        return 2
    xspe = argv[0]
    out = argv[1] if len(argv) > 1 else os.path.join(HERE, '..', '_site', 'manual', 'xspe-machines')
    if not os.path.isdir(os.path.join(xspe, 'src', 'sys')):
        print(f'gen-xspe-machines: no src/sys in {xspe}', file=sys.stderr)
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
    summary, failed = build(hooks.Site(out, commit, 'xspe-machines', SECTION, 'gen-xspe-machines.py'), xspe)
    print(f'gen-xspe-machines: {summary}')
    return 3 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
