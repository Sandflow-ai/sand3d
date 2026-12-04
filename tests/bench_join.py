"""How long `join` takes on flat pieces that share their planes: a rug cut as a cluster of petals.

    PYTHONPATH=src python tests/bench_join.py

Forty-nine flat solids of one thickness, their tops in one plane and their bottoms in another: the
case Blender's EXACT solver is slowest at. Prints the seconds, and the solid's points, faces and
volume. Exits through `os._exit`: bpy 4.5 hangs at shutdown once a boolean has run.
"""
import math
import os
import sys
import time

import bpy
import bmesh  # after bpy, which brings it

import sand3d as s3d

PETALS = ((-700, -400, 20), (-300, -250, -30), (150, -450, 10), (550, -200, 40), (-550, 100, -20), (-100, 200, 30),
          (350, 250, -15), (750, 300, 25), (-200, 600, 10), (300, 650, -35), (0, -650, 0), (-850, 450, 60),
          (-643, -143, 50), (143, -71, -60), (786, 143, 10), (-500, 571, -40), (214, 643, 70), (-71, -571, -20),
          (500, -714, 35))
FANS = ((780, 420, 30), (-860, -80, 190), (480, -620, -45), (-640, 520, 130), (900, -150, -10))
SPACING, THICK = 0.7, 6


def rug():
    petals = [s3d.at(s3d.extrude("rug", s3d.ellipse(420, 230), THICK), x=SPACING * x, y=SPACING * y, rz=rz)
              for x, y, rz in PETALS]
    fringe = [s3d.at(s3d.extrude("fringe", s3d.slot(360, 20), THICK),
                     x=SPACING * x + 150 * math.cos(math.radians(a + s)),
                     y=SPACING * y + 150 * math.sin(math.radians(a + s)), rz=a + s)
              for x, y, a in FANS for s in (-24, -14, -5, 5, 14, 24)]
    return s3d.join(*petals, *fringe)


if __name__ == "__main__":
    s3d.empty_scene()
    start = time.perf_counter()
    ob = rug()
    seconds = time.perf_counter() - start
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    closed = all(len(e.link_faces) == 2 for e in bm.edges)
    print(f"bpy {bpy.app.version_string}: join of {len(PETALS) + 6 * len(FANS)} flat solids in {seconds:.2f} s: "
          f"{len(bm.verts)} points, {len(bm.faces)} faces, {'closed' if closed else 'OPEN'}, "
          f"{bm.calc_volume():.0f} mm3")
    sys.stdout.flush()
    os._exit(0)
