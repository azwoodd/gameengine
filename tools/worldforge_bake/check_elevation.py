"""Analytic checks with synthetic windows only. Do not infer survey accuracy."""
import argparse
from pathlib import Path
import sys
import unittest

import numpy as np
from pyproj import Transformer
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from elevation import GeographicWindow, corrected_mm, lon_lat
import pack

H = "EGM2008 orthometric m"
N = "EGM2008 undulation m"


def window(datum, delta, fn):
    t = from_origin(-3.46, 54.68, delta, delta)
    y, x = np.indices((64,64))
    return GeographicWindow(fn(t.c+(x+.5)*t.a, t.f+(y+.5)*t.e), t, datum)


class Elevation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        key = pack.locate(args.exe, 54.578355, -3.359859)
        _, points = next(pack.lattice(args.exe, [key]))
        cls.xyz = np.array([row[1:] for row in points])
        cls.lon, cls.lat, _ = Transformer.from_crs(4978,4979,always_xy=True).transform(*cls.xyz.T)

    def test_geographic(self):
        lon, lat = lon_lat(self.xyz)
        np.testing.assert_allclose(lon, self.lon, rtol=0, atol=1e-11)
        np.testing.assert_allclose(lat, self.lat, rtol=0, atol=1e-11)
        with self.assertRaises(ValueError):
            lon_lat(self.xyz*1.001)

    def test_interpolation_two_resolutions_and_geoid_sign(self):
        def ground(x,y):
            return 100+18*x+2*(y-54)**2
        h = window(H, .003, ground)
        for offset in (49.25, -23.75):
            def geoid(x,y):
                return offset+0.4*x-0.1*(y-54)
            n = window(N, .008, geoid)
            expected = np.rint(1000*(ground(self.lon,self.lat)+geoid(self.lon,self.lat)))
            result = corrected_mm(h,n,self.xyz)
            np.testing.assert_array_equal(result, expected)
            self.assertEqual(result.dtype, np.dtype("<i4"))
            with self.assertRaises(ValueError):
                corrected_mm(n,h,self.xyz)

    def test_ground_correction_before_rounding(self):
        h = window(H, .003, lambda x, y: 100.0006+0*x)
        n = window(N, .008, lambda x, y: 50.+0*x)
        np.testing.assert_array_equal(corrected_mm(h, n, self.xyz), 150001)
        lower = np.full(len(self.xyz), .0003)
        np.testing.assert_array_equal(corrected_mm(h, n, self.xyz, lower_m=lower), 150000)
        for bad in (-lower, lower[:-1], np.full(len(self.xyz), np.nan)):
            with self.assertRaisesRegex(ValueError, "correction"):
                corrected_mm(h, n, self.xyz, lower_m=bad)

    def test_halo_and_nodata(self):
        h = window(H, .003, lambda x,y: x+y)
        with self.assertRaisesRegex(ValueError, "halo"):
            h.sample(-3.46, 54.58)
        h.data[33,33] = np.nan
        with self.assertRaisesRegex(ValueError, "nodata"):
            h.sample(-3.36,54.58)

    def test_shared_edge(self):
        f,i,j = pack.tile_parts(pack.locate(args.exe, 54.578355, -3.359859))
        h = window(H, .003, lambda x,y: 90+np.sin(70*x)+np.cos(55*y))
        n = window(N, .008, lambda x,y: 47+0.1*x)
        tiles = []
        keys = [pack.tile_id(f,i,j),pack.tile_id(f,i+1,j)]
        for _,points in pack.lattice(args.exe, keys):
            coords = np.array([p[1:] for p in points])
            tiles.append(corrected_mm(h,n,coords).reshape(129,129))
        np.testing.assert_array_equal(tiles[0][:,-1],tiles[1][:,0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    unittest.main(argv=[sys.argv[0]], verbosity=2)
