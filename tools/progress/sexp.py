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


_TOKEN = re.compile(r'''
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


def read(text):
    """every top-level form of TEXT, as a list; a form the text leaves open is closed at the end"""
    stack = [[]]
    pending = [[]]   # per level: the prefixes (quote kinds, feature markers) waiting for their form
    pos, n = 0, len(text)

    def push(x):
        while pending[-1]:
            p = pending[-1].pop()
            if p == 'feature-test':
                pending[-1].append('feature-body')
                return
            if p == 'feature-body':
                continue
            x = [_QUOTES[p], x] if p in _QUOTES else x
        stack[-1].append(x)

    while pos < n:
        m = _TOKEN.match(text, pos)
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
            push(Str(re.sub(r'\\(.)', r'\1', m.group()[1:-1])))
        elif kind == 'quote':
            pending[-1].append(m.group())
        elif kind == 'feat':
            # #+test form: the test is read first and dropped, then the form is kept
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


def walk(forms):
    """each list in FORMS, at any depth, outermost first"""
    todo = list(reversed(forms))
    while todo:
        x = todo.pop()
        if isinstance(x, list):
            yield x
            todo.extend(reversed(x))


def symbol(x):
    """X as a plain symbol without its package prefix, or None when X is not a symbol"""
    if isinstance(x, str) and not isinstance(x, Str):
        return x.rsplit(':', 1)[-1] if ':' in x[1:] else x
    return None
