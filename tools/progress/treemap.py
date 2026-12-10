# SPDX-License-Identifier: GPL-3.0-or-later
"""Squarified treemaps: Bruls, Huizing and van Wijk, "Squarified Treemaps" (2000) [SQUARIFY].

Rectangles are laid out in rows along the shorter side of the space left; an item joins the current
row while that does not make the row's worst aspect ratio larger, else the row is closed. Items are
taken largest first."""


def _worst(row, side):
    """the largest aspect ratio in a row of areas ROW laid along a side of length SIDE"""
    s = sum(row)
    if s <= 0 or side <= 0:
        return float('inf')
    return max(max(side * side * r / (s * s), (s * s) / (side * side * r)) for r in row if r > 0)


def squarify(sizes, x, y, w, h):
    """rectangles (x, y, w, h) for SIZES (positive numbers), in the order given, filling the
    rectangle (X, Y, W, H) with areas in proportion to the sizes; SIZES should be sorted largest first"""
    total = float(sum(sizes))
    if total <= 0 or w <= 0 or h <= 0:
        return [(x, y, 0.0, 0.0) for _ in sizes]
    scale = w * h / total
    areas = [s * scale for s in sizes]
    out = []
    i = 0
    while i < len(areas):
        side = min(w, h)
        row = [areas[i]]
        j = i + 1
        while j < len(areas) and _worst(row + [areas[j]], side) <= _worst(row, side):
            row.append(areas[j])
            j += 1
        s = sum(row)
        if w >= h:
            # a column on the left, of width s / h
            cw = s / h if h else 0
            yy = y
            for a in row:
                rh = a / cw if cw else 0
                out.append((x, yy, cw, rh))
                yy += rh
            x, w = x + cw, w - cw
        else:
            # a row on the top, of height s / w
            rh = s / w if w else 0
            xx = x
            for a in row:
                rw = a / rh if rh else 0
                out.append((xx, y, rw, rh))
                xx += rw
            y, h = y + rh, h - rh
        i = j
    return out
