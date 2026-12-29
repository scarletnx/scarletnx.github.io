# SPDX-License-Identifier: GPL-3.0-or-later
"""Measures the progress map's cells from a source tree: each ISA's forms and which of them have
semantics, each machine's components and which known OS functions it answers (about.html).
Everything is read from the tree; rules.py says where each count comes from."""

import fnmatch
import os
import re

import sources
import sexp
from sexp import Str, symbol


class Tree:
    """the Lisp files of a source tree, read once each, by directory"""

    def __init__(self, root):
        self.root = root
        self.sources = sources.Sources(os.path.join(root, 'src'))
        self._files = {}

    def files(self, base, include=('**/*.lisp',), exclude=()):
        """the files under ROOT/BASE that match a pattern of INCLUDE and none of EXCLUDE (paths relative
        to BASE, '**/' any depth)"""
        top = os.path.join(self.root, base)
        out = []
        for d, dirs, names in os.walk(top):
            dirs.sort()
            for n in sorted(names):
                rel = os.path.relpath(os.path.join(d, n), top).replace(os.sep, '/')
                if _match(rel, include) and not _match(rel, exclude):
                    out.append(os.path.join(base, rel))
        return out

    def loaded(self, base):
        """the .lisp files of BASE that its files.cmake names (any switch: a ${VAR} in a name matches any
        text), as globs relative to BASE; every .lisp file when the files.cmake names none"""
        text = self.text(base + '/files.cmake')
        globs = []
        for m in re.finditer(r'\$\{[A-Za-z_]+\}/([^\s)"]+\.lisp)', text):
            globs.append(re.sub(r'\$\{[^}]*\}', '*', m.group(1)))
        return globs or ['**/*.lisp']

    def forms(self, path):
        if path not in self._files:
            with open(os.path.join(self.root, path), encoding='utf-8', errors='replace') as f:
                self._files[path] = sexp.read(f.read())
        return self._files[path]

    def text(self, path):
        p = os.path.join(self.root, path)
        if not os.path.exists(p):
            return ''
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()

    def exists(self, path):
        return os.path.exists(os.path.join(self.root, path))

    def dirs(self, base):
        top = os.path.join(self.root, base)
        if not os.path.isdir(top):
            return []
        return sorted(d for d in os.listdir(top) if os.path.isdir(os.path.join(top, d)))


def _match(rel, patterns):
    for p in ([patterns] if isinstance(patterns, str) else patterns):
        if fnmatch.fnmatchcase(rel, p) or (p.startswith('**/') and fnmatch.fnmatchcase(rel, p[3:])):
            return True
        if '/**/' in p and fnmatch.fnmatchcase(rel, p.replace('/**/', '/')):
            return True
    return False


def _heads(spec):
    d = spec['def']
    return {d} if isinstance(d, str) else set(d)


def _names(value, spec):
    """the form names a definition's argument VALUE gives under SPEC"""
    if isinstance(value, Str):
        names = [str(value)]
    elif isinstance(value, list):
        if value and value[0] == 'quote' and len(value) == 2:
            return _names(value[1], spec)
        if len(value) == 2 and value[0] in ('quasi', 'unquote', 'splice', 'function') \
                and not isinstance(value[0], Str):
            return []   # a macro's template: the name is made at expansion time
        if 'col' in spec:
            c = spec['col']
            value = [r[c] for r in value if isinstance(r, list) and len(r) > c]
        names = [x for x in (symbol(v) if not isinstance(v, Str) else str(v) for v in value) if x]
        if spec.get('first'):
            names = names[:1]
    else:
        s = symbol(value)
        names = [s] if s else []
    if spec.get('join') is not None and len(names) > 1:
        names = [spec['join'].join(names)]
    names = [n for n in names if n and not n.startswith('&')]
    if spec.get('lower'):
        names = [n.lower() for n in names]
    if spec.get('sub'):
        pat, rep = spec['sub']
        names = [re.sub(pat, rep, n) for n in names]
    out = []
    for n in names:
        if not n:
            continue
        for pre in spec.get('prefix', ['']):
            for suf in spec.get('suffix', ['']):
                out.append(pre + n + suf)
    return out


