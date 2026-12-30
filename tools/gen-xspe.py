#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the xspe models: a manual of every ISA xspe describes, from its sources.

    tools/gen-xspe.py XSPE [OUT]        OUT is _site/manual/xspe when not named

xspe (https://github.com/scarletnx/xspe) describes each instruction set once, in Common Lisp, in its own folder
of src/isa/ (a64, a32, sm53, sm86, sm89, ppc, spu, x86, mips, m68k, gcn, rdna, i915, adreno, vk ...). Each folder
is a manual here: OUT/ISA/index.html is its README.md, the list of its files and what could not be read, and
OUT/ISA/FILE.html (FILE-2.html ... when a file is longer than a page) is every definition in that file: for an
instruction its name, assembler syntax and description, the diagram of its encoding, and its Lisp with a link to
the line in xspe's repository. OUT/index.html lists the models, and the system interfaces of src/sys/ that
tools/gen-xspe-sys.py makes into OUT/sys/ (services, SVCs, NIDs, hooks).

Encodings are read the way xspe's macros build them, never guessed:
  - an encoding string (src/core/isa.lisp's PARSE-ENCODING: 0/1 fixed, . or - not decoded, NAME:WIDTH a field):
    DEFINSN's, and those of the forms that name one (defpica, defusse, defgx, defrdp ...);
  - the generated tables of gen/ (defsm53enc, defsm86enc, defsm89enc, defa64enc, defa32enc, defm68kenc,
    defalphaenc, defpdp11enc, defshenc, defvaxenc, defgcdspenc, defrvenc, defmipsenc, defppcenc ...: any macro
    (NAME ENCODING &key ...) that records its arguments): each row its diagram on its file's page, and the
    definers that take their encoding from the table by name (DEFSM86, DEFA64, DEFALPHA ...) the row's, one per
    CPU model that has it (:in, :only); DEFA64X with A64-ENCODING-WITH's bits fixed; DEFSM86-ALU and DEFSM89-ALU
    the table's forms of the instruction (BASE-<form>, uBASE-<form>), each linked to its row;
  - formats and opcodes: RDNA's (a format's string with OP and OP-HI fixed, RDNA-ENCODING), GCN's (the format's
    encoding field and its OP), the R700's (an instruction field's value in its format), ir3's leaves (:fixed bits
    at :match's values, :asserts), i915's genxml (a command's dword 0 with I915-CMD-OPCODE's bits, registers and
    structures by their fields, the EU's opcodes in HW_OPCODE), Adreno's registers and bitsets, the GMMU's
    entries, Maxwell's methods and structures (define-mx-class, -qmd, -tex, -sph), the Voodoo's register fields;
  - the classic forms: PowerPC's opcode pieces (defppu, defvx, defva), the SPU's forms, VU's upper and lower,
    the GS's register fields, the PS1 GPU's commands.
A form whose head is a macro of the ISA (a wrapper: deford, defnmad, defjvm, defop ...) is expanded as the Lisp
expands it: a small evaluator here runs the ISA's and src/core's macros and functions (FORMAT, LOOP, backquote,
the tables their own forms recorded, the ISA's models) until the forms are ones above; an instruction made once
per model is one entry, its encodings labelled by model. What has an encoding but no bits (x86's opcode notation,
methods by address, SPIR-V's and the APIs' commands, texture formats) is shown as a table of it. What can't be
read (a macro that needs the build's one model, IR operations by name) is shown with its Lisp and the reason, and
each model's index counts those reasons.

The diagrams are tools/gen-manual.py's (the SM53/SM86 manuals'): bit numbers, the fixed bits, the fields boxed and
named, a word wider than 32 bits in rows of 32, its high bits first. The pages link the manuals' stylesheet
(manual.css, copied beside OUT when it is not there) and have no script. A page may be 64 KB
(tools/check-site.py): a file's definitions are cut over pages, and one form that defines many over several. A
model that can't be read is a page that says so and the others are made: the exit status is then 3 (so too a
part of src/sys/ that can't be read); no src/isa/ at all is status 1.
"""
import collections
import html
import importlib.util
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True  # no __pycache__ in tools/


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(__file__), file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


docs = _load('gen_docs', 'gen-docs.py')
manual = _load('gen_manual', 'gen-manual.py')  # its register diagram, so that these look like the GPU manuals

REPO = 'https://github.com/scarletnx/xspe'
TITLE = 'xspe models'
PAGE_MAX = 60 * 1024  # a page's body before it is cut (check-site.py allows 64 KB here)
FAILED = []

# forms shown as the file's other definitions (helpers): their names, and their Lisp on request
HELPER_HEADS = {'defmacro', 'defun', 'defmipsmacro', 'defstruct', 'defisa', 'defmodel', 'defmipsmodel',
                'defppcmodel', 'defregs', 'defexceptions', 'defcontrol', 'defmem', 'define-executor',
                'define-decoder', 'defconstant', 'defparameter', 'defvar', 'defgeneric', 'defmethod', 'deftype',
                'defhost', 'defcostmodel', 'defpackage'}


# ---- a Lisp reader, enough for xspe's sources ---------------------------------------------------------------

class Sym(str):
    pass


class Str(str):
    pass


class Radix(int):
    """a number written #x, #b or #o: SAID is how"""
    said = ''


DELIM = set('()";\'`,') | set(' \t\r\n')
DOT = Sym('.')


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
                    items.append(DOT)  # a dotted list: the evaluator reads the tail after it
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
            splice = text.startswith(',@', pos)
            pos += 2 if splice else 1
            return [Sym('unquote-splicing' if splice else 'unquote'), form()]
        if c == '#':
            d = text[pos + 1] if pos + 1 < n else ''
            if d == '\\':
                start = pos
                pos += 3
                while pos < n and text[pos] not in DELIM:
                    pos += 1
                c = text[start + 2:pos]
                return Char(CHAR_NAMES.get(c.lower(), c) if len(c) > 1 else c)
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
                start = pos
                atom()
                v = Radix(int(text[start:pos], {'x': 16, 'b': 2, 'o': 8}[d.lower()]))
                v.said = f'#{d}{text[start:pos]}'
                return v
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
        if len(x) == 2 and isinstance(x[0], Sym) and str(x[0]) in QUOTES:
            return QUOTES[str(x[0])] + lisp_text(x[1])
        return '(' + ' '.join(lisp_text(y) for y in x) + ')'
    if isinstance(x, Char):
        return '#\\' + {' ': 'Space', '\t': 'Tab', '\n': 'Newline'}.get(x, x)
    if isinstance(x, Str):
        return '"' + x + '"'
    return str(x)


QUOTES = {'quote': "'", 'quasiquote': '`', 'unquote': ',', 'unquote-splicing': ',@', 'function': "#'"}


# ---- an interpreter for xspe's macros ---------------------------------------------------------------------------
#
# A wrapper macro of an ISA ((deford ldar-32 ldar ((30 0)) ...), (defnmad mul 0 ...)) is expanded the way the Lisp
# would: its defmacro, and the defuns it calls (an encoding string made by FORMAT), are run here on the form, until
# what is left is a form this reads (DEFINSN, an encoding table's definer ...). Common Lisp as far as xspe's macros
# use it; anything else is refused (Unread), and the form is then shown with its Lisp and the reason.

class Unread(Exception):
    pass


class Char(str):
    pass


CHAR_NAMES = {'space': ' ', 'tab': '\t', 'newline': '\n', 'return': '\r', 'nul': '\0', 'null': '\0'}


def lname(x):
    return str(x).lower()


def is_sym(x, name=None):
    return isinstance(x, Sym) and (name is None or str(x).lower() == name)


def null(x):
    return x == [] or (isinstance(x, Sym) and str(x).lower() == 'nil') or x is None


def truthy(x):
    return not null(x)


T = Sym('t')


def lbool(v):
    return T if v else []


def eql(a, b):
    if isinstance(a, Sym) and isinstance(b, Sym):
        return str(a).lower() == str(b).lower()
    if null(a) and null(b):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int) and isinstance(b, int):
        return a == b
    if isinstance(a, Char) and isinstance(b, Char):
        return str(a) == str(b)
    return a is b


def equal(a, b):
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, str) and isinstance(b, str) and not isinstance(a, Sym) and not isinstance(b, Sym):
        return str(a) == str(b) and isinstance(a, Char) == isinstance(b, Char)
    return eql(a, b)


def symbol_name(x):
    if null(x):
        return 'NIL'
    if not isinstance(x, Sym):
        raise Unread(f'symbol-name of {lisp_text(x)}')
    s = str(x)
    if s.startswith(':'):
        s = s[1:]
    if s.startswith('|') and s.endswith('|'):
        return s[1:-1]
    return s.upper()


def princ(x):
    """~A: as PRINC prints it (symbols upcased, as the reader left them)"""
    if isinstance(x, Sym):
        return symbol_name(x) if not str(x).startswith(':') else symbol_name(x)
    if null(x):
        return 'NIL'
    if isinstance(x, list):
        return '(' + ' '.join(princ(y) for y in x) + ')'
    return str(x)


def lisp_format(control, args):
    """FORMAT NIL as xspe's macros use it: ~A ~S ~D ~B ~X ~O ~R? no; ~( ~) ~:[ ~; ~] ~{ ~^ ~} ~% ~~, with the
    parameters N, 'C and V"""
    out, args = [], list(args)

    def run(ctl, args, out):
        i, n = 0, len(ctl)
        while i < n:
            c = ctl[i]
            if c != '~':
                out.append(c)
                i += 1
                continue
            i += 1
            params = []
            while True:
                if i < n and ctl[i] == "'":
                    params.append(ctl[i + 1])
                    i += 2
                elif i < n and ctl[i] in 'vV':
                    params.append(args.pop(0))
                    i += 1
                elif i < n and (ctl[i].isdigit() or ctl[i] == '-'):
                    j = i + 1
                    while j < n and ctl[j].isdigit():
                        j += 1
                    params.append(int(ctl[i:j]))
                    i = j
                else:
                    params.append(None) if i < n and ctl[i] == ',' else None
                if i < n and ctl[i] == ',':
                    i += 1
                    continue
                break
            colon = at = False
            while i < n and ctl[i] in ':@':
                colon, at = colon or ctl[i] == ':', at or ctl[i] == '@'
                i += 1
            d = ctl[i]
            i += 1
            dl = d.lower()

            def pad(s):
                width = params[0] if params and isinstance(params[0], int) else 0
                ch = params[1] if len(params) > 1 and params[1] is not None else ' '
                return s.rjust(width, ch) if dl in 'dbxo' else s.ljust(width, ch)
            if dl == 'a':
                out.append(pad(princ(args.pop(0))))
            elif dl == 's':
                out.append(pad(lisp_text(args.pop(0))))
            elif dl in 'dbxo':
                v = args.pop(0)
                if not isinstance(v, int):
                    out.append(pad(princ(v)))
                else:
                    base = {'d': 10, 'b': 2, 'x': 16, 'o': 8}[dl]
                    s = format(abs(v), {'d': 'd', 'b': 'b', 'x': 'X', 'o': 'o'}[dl])
                    out.append(pad(('-' if v < 0 else '+' if at else '') + s))
            elif d == '%':
                out.append('\n')
            elif d == '~':
                out.append('~')
            elif d == '(':
                depth, j = 1, i
                while depth:
                    k = ctl.index('~', j)
                    m = k + 1
                    while ctl[m] in ':@0123456789,\'':
                        m += 1
                    if ctl[m] == '(':
                        depth += 1
                    elif ctl[m] == ')':
                        depth -= 1
                    j = m + 1
                sub = []
                run(ctl[i:k], args, sub)
                s = ''.join(sub)
                out.append(s.lower() if not (colon or at) else s.capitalize() if at and not colon else s.title()
                           if colon and not at else s.upper())
                i = j
            elif d == '[':
                depth, j, parts, start = 1, i, [], i
                while True:
                    k = ctl.index('~', j)
                    m = k + 1
                    while ctl[m] in ':@0123456789,\'':
                        m += 1
                    if ctl[m] == '[':
                        depth += 1
                    elif ctl[m] == ']':
                        depth -= 1
                        if depth == 0:
                            parts.append(ctl[start:k])
                            j = m + 1
                            break
                    elif ctl[m] == ';' and depth == 1:
                        parts.append(ctl[start:k])
                        start = m + 1
                    j = m + 1
                if colon:
                    pick = parts[1] if truthy(args.pop(0)) else parts[0]
                elif at:
                    if truthy(args[0]):
                        pick = parts[0]
                    else:
                        args.pop(0)
                        pick = ''
                else:
                    k = args.pop(0)
                    pick = parts[k] if isinstance(k, int) and k < len(parts) else ''
                run(pick, args, out)
                i = j
            elif d == '{':
                depth, j = 1, i
                while depth:
                    k = ctl.index('~', j)
                    m = k + 1
                    while ctl[m] in ':@0123456789,\'':
                        m += 1
                    if ctl[m] == '{':
                        depth += 1
                    elif ctl[m] == '}':
                        depth -= 1
                    j = m + 1
                body = ctl[i:k]
                items = list(args.pop(0)) if not at else args
                if at:
                    args = []
                while items:
                    sub = body
                    cut = sub.find('~^')
                    if cut >= 0:
                        run(sub[:cut], items, out)
                        if not items:
                            break
                        run(sub[cut + 2:], items, out)
                    else:
                        run(sub, items, out)
                i = j
            elif d == '^':
                if not args:
                    return
            else:
                raise Unread(f'format directive ~{d}')
        return args
    run(str(control), args, out)
    return ''.join(out)


class Env(dict):
    def __init__(self, up=None, **kw):
        super().__init__(**kw)
        self.up = up

    def find(self, k):
        e = self
        while e is not None:
            if k in e:
                return e
            e = e.up
        return None


class Fn:
    def __init__(self, interp, params, body, env, name='lambda'):
        self.interp, self.params, self.body, self.env, self.name = interp, params, body, env, name

    def __call__(self, *args):
        env = Env(self.env)
        self.interp.bind(self.params, list(args), env, evaluate=True)
        return self.interp.progn(self.body, env, block=self.name)


class Return(Exception):
    def __init__(self, block, value):
        self.block, self.value = block, value


LAMBDA_WORDS = {'&optional', '&rest', '&body', '&key', '&aux', '&allow-other-keys', '&whole', '&environment'}


