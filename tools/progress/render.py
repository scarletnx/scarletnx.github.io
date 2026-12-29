# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map as SVG and the badges (about.html). The idea and the look (a
treemap of tiles split into cells, green done, grey to do, a heading per panel) are [ANYPS5]'s; the
layout is a squarified treemap [SQUARIFY]. The SVG's colours follow prefers-color-scheme."""

import html
import math

from treemap import squarify

WIDTH = 1000
STYLE = '''<style>
.bg{fill:#ffffff}.tx{fill:#1f2328;stroke:#ffffff}.on{fill:#2da44e}.rd{fill:#0969da}.st{fill:#bf8700}.off{fill:#c9d1d9}.ext{fill:#8250df}.nosource{fill:#bf3989}.gl{stroke:#ffffff}
.lb{fill:#1f2328;stroke:#ffffff}.nt{fill:#59636e;stroke:none}
@media (prefers-color-scheme:dark){.bg{fill:#0d1117}.tx{fill:#f0f6fc;stroke:#0d1117}.on{fill:#2ea043}.rd{fill:#4493f8}.st{fill:#d29922}
.off{fill:#656c76}.ext{fill:#a371f7}.nosource{fill:#db61a2}.gl{stroke:#0d1117}.lb{fill:#ffffff;stroke:#0d1117}.nt{fill:#9198a1}}
text{font-family:sans-serif;paint-order:stroke;stroke-linejoin:round}
</style>'''


def pct(done, total):
    return 100.0 * done / total if total else 0.0


def heading(title, done, total):
    """the heading of a panel: 'Title: P% (done/total)'"""
    return '%s: %.2f%% (%d/%d)' % (title, pct(done, total), done, total)


def counted(tiles):
    """what a heading counts as done: a tile's 'counts' where it says one (a host that works but is not the best
    tier is blue, and counted), else its done cells"""
    return sum(t.get('counts', t['done']) for t in tiles)


def esc(s):
    return html.escape(str(s), quote=True)


def _fit(label, width, size):
    """LABEL cut to fit WIDTH pixels at font SIZE (a sans-serif's mean advance, 0.58 em)"""
    n = int(width / (size * 0.58))
    if n <= 0:
        return ''
    return label if len(label) <= n else (label[:max(n - 1, 1)] + '…' if n > 2 else label[:n])


class Svg:
    def __init__(self):
        self.out = []
        self.defs = []
        self.ids = 0

    def text(self, x, y, s, size=16, cls='tx', weight=None):
        w = ' font-weight="%s"' % weight if weight else ''
        self.out.append('<text x="%.1f" y="%.1f" font-size="%d" class="%s" stroke-width="3"%s>%s</text>'
                        % (x, y, size, cls, w, esc(s)))

    def legend(self, x, y, items):
        """draw a crisp inline colour-swatch legend [(css_class, label), ...] at X, Y"""
        cx = x
        for cls, label in items:
            self.out.append('<rect x="%.1f" y="%.1f" width="10" height="10" rx="1" class="%s"/>'
                            % (cx, y - 9, cls))
            self.out.append('<text x="%.1f" y="%.1f" font-size="11" class="nt">%s</text>'
                            % (cx + 14, y, esc(label)))
            cx += 14 + len(label) * 6.3 + 16

    def tile(self, x, y, w, h, t):
        """one tile: its cells, done first, optional ready/stub next, then others; a grid over them; label; title"""
        n, d = t['total'], t['done']
        rd = t.get('ready', 0)
        st = t.get('stub', 0)
        self.out.append('<g><title>%s</title>' % esc(t['title']))
        x, y, w, h = x + 1, y + 1, max(w - 2, 0), max(h - 2, 0)
        if n > 0 and w > 0 and h > 0:
            cols = max(1, min(n, int(round(math.sqrt(n * w / h)))))
            rows = int(math.ceil(n / float(cols)))
            cols = int(math.ceil(n / float(rows)))
            cw, ch = w / cols, h / rows

            def shape(k, cls, extra=''):
                full, part = divmod(k, cols)
                if full:
                    self.out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" class="%s"%s/>'
                                    % (x, y, w, full * ch, cls, extra))
                if part:
                    self.out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" class="%s"%s/>'
                                    % (x, y + full * ch, part * cw, ch, cls, extra))

            shape(n, t.get('off', 'off'))
            if st > 0:
                shape(min(n, d + rd + st), 'st')
            if rd > 0:
                shape(min(n, d + rd), 'rd')
            shape(d, 'on')
            if cw >= 2.5 and ch >= 2.5:
                self.ids += 1
                pid = 'c%d' % self.ids
                self.defs.append('<pattern id="%s" patternUnits="userSpaceOnUse" x="%.2f" y="%.2f" width="%.3f" '
                                 'height="%.3f"><rect width="%.3f" height="%.3f" fill="none" class="gl" '
                                 'stroke-width="%.2f"/></pattern>'
                                 % (pid, x, y, cw, ch, cw, ch, 0.5 if min(cw, ch) < 6 else 0.8))
                shape(n, '', ' fill="url(#%s)" stroke="none"' % pid)
        if w >= 18 and h >= 11:
            size = 11 if h >= 15 else 9
            s = _fit(t['label'], w - 4, size)
            if s:
                self.out.append('<text x="%.1f" y="%.1f" font-size="%d" class="lb" stroke-width="2.5">%s</text>'
                                % (x + 2, y + size, size, esc(s)))
        self.out.append('</g>')

    def done(self, height, width=WIDTH):
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">\n%s\n'
                '<defs>%s</defs>\n<rect width="%d" height="%d" class="bg"/>\n%s\n</svg>\n'
                % (width, height, width, height, STYLE, '\n'.join(self.defs), width, height, '\n'.join(self.out)))


