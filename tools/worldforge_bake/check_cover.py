"""Fixtures for WP4 raster point sampling and per-cell aggregation. Small synthetic rasters only."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pyproj
import rasterio
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cover


class Sampling(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def raster(self, name, data, crs, transform, nodata=None):
        path = self.root/name
        with rasterio.open(path, "w", driver="GTiff", width=data.shape[1], height=data.shape[0], count=1,
                           dtype=data.dtype, crs=crs, transform=transform, nodata=nodata) as f:
            f.write(data, 1)
        return path

    def centres(self, transform, rows, cols):
        x = transform.c + (cols+.5)*transform.a
        y = transform.f + (rows+.5)*transform.e
        return x, y

    def test_geographic_points_exact_and_band_independent(self):
        data = np.arange(40*30, dtype=np.uint16).reshape(40, 30)
        t = from_origin(-3.5, 54.7, .001, .001)
        path = self.raster("g.tif", data, 4326, t)
        rng = np.random.default_rng(7)
        rows, cols = rng.integers(0, 40, 200), rng.integers(0, 30, 200)
        lon, lat = self.centres(t, rows, cols)
        with rasterio.open(path) as src:
            a, va = cover.sample_points(src, lon, lat, band_rows=3)
            b, vb = cover.sample_points(src, lon, lat, band_rows=512)
        np.testing.assert_array_equal(a, data[rows, cols])
        np.testing.assert_array_equal(a, b)
        self.assertTrue(va.all() and vb.all())
        self.assertEqual(a.dtype, np.uint16)

    def test_projected_raster_is_addressed_through_its_crs(self):
        data = np.arange(25*25, dtype=np.int32).reshape(25, 25)
        x0, y0 = pyproj.Transformer.from_crs(4326, 3857, always_xy=True).transform(-3.4, 54.6)
        t = from_origin(x0, y0, 2., 2.)
        path = self.raster("m.tif", data, 3857, t)
        rows, cols = np.array([0, 5, 24, 12]), np.array([0, 24, 3, 12])
        x, y = self.centres(t, rows, cols)
        lon, lat = pyproj.Transformer.from_crs(3857, 4326, always_xy=True).transform(x, y)
        with rasterio.open(path) as src:
            values, valid = cover.sample_points(src, lon, lat)
        np.testing.assert_array_equal(values, data[rows, cols])
        self.assertTrue(valid.all())

    def test_nodata_is_reported_not_filled(self):
        data = np.full((6, 6), 30, dtype=np.uint8)
        data[2, 3] = 0
        t = from_origin(-3.5, 54.7, .01, .01)
        path = self.raster("n.tif", data, 4326, t, nodata=0)
        lon, lat = self.centres(t, np.array([2, 2]), np.array([3, 4]))
        with rasterio.open(path) as src:
            values, valid = cover.sample_points(src, lon, lat)
        np.testing.assert_array_equal(valid, [False, True])
        self.assertEqual(values[1], 30)

    def test_outside_points_can_be_reported_invalid(self):
        data = np.arange(64, dtype=np.uint8).reshape(8, 8)+1
        t = from_origin(-3.5, 54.7, .01, .01)
        path = self.raster("e.tif", data, 4326, t)
        lon = np.array([-3.6, -3.495, -3.425, -3.41])   # west of the raster, column 0, column 7, east
        lat = np.array([54.695, 54.695, 54.625, 54.625])
        with rasterio.open(path) as src:
            values, valid = cover.sample_points(src, lon, lat, outside="invalid")
            with self.assertRaisesRegex(ValueError, "outside"):
                cover.sample_points(src, lon, lat, outside="sometimes")
        np.testing.assert_array_equal(valid, [False, True, True, False])
        np.testing.assert_array_equal(values, [0, data[0, 0], data[7, 7], 0])

    def test_outside_or_oversized_requests_fail(self):
        data = np.zeros((8, 8), dtype=np.uint8)
        t = from_origin(-3.5, 54.7, .01, .01)
        path = self.raster("o.tif", data, 4326, t)
        with rasterio.open(path) as src:
            with self.assertRaisesRegex(ValueError, "outside"):
                cover.sample_points(src, np.array([-3.6]), np.array([54.65]))
            with self.assertRaisesRegex(ValueError, "outside"):
                cover.sample_points(src, np.array([-3.45]), np.array([54.7+1e-9]))
            with self.assertRaisesRegex(ValueError, "finite"):
                cover.sample_points(src, np.array([np.nan]), np.array([54.65]))
            lon, lat = self.centres(t, np.array([0, 7]), np.array([0, 7]))
            with self.assertRaisesRegex(ValueError, "window"):
                cover.sample_points(src, lon, lat, band_rows=8, max_window=16)


class Aggregation(unittest.TestCase):
    def test_cell_points_layout(self):
        e, n = cover.cell_points(np.array([[100., 200.]]), np.array([[50., 50.]]), step=30, sub=3)
        self.assertEqual(e.shape, (1, 2, 9))
        np.testing.assert_array_equal(e[0, 0], [90, 100, 110]*3)
        np.testing.assert_array_equal(n[0, 1], [60, 60, 60, 50, 50, 50, 40, 40, 40])
        with self.assertRaises(ValueError):
            cover.cell_points(np.zeros(2), np.zeros(3), step=30, sub=3)
        with self.assertRaises(ValueError):
            cover.cell_points(np.zeros(2), np.zeros(2), step=30, sub=0)

    def test_class_fractions(self):
        values = np.array([[10, 10, 30, 80], [50, 50, 50, 30]], dtype=np.uint8)
        valid = np.ones(values.shape, dtype=bool)
        f = cover.class_fractions(values, valid, {"tree": (10,), "built": (50,), "water": (80,)})
        np.testing.assert_array_equal(f["tree"], [.5, 0.])
        np.testing.assert_array_equal(f["built"], [0., .75])
        np.testing.assert_array_equal(f["water"], [.25, 0.])
        valid[1, 2] = False
        with self.assertRaisesRegex(ValueError, "nodata"):
            cover.class_fractions(values, valid, {"tree": (10,)})
        with self.assertRaisesRegex(ValueError, "class"):
            cover.class_fractions(np.array([[10, 11]]), np.ones((1, 2), bool), {"tree": (10,)}, known=(10, 30))

    def test_mean_of_valid_samples(self):
        values = np.array([[2., 4., 99., 6.], [1., 1., 1., 1.], [5., 5., 5., 5.]])
        valid = np.array([[1, 1, 0, 1], [0, 0, 0, 0], [1, 1, 1, 1]], dtype=bool)
        mean, share = cover.mean_valid(values, valid)
        np.testing.assert_array_equal(share, [.75, 0., 1.])
        self.assertEqual(mean[0], 4.)
        self.assertTrue(np.isnan(mean[1]))
        self.assertEqual(mean[2], 5.)
        with self.assertRaises(ValueError):
            cover.mean_valid(np.array([[np.nan]]), np.array([[True]]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
