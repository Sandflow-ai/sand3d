"""UVs read off the shape: what is found, where it opens, and that lengths are kept."""
import json
import math
import unittest

import numpy as np
import sand3d as s3d
from sand3d import uvs


def islands(ob):
    return json.loads(ob[uvs.REPORT])["islands"]


def kinds(ob):
    return sorted(i["kind"] for i in islands(ob))


def corners(ob):
    uv = np.empty(2 * len(ob.data.loops), np.float32)
    ob.data.uv_layers[0].data.foreach_get("uv", uv)
    return uv.reshape(-1, 2)


def scale(ob):
    """Millimetres per unit of UV, read on every edge of every face."""
    uv, me = corners(ob), ob.data
    out = []
    for p in me.polygons:
        loops = list(p.loop_indices)
        for a, b in zip(loops, loops[1:] + loops[:1]):
            d = (me.vertices[me.loops[a].vertex_index].co - me.vertices[me.loops[b].vertex_index].co).length
            out.append(d / float(np.hypot(*(uv[a] - uv[b]))))
    return np.array(out)


def overlap(ob, R=256):
    """(pixels of the atlas two triangles cover, triangles laid face down)."""
    me = ob.data
    me.calc_loop_triangles()
    uv = corners(ob).astype(float)
    count = np.zeros((R, R), int)
    down = 0
    for t in me.loop_triangles:
        a, b, c = (uv[l] * R for l in t.loops)
        d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        down += d < 0
        lo = np.floor(np.minimum(np.minimum(a, b), c)).astype(int).clip(0, R - 1)
        hi = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int).clip(0, R - 1)
        x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1) + 0.5, np.arange(lo[1], hi[1] + 1) + 0.5)
        if abs(d) < 1e-12:
            continue
        l1 = ((x - a[0]) * (c[1] - a[1]) - (y - a[1]) * (c[0] - a[0])) / d
        l2 = ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) / d
        inside = (l1 > 1e-9) & (l2 > 1e-9) & (l1 + l2 < 1 - 1e-9)
        count[(y[inside] - 0.5).astype(int), (x[inside] - 0.5).astype(int)] += 1
    return int((count > 1).sum()), int(down)


