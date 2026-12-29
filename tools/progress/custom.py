# SPDX-License-Identifier: GPL-3.0-or-later
"""The measures of the ISAs that rules.py cannot say as picks: their semantics select encodings by
data (operand kinds, completers), or a family macro makes its names in a loop at expansion time. Each
is named by an entry's custom key and returns (forms in table order, the set of done forms)."""
import sys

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


def _lisp_int(x):
    """parse a Lisp integer token (decimal or #xHEX), or None"""
    if isinstance(x, Str) or not isinstance(x, str):
        return None
    s = x.lower()
    try:
        if s.startswith('#x'):
            return int(s[2:], 16)
        return int(s, 10)
    except ValueError:
        return None


def agx(tree, base, rule=None):
    """Apple AGX (G13): Mesa's AGX2.xml instructions (gen/isa.lisp, DEFAGX-INSN); done when DEFAGXSEM
    in exec.lisp names the instruction, or (for :alias t) its base instruction as AGX-ALIAS-BASE finds it"""
    insns = []  # (name, is_alias, lengths, mask, val)
    for path in tree.files(base, ['gen/isa.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defagx-insn' and len(f) > 1:
                name = str(f[1]).lower()
                kv = _plist(f[2:])
                alias = kv.get(':alias') == 't'
                lengths = tuple(_lisp_int(x) for x in kv.get(':lengths', [])) if isinstance(kv.get(':lengths'), list) else ()
                ex = kv.get(':exact')
                mask = val = None
                if isinstance(ex, list) and len(ex) == 3 and ex[1] == '.':
                    mask, val = _lisp_int(ex[0]), _lisp_int(ex[2])
                insns.append((name, alias, lengths, mask, val))
    direct = set()
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defagxsem' and len(f) > 1:
                direct.add(str(f[1]).lower())
    non_aliases = [e for e in insns if not e[1] and e[3] is not None and e[4] is not None]
    done = set()
    forms = []
    for name, alias, lengths, amask, aval in insns:
        if name not in forms:
            forms.append(name)
        if name in direct:
            done.add(name)
        elif alias and amask is not None and aval is not None:
            best = None
            best_bits = -1
            for bname, _, blengths, m, v in non_aliases:
                if bname != name and blengths == lengths and (amask & m) == m and (aval & m) == v:
                    bits = m.bit_count()
                    if bits > best_bits:
                        best, best_bits = bname, bits
            if best in direct:
                done.add(name)
    return forms, done & set(forms)


def _r700_case_ints(form, var):
    """integer keys handled by (case VAR ...) inside FORM, ignoring default/t arms"""
    out = set()
    for f in sexp.walk([form]):
        if f and f[0] == 'case' and len(f) > 2 and f[1] == var:
            for clause in f[2:]:
                if not isinstance(clause, list) or not clause:
                    continue
                key = clause[0]
                if key in ('t', 'otherwise'):
                    continue
                keys = key if isinstance(key, list) else [key]
                for k in keys:
                    n = _lisp_int(k)
                    if n is not None:
                        out.add(n)
    return out


def _r700_cond_expr_ints(expr, var):
    """integer values of VAR matched by a COND test expression (= var N), (or ...), (and (>= var lo) (<= var hi))"""
    if not isinstance(expr, list) or not expr:
        return set()
    head = expr[0]
    if head == '=' and len(expr) == 3:
        if expr[1] == var and _lisp_int(expr[2]) is not None:
            return {_lisp_int(expr[2])}
        if expr[2] == var and _lisp_int(expr[1]) is not None:
            return {_lisp_int(expr[1])}
    elif head == 'or':
        out = set()
        for sub in expr[1:]:
            out |= _r700_cond_expr_ints(sub, var)
        return out
    elif head == 'and' and len(expr) == 3:
        lo = hi = None
        for sub in expr[1:]:
            if isinstance(sub, list) and len(sub) == 3 and sub[1] == var:
                v = _lisp_int(sub[2])
                if v is not None:
                    if sub[0] == '>=':
                        lo = v
                    elif sub[0] == '<=':
                        hi = v
        if lo is not None and hi is not None:
            return set(range(lo, hi + 1))
    return set()


def _r700_cond_ints(form, var):
    """integer values of VAR handled by (cond ...) clauses inside FORM (excluding refusal arms)"""
    out = set()
    for f in sexp.walk([form]):
        if f and f[0] == 'cond' and len(f) > 1:
            for clause in f[1:]:
                if not isinstance(clause, list) or len(clause) < 2:
                    continue
                if clause[0] in ('t', 'otherwise'):
                    continue
                if any(isinstance(b, list) and b and b[0] == 'r700-refuse' for b in clause[1:]):
                    continue
                out |= _r700_cond_expr_ints(clause[0], var)
    return out


def r700(tree, base, rule=None):
    """AMD R700: the guide's opcodes (gen/enc.lisp, DEFR7ENUM of cf_inst, alu_inst, vtx_inst, tex_inst,
    mem_op); done when handled by the executor's dispatch in alu.lisp, cf.lisp and fetch.lisp (or DEFR700SEM)"""
    want_fields = {'cf_inst', 'alu_inst', 'vtx_inst', 'tex_inst', 'mem_op'}
    forms = []
    by_key = {}  # (fmt, field, int_val) -> list of names
    for path in tree.files(base, ['gen/enc.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defr7enum' and len(f) >= 5:
                fmt = symbol(f[1])
                fld = symbol(f[2][0] if isinstance(f[2], list) and f[2] else f[2])
                val = _lisp_int(f[3])
                name = symbol(f[4])
                if fld in want_fields and val is not None and name:
                    if name not in forms:
                        forms.append(name)
                    by_key.setdefault((fmt, fld, val), []).append(name)

    defuns = {}
    done = set()
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if not f:
                continue
            if f[0] == 'defun' and len(f) > 2 and symbol(f[1]):
                defuns[symbol(f[1])] = f
            elif f[0] == 'defr700sem' and len(f) > 1 and symbol(f[1]):
                done.add(symbol(f[1]))

    def mark(fmt, fld, vals):
        for v in vals:
            for n in by_key.get((fmt, fld, v), ()):
                done.add(n)

    # ALU OP2 (scalar + 4-slot reductions) and OP3 in alu.lisp
    if 'r700-eval-op2-scalar' in defuns:
        mark('alu_word1_op2_v2', 'alu_inst', _r700_case_ints(defuns['r700-eval-op2-scalar'], 'inst'))
    if 'r700-alu-reduction-p' in defuns:
        mark('alu_word1_op2_v2', 'alu_inst', _r700_case_ints(defuns['r700-alu-reduction-p'], 'inst'))
    if 'r700-eval-op3-scalar' in defuns:
        mark('alu_word1_op3', 'alu_inst', _r700_case_ints(defuns['r700-eval-op3-scalar'], 'inst'))

    # CF (kind 0 cf_word1, kind 1 cf_alu_word1, kind 2 cf_alloc_export_word1) in cf.lisp
    if 'r700-step' in defuns:
        for f in sexp.walk([defuns['r700-step']]):
            if f and f[0] == 'cond' and any(isinstance(c, list) and c and c[0] == ['=', 'kind', '1'] for c in f[1:]):
                for clause in f[1:]:
                    if not isinstance(clause, list) or not clause:
                        continue
                    test = clause[0]
                    if test == ['=', 'kind', '1']:
                        # CF_ALU clause executes all cf_alu_word1 opcodes through r700-exec-alu-clause
                        if any(x and x[0] == 'r700-exec-alu-clause' for x in sexp.walk(clause[1:])):
                            for (fmt, fld, _), names in by_key.items():
                                if fmt == 'cf_alu_word1' and fld == 'cf_inst':
                                    done.update(names)
                    elif test == ['=', 'kind', '2']:
                        mark('cf_alloc_export_word1', 'cf_inst', _r700_case_ints(clause, 'cf-inst'))
                    elif test == 't':
                        mark('cf_word1', 'cf_inst', _r700_case_ints(clause, 'cf-inst'))
                break

    # VTX, TEX, MEM_OP in fetch.lisp
    if 'r700-exec-vtx-clause' in defuns:
        mark('vtx_word0', 'vtx_inst', _r700_case_ints(defuns['r700-exec-vtx-clause'], 'vinst'))
    if 'r700-exec-tex-clause' in defuns:
        mark('tex_word0', 'tex_inst', _r700_cond_ints(defuns['r700-exec-tex-clause'], 'tinst'))
    if 'r700-exec-mem-op' in defuns:
        vals = _r700_cond_ints(defuns['r700-exec-mem-op'], 'mem-op')
        for fmt in ('mem_rd_word0', 'mem_dsw_word0', 'mem_dsr_word0'):
            mark(fmt, 'mem_op', vals)

    return forms, done & set(forms)


def _defuns(tree, base):
    """all (defun name ...) definitions in BASE's loaded files, keyed by lower-case name"""
    out = {}
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defun' and len(f) > 2 and symbol(f[1]):
                out[symbol(f[1])] = f
    return out


def _defun_body(fn):
    """body forms of a DEFUN, skipping docstring and top-level (declare ...)"""
    body = list(fn[3:])
    if body and isinstance(body[0], Str):
        body = body[1:]
    while body and isinstance(body[0], list) and body[0] and body[0][0] == 'declare':
        body = body[1:]
    return body


def _has_call(forms, names):
    """True when any nested form inside FORMS calls a function in NAMES"""
    for f in sexp.walk(forms):
        if f and isinstance(f[0], str) and f[0] in names:
            return True
    return False


def _eval_int(expr, env):
    """evaluate a pure integer Lisp expression under ENV, or None when non-constant"""
    if isinstance(expr, str) and not isinstance(expr, Str):
        if expr in env:
            return env[expr]
        return _lisp_int(expr)
    if not isinstance(expr, list) or not expr:
        return None
    op = expr[0]
    if op == '+':
        total = 0
        for a in expr[1:]:
            v = _eval_int(a, env)
            if v is None:
                return None
            total += v
        return total
    if op == '-' and len(expr) >= 2:
        vals = [_eval_int(a, env) for a in expr[1:]]
        if any(v is None for v in vals):
            return None
        return -vals[0] if len(vals) == 1 else vals[0] - sum(vals[1:])
    if op == '*':
        prod = 1
        for a in expr[1:]:
            v = _eval_int(a, env)
            if v is None:
                return None
            prod *= v
        return prod
    if op == 'ash' and len(expr) == 3:
        a, b = _eval_int(expr[1], env), _eval_int(expr[2], env)
        if a is None or b is None:
            return None
        return a << b if b >= 0 else a >> (-b)
    if op == 'logand' and len(expr) >= 2:
        vals = [_eval_int(a, env) for a in expr[1:]]
        if any(v is None for v in vals):
            return None
        acc = vals[0]
        for v in vals[1:]:
            acc &= v
        return acc
    if op == 'logior' and len(expr) >= 2:
        vals = [_eval_int(a, env) for a in expr[1:]]
        if any(v is None for v in vals):
            return None
        acc = vals[0]
        for v in vals[1:]:
            acc |= v
        return acc
    if op == 'mod' and len(expr) == 3:
        a, b = _eval_int(expr[1], env), _eval_int(expr[2], env)
        if a is None or not b:
            return None
        return a % b
    return None


def _eval_pred(expr, env):
    """evaluate a pure boolean Lisp test under ENV -> True, False, or None (depends on runtime state)"""
    if expr == 't':
        return True
    if expr == 'nil':
        return False
    if not isinstance(expr, list) or not expr:
        return None
    op = expr[0]
    if op == 'and':
        unknown = False
        for sub in expr[1:]:
            r = _eval_pred(sub, env)
            if r is False:
                return False
            if r is None:
                unknown = True
        return None if unknown else True
    if op == 'or':
        unknown = False
        for sub in expr[1:]:
            r = _eval_pred(sub, env)
            if r is True:
                return True
            if r is None:
                unknown = True
        return None if unknown else False
    if op == 'not' and len(expr) == 2:
        r = _eval_pred(expr[1], env)
        return None if r is None else not r
    if op in ('=', '/=', '<', '<=', '>', '>=') and len(expr) == 3:
        a, b = _eval_int(expr[1], env), _eval_int(expr[2], env)
        if a is None or b is None:
            return None
        return {'=': a == b, '/=': a != b, '<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b}[op]
    if op == 'logbitp' and len(expr) == 3:
        bit, val = _eval_int(expr[1], env), _eval_int(expr[2], env)
        if bit is None or val is None:
            return None
        return bool((val >> bit) & 1)
    return None


def _eval_dispatch(forms, env, default_used=False):
    """walk nested LET/LET*/PROGN/CASE/COND/IF dispatch over ENV -> (leaf_forms, default_used) or (None, False)"""
    forms = [f for f in forms if not (isinstance(f, list) and f and f[0] == 'declare') and not isinstance(f, Str)]
    if not forms:
        return [], default_used
    # follow the dispatching form inside a body (typically the last or only non-nil form)
    target = None
    for f in forms:
        if isinstance(f, list) and f and f[0] in ('let', 'let*', 'progn', 'case', 'cond', 'if'):
            target = f
    if target is None:
        return forms, default_used
    head = target[0]
    if head in ('let', 'let*') and len(target) >= 3 and isinstance(target[1], list):
        sub_env = dict(env)
        for b in target[1]:
            if isinstance(b, list) and len(b) == 2 and isinstance(b[0], str):
                v = _eval_int(b[1], sub_env if head == 'let*' else env)
                if v is not None:
                    sub_env[b[0]] = v
        return _eval_dispatch(target[2:], sub_env, default_used)
    if head == 'progn':
        return _eval_dispatch(target[1:], env, default_used)
    if head == 'if' and len(target) >= 3:
        r = _eval_pred(target[1], env)
        if r is True:
            return _eval_dispatch([target[2]], env, default_used)
        if r is False:
            return _eval_dispatch([target[3]] if len(target) > 3 else [], env, default_used)
        return forms, default_used
    if head == 'case' and len(target) >= 3:
        val = _eval_int(target[1], env)
        if val is None:
            return forms, default_used
        for clause in target[2:]:
            if not isinstance(clause, list) or not clause:
                continue
            key = clause[0]
            if key in ('t', 'otherwise'):
                return _eval_dispatch(clause[1:], env, True)
            keys = key if isinstance(key, list) else [key]
            if any(_lisp_int(k) == val for k in keys):
                return _eval_dispatch(clause[1:], env, False)
        return None, False
    if head == 'cond' and len(target) >= 2:
        for clause in target[1:]:
            if not isinstance(clause, list) or not clause:
                continue
            test = clause[0]
            if test in ('t', 'otherwise'):
                return _eval_dispatch(clause[1:], env, True)
            r = _eval_pred(test, env)
            if r is True:
                return _eval_dispatch(clause[1:], env, False)
            if r is None:
                return forms, default_used
        return None, False
    return forms, default_used


def _z80_leaf_status(leaf, defuns, env):
    """classify a reached Z80 dispatch leaf: 'refused', 'empty', 'nop', or 'ok'"""
    if leaf is None:
        return 'refused'
    body = [f for f in leaf if f != 'nil']
    if not body:
        return 'empty'
    if _has_call(body, {'raise', 'z80-refuse'}):
        return 'refused'
    for f in sexp.walk(body):
        if f and f[0] == 'setf':
            for i in range(1, len(f) - 1, 2):
                place = f[i]
                if isinstance(place, list) and place and place[0] in ('z80-refused', 'z80-exc'):
                    v = _eval_int(f[i + 1], env)
                    if v is None or v != 0:
                        return 'refused'
    for helper in ('z80-alu', 'z80-rot'):
        if helper in defuns and _has_call(body, {helper}):
            hleaf, _ = _eval_dispatch(_defun_body(defuns[helper]), {'op': env['y']})
            if hleaf is None or _has_call(hleaf, {'raise', 'z80-refuse'}):
                return 'refused'
    if len(body) == 1 and isinstance(body[0], list) and body[0] and body[0][0] == 'z80-add-cycles':
        return 'nop'
    return 'ok'


def z80(tree, base, rule=None):
    """Zilog Z80: opcode pages discovered from Z80-STEP's prefix dispatch and evaluated through the
    orthogonal decoders in exec.lisp (Z80-EXEC-MAIN, Z80-EXEC-CB, Z80-EXEC-ED) and sem.lisp"""
    import scan
    defuns = _defuns(tree, base)
    step = defuns.get('z80-step')
    if not step:
        return [], set()

    # discover index prefixes (DD/FD inside the prefix loop) and escape prefixes (CB/ED) from z80-step
    index_prefixes = {}    # byte -> idx integer
    escape_prefixes = {}   # byte -> handler defun name
    main_fn = None

    def scan_step(node, in_loop=False):
        nonlocal main_fn
        if not isinstance(node, list) or not node:
            return
        head = node[0]
        if head == 'loop':
            for child in node[1:]:
                scan_step(child, True)
            return
        if head == 'cond':
            for clause in node[1:]:
                if not isinstance(clause, list) or not clause:
                    continue
                test = clause[0]
                if (isinstance(test, list) and len(test) == 3 and test[0] == '='
                        and (test[1] == 'op' or test[2] == 'op')):
                    b = _lisp_int(test[2] if test[1] == 'op' else test[1])
                    if b is None:
                        continue
                    if in_loop:
                        for sub in sexp.walk(clause[1:]):
                            if sub and sub[0] == 'setq':
                                for i in range(1, len(sub) - 1, 2):
                                    if sub[i] == 'idx' and _lisp_int(sub[i + 1]) is not None:
                                        index_prefixes[b] = _lisp_int(sub[i + 1])
                    else:
                        for sub in sexp.walk(clause[1:]):
                            if sub and isinstance(sub[0], str) and sub[0] in defuns:
                                escape_prefixes[b] = sub[0]
                                break
                elif not in_loop and test in ('t', 'otherwise'):
                    for sub in sexp.walk(clause[1:]):
                        if sub and isinstance(sub[0], str) and sub[0] in defuns and sub[0] != 'z80-step':
                            main_fn = sub[0]
                            break
            return
        for child in node[1:]:
            scan_step(child, in_loop)

    for form in _defun_body(step):
        scan_step(form)
    if not main_fn or main_fn not in defuns:
        return [], set()

    all_prefixes = set(index_prefixes) | set(escape_prefixes)
    forms, done, groups = [], set(), {}

    def op_env(op, idx=0):
        x = (op >> 6) & 3
        y = (op >> 3) & 7
        z = op & 7
        return {'op': op, 'x': x, 'y': y, 'z': z, 'p': y >> 1, 'q': y & 1, 'idx': idx}

    # unprefixed page (all bytes except prefix bytes intercepted by z80-step)
    main_body = _defun_body(defuns[main_fn])
    for op in range(256):
        if op in all_prefixes:
            continue
        name = 'op-%02x' % op
        forms.append(name)
        groups[name] = 'main'
        env = op_env(op, 0)
        leaf, _ = _eval_dispatch(main_body, env)
        if _z80_leaf_status(leaf, defuns, env) in ('ok', 'nop'):
            done.add(name)

    # escape prefix pages (e.g. CB, DDCB, FDCB, ED)
    for pfx in sorted(escape_prefixes):
        fn_name = escape_prefixes[pfx]
        fn_body = _defun_body(defuns[fn_name])
        params = [symbol(p) for p in defuns[fn_name][2]] if isinstance(defuns[fn_name][2], list) else []
        tag = '%02x' % pfx
        if 'idx' in params:
            # indexed escape page (CB, plus DD CB / FD CB when z80-step has index prefixes and body branches on idx)
            variants = [(tag, 0)]
            if any(f and f[0] == 'if' and _has_call([f[1]], {'>', '/=', '='}) and 'idx' in str(f[1])
                   for f in sexp.walk(fn_body)):
                for ipfx, idx_val in sorted(index_prefixes.items()):
                    variants.append(('%02x%s' % (ipfx, tag), idx_val))
            for grp, idx_val in variants:
                for op in range(256):
                    name = '%s-%02x' % (grp, op)
                    forms.append(name)
                    groups[name] = grp
                    env = op_env(op, idx_val)
                    leaf, _ = _eval_dispatch(fn_body, env)
                    if _z80_leaf_status(leaf, defuns, env) == 'ok':
                        done.add(name)
        else:
            # unindexed escape page (ED): exclude unallocated default-arm cycle-only NOPs
            for op in range(256):
                env = op_env(op, 0)
                leaf, used_default = _eval_dispatch(fn_body, env)
                status = _z80_leaf_status(leaf, defuns, env)
                if status == 'nop' and used_default:
                    continue
                name = '%s-%02x' % (tag, op)
                forms.append(name)
                groups[name] = tag
                if status == 'ok':
                    done.add(name)

    scan._LAST_GROUPS['z80'] = groups
    return forms, done & set(forms)


def gx(tree, base, rule=None):
    """GX: declarative DEF-GX-CMD + DEFBPREG/DEFCPREG/DEFXFREG (modern src/isa/gx/), falling back
    to legacy FIFO command / BP-write dispatch in GX-FIFO-BYTE / COMMAND / BP-WRITE for older commits."""
    import scan
    # Modern declarative GX: defgxcmd (cmd.lisp) + defbpreg / defcpreg / defxfreg (regs.lisp)
    decl_forms, decl_done, decl_groups = [], set(), {}
    decl_heads = (('defgxcmd', 'cmd'), ('defbpreg', 'bp'), ('defcpreg', 'cp'), ('defxfreg', 'xf'))
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if not f or type(f[0]) is not str or len(f) < 2:
                continue
            for hd, grp in decl_heads:
                if f[0] == hd:
                    nm = symbol(f[1])
                    if nm:
                        key = '%s:%s' % (grp, nm)
                        if key not in decl_groups:
                            decl_forms.append(key)
                            decl_groups[key] = grp
                            decl_done.add(key)
    if any(g == 'cmd' for g in decl_groups.values()):
        scan._LAST_GROUPS['gx'] = decl_groups
        return decl_forms, decl_done

    defuns = _defuns(tree, base)
    fifo = defuns.get('gx-fifo-byte')
    if not fifo:
        return [], set()

    # find the opcode-length COND over B inside gx-fifo-byte
    fifo_cond = None
    for f in sexp.walk(_defun_body(fifo)):
        if f and f[0] == 'cond' and any(isinstance(c, list) and c and 'b' in str(c[0]) for c in f[1:]):
            fifo_cond = f
            break
    if not fifo_cond:
        return [], set()

    cmd_cond = None
    if 'command' in defuns:
        for f in sexp.walk(_defun_body(defuns['command'])):
            if f and f[0] == 'cond' and any(isinstance(c, list) and c and 'op' in str(c[0]) for c in f[1:]):
                cmd_cond = f
                break
    asm_body = _defun_body(defuns['assemble']) if 'assemble' in defuns else None

    forms, done, groups = [], set(), {}
    for b in range(256):
        matched = None
        for clause in fifo_cond[1:]:
            if not isinstance(clause, list) or not clause:
                continue
            if clause[0] in ('t', 'otherwise'):
                matched = None
                break
            if _eval_pred(clause[0], {'b': b}) is True:
                matched = clause
                break
        if matched is None or _has_call(matched[1:], {'gx-gap', 'raise'}):
            continue
        need = _eval_int(matched[-1], {'b': b})
        if need == 0:
            name = 'op-%02x' % b
            forms.append(name)
            groups[name] = 'cmd'
            done.add(name)
            continue
        if not cmd_cond:
            name = 'op-%02x' % b
            forms.append(name)
            groups[name] = 'cmd'
            continue
        # match against command's COND over op
        c_clause, is_draw = None, False
        for clause in cmd_cond[1:]:
            if not isinstance(clause, list) or not clause:
                continue
            if clause[0] in ('t', 'otherwise'):
                c_clause, is_draw = clause, True
                break
            if _eval_pred(clause[0], {'op': b}) is True:
                c_clause = clause
                break
        if c_clause is None:
            continue
        if not is_draw:
            name = 'op-%02x' % b
            forms.append(name)
            groups[name] = 'cmd'
            if not _has_call(c_clause[1:], {'gx-gap', 'raise'}):
                done.add(name)
        else:
            name = 'draw-%02x' % b
            forms.append(name)
            groups[name] = 'draw'
            gapped = False
            for w in sexp.walk(c_clause[1:]):
                if w and w[0] == 'when' and len(w) >= 3 and _has_call(w[2:], {'gx-gap', 'raise'}):
                    if _eval_pred(w[1], {'op': b}) is True:
                        gapped = True
                        break
            asm_ok = True
            if asm_body is not None:
                leaf, used_default = _eval_dispatch(asm_body, {'prim': b & 0xF8})
                if leaf is None or (used_default and [x for x in leaf if x != 'nil'] == []) \
                        or _has_call(leaf, {'gx-gap', 'raise'}):
                    asm_ok = False
            if not gapped and asm_ok:
                done.add(name)

    # active BP action registers dispatched by bp-write
    if 'bp-write' in defuns:
        bp_cond = None
        for f in sexp.walk(_defun_body(defuns['bp-write'])):
            if f and f[0] == 'cond' and any(isinstance(c, list) and c and 'reg' in str(c[0]) for c in f[1:]):
                bp_cond = f
                break
        if bp_cond:
            for reg in range(256):
                env = {'reg': reg}
                hit, ok = False, False
                for clause in bp_cond[1:]:
                    if not isinstance(clause, list) or not clause:
                        continue
                    test = clause[0]
                    if test in ('t', 'otherwise'):
                        # inspect nested (case reg ...) inside the default BP store arm
                        for sub in sexp.walk(clause[1:]):
                            if sub and sub[0] == 'case' and len(sub) > 2 and sub[1] == 'reg':
                                for sc in sub[2:]:
                                    if not isinstance(sc, list) or not sc or sc[0] in ('t', 'otherwise'):
                                        continue
                                    ks = sc[0] if isinstance(sc[0], list) else [sc[0]]
                                    if any(_lisp_int(k) == reg for k in ks):
                                        hit = True
                                        ok = not _has_call(sc[1:], {'gx-gap', 'raise'})
                                        break
                                break
                        break
                    r = _eval_pred(test, env)
                    if r is True or r is None:
                        # r is None when test constrains reg AND a runtime bit (e.g. logbitp 23 v)
                        hit = True
                        ok = not _has_call(clause[1:], {'gx-gap', 'raise'})
                        break
                if hit:
                    name = 'bp-%02x' % reg
                    forms.append(name)
                    groups[name] = 'bp'
                    if ok:
                        done.add(name)

    scan._LAST_GROUPS['gx'] = groups
    return forms, done & set(forms)


def _eval_int_set(expr, env_sets):
    """evaluate integer Lisp expression EXPR over small sets of integer bindings in ENV_SETS"""
    if isinstance(expr, str) and not isinstance(expr, Str):
        if expr in env_sets:
            return set(env_sets[expr])
        v = _lisp_int(expr)
        return {v} if v is not None else set()
    if not isinstance(expr, list) or not expr:
        return set()
    op = expr[0]
    if op not in ('+', '-', '*', 'ash', 'logand', 'logior', 'mod'):
        return set()
    arg_sets = [_eval_int_set(a, env_sets) for a in expr[1:]]
    if any(not s or len(s) > 32 for s in arg_sets):
        return set()
    # Cartesian product over small sets
    combos = [()]
    for s in arg_sets:
        combos = [c + (v,) for c in combos for v in sorted(s)]
        if len(combos) > 64:
            return set()
    out = set()
    for vals in combos:
        if op == '+':
            out.add(sum(vals))
        elif op == '-':
            out.add(-vals[0] if len(vals) == 1 else vals[0] - sum(vals[1:]))
        elif op == '*':
            p = 1
            for v in vals:
                p *= v
            out.add(p)
        elif op == 'ash' and len(vals) == 2:
            out.add(vals[0] << vals[1] if vals[1] >= 0 else vals[0] >> (-vals[1]))
        elif op == 'logand':
            acc = vals[0]
            for v in vals[1:]:
                acc &= v
            out.add(acc)
        elif op == 'logior':
            acc = vals[0]
            for v in vals[1:]:
                acc |= v
            out.add(acc)
        elif op == 'mod' and len(vals) == 2 and vals[1]:
            out.add(vals[0] % vals[1])
    return out


def _refine_env_sets(test, env_sets):
    """narrow variable value sets in ENV_SETS using simple integer predicates in TEST"""
    out = {k: set(v) for k, v in env_sets.items()}
    if not isinstance(test, list) or not test:
        return out
    op = test[0]
    if op == 'and':
        for sub in test[1:]:
            out = _refine_env_sets(sub, out)
        return out
    if op == 'or':
        # union of each branch's refinements per variable
        branches = [_refine_env_sets(sub, env_sets) for sub in test[1:]]
        for k in list(out):
            if any(b[k] != env_sets[k] for b in branches):
                out[k] = set().union(*(b[k] for b in branches))
        return out
    if op in ('=', '/=', '<', '<=', '>', '>=') and len(test) == 3:
        var, c = None, None
        if isinstance(test[1], str) and test[1] in out and _lisp_int(test[2]) is not None:
            var, c, cmp_op = test[1], _lisp_int(test[2]), op
        elif isinstance(test[2], str) and test[2] in out and _lisp_int(test[1]) is not None:
            flip = {'=': '=', '/=': '/=', '<': '>', '<=': '>=', '>': '<', '>=': '<='}
            var, c, cmp_op = test[2], _lisp_int(test[1]), flip[op]
        if var is not None:
            fn = {'=': lambda x: x == c, '/=': lambda x: x != c, '<': lambda x: x < c,
                  '<=': lambda x: x <= c, '>': lambda x: x > c, '>=': lambda x: x >= c}[cmp_op]
            out[var] = {x for x in out[var] if fn(x)}
    return out


def _subtract_env_sets(test, env_sets):
    """remove values from ENV_SETS that are guaranteed to satisfy TEST (for subsequent COND clauses)"""
    out = {k: set(v) for k, v in env_sets.items()}
    if not isinstance(test, list) or not test:
        return out
    op = test[0]
    if op == 'or':
        # if any disjunct is unconditionally true for a value, that value never reaches later clauses
        for sub in test[1:]:
            out = _subtract_env_sets(sub, out)
        return out
    if op in ('=', '/=', '<', '<=', '>', '>=') and len(test) == 3:
        neg = {'=': '/=', '/=': '=', '<': '>=', '<=': '>', '>': '<=', '>=': '<'}
        return _refine_env_sets([neg[op], test[1], test[2]], out)
    return out


def nds2d(tree, base, rule=None):
    """DS 2D engines: hardware I/O registers accessed via REG16/REG32 and E2D-IO-WRITE across
    the engine's files (and any readable registers in E2D-IO-READ not yet consumed)"""
    defuns = _defuns(tree, base)
    if not defuns:
        return [], set()

    # read the register file size from (defstruct (e2d ...) ... (regs (make-array N ...)))
    reg_size = 112
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defstruct' and len(f) > 2:
                for slot in f[2:]:
                    if isinstance(slot, list) and len(slot) >= 2 and slot[0] == 'regs' \
                            and isinstance(slot[1], list) and len(slot[1]) >= 2 and slot[1][0] == 'make-array':
                        n = _lisp_int(slot[1][1])
                        if n:
                            reg_size = n

    params = {name: [symbol(p) for p in fn[2]] if isinstance(fn[2], list) else []
              for name, fn in defuns.items()}
    domains = {name: {} for name in defuns}

    def walk_expr(expr, env, on_call=None, on_reg=None):
        if not isinstance(expr, list) or not expr:
            return
        head = expr[0]
        if head == 'declare':
            return
        if head == 'dotimes' and len(expr) >= 3 and isinstance(expr[1], list) and len(expr[1]) >= 2:
            var = symbol(expr[1][0])
            nvals = _eval_int_set(expr[1][1], env)
            sub = dict(env)
            if var and len(nvals) == 1:
                n = next(iter(nvals))
                if 0 < n <= 16:
                    sub[var] = set(range(n))
            for b in expr[2:]:
                walk_expr(b, sub, on_call, on_reg)
            return
        if head in ('let', 'let*') and len(expr) >= 3 and isinstance(expr[1], list):
            sub = dict(env)
            for b in expr[1]:
                if isinstance(b, list) and len(b) == 2 and isinstance(b[0], str):
                    walk_expr(b[1], sub if head == 'let*' else env, on_call, on_reg)
                    vals = _eval_int_set(b[1], sub if head == 'let*' else env)
                    if vals:
                        sub[b[0]] = vals
            for b in expr[2:]:
                walk_expr(b, sub, on_call, on_reg)
            return
        if head == 'cond':
            rem = {k: set(v) for k, v in env.items()}
            for clause in expr[1:]:
                if not isinstance(clause, list) or not clause:
                    continue
                test = clause[0]
                if test in ('t', 'otherwise'):
                    branch = rem
                else:
                    walk_expr(test, rem, on_call, on_reg)
                    branch = _refine_env_sets(test, rem)
                    rem = _subtract_env_sets(test, rem)
                for b in clause[1:]:
                    walk_expr(b, branch, on_call, on_reg)
            return
        if head in ('if', 'when', 'unless') and len(expr) >= 3:
            walk_expr(expr[1], env, on_call, on_reg)
            then_env = _refine_env_sets(expr[1], env) if head != 'unless' else env
            walk_expr(expr[2], then_env, on_call, on_reg)
            for b in expr[3:]:
                walk_expr(b, env, on_call, on_reg)
            return
        if on_reg is not None and head in ('reg16', 'reg32') and len(expr) >= 3:
            width = 2 if head == 'reg16' else 4
            for off in _eval_int_set(expr[2], env):
                if 0 <= off < reg_size:
                    on_reg(off, width)
        if on_call is not None and isinstance(head, str) and head in defuns:
            on_call(head, expr[1:], env)
        for sub in expr[1:]:
            walk_expr(sub, env, on_call, on_reg)

    # fixed-point propagation of small integer parameter domains across internal calls
    for _ in range(4):
        changed = False

        def record_call(callee, args, env):
            nonlocal changed
            ps = params[callee]
            for p, a in zip(ps, args):
                vals = _eval_int_set(a, env)
                if vals and len(vals) <= 16:
                    cur = domains[callee].setdefault(p, set())
                    if not vals <= cur:
                        cur |= vals
                        changed = True

        for name, fn in defuns.items():
            for form in _defun_body(fn):
                walk_expr(form, domains[name], on_call=record_call)
        if not changed:
            break

    consumed = {}  # offset -> width in bytes (2 or 4)

    def record_reg(off, width):
        consumed[off] = max(consumed.get(off, 0), width)

    for name, fn in defuns.items():
        for form in _defun_body(fn):
            walk_expr(form, domains[name], on_reg=record_reg)

    # special write-only register dispatch in e2d-io-write (e.g. (= addr #x68) DISP_MMEM_FIFO)
    if 'e2d-io-write' in defuns:
        for f in sexp.walk(_defun_body(defuns['e2d-io-write'])):
            if f and f[0] == '=' and len(f) == 3 and (f[1] == 'addr' or f[2] == 'addr'):
                off = _lisp_int(f[2] if f[1] == 'addr' else f[1])
                if off is not None and 0 <= off < reg_size:
                    record_reg(off, 4)

    covered_bytes = {off + i for off, w in consumed.items() for i in range(w)}
    all_regs = set(consumed)

    # include any readable register in e2d-io-read not yet consumed (shows grey until used)
    if 'e2d-io-read' in defuns:
        read_pred = None
        for f in sexp.walk(_defun_body(defuns['e2d-io-read'])):
            if f and f[0] == 'or' and any('a' in str(sub) for sub in f[1:]):
                read_pred = f
                break
        if read_pred:
            def eval_read(expr, a):
                if isinstance(expr, list) and expr and expr[0] == '=' and len(expr) == 3 \
                        and isinstance(expr[1], list) and expr[1][:1] == ['e2d-id']:
                    return _lisp_int(expr[2]) == 0
                if isinstance(expr, list) and expr and expr[0] in ('and', 'or'):
                    res = [eval_read(s, a) for s in expr[1:]]
                    return all(res) if expr[0] == 'and' else any(res)
                return _eval_pred(expr, {'a': a}) is True

            for off in range(0, reg_size, 2):
                if eval_read(read_pred, off) and off not in covered_bytes:
                    all_regs.add(off)

    forms = ['reg-%02x' % off for off in sorted(all_regs)]
    done = {'reg-%02x' % off for off in consumed}
    return forms, done & set(forms)


def _case_keywords(fn, var=None):
    """keyword keys handled by (case VAR ...) / (ecase VAR ...) inside FN (ignoring default/t arms)"""
    if not fn:
        return set()
    out = set()
    for f in sexp.walk(_defun_body(fn)):
        if f and isinstance(f[0], str) and f[0] in ('case', 'ecase') and len(f) > 2:
            if var is not None and f[1] != var:
                continue
            for clause in f[2:]:
                if not isinstance(clause, list) or not clause:
                    continue
                key = clause[0]
                if key in ('t', 'otherwise'):
                    continue
                if _has_call(clause[1:], {'error'}):
                    continue
                keys = key if isinstance(key, list) else [key]
                for k in keys:
                    s = symbol(k)
                    if s and s.startswith(':'):
                        out.add(s)
    return out


def _by_op(tree, base, enc_def, sem_specs, extra_ops=None, op_pred=None):
    """encodings (ENC_DEF name ... :op :OP) matched against semantic definitions keyed by OP"""
    import scan
    forms, by_name = [], {}
    for path in tree.files(base, tree.loaded(base)):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == enc_def and len(f) > 1 and symbol(f[1]):
                nm = symbol(f[1])
                if nm not in by_name:
                    forms.append(nm)
                kv = _plist(f[2:])
                op = symbol(kv.get(':op'))
                by_name[nm] = op.lstrip(':') if op else ''
    ops = set(extra_ops or ())
    for spec in sem_specs:
        ops |= set(scan.pick(tree, base, spec))
    done = {nm for nm in forms if by_name[nm] in ops or (op_pred and op_pred(by_name[nm]))}
    return forms, done


def arc(tree, base, rule=None):
    """ARC: binutils' encodings (DEFARCENC, gen/opcodes.lisp) with :bin mnemonic, matched against
    handled (string= bin ...) and (member bin '(...)) clauses in ARC-EMIT-BODY (defarc.lisp)"""
    forms, bins = [], {}
    for path in tree.files(base, ['gen/opcodes.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if f and f[0] == 'defarcenc' and len(f) > 2 and symbol(f[1]):
                nm = symbol(f[1])
                if nm not in bins:
                    forms.append(nm)
                kv = _plist(f[3:])
                b = kv.get(':bin')
                bins[nm] = str(b).lower() if isinstance(b, Str) else (symbol(b) or '')
    handled = set()
    fn = _defuns(tree, base).get('arc-emit-body')
    if fn:
        for f in sexp.walk(_defun_body(fn)):
            if f and f[0] == 'cond':
                for clause in f[1:]:
                    if not isinstance(clause, list) or len(clause) < 2 or _has_call(clause[1:], {'error'}):
                        continue
                    test = clause[0]
                    if not isinstance(test, list) or len(test) < 3 or test[1] != 'bin':
                        continue
                    if test[0] == 'string=' and isinstance(test[2], Str):
                        handled.add(str(test[2]).lower())
                    elif test[0] == 'member':
                        lst = test[2]
                        if isinstance(lst, list) and lst[:1] == ['quote'] and len(lst) == 2:
                            lst = lst[1]
                        if isinstance(lst, list):
                            for item in lst:
                                if isinstance(item, Str):
                                    handled.add(str(item).lower())
    return forms, {nm for nm in forms if bins[nm] in handled}


def bpf(tree, base, rule=None):
    """BPF (cBPF and eBPF): gen/opcodes.lisp's DEFBPF rows verified against the class/op dispatch in
    flow.lisp, alu.lisp and memory.lisp"""
    import scan
    defuns = _defuns(tree, base)
    math_ops = _case_keywords(defuns.get('bpf-math'), 'op')
    test_ops = _case_keywords(defuns.get('bpf-test'), 'op')
    cbpf_cls = _case_keywords(defuns.get('cbpf-effect'), 'class')
    cbpf_misc = _case_keywords(defuns.get('cbpf-effect'), 'op')
    ebpf_cls = _case_keywords(defuns.get('ebpf-effect'), 'class')
    ebpf_jmp = _case_keywords(defuns.get('ebpf-jump'), 'op')
    ebpf_ato = _case_keywords(defuns.get('ebpf-atomic'), 'mode')
    widths = _case_keywords(defuns.get('bpf-width'), 'kind')
    forms, done, groups = [], set(), {}
    for path in tree.files(base, ['gen/opcodes.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if not (f and f[0] == 'defbpf' and len(f) >= 5 and isinstance(f[3], list)):
                continue
            isa, nm = symbol(f[1]), symbol(f[2])
            if not (isa and nm):
                continue
            key = [symbol(x) for x in f[3]]
            full = isa + ':' + nm
            if full not in groups:
                forms.append(full)
                groups[full] = isa
            cls = key[0] if key else None
            op = key[1] if len(key) > 1 else None
            mode = key[2] if len(key) > 2 else None
            sub = key[3] if len(key) > 3 else None
            ok = False
            if isa == 'cbpf' and cls in cbpf_cls:
                if cls == ':alu':
                    ok = op in math_ops
                elif cls == ':jmp':
                    ok = op == ':ja' or op in test_ops
                elif cls == ':misc':
                    ok = op in cbpf_misc
                elif cls == ':ret':
                    ok = op in (':a', ':k')
                elif cls in (':st', ':stx'):
                    ok = 'cbpf-memory' in defuns
                elif cls in (':ld', ':ldx'):
                    ok = 'cbpf-memory' in defuns and (op in widths or op in (':imm', ':mem', ':msh'))
            elif isa == 'ebpf' and cls in ebpf_cls:
                if cls in (':alu', ':alu64'):
                    ok = op == ':end' or op in math_ops
                elif cls in (':jmp', ':jmp32'):
                    ok = op in ebpf_jmp or op in test_ops
                elif cls in (':ldx', ':st', ':stx'):
                    ok = op in widths and (mode != ':atomic' or sub in ebpf_ato)
                elif cls == ':ld':
                    ok = mode == ':imm' or (op in widths and mode in (':abs', ':ind'))
            if ok:
                done.add(full)
    scan._LAST_GROUPS['bpf'] = groups
    return forms, done & set(forms)


def dex(tree, base, rule=None):
    """Dalvik DEX: gen/opcodes.lisp's DEFDEX rows verified against the opcode dispatch in flow.lisp,
    object.lisp and number.lisp"""
    import scan
    defuns = _defuns(tree, base)
    body_ops = _case_keywords(defuns.get('dex-body'), 'op')
    ref_ops = _case_keywords(defuns.get('dex-reference'), 'op')
    flt_ops = _case_keywords(defuns.get('dex-float'), 'op')
    int_ops = _case_keywords(defuns.get('dex-integer'), 'op')
    if_ops = _case_keywords(defuns.get('dex-if'), 'kind')
    conv_dst = _case_keywords(defuns.get('dex-conversion'), 'dst') | {':float', ':double'}
    forms, done, groups = [], set(), {}
    for path in tree.files(base, ['gen/opcodes.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if not (f and f[0] == 'defdex' and len(f) >= 6 and isinstance(f[5], list)):
                continue
            nm = str(f[1]).lower() if isinstance(f[1], Str) else symbol(f[1])
            key = [symbol(x) for x in f[5]]
            if not (nm and key):
                continue
            op = key[0]
            ty = key[1] if len(key) > 1 else None
            dst = key[2] if len(key) > 2 else None
            if nm not in groups:
                forms.append(nm)
                if op in (':nop', ':goto', ':if', ':packed', ':sparse', ':return', ':throw'):
                    groups[nm] = 'control'
                elif op in (':move', ':const'):
                    groups[nm] = 'move/const'
                elif op in (':aget', ':aput', ':array', ':fill'):
                    groups[nm] = 'array'
                elif op in (':invoke', ':filled'):
                    groups[nm] = 'invoke'
                elif op in ref_ops:
                    groups[nm] = 'object/field'
                else:
                    groups[nm] = 'numeric'
            ok = False
            if op in body_ops:
                if op == ':if':
                    ok = ty in if_ops
                elif op in ref_ops:
                    ok = True
                else:
                    ok = True
            elif 'dex-number' in defuns:
                if ty == ':to':
                    ok = dst in conv_dst
                elif ty in (':float', ':double'):
                    ok = op in flt_ops
                else:
                    ok = op in int_ops
            if ok:
                done.add(nm)
    scan._LAST_GROUPS['dex'] = groups
    return forms, done & set(forms)


def ez80(tree, base, rule=None):
    """Zilog eZ80: gen/opcodes.lisp's five opcode pages (DEFEZ80OP/CB/ED/DD/FD) matched by mnemonic
    against DEFEZ80SEM in sem.lisp"""
    import scan
    pages = {'defez80op': 'op', 'defez80cb': 'cb', 'defez80ed': 'ed', 'defez80dd': 'dd', 'defez80fd': 'fd'}
    sems = set(scan.pick(tree, base, {'def': 'defez80sem'}))
    forms, done, groups = [], set(), {}
    for path in tree.files(base, ['gen/opcodes.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if not (f and isinstance(f[0], str) and f[0] in pages and len(f) >= 3):
                continue
            pfx = pages[f[0]]
            code = symbol(f[1])
            mnem = symbol(f[2])
            if not (code and mnem):
                continue
            if code.startswith('#x'):
                code = code[2:]
            nm = pfx + '-' + code
            if nm not in groups:
                forms.append(nm)
                groups[nm] = pfx
            if mnem in sems:
                done.add(nm)
    scan._LAST_GROUPS['ez80'] = groups
    return forms, done & set(forms)


def hppa(tree, base, rule=None):
    """HP PA-RISC: gen/opcodes.lisp's DEFHPPAENC entries matched by :op against DEFHPPA and its FP macros"""
    return _by_op(tree, base, 'defhppaenc', [
        {'def': ['defhppa', 'defhppa-int-to-f', 'defhppa-f-to-int', 'defhppa-fbin-f', 'defhppa-fbin-d']},
    ])


def mn10300(tree, base, rule=None):
    """MN10300/AM33: gen/opcodes.lisp's DEFMNENC entries matched by :op against DEFMN-FAMILY and the
    branch/parallel macros in flow.lisp, fpu.lisp and dsp.lisp"""
    top = _heads_present(tree, base)
    extra = set()
    # read branch mnemonic tables directly from define-mn-int-branches and define-mn-fcond-branches
    for path in tree.files(base, tree.loaded(base)):
        for f in tree.forms(path):
            if not (isinstance(f, list) and len(f) >= 4 and f[0] == 'defmacro'):
                continue
            mname = symbol(f[1])
            if mname not in top or mname not in ('define-mn-int-branches', 'define-mn-fcond-branches'):
                continue
            for sub in sexp.walk(f[3:]):
                if sub and sub[0] == 'let' and len(sub) >= 2 and isinstance(sub[1], list):
                    for bind in sub[1]:
                        if isinstance(bind, list) and len(bind) == 2 and symbol(bind[0]) in ('bpairs', 'lpairs', 'pairs'):
                            val = bind[1][1] if isinstance(bind[1], list) and bind[1][:1] == ['quote'] else bind[1]
                            if isinstance(val, list):
                                for row in val:
                                    if isinstance(row, list):
                                        for item in row[:-1]:
                                            s = symbol(item)
                                            if s:
                                                extra.add(s)
    par_ok = 'define-mn-parallel-insns' in top
    return _by_op(tree, base, 'defmnenc', [{'def': 'defmn-family'}], extra_ops=extra,
                  op_pred=(lambda op: '_' in op) if par_ok else None)


def ns32k(tree, base, rule):
    """NS32000: DEFNS32KENC matched against DEFNS32K, DEF-NS32K-BWD (B/W/D) and the expansion-time
    branch, Scc and FP-conversion families"""
    import scan
    m = scan.measure_isa(tree, 'ns32k', {k: v for k, v in rule.items() if k != 'custom'})
    forms, done = m['forms'], set(m['done'])
    top = _heads_present(tree, base)
    ccs = ('eq', 'ne', 'cs', 'cc', 'hi', 'ls', 'gt', 'le', 'fs', 'fc', 'lo', 'hs', 'lt', 'ge', 'ut', 'uf')
    extra = set()
    if 'def-ns32k-scc-all' in top:
        extra |= {'s' + c + s for c in ccs for s in ('b', 'w', 'd')}
    if 'def-ns32k-branches' in top:
        extra |= {('br' if c == 'ut' else 'b' + c) for c in ccs}
    if 'def-ns32k-int-to-flt' in top:
        extra |= {'mov' + i + f for i in ('b', 'w', 'd') for f in ('f', 'l')}
    if 'def-ns32k-flt-to-int' in top:
        extra |= {o + f + i for o in ('round', 'trunc', 'floor') for f in ('f', 'l') for i in ('b', 'w', 'd')}
    return forms, (done | extra) & set(forms)


def rx(tree, base, rule=None):
    """Renesas RX: gen/opcodes.lisp's DEFRXENC entries matched by :op against DEFRX and DEFRX-FBIN"""
    return _by_op(tree, base, 'defrxenc', [
        {'def': 'defrx'},
        {'def': 'defrx-fbin', 'arg': 1},
        {'def': 'defrx-fbin', 'arg': 2},
    ])


def wasm(tree, base, rule=None):
    """WebAssembly: gen/opcodes.lisp's DEFWASM rows verified against the opcode dispatch in flow.lisp,
    number.lisp, memory.lisp, object.lisp and simd.lisp"""
    import scan
    defuns = _defuns(tree, base)
    body_ops = _case_keywords(defuns.get('wasm-body'))
    ctrl_ops = _case_keywords(defuns.get('wasm-control'), 'op')
    obj_ops = _case_keywords(defuns.get('wasm-object'), 'op')
    mem_ops = _case_keywords(defuns.get('wasm-memory'), 'op')
    rmw_ops = _case_keywords(defuns.get('wasm-atomic'), 'rmw')
    if 'wasm-atomic' in defuns:
        for f in sexp.walk(_defun_body(defuns['wasm-atomic'])):
            if f and isinstance(f[0], str) and f[0] == 'member' and len(f) >= 3 and f[1] == 'rmw':
                lst = f[2][1] if isinstance(f[2], list) and f[2][:1] == ['quote'] and len(f[2]) == 2 else f[2]
                if isinstance(lst, list):
                    rmw_ops |= {symbol(x) for x in lst if symbol(x) and symbol(x).startswith(':')}
    simd_ops = _case_keywords(defuns.get('wasm-simd'), 'kind')
    wide_ops = _case_keywords(defuns.get('wasm-wide-lane'), 'kind')
    wide_bin = _case_keywords(defuns.get('wasm-wide-lane'), 'op')
    int_ops = _case_keywords(defuns.get('wasm-int'), 'op')
    flt_ops = _case_keywords(defuns.get('wasm-float'), 'op')
    cvt_ops = _case_keywords(defuns.get('wasm-convert'), 'op')
    widths = _case_keywords(defuns.get('wasm-width'), 'ty')
    forms, done, groups = [], set(), {}
    for path in tree.files(base, ['gen/opcodes.lisp']):
        for f in sexp.walk(tree.forms(path)):
            if not (f and f[0] == 'defwasm' and len(f) >= 6 and isinstance(f[5], list)):
                continue
            nm = str(f[1]).lower() if isinstance(f[1], Str) else symbol(f[1])
            key = [symbol(x) for x in f[5]]
            if not (nm and key):
                continue
            k0 = key[0]
            if nm not in groups:
                forms.append(nm)
                if k0.startswith(':v'):
                    groups[nm] = 'simd'
                elif k0 == ':atomic':
                    groups[nm] = 'atomic'
                elif k0 in (':load', ':store', ':memory.size', ':memory.grow', ':memory.copy',
                            ':memory.fill', ':memory.init', ':data.drop'):
                    groups[nm] = 'memory'
                elif k0 in (':const', ':unop', ':binop', ':testop', ':relop', ':cvtop'):
                    groups[nm] = 'numeric'
                elif k0 in obj_ops:
                    groups[nm] = 'gc/table'
                else:
                    groups[nm] = 'control'
            ok = False
            if k0 in (':const', ':vconst'):
                ok = k0 in body_ops
            elif k0 in (':unop', ':binop', ':testop', ':relop'):
                ty = key[1] if len(key) > 1 else None
                op = key[2] if len(key) > 2 else None
                ok = k0 in body_ops and ty in widths and (op in flt_ops if ty in (':f32', ':f64') else op in int_ops)
            elif k0 == ':cvtop':
                dst = key[1] if len(key) > 1 else None
                src = key[2] if len(key) > 2 else None
                op = key[3] if len(key) > 3 else None
                ok = k0 in body_ops and dst in widths and src in widths and op in cvt_ops
            elif k0 in (':load', ':store', ':vload', ':vstore', ':vload_lane', ':vstore_lane'):
                ok = k0 in body_ops and k0 in mem_ops
            elif k0 == ':atomic':
                if k0 in body_ops and 'wasm-atomic' in defuns:
                    if len(key) > 2 and key[2] == ':fence':
                        ok = True
                    elif len(key) > 4:
                        ok = key[4] in rmw_ops
                    elif len(key) > 3:
                        op = key[3]
                        ok = op in (':notify', ':wait32', ':wait64') or op.startswith((':load', ':store'))
            elif k0 in body_ops:
                ok = True
            elif k0.startswith(':v') and 'wasm-simd' in defuns:
                ty = key[1] if len(key) > 1 else None
                if k0 in wide_ops:
                    if k0 == ':vcvtop':
                        ok = len(key) > 7 and key[7] in cvt_ops
                    elif k0 == ':vextbinop':
                        ok = len(key) > 7 and key[7] in wide_bin
                    else:
                        ok = True
                elif k0 in simd_ops:
                    op = (key[2] if ty == ':v128' else key[4]) if len(key) > (2 if ty == ':v128' else 4) else None
                    if k0 in (':vunop', ':vvunop', ':vbinop', ':vvbinop', ':vrelop', ':vshiftop',
                              ':vternop', ':vvternop'):
                        ok = ty in widths and (op in flt_ops if ty in (':f32', ':f64') else op in int_ops)
                    else:
                        ok = True
            elif k0 in ctrl_ops or k0 in obj_ops:
                ok = True
            if ok:
                done.add(nm)
    scan._LAST_GROUPS['wasm'] = groups
    return forms, done & set(forms)


_SASS128_ALU_SUFFIXES = ('-rr', '-ri', '-rc', '-ir', '-cr', '-ur', '-ru')
_SM89_SINGLE_WRAPPERS = {'defsm89-fadd-form', 'defsm89-f64-form', 'defsm89-hvec-form', 'defsm89-hfma2-form'}
_SM89_QUAD_WRAPPERS = {'defsm89-unary-b', 'defsm89-i2f-forms'}
_SM89_QUAD_SUFFIXES = ('-rr', '-ir', '-cr', '-ur')


def _sass128(tree, base, rule, isa_name):
    """Unified 128-bit NVSASS (sm86 / sm89): reads the encoding table (gen/enc.lisp or
    gen/<isa>-enc.lisp) and collects semantics from both direct DEFSM86/DEFSM89 forms (legacy)
    and parametric (,def-mac ...) / (,defalu-mac ...) / SM89 wrapper macros inside sass128-*.lisp,
    evaluating is-sm89 / (eq isa-sym 'sm89) compile-time branches."""
    import scan
    is_sm89 = (isa_name == 'sm89')
    m = scan.measure_isa(tree, isa_name, {k: v for k, v in rule.items() if k != 'custom'}, base=base)
    forms, done = list(m['forms']), set(m['done'])

    def eval_cond(test):
        if test == 'is-sm89':
            return is_sm89
        if isinstance(test, list) and len(test) == 3 and test[0] == 'eq' and test[1] == 'isa-sym':
            target = test[2][1] if isinstance(test[2], list) and test[2][:1] == ['quote'] else test[2]
            return target == isa_name
        if isinstance(test, list) and len(test) == 2 and test[0] == 'not':
            r = eval_cond(test[1])
            return None if r is None else not r
        return None

    def body_refused(items):
        rest = [x for x in items
                if not (isinstance(x, list) and x and isinstance(x[0], str) and x[0].startswith(':'))
                and not isinstance(x, Str)]
        return bool(rest) and all(x == ['raise', ':not-described'] for x in rest)

    def walk_sass(node):
        if not isinstance(node, list) or not node:
            return
        hd = node[0]
        if hd in ('unquote', 'splice') and len(node) == 2:
            walk_sass(node[1])
            return
        if hd == 'defmacro' and len(node) >= 3:
            # Skip definitions of the helper wrapper macros themselves; descend into define-sass128-* bodies.
            mname = symbol(node[1]) or ''
            if mname in _SM89_SINGLE_WRAPPERS or mname in _SM89_QUAD_WRAPPERS:
                return
            for ch in node[3:]:
                walk_sass(ch)
            return
        if hd == 'if' and len(node) >= 3:
            r = eval_cond(node[1])
            if r is True:
                walk_sass(node[2])
                return
            if r is False:
                if len(node) >= 4:
                    walk_sass(node[3])
                return
        if hd == 'when' and len(node) >= 3:
            r = eval_cond(node[1])
            if r is False:
                return
            if r is True:
                for ch in node[2:]:
                    walk_sass(ch)
                return
        if hd == 'unless' and len(node) >= 3:
            r = eval_cond(node[1])
            if r is True:
                return
            if r is False:
                for ch in node[2:]:
                    walk_sass(ch)
                return
        if is_sm89 and type(hd) is str and len(node) >= 2:
            hs = symbol(hd)
            nm = symbol(node[1])
            if nm and not nm.startswith('&'):
                if hs in _SM89_SINGLE_WRAPPERS:
                    done.add(nm)
                    return
                if hs in _SM89_QUAD_WRAPPERS:
                    for suf in _SM89_QUAD_SUFFIXES:
                        done.add(nm + suf)
                    return
        if isinstance(hd, list) and len(hd) == 2 and hd[0] == 'unquote' and len(node) >= 2:
            mac = symbol(hd[1])
            nm = symbol(node[1])
            if nm and not nm.startswith('&'):
                if mac == 'def-mac' and not body_refused(node[2:]):
                    done.add(nm)
                elif mac == 'defalu-mac':
                    for pre in ('', 'u'):
                        for suf in _SASS128_ALU_SUFFIXES:
                            done.add(pre + nm + suf)
            return
        for ch in node:
            walk_sass(ch)

    for path in tree.files(base, ['sass128-*.lisp']):
        for f in tree.forms(path):
            walk_sass(f)

    return forms, done & set(forms)


def sm86(tree, base, rule=None):
    return _sass128(tree, base, rule, 'sm86')


def sm89(tree, base, rule=None):
    return _sass128(tree, base, rule, 'sm89')


def vk_extensions(tree, base):
    """the Vulkan commands that only extensions provide, lower case: a VK-COMMAND of gen/cmds.lisp whose :IN
    names no provider of kind :feature in gen/providers.lisp (no core version has it). A command without :IN
    stays counted."""
    kinds = {}
    if not tree.exists(base + '/gen/providers.lisp'):
        print('vk_extensions: no %s/gen/providers.lisp in this tree (an older one): extension commands are '
              'counted with the core ones' % base, file=sys.stderr)
        return set()
    for form in tree.forms(base + '/gen/providers.lisp'):
        if len(form) > 2 and form[0] == 'vk-provider':
            kinds[str(form[1])] = _plist(form[2]).get(':kind')
    out = set()
    # an older tree (the history measures them) may have no generated registry yet
    for form in tree.forms(base + '/gen/cmds.lisp') if tree.exists(base + '/gen/cmds.lisp') else ():
        if len(form) > 3 and form[0] == 'vk-command':
            names = _plist(form[3]).get(':in')
            if names is None:
                continue
            names = str(names).split(',')
            # 'registry' is what xspe's generator writes for a command no feature or extension requires
            unknown = [n for n in names if n not in kinds and n != 'registry']
            if unknown:
                raise ValueError('vk_extensions: %s names the provider(s) %s, not in %s/gen/providers.lisp'
                                 % (form[1], ', '.join(unknown), base))
            if not any(kinds.get(n) == ':feature' for n in names):
                out.add(str(form[1]).lower())
    return out
