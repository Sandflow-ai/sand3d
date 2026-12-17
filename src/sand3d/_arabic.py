"""Prepare ordinary Arabic labels for a FONT curve, which draws in visual order.

This is not a paragraph layout engine. In particular, leave lines with explicit
bidi controls alone rather than moving characters across embeddings or isolates.
The font must contain the Arabic presentation forms used by the label.
"""
from functools import cache
from itertools import groupby
import unicodedata as ud


@cache
def _forms():
    table = {}
    for cp in (*range(0xfb50, 0xfe00), *range(0xfe70, 0xfefd)):
        glyph = chr(cp)
        fields = ud.decomposition(glyph).split()
        if fields[:1] not in (["<isolated>"], ["<initial>"], ["<medial>"], ["<final>"]):
            continue
        base = ''.join(chr(int(n, 16)) for n in fields[1:])
        if len(base) == 1 or (len(base) == 2 and base.startswith('ل') and base[1] in 'آأإا'):
            table.setdefault(base, {})[fields[0]] = glyph
    # Tatweel joins on both sides but does not change shape.
    table['ـ'] = dict.fromkeys(('<initial>', '<medial>', '<final>'), 'ـ')
    return table


def _line(line):
    if not any('\u0600' <= c <= '\u08ff' and ud.bidirectional(c) == 'AL'
               and ud.name(c, '').startswith('ARABIC') for c in line):
        return line
    if any(ud.category(c) == 'Cf' for c in line):
        return line
    table = _forms()
    letters, marks = [], []
    for c in line:
        if letters and ud.bidirectional(c) == 'NSM':
            marks[-1] += c
        elif letters and letters[-1] == 'ل' and letters[-1] + c in table:
            letters[-1] += c
        else:
            letters.append(c)
            marks.append('')

    forms = [table.get(c, {}) for c in letters]
    joins = [False] + ['<initial>' in a and '<final>' in b for a, b in zip(forms, forms[1:])] + [False]
    glyphs = []
    for i, (c, form) in enumerate(zip(letters, forms)):
        key = (('<isolated>', '<initial>'), ('<final>', '<medial>'))[joins[i]][joins[i + 1]]
        glyphs.append(form.get(key, c) + marks[i])

    kinds = [ud.bidirectional(c[0]) for c in letters]
    base = next(k for k in kinds if k in ('L', 'R', 'AL'))
    base = 'L' if base == 'L' else 'R'
    strong = base
    for i, k in enumerate(kinds):
        if k in ('R', 'AL', 'L'):
            strong = k
        elif k == 'EN' and strong == 'AL':
            kinds[i] = 'AN'
    # Keep a decimal or thousands separator inside its number.
    for i in range(1, len(kinds) - 1):
        left, k, right = kinds[i - 1:i + 2]
        if left == right and ((k == 'CS' and left in ('AN', 'EN')) or (k == 'ES' and left == 'EN')):
            kinds[i] = left
    strong = base
    for i, k in enumerate(kinds):
        if k in ('R', 'AL', 'L'):
            strong = kinds[i] = 'L' if k == 'L' else 'R'
        elif k == 'EN' and strong == 'L':
            kinds[i] = 'L'

    # Neutrals between matching directions inherit that direction; otherwise
    # they take the line direction. Numbers act as R for this decision only.
    sides = ['L' if k == 'L' else 'R' if k in ('R', 'EN', 'AN') else None for k in kinds]
    for neutral, group in groupby(range(len(sides)), key=lambda i: sides[i] is None):
        if neutral:
            span = list(group)
            left = sides[span[0] - 1] if span[0] else base
            right = sides[span[-1] + 1] if span[-1] + 1 < len(sides) else base
            for i in span:
                kinds[i] = left if left is not None and left == right else base

    levels = [1 if k == 'R' else 2 if base == 'R' or k in ('EN', 'AN') else 0 for k in kinds]
    mirrors = str.maketrans('()[]{}<>', ')(][}{><')
    order = list(range(len(glyphs)))
    for level in (2, 1):
        order = [i for reverse, group in groupby(order, key=lambda i: levels[i] >= level)
                 for i in (reversed(list(group)) if reverse else group)]
    return ''.join(glyphs[i].translate(mirrors) if levels[i] == 1 else glyphs[i] for i in order)


def visual_text(s):
    if not isinstance(s, str) or s.isascii():
        return s
    # Split only at Blender line boundaries and preserve the delimiters.
    import re
    return ''.join(_line(part) for part in re.split(r'([\r\n]+)', s))
