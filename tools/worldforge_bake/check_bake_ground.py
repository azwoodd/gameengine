"""Fixtures for the WP4 bake driver glue: hydrology on corrected ground, the woodland cluster used
for the Holme Wood check, imagery dates per cell and the date gap. Synthetic inputs only."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bake_ground as bg


class Hydrology(unittest.TestCase):
    def valley(self):
        r, c = np.indices((40, 40))
        z = 150.+.8*np.abs(c-20)+.5*r            # V valley draining north (row 0)
        wbm = np.zeros(z.shape, dtype=np.uint8)
        wbm[18:26, 16:25] = 2                     # a lake in the valley floor
        z[18:26, 16:25] = 120.+np.where((r[18:26, 16:25]+c[18:26, 16:25]) % 2, .4, -.4)  # resampling ripple
        play = np.zeros(z.shape, dtype=bool)
        play[10:30, 10:30] = True
        return z, wbm, play

    def test_lake_level_and_flat_routing(self):
        z, wbm, play = self.valley()
        fields, summary = bg.hydrology(z, wbm, play)
        self.assertAlmostEqual(summary["lake_level_m"], 120., places=9)
        self.assertEqual(summary["lake_cells"], 72)
        lake = fields["pilot_lake"]
        np.testing.assert_array_equal(fields["conditioned_m"][lake] >= 120., True)
        self.assertTrue((fields["strahler"][~lake & play] > 0).any())
        np.testing.assert_array_equal(fields["strahler"][lake], 0)
        np.testing.assert_array_equal(z, self.valley()[0])  # input untouched

    def test_no_lake_in_play_refused(self):
        z, wbm, play = self.valley()
        wbm[:] = 0
        with self.assertRaisesRegex(ValueError, "lake"):
            bg.hydrology(z, wbm, play)


class Woodland(unittest.TestCase):
    def test_component_through_seed_only(self):
        tree = np.zeros((20, 20))
        tree[2:8, 2:9] = .9        # the wood
        tree[8, 5] = .6            # still part of it (4-connected)
        tree[12:15, 12:15] = 1.    # another wood
        mask = bg.woodland_component(tree, (4, 4), share=.5)
        self.assertEqual(int(mask.sum()), 6*7+1)
        self.assertFalse(mask[13, 13])
        with self.assertRaisesRegex(ValueError, "not woodland"):
            bg.woodland_component(tree, (10, 10), share=.5)


class ImageryDates(unittest.TestCase):
    def setUp(self):
        self.east, self.north = np.meshgrid(1000.+30*np.arange(6), 5000.-30*np.arange(4))

    def square(self, e0, n0, e1, n1, value):
        ring = [[e0, n0], [e1, n0], [e1, n1], [e0, n1], [e0, n0]]
        return {"type": "Feature", "properties": {"date": value}, "geometry": {"type": "Polygon", "coordinates": [ring]}}

    def test_min_max_and_uncovered(self):
        to_bng = lambda x, y: (np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        feats = [self.square(980, 4990, 1100, 5020, "2018-07-02"),      # cell centres: columns 0-3, row 0
                 self.square(1040, 4900, 1200, 5020, "2016-01-01")]     # columns 2-5, rows 0-3 (overlap: 2-3, row 0)
        lo, hi = bg.imagery_years(feats, to_bng, self.east, self.north, date_key="date")
        self.assertAlmostEqual(lo[0, 0], 2018+182/365, places=6)
        self.assertAlmostEqual(hi[0, 2], 2018+182/365, places=6)
        self.assertAlmostEqual(lo[0, 2], 2016., places=6)
        self.assertTrue(np.isnan(lo[3, 0]) and np.isnan(hi[3, 0]))   # no imagery date: explicit unknown
        self.assertAlmostEqual(lo[3, 5], 2016., places=6)

    def test_bad_date_refused(self):
        to_bng = lambda x, y: (np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        with self.assertRaisesRegex(ValueError, "date"):
            bg.imagery_years([self.square(980, 4990, 1100, 5020, "July 2018")], to_bng,
                             self.east, self.north, date_key="date")

    def test_date_gap_against_elevation_epoch(self):
        lo = np.array([2012., 2016., 2009., np.nan])
        hi = np.array([2014., 2021., 2013., np.nan])
        gap = bg.date_gap(lo, hi, epoch=(2011., 2015.), unknown=99.)
        np.testing.assert_allclose(gap, [0., 6., 2., 99.])


class CanopySamples(unittest.TestCase):
    """A 1 m EPSG:3857 canopy raster with nodata, plus a same-grid quality mask."""
    def setUp(self):
        import tempfile
        import pyproj
        import rasterio
        from rasterio.transform import from_origin
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.lonlat = pyproj.Transformer.from_crs(3857, 4326, always_xy=True)
        x0, y0 = 1000000., 7000000.
        self.x0, self.y0 = x0, y0
        width = height = 200
        chm = np.tile(np.arange(width, dtype=np.float32)/10., (height, 1))   # height grows east, 0.1 m per pixel
        chm[:, 100:110] = -1                                                    # nodata strip
        msk = np.full((height, width), 255, dtype=np.uint8)
        msk[:, 160:] = 0                                                        # masked out east of x0+160
        kw = dict(driver="GTiff", width=width, height=height, count=1, crs=3857,
                  transform=from_origin(x0, y0, 1., 1.))
        self.chm, self.msk = root/"chm.tif", root/"chm.tif.msk"
        with rasterio.open(self.chm, "w", dtype="float32", nodata=-1, **kw) as f:
            f.write(chm, 1)
        with rasterio.open(self.msk, "w", dtype="uint8", **kw) as f:
            f.write(msk, 1)

    def cells(self, xs):
        """Cell 'centres' given directly in 3857 metres (identity BNG for the fixture), one row."""
        east = np.array([xs], dtype=float)
        north = np.full(east.shape, self.y0-100.)
        to_lonlat = lambda e, n: self.lonlat.transform(e, n)
        return east, north, to_lonlat

    def test_mean_and_valid_share(self):
        east, north, to_lonlat = self.cells([self.x0+20., self.x0+105., self.x0+160.])
        h, share = bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10,
                                     mask_valid=(255,))
        # Cell 0 samples x0+15.5..x0+24.5 -> pixel columns 15..24, values c/10, mean 1.95.
        self.assertAlmostEqual(h[0, 0], np.arange(15, 25).mean()/10, places=4)
        self.assertEqual(share[0, 0], 1.)
        # Cell 1 covers columns 100..109, all nodata: no valid canopy, explicit NaN.
        self.assertTrue(np.isnan(h[0, 1]))
        self.assertEqual(share[0, 1], 0.)
        # Cell 2 covers columns 155..164: 160..164 masked by the quality mask.
        self.assertAlmostEqual(share[0, 2], .5)
        self.assertAlmostEqual(h[0, 2], np.arange(155, 160).mean()/10, places=4)

    def test_mask_grid_must_match(self):
        import rasterio
        from rasterio.transform import from_origin
        with rasterio.open(self.msk, "w", driver="GTiff", width=199, height=200, count=1, dtype="uint8",
                           crs=3857, transform=from_origin(self.x0, self.y0, 1., 1.)) as f:
            f.write(np.zeros((200, 199), dtype=np.uint8), 1)
        east, north, to_lonlat = self.cells([self.x0+20.])
        with self.assertRaisesRegex(ValueError, "mask"):
            bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10, mask_valid=(255,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
