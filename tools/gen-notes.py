#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the dev notes (dd/, Markdown) into pages of the site, and lists them on its main page.

    tools/gen-notes.py [DD] [SITE]      dd/ and _site beside tools/ when not named

Each DD/NAME.md is a note, the page SITE/manual/dd/NAME.html. SITE/manual/dd/index.html lists them, and the main
page (SITE/index.html, copied there first) has them on one line where its <!--dev-notes--> is:

    Dev notes: 0 1 2 3 4

each its page's link, sorted by name: names that are numbers by their value (2 before 10), then the others by
their text. With no notes there is no line.

A note is written in the Markdown of ScarletNX's documentation (tools/gen-docs.py reads it, and this uses its
reader): its # heading is its title, its ## headings its sections, each with GitHub's id, and a note of two
sections or more starts with a list of them. A note too long for a page (16 KB) is cut at its sections, as a
document is: NAME.html keeps what comes before the first and the list, NAME/SECTION.html each. A link to another
note (1.md, 1.md#a-section) goes to its page; other links are as written. The pages link the manuals' stylesheet
(manual.css) and have no script.

A note this can't read is a page that says so, and the others are made: the exit status is then 3.
"""
import html
import importlib.util
import os
import re
import sys

sys.dont_write_bytecode = True  # no __pycache__ in tools/
_spec = importlib.util.spec_from_file_location('gen_docs', os.path.join(os.path.dirname(__file__), 'gen-docs.py'))
docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(docs)

REPO = 'https://github.com/scarletnx/scarletnx.github.io'
TITLE = 'Dev notes'
MARK = '<!--dev-notes-->'
FAILED = []


def failed(what, e):
    reason = f'{type(e).__name__}: {e}'
    print(f'gen-notes: {what}: {reason}', file=sys.stderr)
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::warning title=gen-notes::{what}: {reason}', file=sys.stderr)
    FAILED.append(what)
    return reason


def order(name):
    """0, 1, 2, ..., 10, then the names that are no number"""
    return (0, int(name), '') if name.isdigit() else (1, 0, name)


class Note(docs.Doc):
    def __init__(self, name, text):
        super().__init__(name + '.md', text)
        self.name = self.page = name
        self.titled = any(k == 'h' and d[0] == 1 for k, d in self.blocks)
        if not self.titled:
            self.title = f'{TITLE}: {name}'


def stand_in(name, reason):
    return Note(name, f'# {TITLE}: {name}\n\nThis note could not be made from dd/{name}.md: `{reason}`. The other '
                      'notes were made.\n')


def contents(note, bs):
    """bs with a list of its ## sections after its title, when it has two or more"""
    heads = [(d, i) for d, i in zip(note.heading_list(), note.ids) if d[0] == 2]
    if len(heads) < 2:
        return bs
    at = 1 if bs and bs[0][0] == 'h' and bs[0][1][0] == 1 else 0
    while at < len(bs) and bs[at][0] != 'h':                # after the paragraphs that open the note
        at += 1
    toc = ('anchors', [(f'#{i}', re.sub(r'<[^>]+>', '', docs.inline(d[1], lambda u: u))) for d, i in heads])
    return bs[:at] + [toc] + bs[at:]


def page_html(note, name, title, body, nav, up):
    css = '../' * name.count('/') + '../manual.css'
    crumbs = [f'<a href="{up}../../">ScarletNX</a>', f'<a href="{up or "./"}">{TITLE}</a>']
    if name != note.page:
        crumbs.append(f'<a href="{docs.relative(name, note.page)}">{html.escape(note.title, quote=False)}</a>')
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<meta name="color-scheme" content="light dark">\n'
            f'<title>{html.escape(title, quote=False)} - ScarletNX</title>\n<link rel="stylesheet" href="{css}">\n'
            '</head>\n<body>\n'
            f'<p class="nav">{" / ".join(crumbs)}' + (' &middot; ' + ' &middot; '.join(nav) if nav else '') + '</p>\n'
            + body + '\n<hr>\n'
            + (f'<p class="nav">{" &middot; ".join(nav)}</p>\n' if nav else '')
            + (f'<p class="foot">Made from <a href="{REPO}/blob/main/dd/{note.rel}">dd/{note.rel}</a>. '
               'GPL-3.0-or-later.</p>\n' if note.rel else '')
            + '</body>\n</html>\n')


