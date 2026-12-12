import io
from email.message import Message
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_ea as v
from validate_ea import ea


class Sample(io.BytesIO):
    def __init__(self, data, mime="application/zip"):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = mime


class EA(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(4, len(ea.SOURCES))
        self.assertEqual(110_000_000, ea.CAP)
        for key, (url, _) in ea.SOURCES.items():
            self.assertIn(key[0], ("5", "6"))
            self.assertRegex(url, r"^https://environment\.data\.gov\.uk/tiles/collections/survey/"
                             r"lidar_composite_(dtm|first_return_dsm)/2022/1/NY10(20|15)$")

    def test_bounded(self):
        dest = io.BytesIO()
        self.assertEqual(3, ea.transfer(Sample(b"123"), dest, 3)[0])
        with self.assertRaises(ValueError):
            ea.transfer(Sample(b"1234"), dest, 3)
        with self.assertRaises(ValueError):
            ea.transfer(Sample(b"123", "text/html"), dest)

    def test_pixel_centres(self):
        a = np.arange(9., dtype=float).reshape(3, 3)
        self.assertEqual(3., v.sample_ea(a, [v.WEST+.5], [v.TOP-1.5])[0])
        self.assertTrue(np.isnan(v.sample_ea(a, [v.WEST-1], [v.TOP-1.5])[0]))

    def test_mask(self):
        a = np.zeros((100, 100))
        a[:, 20] = 1.
        a[:, 70] = -.8
        mask = v.linear_mask(a)
        self.assertTrue(mask[50, 20] and mask[50, 70] and not mask[50, 50])

    def test_common_support(self):
        self.assertEqual(1., v.paired(np.array([1., 5.]), np.array([1., np.nan]))["ratio"])
        self.assertIsNone(v.paired(np.array([2.]), np.array([0.]))["in_band"])

    def test_offset_and_units(self):
        y, x = np.mgrid[:192, :192]
        xyz = np.stack([x, y, x*0.], axis=-1)
        h = np.sin(x/10.) + np.cos(y/11.)
        good = np.ones_like(h, bool)
        test = v.compare(h, xyz, h-5., np.full(h.shape, 8, np.uint8), good, good)
        self.assertFalse(test["lowpass60"]["pass"])
        self.assertAlmostEqual(5., test["lowpass60"]["mean_m"])
        for key in ("slope2", "slope5", "slope10", "walkability", "residual30", "spectrum"):
            self.assertAlmostEqual(1., test["class_metrics"]["rolling"][key]["ratio"])


if __name__ == "__main__":
    unittest.main()
