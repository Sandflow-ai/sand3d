"""A faster unwrap lays the parts out as the slower one did: the small parts of bench_unwrap.py, against their UVs
recorded by the slower one (golden/unwrap-reference.npz). With numpy alone, each corner within a millionth of the
atlas: the same conjugate gradients. With scipy's sparse solve, within a ten-thousandth: the as-rigid-as-possible
system solved exactly where the gradients stopped at their tolerance (0.4 px of a 4096 px texture at most)."""
import unittest

import numpy as np

import bench_unwrap as bench
from sand3d import uvs


class UnwrapSpeed(unittest.TestCase):
    def check(self, sparse, within):
        reference = np.load(bench.REFERENCE)
        kept, uvs.SPARSE = uvs.SPARSE, sparse
        try:
            for name in bench.PARTS:
                with self.subTest(part=name, sparse=sparse):
                    laid = bench.laid(name, True)[0]
                    self.assertEqual(laid.shape, reference[name].shape)
                    self.assertLess(float(np.abs(laid - reference[name]).max()), within)
        finally:
            uvs.SPARSE = kept

    def test_the_parts_are_laid_as_before_with_numpy_alone(self):
        self.check(False, 1e-6)

    @unittest.skipUnless(uvs.SPARSE, "no scipy")
    def test_the_parts_are_laid_as_before_with_a_sparse_solve(self):
        self.check(True, 1e-4)


if __name__ == "__main__":
    unittest.main()
