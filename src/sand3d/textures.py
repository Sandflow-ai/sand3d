"""Procedural textures: patterns that tile, put together, baked into a material's maps.

A `pattern` is a function of the surface, in program units: noise, fibres, creases, plates, bubbles,
waves. Patterns add, multiply and mix like numbers. A `texture` is what they do to a surface
over one tile: a height, a colour, a roughness. `material(texture=)` wears it; at the scale
`unwrap` gave the part, so a tile of 60 mm covers 60 mm of the part, in whatever part.

Everything is numpy, seeded and periodic: the same maps in every run, and no seam between tiles.
"""
from contextlib import contextmanager
from functools import lru_cache
import json
import math

import bpy
import numpy as np

from . import _core
from .implicit import _mix

#: The patterns, and the range of their values.
KINDS = ("perlin", "ridged", "turbulence", "cells", "creases", "strands", "bubbles", "waves", "plates",
         "scales", "bricks", "dots")


#: Half the width of a `steps` edge, in pattern values: hard, yet not a stair on the pixels.
STEP_EDGE = 0.01


class Pattern:
    """What `pattern` returns: a value at every point of a surface. `+ - * /` with numbers and
    other patterns; `abs`, `min`, `max`, `clip`, `levels`, `steps`, `warp`, `shift`, `scale`,
    `turn`, and drawn as ink with `hatch` and `halftone`. Called with x, y (z is not
    read), its value there, on the plane and not tiled: what `displace(noise=)` takes."""

    def __init__(self, spec):
        self.spec = spec

    def _with(self, op, other, swap=False):
        if isinstance(other, Pattern):
            other = other.spec
        elif isinstance(other, bool) or not isinstance(other, (int, float)) or not math.isfinite(other):
            return NotImplemented
        else:
            other = float(other)
        return Pattern([op, other, self.spec] if swap else [op, self.spec, other])

    def __add__(self, other):
        return self._with("+", other)

    def __radd__(self, other):
        return self._with("+", other, True)

    def __sub__(self, other):
        return self._with("-", other)

    def __rsub__(self, other):
        return self._with("-", other, True)

    def __mul__(self, other):
        return self._with("*", other)

    def __rmul__(self, other):
        return self._with("*", other, True)

    def __truediv__(self, other):
        return self._with("/", other)

    def __neg__(self):
        return self._with("*", -1)

    def __abs__(self):
        return Pattern(["abs", self.spec])

    def max(self, other):
        """The greater of the two, at each point."""
        return self._with("max", other)

    def min(self, other):
        """The lesser of the two, at each point."""
        return self._with("min", other)

    def clip(self, low=0, high=1):
        """Held between `low` and `high`."""
        return self.max(low).min(high)

    def levels(self, low, high):
        """0 up to `low`, 1 from `high`, smooth between: what a pattern picks out."""
        if not low < high:
            raise ValueError(f"levels: low={low!r} is not under high={high!r}")
        return Pattern(["levels", self.spec, float(low), float(high)])

    def steps(self, *at):
        """Flat tones with hard edges: 0 below the first value of `at`, then up by an even step
        at each one, 1 above the last; a toon look's bands. `steps(0.3, 0.7)` gives 0, 0.5, 1."""
        if not at or any(isinstance(a, bool) or not isinstance(a, (int, float)) or not math.isfinite(a)
                         for a in at):
            raise ValueError(f"steps: {at!r} are not values to cut at")
        if list(at) != sorted(at) or len(set(at)) != len(at):
            raise ValueError(f"steps: {at!r} must rise")
        out = self.levels(at[0] - STEP_EDGE, at[0] + STEP_EDGE)
        for a in at[1:]:
            out = out + self.levels(a - STEP_EDGE, a + STEP_EDGE)
        return out if len(at) == 1 else out / len(at)

    def hatch(self, spacing, cross=True):
        """Ink lines `spacing` apart, as an engraver or a comic draws shade: 1 on a line, 0
        between, the lines thicker where the pattern is higher (0 none, 1 solid), along V; with
        `cross`, a second set along U where it passes 0.5, so the darks cross-hatch."""
        spacing, = _finite("hatch", spacing=spacing)
        if spacing <= 0:
            raise ValueError("hatch: spacing must be more than 0")
        ink = self.clip(0, 1)
        lines = (pattern("waves", spacing) + 2 * ink - 1.02).steps(0)
        if cross:
            dark = (2 * ink - 1).clip(0, 1)
            lines = lines.max((pattern("waves", spacing).turn(90) + 2 * dark - 1.02).steps(0))
        return lines

    def halftone(self, spacing):
        """Printed dots `spacing` apart in staggered rows, as a comic or a poster prints shade:
        1 on a dot, 0 between, each dot as large as the pattern is high there (0 none, 1 full)."""
        spacing, = _finite("halftone", spacing=spacing)
        if spacing <= 0:
            raise ValueError("halftone: spacing must be more than 0")
        dome = pattern("bubbles", spacing, density=1.0)
        return (dome + self.clip(0, 1) - 1.0).steps(0)

    def shift(self, du, dv=0.0):
        """Moved by `du` along U and `dv` along V (lengths): the same pattern, elsewhere."""
        du, dv = _finite("shift", du=du, dv=dv)
        return Pattern(["shift", self.spec, du, dv])

    def scale(self, k):
        """`k` times larger: every feature `k` times as far apart; a pair stretches U and V apart."""
        pair = _pair("scale", "k", k)
        return Pattern(["scale", self.spec, *pair])

    def turn(self, angle):
        """Turned by `angle` degrees, a quarter turn at a time (90, 180, 270, or their negatives),
        so the pattern still tiles: what runs along U then runs along V."""
        if isinstance(angle, bool) or not isinstance(angle, (int, float)) or angle % 90:
            raise ValueError(f"turn: {angle!r} is not a multiple of 90 degrees")
        quarters = int(angle // 90) % 4
        return self if quarters == 0 else Pattern(["turn", self.spec, quarters])

    def warp(self, other, amount):
        """Read at points pushed about by `other`, up to `amount` (a length)."""
        if not isinstance(other, Pattern):
            raise TypeError("warp: a pattern is expected")
        return Pattern(["warp", self.spec, other.spec, float(amount)])

    def __call__(self, x, y, z=0):
        out = evaluate(self.spec, np.asarray(x, float), np.asarray(y, float), None)
        return out if np.ndim(x) or np.ndim(y) else float(out)


class Texture:
    """What `texture` returns: what `material(texture=)` takes. Its colour can be worked on:
    `layer` lightens and darkens it by a pattern; `vary`, `grain` and `bevel` paint in what a
    flat, toon light shows no more (tone changing over a wall, a material's grain, relief lit
    from above)."""

    def __init__(self, spec):
        self.spec = spec

    def layer(self, pattern, low, high):
        """The colour times `low` where `pattern` is 0, `high` where it is 1, in between where it
        is between: darkening under 1, lightening over it. Layers pile up, in the order given."""
        if not isinstance(pattern, Pattern):
            raise TypeError("layer: a pattern is expected")
        low, high = _finite("layer", low=low, high=high)
        if low < 0 or high < 0:
            raise ValueError("layer: low and high are factors, 0 or more")
        spec = json.loads(json.dumps(self.spec))
        if "color" not in spec and "tint" not in spec:     # the material's own colour, worked on
            spec["tint"] = [0.0, 1.0, 1.0]
        spec.setdefault("layers", []).append([pattern.spec, low, high])
        return Texture(spec)

    def dab(self, pattern, colour):
        """`colour` ("#rrggbb") laid over the texture where `pattern` is 1, mixed in where it is
        between: touches of a colour of their own, flowers on a crown, whatever its colour."""
        from .materials import _hex
        if not isinstance(pattern, Pattern):
            raise TypeError("dab: a pattern is expected")
        spec = json.loads(json.dumps(self.spec))
        if "color" not in spec and "tint" not in spec:
            spec["tint"] = [0.0, 1.0, 1.0]
        spec.setdefault("dabs", []).append([pattern.spec, _hex(colour, "dab")])
        return Texture(spec)

    def hue(self, degrees, saturation=0.0, value=0.0):
        """Its colours turned: their hue by `degrees`, their saturation and value moved by the
        shares given (-1 to 1). Its own colours, its dabs' and its glow's; a tint's factors keep
        to the material's colour, so they are left as they are."""
        degrees, saturation, value = _finite("hue", degrees=degrees, saturation=saturation, value=value)
        spec = json.loads(json.dumps(self.spec))
        if "color" in spec:
            spec["color"] = [spec["color"][0], *(_turned(c, degrees, saturation, value) for c in spec["color"][1:])]
        for dab in spec.get("dabs", []):
            dab[1] = _turned(dab[1], degrees, saturation, value)
        if "emission" in spec:
            spec["emission"][1] = _turned(spec["emission"][1], degrees, saturation, value)
        return Texture(spec)

    def variants(self, n, seed=0, size=0.12, hue=6.0, tone=0.06):
        """`n` versions of the texture, the first itself: each reads its patterns elsewhere, a
        little larger or smaller (up to `size`, a share), its colours turned by up to `hue`
        degrees and `tone` of saturation and value. Wear one on each copy of an object, and no
        two neighbours look alike. The same `seed`, the same versions."""
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 64:
            raise ValueError("variants: n must be a whole number from 1 to 64")
        size, hue, tone = _finite("variants", size=size, hue=hue, tone=tone)
        if not 0 <= size < 1:
            raise ValueError("variants: size must be from 0 to under 1")
        rng = np.random.default_rng([seed, n])
        out = [self]
        for _ in range(n - 1):
            k = 1 + size * rng.uniform(-1, 1)
            du, dv = (rng.uniform(0, t) for t in self.spec["tile"])
            spec = _moved(self.spec, k, du, dv)
            out.append(Texture(spec).hue(hue * rng.uniform(-1, 1), tone * rng.uniform(-1, 1), tone * rng.uniform(-1, 1)))
        return out

    def vary(self, size, amount=0.12):
        """Tone changing slowly over the surface, `size` apart, by up to `amount` either way: no
        two tiles alike, so the repeat is not seen."""
        return self.layer(pattern("perlin", size, octaves=2, seed=9001).clip(-1, 1) * 0.5 + 0.5,
                          1 - amount, 1 + amount)

    def grain(self, size, amount=0.06):
        """A fine speckle `size` across, by up to `amount` either way: the body of a material
        seen up close, under flat tones."""
        return self.layer(pattern("cells", size, seed=9002) * 0.5 + 0.5, 1 - amount, 1 + amount)

    def bevel(self, depth, amount=0.25):
        """Relief painted in, as light from above shows it: where the colour's pattern rises (a
        shape seen against its gap) a light edge `depth` wide along its top, a dark one along its
        bottom, by `amount`. V is up: walls unwrapped run it up the wall."""
        shapes = self._shapes()
        if shapes is None:
            raise ValueError("bevel: the texture has no colour or tint pattern to raise")
        depth, = _finite("bevel", depth=depth)
        top = (shapes - shapes.shift(0, -depth)).clip(0, 1)
        bottom = (shapes - shapes.shift(0, depth)).clip(0, 1)
        return self.layer(top, 1, 1 + amount).layer(bottom, 1, 1 - amount)

    def _shapes(self):
        for key in ("color", "tint"):
            if key in self.spec and isinstance(self.spec[key][0], list):
                return Pattern(self.spec[key][0])
        return None


def _pair(verb, name, value):
    pair = value if isinstance(value, (tuple, list)) else (value, value)
    if len(pair) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0
                             for v in pair):
        raise ValueError(f"{verb}: {name}={value!r} is neither a length nor a pair of lengths")
    return [float(v) for v in pair]


