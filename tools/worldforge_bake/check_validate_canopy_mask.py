"""Fixtures for the canopy quality-mask reading check (validate_canopy_mask.py). Synthetic inputs only.

The assessment must not be wired to either convention: a dataset that follows GDAL's convention
(255 valid, 0 no data) has to come out the other way round."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_canopy_mask as vcm


def table(entries):
    """counts from (mask value, WorldCover code, canopy metres, samples) entries."""
    counts = vcm.empty_counts()
    for m, c, h, n in entries:
        vcm.tabulate(np.full(n, h, dtype=np.uint8), np.full(n, m, dtype=np.uint8), np.full(n, c, dtype=np.uint8),
                     counts)
    return counts


def real_data(valid, fill):
    """Woods mostly tall, open ground mostly bare, water bare, all under mask value `valid`; plus a
    patch of woodland and water under `fill` whose canopy is the zero fill of missing data."""
    return table([(valid, 10, 15, 7000), (valid, 10, 1, 3000), (valid, 30, 0, 9000), (valid, 30, 8, 500),
                  (valid, 40, 0, 4000), (valid, 80, 0, 5000), (fill, 10, 0, 40), (fill, 80, 0, 300)])


class Tabulate(unittest.TestCase):
    def test_counts_by_mask_cover_and_metre(self):
        counts = vcm.tabulate(np.array([3, 3, 0, 200], dtype=np.uint8), np.array([0, 0, 255, 7], dtype=np.uint8),
                              np.array([10, 10, 80, 0], dtype=np.uint8), vcm.empty_counts())
        self.assertEqual(int(counts.sum()), 4)
        self.assertEqual(int(counts[vcm.mask_bin(0), vcm.cover_bin(10), 3]), 2)
        self.assertEqual(int(counts[vcm.mask_bin(255), vcm.cover_bin(80), 0]), 1)
        # A mask value other than 0 or 255 and a sample beyond the cover map are kept, not dropped.
        self.assertEqual(int(counts[vcm.mask_bin(7), vcm.cover_bin(0), 200]), 1)
        self.assertNotEqual(vcm.mask_bin(7), vcm.mask_bin(0))

    def test_unknown_cover_code_has_its_own_bin(self):
        self.assertNotIn(vcm.cover_bin(11), [vcm.cover_bin(c) for c in (0,)+vcm.COVER_CODES])

    def test_canopy_must_be_whole_metres(self):
        with self.assertRaisesRegex(ValueError, "uint8"):
            vcm.tabulate(np.zeros(2, dtype=np.float32), np.zeros(2, dtype=np.uint8), np.zeros(2, dtype=np.uint8),
                         vcm.empty_counts())


class Assess(unittest.TestCase):
    def test_inverted_dataset_supports_zero_valid_only(self):
        result = vcm.compare(real_data(valid=0, fill=255))
        self.assertTrue(result["readings"]["zero_valid"]["supported"])
        self.assertFalse(result["readings"]["gdal_255_valid"]["supported"])
        self.assertEqual(result["verdict"], "zero_valid")

    def test_gdal_convention_dataset_supports_255_valid_only(self):
        result = vcm.compare(real_data(valid=255, fill=0))
        self.assertFalse(result["readings"]["zero_valid"]["supported"])
        self.assertTrue(result["readings"]["gdal_255_valid"]["supported"])
        self.assertEqual(result["verdict"], "gdal_255_valid")

    def test_group_statistics(self):
        g = vcm.assess(real_data(valid=0, fill=255), (0,))["groups"]
        self.assertEqual(g["woodland"]["samples"], 10040)
        self.assertEqual(g["woodland"]["valid"], 10000)
        self.assertAlmostEqual(g["woodland"]["share_ge_3m"], .7)
        self.assertEqual(g["woodland"]["p50_m"], 15)
        self.assertAlmostEqual(g["open"]["share_ge_3m"], 500/13500)
        self.assertEqual(g["water"]["p50_m"], 0)
        # What the reading excludes is reported too: here the zero fill under woodland.
        self.assertEqual(g["woodland"]["excluded"]["samples"], 40)
        self.assertEqual(g["woodland"]["excluded"]["share_zero"], 1.)

    def test_too_few_samples_is_not_support(self):
        counts = table([(0, 10, 15, 50), (0, 30, 0, 50), (0, 80, 0, 50)])
        r = vcm.assess(counts, (0,))
        self.assertFalse(r["supported"])
        self.assertIn("woodland_samples", r["failed"])
        self.assertEqual(vcm.compare(counts)["verdict"], "inconclusive")

    def test_canopy_without_woodland_contrast_is_not_support(self):
        # Valid everywhere, but woods no taller than open ground: the data carry no canopy signal.
        counts = table([(0, 10, 0, 5000), (0, 30, 0, 5000), (0, 80, 0, 5000)])
        r = vcm.assess(counts, (0,))
        self.assertFalse(r["supported"])
        self.assertIn("woodland_canopy", r["failed"])

    def test_only_mask_values_0_and_255_can_be_read(self):
        with self.assertRaisesRegex(ValueError, "0 and 255"):
            vcm.assess(vcm.empty_counts(), (1,))


class Window(unittest.TestCase):
    """A 3857 canopy tile with a GDAL mask sidecar, and a 4326 cover map over its western part.
    Window tabulation must match a per-pixel brute force through pyproj."""
    def setUp(self):
        import tempfile
        import warnings
        import rasterio
        from rasterio.transform import from_origin
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        rng = np.random.default_rng(7)
        self.x0, self.y0, self.px = -380000., 7300000., 50.
        self.w, self.h = 60, 50
        self.chm = rng.integers(0, 30, (self.h, self.w), dtype=np.uint8)
        self.msk = np.where(rng.random((self.h, self.w)) < .1, 255, 0).astype(np.uint8)
        self.paths = root/"t.tif", root/"t.tif.msk", root/"cover.tif"
        with rasterio.open(self.paths[0], "w", driver="GTiff", width=self.w, height=self.h, count=1, dtype="uint8",
                           crs=3857, transform=from_origin(self.x0, self.y0, self.px, self.px)) as f:
            f.write(self.chm, 1)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with rasterio.open(self.paths[1], "w", driver="GTiff", width=self.w, height=self.h, count=1,
                               dtype="uint8") as f:
                f.write(self.msk, 1)
        # Cover: 0.0005 deg cells from lon -3.43 (west of the tile, which starts near -3.4136) to -3.405.
        self.cover_t = from_origin(-3.43, 54.69, .0005, .0005)
        self.cover = rng.choice(np.array((10, 30, 80), dtype=np.uint8), (80, 50))
        with rasterio.open(self.paths[2], "w", driver="GTiff", width=50, height=80, count=1, dtype="uint8",
                           crs=4326, transform=self.cover_t, nodata=0) as f:
            f.write(self.cover, 1)

    def brute(self, stride, rows=None, cols=None):
        import pyproj
        tr = pyproj.Transformer.from_crs(3857, 4326, always_xy=True)
        counts = vcm.empty_counts()
        for r in range(0, rows or self.h, stride):
            for c in range(0, cols or self.w, stride):
                lon, lat = tr.transform(self.x0+(c+.5)*self.px, self.y0-(r+.5)*self.px)
                cc, cr = int(np.floor((lon+3.43)/.0005)), int(np.floor((54.69-lat)/.0005))
                if 0 <= cc < 50 and 0 <= cr < 80:
                    vcm.tabulate(self.chm[r:r+1, c], self.msk[r:r+1, c], self.cover[cr:cr+1, cc], counts)
        return counts

    def test_matches_brute_force(self):
        got = vcm.tabulate_window(*self.paths)
        want = self.brute(1)
        self.assertGreater(int(want.sum()), 0)
        self.assertLess(int(want.sum()), self.w*self.h)   # part of the tile lies beyond the cover map
        np.testing.assert_array_equal(got, want)

    def test_stride_and_small_bands(self):
        np.testing.assert_array_equal(vcm.tabulate_window(*self.paths, stride=3, band_rows=4), self.brute(3))

    def test_bounds_restrict_the_window(self):
        bounds = (self.x0, self.y0-20*self.px, self.x0+30*self.px, self.y0)   # top-left 30 x 20 pixels
        got = vcm.tabulate_window(*self.paths, bounds=bounds)
        want = self.brute(1, rows=20, cols=30)
        self.assertGreater(int(want.sum()), 0)
        np.testing.assert_array_equal(got, want)

    def test_bounds_wholly_outside_the_tile_give_no_samples(self):
        # A site in the neighbouring tile (Holme Wood, seen from 031311033): empty counts, no error.
        north = (self.x0, self.y0+10*self.px, self.x0+30*self.px, self.y0+30*self.px)
        got = vcm.tabulate_window(*self.paths, bounds=north)
        self.assertEqual(got.shape, vcm.empty_counts().shape)
        self.assertEqual(int(got.sum()), 0)

    def test_mask_of_another_size_refused(self):
        import warnings
        import rasterio
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with rasterio.open(self.paths[1], "w", driver="GTiff", width=self.w-1, height=self.h, count=1,
                               dtype="uint8") as f:
                f.write(self.msk[:, :-1], 1)
        with self.assertRaisesRegex(ValueError, "mask"):
            vcm.tabulate_window(*self.paths)


if __name__ == "__main__":
    unittest.main()