def _options(form, spec):
    """the keywords of the (:key ...) options that follow the name argument of FORM"""
    keys = set()
    a = spec.get('arg', 1)
    for x in form[(max(a) if isinstance(a, list) else a) + 1:]:
        if isinstance(x, list) and x and isinstance(x[0], str) and x[0].startswith(':'):
            keys.add(x[0])
    return keys


def _keyword_args(form, spec):
    """the plist of FORM after its name argument, keywords as given"""
    a = spec.get('arg', 1)
    tail = form[(max(a) if isinstance(a, list) else a) + 1:]
    out = {}
    for i, x in enumerate(tail):
        if isinstance(x, str) and not isinstance(x, Str) and x.startswith(':') and i + 1 < len(tail):
            out[x] = tail[i + 1]
    return out


def _group_of(form, path, name, spec):
    """the group (a tile of the detail map) of NAME, defined by FORM in PATH: SPEC's 'group' is an
    argument's index, a keyword of the form's plist, 'file' (the file's name, the default) or 'name';
    'group_re' (a regular expression with one group) cuts that value"""
    g = spec.get('group', 'file')
    if g == 'file':
        v = os.path.splitext(os.path.basename(path))[0]
    elif g == 'name':
        v = name
    elif isinstance(g, int):
        v = form[g] if len(form) > g else None
    else:
        v = _keyword_args(form, spec).get(g)
    while isinstance(v, list) and v:
        v = v[1] if v[0] == 'quote' and len(v) == 2 else v[0]
    if v is None or isinstance(v, list):
        return ''
    v = str(v) if isinstance(v, Str) else (symbol(v) or '')
    if spec.get('group_re'):
        m = re.search(spec['group_re'], v)
        v = m.group(1) if m else ''
    return v.lstrip(':')