def pattern(kind, size, octaves=1, seed=0, density=None, spread=180):
    """A tileable pattern: perlin ridged turbulence cells creases strands bubbles waves plates scales.

    `size` is how far its features are apart, in program units; a pair sets it along U and
    along V (a brushed metal is perlin of size (60, 0.2)). `octaves` adds as many finer copies,
    each half the size and half the strength. The same `seed`, the same pattern.

    - "perlin", "ridged", "turbulence", "cells": the noises of `displace`, in -1..1;
    - "creases": flat facets at all angles meeting in sharp folds, a crumpled sheet, in -1..1;
    - "strands": short fibres, 0 between them, 1 on them; `size` is (length, width), `density`
      how many in a square of their length (3), `spread` the angle they lie within, about U;
    - "bubbles": domes in staggered rows, 0 between them, 1 on top; `density` is the share of
      the pitch a bubble takes (0.85);
    - "waves": a cosine along U, in -1..1;
    - "plates": cells split by straight cracks, 0 on a crack, rising to 1 a quarter of a cell
      inside: bark, dried mud, cracked paint;
    - "scales": round scales in staggered rows, each row overlapping the one before it along V,
      0 on a scale's rim, 1 at its heart: fish, snakes, a dragon's hide; `size` is (across, row);
    - "bricks": a running bond, each row half a brick along from the last: 0 in the joints, a
      shade of its own (0.6 to 1) on each brick; `size` is (length, height), `density` the
      joint's width as a share of the height (0.08). Walls, paving, parquet, tiles;
    - "dots": round dots of every size, scattered about `size` apart: three scatterings,
      small, middling and large, laid together; 1 on a dot, 0 between. `density` is a middling
      dot's radius as a share of `size` (0.2). Leaves, flowers, pebbles, speckles."""
    if kind not in KINDS:
        raise ValueError(f"pattern: {kind!r} is none of {KINDS}")
    pair = _pair("pattern", "size", size)
    if isinstance(octaves, bool) or not isinstance(octaves, int) or not 1 <= octaves <= 10:
        raise ValueError("pattern: octaves must be a whole number from 1 to 10")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("pattern: seed must be an integer")
    default = {"strands": 3, "bubbles": 0.85, "bricks": 0.08, "dots": 0.2}.get(kind)
    if density is not None and default is None:
        raise ValueError(f"pattern: density goes with strands, bubbles and bricks, not {kind!r}")
    density = default if density is None else density
    if (kind == "bubbles" and not 0 < density <= 1 or kind == "strands" and not 1 <= density <= 32
            or kind == "bricks" and not 0 < density < 0.5
            or kind == "dots" and not 0 < density <= 0.5):
        raise ValueError(f"pattern: density={density!r} is out of range for {kind!r}")
    return Pattern([kind, *pair, octaves, seed, float(density or 0), float(spread)])