class Lisp:
    """the macros, functions and variables one ISA defines (and src/core's), and an evaluator for them"""
    STEPS = 400000

    def __init__(self):
        self.macros, self.funs, self.vars, self.var_forms = {}, {}, {}, {}
        self.steps = 0
        self.natives = {}
        self.struct_slots = {}

    # -- definitions --
    def define(self, f):
        h = head(f)
        if h in ('eval-when', 'progn'):
            for x in f[2 if h == 'eval-when' else 1:]:
                self.define(x)
        elif h == 'defmacro' and len(f) > 2 and isinstance(f[1], Sym):
            self.macros[lname(f[1])] = (f[2], strip_doc(f[3:]))
        elif h == 'defun' and len(f) > 2 and isinstance(f[1], Sym):
            self.funs[lname(f[1])] = (f[2], strip_doc(f[3:]))
        elif h == 'defstruct' and len(f) > 1:
            self.defstruct(f)
        elif h in ('defvar', 'defparameter', 'defconstant') and len(f) > 2 and isinstance(f[1], Sym):
            self.var_forms[lname(f[1])] = f[2]
            self.vars.pop(lname(f[1]), None)

    def defstruct(self, f):
        """a structure as a list (its slots in order, the name first): make-X, X-SLOT (or :conc-name's), X-p"""
        spec = f[1]
        name = lname(spec[0] if isinstance(spec, list) else spec)
        conc, make = name + '-', 'make-' + name
        for o in (spec[1:] if isinstance(spec, list) else []):
            if isinstance(o, list) and o and lname(o[0]) == ':conc-name':
                conc = lname(o[1]) if len(o) > 1 and not null(o[1]) else ''
            elif isinstance(o, list) and o and lname(o[0]) == ':constructor' and len(o) > 1:
                make = lname(o[1])
        slots = [(lname(s[0]), s[1] if len(s) > 1 else []) if isinstance(s, list) else (lname(s), [])
                 for s in f[2:] if not isinstance(s, Str)]
        L = self

        def ctor(*args):
            kw = {lname(args[k]).lstrip(':'): args[k + 1] for k in range(0, len(args) - 1, 2)}
            return [Sym(name)] + [kw[n] if n in kw else L.eval(d, Env()) for n, d in slots]
        self.natives[make] = ctor
        for k, (n, _) in enumerate(slots):
            self.natives[conc + n] = (lambda k: lambda obj: obj[k + 1] if isinstance(obj, list) and len(obj) > k + 1
                                      else [])(k)
            self.struct_slots[conc + n] = k + 1
        self.natives[name + '-p'] = lambda obj: lbool(isinstance(obj, list) and obj and is_sym(obj[0], name))

    def var(self, name):
        if name in self.vars:
            return self.vars[name]
        if name in self.var_forms:
            self.vars[name] = None  # a loop guard while it is evaluated
            v = self.eval(self.var_forms[name], Env())
            self.vars[name] = v
            return v
        raise Unread(f'the variable {name} is not defined here')

    # -- binding --
    def bind(self, params, args, env, evaluate, loose=False):
        if isinstance(params, Sym) and not null(params):
            env[lname(params)] = args
            return
        if null(params):
            if args and not loose:
                raise Unread('too many arguments')
            return
        mode, i = 'req', 0
        for p in params:
            if p is DOT:
                mode = 'rest'
                continue
            if isinstance(p, Sym) and lname(p) in LAMBDA_WORDS:
                mode = lname(p)
                if mode in ('&rest', '&body'):
                    mode = 'rest'
                continue
            if mode == 'req':
                if i >= len(args):
                    if not loose:
                        raise Unread('too few arguments')
                    env[lname(p)] = []
                    i += 1
                    continue
                if isinstance(p, list):
                    if not isinstance(args[i], list) and not null(args[i]):
                        raise Unread(f'{lisp_text(args[i])} is not a list to destructure')
                    self.bind(p, [] if null(args[i]) else args[i], env, evaluate, loose)
                else:
                    env[lname(p)] = args[i]
                i += 1
            elif mode == '&optional':
                name, default = (p[0], p[1] if len(p) > 1 else []) if isinstance(p, list) else (p, [])
                env[lname(name)] = args[i] if i < len(args) else self.eval(default, env)
                i += 1
            elif mode == 'rest':
                env[lname(p)] = args[i:]
            elif mode == '&key':
                if isinstance(p, list):
                    name, default = p[0], p[1] if len(p) > 1 else []
                    key = lname(name[0]) if isinstance(name, list) else lname(name)
                    var = name[1] if isinstance(name, list) else name
                else:
                    name, default, key, var = p, [], lname(p), p
                key = key.lstrip(':')
                val, found = None, False
                for k in range(i, len(args) - 1, 2):
                    if isinstance(args[k], Sym) and lname(args[k]).lstrip(':') == key:
                        val, found = args[k + 1], True
                        break
                env[lname(var)] = val if found else self.eval(default, env)
            elif mode == '&aux':
                name, default = (p[0], p[1] if len(p) > 1 else []) if isinstance(p, list) else (p, [])
                env[lname(name)] = self.eval(default, env)
        if mode == 'req' and i < len(args) and not loose:
            raise Unread('too many arguments')

    # -- evaluation --
    def progn(self, body, env, block=None):
        v = []
        try:
            for k, x in enumerate(body):
                v = self.eval(x, env, mv=k == len(body) - 1)
        except Return as r:
            if block is not None and r.block == lname(block):
                return r.value
            raise
        return v

    def lookup(self, name, env):
        e = env.find(name)
        if e is not None:
            return e[name]
        return self.var(name)

    def function(self, x, env):
        if isinstance(x, list) and head(x) == 'lambda':
            return Fn(self, x[1], x[2:], env)
        if isinstance(x, Sym):
            n = lname(x)
            e = env.find('#fn:' + n)
            if e is not None:
                return e['#fn:' + n]
            if n in self.funs:
                params, body = self.funs[n]
                return Fn(self, params, body, Env(), n)
            if n in BUILTINS:
                return lambda *a, n=n: BUILTINS[n](self, list(a))
            if n in self.natives:
                return self.natives[n]
        raise Unread(f'no function {lisp_text(x)}')

    def call(self, fn, args):
        return fn(*args)

    def eval(self, x, env, mv=False):
        r = self.eval1(x, env)
        return r.values[0] if isinstance(r, Values) and not mv else r

    def eval1(self, x, env):
        self.steps += 1
        if self.steps > self.STEPS:
            raise Unread('the expansion takes too long')
        if isinstance(x, Sym):
            n = lname(x)
            if n == 'nil':
                return []
            if n == 't' or n.startswith(':'):
                return x
            if n.startswith('#\\'):
                c = str(x)[2:]
                return Char(CHAR_NAMES.get(c.lower(), c) if len(c) > 1 else c)
            return self.lookup(n, env)
        if not isinstance(x, list):
            return x
        if not x:
            return []
        h = x[0]
        if isinstance(h, list):
            if head(h) == 'lambda':
                return self.call(self.function(h, env), [self.eval(a, env) for a in x[1:]])
            raise Unread('a call of a list')
        n = lname(h)
        sf = SPECIAL.get(n)
        if sf:
            return sf(self, x, env)
        fe = env.find('#fn:' + n)
        if fe is not None:
            return self.call(fe['#fn:' + n], [self.eval(a, env) for a in x[1:]])
        if n in self.macros or ('#mac:' + n) in env:
            return self.eval(self.expand1(x, env), env)
        if n in self.funs:
            params, body = self.funs[n]
            fenv = Env()
            self.bind(params, [self.eval(a, env) for a in x[1:]], fenv, True)
            return self.progn(body, fenv, block=n)
        if n in self.natives:
            return self.natives[n](*[self.eval(a, env) for a in x[1:]])
        if n in BUILTINS:
            return BUILTINS[n](self, [self.eval(a, env) for a in x[1:]])
        raise Unread(f'no function or macro {n}')

    def expand1(self, x, env=None):
        n = lname(x[0])
        params, body = self.macros[n]
        menv = Env()
        self.bind(params, x[1:], menv, False)
        return self.progn(body, menv, block=n)

    def quasi(self, x, env):
        if isinstance(x, list):
            if x and is_sym(x[0], 'unquote'):
                return self.eval(x[1], env)
            if x and is_sym(x[0], 'quasiquote'):
                return x
            out, tail = [], False
            for y in x:
                if y is DOT:
                    tail = True
                    continue
                if tail:
                    v = self.quasi(y, env)
                    out.extend([] if null(v) else v if isinstance(v, list) else [v])
                    continue
                if isinstance(y, list) and y and is_sym(y[0], 'unquote-splicing'):
                    v = self.eval(y[1], env)
                    out.extend([] if null(v) else v)
                else:
                    out.append(self.quasi(y, env))
            return out
        return x


def strip_doc(body):
    return body[1:] if len(body) > 1 and isinstance(body[0], Str) else body


def _let(star):
    def f(L, x, env):
        e = Env(env)
        for b in x[1]:
            name, init = (b[0], b[1] if len(b) > 1 else []) if isinstance(b, list) else (b, [])
            e[lname(name)] = L.eval(init, e if star else env)
        return L.progn([y for y in x[2:] if head(y) != 'declare'], e)
    return f


def _flet(L, x, env):
    e = Env(env)
    for b in x[1]:
        e['#fn:' + lname(b[0])] = Fn(L, b[1], strip_doc(b[2:]), e if head(x) == 'labels' else env, lname(b[0]))
    return L.progn([y for y in x[2:] if head(y) != 'declare'], e)


def _macrolet(L, x, env):
    raise Unread('macrolet')


def _setq(L, x, env):
    v = []
    for k in range(1, len(x) - 1, 2):
        v = L.eval(x[k + 1], env)
        L.assign(x[k], v, env)
    return v


def _assign(L, place, v, env):
    if isinstance(place, Sym):
        n = lname(place)
        e = env.find(n)
        if e is not None:
            e[n] = v
        else:
            L.vars[n] = v
        return
    h = head(place)
    if h in ('car', 'first'):
        lst = L.eval(place[1], env)
        lst[0] = v
        return
    if h in ('cdr', 'rest'):
        lst = L.eval(place[1], env)
        del lst[1:]
        lst.extend(v if isinstance(v, list) else [v])
        return
    if h in L.struct_slots:
        obj = L.eval(place[1], env)
        obj[L.struct_slots[h]] = v
        return
    if h == 'getf':
        plist = L.eval(place[1], env)
        plist = [] if null(plist) else list(plist)
        key = L.eval(place[2], env)
        for k in range(0, len(plist) - 1, 2):
            if eql(plist[k], key):
                plist[k + 1] = v
                break
        else:
            plist = [key, v] + plist
        L.assign(place[1], plist, env)
        return
    if h == 'gethash':
        table = L.eval(place[2], env)
        if not isinstance(table, HashTable):
            raise Unread('setf of gethash on no hash table')
        table[hash_key(L.eval(place[1], env))] = v
        return
    if h in ('char', 'aref', 'elt', 'nth'):
        target = L.eval(place[1] if h != 'nth' else place[2], env)
        k = L.eval(place[2] if h != 'nth' else place[1], env)
        if isinstance(target, MutStr):
            target.chars[k] = str(v)
        else:
            target[k] = v
        return
    raise Unread(f'setf of {lisp_text(place)}')


Lisp.assign = _assign


class MutStr(Str):
    """a string COPY-SEQ made, which SETF CHAR writes"""
    def __new__(cls, s):
        o = super().__new__(cls, s)
        o.chars = list(s)
        return o


class HashTable(dict):
    pass


def hash_key(k):
    if isinstance(k, Sym):
        return ('sym', str(k).lower())
    if isinstance(k, list):
        return ('list',) + tuple(hash_key(x) for x in k)
    return (type(k).__name__, k)


def b_gethash(L, a):
    t = a[1]
    if not isinstance(t, HashTable):
        if null(t):
            return Values([[], []])
        raise Unread('gethash on no hash table')
    k = hash_key(a[0])
    return Values([t[k], T]) if k in t else Values([a[2] if len(a) > 2 else [], []])


def text_of(s):
    return ''.join(s.chars) if isinstance(s, MutStr) else str(s)


def _setf(L, x, env):
    v = []
    for k in range(1, len(x) - 1, 2):
        v = L.eval(x[k + 1], env)
        L.assign(x[k], v, env)
    return v


def _if(L, x, env):
    if truthy(L.eval(x[1], env)):
        return L.eval(x[2], env)
    return L.progn(x[3:], env)


def _cond(L, x, env):
    for clause in x[1:]:
        v = L.eval(clause[0], env)
        if truthy(v):
            return L.progn(clause[1:], env) if len(clause) > 1 else v
    return []


def _case(L, x, env):
    v = L.eval(x[1], env)
    for clause in x[2:]:
        keys = clause[0]
        if is_sym(keys, 'otherwise') or is_sym(keys, 't'):
            return L.progn(clause[1:], env)
        keys = keys if isinstance(keys, list) else [keys]
        if any(eql(v, k) for k in keys):
            return L.progn(clause[1:], env)
    if head(x) == 'ecase':
        raise Unread(f'ecase: no clause for {lisp_text(v)}')
    return []


def _and(L, x, env):
    v = T
    for y in x[1:]:
        v = L.eval(y, env)
        if null(v):
            return []
    return v


def _or(L, x, env):
    for y in x[1:]:
        v = L.eval(y, env)
        if truthy(v):
            return v
    return []


def _when(L, x, env):
    c = truthy(L.eval(x[1], env))
    if head(x) == 'unless':
        c = not c
    return L.progn(x[2:], env) if c else []


def _dolist(L, x, env):
    var, lst = x[1][0], L.eval(x[1][1], env)
    e = Env(env)
    try:
        for item in ([] if null(lst) else list(lst)):
            e[lname(var)] = item
            L.progn([y for y in x[2:] if head(y) != 'declare'], e)
    except Return as r:
        if r.block == 'nil':
            return r.value
        raise
    e[lname(var)] = []
    return L.eval(x[1][2], e) if len(x[1]) > 2 else []


def _dotimes(L, x, env):
    var, count = x[1][0], L.eval(x[1][1], env)
    e = Env(env)
    for i in range(count):
        e[lname(var)] = i
        L.progn([y for y in x[2:] if head(y) != 'declare'], e)
    return L.eval(x[1][2], e) if len(x[1]) > 2 else []


def _push(L, x, env):
    v = L.eval(x[1], env)
    cur = L.eval(x[2], env)
    new = [v] + ([] if null(cur) else list(cur))
    L.assign(x[2], new, env)
    return new


def _pushnew(L, x, env):
    v = L.eval(x[1], env)
    cur = L.eval(x[2], env)
    cur = [] if null(cur) else list(cur)
    if not any(equal(v, c) for c in cur):
        cur = [v] + cur
        L.assign(x[2], cur, env)
    return cur


def _pop(L, x, env):
    cur = L.eval(x[1], env)
    if null(cur):
        return []
    L.assign(x[1], list(cur[1:]), env)
    return cur[0]


def _incf(L, x, env):
    v = L.eval(x[1], env) + (L.eval(x[2], env) if len(x) > 2 else 1) * (1 if head(x) == 'incf' else -1)
    L.assign(x[1], v, env)
    return v


def _block(L, x, env):
    try:
        return L.progn(x[2:], env)
    except Return as r:
        if r.block is not None and lname(r.block) == lname(x[1]):
            return r.value
        raise


def _return_from(L, x, env):
    raise Return(lname(x[1]), L.eval(x[2], env) if len(x) > 2 else [])


def _return(L, x, env):
    raise Return('nil', L.eval(x[1], env) if len(x) > 1 else [])


def _mvb(L, x, env):
    v = L.eval(x[2], env, mv=True)
    vals = v.values if isinstance(v, Values) else [v]
    e = Env(env)
    for k, name in enumerate(x[1]):
        e[lname(name)] = vals[k] if k < len(vals) else []
    return L.progn([y for y in x[3:] if head(y) != 'declare'], e)


def _dbind(L, x, env):
    e = Env(env)
    v = L.eval(x[2], env)
    L.bind(x[1], [] if null(v) else v, e, True)
    return L.progn([y for y in x[3:] if head(y) != 'declare'], e)


class Values:
    """several values (VALUES, GETHASH): the first where one is wanted, all to MULTIPLE-VALUE-BIND"""
    def __init__(self, vals):
        self.values = vals or [[]]