def _treemap_height(tiles, width):
    """a section's height: about 3.5 px a side for a cell, between 140 and 760"""
    cells = sum(t['total'] for t in tiles)
    return max(140, min(760, int(cells * 12.0 / width)))


def section_box(svg, sec, x, y, w):
    """draw a section (its heading and its tiles) at X, Y, W wide; its height"""
    tiles = [t for t in sec['tiles'] if t['total'] > 0]
    d = counted(tiles)
    n = sum(t['total'] for t in tiles)
    svg.text(x + 4, y + 17, heading(sec['title'], d, n), 15)
    if sec.get('note'):
        svg.text(x + 4, y + 33, sec['note'], 11, 'nt')
    top = y + (40 if sec.get('note') else 24)
    if sec.get('layout') == 'grid':
        tw, th = sec.get('tile', (124, 34))
        cols = max(1, int(w // tw))
        tw = w / cols
        for i, t in enumerate(tiles):
            r, c = divmod(i, cols)
            svg.tile(x + c * tw, top + r * th, tw, th, t)
        h = int(math.ceil(len(tiles) / float(cols))) * th
    else:
        tiles = sorted(tiles, key=lambda t: -t['total'])
        h = sec.get('height') or _treemap_height(tiles, w)
        for t, (tx, ty, tw, th) in zip(tiles, squarify([t['total'] for t in tiles], x, top, w, h)):
            svg.tile(tx, ty, tw, th, t)
    return top + h - y + 10


def svg(panels, width=WIDTH):
    """the whole map: each panel a heading and its sections; a section with half=True shares its row
    with the next one that has it"""
    s = Svg()
    return s.done(draw_panels(s, panels, width), width=width)


def draw_panels(s, panels, width, y=0):
    """draw PANELS into S from Y down, WIDTH wide; the y below them"""
    for p in panels:
        d = sum(counted(sec['tiles']) for sec in p['sections'])
        n = sum(t['total'] for sec in p['sections'] for t in sec['tiles'])
        s.text(4, y + 24, heading(p['title'], d, n), 19, weight='bold')
        y += 32
        if p.get('legend'):
            s.legend(4, y + 10, p['legend'])
            y += 18
        secs = list(p['sections'])
        while secs:
            a = secs.pop(0)
            if a.get('half') and secs and secs[0].get('half'):
                b = secs.pop(0)
                half = (width - 6) / 2.0
                # one height for both, so their bottoms line up
                ha = a.get('height') or _treemap_height([t for t in a['tiles'] if t['total']], half)
                hb = b.get('height') or _treemap_height([t for t in b['tiles'] if t['total']], half)
                a = dict(a, height=max(ha, hb))
                b = dict(b, height=max(ha, hb))
                y += max(section_box(s, a, 0, y, half), section_box(s, b, half + 6, y, half))
            else:
                y += section_box(s, a, 0, y, width)
        y += 8
    return y


# ---- the detail map: the overview, then every system's and every ISA's groups as tiles of fixed-size
# cells (one cell a function or a form), packed in rows, so each cell and each label reads at 100%

DETAIL_WIDTH = 1600
CELL = 6          # a cell's pitch: 5 px of colour and a 1 px grid line
LABEL = 2         # a tile's label row, in cells


def _tile_text(t):
    return '%s %d/%d' % (t['label'], t['done'], t['total'])


def _tile_shape(t, width):
    """a detail tile's (columns, rows) of cells: about 1.5 wide for 1 high, never narrower than its label"""
    n = t['total']
    label = int(math.ceil((len(_tile_text(t)) * 5.8 + 4) / CELL))
    cols = max(int(math.ceil(math.sqrt(n * 1.5))), label, 4)
    cols = min(cols, width // CELL, max(n, label))
    return cols, int(math.ceil(n / float(cols)))


def _skyline(sizes, cols_w):
    """bottom-left packing of (columns, rows) boxes, one cell of space around each, in a strip COLS_W
    wide: each box at the lowest place it fits, the leftmost of those; [(x, y)] and the height"""
    sky = [0] * cols_w
    out = []
    for c, r in sizes:
        c = min(c, cols_w)
        c1 = min(c + 1, cols_w)
        best = None
        x = 0
        while x + c <= cols_w:
            top = max(sky[x:x + c1])
            if best is None or top < best[1]:
                best = (x, top)
            # the next place where the skyline changes
            nx = x + 1
            while nx + c <= cols_w and sky[nx] == sky[nx - 1]:
                nx += 1
            x = nx
        x, top = best
        out.append((x, top))
        for i in range(x, min(x + c1, cols_w)):
            sky[i] = top + r + 1
    return out, max(sky) if sky else 0


def _short_labels(tiles):
    """the tiles' labels without the leading 'a::b::' they all share (nn::, snx::ctr::)"""
    labels = [t['label'] for t in tiles]
    if len(labels) < 2:
        return tiles
    pre = labels[0]
    for l in labels[1:]:
        while not l.startswith(pre):
            pre = pre[:-1]
    cut = pre.rfind('::')
    if cut <= 0:
        return tiles
    return [dict(t, label=t['label'][cut + 2:]) for t in tiles]


def _layout_section(sec, width):
    """one detail section as a block: (columns, rows, its tiles' places in cells, its tiles, its heading,
    its note); the heading takes 4 rows of cells and the note 3"""
    tiles = _short_labels([t for t in sec['tiles'] if t['total'] > 0])
    d = sum(t['done'] for t in tiles)
    n = sum(t['total'] for t in tiles)
    head = heading(sec['title'], d, n)
    note = sec.get('note', '')
    top = 4 + (3 if note else 0)
    shapes = [(t, _tile_shape(t, width)) for t in tiles]
    shapes.sort(key=lambda p: (-p[1][1], -p[1][0], p[0]['label']))
    places, h = _skyline([(c, r + LABEL) for _, (c, r) in shapes], width // CELL)
    used = max([x + c for (x, _), (_, (c, _)) in zip(places, shapes)] + [0])
    text = max(len(head) * 8.2, len(note) * 6.2)
    cols = min(width // CELL, max(used, int(math.ceil(text / CELL))))
    items = [(t, c, r, x, top + y) for (t, (c, r)), (x, y) in zip(shapes, places)]
    return cols, top + h, items, head, note


def detail_sections(s, secs, y, width):
    """the sections SECS as blocks packed side by side from Y down; the y below them"""
    y = int(math.ceil(y / float(CELL))) * CELL
    blocks = [_layout_section(sec, width) for sec in secs]
    order = sorted(range(len(blocks)), key=lambda i: (-blocks[i][1], -blocks[i][0]))
    places, h = _skyline([(blocks[i][0] + 2, blocks[i][1] + 1) for i in order], width // CELL)
    for i, (bx, by) in zip(order, places):
        cols, rows, items, head, note = blocks[i]
        x0, y0 = bx * CELL, y + by * CELL
        s.text(x0 + 2, y0 + 16, head, 14, weight='bold')
        if note:
            s.text(x0 + 2, y0 + 33, note, 11, 'nt')
        for t, c, r, x, ty in items:
            _detail_tile(s, t, x0 + x * CELL, y0 + ty * CELL, c, r)
    return y + h * CELL + 6


def _detail_tile(s, t, x, y, cols, rows):
    n, d = t['total'], t['done']
    s.out.append('<g><title>%s</title>' % esc(t['title']))
    s.out.append('<text x="%d" y="%d" font-size="10" class="lb" stroke-width="2">%s</text>'
                 % (x, y + 9, esc(_tile_text(t))))
    top = y + LABEL * CELL

    def shape(k, cls, extra=''):
        full, part = divmod(k, cols)
        if full:
            s.out.append('<rect x="%d" y="%d" width="%d" height="%d" class="%s"%s/>'
                         % (x, top, cols * CELL, full * CELL, cls, extra))
        if part:
            s.out.append('<rect x="%d" y="%d" width="%d" height="%d" class="%s"%s/>'
                         % (x, top + full * CELL, part * CELL, CELL, cls, extra))

    shape(n, t.get('off', 'off'))
    shape(d, 'on')
    shape(n, '', ' fill="url(#cg)" stroke="none"')
    s.out.append('</g>')


def detail_svg(overview, sections, width=DETAIL_WIDTH):
    """the detail map: the overview's panels, then each detail section (a heading per panel of them)"""
    s = Svg()
    # the grid: a 1 px line of the background at each cell's right and bottom; edges crisp, so the
    # PNG has the few colours of the cells and compresses (an anti-aliased grid made it ten times larger)
    s.defs.append('<style>rect{shape-rendering:crispEdges}</style>')
    s.defs.append('<pattern id="cg" patternUnits="userSpaceOnUse" width="%d" height="%d"><rect x="%d" width="1" '
                  'height="%d" class="bg"/><rect y="%d" width="%d" height="1" class="bg"/></pattern>'
                  % (CELL, CELL, CELL - 1, CELL, CELL - 1, CELL))
    y = draw_panels(s, overview, width)
    for p in sections:
        tiles = [t for sec in p['sections'] for t in sec['tiles']]
        s.text(4, y + 24, heading(p['title'], sum(t['done'] for t in tiles), sum(t['total'] for t in tiles)),
               19, weight='bold')
        if p.get('note'):
            s.text(4, y + 42, p['note'], 11, 'nt')
            y += 16
        y += 34
        y = detail_sections(s, p['sections'], y, width) + 8
    return s.done(y, width)


def badge(label, value, percent):
    """a badge in the usual flat style: LABEL on grey, VALUE on a colour by PERCENT"""
    colour = ('#44cc11' if percent >= 90 else '#97ca00' if percent >= 60 else '#dfb317' if percent >= 40
              else '#fe7d37' if percent >= 20 else '#e05d44')
    lw = int(len(label) * 6.6 + 12)
    vw = int(len(value) * 6.6 + 12)
    w = lw + vw
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="20" role="img" aria-label="%s: %s">'
            '<title>%s: %s</title><linearGradient id="s" x2="0" y2="100%%"><stop offset="0" stop-color="#bbb" '
            'stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient><clipPath id="r"><rect '
            'width="%d" height="20" rx="3" fill="#fff"/></clipPath><g clip-path="url(#r)"><rect width="%d" '
            'height="20" fill="#555"/><rect x="%d" width="%d" height="20" fill="%s"/><rect width="%d" height="20" '
            'fill="url(#s)"/></g><g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,'
            'sans-serif" font-size="11"><text x="%.1f" y="15" fill="#010101" fill-opacity=".3">%s</text><text '
            'x="%.1f" y="14">%s</text><text x="%.1f" y="15" fill="#010101" fill-opacity=".3">%s</text><text '
            'x="%.1f" y="14">%s</text></g></svg>\n'
            % (w, esc(label), esc(value), esc(label), esc(value), w, lw, lw, vw, colour, w,
               lw / 2.0, esc(label), lw / 2.0, esc(label), lw + vw / 2.0, esc(value), lw + vw / 2.0, esc(value)))