class Unwrap(unittest.TestCase):
    def setUp(self):
        s3d.empty_scene()

    def test_a_box_is_six_planes_at_one_scale(self):
        ob = s3d.unwrap(s3d.box("b", 40, 30, 20))
        self.assertEqual(kinds(ob), ["flat"] * 6)
        s = scale(ob)
        self.assertLess(np.ptp(s) / s.mean(), 1e-3)

    def test_a_cylinder_unrolls_into_a_rectangle_open_at_the_back(self):
        ob = s3d.unwrap(s3d.cylinder("c", 40, 30))
        self.assertEqual(kinds(ob), ["flat", "flat", "wall"])
        for seam, axis, sign in (("+Y", 1, 1), ("-X", 0, -1)):
            s3d.unwrap(ob, seam=seam)
            uv, ends = corners(ob), {}
            for p in ob.data.polygons:
                loops = list(p.loop_indices)
                for a, b in zip(loops, loops[1:] + loops[:1]):
                    v, w = ob.data.loops[a].vertex_index, ob.data.loops[b].vertex_index
                    ends.setdefault(frozenset((v, w)), []).append({v: tuple(uv[a]), w: tuple(uv[b])})
            opened = [e for e, (x, y) in ends.items()
                      if any(np.hypot(*np.subtract(x[v], y[v])) > 1e-4 for v in e)
                      and len({round(ob.data.vertices[v].co.z) for v in e}) == 2]
            self.assertEqual(len(opened), 1)
            for v in opened[0]:
                self.assertGreater(sign * ob.data.vertices[v].co[axis], 19)

    def test_a_tapered_side_is_a_cone(self):
        self.assertEqual(kinds(s3d.unwrap(s3d.cone("c", 40, 30, d2=20))), ["cone", "flat", "flat"])

    def test_a_fillet_stays_on_its_wall(self):
        ob = s3d.fillet(s3d.extrude("lid", s3d.rect(60, 50, r=12), 30), 4, edges="top")
        s3d.unwrap(ob)
        self.assertEqual(kinds(ob), ["flat", "flat", "wall+fillet"])
        self.assertLess(max(i["stretch"] for i in islands(ob)), 1.05)

    def test_every_island_keeps_its_orientation_and_no_two_meet(self):
        a = s3d.fillet(s3d.extrude("a", s3d.rect(60, 40, r=8), 20), 3, edges="top")
        b = s3d.at(s3d.sphere("b", 30), x=80)
        c = s3d.transform(s3d.copy(a, "c"), mirror="x")
        root = s3d.group("all", a, b, c)
        s3d.unwrap(root)
        triangles = []
        for ob in (a, b, c):
            uv = corners(ob)
            self.assertGreaterEqual(uv.min(), 0)
            self.assertLessEqual(uv.max(), 1)
            ob.data.calc_loop_triangles()
            triangles += [uv[list(t.loops)] for t in ob.data.loop_triangles]
        self.assertFalse(uvs._overlaps(np.array(triangles)))
        flat = np.array([uvs._cross(t[1] - t[0], t[2] - t[0]) for t in triangles])
        n = len(c.data.loop_triangles)                       # a mirror image: text on it still reads
        self.assertTrue((flat[:-n] > 0).all())
        self.assertTrue((flat[-n:] < 0).all())

    def test_the_program_unit_changes_nothing(self):
        def uv(unit, k):
            s3d.empty_scene()
            s3d.units(unit)
            ob = s3d.unwrap(s3d.extrude("e", s3d.rect(60 * k, 40 * k, r=8 * k), 20 * k))
            at, me = corners(ob), ob.data                    # by place: a face may start at another corner
            return {(p.index, *(round(c / k, 2) for c in me.vertices[me.loops[l].vertex_index].co)): at[l]
                    for p in me.polygons for l in p.loop_indices}
        a, b = uv("mm", 1), uv("m", 0.001)
        self.assertEqual(set(a), set(b))
        self.assertLess(max(np.abs(a[k] - b[k]).max() for k in a), 1e-4)

    def test_a_sliver_folds_onto_its_neighbour(self):
        ob = s3d.unwrap(s3d.box("sheet", 200, 100, 0.2))
        self.assertLess(len(islands(ob)), 6)
        self.assertAlmostEqual(max(i["stretch"] for i in islands(ob)), 1, places=3)

    def test_a_strip_longer_than_the_atlas_is_cut(self):
        ob = s3d.unwrap(s3d.extrude("edge", s3d.rect(400, 300, r=20), 10))
        self.assertGreater(kinds(ob).count("wall"), 1)
        s = scale(ob)
        self.assertLess(np.ptp(s) / s.mean(), 1e-3)

    def test_what_is_hidden_is_scaled_and_what_is_seen_is_not(self):
        outer = s3d.box("outer", 100, 100, 100)
        s3d.shell(outer, 5)
        inner = s3d.at(s3d.box("inner", 40, 40, 40), z=20)
        s3d.unwrap([outer, inner], hidden=0.5)
        self.assertEqual({i["scale"] for i in islands(inner)}, {0.5})
        self.assertEqual(sorted(i["scale"] for i in islands(outer)), [0.5] * 6 + [1] * 6)
        s3d.material(outer, "glass")
        s3d.unwrap([outer, inner], hidden=0.5)
        self.assertEqual({i["scale"] for i in islands(inner)}, {1})

    def test_by_build_a_cylinder_is_a_strip_and_two_discs_at_one_scale(self):
        ob = s3d.unwrap(s3d.cylinder("can", 40, 60), by="build")
        self.assertEqual(kinds(ob), ["flat", "flat", "strip"])
        for island in islands(ob):
            self.assertAlmostEqual(island["stretch"], 1.0, delta=0.01)
        side = json.loads(ob[uvs.REPORT])["side_mm"]
        self.assertTrue(np.allclose(scale(ob), side, rtol=0.01))

    def test_by_build_a_bumpy_wire_is_one_strip_opened_at_the_back(self):
        ob = s3d.wire("gourd", [(0, 0, 0), (0, 0, 160)], d=[(0, 0), (0.08, 60), (0.35, 110), (0.6, 70), (0.85, 85), (1, 0)])
        s3d.displace(ob, 3, 12, seed=2, step=6)
        s3d.unwrap(ob, by="build")
        self.assertEqual(kinds(ob), ["cap", "cap", "strip"])
        uv, me = corners(ob), ob.data
        self.assertTrue((uv >= 0).all() and (uv <= 1).all())
        strip = np.argmax([i["faces"] for i in islands(ob)])
        which = np.empty(len(me.polygons), np.int32)
        me.attributes[".s3d_island"].data.foreach_get("value", which)
        loops = [l for p in me.polygons if which[p.index] == strip for l in p.loop_indices]
        u = uv[loops, 0]
        ends = [loops[i] for i in (int(np.argmin(u)), int(np.argmax(u)))]       # the two edges of the cut
        for l in ends:
            self.assertGreater(me.vertices[me.loops[l].vertex_index].co.y, 0)    # on the back, looking +Y

    def test_by_build_a_hollow_tube_lays_its_two_walls_apart(self):
        ob = s3d.unwrap(s3d.revolve("tube", [(10, 0), (20, 0), (20, 24), (10, 24)]), by="build")
        self.assertEqual(kinds(ob).count("strip"), 2)
        self.assertEqual(overlap(ob), (0, 0))

    def test_by_build_a_closed_wire_is_cut_where_it_closes(self):
        path = [(30 * math.cos(2 * math.pi * k / 24), 30 * math.sin(2 * math.pi * k / 24), 0) for k in range(24)]
        ring = s3d.unwrap(s3d.wire("loop", path, d=8, closed=True), by="build")
        bumpy = s3d.displace(s3d.wire("bumpy", path, d=8, closed=True), 1, 6, seed=2)
        s3d.unwrap(bumpy, by="build")
        for ob in (ring, bumpy):
            self.assertEqual(kinds(ob), ["strip"])
            self.assertEqual(overlap(ob), (0, 0))
            self.assertLess(islands(ob)[0]["p95"], 2.5)

    def test_by_build_a_profile_that_comes_back_lies_once(self):
        lip = [(18 + 2 * math.cos(a), 30 + 2 * math.sin(a)) for a in np.linspace(0, math.pi, 9)]
        cup = s3d.revolve("cup", [(0, 0), (20, 0), (20, 30)] + lip[1:] + [(16, 3), (0, 3)])
        torus = s3d.revolve("torus", [(30 + 8 * math.cos(a), 8 * math.sin(a))
                                      for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)])
        for ob in (cup, torus):
            s3d.unwrap(ob, by="build")
            self.assertEqual(kinds(ob).count("strip"), 2)
            self.assertEqual(overlap(ob), (0, 0))
            self.assertLess(max(i["p95"] for i in islands(ob)), 2)

    def test_by_build_leaves_parts_without_a_record_to_the_shape(self):
        built = s3d.unwrap(s3d.box("b", 10, 20, 30), by="build")
        shaped = s3d.unwrap(s3d.box("c", 10, 20, 30))
        self.assertEqual(kinds(built), kinds(shaped))

    def test_a_part_without_faces_is_left_out_with_a_warning(self):
        gone = s3d.intersect(s3d.box("a", 10, 10, 10), s3d.at(s3d.box("b", 10, 10, 10), x=50))
        for by in ("shape", "build"):
            keep = s3d.box(f"keep_{by}", 10, 10, 10)
            with self.assertWarnsRegex(UserWarning, "unwrap: 'a' has no faces; left without UVs"):
                s3d.unwrap(s3d.group(f"g_{by}", gone, keep), by=by)
            self.assertEqual(kinds(keep), kinds(s3d.unwrap(s3d.box(f"ref_{by}", 10, 10, 10))))
        with self.assertWarnsRegex(UserWarning, "no faces"):
            self.assertIs(s3d.unwrap(gone), gone)

    def test_arguments(self):
        ob = s3d.box("b", 10, 10, 10)
        with self.assertRaisesRegex(ValueError, "by="):
            s3d.unwrap(ob, by="path")
        with self.assertRaisesRegex(ValueError, "seam="):
            s3d.unwrap(ob, seam="back")
        with self.assertRaisesRegex(ValueError, "margin="):
            s3d.unwrap(ob, margin=2)
        with self.assertRaisesRegex(ValueError, "hidden="):
            s3d.unwrap(ob, hidden=0)
        with self.assertRaisesRegex(TypeError, "a part, a group"):
            s3d.unwrap([])


if __name__ == "__main__":
    unittest.main()
