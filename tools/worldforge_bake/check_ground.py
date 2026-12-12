"""Fixtures for the WP4 ground bake driver. Synthetic rasters only; no downloads."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import rasterio
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ground
import loweswater as lw


class Cover(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tr = lw.projection()

    def worldcover(self, classes):
        """A WorldCover-shaped tile (EPSG:4326, uint8, nodata 0, 1/12000 degree) over the window."""
        d = 1/12000
        path = self.root/"wc.tif"
        with rasterio.open(path, "w", driver="GTiff", width=classes.shape[1], height=classes.shape[0], count=1,
                           dtype="uint8", crs=4326, nodata=0, transform=from_origin(-3.5, 54.65, d, d)) as f:
            f.write(classes, 1)
        return path

    def grid(self, rows=6, cols=5, origin=(312000, 521400)):
        e = origin[0] + 30*np.arange(cols)
        n = origin[1] - 30*np.arange(rows)
        return np.meshgrid(e, n)

    def test_uniform_and_split_cover(self):
        east, north = self.grid()
        # Columns west of a meridian are tree cover, east of it grassland; a lake block is water.
        lon_split, _ = self.tr.transform(312000+30*2, 521400, errcheck=True)
        d = 1/12000
        width, height = 2000, 1600
        lon = -3.5 + (np.arange(width)+.5)*d
        classes = np.where(lon[None, :] < lon_split, 10, 30).astype("uint8").repeat(height, axis=0)
        shares = ground.cover_shares(self.worldcover(classes), self.tr, east, north, sub=6)
        self.assertEqual(set(shares), {"tree", "built", "water"})
        np.testing.assert_array_equal(shares["tree"][:, :2], 1.)
        np.testing.assert_array_equal(shares["tree"][:, 3:], 0.)
        self.assertTrue(((shares["tree"][:, 2] > .2) & (shares["tree"][:, 2] < .8)).all())
        np.testing.assert_array_equal(shares["built"], 0.)
        np.testing.assert_array_equal(shares["water"], 0.)

    def test_nodata_or_unknown_class_refused(self):
        east, north = self.grid()
        classes = np.full((1600, 2000), 30, dtype="uint8")
        lon, lat = self.tr.transform(312045, 521355, errcheck=True)
        c, r = int((lon+3.5)*12000), int((54.65-lat)*12000)
        classes[r, c] = 0
        with self.assertRaisesRegex(ValueError, "nodata"):
            ground.cover_shares(self.worldcover(classes), self.tr, east, north, sub=6)
        classes[r, c] = 33
        with self.assertRaisesRegex(ValueError, "class"):
            ground.cover_shares(self.worldcover(classes), self.tr, east, north, sub=6)

    def test_wrong_raster_refused(self):
        east, north = self.grid()
        path = self.root/"wrong.tif"
        with rasterio.open(path, "w", driver="GTiff", width=2000, height=1600, count=1, dtype="float32",
                           crs=4326, transform=from_origin(-3.5, 54.65, 1/12000, 1/12000)) as f:
            f.write(np.full((1600, 2000), 30, dtype="float32"), 1)
        with self.assertRaisesRegex(ValueError, "WorldCover"):
            ground.cover_shares(path, self.tr, east, north, sub=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
