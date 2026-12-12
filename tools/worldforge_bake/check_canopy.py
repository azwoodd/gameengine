"""Analytic fixtures for the WP4 canopy correction. No data downloads."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import canopy
from canopy import BUILT, CANOPY_INVALID, CORRECTED, DATE_GAP, MEASURED, OUTLIER, UNKNOWN, correct


def grid(**overrides):
    """One row of cells, open measured ground unless a test overrides a field."""
    n = overrides.pop("n", 1)
    base = dict(dsm_m=np.full(n, 200.), canopy_m=np.zeros(n), canopy_valid=np.ones(n),
                tree_fraction=np.zeros(n), built_fraction=np.zeros(n), water_fraction=np.zeros(n),
                date_gap_years=np.zeros(n))
    for key, value in overrides.items():
        base[key] = np.asarray(value, dtype=float).reshape(n) if np.ndim(value) else np.full(n, float(value))
    return base


class Canopy(unittest.TestCase):
    def run_one(self, alpha=.6, **fields):
        result, summary = correct(**grid(**fields), alpha=alpha)
        return {k: v[0] for k, v in result.items()}, summary

    def test_open_ground_is_measured_and_unchanged(self):
        r, _ = self.run_one()
        self.assertEqual(r["status"], MEASURED)
        self.assertEqual(r["ground_m"], 200.)
        self.assertEqual(r["correction_m"], 0.)
        self.assertEqual(r["unknown_reason"], 0)

    def test_valid_tree_cover_subtracts_alpha_times_canopy(self):
        r, _ = self.run_one(tree_fraction=.9, canopy_m=15.)
        self.assertEqual(r["status"], CORRECTED)
        self.assertAlmostEqual(r["correction_m"], 9.)
        self.assertAlmostEqual(r["ground_m"], 191.)

    def test_tall_canopy_counts_without_worldcover_trees(self):
        r, _ = self.run_one(tree_fraction=.1, canopy_m=4.)
        self.assertEqual(r["status"], CORRECTED)
        self.assertAlmostEqual(r["ground_m"], 200.-.6*4.)

    def test_low_canopy_outside_tree_cover_stays_measured(self):
        r, _ = self.run_one(tree_fraction=.1, canopy_m=1.5)
        self.assertEqual(r["status"], MEASURED)
        self.assertEqual(r["ground_m"], 200.)

    def test_invalid_canopy_under_trees_is_unknown_not_invented(self):
        r, _ = self.run_one(tree_fraction=.9, canopy_m=np.nan, canopy_valid=.3)
        self.assertEqual(r["status"], UNKNOWN)
        self.assertEqual(r["unknown_reason"], CANOPY_INVALID)
        self.assertEqual(r["ground_m"], 200.)
        self.assertEqual(r["correction_m"], 0.)

    def test_built_up_cells_are_unknown(self):
        r, _ = self.run_one(built_fraction=.4, canopy_m=8., tree_fraction=.2)
        self.assertEqual(r["status"], UNKNOWN)
        self.assertEqual(r["unknown_reason"] & BUILT, BUILT)
        self.assertEqual(r["ground_m"], 200.)

    def test_stale_canopy_imagery_is_unknown(self):
        r, _ = self.run_one(tree_fraction=.9, canopy_m=12., date_gap_years=9.)
        self.assertEqual(r["status"], UNKNOWN)
        self.assertEqual(r["unknown_reason"], DATE_GAP)

    def test_implausible_correction_is_unknown(self):
        r, _ = self.run_one(tree_fraction=1., canopy_m=60.)
        self.assertEqual(r["status"], UNKNOWN)
        self.assertEqual(r["unknown_reason"], OUTLIER)
        self.assertEqual(r["ground_m"], 200.)

    def test_water_is_measured_surface(self):
        r, _ = self.run_one(water_fraction=.8, tree_fraction=.6, canopy_m=10.)
        self.assertEqual(r["status"], MEASURED)
        self.assertEqual(r["ground_m"], 200.)

    def test_reasons_combine(self):
        r, _ = self.run_one(tree_fraction=.9, canopy_m=np.nan, canopy_valid=.2, date_gap_years=9., built_fraction=.5)
        self.assertEqual(r["status"], UNKNOWN)
        self.assertEqual(r["unknown_reason"], CANOPY_INVALID | DATE_GAP | BUILT)

    def test_summary_counts_parameters_and_determinism(self):
        fields = grid(n=4, tree_fraction=[0, .9, .9, 0], canopy_m=[0, 10, np.nan, 0],
                      canopy_valid=[1, 1, .1, 1], built_fraction=[0, 0, 0, .6])
        saved = {k: v.copy() for k, v in fields.items()}
        a, summary = correct(**fields, alpha=.5)
        b, _ = correct(**{k: v.copy(order="F") for k, v in fields.items()}, alpha=.5)
        for key in a:
            np.testing.assert_array_equal(a[key], b[key])
        for key in fields:
            np.testing.assert_array_equal(fields[key], saved[key])
        np.testing.assert_array_equal(a["status"], [MEASURED, CORRECTED, UNKNOWN, UNKNOWN])
        self.assertEqual(summary["cells"], {"measured": 1, "corrected": 1, "unknown": 2})
        self.assertEqual(summary["unknown_reasons"], {"canopy_invalid": 1, "built": 1, "date_gap": 0, "outlier": 0})
        self.assertEqual(summary["alpha"], .5)
        self.assertEqual(summary["parameters"], canopy.DEFAULTS)
        self.assertAlmostEqual(summary["correction_m"]["max"], 5.)
        self.assertEqual(a["status"].dtype, np.uint8)
        self.assertEqual(a["unknown_reason"].dtype, np.uint8)

    def test_rejects_bad_inputs(self):
        for alpha in (-.1, 1.1, np.nan):
            with self.assertRaises(ValueError):
                correct(**grid(), alpha=alpha)
        bad = grid(n=2)
        bad["canopy_m"] = np.zeros(3)
        with self.assertRaises(ValueError):
            correct(**bad, alpha=.5)
        with self.assertRaises(ValueError):
            correct(**grid(dsm_m=np.nan), alpha=.5)
        with self.assertRaises(ValueError):
            correct(**grid(tree_fraction=1.2), alpha=.5)
        with self.assertRaises(ValueError):  # a valid canopy measurement must be a number
            correct(**grid(canopy_m=np.nan, canopy_valid=1.), alpha=.5)
        with self.assertRaises(ValueError):
            correct(**grid(canopy_m=-1.), alpha=.5)
        with self.assertRaises(ValueError):
            correct(**grid(), alpha=.5, params={**canopy.DEFAULTS, "surprise": 1})


class AlphaEstimate(unittest.TestCase):
    """alpha from the DSM itself: woody cells near open ground against a plane through that open ground."""
    def scene(self, alpha=.6, canopy_m=20., noise=0., seed=0):
        r, c = np.indices((40, 40))
        ground = 100.+.5*c-.3*r
        woody = (r >= 12) & (r < 26) & (c >= 10) & (c < 30)
        canopy_h = np.where(woody, canopy_m, 0.)
        dsm = ground+alpha*canopy_h+np.random.default_rng(seed).normal(0, noise, ground.shape)
        return dsm, canopy_h, woody, ~woody

    def test_exact_on_planar_ground(self):
        dsm, h, woody, open_ = self.scene()
        est = canopy.estimate_alpha(dsm, h, woody, open_)
        self.assertAlmostEqual(est["alpha"], .6, places=9)
        self.assertGreaterEqual(est["cells"], 30)
        self.assertEqual(est, canopy.estimate_alpha(dsm.copy(order="F"), h, woody, open_))

    def test_noise_tolerated(self):
        dsm, h, woody, open_ = self.scene(alpha=.45, noise=.5, seed=4)
        est = canopy.estimate_alpha(dsm, h, woody, open_)
        self.assertLess(abs(est["alpha"]-.45), .05)
        self.assertLess(est["iqr"][0], est["alpha"])
        self.assertGreater(est["iqr"][1], est["alpha"])

    def test_too_few_edge_cells(self):
        dsm, h, woody, open_ = self.scene()
        with self.assertRaisesRegex(ValueError, "too few"):
            canopy.estimate_alpha(dsm, h, woody, open_, min_cells=10**6)
        with self.assertRaisesRegex(ValueError, "too few"):
            canopy.estimate_alpha(dsm, np.where(woody, 5., 0.), woody, open_)  # canopy below the minimum


class Interpolation(unittest.TestCase):
    """The 30 m correction grid reaches the lattice through cubic convolution, clamped to the local
    4x4 data range so a woodland edge neither digs below open ground nor overshoots the canopy."""
    E0, N0, STEP = 1000., 5000., 30.

    def at(self, grid, e, n):
        return canopy.interpolate_grid(grid, self.E0, self.N0, self.STEP, np.asarray(e, float), np.asarray(n, float))

    def test_nodes_exact_and_planes_reproduced(self):
        r, c = np.indices((12, 14))
        plane = .1*c+.2*r+3.
        np.testing.assert_allclose(self.at(plane, self.E0+5*30, self.N0-4*30), plane[4, 5])
        rng = np.random.default_rng(3)
        e = self.E0+rng.uniform(1*30, 12*30, 50)
        n = self.N0-rng.uniform(1*30, 10*30, 50)
        expected = .1*(e-self.E0)/30+.2*(self.N0-n)/30+3.
        np.testing.assert_allclose(self.at(plane, e, n), expected, atol=1e-9)

    def test_step_edge_never_goes_negative(self):
        grid = np.zeros((10, 10))
        grid[:, 5:] = 9.
        e = self.E0+np.linspace(1.01*30, 7.99*30, 400)
        values = self.at(grid, e, np.full(e.shape, self.N0-150.))
        self.assertGreaterEqual(values.min(), 0.)
        self.assertLessEqual(values.max(), 9.)
        self.assertTrue((np.diff(values) >= -1e-12).all())  # monotone across a monotone edge

    def test_outside_halo_or_nan_support_fails(self):
        grid = np.zeros((8, 8))
        with self.assertRaisesRegex(ValueError, "halo"):
            self.at(grid, self.E0+10., self.N0-100.)
        with self.assertRaisesRegex(ValueError, "halo"):
            self.at(grid, self.E0+100., self.N0-6.5*30)
        grid[3, 3] = np.nan
        with self.assertRaisesRegex(ValueError, "support"):
            self.at(grid, self.E0+3*30+5, self.N0-3*30-5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