def pick(tree, base, spec, groups=None):
    """the names SPEC picks from the files of BASE, in definition order, without repeats; a name
    defined more than once is kept when one of its definitions passes the filters. GROUPS, a dict,
    gets each name's group (_group_of) from its first definition"""
    heads = _heads(spec)
    files = tree.files(base, spec.get('files') or tree.loaded(base), spec.get('exclude', ()))
    seen = {}
    for path in files:
        for form in sexp.walk(tree.forms(path)):
            if not form or not isinstance(form[0], str) or form[0] not in heads:
                continue
            arg = spec.get('arg', 1)
            if isinstance(arg, list):
                if len(form) <= max(arg):
                    continue
                value = [form[a] for a in arg]
                arg = max(arg)
            elif len(form) <= arg:
                continue
            else:
                value = form[arg]
            if spec.get('named') and symbol(form[1]) != spec['named']:
                continue
            opts = _options(form, spec)
            if spec.get('without') and opts & set(spec['without']):
                ok = False
            elif spec.get('with') and not opts & set(spec['with']):
                ok = False
            else:
                ok = True
            if ok and spec.get('plist'):
                kv = _keyword_args(form, spec)
                for k, want in spec['plist'].items():
                    v = kv.get(k)
                    v = symbol(v) if v is not None and not isinstance(v, list) else v
                    if want is None and v is not None and v != 'nil':
                        ok = False
                    if want is not None and str(v) != str(want):
                        ok = False
            if ok and spec.get('args'):
                # {position: [symbols]}: the argument there (or its first element) is one of them
                for pos, want in spec['args'].items():
                    v = form[pos] if len(form) > pos else None
                    v = v[0] if isinstance(v, list) and v else v
                    if (str(v) if isinstance(v, Str) else symbol(v)) not in want:
                        ok = False
            if ok and spec.get('refused'):
                # a definition whose whole body is one of these forms ((raise :not-described)) refuses the form
                rest = [x for x in form[arg + 1:]
                        if not (isinstance(x, list) and x and isinstance(x[0], str) and x[0].startswith(':'))
                        and not isinstance(x, Str)]
                if rest and all(x in spec['refused'] for x in rest):
                    ok = False
            if ok and 'body' in spec:
                # a definition with no form after its name and its first BODY arguments but options
                rest = [x for x in form[arg + spec['body']:]
                        if not (isinstance(x, list) and x and isinstance(x[0], str) and x[0].startswith(':'))
                        and not isinstance(x, Str)]
                ok = bool(rest)
            if ok and spec.get('unless_doc'):
                # a definition whose doc string (an argument, or a (:doc "...") option) says it is refused
                docs = [x for x in form[arg + 1:] if isinstance(x, Str)]
                docs += [x[1] for x in form[arg + 1:] if isinstance(x, list) and len(x) > 1 and x[0] == ':doc'
                         and isinstance(x[1], Str)]
                if any(re.search(spec['unless_doc'], d) for d in docs):
                    ok = False
            if spec.get('heads'):
                # the names are the heads of the list arguments from ARG on (NARGS of them), or of the
                # lists in a list argument: ((name address) ...)
                vals = []
                for v in form[arg:arg + spec['nargs']] if spec.get('nargs') else form[arg:]:
                    if isinstance(v, list) and v and isinstance(v[0], list):
                        vals += [w[0] for w in v if isinstance(w, list) and w]
                    elif isinstance(v, list) and v:
                        vals.append(v[0])
                names = [m for x in vals for m in _names(x, spec)]
            elif spec.get('pattern'):
                # (def "NAME_~D" (values ...) ...): one name per value
                vals = form[arg + 1] if len(form) > arg + 1 and isinstance(form[arg + 1], list) else []
                names = [re.sub('~[dD]', str(v), str(form[arg])).lower() for v in vals if not isinstance(v, list)]
            elif spec.get('rest'):
                # every argument from ARG on names forms (an enumeration's entries; with col, table rows)
                names = [n for v in form[arg:] for n in _names([v] if 'col' in spec else v, spec)]
            else:
                names = _names(value, spec)
            if spec.get('join_arg'):
                # (position, separator): the argument there, when not nil, is joined to the name
                pos, sep = spec['join_arg']
                v = form[pos] if len(form) > pos else None
                v = str(v) if isinstance(v, Str) else symbol(v)
                if v and v != 'nil':
                    names = [n + sep + v for n in names]
            for n in names:
                seen[n] = seen.get(n, False) or ok
                if groups is not None and n not in groups:
                    groups[n] = _group_of(form, path, n, spec)
    return [n for n, ok in seen.items() if ok]


def mentions(tree, base, spec, names):
    """the NAMES that occur as a symbol in the files SPEC gives, outside the definitions of
    SPEC['skip'] (the encoding tables)"""
    files = tree.files(base, spec.get('files') or tree.loaded(base), spec.get('exclude', ()))
    skip = set(spec.get('skip', ()))
    want = set(names)
    found = set()

    def visit(x):
        if isinstance(x, list):
            if x and isinstance(x[0], str) and x[0] in skip:
                return
            for y in x:
                visit(y)
        elif not isinstance(x, Str):
            s = symbol(x)
            if s in want:
                found.add(s)

    for path in files:
        for f in tree.forms(path):
            visit(f)
    return found


_LAST_GROUPS = {}   # an ISA's groups from its last measure_isa, for a custom measure that ran it


def _isa_groups(tree, base, rule, forms, groups):
    """each form's group: the rule's 'groups' picks (a list of specs) first, then the groups the forms'
    picks gave; a form with none is in the ISA's one group, named ''"""
    out = {}
    if rule.get('custom'):
        for spec in rule.get('groups', []):
            pick(tree, base, dict(spec, refused=None, unless_doc=None), out)
    for n in forms:
        if not out.get(n):
            out[n] = groups.get(n, '')
    return {n: out[n] for n in forms}


