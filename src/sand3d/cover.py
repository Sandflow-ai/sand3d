"""`cover`: a layer lying on the faces of a part that look one way, as snow lies on a rock."""
import math
import re

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import _core

_WAY = re.compile(r"^([+-])([XYZ])$")
#: The layer's edge is this share of its thickness: snow thins out where it stops.
LIP = 0.3
#: How far the layer's underside stands off the surface, a share of its thickness.
STANDOFF = 0.02


def _direction(way):
    if isinstance(way, str):
        found = _WAY.match(way.strip().upper())
        if not found:
            raise ValueError(f'cover: direction {way!r} is none of "+X" "-X" "+Y" "-Y" "+Z" "-Z" nor a vector')
        out = Vector((0.0, 0.0, 0.0))
        out["XYZ".index(found.group(2))] = 1.0 if found.group(1) == "+" else -1.0
        return out
    try:
        out = Vector(tuple(float(c) for c in way))
    except (TypeError, ValueError):
        raise ValueError(f"cover: direction {way!r} is neither a way nor a vector") from None
    if len(out) != 3 or out.length == 0 or not all(math.isfinite(c) for c in out):
        raise ValueError(f"cover: direction {way!r} is not a nonzero 3D vector")
    return out.normalized()


def _wobble(points, seed, size):
    """A smooth number in 0..1 at each point, from a few waves `size` apart: the same every run."""
    rng = np.random.default_rng(seed)
    total = np.zeros(len(points))
    for _ in range(4):
        k = rng.normal(size=3)
        k *= 2 * np.pi / (size * np.linalg.norm(k))
        total += np.sin(points @ k + rng.uniform(0, 2 * np.pi))
    return 0.5 + total / 8


def cover(name, ob, thickness, direction="+Z", angle=50, seed=0):
    """A layer lying on the faces of `ob` that look within `angle` degrees of `direction`, in
    `ob`'s own frame ("+Z", or a vector): snow on a rock's top, moss on a stone's north side,
    sand in a hollow. `thickness` (a length) swells and thins along the layer, the same for the
    same `seed`, and the layer thins to a lip where it stops. A new part named `name`, closed,
    lying where `ob` lies, in its parent's space: give it its own material."""
    from .edit import _solids
    _solids("cover", ob)
    if isinstance(thickness, bool) or not isinstance(thickness, (int, float)) or not 0 < thickness < math.inf:
        raise ValueError(f"cover: thickness={thickness!r} must be a length more than 0")
    if isinstance(angle, bool) or not isinstance(angle, (int, float)) or not 0 < angle < 90:
        raise ValueError(f"cover: angle={angle!r} must be more than 0 and under 90 degrees")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("cover: seed must be an integer")
    way = _direction(direction)
    t = float(thickness)
    least = math.cos(math.radians(angle))
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.normal_update()
    keep = [f for f in bm.faces if f.normal.dot(way) >= least]
    if not keep:
        bm.free()
        raise ValueError(f"cover: {_core.given_name(ob)!r} has no face looking within {angle}° of {direction} "
                         f"— widen the angle, or turn the direction")
    gone = [f for f in bm.faces if f.normal.dot(way) < least]
    bmesh.ops.delete(bm, geom=gone, context="FACES")
    # Fine enough to swell and thin: no edge longer than three thicknesses.
    longest = max(e.calc_length() for e in bm.edges)
    cuts = min(8, max(0, math.ceil(longest / (3 * t)) - 1))
    if cuts:
        bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=cuts, use_grid_fill=True)
    bm.normal_update()
    bm.verts.index_update()
    verts = list(bm.verts)
    points = np.array([tuple(v.co) for v in verts])
    rim = np.array([any(e.is_boundary for e in v.link_edges) for v in verts])
    swell = 0.7 + 0.6 * _wobble(points, seed, 6 * t)
    depth = t * swell * np.where(rim, LIP, 1.0)
    out = bmesh.new()
    top, low = [], []
    for v, d in zip(verts, depth):
        n = v.normal if v.normal.length > 0 else way
        top.append(out.verts.new(v.co + n * d))
        low.append(out.verts.new(v.co + n * (STANDOFF * t)))
    for f in bm.faces:
        ids = [v.index for v in f.verts]
        out.faces.new([top[i] for i in ids])
        out.faces.new([low[i] for i in reversed(ids)])
    for e in bm.edges:
        if e.is_boundary:
            face = e.link_faces[0]
            a, b = e.verts
            loop = next(l for l in face.loops if l.edge == e)
            if loop.vert != a:
                a, b = b, a
            out.faces.new([top[b.index], top[a.index], low[a.index], low[b.index]])
    bm.free()
    out.normal_update()
    mesh = bpy.data.meshes.new(name)
    out.to_mesh(mesh)
    out.free()
    layer = _core.new_mesh_object(name, mesh)
    layer[_core.NAME] = name
    layer.matrix_basis, layer.parent = ob.matrix_basis.copy(), ob.parent
    return layer
