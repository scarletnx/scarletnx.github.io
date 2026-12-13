# SPDX-License-Identifier: GPL-3.0-or-later
"""A small reader of the descriptions' Common Lisp, enough to find definitions in them.

It reads a file into nested Python lists. A symbol is a str in lower case (the reader's default case
folding), a string is a Str, a number or a character stays a str token. The quote characters give a
two-element list: 'x is ['quote', x], `x ['quasi', x], ,x ['unquote', x], ,@x ['splice', x], #'x
['function', x]. A feature expression (#+ctil x, #-ctil x) gives x: the map counts both branches. The
reader never evaluates anything, so a macro that makes names at expansion time is not seen: the rule
table (rules.py) says where that matters."""

import re


class Str(str):
    """a string literal of the Lisp, distinct from a symbol"""


# Fast single-pass tokenizer (no whitespace tokens emitted). Order matters: line comments, strings,
# char literals, multi-char reader macros, bar-escaped symbols, then general atoms.
_FAST_TOK = re.compile(
    r';[^\n]*'
    r'|#\('
    r'|\('
    r'|\)'
    r'|"(?:[^"\\]|\\.)*"'
    r'|#\\(?:[A-Za-z][A-Za-z0-9_-]+|.)'
    r'|,@|#\'|[`\',]'
    r'|#[+-]'
    r'|#\.'
    r'|\|[^|]*\|'
    r'|[^\s()";\'`,|]+(?:\|[^|]*\|[^\s()";\'`,|]*)*',
    re.S,
)

_BLOCK_TOK = re.compile(r'''
    (?P<ws>\s+)
  | (?P<line>;[^\n]*)
  | (?P<block>\#\|)
  | (?P<open>\#?\()
  | (?P<close>\))
  | (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<char>\#\\(?:[A-Za-z][A-Za-z0-9_-]+|.))
  | (?P<quote>'|`|,@|,|\#')
  | (?P<feat>\#[+-])
  | (?P<dot>\#\.)
  | (?P<bar>\|[^|]*\|)
  | (?P<atom>[^\s()";'`,|]+(?:\|[^|]*\|[^\s()";'`,|]*)*)
''', re.X | re.S)

_UNESCAPE = re.compile(r'\\(.)')
_QUOTES = {"'": 'quote', '`': 'quasi', ',': 'unquote', ',@': 'splice', "#'": 'function'}


def _skip_block(text, pos):
    """the position after the #| ... |# that starts before POS (nested)"""
    depth = 1
    while depth:
        i = text.find('|#', pos)
        j = text.find('#|', pos)
        if i < 0:
            return len(text)
        if 0 <= j < i:
            depth += 1
            pos = j + 2
        else:
            depth -= 1
            pos = i + 2
    return pos


def _read_with_blocks(text):
    """fallback reader when TEXT contains #| ... |# block comments"""
    stack = [[]]
    pending = [[]]
    pos, n = 0, len(text)

    def push(x):
        pend = pending[-1]
        while pend:
            p = pend.pop()
            if p == 'feature-test':
                pend.append('feature-body')
                return
            if p == 'feature-body':
                continue
            x = [_QUOTES[p], x] if p in _QUOTES else x
        stack[-1].append(x)

    while pos < n:
        m = _BLOCK_TOK.match(text, pos)
        if not m:
            pos += 1
            continue
        pos = m.end()
        kind = m.lastgroup
        if kind in ('ws', 'line'):
            continue
        if kind == 'block':
            pos = _skip_block(text, pos)
        elif kind == 'open':
            stack.append([])
            pending.append([])
        elif kind == 'close':
            if len(stack) > 1:
                x = stack.pop()
                pending.pop()
                push(x)
        elif kind == 'str':
            raw = m.group()[1:-1]
            push(Str(_UNESCAPE.sub(r'\1', raw) if '\\' in raw else raw))
        elif kind == 'quote':
            pending[-1].append(m.group())
        elif kind == 'feat':
            pending[-1].append('feature-test')
        elif kind == 'dot':
            continue
        elif kind == 'bar':
            push(m.group()[1:-1])
        else:
            push(m.group().lower() if kind == 'atom' else m.group())
    while len(stack) > 1:
        x = stack.pop()
        pending.pop()
        push(x)
    return stack[0]


def read(text):
    """every top-level form of TEXT, as a list; a form the text leaves open is closed at the end"""
    if '#|' in text:
        return _read_with_blocks(text)
    stack = [[]]
    pending = [[]]
    cur = stack[0]
    cur_p = pending[0]
    quotes = _QUOTES
    unescape = _UNESCAPE.sub
    str_cls = Str

    for tok in _FAST_TOK.findall(text):
        c = tok[0]
        if c == ';':
            continue
        if c == '(' or tok == '#(':
            cur = []
            cur_p = []
            stack.append(cur)
            pending.append(cur_p)
            continue
        if c == ')':
            if len(stack) > 1:
                x = stack.pop()
                pending.pop()
                cur = stack[-1]
                cur_p = pending[-1]
                if not cur_p:
                    cur.append(x)
                else:
                    skip = False
                    while cur_p:
                        p = cur_p.pop()
                        if p == 'feature-test':
                            cur_p.append('feature-body')
                            skip = True
                            break
                        if p == 'feature-body':
                            continue
                        x = [quotes[p], x] if p in quotes else x
                    if not skip:
                        cur.append(x)
            continue
        if c == '"':
            raw = tok[1:-1]
            x = str_cls(unescape(r'\1', raw) if '\\' in raw else raw)
        elif c in ("'", '`', ','):
            cur_p.append(tok)
            continue
        elif c == '#':
            if tok == "#'":
                cur_p.append(tok)
                continue
            if tok == '#+' or tok == '#-':
                cur_p.append('feature-test')
                continue
            if tok == '#.':
                continue
            if len(tok) >= 2 and tok[1] == '\\':
                x = tok
            else:
                x = tok.lower()
        elif c == '|':
            x = tok[1:-1]
        else:
            x = tok.lower()
        if not cur_p:
            cur.append(x)
        else:
            skip = False
            while cur_p:
                p = cur_p.pop()
                if p == 'feature-test':
                    cur_p.append('feature-body')
                    skip = True
                    break
                if p == 'feature-body':
                    continue
                x = [quotes[p], x] if p in quotes else x
            if not skip:
                cur.append(x)

    while len(stack) > 1:
        x = stack.pop()
        pending.pop()
        cur = stack[-1]
        cur_p = pending[-1]
        if not cur_p:
            cur.append(x)
        else:
            skip = False
            while cur_p:
                p = cur_p.pop()
                if p == 'feature-test':
                    cur_p.append('feature-body')
                    skip = True
                    break
                if p == 'feature-body':
                    continue
                x = [quotes[p], x] if p in quotes else x
            if not skip:
                cur.append(x)
    return stack[0]


def walk(forms):
    """each list in FORMS, at any depth, outermost first"""
    todo = list(reversed(forms))
    while todo:
        x = todo.pop()
        if type(x) is list:
            yield x
            todo.extend(reversed(x))


def symbol(x):
    """X as a plain symbol without its package prefix, or None when X is not a symbol"""
    if type(x) is str:
        return x.rsplit(':', 1)[-1] if ':' in x[1:] else x
    return None
