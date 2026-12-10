# SPDX-License-Identifier: GPL-3.0-or-later
"""The measures of the ISAs that rules.py cannot say as picks: their semantics select encodings by
data (operand kinds, completers), or a family macro makes its names in a loop at expansion time. Each
is named by an entry's custom key and returns (forms in table order, the set of done forms)."""
import sexp
from sexp import Str, symbol


def _plist(xs):
    out = {}
    for i in range(0, len(xs) - 1):
        x = xs[i]
        if isinstance(x, str) and not isinstance(x, Str) and x.startswith(':'):
            out.setdefault(x, xs[i + 1])
    return out


def ia64(tree, base, rule=None):
    """IA-64: DEFIA64 (bases ops options...) selects the table's encodings by the mnemonic's base, the
    operand kinds (or :any) and (:with k...) / (:without k...) completers, as IA64-SELECT does"""
    entries = []   # (name, base, completers, ops)
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defia64enc' and len(f) > 2:
                kv = _plist(f[3:])
                syn = str(kv.get(':syntax', ''))
                mn = syn.split(' ', 1)[0]
                parts = mn.split('.')
                ops = kv.get(':ops')
                ops = tuple(ops) if isinstance(ops, list) else ()
                entries.append((symbol(f[1]), parts[0].lower(), {':' + p.lower() for p in parts[1:]}, ops))
    done = set()
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if not (f and f[0] == 'defia64' and len(f) > 2 and isinstance(f[1], list)):
                continue
            bases = {str(b).lower() for b in f[1]}
            ops = f[2]
            opts = {x[0]: x[1:] for x in f[3:] if isinstance(x, list) and x and isinstance(x[0], str)
                    and x[0].startswith(':')}
            want = set(opts.get(':with', []))
            avoid = set(opts.get(':without', []))
            for name, b, cs, eops in entries:
                if b in bases and (ops == ':any' or tuple(ops) == eops) and want <= cs and not (avoid & cs):
                    done.add(name)
    names = []
    for e in entries:
        if e[0] not in names:
            names.append(e[0])
    return names, done


def _defparameter(tree, base, name):
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] in ('defparameter', 'defvar') and len(f) > 2 and f[1] == name:
                v = f[2]
                return v[1] if isinstance(v, list) and v and v[0] == 'quote' else v
    return None


def _heads_present(tree, base):
    heads = set()
    for path in tree.files(base, tree.loaded(base)):
        for f in tree.forms(path):
            if isinstance(f, list) and f and isinstance(f[0], str):
                heads.add(f[0])
    return heads


