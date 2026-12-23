"""Bounded voids below a plane, without changing their container."""

import math

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import _core
from .edit import _flat, _deform_parts, _tool_mesh, _solve, _eigen3, _offset, _is_strict, _warn, box_tool
from .frames import Frame, local


class InvalidFillClearance(UserWarning):
    """The requested wall offset was invalid and the fill uses zero clearance."""


class EmptyFill(UserWarning):
    """No bounded void was retained below the fill plane; returning an empty mesh."""


def _shells(bm, reach):
    """Bounded shells of `bm` inside the `reach` box, as (vertices, faces, volume)."""
    bm.normal_update()
    bm.verts.index_update()
    bm.faces.index_update()
    pending = set(bm.verts)
    shells = []
    while pending:
        start = min(pending, key=lambda v: v.index)
        pending.remove(start)
        stack, vertices = [start], [start]
        while stack:
            v = stack.pop()
            for edge in v.link_edges:
                other = edge.other_vert(v)
                if other in pending:
                    pending.remove(other)
                    vertices.append(other)
                    stack.append(other)
        exterior = any(
            abs(v.co.x) > reach * 0.99 or abs(v.co.y) > reach * 0.99 or v.co.z < -reach * 0.99
            for v in vertices
        )
        if not exterior:
            faces = set(f for v in vertices for f in v.link_faces)
            volume = (
                sum(
                    f.verts[0].co.dot(f.verts[i].co.cross(f.verts[i + 1].co))
                    for f in sorted(faces, key=lambda f: f.index)
                    for i in range(1, len(f.verts) - 1)
                )
                / 6
            )
            shells.append((vertices, faces, volume))
    return shells


def _pockets(bm, shells):
    """Keep the positive-volume shells of `bm` and any enclosed negative cavities; return
    True when at least one closed manifold pocket remains."""
    positive = [(vs, fs) for vs, fs, volume in shells if volume > 0]
    if not positive:
        return False
    kept = {v for vs, fs in positive for v in vs}
    trees = []
    for vs, fs in positive:
        vertices = sorted(vs, key=lambda v: v.index)
        indices = {v: i for i, v in enumerate(vertices)}
        faces = sorted(fs, key=lambda f: f.index)
        trees.append(
            BVHTree.FromPolygons([v.co for v in vertices], [[indices[v] for v in f.verts] for f in faces])
        )
    for vs, fs, volume in shells:
        if volume < 0:
            # Test each enclosing shell: a hollow submerged obstacle may also
            # contain a smaller positive cavity closer than the surrounding fill.
            for tree in trees:
                point, normal, _, _ = tree.find_nearest(vs[0].co)
                if point is not None and (vs[0].co - point).dot(normal) < 0:
                    kept.update(vs)
                    break
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in kept], context="VERTS")
    return bool(bm.faces) and all(e.is_manifold and e.is_contiguous for e in bm.edges)


def _empty_fill(name, matrix, message):
    if _is_strict():
        raise ValueError(message)
    _warn(f"{message}; returning an empty mesh", EmptyFill)
    mesh = bpy.data.meshes.new(name)
    ob = _core.new_mesh_object(name, mesh)
    ob[_core.NAME] = name
    ob.matrix_basis = matrix
    return ob


