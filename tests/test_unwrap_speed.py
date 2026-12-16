"""A faster unwrap lays the parts out as the slower one did: the small parts of bench_unwrap.py, against their UVs
recorded by the slower one (golden/unwrap-reference.npz), each corner within a millionth of the atlas."""
import unittest

import numpy as np

import bench_unwrap as bench


class UnwrapSpeed(unittest.TestCase):
    def test_the_parts_are_laid_as_before(self):
        reference = np.load(bench.REFERENCE)
        for name in bench.PARTS:
            with self.subTest(part=name):
                laid = bench.laid(name, True)[0]
                self.assertEqual(laid.shape, reference[name].shape)
                self.assertLess(float(np.abs(laid - reference[name]).max()), 1e-6)


if __name__ == "__main__":
    unittest.main()