def texture(tile, height=None, color=None, roughness=None, px=512, flow=None, tint=None, emission=None):
    """What patterns do to a surface, over one `tile` (a length, or a pair along U and V).

    `height` is a pattern of heights, in program units: it turns the light as relief does,
    and moves no point. `color` is (pattern, "#low", …, "#high"): the colours of the values
    0 to 1 of the pattern, evenly spaced. `roughness` is (pattern, low, high), its values at
    0 and 1. `px` is the side of the maps. Worn with `material(texture=)`, on parts `unwrap`
    has been called on; the maps go in the GLB, other formats keep the material's colour.

    `flow` sets the texture moving: (along U, along V) in program units a second, or one
    number along V. The GLB loops it, a whole number of tiles a loop, so it runs without a
    seam: each speed is rounded to close the loop. Running water, drifting clouds, lava.

    `tint` is (pattern, low, …, high), where `color` would be: factors on the material's own
    colour at the pattern's values 0 to 1, evenly spaced; 1 keeps it, 0.8 darkens it, 1.3
    lightens it. The same texture then dresses a red stone and a grey one, each in its colour.
    `color` or `tint`, not both.

    `emission` is (pattern, "#colour") or (pattern, "#colour", strength): light the surface
    gives off, the colour where the pattern is 1, none where it is 0; `strength` (1) above 1 for
    glare. Lava between cracks, runes, glowing veins."""
    from .materials import _hex
    pair = _pair("texture", "tile", tile)
    spec = {"tile": pair, "px": px}
    if isinstance(px, bool) or not isinstance(px, int) or not 16 <= px <= 4096:
        raise ValueError("texture: px must be a whole number from 16 to 4096")
    if height is not None:
        if not isinstance(height, Pattern):
            raise TypeError("texture: height is a pattern, times a length")
        spec["height"] = height.spec
    if color is not None:
        if not isinstance(color, (tuple, list)) or len(color) < 3 or not isinstance(color[0], Pattern):
            raise TypeError('texture: color is (pattern, "#low", …, "#high")')
        spec["color"] = [color[0].spec, *(_hex(c, "color") for c in color[1:])]
    if tint is not None:
        if color is not None:
            raise ValueError("texture: color or tint, not both")
        if (not isinstance(tint, (tuple, list)) or len(tint) < 3 or not isinstance(tint[0], Pattern)
                or any(isinstance(f, bool) or not isinstance(f, (int, float)) or not 0 <= f < math.inf
                       for f in tint[1:])):
            raise TypeError("texture: tint is (pattern, low, …, high), factors of 0 or more")
        spec["tint"] = [tint[0].spec, *(float(f) for f in tint[1:])]
    if emission is not None:
        if (not isinstance(emission, (tuple, list)) or len(emission) not in (2, 3)
                or not isinstance(emission[0], Pattern)):
            raise TypeError('texture: emission is (pattern, "#colour") or (pattern, "#colour", strength)')
        strength = emission[2] if len(emission) == 3 else 1.0
        if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not 0 < strength < math.inf:
            raise ValueError(f"texture: emission strength={strength!r} must be more than 0")
        spec["emission"] = [emission[0].spec, _hex(emission[1], "emission"), float(strength)]
    if roughness is not None:
        if (not isinstance(roughness, (tuple, list)) or len(roughness) != 3 or not isinstance(roughness[0], Pattern)
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in roughness[1:])):
            raise TypeError("texture: roughness is (pattern, low, high), low and high from 0 to 1")
        spec["roughness"] = [roughness[0].spec, float(roughness[1]), float(roughness[2])]
    if len(spec) == 2:
        raise ValueError("texture: give a height, a color, a tint, an emission or a roughness")
    if flow is not None:
        spec["flow"] = _flow(flow)
    return Texture(json.loads(json.dumps(spec)))


