"""Checks for relief.py: M2 section 8.2 terrain classes and the baked side of the section 8.4 metrics.

  python -I -B tools/worldforge_bake/check_relief.py      (under scripts/guard.py)
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import relief  # noqa: E402

C = {name: code for code, name in enumerate(relief.CLASSES)}


def fields(shape=(9, 9), **over):
    f = {"slope_deg": np.full(shape, 8.), "height_above_drainage_m": np.full(shape, 20.),
         "canopy_height_m": np.zeros(shape), "tree_share": np.zeros(shape), "water_share": np.zeros(shape),
         "water_body": np.zeros(shape, bool), "bare_share": np.zeros(shape), "wetland_share": np.zeros(shape),
         "wetness_index": np.full(shape, 6.), "contributing_area_m2": np.full(shape, 1000.)}
    f.update(over)
    return f


class Classify(unittest.TestCase):
    def one(self, **cell):
        """Class of the centre cell of a 9 x 9 grid whose centre carries the given values."""
        f = fields()
        for k, v in cell.items():
            f[k][4, 4] = v
        code, _ = relief.classify(f, initiation_m2=90000.)
        return relief.CLASSES[code[4, 4]]

    def test_each_rule(self):
        self.assertEqual(self.one(), "rolling")
        self.assertEqual(self.one(slope_deg=1., height_above_drainage_m=2.), "valley_floor")
        self.assertEqual(self.one(slope_deg=1.), "rolling")                       # flat but high above drainage
        self.assertEqual(self.one(slope_deg=25.), "steep")
        self.assertEqual(self.one(slope_deg=25., bare_share=.7), "rocky")
        self.assertEqual(self.one(slope_deg=38.), "rocky")                        # beyond the angle of repose
        self.assertEqual(self.one(canopy_height_m=8.), "woodland")
        self.assertEqual(self.one(tree_share=.6), "woodland")
        self.assertEqual(self.one(canopy_height_m=np.nan), "rolling")             # unknown canopy is not wood
        self.assertEqual(self.one(wetland_share=.6), "wet")
        self.assertEqual(self.one(slope_deg=1., wetness_index=13.), "wet")
        self.assertEqual(self.one(slope_deg=8., wetness_index=13.), "rolling")    # wet index needs low slope
        self.assertEqual(self.one(contributing_area_m2=1e6), "channel")
        self.assertEqual(self.one(water_body=True), "water")
        self.assertEqual(self.one(water_share=.6), "water")

    def test_neighbours_become_banks_and_shore(self):
        f = fields(contributing_area_m2=np.full((9, 9), 1000.), water_body=np.zeros((9, 9), bool))
        f["contributing_area_m2"][2, 2] = 1e6
        f["water_body"][6:, 6:] = True
        code, _ = relief.classify(f, initiation_m2=90000.)
        self.assertEqual(code[2, 2], C["channel"])
        self.assertEqual(code[3, 3], C["channel"])        # 8-neighbour bank
        self.assertEqual(code[4, 4], C["rolling"])
        self.assertEqual(code[5, 5], C["lake_shore"])
        self.assertEqual(code[5, 8], C["lake_shore"])
        self.assertEqual(code[6, 6], C["water"])

    def test_priority_when_rules_overlap(self):
        self.assertEqual(self.one(slope_deg=38., canopy_height_m=10.), "rocky")
        self.assertEqual(self.one(slope_deg=25., canopy_height_m=10.), "woodland")
        self.assertEqual(self.one(wetland_share=.9, canopy_height_m=10.), "wet")
        self.assertEqual(self.one(contributing_area_m2=1e6, wetland_share=.9), "channel")

    def test_construction_is_analysis_only(self):
        f = fields(slope_deg=np.full((9, 9), 2.), height_above_drainage_m=np.full((9, 9), 6.))
        f["slope_deg"][0, 0] = 9.
        f["wetland_share"][0, 8] = .9
        f["height_above_drainage_m"][8, 0] = 1.
        before = {k: v.copy() for k, v in f.items()}
        _, build = relief.classify(f, initiation_m2=90000.)
        self.assertTrue(build[4, 4])
        self.assertFalse(build[0, 0] or build[0, 8] or build[8, 0])
        for k in f:
            np.testing.assert_array_equal(f[k], before[k])


class Blend(unittest.TestCase):
    def test_weights_partition_and_width(self):
        code = np.zeros((40, 40), np.uint8)
        code[:, 20:] = 3
        code[5, 5] = 4                                   # an isolated cell
        w = relief.class_weights(code, spacing=30., sigma_m=30.)
        self.assertEqual(w.shape, (len(relief.CLASSES), 40, 40))
        np.testing.assert_allclose(w.sum(axis=0), 1., atol=1e-12)
        self.assertGreaterEqual(relief.transition_width_m(w, 30.), 60.)
        narrow = relief.class_weights(code, spacing=30., sigma_m=5.)
        self.assertLess(relief.transition_width_m(narrow, 30.), 60.)

    def test_patches(self):
        code = np.zeros((10, 10), np.uint8)
        code[0, 0] = 2
        code[5:8, 5:8] = 2
        p = relief.patches(code, small_cells=4)
        self.assertEqual(p[relief.CLASSES[2]]["patches"], 2)
        self.assertEqual(p[relief.CLASSES[2]]["cells_in_small_patches"], 1)


class Grid30(unittest.TestCase):
    def test_tri(self):
        z = np.add.outer(np.arange(6.)*3, np.arange(6.)*4)      # plane: 3 m per row, 4 m per column
        t = relief.tri(z)
        self.assertTrue(np.isnan(t[0, 0]))
        self.assertAlmostEqual(t[2, 2], (2*3+2*4+2*7+2*1)/8.)      # |d| to 8 neighbours: 3,3,4,4,7,7,1,1
        self.assertTrue(np.allclose(t[1:-1, 1:-1], t[2, 2]))

    def test_class_stats(self):
        code = np.zeros((4, 4), np.uint8)
        code[:2] = 1
        s = relief.class_stats(code, {"slope_deg": np.arange(16.).reshape(4, 4)}, spacing=30.)
        self.assertEqual(s[relief.CLASSES[1]]["cells"], 8)
        self.assertAlmostEqual(s[relief.CLASSES[1]]["area_ha"], 8*900/1e4)
        self.assertAlmostEqual(s[relief.CLASSES[1]]["slope_deg"]["p50"], 3.5)
        self.assertNotIn(relief.CLASSES[5], s)


class Lattice(unittest.TestCase):
    def grid(self, n=129, d=1.2, f=lambda x, y: 0*x):
        x, y = np.meshgrid(np.arange(n)*d, np.arange(n)*d)
        xyz = np.stack([x, y, np.zeros_like(x)], axis=-1)
        return f(x, y), xyz

    def test_plane_slope_at_every_scale(self):
        h, xyz = self.grid(f=lambda x, y: .1*x)
        for s in (2., 5., 10.):
            gi, gj = relief.slopes(h, xyz, s)
            np.testing.assert_allclose(gi, .1, atol=1e-12)
            np.testing.assert_allclose(gj, 0., atol=1e-12)

    def test_walkability_is_slope_change_per_metre(self):
        h, xyz = self.grid(f=lambda x, y: .02*x**2)
        wi, wj = relief.walkability(h, xyz)
        np.testing.assert_allclose(wi, .04, rtol=1e-9)
        np.testing.assert_allclose(wj, 0., atol=1e-12)

    def test_lowpass_residual_of_a_plane_is_zero(self):
        h, xyz = self.grid(f=lambda x, y: .3*x - .2*y + 5)
        r, ok = relief.lowpass_residual(h, spacing=1.2, cutoff_m=30.)
        self.assertGreater(ok.sum(), 0)
        np.testing.assert_allclose(r[ok], 0., atol=1e-9)
        self.assertFalse(ok[0, 0])

    def test_lowpass_cutoff_is_the_half_power_wavelength(self):
        h, xyz = self.grid(n=257, f=lambda x, y: np.sin(2*np.pi*x/30.))
        r, ok = relief.lowpass_residual(h, spacing=1.2, cutoff_m=30.)
        self.assertAlmostEqual(np.abs(r[ok]).max(), 1-2**-.5, delta=.01)

    def test_spectral_slope_recovers_a_power_law(self):
        rng = np.random.default_rng(7)
        n, d, beta = 128, 1.2, 3.
        k = np.hypot(*np.meshgrid(np.fft.fftfreq(n, d), np.fft.fftfreq(n, d)))
        amp = np.zeros_like(k)
        amp[k > 0] = k[k > 0]**(-beta/2)
        h = np.real(np.fft.ifft2(amp*np.exp(2j*np.pi*rng.random((n, n)))))
        fit = relief.spectral_slope(h, d, band_m=(4., 30.))
        self.assertAlmostEqual(fit, -beta, delta=.35)

    def test_mosaic_places_samples_by_key(self):
        def key(i, j):
            return (2 << 61) | (23 << 56) | (i << 28) | j
        keys = np.array([[key(10+i, 50+j) for i in range(3)] for j in range(2)], dtype=np.uint64).ravel()
        vals = np.arange(6.)
        grid, (i0, j0) = relief.mosaic(keys, vals)
        self.assertEqual((i0, j0), (10, 50))
        self.assertEqual(grid.shape, (2, 3))
        np.testing.assert_array_equal(grid, [[0, 1, 2], [3, 4, 5]])
        with self.assertRaises(ValueError):
            relief.mosaic(keys[:1].repeat(2), vals[:2])

    def test_tiles_placed_one_at_a_time_share_borders(self):
        def key(i, j):
            return (2 << 61) | (23 << 56) | (i << 28) | j
        left = np.array([key(i, 0) for i in (0, 1, 2)], dtype=np.uint64)
        right = np.array([key(i, 0) for i in (2, 3)], dtype=np.uint64)
        (i0, j0), shape = relief.extent([left, right])
        self.assertEqual(((i0, j0), shape), ((0, 0), (1, 4)))
        grid = np.full(shape + (2,), np.nan, np.float32)
        relief.place(grid, (i0, j0), left, np.array([[0, 0], [1, 1], [2, 2]], np.float32))
        relief.place(grid, (i0, j0), right, np.array([[2, 2], [3, 3]], np.float32))
        np.testing.assert_array_equal(grid[0, :, 0], [0, 1, 2, 3])
        with self.assertRaises(ValueError):
            relief.place(grid, (i0, j0), right, np.array([[9, 9], [3, 3]], np.float32))


if __name__ == "__main__":
    unittest.main(verbosity=2)
