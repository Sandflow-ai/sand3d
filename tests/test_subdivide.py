"""Catmull-Clark subdivision: topology, open rims, face inheritance, budget and determinism."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import bpy  # noqa: F401
import bmesh
import numpy as np

import sand3d as s3d
from sand3d import _core, materials


class Subdivide(unittest.TestCase):
    def setUp(self):
        s3d.empty_scene()
        s3d.units("mm")
        s3d.facets(24)

    def test_box_counts_concavity_and_facets_independence(self):
        s3d.facets(8, smooth=False)
        lobe_a = s3d.box("lobe_a", w=18, d=10, h=42)
        self.assertIs(s3d.subdivide(lobe_a, levels=2), lobe_a)
        self.assertEqual(len(lobe_a.data.vertices), 98)
        self.assertEqual(len(lobe_a.data.polygons), 96)
        self.assertFalse(any(p.use_smooth for p in lobe_a.data.polygons))
        coords_a = [tuple(v.co) for v in lobe_a.data.vertices]
        s3d.smooth(lobe_a, angle=180)
        self.assertTrue(all(p.use_smooth for p in lobe_a.data.polygons))

        s3d.empty_scene()
        s3d.facets(64, smooth=True)
        lobe_b = s3d.box("lobe_b", w=18, d=10, h=42)
        s3d.subdivide(lobe_b, levels=2)
        self.assertEqual(len(lobe_b.data.vertices), 98)
        self.assertEqual(len(lobe_b.data.polygons), 96)
        self.assertEqual(coords_a, [tuple(v.co) for v in lobe_b.data.vertices])

        # Concave L-cage stays concave after subdivision, unlike a convex hull.
        arch = s3d.extrude("arch", s3d.poly([(0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30)]), 12)
        s3d.subdivide(arch, levels=2)
        bm = bmesh.new()
        bm.from_mesh(arch.data)
        self.assertTrue(all(e.is_manifold and e.is_contiguous for e in bm.edges))
        sub_vol = bm.calc_volume(signed=True)
        bm.free()
        hull = s3d.hull("convex", [tuple(v.co) for v in arch.data.vertices])
        bm_h = bmesh.new()
        bm_h.from_mesh(hull.data)
        hull_vol = bm_h.calc_volume(signed=True)
        bm_h.free()
        self.assertLess(sub_vol, hull_vol * 0.85)

    def test_ngon_first_pass_and_level_zero_noop(self):
        prism = s3d.extrude("prism", s3d.polygon(5, 20), 15)
        before_co = [tuple(v.co) for v in prism.data.vertices]
        before_polys = [tuple(p.vertices) for p in prism.data.polygons]
        self.assertIs(s3d.subdivide(prism, levels=0), prism)
        self.assertEqual([tuple(v.co) for v in prism.data.vertices], before_co)
        self.assertEqual([tuple(p.vertices) for p in prism.data.polygons], before_polys)

        # 5 sides (quads) + 2 pentagons: level 1 -> 5*4 + 2*5 = 30 quads; level 2 -> 30*4 = 120 quads.
        s3d.subdivide(prism, levels=1)
        self.assertEqual(len(prism.data.polygons), 30)
        self.assertTrue(all(len(p.vertices) == 4 for p in prism.data.polygons))
        s3d.subdivide(prism, levels=1)
        self.assertEqual(len(prism.data.polygons), 120)

    def test_open_rim_stays_open_and_pins_single_face_corners(self):
        mesh = bpy.data.meshes.new("sheet")
        mesh.from_pydata([(0, 0, 0), (20, 0, 0), (20, 10, 0), (0, 10, 0)], [], [(0, 1, 2, 3)])
        sheet = _core.new_mesh_object("sheet", mesh)
        sheet[_core.NAME] = "sheet"
        s3d.subdivide(sheet, levels=2)
        self.assertEqual(len(sheet.data.polygons), 16)
        self.assertEqual(len(sheet.data.vertices), 25)
        bm = bmesh.new()
        bm.from_mesh(sheet.data)
        boundary = [e for e in bm.edges if len(e.link_faces) == 1]
        self.assertEqual(len(boundary), 16)
        bm.free()
        coords = {tuple(round(c, 5) for c in v.co) for v in sheet.data.vertices}
        for corner in ((0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (20.0, 10.0, 0.0), (0.0, 10.0, 0.0)):
            self.assertIn(corner, coords)

        # Two-quad strip: outer single-face corners stay pinned while shared 2-face boundary vertices smooth.
        strip_me = bpy.data.meshes.new("strip")
        strip_me.from_pydata(
            [(0, 0, 0), (10, 4, 0), (20, 0, 0), (0, 10, 0), (10, 14, 0), (20, 10, 0)],
            [],
            [(0, 1, 4, 3), (1, 2, 5, 4)],
        )
        strip = _core.new_mesh_object("strip", strip_me)
        strip[_core.NAME] = "strip"
        s3d.subdivide(strip, levels=1)
        strip_coords = {tuple(round(c, 5) for c in v.co) for v in strip.data.vertices}
        for corner in ((0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (0.0, 10.0, 0.0), (20.0, 10.0, 0.0)):
            self.assertIn(corner, strip_coords)
        self.assertNotIn((10.0, 4.0, 0.0), strip_coords)

    def test_groups_assemblies_and_own_frame_independence(self):
        a = s3d.at(s3d.box("a", 12, 10, 8), x=40, ry=25)
        b = s3d.at(s3d.box("b", 8, 8, 16), y=-30, rx=15)
        ref_a = s3d.subdivide(s3d.box("ref_a", 12, 10, 8), levels=1)
        grp = s3d.group("grp", a)
        asm = s3d.assembly("asm", grp, b)
        world_a = _core.world(a).copy()
        self.assertIs(s3d.subdivide(asm, levels=1), asm)
        self.assertEqual(_core.world(a), world_a)
        self.assertEqual([tuple(v.co) for v in a.data.vertices], [tuple(v.co) for v in ref_a.data.vertices])
        self.assertEqual(len(b.data.polygons), 24)

        # Follow with displace(..., step=0) on subdivided vertices.
        s3d.displace(a, amount=0.6, size=4, seed=5, step=0)
        self.assertEqual(len(a.data.vertices), len(ref_a.data.vertices))

    def test_parent_face_material_baked_color_and_color_function(self):
        cube = s3d.box("cube", 20, 20, 20)
        m0 = bpy.data.materials.new("slot0")
        m1 = bpy.data.materials.new("slot1")
        cube.data.materials.append(m0)
        cube.data.materials.append(m1)
        for i, p in enumerate(cube.data.polygons):
            p.material_index = i % 2
        palette = [(i / 6.0, 0.2, 1.0 - i / 6.0, 1.0) for i in range(6)]
        materials.put_colors(cube.data, palette)

        s3d.subdivide(cube, levels=1)
        self.assertEqual(len(cube.data.polygons), 24)
        self.assertEqual(list(cube.data.materials), [m0, m1])
        self.assertEqual(sum(p.material_index == 0 for p in cube.data.polygons), 12)
        self.assertEqual(sum(p.material_index == 1 for p in cube.data.polygons), 12)
        ca = cube.data.color_attributes[materials.COLOR_ATTRIBUTE]
        distinct = set()
        for poly in cube.data.polygons:
            loop_cols = {tuple(round(c, 5) for c in ca.data[li].color) for li in poly.loop_indices}
            self.assertEqual(len(loop_cols), 1)
            distinct |= loop_cols
        self.assertEqual(len(distinct), 6)

        # Dynamic colour callable evaluates at the new subdivided face centres on export.
        lobe = s3d.box("lobe", 16, 16, 32)
        seen_counts = []

        def gradient(x, y, z):
            seen_counts.append(len(np.atleast_1d(z)))
            return np.column_stack((np.clip(z / 32, 0, 1), np.zeros_like(z), 1 - np.clip(z / 32, 0, 1)))

        s3d.material(lobe, "plastic", color=gradient)
        s3d.subdivide(lobe, levels=2)
        with tempfile.TemporaryDirectory() as tmp:
            s3d.export(lobe, Path(tmp) / "lobe.glb")
        self.assertIn(96, seen_counts)

    def test_validation_loose_nonmanifold_and_budget(self):
        b = s3d.box("b", 10, 10, 10)
        for bad in (-1, 5, 1.5, True, "2", None):
            with self.subTest(levels=bad), self.assertRaisesRegex(ValueError, "levels is an integer from 0 to 4"):
                s3d.subdivide(b, levels=bad)

        # Loose vertex and loose edge rejected.
        bm = bmesh.new()
        bm.from_mesh(b.data)
        bm.verts.new((50, 50, 50))
        bm.to_mesh(b.data)
        bm.free()
        with self.assertRaisesRegex(ValueError, "loose geometry"):
            s3d.subdivide(b, levels=1)

        # Non-manifold T-junction (>2 faces sharing an edge) rejected.
        t_me = bpy.data.meshes.new("tjunc")
        t_me.from_pydata(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0), (0, 0, 10), (10, 0, 10)],
            [],
            [(0, 1, 2, 3), (0, 1, 5, 4), (1, 0, 4, 5)],
        )
        tj = _core.new_mesh_object("tjunc", t_me)
        tj[_core.NAME] = "tjunc"
        with self.assertRaisesRegex(ValueError, "non-manifold"):
            s3d.subdivide(tj, levels=1)

        # 500,000 output-face budget checked across the entire call BEFORE mutating any part.
        s3d.empty_scene()
        small = s3d.box("small", 10, 10, 10)
        # 2000 quads at levels=4 -> 2000 * 256 = 512,000 > 500,000.
        dense = s3d.cylinder("dense", 40, 40)
        s3d.subdivide(dense, levels=2)  # ~1500+ faces
        s3d.subdivide(dense, levels=1)  # ~6000+ faces
        before_small = len(small.data.polygons)
        before_dense = len(dense.data.polygons)
        with self.assertRaisesRegex(ValueError, "500,000"):
            s3d.subdivide([small, dense], levels=4)
        self.assertEqual(len(small.data.polygons), before_small)
        self.assertEqual(len(dense.data.polygons), before_dense)

    def test_two_fresh_processes_agree(self):
        root = Path(s3d.__file__).resolve().parents[2]
        code = (
            "import os, sys, sand3d as s3d\n"
            "sys.path.insert(0, 'tests')\n"
            "from harness import digest\n"
            "lobe = s3d.box('lobe', w=18, d=10, h=42)\n"
            "s3d.fillet(lobe, 2, edges='top')\n"
            "s3d.subdivide(lobe, levels=2)\n"
            "s3d.smooth(lobe, angle=180)\n"
            "tray = s3d.shell(s3d.extrude('tray', s3d.polygon(5, 24), 14), 2, open='top')\n"
            "s3d.subdivide(tray, levels=2)\n"
            "print(digest([lobe, tray]), flush=True)\n"
            "os._exit(0)\n"
        )
        runs = [
            subprocess.run(
                [sys.executable, "-c", code],
                cwd=root,
                env={**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONHASHSEED": seed},
                capture_output=True,
                text=True,
                check=True,
                timeout=120,
            ).stdout.strip()
            for seed in ("11", "37")
        ]
        self.assertEqual(runs[0], runs[1])


if __name__ == "__main__":
    unittest.main()