def _moved(spec, k, du, dv):
    """A texture's spec with every pattern in it read `k` times larger and (du, dv) along."""
    spec = json.loads(json.dumps(spec))

    def move(pattern):
        return ["shift", ["scale", pattern, float(k), float(k)], float(du), float(dv)]
    for key in ("color", "tint", "roughness", "emission"):
        if key in spec:
            spec[key][0] = move(spec[key][0])
    if "height" in spec:
        spec["height"] = move(spec["height"])
    for key in ("layers", "dabs"):
        for entry in spec.get(key, []):
            entry[0] = move(entry[0])
    return spec


def _turned(hex_colour, degrees, saturation, value):
    """'#rrggbb' turned in hue by `degrees`, its saturation and value moved, held in range."""
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(*(int(hex_colour[k:k + 2], 16) / 255 for k in (1, 3, 5)))
    r, g, b = colorsys.hsv_to_rgb((h + degrees / 360) % 1, min(1, max(0, s + saturation)), min(1, max(0, v + value)))
    return "#" + "".join(f"{round(c * 255):02x}" for c in (r, g, b))


def _finite(verb, **values):
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{verb}: {name}={value!r} is not a number")
    return [float(v) for v in values.values()]


def _flow(flow):
    pair = (0, flow) if isinstance(flow, (int, float)) and not isinstance(flow, bool) else flow
    if (not isinstance(pair, (tuple, list)) or len(pair) != 2
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in pair)):
        raise ValueError(f"texture: flow={flow!r} is neither a speed nor a pair of speeds")
    if not any(pair):
        raise ValueError("texture: flow must move along U or V")
    return [float(v) for v in pair]


#: The frame rate a flowing texture's loop is counted in.
FPS = 24


def loop(spec, frames=None):
    """How a flowing texture loops: (frames, tiles along U, tiles along V), whole numbers.

    By default the loop lasts as long as the slowest axis takes to cross one tile, rounded to
    a frame; given `frames`, it lasts that long. In that time each axis crosses a whole
    number of tiles, at least one where it moves."""
    tile, flow = spec["tile"], spec["flow"]
    if frames is None:
        crossing = max(t / abs(f) for t, f in zip(tile, flow) if f)
        frames = max(1, round(crossing * FPS))
    tiles = [0 if not f else int(math.copysign(max(1, round(abs(f) * frames / FPS / t)), f))
             for t, f in zip(tile, flow)]
    return frames, *tiles


# ---------------------------------------------------------------- values

def _hash(i, j, seed):
    with np.errstate(over="ignore"):
        h = np.asarray(i, np.int64).astype(np.uint32) * np.uint32(1597334677)
        h = h ^ np.asarray(j, np.int64).astype(np.uint32) * np.uint32(3812015801)
    return _mix(h, seed)


def _unit(i, j, seed):
    """A number in 0..1 for a cell."""
    return _hash(i, j, seed).astype(np.float64) / 4294967296


def _wrap(i, n):
    return i if n is None else np.mod(i, n)


def _grid(u, v, size, period):
    """Points in cells of `size`, and how many cells the period has: a whole number."""
    if period is None:
        return u / size[0], v / size[1], (None, None), (1.0, 1.0)
    n = [max(1, round(p / s)) for p, s in zip(period, size)]
    return u * n[0] / period[0], v * n[1] / period[1], n, tuple(p / (k * s) for p, k, s in zip(period, n, size))


def _perlin(x, y, n, seed):
    i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - i, y - j
    wx, wy = (f * f * f * (f * (f * 6 - 15) + 10) for f in (fx, fy))
    out = np.zeros(np.broadcast(x, y).shape)
    for a in (0, 1):
        for b in (0, 1):
            angle = 2 * np.pi * _unit(_wrap(i + a, n[0]), _wrap(j + b, n[1]), seed)
            dot = np.cos(angle) * (fx - a) + np.sin(angle) * (fy - b)
            out += (wx if a else 1 - wx) * (wy if b else 1 - wy) * dot
    return np.clip(out * math.sqrt(2), -1, 1)


