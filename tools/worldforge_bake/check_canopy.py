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


if __name__ == "__main__":
    unittest.main(verbosity=2)