def fill(name, container, level, clearance=None):
    """Make the bounded voids below level; negative clearance overlaps the walls.

    A numeric level is local to a single container root. A Frame is a plane,
    with its normal pointing out of the fill. The result takes the plane's axes
    and stands on its own Z = 0; its face "top" is the level. Containers are preserved.
    None means -0.04 mm; explicit clearance is in the program's unit.
    """
    if clearance is None:
        clearance = -_core.mm(0.04)
    if isinstance(clearance, bool) or not isinstance(clearance, (int, float)) or not math.isfinite(clearance):
        raise ValueError("fill: clearance must be a finite length")
    roots = _flat([container])
    if not roots:
        raise ValueError("fill: container has no solids")
    if not isinstance(level, Frame):
        if isinstance(container, (list, tuple)):
            raise TypeError("fill: a list of containers needs a Frame level; group them for a local height")
        if isinstance(level, bool) or not isinstance(level, (int, float)) or not math.isfinite(level):
            raise ValueError("fill: level must be a finite height or a Frame")
        level = local(roots[0], z=level)
    matrix = _core.world(level.part) @ level._in_part() if level.part is not None else level.matrix
    if not all(math.isfinite(x) for row in matrix for x in row):
        raise ValueError("fill: level frame must be finite")
    inverse = matrix.inverted()
    meshes = []
    bm = None
    try:
        seen = set()
        for root in roots:
            for part, relative in _deform_parts(root, "fill"):
                if part in seen:
                    continue
                seen.add(part)
                mesh = _tool_mesh(part, inverse @ _core.world(root) @ relative, False)
                meshes.append(mesh)
                check = bmesh.new()
                check.from_mesh(mesh)
                valid = bool(check.faces) and all(e.is_manifold for e in check.edges)
                check.free()
                if not valid:
                    raise ValueError(_not_closed(part))
        coords = [v.co for mesh in meshes for v in mesh.vertices]
        if not coords:
            raise ValueError("fill: container has no solids")
        reach = max(v.length for v in coords) * 2 + _core.mm(1)
        if min(v.z for v in coords) >= 0:
            return _empty_fill(name, matrix, "fill: level is below the container bottom")
        retry_meshes = [m.copy() for m in meshes]
        try:
            box = box_tool(reach, True)
            base = box.data
            bpy.data.objects.remove(box, do_unlink=True)
            bm = _solve(base, meshes, "DIFFERENCE", False)
            meshes = []  # _solve consumes the operand meshes
            shells = _shells(bm, reach)
            closed = _pockets(bm, shells)
            if not closed:
                # Blender 5.2's EXACT solver can leak displaced pockets to exterior or leave
                # non-manifold seams where grouped container solids overlap; retry with MANIFOLD.
                box = box_tool(reach, True)
                alt_base = box.data
                bpy.data.objects.remove(box, do_unlink=True)
                alt = _solve(alt_base, retry_meshes, "DIFFERENCE", False, solver="MANIFOLD")
                retry_meshes = []
                alt_shells = _shells(alt, reach)
                if _pockets(alt, alt_shells):
                    bm.free()
                    bm, shells, closed = alt, alt_shells, True
                else:
                    if not shells and alt_shells:
                        shells = alt_shells
                    alt.free()
        finally:
            for mesh in retry_meshes:
                if mesh.users == 0:
                    bpy.data.meshes.remove(mesh)
        if not shells:
            return _empty_fill(
                name, matrix, "fill: nothing retained at this level (below the cavity bottom, open rim or leak)"
            )
        if not any(volume > 0 for _, _, volume in shells):
            return _empty_fill(name, matrix, "fill: nothing retained at this level (open rim or leak)")
        if not closed:
            raise ValueError("fill: boolean did not produce closed pockets; check container intersections")
        bm.normal_update()
        tolerance = max(_core.mm(1e-5), reach * 1e-7)
        top = {f for f in bm.faces if all(abs(v.co.z) <= tolerance for v in f.verts) and f.normal.z > 0.9}
        if clearance:
            moves = []
            for v in bm.verts:
                walls = [f for f in v.link_faces if f not in top]
                if any(f in top for f in v.link_faces):
                    # Solve in the level plane: the free surface stays exactly at level.
                    move = _level_offset(walls, clearance)
                else:
                    move = _offset([(f.normal, -1) for f in walls], clearance)
                moves.append((v, move))
            bm.verts.index_update()
            bm.faces.index_update()
            triangles = bm.calc_loop_triangles()
            before = [v.co.copy() for v, _ in moves]
            for v, move in moves:
                v.co += move
            if _invalid_offset(bm, before, triangles):
                message = f"fill {name!r}: clearance {clearance:g} collapses, folds or crosses the fill"
                if _is_strict():
                    raise ValueError(message)
                _warn(f"{message}. Using zero clearance.", InvalidFillClearance)
                for (v, _), point in zip(moves, before):
                    v.co = point
                bm.normal_update()
        bm.faces.index_update()
        bm.edges.index_update()
        face_tags = [{"top"} if f in top else {"side"} for f in bm.faces]
        edge_tags = [{"top"} if any(f in top for f in e.link_faces) else {"rim"} for e in bm.edges]
        # Discard operand provenance: these are the fill's surfaces, not its walls'.
        for domain, prefix in ((bm.faces, _core.FACE_TAG), (bm.edges, _core.EDGE_TAG)):
            for label in list(domain.layers.bool.keys()):
                if label.startswith(prefix):
                    domain.layers.bool.remove(domain.layers.bool[label])
        _core.write_tags(bm, name, face_tags, edge_tags)
        # Like every solid, it stands on its own Z = 0: the origin is the deepest
        # point's depth under the level's origin, the free surface its top.
        depth = -min(v.co.z for v in bm.verts)
        for v in bm.verts:
            v.co.z += depth
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        ob = _core.new_mesh_object(name, mesh)
        ob[_core.NAME] = name
        ob.matrix_basis = matrix @ Matrix.Translation((0, 0, -depth))
        return ob
    finally:
        if bm is not None:
            bm.free()
        for mesh in meshes:
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)