def _cells(x, y, n, seed):
    i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    best = np.full(np.broadcast(x, y).shape, np.inf)
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            ci, cj = _wrap(i + a, n[0]), _wrap(j + b, n[1])
            dx = i + a + _unit(ci, cj, seed + 1) - x
            dy = j + b + _unit(ci, cj, seed + 2) - y
            best = np.minimum(best, dx * dx + dy * dy)
    return 1 - 2 * np.minimum(1, np.sqrt(best))


def _plates(x, y, n, seed):
    """The gap between the nearest and the second nearest cell point: 0 where two cells meet."""
    i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    first = np.full(np.broadcast(x, y).shape, np.inf)
    second = np.full(first.shape, np.inf)
    for a in (-2, -1, 0, 1, 2):
        for b in (-2, -1, 0, 1, 2):
            ci, cj = _wrap(i + a, n[0]), _wrap(j + b, n[1])
            dx = i + a + _unit(ci, cj, seed + 1) - x
            dy = j + b + _unit(ci, cj, seed + 2) - y
            d = np.sqrt(dx * dx + dy * dy)
            second = np.where(d < first, first, np.minimum(second, d))
            first = np.minimum(first, d)
    return np.clip((second - first) / 0.5, 0, 1)


#: The dots' three scatterings: how far apart (a share of the size) and how large (a share of
#: the middling radius).
DOT_LAYERS = ((0.75, 0.55), (1.0, 1.0), (1.6, 1.55))


def _dots(u, v, size, period, seed, radius):
    """Dots of every size: in each scattering, 1 within its radius of the nearest cell point."""
    out = np.zeros(np.broadcast(u, v).shape)
    for k, (space, scale) in enumerate(DOT_LAYERS):
        x, y, n, _ = _grid(u, v, (size[0] * space, size[1] * space), period)
        i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        best = np.full(out.shape, np.inf)
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                ci, cj = _wrap(i + a, n[0]), _wrap(j + b, n[1])
                dx = i + a + _unit(ci, cj, seed + 10 * k + 1) - x
                dy = j + b + _unit(ci, cj, seed + 10 * k + 2) - y
                best = np.minimum(best, dx * dx + dy * dy)
        r = radius * scale / space
        out = np.maximum(out, np.clip((r - np.sqrt(best)) / (0.12 * r) + 0.5, 0, 1))
    return out


def _bricks(u, v, size, period, seed, joint):
    """A running bond: rows of bricks, every other row half a brick along; 0 in the joints, a
    shade per brick. Tiled, it lays an even number of rows, so the bond meets itself."""
    if period is None:
        length, height = size
        x, y, n = u / length, v / height, (None, None)
    else:
        n = (max(1, round(period[0] / size[0])), 2 * max(1, round(period[1] / (2 * size[1]))))
        length, height = period[0] / n[0], period[1] / n[1]
        x, y = u * n[0] / period[0], v * n[1] / period[1]
    j = np.floor(y).astype(np.int64)
    along = x + 0.5 * np.mod(j, 2)
    i = np.floor(along).astype(np.int64)
    fx, fy = along - i, y - j
    gap = np.minimum(np.minimum(fx, 1 - fx) * length / height, np.minimum(fy, 1 - fy))
    shade = 0.6 + 0.4 * _unit(_wrap(i, n[0]), _wrap(j, n[1]), seed)
    return np.where(gap < joint / 2, 0.0, shade)


def _creases(x, y, n, seed):
    """The upper envelope of tilted facets, one a cell."""
    i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    best = np.full(np.broadcast(x, y).shape, -np.inf)
    for a in (-2, -1, 0, 1, 2):
        for b in (-2, -1, 0, 1, 2):
            ci, cj = _wrap(i + a, n[0]), _wrap(j + b, n[1])
            dx = x - (i + a + _unit(ci, cj, seed + 1))
            dy = y - (j + b + _unit(ci, cj, seed + 2))
            tilt, way = 1.1 * np.sqrt(_unit(ci, cj, seed + 3)), 2 * np.pi * _unit(ci, cj, seed + 4)
            rise = 0.5 * _unit(ci, cj, seed + 5)
            best = np.maximum(best, rise + tilt * (np.cos(way) * dx + np.sin(way) * dy) - 0.55 * (dx * dx + dy * dy))
    return np.clip(1.6 * (best - 0.45), -1, 1)


def _strands(u, v, size, period, seed, density, spread):
    length, width = size
    x, y, n, ratio = _grid(u, v, (length, length), period)
    i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    out = np.zeros(np.broadcast(x, y).shape)
    half = 0.5 * width / length
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            ci, cj = _wrap(i + a, n[0]), _wrap(j + b, n[1])
            for k in range(int(round(density))):
                s = seed + 17 * k
                dx = x - (i + a + _unit(ci, cj, s + 1))
                dy = y - (j + b + _unit(ci, cj, s + 2))
                way = np.radians(spread) * (_unit(ci, cj, s + 3) - 0.5)
                bend = 1.2 * (_unit(ci, cj, s + 6) - 0.5)
                long = 0.25 + 0.25 * _unit(ci, cj, s + 4)
                along = np.cos(way) * dx + np.sin(way) * dy
                across = -np.sin(way) * dx + np.cos(way) * dy + bend * (along * along)
                gone = np.maximum(np.abs(along) - long, 0)
                d = np.sqrt(across * across + gone * gone) / half
                out = np.maximum(out, np.clip(1.5 - d, 0, 1) * (0.4 + 0.6 * _unit(ci, cj, s + 5)))
    return out