def _set_apart(tree, base, rule, m):
    """take the forms of each of RULE's 'apart' entries out of M's forms, into M['apart']: nothing is
    dropped, each entry lists what it took"""
    out = []
    for a in rule.get('apart', []):
        if a.get('custom'):
            import custom
            names = getattr(custom, a['custom'])(tree, base)
        else:
            names = set(pick(tree, base, a['pick']))
        # 'unsem': only the named forms with no semantics (a name refused in one half may be described in another)
        took = [f for f in m['forms'] if f in names and not (a.get('unsem') and f in m['done'])]
        if not took:
            continue
        out.append({'key': a['key'], 'label': a['label'], 'total': len(took),
                    'done': len(m['done'] & set(took)), 'todo': [f for f in took if f not in m['done']]})
        m['forms'] = [f for f in m['forms'] if f not in set(took)]
        m['done'] -= set(took)
        m['groups'] = {f: m['groups'][f] for f in m['forms']}
    m['apart'] = out
    return m


def measure_isa(tree, name, rule, base=None):
    """one ISA: {'forms': [...], 'done': set, 'groups': {form: group}, 'apart': [...]}; forms in table order"""
    base = base or ('src/' + tree.sources.isas.get(name, 'isa/' + name))
    return _set_apart(tree, base, rule, _measure_forms(tree, name, rule, base))


def _measure_forms(tree, name, rule, base):
    if rule.get('custom'):
        import custom
        forms, done = getattr(custom, rule['custom'])(tree, base, rule)
        forms = list(forms)
        # the groups of the rule's own picks, when the custom measure ran them (measure_isa below)
        inner = _LAST_GROUPS.pop(name, {})
        forms = list(forms)
        return {'forms': forms, 'done': set(done) & set(forms),
                'groups': _isa_groups(tree, base, rule, forms, inner)}
    forms = []
    found = {}
    specs = []
    for spec in rule.get('forms', []):
        # a 'groups' spec of the same definition gives this pick its group keys, so the names match
        for g in rule.get('groups', []):
            if g['def'] == spec['def'] and g.get('files') in (None, spec.get('files')):
                spec = dict(spec, **{k: g[k] for k in ('group', 'group_re') if k in g})
                break
        specs.append(spec)
    for spec in specs:
        for n in pick(tree, base, spec, found):
            if n not in forms:
                forms.append(n)
    done = set()
    for spec in rule.get('sem', []):
        if spec.get('mention'):
            done |= mentions(tree, base, spec, forms)
        else:
            done |= set(pick(tree, base, spec))
    if rule.get('all'):
        done = set(forms)
    done &= set(forms)
    # the default group is the file: an ISA of one table file is one group
    files = {g for n, g in found.items() if n in done or n in forms}
    if not any('group' in sp for sp in specs) and len(files) <= 1:
        found = {}
    groups = _isa_groups(tree, base, rule, forms, found)
    _LAST_GROUPS[name] = groups
    return {'forms': forms, 'done': done, 'groups': groups}


_NON_INSN_DEFS = {
    'defun', 'defmacro', 'defvar', 'defparameter', 'defconstant', 'defstruct', 'defpackage',
    'defisa', 'defregs', 'defbus', 'defmem', 'defcontrol', 'defexceptions', 'defcall',
    'defmodel', 'deftest', 'defhost', 'defclass', 'defmethod', 'defgeneric', 'deftype',
    'defsetf', 'define-model-family', 'define-decoder', 'define-executor',
    'define-index-executor', 'define-compiler-macro', 'define-symbol-macro',
    'define-condition', 'define-setf-expander', 'define-modify-macro',
    'defenum', 'defbitfield', 'defconst', 'defglobal', 'defstruct-packed',
}
_SKIP_HEAD_RE = re.compile(
    r'^(?:define-.+-(?:model|cpu|isa|state|bus|regs?|flags?|test|table|field|format|group)s?'
    r'|def.*-(?:model|reg|regs|field|flag|state|bus|table|const|type|struct|helper|macro)s?)$'
)
_REFUSED_HEAD_RE = re.compile(r'(?:-refused|-todo|-stub|-unimpl|-absent|-gap)$')
_NUM_TOK_RE = re.compile(r'^(?:#x[0-9a-f]+|#o[0-7]+|#b[01]+|\d+)$')