def main(argv):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dd = argv[0] if argv else os.path.join(root, 'dd')
    site = argv[1] if len(argv) > 1 else os.path.join(root, '_site')
    out = os.path.join(site, 'manual', 'dd')
    names = sorted((f[:-3] for f in (os.listdir(dd) if os.path.isdir(dd) else [])
                    if f.endswith('.md') and os.path.isfile(os.path.join(dd, f))), key=order)
    notes = {}
    for n in names:
        try:
            notes[n] = Note(n, open(os.path.join(dd, n + '.md'), encoding='utf-8').read())
        except Exception as e:
            notes[n] = stand_in(n, failed(f'dd/{n}.md', e))

    pages, where = [], {}
    for n, note in list(notes.items()):
        try:
            split = docs.pages_of(note)
        except Exception as e:
            note = notes[n] = stand_in(n, failed(f'dd/{n}.md', e))
            split = docs.pages_of(note)
        for name, title, bs, ids in split:
            pages.append((note, name, title, bs, ids))
            for i in ids:
                where.setdefault((n, i), name)

    def linker(note, page):
        def link(url):
            if re.match(r'^[a-z][a-z0-9+.-]*:', url) or url.startswith('/'):
                return url
            path, _, frag = url.partition('#')
            target = note.name if not path else path[:-3] if path.endswith('.md') and '/' not in path else None
            if target not in notes:
                return url
            dst = where.get((target, frag), target) if frag else target
            return docs.relative(page, dst) + (f'#{frag}' if frag and (target, frag) in where else '')
        return link

    for note, name, title, bs, ids in pages:
        link = linker(note, name)
        up = '../' * name.count('/')
        body = []
        try:
            if name == note.page and len([p for p in pages if p[0] is note]) == 1:
                bs = contents(note, bs)
            for k, d in bs:
                if k in ('toc', 'anchors'):
                    body.append('<ul>\n' + '\n'.join(
                        f'<li><a href="{p if k == "anchors" else docs.relative(name, p)}">{html.escape(t, quote=False)}</a></li>'
                        for p, t in d) + '\n</ul>')
                else:
                    body.append(docs.render([(k, d)], link, ids))
        except Exception as e:
            body = [f'<p>This page could not be made from dd/{note.rel}: <code>{html.escape(failed(name, e))}</code>.</p>']
        if not (bs and bs[0][0] == 'h'):
            body.insert(0, f'<h1>{html.escape(title, quote=False)}</h1>')
        siblings = [p for n2, p, *_ in pages if n2 is note]
        k = siblings.index(name)
        nav = []
        if k:
            nav.append(f'<a rel="prev" href="{docs.relative(name, siblings[k - 1])}">&larr; previous</a>')
        if k + 1 < len(siblings):
            nav.append(f'<a rel="next" href="{docs.relative(name, siblings[k + 1])}">next &rarr;</a>')
        path = os.path.join(out, name + '.html')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'w', encoding='utf-8').write(page_html(note, name, title, '\n'.join(body), nav, up))

    os.makedirs(out, exist_ok=True)
    items = '\n'.join(f'<li><a href="{n}.html">{html.escape(n, quote=False)}</a>'
                      + (f': {html.escape(notes[n].title, quote=False)}' if notes[n].titled else '') + '</li>'
                      for n in names)
    index = Note('index', '')
    index.rel = ''
    open(os.path.join(out, 'index.html'), 'w', encoding='utf-8').write(page_html(
        index, 'index', TITLE, f'<h1>{TITLE}</h1>\n<p>Writeups of the work on ScarletNX, as it goes.</p>\n'
        + (f'<ul>\n{items}\n</ul>' if names else '<p>No notes yet.</p>'), [], '')
        .replace(f' / <a href="./">{TITLE}</a>', f' / {TITLE}'))

    main_page = os.path.join(site, 'index.html')
    if os.path.exists(main_page):
        text = open(main_page, encoding='utf-8').read()
        m = re.search(r'^([ \t]*)' + re.escape(MARK) + r'[ \t]*\n?', text, flags=re.M)
        if m:
            ind = m.group(1)
            line = (f'{ind}<p>\n{ind}  <a href="manual/dd/">{TITLE}</a>:\n'
                    + ''.join(f'{ind}  <a href="manual/dd/{n}.html">{html.escape(n, quote=False)}</a>\n' for n in names)
                    + f'{ind}</p>\n') if names else ''
            open(main_page, 'w', encoding='utf-8').write(text[:m.start()] + line + text[m.end():])
    print(f'{len(names)} note(s), {len(pages)} page(s): {out}')
    if FAILED:
        print(f'gen-notes: made in part: {len(FAILED)} note(s) or page(s) failed (above)', file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