def _bubbles(u, v, size, period, density):
    pitch = size
    x, y, _, _ = _grid(u, v, (pitch[0], pitch[1] * math.sqrt(3)), period)
    best = np.full(np.broadcast(x, y).shape, np.inf)
    for shift in ((0.25, 0.25), (0.75, 0.75)):
        dx, dy = x - shift[0], y - shift[1]
        dx, dy = dx - np.round(dx), (dy - np.round(dy)) * math.sqrt(3)
        best = np.minimum(best, dx * dx + dy * dy)
    r = np.sqrt(best) / (0.5 * density)
    return np.sqrt(np.clip(1 - np.clip(r, 0, 1) ** 3, 0, 1))


def _scales(u, v, size, period):
    """Rows of discs, each odd row shifted half a scale, drawn in row order so each covers the
    rim of the row before it: what shows is arcs. Two rows per cell, so a period holds an even
    number of rows and the shift repeats."""
    x, y, _, _ = _grid(u, v, (size[0], 2 * size[1]), period)
    rows = 2 * y
    radius = 0.72
    out = np.zeros(np.broadcast(x, rows).shape)
    base = np.floor(rows)
    for dj in (-1, 0, 1, 2):
        j = base + dj
        shift = 0.5 * np.mod(j, 2)
        centre = np.floor(x - shift) + shift + 0.5
        for di in (-1, 0, 1):
            dx, dy = x - (centre + di), rows - j
            reach = np.sqrt(dx * dx + dy * dy) / radius
            out = np.where(reach < 1, 1 - reach * reach, out)
    return out


def evaluate(spec, u, v, period):
    """A pattern's values at points (u, v); `period` (along U, along V) makes it repeat."""
    if isinstance(spec, (int, float)):
        return np.full(np.broadcast(u, v).shape, float(spec))
    op = spec[0]
    if op in ("+", "-", "*", "/", "max", "min"):
        a, b = (evaluate(s, u, v, period) for s in spec[1:])
        return {"+": np.add, "-": np.subtract, "*": np.multiply, "/": np.divide,
                "max": np.maximum, "min": np.minimum}[op](a, b)
    if op == "abs":
        return np.abs(evaluate(spec[1], u, v, period))
    if op == "levels":
        t = np.clip((evaluate(spec[1], u, v, period) - spec[2]) / (spec[3] - spec[2]), 0, 1)
        return t * t * (3 - 2 * t)
    if op == "shift":
        return evaluate(spec[1], u - spec[2], v - spec[3], period)
    if op == "scale":
        ku, kv = spec[2], spec[3]
        return evaluate(spec[1], u / ku, v / kv, (period[0] / ku, period[1] / kv) if period else None)
    if op == "turn":                  # a quarter turn counterclockwise: U goes to V
        q = spec[2]
        if q == 1:
            return evaluate(spec[1], v, -u, (period[1], period[0]) if period else None)
        if q == 2:
            return evaluate(spec[1], -u, -v, period)
        return evaluate(spec[1], -v, u, (period[1], period[0]) if period else None)
    if op == "warp":
        reach = spec[3]
        far = (0.37 * period[0], 0.61 * period[1]) if period else (91 * reach, 73 * reach)
        du = evaluate(spec[2], u, v, period)
        dv = evaluate(spec[2], u + far[0], v + far[1], period)
        return evaluate(spec[1], u + reach * du, v + reach * dv, period)
    kind, size, octaves, seed, density, spread = spec[0], spec[1:3], spec[3], spec[4], spec[5], spec[6]
    total, weight = 0.0, 0.0
    for o in range(octaves):
        k, s = 0.5 ** o, seed + 101 * o
        small = [x * k for x in size]
        if kind == "strands":
            value = _strands(u, v, small, period, s, density, spread)
        elif kind == "bubbles":
            value = _bubbles(u, v, small, period, density)
        else:
            x, y, n, _ = _grid(u, v, small, period)
            if kind == "waves":
                value = np.cos(2 * np.pi * x) + 0.0 * y
            elif kind == "cells":
                value = _cells(x, y, n, s)
            elif kind == "plates":
                value = _plates(x, y, n, s)
            elif kind == "scales":
                value = _scales(u, v, small, period)
            elif kind == "bricks":
                value = _bricks(u, v, small, period, s, density)
            elif kind == "dots":
                value = _dots(u, v, small, period, s, density)
            elif kind == "creases":
                value = _creases(x, y, n, s)
            else:
                value = _perlin(x, y, n, s)
                value = 1 - 2 * np.abs(value) if kind == "ridged" else 2 * np.abs(value) - 1 if kind == "turbulence" else value
        total, weight = total + k * value, weight + k
    return total / weight


# ---------------------------------------------------------------- maps