def auto_kind(tree, name):
    """infer an ISA's kind (cpu, gpu, dsp, vm, api) from its README title and package/state header"""
    base = 'src/' + tree.sources.isas.get(name, 'isa/' + name)
    role = tree.sources.roles.get(name)
    if role in ('cpu', 'gpu', 'dsp', 'vm', 'api'):
        return role
    readme_first = (tree.text(base + '/README.md').splitlines()[:6])
    pkg_first = (tree.text(base + '/package.lisp').splitlines()[:3])
    text = (' '.join(readme_first + pkg_first) + ' ' + name).lower()
    for _, path in tree.sources.models.get(name, ()):
        text += ' ' + tree.text('src/' + path).lower()
    if any(w in text for w in ('tensor processing', 'systolic', 'digital signal', ' dsp ', 'dsp\n', 'dsp,')) or name == 'tpu':
        return 'dsp'
    if any(w in text for w in ('shader isa', 'gpu', 'graphics processor', 'rasterizer', '2d engine', '3d engine',
                               'deflayers', 'layers and sprites', 'picture of', 'arcade board picture',
                               'video display', 'frame buffer', 'screen draws', 'vector screen',
                               'gate array', 'video ula', 'television interface', 'scanout')):
        return 'gpu'
    if any(w in text for w in ('bytecode', 'virtual machine', 'esoteric')) or name in ('bf', 'malbolge'):
        return 'vm'
    if any(w in text for w in ('graphics api', 'command buffer', 'shader ir')):
        return 'api'
    return 'cpu'


