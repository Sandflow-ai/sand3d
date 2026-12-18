"""cover lays a closed layer on the faces that look one way, swelling and thinning by its seed."""
import unittest

import numpy as np
import sand3d as s3d
import bmesh


def stone():
    return s3d.hull("rock", [(x, y, z) for x in (-30, 30) for y in (-25, 25) for z in (0, 40)] + [(0, 0, 55), (35, 0, 20)])


class Cover(unittest.TestCase):
    def setUp(self):
        s3d.empty_scene()

    def test_it_lies_on_the_faces_looking_its_way(self):
        rock = stone()
        snow = s3d.cover("snow", rock, 4)
        bm = bmesh.new()
        bm.from_mesh(snow.data)
        self.assertTrue(all(e.is_manifold for e in bm.edges))
        self.assertGreater(bm.calc_volume(), 0)
        bm.free()
        low = min(v.co.z for v in snow.data.vertices)
        self.assertGreater(low, 25)                                    # on top, not round the sides
        self.assertEqual(snow.matrix_basis, rock.matrix_basis)

    def test_it_thins_to_a_lip_and_swells_by_its_seed(self):
        top = s3d.box("top", 80, 80, 10)
        a = s3d.cover("a", top, 4, seed=1)
        b = s3d.cover("b", top, 4, seed=2)
        heights = lambda ob: np.array([v.co.z for v in ob.data.vertices])
        self.assertLess(heights(a).max(), 10 + 4 * 1.31)
        self.assertGreater(heights(a).max(), 10 + 4 * 0.75)
        self.assertGreater(np.abs(np.sort(heights(a)) - np.sort(heights(b))).max(), 0.1)

    def test_a_direction_and_an_angle(self):
        rock = stone()
        moss = s3d.cover("moss", rock, 2, direction="-Y", angle=40)
        self.assertLess(max(v.co.y for v in moss.data.vertices), 1)
        side = s3d.cover("side", rock, 2, direction=(1, 0, 0))
        self.assertGreater(min(v.co.x for v in side.data.vertices), 0)

    def test_arguments(self):
        box = s3d.box("box", 10, 10, 10)
        for bad in (lambda: s3d.cover("c", box, 0), lambda: s3d.cover("c", box, 1, angle=95),
                    lambda: s3d.cover("c", box, 1, direction="up"), lambda: s3d.cover("c", box, 1, direction=(0, 0, 0)),
                    lambda: s3d.cover("c", box, 1, direction=(1, 1, 1), angle=5)):
            self.assertRaises(ValueError, bad)
        self.assertRaises(TypeError, lambda: s3d.cover("c", s3d.rect(10, 10), 1))


if __name__ == "__main__":
    unittest.main()