def maps(spec):
    """The maps of a texture: {"color", "roughness", "normal", "emission"}, uint8, the first row at V = 0."""
    tile, px = spec["tile"], spec["px"]
    u = (np.arange(px) + 0.5) / px * tile[0]
    v = (np.arange(px) + 0.5) / px * tile[1]
    u, v = np.meshgrid(u, v)
    out = {}
    if "color" in spec:
        values = np.clip(evaluate(spec["color"][0], u, v, tile), 0, 1)
        stops = np.array([[int(c[k:k + 2], 16) for k in (1, 3, 5)] for c in spec["color"][1:]], float)
        at = values * (len(stops) - 1)
        low = np.minimum(at.astype(int), len(stops) - 2)
        t = (at - low)[..., None]
        colour = stops[low] * (1 - t) + stops[low + 1] * t
        for pattern_spec, low_factor, high_factor in spec.get("layers", []):
            light = np.clip(evaluate(pattern_spec, u, v, tile), 0, 1)
            factor = low_factor + (high_factor - low_factor) * light
            linear = np.where(colour <= 10.31475, colour / 3294.6, ((colour / 255 + 0.055) / 1.055) ** 2.4)
            linear = np.clip(linear * factor[..., None], 0, 1)
            colour = 255 * np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
        for pattern_spec, hex_colour in spec.get("dabs", []):
            touch = np.clip(evaluate(pattern_spec, u, v, tile), 0, 1)[..., None]
            paint = np.array([int(hex_colour[k:k + 2], 16) for k in (1, 3, 5)], float)
            colour = colour * (1 - touch) + paint * touch
        out["color"] = np.round(colour).astype(np.uint8)
    if "roughness" in spec:
        values = np.clip(evaluate(spec["roughness"][0], u, v, tile), 0, 1)
        low, high = spec["roughness"][1:]
        grey = np.round(255 * (low + (high - low) * values)).astype(np.uint8)
        white = np.full_like(grey, 255)                      # glTF reads G, and multiplies the metalness by B
        out["roughness"] = np.stack((white, grey, white), axis=2)
    if "height" in spec:
        h = evaluate(spec["height"], u, v, tile)
        dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * px / (2 * tile[0])
        dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * px / (2 * tile[1])
        n = np.stack((-dx, -dy, np.ones_like(h)), axis=2)
        n /= np.sqrt((n * n).sum(axis=2, keepdims=True))
        out["normal"] = np.round(127.5 + 127.5 * n).astype(np.uint8)
    if "emission" in spec:
        values = np.clip(evaluate(spec["emission"][0], u, v, tile), 0, 1)
        glow = np.array([int(spec["emission"][1][k:k + 2], 16) for k in (1, 3, 5)], float)
        out["emission"] = np.round(values[..., None] * glow).astype(np.uint8)
    return out


@lru_cache(maxsize=256)
def _mean(key):
    spec = json.loads(key)
    small = maps({"tile": spec["tile"], "px": 64, "color": spec["color"]})["color"]
    return "#" + "".join(f"{int(round(c)):02x}" for c in small.reshape(-1, 3).mean(axis=0))


def tinted(spec, color):
    """A texture's `tint` worked out on a material's colour ("#rrggbb"): the same texture with
    the colours it gives that material, a `color` ramp, each factor applied in linear light and
    held at white."""
    from .materials import _linear
    if "tint" not in spec:
        return spec
    base = _linear(color)[:3]
    stops = []
    for factor in spec["tint"][1:]:
        linear = [min(1.0, c * factor) for c in base]
        srgb = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in linear]
        stops.append("#" + "".join(f"{round(c * 255):02x}" for c in srgb))
    out = {k: v for k, v in spec.items() if k != "tint"}
    out["color"] = [spec["tint"][0], *stops]
    return out


def mean_color(spec):
    """The colour a texture has from afar, "#rrggbb" — or None where it sets none."""
    return _mean(json.dumps(spec, sort_keys=True)) if "color" in spec else None


def _image(spec, name):
    """The Blender image of one map, made once per texture."""
    source = {"normal": "height"}.get(name, name)
    keep = ("tile", "px", source, "layers", "dabs") if name == "color" else ("tile", "px", source)
    spec = {k: v for k, v in spec.items() if k in keep}
    key = json.dumps([name, spec], sort_keys=True)
    for image in bpy.data.images:
        if image.get("s3d~map") == key:
            return image
    data = maps(spec)[name]
    px = spec["px"]
    image = bpy.data.images.new(f"{name} map", px, px, alpha=False)
    image.colorspace_settings.name = "sRGB" if name in ("color", "emission") else "Non-Color"
    flat = np.ones((px, px, 4), np.float32)
    flat[..., :3] = data / np.float32(255)
    image.pixels.foreach_set(flat.ravel())
    image.update()
    image["s3d~map"] = key
    return image