def _loop(L, x, env):
    """LOOP's clauses that xspe's macros use: for/as (in, on, from/to/below/by, = then, across), with, repeat,
    while/until, collect/append/nconc/sum/count (into), when/if/unless with else, do, finally return, return"""
    toks = x[1:]
    if not toks or not isinstance(toks[0], Sym) or lname(toks[0]) not in LOOP_WORDS:
        while True:  # the simple loop: its body until a return
            try:
                L.progn(toks, env)
            except Return as r:
                if r.block == 'nil':
                    return r.value
                raise
    e = Env(env)
    iters, body, final, acc = [], [], [], {'#': None}
    i = 0

    def word(k):
        return lname(toks[k]) if k < len(toks) and isinstance(toks[k], Sym) else None

    def parse_clause(k):
        """one accumulation/conditional/do clause at K -> (kind, data, next)"""
        w = word(k)
        if w in ('collect', 'collecting', 'append', 'appending', 'nconc', 'nconcing', 'sum', 'summing', 'count',
                 'counting', 'maximize', 'minimize'):
            expr, k2, into = toks[k + 1], k + 2, None
            if word(k2) == 'into':
                into, k2 = lname(toks[k2 + 1]), k2 + 2
            return ('acc', (w, expr, into), k2)
        if w in ('when', 'if', 'unless'):
            test = toks[k + 1]
            then, k2 = parse_clause(k + 2)[0:3:2], None
            c1 = parse_clause(k + 2)
            thens, k2 = [c1[:2]], c1[2]
            while word(k2) == 'and':
                c = parse_clause(k2 + 1)
                thens.append(c[:2])
                k2 = c[2]
            elses = []
            if word(k2) == 'else':
                c = parse_clause(k2 + 1)
                elses, k2 = [c[:2]], c[2]
                while word(k2) == 'and':
                    c = parse_clause(k2 + 1)
                    elses.append(c[:2])
                    k2 = c[2]
            if word(k2) == 'end':
                k2 += 1
            return ('if', (w == 'unless', test, thens, elses), k2)
        if w in ('do', 'doing'):
            forms, k2 = [], k + 1
            while k2 < len(toks) and isinstance(toks[k2], list):
                forms.append(toks[k2])
                k2 += 1
            return ('do', forms, k2)
        if w == 'return':
            return ('return', toks[k + 1], k + 2)
        raise Unread(f'loop clause {w}')

    while i < len(toks):
        w = word(i)
        if w in ('for', 'as'):
            var, kind = toks[i + 1], word(i + 2)
            if kind in ('in', 'on', 'across'):
                spec = {'var': var, 'kind': kind, 'expr': toks[i + 3], 'by': None}
                i += 4
                if word(i) == 'by':
                    spec['by'] = toks[i + 1]
                    i += 2
            elif kind in ('from', 'upfrom', 'downfrom', 'to', 'below', 'upto', 'downto', 'above', 'by'):
                spec = {'var': var, 'kind': 'num', 'from': 0, 'to': None, 'below': None, 'by': 1, 'down': False}
                i += 2
                while word(i) in ('from', 'upfrom', 'downfrom', 'to', 'upto', 'below', 'downto', 'above', 'by'):
                    ww = word(i)
                    if ww in ('from', 'upfrom'):
                        spec['from'] = toks[i + 1]
                    elif ww == 'downfrom':
                        spec['from'], spec['down'] = toks[i + 1], True
                    elif ww in ('to', 'upto'):
                        spec['to'] = toks[i + 1]
                    elif ww == 'downto':
                        spec['to'], spec['down'] = toks[i + 1], True
                    elif ww == 'below':
                        spec['below'] = toks[i + 1]
                    elif ww == 'above':
                        spec['below'], spec['down'] = toks[i + 1], True
                    else:
                        spec['by'] = toks[i + 1]
                    i += 2
            elif kind == '=':
                spec = {'var': var, 'kind': '=', 'expr': toks[i + 3], 'then': None}
                i += 4
                if word(i) == 'then':
                    spec['then'] = toks[i + 1]
                    i += 2
            else:
                raise Unread(f'loop for ... {kind}')
            iters.append(spec)
        elif w == 'with':
            var = toks[i + 1]
            if word(i + 2) == '=':
                e[lname(var)] = L.eval(toks[i + 3], e)
                i += 4
            else:
                e[lname(var)] = []
                i += 2
            while word(i) == 'and':
                var = toks[i + 1]
                e[lname(var)] = L.eval(toks[i + 3], e) if word(i + 2) == '=' else []
                i += 4 if word(i + 2) == '=' else 2
        elif w == 'repeat':
            iters.append({'kind': 'repeat', 'expr': toks[i + 1]})
            i += 2
        elif w in ('while', 'until'):
            body.append(('while' if w == 'while' else 'until', toks[i + 1]))
            i += 2
        elif w == 'finally':
            i += 1
            if word(i) == 'return':
                final.append(('return', toks[i + 1]))
                i += 2
            else:
                while i < len(toks) and isinstance(toks[i], list):
                    final.append(('do', toks[i]))
                    i += 1
        elif w == 'named':
            i += 2
        else:
            kind, data, i = parse_clause(i)
            body.append((kind, data))

    state = []
    for s in iters:
        if s['kind'] in ('in', 'on', 'across'):
            v = L.eval(s['expr'], e)
            s['seq'] = [] if null(v) else [Char(ch) for ch in text_of(v)] if isinstance(v, str) else list(v)
            s['pos'] = 0
        elif s['kind'] == 'num':
            s['cur'] = L.eval(s['from'], e)
            s['end'] = L.eval(s['to'], e) if s['to'] is not None else None
            s['lim'] = L.eval(s['below'], e) if s['below'] is not None else None
            s['step'] = L.eval(s['by'], e)
        elif s['kind'] == 'repeat':
            s['left'] = L.eval(s['expr'], e)
        state.append(s)
    lists = {}

    def accumulate(w, v, into):
        key = into or '#'
        if w in ('collect', 'collecting'):
            lists.setdefault(key, []).append(v)
        elif w in ('append', 'appending', 'nconc', 'nconcing'):
            lists.setdefault(key, []).extend([] if null(v) else list(v))
        elif w in ('sum', 'summing'):
            lists[key] = (lists.get(key) or 0) + v
        elif w in ('count', 'counting'):
            lists[key] = (lists.get(key) or 0) + (1 if truthy(v) else 0)
        elif w == 'maximize':
            lists[key] = v if lists.get(key) is None else max(lists[key], v)
        elif w == 'minimize':
            lists[key] = v if lists.get(key) is None else min(lists[key], v)
        if into:
            e[into] = lists[key]

    def run(kind, data):
        if kind == 'acc':
            w, expr, into = data
            accumulate(w, L.eval(expr, e), into)
        elif kind == 'if':
            neg, test, thens, elses = data
            c = truthy(L.eval(test, e))
            if neg:
                c = not c
            for k, d in (thens if c else elses):
                run(k, d)
        elif kind == 'do':
            L.progn(data, e)
        elif kind == 'return':
            raise Return('nil', L.eval(data, e))

    first = True
    try:
        while True:
            for s in state:
                if s['kind'] in ('in', 'on', 'across'):
                    if s['pos'] >= len(s['seq']):
                        raise StopIteration
                    val = s['seq'][s['pos']] if s['kind'] != 'on' else s['seq'][s['pos']:]
                    by = 1
                    if s['by'] is not None:
                        by = None  # (by #'cddr): step by the function's drop
                        f = s['by']
                        if isinstance(f, list) and head(f) == 'function' and lname(f[1]) in ('cddr', 'cdddr'):
                            by = 2 if lname(f[1]) == 'cddr' else 3
                        if by is None:
                            raise Unread('loop by a function')
                    s['pos'] += by
                    if isinstance(s['var'], list):
                        L.bind(s['var'], [] if null(val) else list(val), e, True, loose=True)
                    else:
                        e[lname(s['var'])] = val
                elif s['kind'] == 'num':
                    cur = s['cur']
                    if s['down']:
                        if (s['end'] is not None and cur < s['end']) or (s['lim'] is not None and cur <= s['lim']):
                            raise StopIteration
                    elif (s['end'] is not None and cur > s['end']) or (s['lim'] is not None and cur >= s['lim']):
                        raise StopIteration
                    e[lname(s['var'])] = cur
                    s['cur'] = cur - s['step'] if s['down'] else cur + s['step']
                elif s['kind'] == '=':
                    v = L.eval(s['expr'] if first or s['then'] is None else s['then'], e)
                    if isinstance(s['var'], list):
                        L.bind(s['var'], [] if null(v) else list(v), e, True, loose=True)
                    else:
                        e[lname(s['var'])] = v
                elif s['kind'] == 'repeat':
                    if s['left'] <= 0:
                        raise StopIteration
                    s['left'] -= 1
            first = False
            for kind, data in body:
                if kind == 'while':
                    if null(L.eval(data, e)):
                        raise StopIteration
                elif kind == 'until':
                    if truthy(L.eval(data, e)):
                        raise StopIteration
                else:
                    run(kind, data)
    except StopIteration:
        pass
    except Return as r:
        if r.block == 'nil':
            return r.value
        raise
    for kind, f in final:
        if kind == 'return':
            return L.eval(f, e)
        L.eval(f, e)
    v = lists.get('#')
    return [] if v is None else v


LOOP_WORDS = {'for', 'as', 'with', 'repeat', 'while', 'until', 'collect', 'collecting', 'append', 'appending',
              'nconc', 'do', 'doing', 'when', 'if', 'unless', 'finally', 'return', 'sum', 'count', 'named',
              'maximize', 'minimize'}


def _lambda(L, x, env):
    return Fn(L, x[1], x[2:], env)


def _function(L, x, env):
    return L.function(x[1], env)


SPECIAL = {
    'quote': lambda L, x, env: x[1],
    'quasiquote': lambda L, x, env: L.quasi(x[1], env),
    'function': _function, 'lambda': _lambda,
    'if': _if, 'cond': _cond, 'case': _case, 'ecase': _case, 'and': _and, 'or': _or, 'when': _when,
    'unless': _when, 'progn': lambda L, x, env: L.progn(x[1:], env),
    'eval-when': lambda L, x, env: L.progn(x[2:], env),
    'let': _let(False), 'let*': _let(True), 'flet': _flet, 'labels': _flet, 'macrolet': _macrolet,
    'setq': _setq, 'setf': _setf, 'push': _push, 'pushnew': _pushnew, 'pop': _pop, 'incf': _incf, 'decf': _incf,
    'dolist': _dolist, 'dotimes': _dotimes, 'loop': _loop, 'block': _block, 'return-from': _return_from,
    'return': _return, 'multiple-value-bind': _mvb, 'destructuring-bind': _dbind,
    'declare': lambda L, x, env: [],
    'nth-value': lambda L, x, env: _nth_value(L.eval(x[1], env), L.eval(x[2], env, mv=True)), 'the': lambda L, x, env: L.eval(x[2], env),
    'assert': lambda L, x, env: [], 'check-type': lambda L, x, env: [],
    'error': lambda L, x, env: (_ for _ in ()).throw(Unread('the macro refuses it: ' + _error_text(L, x, env))),
}


def _nth_value(k, v):
    vals = v.values if isinstance(v, Values) else [v]
    return vals[k] if k < len(vals) else []


def _error_text(L, x, env):
    try:
        args = [L.eval(a, env) for a in x[1:]]
        return lisp_format(args[0], args[1:]) if isinstance(args[0], str) else lisp_text(args[0])
    except Exception:  # the message itself can't be made
        return lisp_text(x)


def _key(L, args, name, default=None):
    for k in range(0, len(args) - 1):
        if isinstance(args[k], Sym) and lname(args[k]) == name:
            return args[k + 1]
    return default


def _seq_args(args, n):
    """the first N arguments and the keywords after them"""
    return args[:n], args[n:]


def _keyed(L, kw):
    key = _key(L, kw, ':key')
    test = _key(L, kw, ':test')
    kf = (lambda v: L.call(key, [v])) if key is not None and truthy(key) else (lambda v: v)
    tf = (lambda a, b: truthy(L.call(test, [a, b]))) if test is not None else eql
    return kf, tf


def b_find(L, args):
    (item, seq), kw = _seq_args(args, 2)
    kf, tf = _keyed(L, kw)
    for v in ([] if null(seq) else seq):
        if tf(item, kf(v)):
            return v
    return []


def b_member(L, args):
    (item, seq), kw = _seq_args(args, 2)
    kf, tf = _keyed(L, kw)
    seq = [] if null(seq) else list(seq)
    for k, v in enumerate(seq):
        if tf(item, kf(v)):
            return seq[k:]
    return []


def b_assoc(L, args):
    (item, seq), kw = _seq_args(args, 2)
    kf, tf = _keyed(L, kw)
    for v in ([] if null(seq) else seq):
        if isinstance(v, list) and v and tf(item, kf(v[0])):
            return v
    return []


def b_position(L, args):
    (item, seq), kw = _seq_args(args, 2)
    kf, tf = _keyed(L, kw)
    seq = list(text_of(seq)) if isinstance(seq, str) else ([] if null(seq) else seq)
    seq = [Char(c) if isinstance(c, str) and not isinstance(c, (Sym, Char)) else c for c in seq]
    rng = range(len(seq) - 1, -1, -1) if truthy(_key(L, kw, ':from-end', [])) else range(len(seq))
    for k in rng:
        if tf(item, kf(seq[k])):
            return k
    return []


def b_remove(L, args, neg=False, pred=False):
    (item, seq), kw = _seq_args(args, 2)
    kf, tf = _keyed(L, kw)
    if isinstance(seq, str):
        chars = [Char(ch) for ch in text_of(seq)]
        keep = b_remove(L, [item, chars] + kw, neg, pred)
        return Str(''.join(keep))
    seq = [] if null(seq) else seq
    if pred:
        keep = [v for v in seq if truthy(L.call(item, [kf(v)])) == neg]
    else:
        keep = [v for v in seq if not tf(item, kf(v))]
    return keep


def b_mapcar(L, args):
    fn, lists = args[0], [[] if null(a) else list(a) for a in args[1:]]
    return [L.call(fn, list(vals)) for vals in zip(*lists)]


def b_mapcan(L, args):
    out = []
    for v in b_mapcar(L, args):
        out.extend([] if null(v) else v)
    return out


def b_subst(L, args):
    new, old, tree = args[0], args[1], args[2]

    def walk(t):
        if eql(t, old) or (isinstance(old, Sym) and isinstance(t, Sym) and lname(t) == lname(old)):
            return new
        return [walk(y) for y in t] if isinstance(t, list) else t
    return walk(tree)


def b_sublis(L, args):
    alist, tree = args[0], args[1]

    def walk(t):
        for pair in alist:
            if eql(t, pair[0]):
                return pair[1] if len(pair) == 2 else pair[1:]
        return [walk(y) for y in t] if isinstance(t, list) else t
    return walk(tree)


def b_intern(L, args):
    return Sym(text_of(args[0]))


def b_concatenate(L, args):
    kind = lname(args[0])
    if kind == 'string':
        return Str(''.join(text_of(a) if isinstance(a, str) else ''.join(a) for a in args[1:] if not null(a) or
                           isinstance(a, str)))
    out = []
    for a in args[1:]:
        out.extend([] if null(a) else a)
    return out


def b_subseq(L, args):
    s, start = args[0], args[1]
    end = args[2] if len(args) > 2 and truthy(args[2]) else None
    if isinstance(s, str):
        return Str(text_of(s)[start:end])
    return list(s[start:end])


def b_search(L, args):
    a, b = args[0], args[1]
    if isinstance(a, str) and isinstance(b, str):
        k = text_of(b).find(text_of(a))
        return k if k >= 0 else []
    raise Unread('search of lists')


def b_parse_integer(L, args):
    s = text_of(args[0])
    start = _key(L, args[1:], ':start', 0)
    end = _key(L, args[1:], ':end', None)
    radix = _key(L, args[1:], ':radix', 10)
    return int(s[start:end if truthy(end) else None], radix)


def b_getf(L, args):
    plist, key = args[0], args[1]
    plist = [] if null(plist) else plist
    for k in range(0, len(plist) - 1, 2):
        if eql(plist[k], key):
            return plist[k + 1]
    return args[2] if len(args) > 2 else []


def b_make_string(L, args):
    return Str(str(_key(L, args[1:], ':initial-element', ' ')) * args[0])


def b_length(L, args):
    a = args[0]
    return 0 if null(a) and not isinstance(a, str) else len(text_of(a)) if isinstance(a, str) else len(a)


def b_nth(L, args):
    k, lst = args
    lst = [] if null(lst) else lst
    return lst[k] if k < len(lst) else []


def b_char(L, args):
    return Char(text_of(args[0])[args[1]])


def b_cxr(path):
    def f(L, args):
        v = args[0]
        for op in reversed(path):
            if null(v):
                return []
            if not isinstance(v, list):
                raise Unread(f'c{path}r of an atom')
            v = v[0] if op == 'a' else v[1:]
        return v
    return f


def nthf(k):
    def f(L, args):
        v = args[0]
        if null(v):
            return []
        return v[k] if k < len(v) else []
    return f


def b_list_star(L, args):
    last = args[-1]
    return list(args[:-1]) + ([] if null(last) else list(last) if isinstance(last, list) else [last])


def b_append(L, args):
    out = []
    for a in args:
        out.extend([] if null(a) else list(a) if isinstance(a, list) else [a])
    return out


def b_cons(L, args):
    a, d = args
    return [a] + ([] if null(d) else list(d) if isinstance(d, list) else [d])


def b_reverse(L, args):
    a = args[0]
    return Str(text_of(a)[::-1]) if isinstance(a, str) else ([] if null(a) else list(reversed(a)))


def b_string(L, args):
    a = args[0]
    return Str(symbol_name(a)) if isinstance(a, Sym) or null(a) else Str(text_of(a))


def b_gensym(L, args):
    L.steps += 1
    return Sym(f'#:g{L.steps}')


def b_remove_dups(L, args):
    (seq,), kw = _seq_args(args, 1)
    kf, tf = _keyed(L, kw)
    out = []
    for v in ([] if null(seq) else seq):
        out = [o for o in out if not tf(kf(o), kf(v))] + [v]
    return out


def _string_part(L, a, k):
    s = text_of(b_string(L, [a[k]]))
    start = _key(L, a[2:], f':start{k + 1}', 0)
    end = _key(L, a[2:], f':end{k + 1}', None)
    return s[start:end if truthy(end) else None]


def b_reduce(L, a):
    fn, seq = a[0], [] if null(a[1]) else list(a[1])
    key = _key(L, a[2:], ':key')
    if key is not None and truthy(key):
        seq = [L.call(key, [v]) for v in seq]
    init = _key(L, a[2:], ':initial-value', None)
    if init is not None:
        seq = [init] + seq
    if not seq:
        return L.call(fn, [])
    acc = seq[0]
    for v in seq[1:]:
        acc = L.call(fn, [acc, v])
    return acc


def b_format(a):
    if not null(a[0]):
        raise Unread('format to a stream')
    return Str(lisp_format(text_of(a[1]), a[2:]))


def num(f):
    return lambda L, a: f(*a)