def auto_measure_isa(tree, name):
    """generic AST discovery for an ISA without a hand-written entry in rules.py:
    1) DEF*ENC encoding tables paired with DEF* semantics or compile-time executors;
    2) self-defining DEF* instruction macros (with -refused/-todo/:unread/:absent grey);
    3) direct opcode dispatch (case/ecase/cond in exec.lisp/sem.lisp, or documented sem defuns)."""
    base = 'src/' + tree.sources.isas.get(name, 'isa/' + name)
    files = tree.files(base, tree.loaded(base))
    head_forms = {}
    for p in files:
        for f in sexp.walk(tree.forms(p)):
            if not f or type(f[0]) is not str:
                continue
            h = symbol(f[0])
            if not h or not h.startswith('def') or h in _NON_INSN_DEFS or _SKIP_HEAD_RE.match(h):
                continue
            if len(f) < 2:
                continue
            a1 = f[1]
            if isinstance(a1, list) and a1 and a1[0] in ('unquote', 'splice', 'quasi'):
                continue
            head_forms.setdefault(h, []).append((p, f))

    # Strategy A: DEF*ENC table + matching semantics
    enc_heads = [h for h in sorted(head_forms) if h.endswith('enc') and len(head_forms[h]) >= 3]
    if enc_heads:
        forms, done, groups = [], set(), {}
        stems = [h[:-3] for h in enc_heads]
        sem_heads = [h for h in sorted(head_forms) if h not in enc_heads and not _REFUSED_HEAD_RE.search(h)
                     and any(h == st or h.startswith(st + '-') for st in stems)]
        for h in enc_heads:
            for p, f in head_forms[h]:
                nm = str(f[1]) if isinstance(f[1], Str) else symbol(f[1])
                if nm and nm not in groups:
                    forms.append(nm)
                    groups[nm] = os.path.splitext(os.path.basename(p))[0]
        if sem_heads:
            for h in sem_heads:
                for p, f in head_forms[h]:
                    nm = str(f[1]) if isinstance(f[1], Str) else symbol(f[1])
                    if nm in groups:
                        done.add(nm)
        elif any(p.endswith(('sem.lisp', 'exec.lisp')) for p in files):
            done = set(forms)
        if len(set(groups.values())) <= 1:
            groups = {f: '' for f in forms}
        return {'forms': forms, 'done': done, 'groups': groups, 'auto': 'enc:' + ','.join(enc_heads),
                'kind': auto_kind(tree, name)}

    # Strategy B: self-defining DEF* instruction macros (and refused/todo companion macros)
    insn_heads = [h for h, lst in sorted(head_forms.items())
                  if h == 'definsn' or len(lst) >= 3 or (_REFUSED_HEAD_RE.search(h) and len(lst) >= 1)]
    if insn_heads:
        forms, done, groups = [], set(), {}
        for h in insn_heads:
            is_ref = bool(_REFUSED_HEAD_RE.search(h))
            for p, f in head_forms[h]:
                a1 = f[2] if h == 'definsn' and len(f) > 2 else f[1]
                if h == 'definsn' and isinstance(a1, list):
                    continue
                if isinstance(a1, Str):
                    nms = [str(a1)]
                elif isinstance(a1, list):
                    nms = [str(x) if isinstance(x, Str) else symbol(x) for x in a1[:1]]
                else:
                    nms = [symbol(a1)]
                body_ref = False
                if not is_ref:
                    for x in f[2:]:
                        if isinstance(x, list) and x and x[0] in (':unread', ':absent', ':undescribed'):
                            body_ref = True
                        elif x in (['raise', ':not-described'], ['raise', ':unimplemented']):
                            body_ref = True
                for nm in nms:
                    if not nm or nm.startswith('&'):
                        continue
                    if nm not in groups:
                        forms.append(nm)
                        groups[nm] = os.path.splitext(os.path.basename(p))[0]
                    if not is_ref and not body_ref:
                        done.add(nm)
        if forms:
            if len(set(groups.values())) <= 1:
                groups = {f: '' for f in forms}
            return {'forms': forms, 'done': done, 'groups': groups, 'auto': 'def:' + ','.join(insn_heads),
                    'kind': auto_kind(tree, name)}

    # Strategy B2: declarative layered picture ISAs (DEFLAYERS: layers & sprites declared in one form)
    if 'deflayers' in head_forms:
        forms, done, groups = [], set(), {}
        for p, f in head_forms['deflayers']:
            pic = symbol(f[1]) if len(f) > 1 else 'picture'
            added = False
            for item in f[2:]:
                if isinstance(item, list) and len(item) >= 2 and item[0] in (':layer', ':sprites'):
                    part = symbol(item[1]) or str(item[1])
                    tag = '%s:%s' % (pic, part)
                    if tag not in groups:
                        forms.append(tag)
                        groups[tag] = item[0].lstrip(':')
                        done.add(tag)
                        added = True
            if not added and pic and pic not in groups:
                forms.append(pic)
                groups[pic] = ''
                done.add(pic)
        if forms:
            if len(set(groups.values())) <= 1:
                groups = {f: '' for f in forms}
            return {'forms': forms, 'done': done, 'groups': groups, 'auto': 'deflayers', 'kind': 'gpu'}

    # Strategy C: direct opcode dispatch in exec.lisp / sem.lisp / alu.lisp (defun & defmacro case/ecase/cond)
    forms, done, groups = [], set(), {}
    target_files = [p for p in files if os.path.basename(p) in ('exec.lisp', 'sem.lisp', 'alu.lisp')]
    for p in target_files:
        stem = os.path.splitext(os.path.basename(p))[0]
        for f in tree.forms(p):
            if not isinstance(f, list) or len(f) < 4 or symbol(f[0]) not in ('defun', 'defmacro'):
                continue
            fn = symbol(f[1]) or ''
            is_macro = symbol(f[0]) == 'defmacro'
            for sub in sexp.walk(f[3:]):
                if not sub or type(sub[0]) is not str:
                    continue
                hd = symbol(sub[0])
                if hd in ('case', 'ecase') and len(sub) >= 3:
                    # For defmacro, only inspect op/insn/cmd dispatchers (avoid model-case/eof switches)
                    if is_macro and not any(w in fn for w in ('op', 'insn', 'cmd', 'exec', 'decode')):
                        continue
                    if is_macro and isinstance(sub[1], list) and any('eof' in str(x) or 'model' in str(x) for x in sub[1]):
                        continue
                    for cl in sub[2:]:
                        if not isinstance(cl, list) or len(cl) < 2:
                            continue
                        k = cl[0]
                        if k in ('t', 'otherwise'):
                            continue
                        keys = k if isinstance(k, list) else [k]
                        is_ref = len(cl) == 2 and isinstance(cl[1], list) and cl[1][:1] == ['raise']
                        for kk in keys:
                            if _NUM_TOK_RE.match(kk) if type(kk) is str else False:
                                tag = '%s:%s' % (fn, kk)
                            elif type(kk) is str and kk.startswith(':'):
                                tag = '%s:%s' % (fn, kk)
                            else:
                                continue
                            if tag not in groups:
                                forms.append(tag)
                                groups[tag] = stem
                                if not is_ref:
                                    done.add(tag)
                elif not is_macro and hd == 'cond' and any(w in fn for w in ('step', 'exec', 'decode', 'insn', 'op', 'page', 'group')):
                    for cl in sub[1:]:
                        if not isinstance(cl, list) or len(cl) < 2 or cl[0] == 't':
                            continue
                        tstr = str(cl[0])
                        if any(opw in tstr for opw in ('#x', '#o', 'logand', 'ash', "'=")):
                            tag = '%s:c%d' % (fn, len(forms))
                            if tag not in groups:
                                forms.append(tag)
                                groups[tag] = stem
                                is_ref = len(cl) == 2 and isinstance(cl[1], list) and cl[1][:1] == ['raise']
                                if not is_ref:
                                    done.add(tag)
    if not forms:
        for p in [x for x in files if os.path.basename(x) == 'sem.lisp']:
            for f in tree.forms(p):
                if isinstance(f, list) and len(f) >= 4 and symbol(f[0]) == 'defun':
                    fn = symbol(f[1])
                    if fn and fn.startswith(name + '-'):
                        forms.append(fn)
                        groups[fn] = ''
                        done.add(fn)
    if len(set(groups.values())) <= 1:
        groups = {f: '' for f in forms}
    return {'forms': forms, 'done': done, 'groups': groups,
            'auto': 'dispatch' if forms else '', 'missing': not forms, 'kind': auto_kind(tree, name)}