def dress(mat, spec, side):
    """Put a texture's maps on a material, at the scale of an atlas `side` across."""
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    coords = tree.nodes.new("ShaderNodeTexCoord")
    place = tree.nodes.new("ShaderNodeMapping")
    place.name, place.label = "Tile", repr(side)
    place.inputs["Scale"].default_value = (side / spec["tile"][0], side / spec["tile"][1], 1)
    tree.links.new(coords.outputs["UV"], place.inputs["Vector"])

    def node(name):
        n = tree.nodes.new("ShaderNodeTexImage")
        n.name = name
        n.image = _image(spec, name)
        tree.links.new(place.outputs["Vector"], n.inputs["Vector"])
        return n
    if "color" in spec:
        tree.links.new(node("color").outputs["Color"], bsdf.inputs["Base Color"])
    if "roughness" in spec:
        split = tree.nodes.new("ShaderNodeSeparateColor")
        tree.links.new(node("roughness").outputs["Color"], split.inputs["Color"])
        tree.links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
    if "emission" in spec:
        tree.links.new(node("emission").outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = spec["emission"][2]
    if "height" in spec:
        bend = tree.nodes.new("ShaderNodeNormalMap")
        tree.links.new(node("normal").outputs["Color"], bend.inputs["Color"])
        tree.links.new(bend.outputs["Normal"], bsdf.inputs["Normal"])


@contextmanager
def flowing(moving):
    """Slide the textures of `moving`, [(material, texture spec)], while a GLB is written, and
    give the exporter's settings for it. All share one loop, the longest of theirs, so the GLB
    holds one animation that runs without a seam; afterwards the materials are as they were."""
    moving = [(m, spec) for m, spec in moving if "flow" in spec and m.node_tree.nodes.get("Tile")]
    if not moving:
        yield {}
        return
    frames = max(loop(spec)[0] for _, spec in moving)
    edit = bpy.context.preferences.edit
    was = edit.keyframe_new_interpolation_type
    edit.keyframe_new_interpolation_type = "LINEAR"
    try:
        for mat, spec in moving:
            _, along_u, along_v = loop(spec, frames)
            where = mat.node_tree.nodes["Tile"].inputs["Location"]
            for frame, share in ((0, 0.0), (frames, 1.0)):
                where.default_value = (-along_u * share, -along_v * share, 0)  # the picture moves with the flow
                where.keyframe_insert("default_value", frame=frame)
            where.default_value = (0, 0, 0)
            held = mat.node_tree.animation_data
            action = held.action
            action.name = f"flow {mat.name}"
            track = held.nla_tracks.new()
            track.name = "flow"                          # one name: the GLB merges them in one animation
            track.strips.new("flow", 0, action)
            held.action = None
    finally:
        edit.keyframe_new_interpolation_type = was
    try:
        yield dict(export_animation_mode="NLA_TRACKS", export_pointer_animation=True)
    finally:
        for mat, _ in moving:
            held = mat.node_tree.animation_data
            for track in list(held.nla_tracks):
                action = track.strips[0].action if track.strips else None
                held.nla_tracks.remove(track)
                if action is not None and action.users == 0:
                    bpy.data.actions.remove(action)
            mat.node_tree.animation_data_clear()


# ---------------------------------------------------------------- decals

#: Object property: a sheet `decal` made, which keeps its own UVs. Image property: the digest of its file.
DECAL, PICTURE = "s3d~decal", "s3d~picture"


def _picture(path):
    """The Blender image of a file, packed, once per content: (image, digest)."""
    import hashlib
    import os
    path = os.fspath(path)
    try:
        with open(path, "rb") as file:
            digest = hashlib.sha1(file.read()).hexdigest()[:16]
    except OSError as error:
        raise ValueError(f"decal: cannot read the image {path!r}: {error.strerror}") from None
    for image in bpy.data.images:
        if image.get(PICTURE) == digest:
            return image, digest
    try:
        image = bpy.data.images.load(path, check_existing=False)
        size = tuple(image.size)
    except RuntimeError:
        size = (0, 0)
    if 0 in size:
        raise ValueError(f"decal: {path!r} is not an image Blender reads")
    image.name = os.path.splitext(os.path.basename(path))[0]
    image.pack()
    image[PICTURE] = digest
    return image, digest


def decal(name, image, w, h=None, roughness=0.5):
    """A printed sheet: an image file (PNG, JPEG) on a flat rectangle, where its alpha lets it show.

    `w` across, `h` up (the image's own proportions by default), centred, on Z = 0, facing +Z:
    place it on a face, a hair above it, `at(label, on=part.face("+X"), y=40, z=0.1)`, or `lay`
    it on a curved one. It has no thickness and its own UVs, which `unwrap` leaves alone; the
    image goes into the GLB."""
    for key, value in (("w", w), ("h", h)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                  or not math.isfinite(value) or value <= 0):
            raise ValueError(f"decal: {key}={value!r} is not a length over 0")
    if isinstance(roughness, bool) or not isinstance(roughness, (int, float)) or not 0 <= roughness <= 1:
        raise ValueError(f"decal: roughness={roughness!r} is not a number between 0 and 1")
    picture, digest = _picture(image)
    if h is None:
        h = w * picture.size[1] / picture.size[0]
    from . import materials
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)], [], [(0, 1, 2, 3)])
    layer = mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    for key in (_core.tag_key(_core.FACE_TAG, "top"), _core.tag_key(_core.FACE_TAG, f"{name}.top")):
        mesh.attributes.new(key, "BOOLEAN", "FACE").data[0].value = True
    ob = _core.new_mesh_object(name, mesh)
    ob[_core.NAME] = name
    ob[DECAL] = True
    values = np.empty(4 * picture.size[0] * picture.size[1], np.float32)
    picture.pixels.foreach_get(values)
    values = values.reshape(-1, 4)
    weight = values[:, 3].astype(float)
    mean = (values[:, :3] * weight[:, None]).sum(axis=0) / max(weight.sum(), 1e-9)
    color = "#" + "".join(f"{int(round(255 * min(max(float(c), 0), 1))):02x}" for c in mean)
    ob[materials.TAG] = json.dumps({"kind": "plastic", "color": color, "roughness": float(roughness),
                                    "picture": digest}, sort_keys=True)
    _core.dressed = True
    return ob


def print_on(mat, digest):
    """Put a decal's image, and its alpha if it has one, on its material."""
    picture = next((i for i in bpy.data.images if i.get(PICTURE) == digest), None)
    if picture is None:
        return
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    node = tree.nodes.new("ShaderNodeTexImage")
    node.name, node.image, node.extension = "picture", picture, "CLIP"
    tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    if picture.depth == 32:
        tree.links.new(node.outputs["Alpha"], bsdf.inputs["Alpha"])
        mat.surface_render_method = "BLENDED"


def atlas_side(ob):
    """How many program units the atlas of a part is across, or None for a part not unwrapped."""
    from .uvs import REPORT
    if REPORT not in ob or not ob.data.uv_layers:
        return None
    return json.loads(ob[REPORT])["side_mm"] / _core.in_mm(1.0)