BUILTINS = {
    'list': lambda L, a: list(a), 'list*': b_list_star, 'cons': b_cons, 'append': b_append,
    'car': b_cxr('a'), 'cdr': b_cxr('d'), 'caar': b_cxr('aa'), 'cadr': b_cxr('ad'), 'cdar': b_cxr('da'),
    'cddr': b_cxr('dd'), 'caddr': b_cxr('add'), 'cdddr': b_cxr('ddd'), 'cadddr': b_cxr('addd'),
    'first': nthf(0), 'second': nthf(1), 'third': nthf(2), 'fourth': nthf(3), 'fifth': nthf(4), 'sixth': nthf(5),
    'rest': b_cxr('d'), 'nth': b_nth, 'nthcdr': lambda L, a: [] if null(a[1]) else list(a[1][a[0]:]),
    'last': lambda L, a: [] if null(a[0]) else [a[0][-1]], 'butlast': lambda L, a: [] if null(a[0]) else a[0][:-1],
    'length': b_length, 'reverse': b_reverse, 'nreverse': b_reverse, 'copy-list': lambda L, a: list(a[0]) if a[0] else [],
    'copy-seq': lambda L, a: MutStr(text_of(a[0])) if isinstance(a[0], str) else list(a[0]),
    'null': lambda L, a: lbool(null(a[0])), 'not': lambda L, a: lbool(null(a[0])),
    'consp': lambda L, a: lbool(isinstance(a[0], list) and len(a[0]) > 0),
    'listp': lambda L, a: lbool(isinstance(a[0], list) or null(a[0])),
    'atom': lambda L, a: lbool(not (isinstance(a[0], list) and a[0])),
    'symbolp': lambda L, a: lbool(isinstance(a[0], Sym) or null(a[0])),
    'keywordp': lambda L, a: lbool(isinstance(a[0], Sym) and str(a[0]).startswith(':')),
    'stringp': lambda L, a: lbool(isinstance(a[0], str) and not isinstance(a[0], (Sym, Char))),
    'integerp': lambda L, a: lbool(isinstance(a[0], int)), 'numberp': lambda L, a: lbool(isinstance(a[0], int)),
    'characterp': lambda L, a: lbool(isinstance(a[0], Char)),
    'eq': lambda L, a: lbool(eql(a[0], a[1])), 'eql': lambda L, a: lbool(eql(a[0], a[1])),
    'equal': lambda L, a: lbool(equal(a[0], a[1])), 'equalp': lambda L, a: lbool(equal(a[0], a[1])),
    'string=': lambda L, a: lbool(_string_part(L, a, 0) == _string_part(L, a, 1)),
    'string-equal': lambda L, a: lbool(text_of(b_string(L, [a[0]])).lower() == text_of(b_string(L, [a[1]])).lower()),
    'char=': lambda L, a: lbool(all(str(x) == str(a[0]) for x in a)),
    'char-equal': lambda L, a: lbool(all(str(x).lower() == str(a[0]).lower() for x in a)),
    'char-downcase': lambda L, a: Char(str(a[0]).lower()), 'char-upcase': lambda L, a: Char(str(a[0]).upper()),
    'digit-char-p': lambda L, a: int(str(a[0]), a[1] if len(a) > 1 else 10) if str(a[0]).isalnum() and
    str(a[0]).lower() in '0123456789abcdefghijklmnopqrstuvwxyz'[:a[1] if len(a) > 1 else 10] else [],
    '=': lambda L, a: lbool(all(x == a[0] for x in a)), '/=': lambda L, a: lbool(a[0] != a[1]),
    '<': lambda L, a: lbool(all(x < y for x, y in zip(a, a[1:]))),
    '>': lambda L, a: lbool(all(x > y for x, y in zip(a, a[1:]))),
    '<=': lambda L, a: lbool(all(x <= y for x, y in zip(a, a[1:]))),
    '>=': lambda L, a: lbool(all(x >= y for x, y in zip(a, a[1:]))),
    '+': lambda L, a: sum(a), '-': lambda L, a: -a[0] if len(a) == 1 else a[0] - sum(a[1:]),
    '*': lambda L, a: __import__('math').prod(a), '1+': lambda L, a: a[0] + 1, '1-': lambda L, a: a[0] - 1,
    'floor': lambda L, a: a[0] // (a[1] if len(a) > 1 else 1), 'truncate': lambda L, a: int(a[0] / (a[1] if len(a) > 1 else 1)),
    'mod': lambda L, a: a[0] % a[1], 'rem': lambda L, a: a[0] % a[1], 'max': lambda L, a: max(a), 'min': lambda L, a: min(a),
    'ash': lambda L, a: a[0] << a[1] if a[1] >= 0 else a[0] >> -a[1],
    'logand': lambda L, a: __import__('functools').reduce(lambda x, y: x & y, a, -1),
    'logior': lambda L, a: __import__('functools').reduce(lambda x, y: x | y, a, 0),
    'logxor': lambda L, a: __import__('functools').reduce(lambda x, y: x ^ y, a, 0),
    'lognot': lambda L, a: ~a[0],
    # the ones of a number's two's complement: of a negative one, its zeros
    'logcount': lambda L, a: bin(a[0] if a[0] >= 0 else ~a[0]).count('1'), 'logbitp': lambda L, a: lbool((a[1] >> a[0]) & 1),
    'ldb': lambda L, a: (a[1] >> a[0][1]) & ((1 << a[0][0]) - 1), 'byte': lambda L, a: [a[0], a[1]],
    'integer-length': lambda L, a: a[0].bit_length() if a[0] >= 0 else (~a[0]).bit_length(),
    'zerop': lambda L, a: lbool(a[0] == 0), 'plusp': lambda L, a: lbool(a[0] > 0), 'minusp': lambda L, a: lbool(a[0] < 0),
    'evenp': lambda L, a: lbool(a[0] % 2 == 0), 'oddp': lambda L, a: lbool(a[0] % 2 == 1),
    'abs': lambda L, a: abs(a[0]), 'expt': lambda L, a: a[0] ** a[1],
    'format': lambda L, a: b_format(a),
    'intern': b_intern, 'make-symbol': b_intern, 'symbol-name': lambda L, a: Str(symbol_name(a[0])),
    'string': b_string, 'string-downcase': lambda L, a: Str(text_of(b_string(L, a)).lower()),
    'string-upcase': lambda L, a: Str(text_of(b_string(L, a)).upper()),
    'string-trim': lambda L, a: Str(text_of(a[1]).strip(''.join(a[0]) if isinstance(a[0], list) else text_of(a[0]))),
    'concatenate': b_concatenate, 'subseq': b_subseq, 'search': b_search, 'char': b_char, 'schar': b_char,
    'aref': lambda L, a: b_char(L, a) if isinstance(a[0], str) else a[0][a[1]], 'elt': lambda L, a: a[0][a[1]],
    'parse-integer': b_parse_integer, 'make-string': b_make_string,
    'find': b_find, 'member': b_member, 'assoc': b_assoc, 'position': b_position,
    'remove': b_remove, 'delete': b_remove,
    'remove-if': lambda L, a: b_remove(L, a, neg=False, pred=True),
    'remove-if-not': lambda L, a: b_remove(L, a, neg=True, pred=True),
    'find-if': lambda L, a: next((v for v in ([] if null(a[1]) else a[1]) if truthy(L.call(a[0], [v]))), []),
    'some': lambda L, a: next((r for r in (L.call(a[0], list(v)) for v in zip(*a[1:])) if truthy(r)), []),
    'every': lambda L, a: lbool(all(truthy(L.call(a[0], list(v))) for v in zip(*a[1:]))),
    'count-if': lambda L, a: sum(1 for v in a[1] if truthy(L.call(a[0], [v]))),
    'count': lambda L, a: sum(1 for v in a[1] if eql(v, a[0])),
    'remove-duplicates': b_remove_dups, 'mapcar': b_mapcar, 'mapcan': b_mapcan,
    'mapc': lambda L, a: (b_mapcar(L, a), a[1])[1],
    'funcall': lambda L, a: L.call(a[0], a[1:]), 'apply': lambda L, a: L.call(a[0], list(a[1:-1]) + list(a[-1] or [])),
    'subst': b_subst, 'sublis': b_sublis, 'getf': b_getf, 'gensym': b_gensym, 'gentemp': b_gensym,
    'identity': lambda L, a: a[0], 'values': lambda L, a: Values(list(a)) if len(a) != 1 else a[0],
    'reduce': lambda L, a: b_reduce(L, a),
    'vector': lambda L, a: list(a), 'coerce': lambda L, a: list(text_of(a[0])) if isinstance(a[0], str) and lname(a[1]) == 'list' else a[0],
    'string-left-trim': lambda L, a: Str(text_of(a[1]).lstrip(text_of(a[0]))),
    'string-right-trim': lambda L, a: Str(text_of(a[1]).rstrip(text_of(a[0]))),
    'union': lambda L, a: list(a[0] or []) + [x for x in (a[1] or []) if not any(eql(x, y) for y in (a[0] or []))],
    'intersection': lambda L, a: [x for x in (a[0] or []) if any(eql(x, y) for y in (a[1] or []))],
    'set-difference': lambda L, a: [x for x in (a[0] or []) if not any(eql(x, y) for y in (a[1] or []))],
    'sort': lambda L, a: sorted(a[0], key=__import__('functools').cmp_to_key(
        lambda x, y: -1 if truthy(L.call(a[1], [x, y])) else 1 if truthy(L.call(a[1], [y, x])) else 0)),
    'stable-sort': lambda L, a: BUILTINS['sort'](L, a),
    'warn': lambda L, a: [], 'symbol-package': lambda L, a: T, 'find-package': lambda L, a: T,
    '/': lambda L, a: (a[0] // a[1] if a[0] % a[1] == 0 else Unread('a ratio')) if len(a) == 2 else Unread('/'),
    'macroexpand-1': lambda L, a: L.expand1(a[0]) if isinstance(a[0], list) and a[0] and lname(a[0][0]) in L.macros
    else a[0], 'make-hash-table': lambda L, a: HashTable(), 'gethash': b_gethash,
    'remhash': lambda L, a: lbool(a[1].pop(hash_key(a[0]), None) is not None),
    'hash-table-count': lambda L, a: len(a[0]),
}
BUILTINS['string-capitalize'] = lambda L, a: Str(text_of(a[0]).title())


# ---- encodings ----------------------------------------------------------------------------------------------

class Enc:
    def __init__(self, width, fields, bits, should=None):
        self.width, self.fields, self.bits, self.should = width, fields, bits, should or {}


def parse_encoding(s):
    """xspe's encoding strings (src/core/isa.lisp, PARSE-ENCODING): MSB first, spaces and | apart; 0/1 a fixed bit,
    . or - a bit not decoded, NAME:WIDTH a field -> Enc, or None when S is not one"""
    toks = [t for t in re.split(r'[\s|]+', str(s)) if t]
    if not toks:
        return None
    parts, width = [], 0
    for t in toks:
        m = re.fullmatch(r'([^:\s]+):(\d+)', t)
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


def fixed(enc, name, value):
    """ENC with its field NAME set to VALUE (a field that the encoding fixes: its bits under its name)"""
    for n, lo, w in enc.fields:
        if n.lower() == name.lower():
            bits = dict(enc.bits)
            for k in range(w):
                bits[lo + k] = str((value >> k) & 1)
            return Enc(enc.width, enc.fields, bits, enc.should)
    raise Unread(f'no field {name}')


def field_enc(width, fields, bits=None):
    """an Enc of fields (name, lo, width), or None where they overlap (a table shows them then)"""
    seen = set()
    for n, lo, w in fields:
        span = set(range(lo, lo + w))
        if span & seen or lo + w > width:
            return None
        seen |= span
    return Enc(width, sorted(fields, key=lambda t: -t[1]), bits or {})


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


def hexs(v, digits=0):
    return f'0x{v:0{digits}X}' if isinstance(v, int) else lisp_text(v)


def bits_text(lo, hi):
    return f'{hi}:{lo}' if hi != lo else f'{lo}'


# ---- what a form defines: items --------------------------------------------------------------------------------

class Item:
    """one instruction, method, register or command: its encodings [(label, Enc)], facts [(name, value)], a table
    of its fields [(bits, name, more)], and why it has none (REASON)"""
    def __init__(self, name, encs=(), facts=(), reason='', table=False, doc='', asm='', fields=(), link=None):
        self.name, self.encs, self.facts, self.reason = str(name), list(encs), list(facts), reason
        self.table, self.doc, self.asm, self.fields, self.link = table, doc, asm, list(fields), link

    @property
    def kind(self):
        if self.encs:
            return 'diagram'
        if self.link:
            return 'link'
        if self.facts or self.fields:
            return 'facts'
        return 'none'


def opt_doc(opts):
    d = opts.get(':doc')
    return str(d[0]) if d and isinstance(d[0], Str) else ''


def opt_asm(opts):
    a = opts.get(':asm')
    return ' '.join(str(x) if isinstance(x, Str) else lisp_text(x) for x in a) if a else ''


def kw_of(args):
    """a form's trailing keyword arguments (:key value ...) -> {':key': value}"""
    out, k = {}, 0
    while k < len(args) - 1:
        if isinstance(args[k], Sym) and str(args[k]).startswith(':'):
            out[str(args[k]).lower()] = args[k + 1]
            k += 2
        else:
            k += 1
    return out


def show(v):
    if isinstance(v, Str):
        return str(v)
    if isinstance(v, list):
        return ' '.join(show(x) for x in v)
    return str(v).lower().lstrip(':') if isinstance(v, Sym) else str(v)


class Model:
    """one ISA: its files' forms, its macros and functions (with src/core's), its tables"""

    def __init__(self, xspe, isa, core, directory):
        self.isa, self.dir = isa, os.path.join(xspe, 'src', directory)
        self.files = load_order(self.dir)
        self.forms, self.texts = {}, {}
        self.lisp = Lisp()
        for f in core:
            self.lisp.define(f)
        self.own_macros = set()
        for rel in self.files:
            text = open(os.path.join(self.dir, rel), encoding='utf-8').read()
            self.texts[rel] = text
            self.forms[rel] = read_forms(text)
            for f, _, _ in self.forms[rel]:
                self.lisp.define(f)
                self.note_macros(f)
        self.lisp.natives['a64-encoding-with'] = self.a64_encoding_with
        self.tables = {}        # a table's head -> [(name, encoding, kw, rel)]
        self.table_vars = {}    # a table's head -> the variable its macro fills
        self.find_tables()
        heads = set(self.tables)
        self.table_makers = {n for n in self.own_macros if n not in heads and n in self.lisp.macros and
                             any(t in lisp_text(self.lisp.macros[n][1]).lower() for t in heads)}
        self.model_makers = {n for n in self.own_macros if n in self.lisp.macros and
                             '(defmodel' in lisp_text(self.lisp.macros[n][1]).lower()}
        self.registries = {n for n in self.own_macros if n not in heads and n in self.lisp.macros and
                           re.search(r'`\(eval-when .*\((setq|push|setf) ', lisp_text(self.lisp.macros[n][1]).lower())}
        self.extra = {}         # other generated tables: (kind, name) -> data
        for rel in self.files:
            for f, _, _ in self.forms[rel]:
                self.record(f, rel)

    def note_macros(self, f):
        h = head(f)
        if h in ('eval-when', 'progn'):
            for x in f[1:]:
                self.note_macros(x)
        elif h == 'defmacro' and len(f) > 2:
            self.own_macros.add(lname(f[1]))

    def find_tables(self):
        """the encoding tables: a macro (NAME ENCODING &key ...) that records its arguments in a variable"""
        for name, (params, body) in self.lisp.macros.items():
            if name not in self.own_macros or not isinstance(params, list) or len(params) < 2:
                continue
            if not (isinstance(params[1], Sym) and lname(params[1]) == 'encoding' and lname(params[0]) == 'name'):
                continue
            text = lisp_text(body).lower()
            if 'definsn' in text:
                continue
            for x in walk_forms(body):
                if head(x) == 'setq' and len(x) > 2 and isinstance(x[1], Sym) or \
                        head(x) == 'push' and len(x) > 2 and isinstance(x[2], Sym):
                    self.tables[name] = []
                    self.table_vars[name] = lname(x[1] if head(x) == 'setq' else x[2])
                    break
        for name in set(TABLE_USERS.values()):  # a table whose definer is elsewhere: its rows are (NAME STRING ...)
            self.tables.setdefault(name, [])

    def record(self, f, rel):
        h = head(f)
        if h in self.table_makers:
            try:
                exp = self.lisp.expand1(f)
            except Exception:  # noqa: BLE001 - its rows are then not in the table
                return
            for x in (exp[1:] if head(exp) == 'progn' else [exp]):
                if head(x) in self.tables:
                    self.record(x, rel)
            return
        if h == 'defmodel' or h in self.model_makers:
            try:  # the ISA's models, which the macros that make an instruction per model read
                self.lisp.steps = 0
                exp = self.lisp.expand1(f)
                for x in ([exp] if head(exp) != 'progn' else exp[1:]):
                    if head(x) == 'defmodel':
                        self.lisp.eval(self.lisp.expand1(x), Env())
                    elif head(x) == 'eval-when' and 'register-model' in lisp_text(x):
                        self.lisp.eval(x, Env())
            except Exception:  # noqa: BLE001 - the model is then not loaded
                pass
        if h in self.registries:
            try:  # what the form records, for the functions of the ISA's other macros that read it
                self.lisp.steps = 0
                self.lisp.eval(self.lisp.expand1(f), Env())
            except Exception:  # noqa: BLE001 - its record is then not there
                pass
        if h in self.tables and len(f) > 2:
            kw = kw_of(f[3:])
            self.tables[h].append((lname(f[1]), f[2], kw, rel))
            if h not in self.table_vars:
                return
            try:  # the variable as the macro fills it, for the functions that read it (DEFSM86-ALU ...)
                exp = self.lisp.expand1(f)
                self.fill(h, exp)
            except Exception:  # noqa: BLE001 - a row that can't be run is still shown
                pass
        elif h == 'defrdnafmt' and len(f) > 3:
            self.extra[('rdnafmt', rel, lname(f[1]))] = (f[2], f[3])
        elif h == 'defgcnformat':
            kw = kw_of(f[2:])
            self.extra[('gcnformat', lname(f[1]))] = kw
        elif h == 'defr7format':
            self.extra[('r7format', lname(f[1]))] = kw_of(f[2:]).get(':fields', [])
        elif h == 'defadreno-bitset':
            self.extra[('bitset', str(f[1]))] = [x for x in f[2:] if isinstance(x, list)]
        elif h == 'defi915-encoding':
            self.extra[('i915enc', str(f[1]))] = kw_of(f[2:])
        elif h == 'defir3-root':
            self.extra[('ir3root', str(f[1]))] = f[2]
        elif h == 'spv-inst':
            self.extra[('spv', str(f[1]))] = f
        elif h == 'spv-ext-inst':  # (defspv (glsl Name)) names one: spv-op-designator, src/isa/spirv/sem.lisp
            self.extra[('spv', f'{f[1]} {f[2]}'.lower())] = f
        elif h in ('vk-command', 'dx12-command', 'mtl-command'):
            key = str(f[1]) if h == 'vk-command' else f'{f[1]}::{f[2]}'
            self.extra[('cmd', key)] = (h, f)
        elif h == 'defvdfields':
            self.extra[('vdfields', lname(f[1]))] = f
        elif h == 'defm6502':
            self.extra.setdefault(('m6502bits',), set()).add(kw_of(f[2:]).get(':insn-bits'))

    def fill(self, h, exp):
        var = self.table_vars[h]
        def run(x, env):
            hx = head(x)
            if hx == 'eval-when':
                for y in x[2:]:
                    run(y, env)
            elif hx == 'progn':
                for y in x[1:]:
                    run(y, env)
            elif hx in ('let', 'let*') and len(x) > 1 and isinstance(x[1], list):
                sub = Env(env)
                for b in x[1]:
                    if isinstance(b, list) and b:
                        k = lname(b[0])
                        src = sub if hx == 'let*' else env
                        sub[k] = self.lisp.eval(b[1], src) if len(b) > 1 else NIL
                    elif isinstance(b, Sym):
                        sub[lname(b)] = NIL
                for y in x[2:]:
                    run(y, sub)
            elif hx == 'setq' and len(x) == 3 and lname(x[1]) == var and head(x[2]) == 'cons':
                cur = self.lisp.vars.get(var)
                cur = [] if cur is None or null(cur) else cur
                row = self.lisp.eval(x[2][1], env)
                rm = x[2][2]
                if head(rm) == 'remove':
                    cur = [r for r in cur if not eql(r[0], row[0])]
                elif head(rm) == 'remove-if':  # by the name and the models (the third), as the lambda compares
                    cur = [r for r in cur if not (eql(r[0], row[0]) and equal(r[2], row[2]))]
                self.lisp.vars[var] = [row] + cur
            elif hx == 'push' and len(x) == 3 and lname(x[2]) == var:
                cur = self.lisp.vars.get(var)
                cur = [] if cur is None or null(cur) else cur
                self.lisp.vars[var] = [self.lisp.eval(x[1], env)] + cur
            elif hx == 'setf' and len(x) == 3 and head(x[1]) == 'gethash':
                self.lisp.eval(x, env)
            elif isinstance(x, list):
                for y in x[1:]:
                    if isinstance(y, list):
                        run(y, env)
        run(exp, Env())

    # -- encodings as the ISA's own functions build them --
    def rows(self, table, name):
        return [r for r in self.tables.get(table, []) if r[0] == lname(name)]

    def a64_encoding_with(self, name, fixes):
        """src/isa/a64/defa.lisp's A64-ENCODING-WITH: BASE's encoding with the bits FIXES ((bit value) ...) fixed"""
        rows = self.rows('defa64enc', name)
        if not rows:
            raise Unread(f'no a64 encoding {lname(name)}')
        fixes = {int(b): int(v) for b, v in ([] if null(fixes) else fixes)}
        pos, out = 32, []
        for tok in str(rows[0][1]).split():
            if ':' in tok:
                w = int(tok.split(':')[1])
                fix = fixes.get(pos - 1)
                if fix is not None and w != 1:
                    raise Unread(f'a64-encoding-with: bit {pos - 1} of {name} is in the field {tok}')
                out.append(str(fix) if fix is not None else tok)
                pos -= w
            else:
                chars = list(tok)
                for i in range(len(chars)):
                    fix = fixes.get(pos - 1 - i)
                    if fix is not None:
                        if chars[i] not in '.-':
                            raise Unread(f'a64-encoding-with: bit {pos - 1 - i} of {name} is fixed already')
                        chars[i] = str(fix)
                out.append(''.join(chars))
                pos -= len(chars)
        return Str(' '.join(out))


def walk_forms(x):
    yield x
    if isinstance(x, list):
        for y in x:
            if isinstance(y, list):
                yield from walk_forms(y)


# the definers that take their encoding from a table by name (each one's macro: (definsn ISA NAME (X-ENCODING
# NAME) ...), per model where the table names models)
TABLE_USERS = {'defa64': 'defa64enc', 'defa32': 'defa32enc', 'deft32': 'defa32enc', 'deft16': 'defa32enc',
               'defsm53': 'defsm53enc', 'defsm86': 'defsm86enc', 'defsm89': 'defsm89enc', 'defalpha': 'defalphaenc',
               'defm68k': 'defm68kenc', 'defpdp11': 'defpdp11enc', 'defsh': 'defshenc', 'defvax': 'defvaxenc',
               'defgcdsp': 'defgcdspenc', 'defgcdspx': 'defgcdspext', 'defrv': 'defrvenc', 'defmips': 'defmipsenc',
               'defps': 'defppcenc', 'defs390': 'defs390enc', 'deftricore': 'deftricoreenc'}


def models_label(kw):
    for k in (':in', ':ext', ':set'):
        if k in kw:
            v = kw[k]
            return ', '.join(show(x) for x in v) if isinstance(v, list) else show(v)
    return ''


def table_facts(kw):
    return [(k.lstrip(':'), show(v)) for k, v in kw.items() if k not in (':in',) and not null(v)]


def no_encoding(name, reason):
    return Item(name, reason=reason)


def r_definsn(m, f, rel):
    args = f[1:]
    if len(args) > 2 and isinstance(args[2], str):
        e = parse_encoding(args[2])
        opts = options(f)
        if e:
            isa = lname(args[0]) if isinstance(args[0], Sym) else ''
            it = Item(args[1], [(isa, e)], doc=opt_doc(opts), asm=opt_asm(opts))
            it.by_isa = True  # its label is the ISA: shown only where a macro makes it for several models
            return [it]
        return [Item(args[1], reason=f'the encoding string {lisp_text(args[2])!s} is not one PARSE-ENCODING reads')]
    return [Item(args[1] if len(args) > 1 else '?', reason='DEFINSN with no encoding string')]


def r_table_user(m, f, rel):
    """DEFSM86 NAME ... and its kin: the encoding of NAME in the table, one per model that has it"""
    h = head(f)
    table = TABLE_USERS[h]
    name = lname(f[1])
    opts = options(f)
    only = opts.get(':only')
    only = {lname(x) for x in only} if only else None
    rows = m.rows(table, name)
    if not rows:
        if h in ('defmips', 'defrv'):  # its loop over the models makes nothing for a name the table hasn't
            return []
        return [Item(name, reason=f'{h}: no {name} in the table {table} (the macro refuses it)')]
    encs = []
    for _, enc, kw, trel in rows:
        models = [lname(x) for x in kw.get(':in', [])] if isinstance(kw.get(':in'), list) else []
        if only is not None and models:
            models = [x for x in models if x in only]
            if not models:
                continue
        e = parse_encoding(enc) if isinstance(enc, str) else None
        if e:
            encs.append((', '.join(x.lstrip(':') for x in models), e))
    if not encs:
        return [Item(name, reason=f'{h}: the table\'s encoding of {name} is not one PARSE-ENCODING reads')]
    return [Item(name, encs, doc=opt_doc(opts), asm=opt_asm(opts), link=('enc', name))]


def r_a64x(m, f, rel):
    s = m.a64_encoding_with(f[2], f[3])
    opts = options(f)
    return [Item(f[1], [('', parse_encoding(s))], [('Base', lname(f[2]))], doc=opt_doc(opts))]


def r_classic(m, f, rel):
    """the forms gen-xspe read from the start: VU, the PS1 GPU, PowerPC, the SPU, the GS, x86, the RSX"""
    h, args = head(f), f[1:]
    s, facts = None, []
    opts = options(f)
    doc = opt_doc(opts)
    if h in ('defgp0', 'defgp1', 'deflower') and isinstance(args[1], Str):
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
    elif h == 'defspu' and lname(args[1]) in SPU_FORMS:
        opw, rest = SPU_FORMS[lname(args[1])]
        s = f'{binary(args[2], opw)} {rest}'
    elif h == 'defgsreg':
        addrs = args[1] if isinstance(args[1], list) else [args[1]]
        facts.append(('Address', ', '.join(f'0x{a:02X}' for a in addrs if isinstance(a, int))))
        fields = [(str(x[0]), int(x[1]), int(x[2])) for x in args[2]
                  if isinstance(x, list) and len(x) >= 3 and isinstance(x[1], int) and isinstance(x[2], int)]
        d = next((x for x in f[2:5] if isinstance(x, Str)), None)
        if fields:
            width = 64 if max(lo + w for _, lo, w in fields) > 32 else 32
            return [Item(args[0], [('', Enc(width, sorted(fields, key=lambda t: -t[1]), {}))], facts, doc=d or '')]
        return [Item(args[0], facts=facts, doc=d or '')]
    elif h == 'defx86':
        facts.append(('Opcode', str(args[1])))
        ops = [lisp_text(o) for o in args[2]] if isinstance(args[2], list) else []
        if ops:
            facts.append(('Operands', '; '.join(ops)))
        return [Item(args[0], facts=facts, doc=doc, asm=opt_asm(opts))]
    elif h == 'defmethod-rsx':
        a = args[1]
        facts.append(('Method', f'0x{a:04X}' if isinstance(a, int) else lisp_text(a)))
        return [Item(args[0], facts=facts, doc=doc)]
    if h in ('defvx3', 'defvx2', 'defva', 'defva-acb') and not doc:
        doc = next((str(x) for x in f[2:5] if isinstance(x, Str)), '')
    e = parse_encoding(str(s)) if s is not None else None
    if not e:
        return [Item(args[0], reason=f'{h}: its form is not one of the shapes its macro takes')]
    return [Item(args[0], [('', e)], doc=doc, asm=opt_asm(opts))]


def r_alu(m, f, rel):
    """DEFSM86-ALU BASE (src/isa/sm86/defsm.lisp, sm89's alike): BASE-<form> and uBASE-<form> of the table for
    each form of *SMxx-ALU-FORMS*"""
    h = head(f)
    gen = h.split('-')[0][3:]  # sm86, sm89
    forms = [str(x).lower() for x in m.lisp.var(f'*{gen}-alu-forms*')]
    base = lname(f[1])
    kw = kw_of(f[2]) if isinstance(f[2], list) else {}
    refused = {lname(x) for x in kw.get(':refused', [])} if isinstance(kw.get(':refused'), list) else set()
    names = []
    for name, enc, _, _ in m.tables.get(f'def{gen}enc', []):
        if '-' in name:
            hd, form = name.rsplit('-', 1)
            if form in forms and hd in (base, 'u' + base):
                names.append((name, enc))
    if not names:
        return [Item(base, reason=f'{h}: the table has no form of {base} (the macro refuses it)')]
    doc = str(kw.get(':doc', '')) if isinstance(kw.get(':doc'), Str) else ''
    out = []
    for name, enc in names:
        e = parse_encoding(enc)
        it = Item(name, [('', e)] if e else [], doc=doc, link=('enc', name))
        if name in refused:
            it.facts.append(('Body', '(raise :not-described): refused in this form'))
        out.append(it)
    return out


def r_rdnaenc(m, f, rel):
    """DEFRDNAENC NAME FORMAT OPCODE (src/isa/rdna/defrdna.lisp, RDNA-ENCODING): the format's encoding with OP (and
    OP-HI, the opcode's high bits) fixed to the opcode; the format of the opcode table's own fmt- file"""
    name, fmt, op = lname(f[1]), lname(f[2]), f[3]
    base = os.path.basename(rel)[:-5]
    cands = [k for k in m.extra if k[0] == 'rdnafmt' and k[2] == fmt]
    own = [k for k in cands if os.path.basename(k[1])[:-5] == 'fmt-' + base]
    use = own or cands
    encs, seen = [], {}
    for k in use:
        width, s = m.extra[k]
        e = parse_encoding(s)
        if not e or e.width != width:
            continue
        flds = {n.lower(): (lo, w) for n, lo, w in e.fields}
        if 'op' in flds:
            lw = flds['op'][1]
            e = fixed(e, 'op', op & ((1 << lw) - 1))
            if 'op-hi' in flds:
                e = fixed(e, 'op-hi', op >> lw)
        key = (tuple(sorted(e.bits.items())), tuple(e.fields))
        label = os.path.basename(k[1])[:-5]
        if key in seen:
            continue
        seen[key] = label
        encs.append((label, e))
    if len(encs) == 1:
        encs = [('', encs[0][1])]
    if not encs:
        return [Item(name, reason=f'defrdnaenc: no format {fmt} in gen/fmt-*.lisp', table=True)]
    return [Item(name, encs, [('Format', fmt), ('Opcode', str(op))], table=True)]


def r_rdnafmt(m, f, rel):
    e = parse_encoding(f[3])
    kw = kw_of(f[4:])
    facts = [('Width', str(f[2]))] + table_facts(kw)
    return [Item(lname(f[1]), [('', e)] if e else [], facts, reason='' if e else 'not an encoding string')]


def gcn_enc(m, fmt):
    kw = m.extra.get(('gcnformat', fmt))
    if not kw:
        raise Unread(f'no GCN format {fmt}')
    width = kw[':width']
    fields = [(lname(x[0]), x[1], x[2]) for x in kw.get(':fields', [])]
    pos, w, v = kw[':encoding']
    bits = {pos + k: str((v >> k) & 1) for k in range(w)}
    e = field_enc(width, fields, bits)
    if e is None:
        raise Unread(f'the fields of the GCN format {fmt} overlap')
    return e


def r_gcnformat(m, f, rel):
    """DEFGCNFORMAT NAME :width :encoding (position width value) :fields ((name lsb width) ...) (defgcn.lisp)"""
    return [Item(lname(f[1]), [('', gcn_enc(m, lname(f[1])))], [('Width', str(kw_of(f[2:])[':width']))])]


def r_gcnop(m, f, rel):
    """DEFGCNOP NAME FORMAT OPCODE DESC: the format's OP field's value is the opcode (defgcn.lisp)"""
    e = fixed(gcn_enc(m, lname(f[2])), 'op', f[3])
    return [Item(lname(f[1]), [('', e)], [('Format', lname(f[2])), ('Opcode', str(f[3]))],
                 doc=str(f[4]) if len(f) > 4 and isinstance(f[4], Str) else '', table=True)]


R700_INSN_FIELDS = {'cf_inst', 'alu_inst', 'vtx_inst', 'tex_inst', 'mem_op'}  # defr700.lisp's header: the opcodes


def r7_enc(m, fmt):
    flds = m.extra.get(('r7format', fmt))
    if flds is None:
        raise Unread(f'no R700 format {fmt}')
    return field_enc(32, [(lname(x[0]), x[1], x[2]) for x in flds])


def r_r7format(m, f, rel):
    e = r7_enc(m, lname(f[1]))
    return [Item(lname(f[1]), [('', e)] if e else [], reason='' if e else 'its fields overlap')]


def r_r7enum(m, f, rel):
    fmt, flds, value, name = lname(f[1]), [lname(x) for x in f[2]], f[3], lname(f[4])
    doc = str(f[5]) if len(f) > 5 else ''
    facts = [('Format', fmt), (', '.join(flds), str(value))]
    if len(flds) == 1 and flds[0] in R700_INSN_FIELDS:
        e = r7_enc(m, fmt)
        if e:
            return [Item(name, [('', fixed(e, flds[0], value))], facts, doc=doc, table=True)]
    return [Item(name, facts=facts, doc=doc, table=True)]


def i915_fields(items, base=0, out=None):
    """the fields of a genxml form ((name lo hi type . plist) and groups), as rows (lo, hi, name, type, plist)"""
    out = [] if out is None else out
    for x in items:
        if not isinstance(x, list) or not x:
            continue
        if is_sym(x[0], ':group'):
            start, count, size = x[1], x[2], x[3]
            rest = [y for y in x[4:] if isinstance(y, list)]
            out.append((base + start, None, f'group of {count or "to the end"} x {size} bits', '', {}))
            i915_fields(rest, base + start, out)
        elif isinstance(x[0], Str) and len(x) >= 4 and isinstance(x[1], int):
            out.append((base + x[1], base + x[2], str(x[0]), show(x[3]), kw_of(x[4:])))
    return out


def i915_table(rows):
    out = []
    for lo, hi, name, ty, plist in rows:
        if hi is None:
            out.append((f'{lo}', name, ''))
            continue
        more = ty
        if ':default' in plist:
            more += f', default {show(plist[":default"])}'
        if ':values' in plist:
            more += ': ' + ', '.join(f'{show(v[0])} {v[1]}' for v in plist[':values'] if isinstance(v, list))
        out.append((f'dword {lo // 32} bits {bits_text(lo % 32, hi % 32)}' if hi // 32 == lo // 32 else
                     f'bits {hi}:{lo}', name, more))
    return out


def r_i915(m, f, rel):
    """genxml as gen/{cmds,mmio,structs}.lisp have it (src/isa/i915/genxml.lisp): a command's header (dword 0)
    drawn with its opcode, I915-CMD-OPCODE's bits (the defaults of the fields in bits 16-31); a register's or a
    structure's fields"""
    h = head(f)
    name = str(f[1])
    if h == 'defi915-reg':
        plist_args = f[3:]
    else:
        plist_args = f[2:]
    kw, items = {}, []
    k = 0
    while k < len(plist_args):
        x = plist_args[k]
        if isinstance(x, Sym) and str(x).startswith(':') and k + 1 < len(plist_args):
            kw[str(x).lower()] = plist_args[k + 1]
            k += 2
        else:
            items.append(x)
            k += 1
    rows = i915_fields(items)
    facts = [(k.lstrip(':'), show(v)) for k, v in kw.items()]
    if h == 'defi915-reg':
        facts.insert(0, ('Offset', hexs(f[2])))
    encs = []
    if h == 'defi915-cmd':
        fields0 = [(n, lo, min(hi, 31) - lo + 1) for lo, hi, n, _, _ in rows if hi is not None and lo < 32]
        bits = {}
        op = 0
        for lo, hi, n, _, plist in rows:
            if hi is not None and lo >= 16 and hi <= 31 and ':default' in plist:
                for b in range(lo, hi + 1):
                    bits[b] = str((plist[':default'] >> (b - lo)) & 1)
        e = field_enc(32, fields0, bits)
        if e:
            encs.append(('dword 0', e))
    else:
        total = 32 * (kw.get(':length') or 1) if isinstance(kw.get(':length'), int) else 32
        if total <= 64:
            fs = [(n, lo, hi - lo + 1) for lo, hi, n, _, _ in rows if hi is not None]
            e = field_enc(total, fs) if fs else None
            if e:
                encs.append(('', e))
    gens = kw.get(':gens')
    label = f'{name} (gen {", ".join(str(g) for g in gens)})' if isinstance(gens, list) else name
    return [Item(name, encs, facts, fields=i915_table(rows), table=True, link=None)] if True else []


def r_i915_op(m, f, rel):
    """DEFI915-OP NAME ... :hw ((encoding number) ...): the opcode in each encoding's HW_OPCODE field"""
    name = str(f[1])
    kw = kw_of(f[2:])
    facts = [(k.lstrip(':'), show(v)) for k, v in kw.items() if k != ':hw']
    for enc, num in kw.get(':hw', []):
        spec = m.extra.get(('i915enc', str(enc)), {})
        rng = next((x[1:] for x in spec.get(':fields', []) if isinstance(x, list) and str(x[0]) == 'HW_OPCODE'), None)
        where = ''
        if rng and len(rng) == 1:
            hi, lo = rng[0]
            where = f' (HW_OPCODE, bits {hi}:{lo} = {binary(num, hi - lo + 1)})'
        facts.append((str(enc), f'{num}{where}'))
    return [Item(name, facts=facts, table=True)]


def r_i915_enc(m, f, rel):
    kw = kw_of(f[2:])
    rows = []
    for kind in (':fields', ':sub-fields', ':compact-fields'):
        for x in kw.get(kind, []):
            if isinstance(x, list):
                rows.append((' '.join(bits_text(r[1], r[0]) for r in x[1:] if isinstance(r, list)),
                             str(x[0]), kind.strip(':')))
    return [Item(str(f[1]), facts=[('Width', '128 bits, two 64-bit halves (a compact one 64)')], fields=rows)]


def r_i915_enum(m, f, rel):
    kw = kw_of(f[2:])
    vals = [x for x in f[2:] if isinstance(x, list)]
    return [Item(str(f[1]), facts=[(k.lstrip(':'), show(v)) for k, v in kw.items()],
                 fields=[(str(v[1]) if len(v) > 1 else '', str(v[0]), '') for v in vals])]


def r_adreno_reg(m, f, rel):
    """DEFADRENO-REG DOMAIN NAME OFFSET WIDTH plist (src/isa/adreno/defregs.lisp): its fields are its own and its
    :type bitset's"""
    dom, name, off, width = str(f[1]), str(f[2]), f[3], f[4]
    kw = kw_of(f[5:])
    flds = list(kw.get(':fields', []) or [])
    if ':type' in kw:
        flds += m.extra.get(('bitset', str(kw[':type'])), [])
    facts = [('Domain', dom), ('Offset', hexs(off)), ('Width', str(width))] + [
        (k.lstrip(':'), show(v)) for k, v in kw.items() if k != ':fields']
    rows = [(bits_text(x[1], x[2]), str(x[0]), show(x[3]) if len(x) > 3 else '') for x in flds if isinstance(x, list)]
    fs = [(str(x[0]), x[1], x[2] - x[1] + 1) for x in flds if isinstance(x, list) and len(x) > 2]
    e = field_enc(width if isinstance(width, int) else 32, fs) if fs else None
    return [Item(name, [('', e)] if e else [], facts, fields=rows if not e else [], table=True)]


def r_adreno_bitset(m, f, rel):
    flds = [x for x in f[2:] if isinstance(x, list)]
    rows = [(bits_text(x[1], x[2]), str(x[0]), show(x[3]) if len(x) > 3 else '') for x in flds]
    fs = [(str(x[0]), x[1], x[2] - x[1] + 1) for x in flds]
    width = 64 if fs and max(lo + w for _, lo, w in fs) > 32 else 32
    e = field_enc(width, fs) if fs else None
    return [Item(str(f[1]), [('', e)] if e else [], fields=rows if not e else [], table=True,
                 reason='' if fs else 'a bitset with no fields')]


def r_adreno_misc(m, f, rel):
    h = head(f)
    if h == 'defadreno-array':
        return [Item(str(f[2]), facts=[('Domain', str(f[1])), ('Offset', hexs(f[3])), ('Stride', str(f[4])),
                                       ('Length', str(f[5]))] + table_facts(kw_of(f[6:])), table=True)]
    if h == 'defadreno-enum':
        vals = [x for x in f[2:] if isinstance(x, list)]
        return [Item(str(f[1]), fields=[(show(v[1]) if len(v) > 1 else '', str(v[0]), '') for v in vals], table=True)]
    if h == 'defadreno-domain':
        return [Item(str(f[1]), facts=[('Width', str(f[2]))] + table_facts(kw_of(f[3:])), table=True)]
    return []


def r_ir3_leaf(m, f, rel):
    """DEFIR3-LEAF NAME ROOT :fixed :match :dontcare :fields ((name low high type ...)) :asserts ((low high value))
    (src/isa/adreno/defir3.lisp): the :fixed bits at :match's values, the asserts' bits at theirs"""
    name, root = str(f[1]), str(f[2])
    kw = kw_of(f[3:])
    width = m.extra.get(('ir3root', root))
    if not isinstance(width, int):
        return [Item(name, reason=f'no root {root}', table=True)]
    fx, mt = kw.get(':fixed', 0), kw.get(':match', 0)
    bits = {b: str((mt >> b) & 1) for b in range(width) if (fx >> b) & 1}
    should = {}
    for a in kw.get(':asserts', []) or []:
        lo, hi, v = a[0], a[1], a[2]
        for b in range(lo, hi + 1):
            should[b] = str((v >> (b - lo)) & 1)
    fs = [(str(x[0]), x[1], x[2] - x[1] + 1) for x in kw.get(':fields', []) or [] if isinstance(x, list)]
    e = field_enc(width, fs, bits)
    facts = [('Root', root)] + [(k.lstrip(':'), show(v)) for k, v in kw.items() if k in (':gen', ':mnemonics')]
    if e is None:
        return [Item(name, facts=facts, fields=[(bits_text(x[1], x[2]), str(x[0]), show(x[3]))
                                                for x in kw.get(':fields', []) or []], table=True)]
    e.should = should
    return [Item(name, [('', e)], facts, table=True)]


def r_mme2(m, f, rel):
    h = head(f)
    if h == 'defmme2enc':
        e = parse_encoding(f[1])
        return [Item('the instruction', [('', e)], [('Width', f'{e.width} bits')], table=True)]
    if h == 'defmme2enum':
        return [Item(lname(f[1]), fields=[(str(x[1]), lname(x[0]), '') for x in f[2:] if isinstance(x, list)],
                     table=True)]
    if h == 'defmme2':  # DEFINSN on the generated encoding
        enc = next((x[1] for x in m.forms.get('gen/enc.lisp', []) if head(x[0]) == 'defmme2enc'), None)
        enc = next((x[0][1] for rel2 in m.forms for x in m.forms[rel2] if head(x[0]) == 'defmme2enc'), None)
        e = parse_encoding(enc) if enc else None
        return [Item(lname(f[1]), [('', e)] if e else [], doc=opt_doc(options(f)),
                     reason='' if e else 'no defmme2enc')]
    return []


def r_ptentry(m, f, rel):
    """DEFPTENTRY NAME (FIELD HI LO ...) ...: bits of the 64-bit entry, LSB 0 (src/core/pt.lisp)"""
    flds = [x for x in f[2:] if isinstance(x, list)]
    fs = [(lname(x[0]), x[2], x[1] - x[2] + 1) for x in flds]
    e = field_enc(64, fs)
    rows = [(bits_text(x[2], x[1]), lname(x[0]), show(kw_of(x[3:]).get(':values', ''))) for x in flds]
    return [Item(lname(f[1]), [('', e)] if e else [], fields=rows, table=True)]


def r_mx_class(m, f, rel):
    """DEFINE-MX-CLASS ENGINE CLASS NAME HEADER (METHOD INDEX (STRIDE...) ((FIELD HI LO (VALUE N)...)...))...: the
    index and strides in methods (4 bytes each), as gen/methods.lisp's header says"""
    eng, cls, cname, hdr = show(f[1]), f[2], str(f[3]), str(f[4])
    out = [Item(f'{cname}', facts=[('Engine', eng), ('Class', hexs(cls)), ('Header', hdr)], table=True)]
    for mth in f[5:]:
        if not isinstance(mth, list) or len(mth) < 4:
            continue
        name, idx, strides, flds = lname(mth[0]), mth[1], mth[2], mth[3]
        facts = [('Method', f'{hexs(idx, 3)} (byte offset {hexs(idx * 4, 4)})')]
        if isinstance(strides, list) and strides:
            facts.append(('Strides', ', '.join(str(s) for s in strides)))
        fs = [(lname(x[0]), x[2], x[1] - x[2] + 1) for x in flds if isinstance(x, list)]
        rows = [(bits_text(x[2], x[1]), lname(x[0]), ', '.join(f'{lname(v[0])} {hexs(v[1])}' for v in x[3:]
                                                             if isinstance(v, list))) for x in flds]
        e = field_enc(32, fs) if fs and not (len(fs) == 1 and fs[0][2] == 32) else None
        out.append(Item(f'{eng}.{name}', [('', e)] if e else [], facts,
                        fields=[r for r in rows if r[2]] if e else rows, table=True))
    return out


def r_mx_struct(m, f, rel):
    """DEFINE-MX-QMD/-TEX/-SPH KIND HEADER PREFIX (FIELD HI LO () (VALUE N)...)...: bits of the structure"""
    flds = [x for x in f[4:] if isinstance(x, list)]
    fs = [(lname(x[0]), x[2], x[1] - x[2] + 1) for x in flds]
    width = max((lo + w for _, lo, w in fs), default=32)
    width = -(-width // 32) * 32
    e = field_enc(width, fs) if width <= 256 else None
    rows = [(bits_text(x[2], x[1]), lname(x[0]), ', '.join(f'{lname(v[0])} {hexs(v[1])}' for v in x[4:]
                                                         if isinstance(v, list))) for x in flds]
    return [Item(f'{show(f[1])} {f[3]}', [('', e)] if e else [], [('Header', str(f[2]))],
                 fields=rows, table=True)]


def r_vdfields(m, f, rel):
    """DEFVDFIELDS REGISTER SECTIONS (FIELD LSB WIDTH [:models]) ... (src/isa/voodoo/fields.lisp)"""
    flds = [x for x in f[3:] if isinstance(x, list)]
    fs = [(lname(x[0]), x[1], x[2]) for x in flds]
    e = field_enc(32, fs)
    rows = [] if e else [(bits_text(x[1], x[1] + x[2] - 1), lname(x[0]), show(kw_of(x[3:]).get(':models', '')))
                         for x in flds]
    return [Item(lname(f[1]), [('', e)] if e else [], [('Sections', show(f[2]))], fields=rows)]


def r_vd_bits(m, f, rel):
    rows = [(bits_text(x[1], x[0]), str(x[2]), '') for x in f[5] if isinstance(x, list)] if len(f) > 5 else []
    return [Item(f'{show(f[1])} {f[2]}: {f[3]}', fields=rows, table=True)]


def r_vd(m, f, rel):
    reg = lname(f[1])
    has = ('vdfields', reg) in m.extra
    return [Item(reg, link=('enc', reg) if has else None, doc=opt_doc(options(f)),
                 reason='' if has else 'a register write\'s semantics: the register has no DEFVDFIELDS')]


def r_gbsm83(m, f, rel):
    """DEFGBSM83OP CODE MNEMONIC OPERANDS :bytes :cycles :flags (src/isa/gbsm83/defgbsm83.lisp); DEFGBSM83CB the
    opcodes after the CB prefix"""
    code = f[1]
    kw = kw_of(f[4:])
    cb = head(f) == 'defgbsm83cb'
    ops = ', '.join(lisp_text(o) for o in f[3]) if isinstance(f[3], list) else ''
    name = f'{lname(f[2])} {ops}'.strip()
    facts = [('Opcode', ('CB ' if cb else '') + f'{code:02X}'), ('Operands', ops or '-')] + table_facts(kw)
    return [Item(name, facts=facts, table=True)]


def r_m6502(m, f, rel):
    """DEFOP NAME DOC ACCESS ((MODE OPCODE [features]) ...) (src/isa/m6502/defop.lisp): an instruction per mode,
    MNEMONIC-MODE, encoded by M6502-ENCODING in the models' instruction width"""
    mn = f[1][0] if isinstance(f[1], list) else f[1]
    widths = sorted(x for x in m.extra.get(('m6502bits',), set()) if isinstance(x, int))
    out = []
    for e in f[4]:
        if not isinstance(e, list) or len(e) < 2:
            continue
        mode, op = e[0], e[1]
        name = f'{lname(mn)}-{lname(mode)}'
        facts = [('Mode', show(mode)), ('Opcode', f'{op:02X}')]
        if len(e) > 2:
            facts.append(('Features', show(e[2:])))
        encs = []
        for w in widths:
            s = m.lisp.eval([Sym('m6502-encoding'), [Sym('quote'), mode], op, w], Env())
            enc = parse_encoding(s)
            if enc:
                encs.append(('' if len(widths) == 1 else f'{w} bits', enc))
        out.append(Item(name, encs, facts, doc=str(f[2]) if isinstance(f[2], Str) else ''))
    return out


def r_spv(m, f, rel):
    h = head(f)
    if h == 'spv-inst':
        ops = [x for x in f[4] if isinstance(x, list)] if len(f) > 4 and isinstance(f[4], list) else []
        facts = [('Opcode', str(f[2])), ('Class', str(f[3]))]
        if ops:
            facts.append(('Operands', '; '.join(lisp_text(o) for o in ops)))
        facts += table_facts(kw_of(f[5:]))
        return [Item(str(f[1]), facts=facts, table=True)]
    if h == 'spv-ext-inst':
        return [Item(f'{f[1]} {f[2]}', facts=[('Instruction', str(f[3])), ('Set', str(f[1])),
                                             ('Operands', '; '.join(lisp_text(o) for o in f[4]) if len(f) > 4 and
                                              isinstance(f[4], list) else '-')], table=True)]
    if isinstance(f[1], list):  # (glsl Name) or ("Set" Name)
        st = 'GLSL.std.450' if is_sym(f[1][0], 'glsl') else str(f[1][0])
        name = f'{st} {f[1][1]}'
        has = ('spv', name.lower()) in m.extra
    else:
        name = str(f[1])
        has = ('spv', name) in m.extra
    return [Item(name, link=('enc', name) if has else None,
                 reason='' if has else 'no spv-inst of that name in gen/')]


def r_api_cmd(m, f, rel):
    h = head(f)
    if h == 'vk-command':
        name, ret, rest = str(f[1]), str(f[2]), f[3:]
    else:
        name, ret, rest = f'{f[1]}::{f[2]}', str(f[3]), f[4:]
    params = [x for x in rest if isinstance(x, list) and x and isinstance(x[0], Str)]
    opts = next((kw_of(x) for x in rest if isinstance(x, list) and x and is_sym(x[0]) and str(x[0]).startswith(':')), {})
    sig = f'{ret} {name}(' + ', '.join(f'{show(p[1])} {p[0]}' for p in params) + ')'
    return [Item(name, facts=[('Signature', sig)] + table_facts(opts), table=True)]


def r_api_sem(m, f, rel):
    h = head(f)
    if h == 'defvk':
        key = str(f[1])
    else:
        key = f'{f[1][0]}::{f[1][1]}' if isinstance(f[1], list) and len(f[1]) > 1 else str(f[1])
    has = ('cmd', key) in m.extra
    return [Item(key, link=('enc', key) if has else None, reason='' if has else 'the command is in no table here')]


def r_gpudevice(m, f, rel):
    return [Item(f'{f[1]:04x}:{f[2]:04x}', facts=[('Chip', show(f[3])), ('Model', show(f[4])), ('Name', show(f[5]))],
                 table=True)]


def r_texfmt(m, f, rel):
    kw = kw_of(f[2]) if isinstance(f[2], list) else {}
    facts = [(k.lstrip(':'), show(v)) for k, v in kw.items()]
    facts.append(('Words', '; '.join(lisp_text(w) for w in f[3:])))
    return [Item(lname(f[1]), facts=facts)]


def r_facts(what):
    def r(m, f, rel):
        h = head(f)
        if h == 'defmethod-kel':
            return [Item(str(f[1]), facts=[('Method', hexs(f[2], 4))])]
        if h == 'defpm4':
            return [Item(lname(f[1]), facts=[('PM4 type-3 opcode', hexs(f[2], 2))])]
        if h == 'defmethod-mx':
            name = f'{show(f[1])}.{lname(f[2])}'
            return [Item(name, link=('enc', name))]
        if h == 'defgxm':
            return [Item(lname(f[1]), facts=[('Function', str(f[2]))],
                         doc=str(f[4]) if len(f) > 4 and isinstance(f[4], Str) else '')]
        if h in ('defgcnsem', 'defrdnasem'):
            return [Item(lname(f[1]), link=('enc', lname(f[1])), facts=[('Width', str(f[2]))])]
        if h == 'defir3sem':
            return [Item(str(f[1]), link=('enc', str(f[1])))]
        return []
    return r


SEM_ONLY = {'defair': 'an AIR (LLVM IR) operation\'s semantics by name: no encoding in the form',
            'defcuda': 'a PTX instruction\'s semantics by name: PTX is text, no encoding',
            'defdxbc': 'a DXBC operation\'s semantics by name: the form gives no encoding',
            'defdxil': 'a DXIL (LLVM IR) operation\'s semantics by name: no encoding in the form',
}


def r_sem_only(m, f, rel):
    name = f[1] if not isinstance(f[1], list) else f[1][0]
    return [Item(lname(name), reason=SEM_ONLY[head(f)], doc=next((str(x) for x in f[3:4] if isinstance(x, Str)), ''))]


READERS = {'definsn': r_definsn, 'defa64x': r_a64x, 'defsm86-alu': r_alu, 'defsm89-alu': r_alu,
           'defrdnaenc': r_rdnaenc, 'defrdnafmt': r_rdnafmt, 'defgcnformat': r_gcnformat, 'defgcnop': r_gcnop,
           'defr7format': r_r7format, 'defr7enum': r_r7enum,
           'defi915-cmd': r_i915, 'defi915-reg': r_i915, 'defi915-struct': r_i915, 'defi915-op': r_i915_op,
           'defi915-encoding': r_i915_enc, 'defi915-enum': r_i915_enum,
           'defadreno-reg': r_adreno_reg, 'defadreno-bitset': r_adreno_bitset, 'defadreno-array': r_adreno_misc,
           'defadreno-enum': r_adreno_misc, 'defadreno-domain': r_adreno_misc, 'defir3-leaf': r_ir3_leaf,
           'defmme2enc': r_mme2, 'defmme2enum': r_mme2, 'defmme2': r_mme2, 'defptentry': r_ptentry,
           'define-mx-class': r_mx_class, 'define-mx-qmd': r_mx_struct, 'define-mx-tex': r_mx_struct,
           'define-mx-sph': r_mx_struct, 'defvdfields': r_vdfields, 'vd-bit-table': r_vd_bits, 'defvd': r_vd,
           'defgbsm83op': r_gbsm83, 'defgbsm83cb': r_gbsm83, 'defop': r_m6502, 'spv-inst': r_spv, 'spv-ext-inst': r_spv, 'defspv': r_spv,
           'vk-command': r_api_cmd, 'dx12-command': r_api_cmd, 'mtl-command': r_api_cmd, 'defvk': r_api_sem,
           'defdx12': r_api_sem, 'defmtl': r_api_sem, 'defgpudevice': r_gpudevice, 'deftexfmt': r_texfmt,
           'defmethod-kel': r_facts(0), 'defpm4': r_facts(0), 'defmethod-mx': r_facts(0), 'defgxm': r_facts(0),
           'defgcnsem': r_facts(0), 'defrdnasem': r_facts(0), 'defir3sem': r_facts(0),
           'defair': r_sem_only, 'defcuda': r_sem_only, 'defdxbc': r_sem_only, 'defdxil': r_sem_only}
for _h in ('defgp0', 'defgp1', 'deflower', 'defupper', 'defppu', 'defvx', 'defvx2', 'defvx3', 'defva', 'defva-acb',
           'defspu', 'defgsreg', 'defx86', 'defmethod-rsx'):
    READERS[_h] = r_classic
for _h in TABLE_USERS:
    READERS[_h] = r_table_user
# a form that only records (the macro's expansion defines nothing to show)
QUIET = {'in-package', 'defpackage', 'declaim', 'eval-when', 'progn', 'macrolet', 'dolist'}


# ---- a form's items, the macros expanded --------------------------------------------------------------------

def table_row(m, f, rel):
    h = head(f)
    kw = kw_of(f[3:])
    e = parse_encoding(f[2]) if isinstance(f[2], str) else None
    facts = table_facts(kw)
    ml = models_label(kw) if ':in' in kw else ''
    if ml:
        facts.insert(0, ('Models', ml))
    return [Item(lname(f[1]), [('', e)] if e else [], facts, table=True,
                 reason='' if e else f'{lisp_text(f[2])} is not an encoding string')]


class Block:
    """a top-level form on its page: the items it defines, or why it defines none that can be read"""
    def __init__(self, f, start, end, rel, items, reason='', via=''):
        self.f, self.start, self.end, self.rel, self.items, self.reason, self.via = f, start, end, rel, items, reason, via


def items_of(m, f, rel, depth=0):
    """the items of form F, expanding the ISA's macros; Unread when a macro can't be run here"""
    h = head(f)
    if not h or h in QUIET:
        return []
    if h in m.tables:
        return table_row(m, f, rel)
    r = READERS.get(h)
    if r:
        try:
            return r(m, f, rel)
        except Unread:
            raise
        except (IndexError, KeyError, TypeError, ValueError, AttributeError) as e:
            raise Unread(f'{h}: its form is not one this reads ({type(e).__name__})')
    if h in m.lisp.macros and depth < 12:
        m.lisp.steps = 0
        try:
            exp = m.lisp.expand1(f)
        except (Unread, Return):
            raise
        except RecursionError:
            raise Unread(f'{h}: the expansion nests too deep')
        except Exception as e:  # noqa: BLE001 - Lisp this evaluator gets wrong is a form not read
            raise Unread(f'{h}: the macro could not be run here ({type(e).__name__}: {str(e)[:60]})')
        out = []
        for x in (exp[1:] if head(exp) == 'progn' else [exp]):
            if isinstance(x, list) and x:
                out += items_of(m, x, rel, depth + 1)
        return out
    return []


def merged(items):
    """the items of one form by name: an instruction a macro defines once per model is one item, its encodings
    labelled by the models (ISAs) that have each"""
    out, by, joined = [], {}, set()
    for it in items:
        key = (it.name.lower(), it.table)
        if key not in by:
            by[key] = it
            out.append(it)
            continue
        first = by[key]
        joined.add(id(first))
        for label, e in it.encs:
            sig = (e.width, tuple(sorted(e.bits.items())), tuple(e.fields))
            for k, (l2, e2) in enumerate(first.encs):
                if (e2.width, tuple(sorted(e2.bits.items())), tuple(e2.fields)) == sig:
                    if label and label not in l2.split(', '):
                        first.encs[k] = (f'{l2}, {label}' if l2 else label, e2)
                    break
            else:
                first.encs.append((label, e))
        if it.reason and not first.reason:
            first.reason = it.reason
    for it in out:
        if getattr(it, 'by_isa', False) and id(it) not in joined:
            it.encs = [('', e) for _, e in it.encs]
        elif id(it) in joined and len(it.encs) == 1 and it.encs[0][0] and not it.table:
            it.facts.insert(0, ('Models', it.encs[0][0]))
            it.encs = [('', it.encs[0][1])]
    return out


def blocks_of(m, rel):
    out, helpers = [], []
    for f, start, end in m.forms[rel]:
        h = head(f)
        if not h:
            continue
        if h in HELPER_HEADS or h in QUIET or len(f) < 2:
            if h in HELPER_HEADS and len(f) > 1:
                helpers.append((f, start, end, h))
            continue
        own = h in m.own_macros or h in READERS or h in m.tables
        try:
            its = items_of(m, f, rel)
        except Unread as e:
            if h.startswith('def') and not h.startswith('define-') and own:
                out.append(Block(f, start, end, rel, [], reason=str(e), via=h))
            else:
                helpers.append((f, start, end, h))
            continue
        except Return:
            helpers.append((f, start, end, h))
            continue
        except RecursionError:
            out.append(Block(f, start, end, rel, [], reason=f'{h}: the expansion nests too deep', via=h))
            continue
        if its:
            out.append(Block(f, start, end, rel, merged(its), via=h))
        elif h.startswith('def') and not h.startswith('define-') and h not in m.tables and h in READERS:
            out.append(Block(f, start, end, rel, [], reason=f'{h}: it defines nothing this reads', via=h))
        else:
            helpers.append((f, start, end, h))
    return out, helpers


# ---- pages ----------------------------------------------------------------------------------------------------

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
        return f'{REPO}/blob/{self.commit or "main"}/src/{self.directories[isa]}/{rel}#L{line}'


CODE_LINES = 60  # a definition's Lisp shown up to this many lines; the rest is a link to the source
TABLE_CODE_LINES = 8  # a generated table's row: its Lisp is the diagram's, so less of it


def code_block(code, src, limit=CODE_LINES):
    lines = code.split('\n')
    if len(lines) <= limit:
        return f'<pre><code>{html.escape(code)}</code></pre>'
    return (f'<pre><code>{html.escape(chr(10).join(lines[:limit]))}\n...</code></pre>'
            f'<p>{len(lines) - limit} more lines: <a href="{src}">the source</a>.</p>')


def anchor(name):
    return re.sub(r'[^A-Za-z0-9_.-]', '_', str(name))


def readme_html(isa_dir, directory):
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
    link = lambda u: u if re.match(r'[a-z]+:|#', u) else f'{REPO}/blob/main/src/{directory}/{u}'
    return docs.render(bs, link, ids), re.sub(r'<[^>]+>', '', docs.inline(first, lambda u: u))


LEGEND = ('<p class="legend"><span class="b">fixed bit</span> <span class="f">field</span> '
          '<span class="s">a bit the form asserts</span> blank: a bit not decoded</p>')
LINK = '\x00{}\x00'  # a link to an item's diagram elsewhere, filled in when every page is placed


def facts_html(facts):
    return '<table class="fields">' + ''.join(
        f'<tr><th>{html.escape(k)}</th><td class="bits">{html.escape(v)}</td></tr>' for k, v in facts) + '</table>'


def fields_html(rows):
    return ('<table class="fields"><tr><th>Bits</th><th>Field</th><th></th></tr>' + ''.join(
        f'<tr><td class="bits">{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>'
        for a, b, c in rows) + '</table>')


def diagram(e):
    """gen-manual.py's register diagram (the SM53/SM86 manuals'), a blank bit kept a cell's height"""
    d = manual.diagram(e)
    return re.sub(r'(<tr class="firstrow">.*?</tr>)', lambda mo: re.sub(r'(<td[^>]*>)(</td>)', r'\1&nbsp;\2',
                                                                        mo.group(1)), d)


def item_html(it, single, here):
    """an item's parts: a heading when its form defines more than it, its diagrams (or a link to its table's), its
    facts"""
    parts = []
    if not single:
        parts.append(f'<p id="{here}"><b>{html.escape(it.name)}</b>'
                     + (f' {html.escape(it.doc)}' if it.doc and not single else '') + '</p>')
    if it.encs and (single or not it.link):
        for label, e in it.encs:
            if label:
                parts.append(f'<p>{html.escape(label)}:</p>')
            parts.append(diagram(e))
    elif it.link:
        parts.append(f'<p>Encoding: {LINK.format(it.link[1])}</p>')
    if it.facts:
        parts.append(facts_html(it.facts))
    if it.fields:
        parts.append(fields_html(it.fields))
    if it.reason and not it.encs and not it.link:
        parts.append(f'<p class="note">Not read: {html.escape(it.reason)}</p>')
    return parts


def block_html(site, isa, b, text, lines, ids):
    line0 = text.count('\n', 0, b.start)
    f = b.f
    first = b.items[0] if b.items else None
    k = 2 if head(f) == 'definsn' else 1
    name = first.name if first and len(b.items) == 1 else (
        lname(f[k]) if len(f) > k and isinstance(f[k], Sym) else str(f[k]) if len(f) > k and isinstance(f[k], Str)
        else first.name if first else lisp_text(f[1])[:40])
    aid = anchor(name)
    n = 2
    while aid in ids:
        aid = f'{anchor(name)}-{n}'
        n += 1
    ids.add(aid)
    src = site.src(isa, b.rel, line0 + 1)
    parts = [f'<h3 id="{aid}">{html.escape(name)} <a class="src" href="{src}">source</a></h3>']
    opts = options(f)
    asm = opt_asm(opts) or (first.asm if first and len(b.items) == 1 else '')
    if asm:
        parts.append(f'<p class="bits">{html.escape(asm)}</p>')
    doc = opt_doc(opts) or (first.doc if first else '')
    if doc:
        parts.append(f'<p>{html.escape(doc)}</p>')
    above = comment_above(lines, line0)
    if above:
        parts.append(f'<pre class="comment">{html.escape(above)}</pre>')
    segs, cur, cur_items, cur_ids, size = [], parts, [], [], sum(len(x) for x in parts)
    for it in b.items:
        if len(b.items) == 1:
            here = aid
        else:
            here = anchor(it.name)
            n = 2
            while here in ids:
                here = f'{anchor(it.name)}-{n}'
                n += 1
            ids.add(here)
        ip = item_html(it, len(b.items) == 1, here)
        n = sum(len(x.encode()) for x in ip)
        if cur_items and size + n > PAGE_MAX * 3 // 4:  # a form that defines many: its items over pages
            segs.append((cur, cur_items, cur_ids))
            cont = f'{aid}-{len(segs) + 1}'
            ids.add(cont)
            cur = [f'<h3 id="{cont}">{html.escape(name)}, continued <a class="src" href="{src}">source</a></h3>']
            cur_items, cur_ids, size = [], [], 0
        cur += ip
        cur_items.append(it)
        cur_ids.append(here)
        size += n
    if b.reason:
        cur.append(f'<p class="note">Not read: {html.escape(b.reason)}</p>')
    table = bool(b.items) and all(it.table for it in b.items)
    cur.append(code_block(text[b.start:b.end], src, TABLE_CODE_LINES if table else CODE_LINES))
    segs.append((cur, cur_items, cur_ids))
    return [(aid if k == 0 else f'{aid}-{k + 1}', '\n'.join(p), its, iids) for k, (p, its, iids) in enumerate(segs)]


def comment_above(lines, line0):
    """the ;; comment lines just above line LINE0 (0-based), without the semicolons"""
    out, i = [], line0 - 1
    while i >= 0 and lines[i].lstrip().startswith(';') and not lines[i].startswith(';;;;'):
        out.append(re.sub(r'^\s*;+ ?', '', lines[i]))
        i -= 1
    return '\n'.join(reversed(out))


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


def not_loaded(text):
    """a scaffold the build doesn't load (gen/stubs.lisp: 'generated by tools/sailscaf; not loaded')"""
    first = text.split('\n', 1)[0]
    return first.startswith(';') and 'not loaded' in first


def cut(entries, helpers):
    """pages of entries, then the helpers, each page's body under PAGE_MAX"""
    pages, cur, size = [], [], 0
    for e in entries:
        # its body, its line in the page's index, and its links once they are filled in
        n = len(e[1].encode()) + 160 + 2 * len(e[0]) + e[1].count('\x00') * 40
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


class Counts:
    def __init__(self):
        self.entries = self.diagrams = self.links = self.facts = self.none = 0
        self.rows = self.row_diagrams = 0
        self.reasons = collections.Counter()
        self.examples = {}

    def add(self, it):
        k = it.kind
        if it.table:
            self.rows += 1
            self.row_diagrams += k == 'diagram'
        else:
            self.entries += 1
            self.diagrams += k == 'diagram'
            self.links += k == 'link'
        self.facts += k == 'facts'
        if k == 'none':
            self.none += 1
            self.reasons[short_reason(it.reason, it.name)] += 1
            self.examples.setdefault(short_reason(it.reason, it.name), it.name)

    def block(self, b):
        if not b.items:
            self.entries += 1
            self.none += 1
            name = lname(b.f[1]) if isinstance(b.f, list) and len(b.f) > 1 and isinstance(b.f[1], (Sym, str)) else ''
            r = short_reason(b.reason, name)
            self.reasons[r] += 1
            self.examples.setdefault(r, lisp_text(b.f)[:70])


def short_reason(r, name=''):
    """a reason with the entry's own name taken out, so that the same reason counts once"""
    if name:
        r = re.sub(r'(?<![\w-])' + re.escape(name) + r'(?![\w-])', 'X', r, flags=re.I)
    return r[:160]


STATS = {}


def model(site, xspe, isa, core):
    directory = site.directories[isa]
    m = Model(xspe, isa, core, directory)
    readme, first = readme_html(m.dir, directory)
    c = Counts()
    files = []
    for rel in m.files:
        text = m.texts[rel]
        if not_loaded(text):
            files.append((rel, None, 0, 0, 'not loaded by the build: the scaffold of the semantics'))
            continue
        blocks, helpers = blocks_of(m, rel)
        files.append((rel, blocks, helpers, text))
    # the items' places: a table's row, else the first form that defines the name
    place = {}
    rendered = []
    for entry in files:
        if entry[1] is None:
            rendered.append(entry)
            continue
        rel, blocks, helpers, text = entry
        lines = text.split('\n')
        base = rel[:-5].replace('/', '-')
        ids = set()
        bh = []
        for b in blocks:
            bh += block_html(site, isa, b, text, lines, ids)
            for it in b.items:
                c.add(it)
            c.block(b)
        hh = []
        for f, start, end, h in helpers:
            n = lisp_text(f[1]) if not isinstance(f[1], list) else lisp_text(f[1][0] if f[1] else f[1])
            line0 = text.count('\n', 0, start)
            src = site.src(isa, rel, line0 + 1)
            hh.append((n, h, f'<details><summary><code>({html.escape(h)} {html.escape(n[:80])})</code> '
                             f'<a class="src" href="{src}">source</a></summary>'
                             f'{code_block(text[start:end], src)}</details>'))
        pages = cut(bh, hh)
        for k, (chunk, _) in enumerate(pages):
            prel = f'{base}.html' if k == 0 else f'{base}-{k + 1}.html'
            for aid, body, its, iids in chunk:
                for it, iid in zip(its, iids):
                    key = it.name.lower()
                    if it.encs or ('#row', key) not in place:
                        if it.table and it.encs:
                            place.setdefault(('#row', key), (prel, iid))
                        place.setdefault(key, (prel, iid))
        rendered.append((rel, base, pages, text, len(blocks), len(helpers)))

    def fill(body, prel):
        def sub(mo):
            key = mo.group(1).lower()
            p = place.get(('#row', key)) or place.get(key)
            if not p:
                return html.escape(mo.group(1)) + ' (not in the tables)'
            href = (f'#{p[1]}' if p[0] == prel else f'{p[0]}#{p[1]}')
            return f'<a href="{href}">{html.escape(mo.group(1))}</a>'
        return re.sub('\x00([^\x00]*)\x00', sub, body)

    rows = []
    for entry in rendered:
        if len(entry) == 5:
            rows.append(entry)
            continue
        rel, base, pages, text, nb, nh = entry
        lines = text.split('\n')
        desc = re.sub(r'^;+\s*\S+\.lisp\s*-\s*', '', lines[0]).strip() if lines and lines[0].startswith(';') else ''
        for k, (chunk, helper_chunk) in enumerate(pages):
            prel = f'{base}.html' if k == 0 else f'{base}-{k + 1}.html'
            nav = ''
            if len(pages) > 1:
                nav = '<p class="nav">Page ' + ' '.join(
                    (f'<b>{j + 1}</b>' if j == k else
                     f'<a href="{base}.html">{j + 1}</a>' if j == 0 else f'<a href="{base}-{j + 1}.html">{j + 1}</a>')
                    for j in range(len(pages))) + '</p>'
            index = ''
            if chunk:
                index = '<ul class="cols">' + ''.join(
                    f'<li><a href="#{aid}">{html.escape(aid)}</a></li>' for aid, _, _, _ in chunk) + '</ul>'
            body = [f'<h1>{html.escape(isa)}: {html.escape(rel)}</h1>', f'<p>{html.escape(desc)}</p>' if desc else '',
                    nav, index]
            if any('regdiagram' in b for _, b, _, _ in chunk):
                body.append(LEGEND)
            body += [fill(b, prel) for _, b, _, _ in chunk]
            if helper_chunk:
                body.append('<h2>Other definitions</h2>' + ''.join(h for _, _, h in helper_chunk))
            body.append(nav)
            site.page(f'{isa}/{prel}', f'{isa}: {rel}', [(f'{isa}/', isa)], '\n'.join(x for x in body if x))
        rows.append((rel, base, nb, nh, desc))

    def file_cell(r, b):
        return f'<a href="{b}.html">{html.escape(r)}</a>' if b else html.escape(r)
    table = ('<table class="fields"><tr><th>File</th><th>Definitions</th><th>Other</th><th>What</th></tr>' + ''.join(
        f'<tr><td>{file_cell(r, b)}</td><td>{n}</td><td>{h}</td><td>{html.escape(d)}</td></tr>'
        for r, b, n, h, d in rows) + '</table>')
    unread_rows = [f'<tr><td>{n}</td><td>{html.escape(r)}</td></tr>' for r, n in c.reasons.most_common()]
    unread = ''
    if unread_rows:
        unread = ('<h2>Not read</h2>\n<p>What this manual shows with its Lisp alone, and why:</p>\n'
                  '<table class="fields"><tr><th>Entries</th><th>Why</th></tr>' + ''.join(unread_rows) +
                  '</table>')
    summary = (f'{c.entries} definitions in {len(rows)} files, {c.diagrams} with an encoding diagram'
               + (f' and {c.links} with a link to theirs' if c.links else '')
               + (f'; {c.rows} entries of generated tables, {c.row_diagrams} with a diagram' if c.rows else '')
               + (f'; {c.facts} with their encoding or fields as a table' if c.facts else '')
               + (f'; {c.none} not read' if c.none else '') + '.')
    top_body = (f'<h1>{html.escape(isa)}</h1>\n<p>{summary} <a href="{REPO}/tree/{site.commit or "main"}/src/{directory}">'
                f'src/{directory}</a></p>\n<h2>Files</h2>\n{table}')
    head_body = f'{top_body}\n{unread}' if unread else top_body
    if unread_rows and len(head_body.encode('utf-8')) > PAGE_MAX:
        # split a long Not read table onto its own page(s) so {isa}/index.html stays under check-site.py's 64 KB limit
        uchunks, ucur, usize = [], [], 0
        for row_html in unread_rows:
            n = len(row_html.encode('utf-8'))
            if ucur and usize + n > PAGE_MAX - 2048:
                uchunks.append(''.join(ucur))
                ucur, usize = [], 0
            ucur.append(row_html)
            usize += n
        if ucur:
            uchunks.append(''.join(ucur))
        for k, uch in enumerate(uchunks):
            prel = 'not-read.html' if k == 0 else f'not-read-{k + 1}.html'
            nav = ''
            if len(uchunks) > 1:
                nav = '<p class="nav">Page ' + ' '.join(
                    (f'<b>{j + 1}</b>' if j == k else
                     f'<a href="not-read.html">{j + 1}</a>' if j == 0 else f'<a href="not-read-{j + 1}.html">{j + 1}</a>')
                    for j in range(len(uchunks))) + '</p>'
            ubody = (f'<h1>{html.escape(isa)}: Not read</h1>\n'
                     '<p>What this manual shows with its Lisp alone, and why:</p>\n'
                     f'{nav}\n<table class="fields"><tr><th>Entries</th><th>Why</th></tr>{uch}</table>\n{nav}')
            site.page(f'{isa}/{prel}', f'{isa}: Not read', [(f'{isa}/', isa)], ubody)
        head_body = (f'{top_body}\n<h2>Not read</h2>\n'
                     f'<p><a href="not-read.html">{len(unread_rows)} reasons ({c.none} entries)</a></p>')
    body = f'{head_body}\n<h2>README</h2>\n{readme}' if readme else head_body
    if readme and len(body.encode('utf-8')) > PAGE_MAX:
        # split a long README onto its own page(s) so {isa}/index.html stays under check-site.py's 64 KB limit
        parts = re.split(r'(?=<h2\b)', readme)
        chunks, cur, size = [], [], 0
        for part in parts:
            n = len(part.encode('utf-8'))
            if cur and size + n > PAGE_MAX - 2048:
                chunks.append(''.join(cur))
                cur, size = [], 0
            cur.append(part)
            size += n
        if cur:
            chunks.append(''.join(cur))
        id_page = {}
        for k, ch in enumerate(chunks):
            prel = 'readme.html' if k == 0 else f'readme-{k + 1}.html'
            for aid in re.findall(r'\bid="([^"]+)"', ch):
                id_page.setdefault(aid, prel)
        for k, ch in enumerate(chunks):
            prel = 'readme.html' if k == 0 else f'readme-{k + 1}.html'
            ch = re.sub(r'href="#([^"]+)"',
                        lambda mo, curp=prel: (f'href="#{mo.group(1)}"'
                                               if id_page.get(mo.group(1), curp) == curp
                                               else f'href="{id_page[mo.group(1)]}#{mo.group(1)}"'),
                        ch)
            nav = ''
            if len(chunks) > 1:
                nav = '<p class="nav">Page ' + ' '.join(
                    (f'<b>{j + 1}</b>' if j == k else
                     f'<a href="readme.html">{j + 1}</a>' if j == 0 else f'<a href="readme-{j + 1}.html">{j + 1}</a>')
                    for j in range(len(chunks))) + '</p>'
            rbody = f'<h1>{html.escape(isa)}: README</h1>\n{nav}\n{ch}\n{nav}'
            site.page(f'{isa}/{prel}', f'{isa}: README', [(f'{isa}/', isa)], rbody)
        body = f'{head_body}\n<h2>README</h2>\n<p><a href="readme.html">Read src/{html.escape(directory)}/README.md</a></p>'
    site.page(f'{isa}/index.html', isa, [], body)
    STATS[isa] = c
    return c, first


def core_forms(xspe):
    """src/core's definitions, which the ISAs' macros call"""
    out = []
    d = os.path.join(xspe, 'src', 'core')
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if name.endswith('.lisp'):
            try:
                out += [f for f, _, _ in read_forms(open(os.path.join(d, name), encoding='utf-8').read())]
            except (ValueError, EOFError, IndexError):
                pass
    return out


def load_sys():
    path = os.path.join(os.path.dirname(__file__), 'gen-xspe-sys.py')
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location('gen_xspe_sys', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def libc_and_xcc(site, xspe):
    """Discover built-in Lisp-declared C library (src/lib/libc/) and xcc language front ends (tools/xcc/)
    lowered through the shared IR, writing libc/index.html when src/lib/libc exists -> HTML section for index."""
    rows = []
    libc_dir = os.path.join(xspe, 'src', 'lib', 'libc')
    if os.path.isdir(libc_dir):
        mods = []
        tot_libc = tot_cfun = 0
        for name in sorted(os.listdir(libc_dir)):
            if not name.endswith('.lisp'):
                continue
            path = os.path.join(libc_dir, name)
            with open(path, encoding='utf-8', errors='replace') as fh:
                text = fh.read()
            first = text.split('\n', 1)[0]
            desc = re.sub(r'^;+\s*\S+\.lisp\s*-\s*', '', first).strip() if first.startswith(';') else ''
            dl = re.findall(r'(?mi)^\s*\(deflibc\s+"?([^\s(),`"]+)"?', text)
            dc = re.findall(r'(?mi)^\s*\(defcfun\s+"?([^\s(),`"]+)"?', text)
            if not dl and not dc:
                continue
            tot_libc += len(dl)
            tot_cfun += len(dc)
            mods.append((name, dl, dc, desc))
        if mods:
            readme, _ = readme_html(libc_dir, 'lib/libc')
            src_base = f'{REPO}/blob/{site.commit or "main"}/src/lib/libc'
            mrows = []
            for name, dl, dc, desc in mods:
                names_html = ', '.join(f'<code>{html.escape(x)}</code>' for x in (dl + dc)[:18])
                if len(dl) + len(dc) > 18:
                    names_html += f' ... (+{len(dl) + len(dc) - 18})'
                mrows.append(
                    f'<tr><td><a class="src" href="{src_base}/{html.escape(name)}">{html.escape(name)}</a></td>'
                    f'<td>{len(dl)}</td><td>{len(dc)}</td><td>{html.escape(desc)}</td><td>{names_html}</td></tr>')
            lbody = (f'<h1>Built-in C library (<code>src/lib/libc/</code>)</h1>\n'
                     f'<p>Lisp-declared ISO C and POSIX library built into <code>xcc</code> and shared with HLE: '
                     f'{tot_libc} <code>deflibc</code> and {tot_cfun} <code>defcfun</code> declarations across '
                     f'{len(mods)} files. <a href="{REPO}/tree/{site.commit or "main"}/src/lib/libc">src/lib/libc</a></p>\n'
                     f'<table class="fields"><tr><th>File</th><th>deflibc</th><th>defcfun</th><th>What</th>'
                     f'<th>Functions</th></tr>{"".join(mrows)}</table>')
            if readme and len((lbody + readme).encode('utf-8')) < PAGE_MAX:
                lbody += f'\n<h2>README</h2>\n{readme}'
            site.page('libc/index.html', 'src/lib/libc', [], lbody)
            rows.append(f'<tr><td><a href="libc/">Built-in C library (<code>src/lib/libc/</code>)</a></td>'
                        f'<td>{tot_libc + tot_cfun}</td>'
                        f'<td>{tot_libc} <code>deflibc</code> + {tot_cfun} <code>defcfun</code> across '
                        f'{len(mods)} header modules, built into <code>xcc</code> and shared with HLE</td></tr>')

    cbc_ref = '<a href="cbc/">cbc</a>' if os.path.isdir(os.path.join(xspe, 'src', 'isa', 'cbc')) else '<code>cbc</code>'
    xcc_src = os.path.join(xspe, 'tools', 'xcc', 'src')
    if os.path.isfile(os.path.join(xcc_src, 'ir.lisp')):
        frontends = []
        if os.path.isfile(os.path.join(xcc_src, 'cgram.lisp')) or os.path.isfile(os.path.join(xcc_src, 'lctype.lisp')):
            frontends.append(('C', 'tools/xcc/src', 'C23 grammar, parser, checker and lowering'))
        if os.path.isfile(os.path.join(xcc_src, 'rsfront.lisp')) and os.path.isdir(os.path.join(xspe, 'tools', 'xcc', 'rust')):
            frontends.append(('Rust', 'tools/xcc/rust', 'Rust parser, borrow checker and lowering'))
        if os.path.isfile(os.path.join(xcc_src, 'cxfront.lisp')) and os.path.isdir(os.path.join(xspe, 'tools', 'xcc', 'cxx')):
            frontends.append(('C++23', 'tools/xcc/cxx', 'C++23 parser, checker and lowering'))
        for lang, rel, what in frontends:
            nfiles = sum(1 for f in os.listdir(os.path.join(xspe, rel)) if f.endswith('.lisp'))
            url = f'{REPO}/tree/{site.commit or "main"}/{rel}'
            rows.append(f'<tr><td><a href="{html.escape(url)}">xcc: {html.escape(lang)} front end</a></td>'
                        f'<td>{nfiles} files</td>'
                        f'<td>{html.escape(what)}, lowered through the shared IR (<code>tools/xcc/src/ir.lisp</code>) to '
                        f'{cbc_ref}</td></tr>')

    if not rows:
        return ''
    return ('<h2 id="xcc">Compiler front ends &amp; built-in C library</h2>\n'
            f'<p><code>tools/xcc/</code> lowers C, Rust and C++23 through one shared IR to {cbc_ref}, '
            'with the C standard library declared once in Lisp (<code>src/lib/libc/</code>).</p>\n'
            '<table class="fields"><tr><th>Component</th><th>Size</th><th>What</th></tr>'
            + ''.join(rows) + '</table>')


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
    core = core_forms(xspe)
    rows = []
    sysgen = load_sys()
    index = sysgen.index if sysgen else _load('xspe_sources', 'progress/sources.py').index
    sources = index(os.path.join(xspe, 'src'))
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    site.directories = sources.isas
    for isa, directory in sorted(sources.isas.items()):
        try:
            c, first = model(site, xspe, isa, core)
            models = sorted({name for name, _ in sources.models[isa]})
            if models:
                first = 'Models: ' + ', '.join(models) + '. ' + first
            rows.append(f'<tr><td><a href="{isa}/">{html.escape(isa)}</a></td><td>{c.entries}</td>'
                        f'<td>{c.diagrams + c.links}</td><td>{c.rows}</td><td>{c.none}</td>'
                        f'<td>{html.escape(first[:220] + ("..." if len(first) > 220 else ""))}</td></tr>')
        except Exception as e:  # a model this can't read is a page saying so
            FAILED.append(isa)
            print(f'gen-xspe: src/{directory}: {type(e).__name__}: {e}', file=sys.stderr)
            site.page(f'{isa}/index.html', isa, [], f'<h1>{html.escape(isa)}</h1><p>Not made this time: it could not '
                      f'be read (<code>{html.escape(type(e).__name__)}: {html.escape(str(e)[:200])}</code>).</p>')
            models = sorted({name for name, _ in sources.models[isa]})
            if models:
                first = 'Models: ' + ', '.join(models) + '. ' + first
            rows.append(f'<tr><td><a href="{isa}/">{html.escape(isa)}</a></td><td></td><td></td><td></td><td></td>'
                        f'<td>not made this time</td></tr>')
    # Hardware models can belong to a device rather than its shader ISA.
    device_rows = []
    for family, models in sorted(sources.models.items()):
        for name, rel in models:
            if sources.packages[rel][:1] == ['dev']:
                url = f'{REPO}/blob/{commit or "main"}/src/{rel}'
                device_rows.append(f'<li>{family} / <a href="{html.escape(url)}">{name}</a></li>')
    devices = '<h2>Device models</h2><ul>' + ''.join(device_rows) + '</ul>' if device_rows else ''
    xcc_html = libc_and_xcc(site, xspe)
    sys_html = ''
    if sysgen is not None:
        srows, sfailed = sysgen.build(site, xspe)
        FAILED.extend(f'sys/{x}' for x in sfailed)
        if srows:
            sys_html = ('<h2 id="sys">System interfaces</h2>\n<p>The machines\' interfaces to their software, from '
                        'machine and OS packages: services and their commands, system calls, the libraries\' functions by '
                        'NID, hooks. <a href="sys/">All of them</a>; each system\'s hooks by status: '
                        '<a href="../xspe-hooks/">xspe hooks</a>.</p>\n'
                        '<table class="fields"><tr><th>Interface</th><th>Entries</th><th>What</th></tr>' + ''.join(
                            f'<tr><td><a href="{href}">{html.escape(t)}</a></td><td>{"" if n is None else n}</td>'
                            f'<td>{html.escape(w)}</td></tr>' for href, t, n, w in srows) + '</table>')
    body = (f'<h1>{TITLE}</h1>\n<p><a href="{REPO}">xspe</a> is a kit for emulators: each machine is a behaviour '
            f'description in Common Lisp, lowered to C99 at build time. Every instruction set is described once, '
            f'from its specification, in its own package; these are those models, each '
            f'definition with its encoding and its Lisp. How far each is, and each machine: the '
            f'<a href="../xspe-progress/">progress map</a>; what each system\'s HLE hooks: the '
            f'<a href="../xspe-hooks/">hooks</a>; what each machine\'s hardware is, its address maps and '
            f'registers: the <a href="../xspe-machines/">machines</a>; how each console is wired together: '
            f'the <a href="../pencil/">xspe pencil map</a>.</p>\n'
            f'<p>Definitions: the forms of the sources, by instruction (a macro\'s expansion counted by what it '
            f'defines). Encodings: those with an encoding diagram, here or in their generated table. Table entries: '
            f'the rows of the generated tables (gen/). Not read: shown with their Lisp alone, each model\'s page says '
            f'why.</p>\n'
            f'<table class="fields"><tr><th>Model</th><th>Definitions</th><th>Encodings</th><th>Table entries</th>'
            f'<th>Not read</th><th>What</th></tr>{"".join(rows)}</table>\n{devices}{xcc_html}{sys_html}')
    site.page('index.html', TITLE, [], body)
    if os.environ.get('GEN_XSPE_STATS'):
        with open(os.environ['GEN_XSPE_STATS'], 'w', encoding='utf-8') as fh:
            for isa, c in sorted(STATS.items()):
                fh.write(f'{isa}\t{c.entries}\t{c.diagrams}\t{c.links}\t{c.rows}\t{c.row_diagrams}\t{c.facts}\t'
                         f'{c.none}\t' + ' | '.join(f'{n}x {r}' for r, n in c.reasons.most_common(6)) + '\n')
    return 3 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
