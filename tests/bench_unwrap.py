"""Unwrap's time on three dense parts, as a scene has them: a crowned seat cushion, a turned stove, a quilted pouf.

    PYTHONPATH=src python tests/bench_unwrap.py            # each part built, then unwrapped and timed
    PYTHONPATH=src python tests/bench_unwrap.py --numpy    # the same, without scipy's sparse solve
    PYTHONPATH=src python tests/bench_unwrap.py --write    # the small parts' UVs, the reference test_unwrap_speed holds

Each part is built at its full size (20 592, 64 320 and 301 420 faces, as dense as an interior's cushion, stove and
pouf were) and at a small one (a few hundred to a few thousand), whose UVs are the reference: a faster unwrap must lay
them out as the slower one did (test_unwrap_speed.py).
"""

import pathlib
import sys
import time

import numpy as np

import sand3d as s3d

REFERENCE = pathlib.Path(__file__).parent / "golden" / "unwrap-reference.npz"


def cushion(small=False):
    """A soft box crowned upward, the seat cushion of a sofa."""
    with s3d.facets(16 if small else 48):
        pad = s3d.soften(s3d.box("cushion", 1000, 741, 139), 23)

    def crown(x, y, z):
        u, v = (2 * x / 1000) ** 2, (2 * y / 741) ** 2
        t = np.clip((z - 70) / 46, 0, 1)
        return -np.clip(u + v - u * v, 0, 1) * t * t * (3 - 2 * t)
    return s3d.displace(pad, 10, 23, noise=crown, direction="+Z", step=120 if small else 36)


def stove(small=False):
    """A tall turned body, many courses high, its tiles' joints pressed in."""
    rows = 10 if small else 38
    profile = [(0, 0), *((350 + 12 * np.sin(z / 37), z) for z in np.linspace(0, 1600, rows)), (0, 1600)]
    with s3d.facets(48 if small else 240):
        body = s3d.revolve("stove", [(float(r), float(z)) for r, z in profile])

    def joints(x, y, z):
        return -np.maximum(np.cos(z / 230 * np.pi) ** 40, np.cos(np.arctan2(y, x) * 8) ** 40)
    return s3d.displace(body, 2, 20, noise=joints, direction="normal", step=120 if small else 30)


def pouf(small=False):
    """A lofted pouf, quilted all over."""
    rows = [(0, 461, 423), (24, 594, 554), (116, 707, 655), (230, 715, 675), (326, 613, 580), (380, 425, 411),
            (399, 184, 193), (403, 0, 0)]
    with s3d.facets(24 if small else 96):
        leather = s3d.loft("pouf", *[s3d.station(*row) for row in rows])
    return s3d.displace(leather, 3.6, 24, noise="cells", seed=31, step=60 if small else 3.9)


PARTS = {"cushion": (cushion, "shape"), "stove": (stove, "build"), "pouf": (pouf, "build")}


def uvs(ob):
    """Its UVs, a pair a corner."""
    layer = ob.data.uv_layers.active.data
    out = np.empty(2 * len(layer))
    layer.foreach_get("uv", out)
    return out.reshape(-1, 2)


def laid(name, small):
    """The part built, then unwrapped -> (its UVs, its faces, the unwrap's seconds)."""
    s3d.empty_scene()
    build, by = PARTS[name]
    ob = build(small)
    started = time.perf_counter()
    s3d.unwrap(ob, by=by)
    return uvs(ob), len(ob.data.polygons), time.perf_counter() - started


if __name__ == "__main__":
    if "--write" in sys.argv:
        np.savez_compressed(REFERENCE, **{name: laid(name, True)[0].astype(np.float32) for name in PARTS})
        print(f"wrote {REFERENCE}")
    else:
        if "--numpy" in sys.argv:
            from sand3d import uvs as unwrapping
            unwrapping.SPARSE = False
        for name in PARTS:
            _, faces, seconds = laid(name, False)
            print(f"{name:8} {faces:7d} faces  unwrap {seconds:6.1f} s", flush=True)
