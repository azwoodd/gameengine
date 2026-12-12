"""Analytic fixtures for the WP3 regional analysis. No data downloads."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drainage import D8, drainage


class Drainage(unittest.TestCase):
    def test_planar_gradient_aspect_and_discharge(self):
        row, col = np.indices((9, 11))
        z = 200.-col*3.
        result = drainage(z, row < 0, spacing=30, initiation_m2=3600)
        np.testing.assert_allclose(result["slope_deg"], np.degrees(np.arctan(.1)))
        np.testing.assert_allclose(result["aspect_deg"], 90.)
        np.testing.assert_array_equal(result["laplacian_per_m"], 0.)
        np.testing.assert_array_equal(result["flow_d8"][1:-1, 1:-1], 2)
        np.testing.assert_array_equal(result["contributing_area_m2"][4, 1:], 900*np.arange(1, 11))
        np.testing.assert_array_equal(result["strahler"][4, 1:], [0,0,0,1,1,1,1,1,1,1])
        self.assertEqual(result["height_above_drainage_m"][4, 2], 6)
        self.assertTrue(result["touches_margin"][4, 7])
        np.testing.assert_allclose(result["wetness_index"][4, 5], np.log(150/.1))

    def test_closed_depression_and_flat_determinism(self):
        z = np.full((13, 13), 22.)
        z[4:9, 4:9] = 8.
        z[0, 6] = 19.
        saved = z.copy()
        a = drainage(z, z == 8., initiation_m2=1800)
        b = drainage(z.copy(order="F"), z == 8., initiation_m2=1800)
        for key in a:
            np.testing.assert_array_equal(a[key], b[key])
        np.testing.assert_array_equal(saved, z)
        np.testing.assert_array_equal(a["fill_depth_m"][4:9, 4:9], 14)
        self.assertTrue(np.isnan(a["aspect_deg"][6, 6]))
        self.assertTrue(np.isfinite(a["wetness_index"]).all())
        self.assertFalse(a["strahler"][z == 8].any())
        self.check_routes(a)

    def test_water_outlets_stop_basin_flooding(self):
        z = np.full((13, 13), 22.)
        z[3:10, 3:10] = 10.
        z[4:9, 4:9] = 8.
        z[0, 6] = 19.
        water = z == 8.
        default = drainage(z, water, initiation_m2=1800)
        self.assertTrue((default["fill_depth_m"][z == 10.] > 0).all())   # unchanged: basin floods to the notch
        a = drainage(z, water, initiation_m2=1800, outlets=water)
        np.testing.assert_array_equal(a["fill_depth_m"], 0)
        np.testing.assert_array_equal(a["flow_d8"][water], 255)
        for r, c in zip(*np.nonzero(z == 10.)):
            dr, dc = D8[a["flow_d8"][r, c]]
            self.assertTrue(water[r+dr, c+dc])
        self.check_routes(a)
        with self.assertRaises(ValueError):
            drainage(z, water, outlets=water[:-1])

    def test_funnel_merges_and_outlet_conservation(self):
        row, col = np.indices((11, 11))
        z = 150.-row*2.+(col-5)**2
        result = drainage(z, row < 0, initiation_m2=900.)
        self.assertGreaterEqual(result["strahler"].max(), 2)
        self.assertGreater(result["laplacian_per_m"][5, 5], 0)
        self.check_routes(result)
        z[4, 4] = np.nan
        with self.assertRaises(ValueError):
            drainage(z, row < 0)

    def check_routes(self, fields):
        d = fields["flow_d8"]
        h = fields["conditioned_m"]
        outlets = d == 255
        self.assertEqual(fields["contributing_area_m2"][outlets].sum(), d.size*900.)
        for i, j in np.ndindex(d.shape):
            y, x = i, j
            for _ in range(d.size):
                if outlets[y, x]:
                    break
                dy, dx = D8[d[y, x]]
                self.assertGreaterEqual(h[y, x], h[y+dy, x+dx])
                y, x = y+dy, x+dx
            else:
                self.fail("cycle in flat routing")
            self.assertEqual(fields["catchment_outlet"][i, j], y*d.shape[1]+x)


if __name__ == "__main__":
    unittest.main(verbosity=2)