def m68k(tree, base, rule):
    """m68k: the rule's picks, and the names the condition and FPU families make at expansion time:
    DEF-BCC, DEF-DBCC, DEF-SCC, DEF-TRAPCC over *CONDITIONS* (alu.lisp), DEFINE-FPU over the table's
    F-line encodings (fpu.lisp's FPU-KIND)"""
    import scan
    m = scan.measure_isa(tree, 'm68k', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = m['forms'], set(m['done'])
    conds = [str(c) for c in (_defparameter(tree, base, '*conditions*') or [])]
    top = _heads_present(tree, base)
    extra = set()
    if 'def-bcc' in top:
        for i, c in enumerate(conds):
            mn = 'bra' if i == 0 else 'bsr' if i == 1 else 'b' + c
            extra |= {mn + s + '.rel' for s in 'swl'}
    if 'def-dbcc' in top:
        extra |= {'db' + c + '.d.rel' for c in conds}
    if 'def-scc' in top:
        extra |= {'s' + c + '.ea' for c in conds}
    if 'def-trapcc' in top:
        extra |= {n for c in conds for n in ('trap' + c, 'trap' + c + 'w.i', 'trap' + c + 'l.i')}
    if 'define-fpu' in top:
        for path in tree.files(base, tree.loaded(base)):
            for f in sexp.walk(tree.forms(path)):
                if f and f[0] == 'defm68kenc' and len(f) > 2 and isinstance(f[2], Str):
                    n, w = symbol(f[1]), f[2].replace(' ', '')
                    if not n.startswith('f'):
                        continue
                    if (n == 'fnop' or w[:10] in ('1111001000', '1111001001', '1111001100', '1111001101')
                            or (w[:7] == '1111001' and w[8:10] == '00') or w[:9] == '111100101'):
                        extra.add(n)
    return forms, (done | extra) & set(forms)


def mips(tree, base, rule):
    """MIPS: the rule's picks, the RSP's encodings DEFRSPENC-TABLE lists ((name number) ...), and DEFVFPU's
    NAME.S, NAME.P, NAME.T, NAME.Q for the sizes it lists"""
    import scan
    m = scan.measure_isa(tree, 'mips', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = list(m['forms']), set(m['done'])
    vfpu = set()
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defrspenc-table':
                for e in f[3:]:
                    if isinstance(e, list) and e and symbol(e[0]) and symbol(e[0]) not in forms:
                        forms.append(symbol(e[0]))
            elif f and f[0] == 'defvfpu' and len(f) > 2 and symbol(f[1]) and isinstance(f[2], list):
                vfpu |= {symbol(f[1]) + '.' + str(s).lstrip(':') for s in f[2]}
    # the mentions again, now that the RSP's names are forms too
    for spec in rule.get('sem', []):
        if spec.get('mention'):
            done |= scan.mentions(tree, base, spec, forms)
        elif 'def' in spec:
            done |= set(scan.pick(tree, base, spec))
    top = _heads_present(tree, base)
    fam = set()
    if 'define-fp-to-ints' in top:   # fpu4k.lisp: round trunc ceil floor cvt, to w l, from s d
        fam |= {'%s.%s.%s' % (o, t, f) for o in ('round', 'trunc', 'ceil', 'floor', 'cvt') for t in 'wl' for f in 'sd'}
    if 'define-fp-compares' in top:  # fpu4k.lisp: C.cond.fmt, the 16 conditions
        fam |= {'c.%s.%s' % (c, f) for c in ('f', 'un', 'eq', 'ueq', 'olt', 'ult', 'ole', 'ule', 'sf', 'ngle', 'seq',
                                             'ngl', 'lt', 'nge', 'le', 'ngt') for f in 'sd'}
    done = (done | vfpu | fam) & set(forms)
    return forms, done - refused(tree, base, ['defmips'], ['alx-refuse', 'refuse'])


def refused(tree, base, heads, refusers):
    """the names whose every definition by HEADS has a body that is only a call of one of REFUSERS"""
    state = {}
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] in heads and len(f) > 1 and symbol(f[1]):
                body = [x for x in f[2:] if not (isinstance(x, list) and x and isinstance(x[0], str)
                                                 and x[0].startswith(':')) and not isinstance(x, Str)]
                r = len(body) == 1 and isinstance(body[0], list) and body[0] and body[0][0] in refusers
                n = symbol(f[1])
                state[n] = state.get(n, True) and r
    return {n for n, r in state.items() if r}


def ppc(tree, base, rule):
    """PowerPC: the rule's picks (the described forms, the paired singles' table), DEFMINMAX's specs
    ((name xo w signed op doc) ...), and DEF-DCBZ-L's dcbz_l"""
    import scan
    m = scan.measure_isa(tree, 'ppc', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = list(m['forms']), set(m['done'])
    top = _heads_present(tree, base)
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defminmax' and len(f) > 1 and isinstance(f[1], list):
                for s in f[1]:
                    if isinstance(s, list) and s and symbol(s[0]):
                        if symbol(s[0]) not in forms:
                            forms.append(symbol(s[0]))
                        done.add(symbol(s[0]))
    if 'def-dcbz-l' in top:
        done.add('dcbz_l')
    return forms, done & set(forms)


def vax(tree, base, rule):
    """VAX: the rule's picks, and the format-string families: DEF-INT-FAMILY "fmt~A" ((letter size) ...),
    DEF-FLOAT-FAMILY "fmt~A" (letters), DEF-FLOAT-OP "fmt~A" (F D G H, alu.lisp's and fpu.lisp's VAX-NAME)"""
    import scan
    m = scan.measure_isa(tree, 'vax', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = m['forms'], set(m['done'])
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if not (f and isinstance(f[0], str) and len(f) > 1 and isinstance(f[1], Str)):
                continue
            if f[0] == 'def-int-family' and len(f) > 2 and isinstance(f[2], list):
                letters = [symbol(x[0]) for x in f[2] if isinstance(x, list) and x]
            elif f[0] == 'def-float-family' and len(f) > 2 and isinstance(f[2], list):
                letters = [symbol(x) for x in f[2]]
            elif f[0] == 'def-float-op':
                letters = ['f', 'd', 'g', 'h']
            else:
                continue
            done |= {f[1].lower().replace('~a', l) for l in letters if l}
    return forms, done & set(forms)


def hexagon(tree, base, rule=None):
    """Hexagon: every DEFHEXINSN of gen/ with an encoding (QEMU's tables) carries its semantics (:sem,
    QEMU's); a form is done unless the build refuses it, as the committed goldens
    tests/golden/hexagon_refusals_v*.out list (the kit's own count, per model), or hexgen left it :unparsed"""
    import glob, os, re
    forms, bad = [], set()
    for path in tree.files(base, ['gen/*.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defhexinsn' and len(f) > 2 and isinstance(f[2], Str):
                n = symbol(f[1])
                if n not in forms:
                    forms.append(n)
                kv = _plist(f[3:])
                sem = kv.get(':sem')
                if isinstance(sem, list) and sem and sem[0] == ':unparsed':
                    bad.add(n)
    gold = os.path.join(tree.root, 'tests', 'golden')
    for p in sorted(glob.glob(os.path.join(gold, 'hexagon_refusals_v*.out'))):
        with open(p, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                m = re.match(r'\s+(\S+) \+refused', line)
                if m:
                    bad.add(m.group(1).lower())
    return forms, set(forms) - bad


def i386(tree, base, rule):
    """IA-32: the rule's picks, and the SDM rows gen/unread.lisp's *X86-UNREAD* lists that are no DEFX86
    (their encoding or operands not read): forms without semantics"""
    import scan
    m = scan.measure_isa(tree, 'i386', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = list(m['forms']), set(m['done'])
    if 'define-x87-forms' in _heads_present(tree, base):
        # the x87's forms, x86-64's text (src/isa/x86/x87forms.lisp's *X87-FORMS*) defined in this mode
        for f in sexp.walk(tree.forms('src/isa/x86/x87forms.lisp') if tree.exists('src/isa/x86/x87forms.lisp') else []):
            if f and f[0] == 'defx86' and len(f) > 1 and symbol(f[1]):
                if symbol(f[1]) not in forms:
                    forms.append(symbol(f[1]))
                done.add(symbol(f[1]))
    rows = _defparameter(tree, base, '*x86-unread*') or []
    for r in rows:
        if isinstance(r, list) and r and symbol(r[0]) and symbol(r[0]) not in forms:
            forms.append(symbol(r[0]))
    return forms, done & set(forms)


def x86(tree, base, rule):
    """x86-64: the rule's picks, and the SDM rows gen/unread.lisp's *X86-UNREAD* lists that are no DEFX86
    (their encoding or operands not read): forms without semantics"""
    import scan
    m = scan.measure_isa(tree, 'x86', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = list(m['forms']), set(m['done'])
    for path in tree.files(base, ['gen/unread.lisp']):
        for f in tree.forms(path):
            if isinstance(f, list) and len(f) > 2 and f[0] in ('defparameter', 'defvar') and f[1] == '*x86-unread*':
                v = f[2][1] if isinstance(f[2], list) and f[2][:1] == ['quote'] else f[2]
                for r in v if isinstance(v, list) else []:
                    if isinstance(r, list) and r and symbol(r[0]) and symbol(r[0]) not in forms:
                        forms.append(symbol(r[0]))
    return forms, done & set(forms)