def _level_offset(walls, clearance):
    """Least squares in XY, with one row per wall and a 3% singular value cutoff."""
    xx = xy = yy = bx = by = 0.0
    for face in walls:
        x, y, _ = face.normal
        if Vector((x, y, 0)).length > 1e-6:
            xx += x * x
            xy += x * y
            yy += y * y
            bx -= x * clearance
            by -= y * clearance

    # Diagonalize A.T @ A in fixed scalar order. Its eigenvalues are the
    # squares of the singular values, so square the relative cutoff too.
    weights, axes = _eigen3([[xx, xy, 0.0], [xy, yy, 0.0], [0.0, 0.0, 0.0]])
    cutoff = 0.03 ** 2 * max(weights)
    dx = dy = 0.0
    for i in range(2):
        if weights[i] > cutoff:
            x, y = axes[0][i], axes[1][i]
            distance = (x * bx + y * by) / weights[i]
            dx += x * distance
            dy += y * distance
    return Vector((dx, dy, 0))


def _invalid_offset(bm, before, triangles):
    after = [v.co.copy() for v in bm.verts]
    original = np.asarray(before, dtype=np.float64)
    points = np.asarray(after, dtype=np.float64)
    if not np.isfinite(points).all():
        return True

    # Check real mesh edges, including edges that shrink to a point and then
    # reopen. A tessellation diagonal may move freely inside a concave face.
    edges = np.array([[v.index for v in edge.verts] for edge in bm.edges])
    a, b = edges.T
    edge = original[b] - original[a]
    change = points[b] - points[a] - edge
    length_sq = np.einsum("ij,ij->i", change, change)
    moving = length_sq > 0
    t = np.clip(-np.einsum("ij,ij->i", edge[moving], change[moving]) / length_sq[moving], 0, 1)
    shortest = edge[moving] + t[:, None] * change[moving]
    if np.any(np.linalg.norm(shortest, axis=1) <= 1e-6 * np.linalg.norm(edge[moving], axis=1)):
        return True

    indices = np.array([[loop.vert.index for loop in tri] for tri in triangles])
    faces = np.array([tri[0].face.index for tri in triangles])
    start = original[indices]
    end = points[indices]
    u, v = start[:, 1] - start[:, 0], start[:, 2] - start[:, 0]
    du, dv = end[:, 1] - end[:, 0] - u, end[:, 2] - end[:, 0] - v
    normals = np.array([f.normal for f in bm.faces], dtype=np.float64)[faces]
    # Project each face onto its original normal. Its signed area is quadratic
    # in the offset fraction, regardless of how its interior is triangulated.
    coefficients = (np.cross(u, v), np.cross(du, v) + np.cross(u, dv), np.cross(du, dv))
    constant, linear, quadratic = (
        np.bincount(faces, np.einsum("ij,ij->i", coeff, normals), minlength=len(bm.faces))
        for coeff in coefficients
    )
    minimum = np.minimum(constant, constant + linear + quadratic)
    interior = (quadratic > 0) & (linear < 0) & (-linear < 2 * quadratic)
    t = -0.5 * linear[interior] / quadratic[interior]
    minimum[interior] = constant[interior] + 0.5 * linear[interior] * t
    if np.any((constant > 0) & (minimum <= 1e-12 * constant)):
        return True

    # A fold can also bring separate regions together without reversing any
    # triangle locally. Ignore adjacency and contacts already present before the move.
    bm.normal_update()
    contacts = _crossings(after, bm.calc_loop_triangles())
    return bool(contacts and contacts - _crossings(before, triangles))


def _crossings(points, triangles):
    indices = [tuple(loop.vert.index for loop in tri) for tri in triangles]
    corners = [frozenset(tri) for tri in indices]
    faces = [tri[0].face.index for tri in triangles]
    tree = BVHTree.FromPolygons(points, indices, all_triangles=True)
    return {
        tuple(sorted((faces[a], faces[b])))
        for a, b in tree.overlap(tree)
        if a < b and corners[a].isdisjoint(corners[b])
    }


def _not_closed(part):
    """Which part is not a closed solid, and where: its open and over-shared edges, in its own frame."""
    name = _core.given_name(part)
    check = bmesh.new()
    check.from_mesh(part.data)
    try:
        if not check.faces:
            return f"fill: container part {name!r} has no faces — every part must be a closed solid"
        open_edges = [e for e in check.edges if len(e.link_faces) < 2]
        shared = [e for e in check.edges if len(e.link_faces) > 2]
        bad = open_edges + shared
        points = [v.co for e in bad for v in e.verts]
        lo = [min(p[i] for p in points) for i in range(3)]
        hi = [max(p[i] for p in points) for i in range(3)]
        where = ", ".join(f"{axis} {lo[i]:.4g}..{hi[i]:.4g}" for i, axis in enumerate("xyz"))
        counts = []
        if open_edges:
            counts.append(f"{len(open_edges)} open edge{'s' * (len(open_edges) > 1)}")
        if shared:
            counts.append(f"{len(shared)} edge{'s' * (len(shared) > 1)} shared by more than two faces")
        return (f"fill: container part {name!r} is not a closed solid: {' and '.join(counts)}, "
                f"in its own frame at {where}. Every part must be closed, even when its hollow is open "
                f"at the top; the usual causes are a profile that does not close, or a join or merge "
                f"that left a seam or two surfaces touching along an edge")
    finally:
        check.free()

