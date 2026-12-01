"""V1.4 brief §9: coordinates and estimates for geographic project creation (no Blender). The conversion is
compared with pyproj (EPSG:4326 -> EPSG:27700) when it is installed."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_geocoords_t", ROOT / "blender_addon/services/geocoords.py")
GC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(GC)

try:
    from pyproj import Transformer
    HAVE_PYPROJ = True
except ImportError:
    HAVE_PYPROJ = False

PLACES = [(53.4757, -2.2549), (51.5007, -0.1246), (50.0657, -5.7132), (54.9783, -1.6178), (52.2053, 0.1218)]


class Conversion(unittest.TestCase):
    def test_round_trip(self):
        for lat, lon in PLACES:
            e, n = GC.latlon_to_bng(lat, lon)
            la, lo = GC.bng_to_latlon(e, n)
            self.assertAlmostEqual(la, lat, places=7)
            self.assertAlmostEqual(lo, lon, places=7)

    def test_os_worked_example(self):
        # Ordnance Survey 'A guide to coordinate systems in Great Britain', TM example on OSGB36:
        # 52 39' 27.2531" N, 1 43' 4.5177" E -> E 651409.903, N 313177.270
        e, n = GC._tm_forward(*(v * 3.141592653589793 / 180 for v in (52 + 39 / 60 + 27.2531 / 3600,
                                                                      1 + 43 / 60 + 4.5177 / 3600)))
        self.assertAlmostEqual(e, 651409.903, delta=0.01)
        self.assertAlmostEqual(n, 313177.270, delta=0.01)

    @unittest.skipUnless(HAVE_PYPROJ, "pyproj not installed")
    def test_against_pyproj(self):
        t = Transformer.from_crs(4326, 27700, always_xy=True)
        for lat, lon in PLACES:
            e, n = GC.latlon_to_bng(lat, lon)
            pe, pn = t.transform(lon, lat)
            self.assertLess(abs(e - pe) + abs(n - pn), 10.0, (lat, lon, e - pe, n - pn))   # Helmert: a few m


class GridRefs(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(GC.parse_grid_ref("SJ 83797 97561"), (383797.0, 397561.0))
        self.assertEqual(GC.parse_grid_ref("sj8397"), (383000.0, 397000.0))
        self.assertEqual(GC.parse_grid_ref("TQ 30 80"), (530000.0, 180000.0))
        self.assertEqual(GC.parse_grid_ref("NN 166 712"), (216600.0, 771200.0))   # Ben Nevis area
        self.assertIsNone(GC.parse_grid_ref("SJ 123"))
        self.assertIsNone(GC.parse_grid_ref("IJ 00 00"))
        self.assertEqual(GC.grid_ref(383797, 397561), "SJ 83797 97561")
        self.assertEqual(GC.grid_ref(530000, 180000, 4), "TQ 30 80")
        for e, n in ((383797, 397561), (216600, 771200), (651409, 313177), (100, 100)):
            self.assertEqual(GC.parse_grid_ref(GC.grid_ref(e, n)), (float(e), float(n)))

    def test_parse_location(self):
        e, n, how = GC.parse_location("53.4757, -2.2549")
        self.assertIn("WGS84", how)
        self.assertLess(abs(e - 383270) + abs(n - 397690), 400)
        self.assertEqual(GC.parse_location("383250 397625")[:2], (383250.0, 397625.0))
        self.assertEqual(GC.parse_location("SJ 8325 9762")[2], "OS grid reference")
        self.assertIsNone(GC.parse_location("Castlefield"))


class AcquisitionBox(unittest.TestCase):
    def test_matches_worker(self):
        import sys
        sys.path.insert(0, str(ROOT / "geo_worker"))
        from grid import bounds
        world = {"crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0, "chunk_m": 250,
                 "cell_m": 125, "buffer_m": 25}
        ctx = [bounds(world, i, j)["context"] for i, j in ((0, 0), (1, 0))]
        worker = [min(c[0] for c in ctx) - 100, min(c[1] for c in ctx) - 100, max(c[2] for c in ctx) + 100,
                  max(c[3] for c in ctx) + 100]                       # acquire.acquisition_bounds, margin 100
        self.assertEqual(GC.acquisition_box(383000, 397500, 383500, 397750), worker)
        bb = GC.wgs84_bbox(worker)
        self.assertTrue(bb[0] < -2.25 < bb[2] and bb[1] < 53.475 < bb[3], bb)


class Search(unittest.TestCase):
    def test_nominatim_response(self):
        sample = ('[{"place_id": 1, "lat": "53.4757", "lon": "-2.2549", "display_name": "Castlefield, Manchester"},'
                  ' {"lat": "bad", "lon": "1"}, {"display_name": "no coordinates"}]')
        self.assertEqual(GC.parse_nominatim(sample), [("Castlefield, Manchester", 53.4757, -2.2549)])
        self.assertEqual(GC.parse_nominatim("[]"), [])


class Estimates(unittest.TestCase):
    def test_castlefield_full(self):
        r = GC.area_report(383000, 397500, 384500, 399000)      # the user's 1.5 km Castlefield_Full
        self.assertEqual((r["chunks"], r["grid"]), (36, (6, 6)))
        self.assertAlmostEqual(r["area_km2"], 2.25)
        self.assertGreater(r["terrain_vertices"], 2.0e6)          # brief §12: ~2.29 M terrain vertices
        self.assertTrue(r["england"])
        self.assertEqual(r["grid_ref"], "SJ 8375 9825")
        self.assertTrue(any("MiB" in line for line in GC.describe(r)))
        self.assertLess(GC.area_report(383000, 397500, 384500, 399000, mode="reference")["disk_mib"], r["disk_mib"])

    def test_outside_england(self):
        e, n = GC.latlon_to_bng(55.9533, -3.1883)                 # Edinburgh
        r = GC.area_report(e, n, e + 500, n + 500)
        self.assertFalse(r["england"])
        self.assertTrue(any("England only" in line for line in GC.describe(r)))


if __name__ == "__main__":
    unittest.main()