def measure_isas(tree, rules):
    out = {}
    for name in sorted(tree.sources.isas):
        rule = rules.get(name)
        isa_dir = tree.sources.isas.get(name, 'isa/' + name)
        # A family can absorb formerly independent instruction sets as models (e.g. nvmme -> mme, mme2;
        # nvsass -> sm53, sm86, sm89) or subdirectories (e.g. arm -> a32/, a64/). Keep each sub-ISA's
        # operation namespace (e.g. both have an ADD).
        models = sorted({m for m, _ in tree.sources.models[name] if m in rules})
        subdirs = sorted(d for d in tree.dirs('src/' + isa_dir) if d in rules)
        if not rule and len(subdirs) > 1:
            forms, done, groups, apart = [], set(), {}, []
            for sub_name in subdirs:
                sub = measure_isa(tree, sub_name, rules[sub_name], base='src/%s/%s' % (isa_dir, sub_name))
                apart += sub['apart']
                for op in sub['forms']:
                    key = sub_name + '/' + op
                    forms.append(key)
                    groups[key] = sub_name
                    if op in sub['done']:
                        done.add(key)
            out[name] = dict(forms=forms, done=done, groups=groups, apart=apart, kind=auto_kind(tree, name),
                             auto='sub-isas ' + ', '.join(subdirs))
            continue
        if not rule and len(models) > 1:
            forms, done, groups, apart = [], set(), {}, []
            for model in models:
                sub = measure_isa(tree, name, rules[model])
                apart += sub['apart']
                for op in sub['forms']:
                    key = model + '/' + op
                    forms.append(key)
                    groups[key] = model
                    if op in sub['done']:
                        done.add(key)
            out[name] = dict(forms=forms, done=done, groups=groups, apart=apart, kind=auto_kind(tree, name),
                             auto='models ' + ', '.join(models))
            continue
        if rule is None:
            out[name] = auto_measure_isa(tree, name)
            continue
        out[name] = measure_isa(tree, name, rule)
    return out
