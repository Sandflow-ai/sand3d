"""Retained voids, placement, contact and dense boolean operands."""

import inspect
import unittest
import warnings
import bpy
import bmesh
import numpy as np
import sand3d as s3d
from mathutils import Matrix
from sand3d import _core
from sand3d.edit import strict


def vessel(name="vessel"):
    return s3d.revolve(name, s3d.poly([(0, 0), (12, 0), (16, 30), (14, 30), (10, 3), (0, 3)]))


def terrain(two=False, size=5, step=None):
    ground = s3d.box("terrain", 100, 80, 20)

    def height(x, y, z):
        dip = np.exp(-((x - 22 if two else x) ** 2 + y * y) / 180)
        if two:
            dip += np.exp(-((x + 22) ** 2 + y * y) / 180)
        return -dip * np.clip(z / 20, 0, 1)

    return s3d.displace(ground, 12, size, noise=height, direction="+Z", step=step)


def volume(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    result = bm.calc_volume(signed=True)
    bm.free()
    return result


class Fill(unittest.TestCase):
    def setUp(self):
        s3d.empty_scene()
        s3d.units("mm")
        s3d.facets(64)

    def closed(self, ob):
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        self.assertTrue(all(e.is_manifold for e in bm.edges))
        self.assertGreater(bm.calc_volume(signed=True), 0)
        bm.free()

    def test_glass_contact(self):
        glass = vessel()
        exact = s3d.fill("contact", glass, 22, clearance=0)
        overlap = s3d.fill("overlap", glass, 22)
        self.closed(exact)
        self.closed(overlap)
        self.assertGreater(volume(overlap), volume(exact))
        self.assertAlmostEqual(overlap.face("top").origin.z, 22, places=4)
        self.assertEqual(len(glass.data.vertices), len(vessel("other").data.vertices))
        gap = s3d.fill("gap", glass, 22, clearance=0.1)
        self.assertLess(volume(gap), volume(exact))

    def test_clearance_collapses_or_inverts_pocket(self):
        cup = s3d.box("cup", 10, 10, 10)
        s3d.cut(cup, s3d.at(s3d.box("cavity", 4, 4, 10), z=2))
        near = s3d.fill("near", cup, 8, clearance=1.9)
        self.closed(near)
        self.assertAlmostEqual(volume(near), (4 - 2 * 1.9)**2 * (6 - 1.9), places=5)
        for clearance in (2, 3, 6, 1e40):
            with self.subTest(clearance=clearance), strict(False), warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                line = inspect.currentframe().f_lineno + 1
                water = s3d.fill("water", cup, 8, clearance=clearance)
                self.assertEqual(len(caught), 1)
                self.assertEqual(caught[0].category.__name__, "InvalidFillClearance")
                self.assertEqual(caught[0].filename, __file__)
                self.assertEqual(caught[0].lineno, line)
                self.closed(water)
                self.assertAlmostEqual(volume(water), 96)
                self.assertAlmostEqual(water.face("top").origin.z, 8)

        with strict(), self.assertRaisesRegex(ValueError, "clearance"):
            s3d.fill("water", cup, 8, clearance=3)

    def test_clearance_collapses_a_concave_pockets_neck(self):
        outline = s3d.poly([
            (-8, -4), (-3, -4), (-3, -1), (3, -1), (3, -4), (8, -4),
            (8, 4), (3, 4), (3, 1), (-3, 1), (-3, 4), (-8, 4),
        ])
        cup = s3d.box("cup", 20, 12, 10)
        s3d.cut(cup, s3d.at(s3d.extrude("cavity", outline, 10), z=2))
        exact = s3d.fill("exact", cup, 8, clearance=0)
        near = s3d.fill("near", cup, 8, clearance=0.9)
        self.assertLess(volume(near), volume(exact))
        for clearance in (1, 1.1):
            with self.subTest(clearance=clearance), strict(False), self.assertWarnsRegex(UserWarning, "clearance"):
                water = s3d.fill("water", cup, 8, clearance=clearance)
                self.assertAlmostEqual(volume(water), volume(exact))

    def test_clearance_crosses_submerged_obstacle(self):
        cup = s3d.shell(s3d.box("cup", 30, 30, 30), 2, open="top")
        stone = s3d.at(s3d.box("stone", 4, 4, 4), x=10, z=5)
        level = s3d.Frame((0, 0, 20))
        exact = s3d.fill("exact", [cup, stone], level, clearance=0)
        for clearance in (0.5, 0.6):
            with self.subTest(clearance=clearance), strict(False), self.assertWarnsRegex(UserWarning, "clearance"):
                water = s3d.fill("water", [cup, stone], level, clearance=clearance)
                self.closed(water)
                self.assertAlmostEqual(volume(water), volume(exact))

    def test_mug_handle(self):
        mug = vessel()
        expected = volume(s3d.fill("reference", mug, 22, 0))
        handle = s3d.at(s3d.torus("handle", 18, 4), x=24, z=14, rx=90)
        mug = s3d.group("mug", mug, handle)
        water = s3d.fill("drink", mug, 22, 0)
        self.closed(water)
        self.assertAlmostEqual(volume(water), expected, delta=0.01)

    def test_bottle(self):
        bottle = s3d.revolve(
            "bottle",
            s3d.poly(
                [(0, 0), (14, 0), (14, 30), (2, 40), (2, 45), (1, 45), (1, 40), (12, 29), (12, 2), (0, 2)]
            ),
        )
        self.closed(s3d.fill("contents", bottle, 43))

    def test_dense_terrain(self):
        s3d.facets("auto")
        ground = terrain(size=4, step=1)
        ground.data.calc_loop_triangles()
        self.assertGreater(len(ground.data.loop_triangles), 40000)
        self.closed(s3d.fill("pond", ground, 16))

    def test_two_depressions(self):
        water = s3d.fill("ponds", terrain(True), 16, 0)
        self.closed(water)
        bm = bmesh.new()
        bm.from_mesh(water.data)
        pending = set(bm.verts)
        count = 0
        while pending:
            stack = [pending.pop()]
            count += 1
            while stack:
                v = stack.pop()
                for e in v.link_edges:
                    w = e.other_vert(v)
                    if w in pending:
                        pending.remove(w)
                        stack.append(w)
        bm.free()
        self.assertEqual(count, 2)

    def test_pavers_and_bed(self):
        bed = s3d.shell(s3d.box("bed", 100, 80, 12), 2, open="top")
        stones = s3d.at(s3d.box("paver", 16, 15, 12), on=s3d.grid(5, 4, 18, 18), z=2)
        paved = s3d.group("paved", bed, stones)
        self.closed(s3d.fill("puddle", paved, 6))

    def test_inclined_and_parented(self):
        channel = s3d.shell(s3d.box("channel", 100, 20, 20), 2, open="top")
        parent = s3d.at(s3d.group("parent", channel), x=100, ry=12)
        f = s3d.local(channel, z=10, ry=4)
        water = s3d.fill("river", channel, f, 0)
        self.closed(water)
        expected = _core.world(channel) @ f._in_part()
        heights = [v.co.z for v in water.data.vertices]
        self.assertAlmostEqual(min(heights), 0, places=4)  # it stands on its own Z = 0
        surface = _core.world(water) @ Matrix.Translation((0, 0, max(heights)))
        self.assertLess((surface.translation - expected.translation).length, 1e-4)
        for got, want in zip(surface.to_3x3(), expected.to_3x3()):
            self.assertLess((got - want).length, 1e-6)
        top = water.face("top")
        self.assertLess((top.matrix.col[2].xyz - expected.col[2].xyz).length, 1e-6)

    def test_other_materials(self):
        for name, kind in (("pot", "soil"), ("tray", "sand"), ("form", "concrete")):
            container = s3d.shell(s3d.box(name, 30, 20, 25), 2, open="top")
            contents = s3d.fill(kind, container, 18)
            s3d.material(contents, kind)
            self.closed(contents)

    def test_errors_and_no_leaked_objects(self):

        glass = vessel()
        for level in (-1, 1, 35):
            with strict():
                before = set(bpy.data.objects)
                with self.assertRaisesRegex(ValueError, "fill:"):
                    s3d.fill("empty", glass, level)
                self.assertEqual(before, set(bpy.data.objects))
            with strict(False), warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                line = inspect.currentframe().f_lineno + 1
                empty = s3d.fill("empty", glass, level)
                self.assertEqual(len(caught), 1)
                self.assertEqual(caught[0].category.__name__, "EmptyFill")
                self.assertEqual((caught[0].filename, caught[0].lineno), (__file__, line))
                self.assertEqual(len(empty.data.vertices), 0)
                self.assertEqual(len(empty.data.polygons), 0)
                s3d.delete(empty)
        with self.assertRaisesRegex(TypeError, "Frame"):
            s3d.fill("ambiguous", [glass], 20)
        s3d.hole(glass, 2, on=s3d.local(glass), depth=5)
        with strict(), self.assertRaisesRegex(ValueError, "leak|retained"):
            s3d.fill("leaking", glass, 20)
        with strict(False), self.assertWarnsRegex(UserWarning, "leak|retained"):
            leaking = s3d.fill("leaking", glass, 20)
            self.assertEqual(len(leaking.data.polygons), 0)

    def test_open_part_is_named_and_located(self):
        tray = s3d.shell(s3d.box("tray", 40, 30, 20), 2, open="top")
        bm = bmesh.new()
        bm.from_mesh(tray.data)
        bm.faces.ensure_lookup_table()
        lowest = min(bm.faces, key=lambda f: f.calc_center_median().z)
        bmesh.ops.delete(bm, geom=[lowest], context="FACES_ONLY")
        bm.to_mesh(tray.data)
        bm.free()
        with self.assertRaisesRegex(ValueError, r"'tray' is not a closed solid: \d+ open edges?, in its own frame at x "):
            s3d.fill("water", tray, 12)

    def test_submerged_obstacles(self):
        cup = s3d.shell(s3d.box("cup", 30, 30, 30), 2, open="top")
        stone = s3d.at(s3d.box("stone", 4, 4, 4), z=5)
        outside = s3d.at(s3d.box("outside", 4, 4, 4), x=50, z=5)
        exact = s3d.fill("plain", cup, 20, 0)
        water = s3d.fill("with_stone", [cup, stone, outside], s3d.Frame((0, 0, 20)), 0)
        self.assertAlmostEqual(volume(exact) - volume(water), 64, places=3)

    def test_units(self):
        s3d.empty_scene()
        s3d.units("m")
        cup = s3d.shell(s3d.box("cup", 0.03, 0.03, 0.03), 0.002, open="top")
        water = s3d.fill("water", cup, 0.02)
        self.assertAlmostEqual(max(v.co.x for v in water.data.vertices), 0.01304, places=6)

    def test_sealed_cavity(self):
        sealed = s3d.shell(s3d.box("sealed", 20, 20, 20), 2)
        contents = s3d.fill("inside", sealed, 30, 0)
        self.closed(contents)
        self.assertAlmostEqual(volume(contents), 16**3, places=3)

    def test_partial_leak_and_assembly(self):
        good = s3d.shell(s3d.box("good", 20, 20, 20), 2, open="top")
        bad = s3d.at(s3d.tube("leaking", 20, 16, 20), x=40)
        assembly = s3d.assembly("pair", good, bad)
        contents = s3d.fill("retained", assembly, 15, 0)
        self.assertAlmostEqual(volume(contents), 16 * 16 * 13, places=3)

    def test_hollow_submerged_obstacle(self):
        cup = s3d.shell(s3d.box("cup", 30, 30, 30), 2, open="top")
        obstacle = s3d.at(s3d.shell(s3d.box("hollow", 4, 4, 4), 0.5), z=5)
        plain = s3d.fill("plain", cup, 20, 0)
        filled = s3d.fill("filled", [cup, obstacle], s3d.Frame((0, 0, 20)), 0)
        self.assertAlmostEqual(volume(plain) - volume(filled), 64 - 27, places=3)

    def test_displaced_reef_basin_with_channel_and_blocks(self):
        """A displaced limestone basin cut by a filleted channel and pool, with reef blocks
        embedded into the rim, left non-manifold seams under EXACT in bpy 5.2 (#54)."""
        s3d.empty_scene()
        s3d.units("m")
        s3d.facets(10, smooth=False)
        crop = [(-0.5, -0.3), (-0.4, -0.47), (-0.16, -0.5), (0.12, -0.46), (0.36, -0.5),
                (0.48, -0.3), (0.5, 0.12), (0.37, 0.44), (0.04, 0.5), (-0.23, 0.45), (-0.48, 0.31)]
        ground = s3d.extrude("ground", s3d.poly([(x * 132, y * 116) for x, y in crop]), 32)
        s3d.displace(ground, 1.3, 19, seed=3, faces="side", step=8)
        s3d.displace(
            ground, 5.0, 25,
            noise=lambda x, y, z: np.clip(
                -0.48 - 0.18 * np.exp(-((np.sqrt((x / 1.08) ** 2 + y * y) - 33) / 13) ** 2)
                + 0.42 * s3d.noise(x / 25, y / 25, z * 0, seed=2), -1, 1),
            direction="+Z", faces="top", step=5.5,
        )
        for seed, d, z0, x0, y0, tap in ((3, 61, 26, 0.0, 0.0, -4), (4, 52, 17, 1.0, 0.5, -4), (5, 42, 5, -0.8, 1.0, -3)):
            ring = s3d.ring(17, d / 2).jitter(x=2.4, y=2.4, seed=seed)
            mouth = s3d.poly([(f.origin.x, f.origin.y * 0.94) for f in ring])
            top = 39 if z0 == 26 else 28
            s3d.cut(ground, s3d.at(s3d.extrude("drop", mouth, top - z0, taper=tap), x=x0, y=y0, z=z0))
        channel = s3d.at(s3d.wire("channel", [(-13, -26, 0), (-19, -37, 0), (-30, -41, 0)], 5.1, fillet=6), z=29.6)
        pool = s3d.at(s3d.scale(s3d.sphere("pool", 11), (1, 0.8, 0.48)), x=-30, y=-41, z=29.6)
        s3d.cut(ground, [channel, pool])
        block = s3d.at(
            s3d.loft("block", s3d.station(0, 4.5, 3, n=3), s3d.station(1.7, 2.0, 1.7, x=0.5, n=3)),
            x=14.6, y=-43.6, z=30.6,
        )
        water = s3d.fill("water", s3d.group("terrain", ground, block), 31)
        self.closed(water)

    def test_displaced_scalloped_bowl(self):
        """A shelled, filleted bowl displaced twice retained no fill under bpy 5.2 (#54),
        and bevel clamping in metre units left duplicate sliver triangles for displace."""
        for unit, facet_count in (("mm", "auto"), ("m", 10)):
            with self.subTest(unit=unit, facets=facet_count):
                s3d.empty_scene()
                s3d.units(unit)
                s3d.facets(facet_count)
                scale = 0.001 if unit == "m" else 1.0
                r, h, wall, lip = 345 * scale, 155 * scale, 25 * scale, 5 * scale
                outside = [(0, 0), (r * 0.27, 3 * scale), (r * 0.51, h * 0.15),
                           (r * 0.75, h * 0.45), (r * 0.94, h * 0.81), (r, h)]
                bowl = s3d.revolve("basin", s3d.poly([s3d.spline(outside, tangents=((1, 0), (0.5, 1))), (0, h)]))
                bowl = s3d.shell(bowl, wall, open="top")
                bowl = s3d.fillet(bowl, lip)
                bowl = s3d.displace(
                    bowl, amount=8 * scale, size=65 * scale,
                    noise=lambda x, y, z: np.clip((np.sqrt(x * x + y * y) / r - 0.67) / 0.33, 0, 1) ** 2
                    * np.cos(10 * np.arctan2(y, x)),
                    direction="+Z", step=12 * scale,
                )
                grain = 24 * scale
                bowl = s3d.displace(
                    bowl, amount=4.5 * scale, size=grain,
                    noise=lambda x, y, z: -np.clip((s3d.noise(x / grain, y / grain, z / grain, seed=31) + 0.12) * 2, 0, 1),
                    step=10 * scale,
                )
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    water = s3d.fill("pool", bowl, 113 * scale)
                self.closed(water)
