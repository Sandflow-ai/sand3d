"""Opt-in fast join (MANIFOLD solver): speed on coplanar solids, names, fallbacks, determinism."""
import math
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import bpy  # noqa: F401 — before bmesh, which bpy provides
import bmesh

import sand3d as s3d
import sand3d.edit as edit_mod
from test_regressions import manifold
from test_solids import closed_volume, edges, length

PETALS = ((-700, -400, 20), (-300, -250, -30), (150, -450, 10), (550, -200, 40), (-550, 100, -20), (-100, 200, 30),
          (350, 250, -15), (750, 300, 25), (-200, 600, 10), (300, 650, -35), (0, -650, 0), (-850, 450, 60),
          (-643, -143, 50), (143, -71, -60), (786, 143, 10), (-500, 571, -40), (214, 643, 70), (-71, -571, -20),
          (500, -714, 35))
FANS = ((780, 420, 30), (-860, -80, 190), (480, -620, -45), (-640, 520, 130), (900, -150, -10))
SPACING, THICK = 0.7, 6


def build_rug(*, fast=True):
    petals = [s3d.at(s3d.extrude("rug", s3d.ellipse(420, 230), THICK), x=SPACING * x, y=SPACING * y, rz=rz)
              for x, y, rz in PETALS]
    fringe = [s3d.at(s3d.extrude("fringe", s3d.slot(360, 20), THICK),
                     x=SPACING * x + 150 * math.cos(math.radians(a + s)),
                     y=SPACING * y + 150 * math.sin(math.radians(a + s)), rz=a + s)
              for x, y, a in FANS for s in (-24, -14, -5, 5, 14, 24)]
    return s3d.join(*petals, *fringe, fast=fast)


class FastJoin(unittest.TestCase):

    def setUp(self):
        s3d.empty_scene()

    def test_rug_joins_fast_closed_and_named(self):
        """Forty-nine coplanar flat pieces join in about a second, closed and with their names."""
        start = time.perf_counter()
        ob = build_rug(fast=True)
        elapsed = time.perf_counter() - start
        closed, vol = closed_volume(ob)
        self.assertTrue(closed, "rug is not closed")
        self.assertTrue(manifold(ob), "rug is not manifold")
        self.assertAlmostEqual(vol, 7_549_017, delta=1000)
        for name in ("top", "bottom", "cut", "rug", "rug.top", "rug.bottom", "fringe", "fringe.top", "fringe.bottom"):
            self.assertGreater(edges(ob, name), 0, f"missing edge name {name!r}")
        self.assertGreater(length(ob, "top"), 0)
        self.assertLess(elapsed, 10.0, f"fast join of the rug took {elapsed:.2f} s")

    def test_named_chamfer_after_fast_join(self):
        """A named chamfer after a fast join works on both Blenders (case:materials rail.top)."""
        top = s3d.at(s3d.box("top", 100, 60, 4), z=68)
        s3d.hole(top, 10, on=(30, 0))
        rail = s3d.at(s3d.box("rail", 80, 4, 6), z=64)
        s3d.join(top, rail, fast=True)
        closed, before_vol = closed_volume(top)
        self.assertTrue(closed)
        self.assertTrue(manifold(top))
        self.assertGreater(edges(top, "rail.top"), 0)
        self.assertGreater(edges(top, "rail"), 0)
        s3d.chamfer(top, 0.5, edges="rail.top")
        closed_after, after_vol = closed_volume(top)
        self.assertTrue(closed_after)
        self.assertTrue(manifold(top))
        self.assertLess(after_vol, before_vol)

    def test_fast_join_is_deterministic_in_two_fresh_processes(self):
        """`join(..., fast=True)` gives the same mesh in two fresh processes."""
        root = Path(s3d.__file__).resolve().parents[2]
        code = (
            "import os, sys, sand3d as s3d\n"
            "sys.path.insert(0, 'tests')\n"
            "from harness import digest\n"
            "from test_fast_join import build_rug\n"
            "rug = build_rug(fast=True)\n"
            "top = s3d.at(s3d.box('top', 100, 60, 4), z=68)\n"
            "s3d.hole(top, 10, on=(30, 0))\n"
            "s3d.join(top, s3d.at(s3d.box('rail', 80, 4, 6), z=64), fast=True)\n"
            "s3d.chamfer(top, 0.5, edges='rail.top')\n"
            "print(digest(None), flush=True)\n"
            "os._exit(0)\n"
        )
        runs = [
            subprocess.run(
                [sys.executable, "-c", code], cwd=root,
                env={**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONHASHSEED": seed},
                capture_output=True, text=True, check=True, timeout=120,
            ).stdout.strip()
            for seed in ("11", "37")
        ]
        self.assertTrue(runs[0])
        self.assertEqual(runs[0], runs[1])

    def test_fast_join_falls_back_on_merged_operand(self):
        """A MERGED operand bypasses MANIFOLD and falls back cleanly to EXACT."""
        merged = s3d.merge(s3d.box("a", 10, 10, 10), s3d.at(s3d.box("b", 10, 10, 10), x=5))
        other = s3d.at(s3d.box("c", 10, 10, 10), x=10)
        with mock.patch.object(edit_mod, "_solve_manifold", wraps=edit_mod._solve_manifold) as spy:
            s3d.join(merged, other, fast=True)
        spy.assert_not_called()
        closed, vol = closed_volume(merged)
        self.assertTrue(closed)
        self.assertAlmostEqual(vol, 2000, delta=1e-4)

    def test_fast_join_falls_back_on_open_operand(self):
        """An open operand bypasses MANIFOLD and falls back to EXACT."""
        plate = s3d.box("plate", 20, 20, 4)
        open_box = s3d.at(s3d.box("cap", 10, 10, 4), z=2)
        bm = bmesh.new()
        bm.from_mesh(open_box.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES_ONLY")
        bm.to_mesh(open_box.data)
        bm.free()
        with mock.patch.object(edit_mod, "_solve_manifold", wraps=edit_mod._solve_manifold) as spy:
            s3d.join(plate, open_box, fast=True)
        spy.assert_not_called()
        self.assertGreater(len(plate.data.polygons), 0)

    def test_fast_join_falls_back_when_manifold_check_fails(self):
        """When MANIFOLD fails its checks, `join(..., fast=True)` falls back to EXACT once."""
        a = s3d.box("a", 20, 20, 10)
        b = s3d.at(s3d.box("b", 10, 10, 10), x=10)
        with mock.patch.object(edit_mod, "_solve_manifold", return_value=(None, None)) as spy:
            s3d.join(a, b, fast=True)
        self.assertEqual(spy.call_count, 1)
        closed, vol = closed_volume(a)
        self.assertTrue(closed)
        self.assertAlmostEqual(vol, 4500, delta=1e-4)

    def test_fast_argument_validation_and_no_others(self):
        a = s3d.box("a", 10, 10, 10)
        self.assertIs(s3d.join(a, fast=True), a)
        for bad in ("yes", 1, None):
            with self.subTest(fast=bad):
                with self.assertRaisesRegex(ValueError, "join: fast is True or False"):
                    s3d.join(a, fast=bad)
        with self.assertRaises(TypeError):
            s3d.cut(a, s3d.box("b", 4, 4, 4), fast=True)
        with self.assertRaises(TypeError):
            s3d.intersect(a, s3d.box("c", 4, 4, 4), fast=True)


if __name__ == "__main__":
    unittest.main()
