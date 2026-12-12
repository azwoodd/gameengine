"""Run under scripts/guard.py. Do neighbouring landings agree? Measurement only, offline.

  check_landing.py                 tests on tiny generated rasters and on the two local tiles
  check_landing.py --measure OUT   also compares real neighbouring pins and writes OUT (a new JSON file)

--measure runs build/windows-runtime/engine/landing_probe.exe for tree placement. No player folder is read.
"""
import argparse
from contextlib import contextmanager
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth
import landing_continuity as lc

TESTS = earth.ROOT/"tests"
REPO = Path(__file__).resolve().parents[2]
PROBE = REPO/"build/windows-runtime/engine/landing_probe.exe"
HALF_POST = [("(90-ns)*3600", "((90-ns)*3600+.5)", 2)]
DOUBLE_GEOID = [("(height+n)*1000", "(height+2*n)*1000", 1)]


def offline(event, args):
    if event.startswith(("socket.connect", "socket.getaddrinfo", "socket.gethostby", "socket.sendto", "urllib.")):
        raise PermissionError(f"network blocked in tests: {event}")


sys.addaudithook(offline)


def posting(y):
    """Copernicus GLO-30 columns per degree for the tile with south edge y."""
    low = y if y >= 0 else -y-1
    return next(w for limit, w in ((50, 3600), (60, 2400), (70, 1800), (80, 1200), (85, 720), (90, 360)) if low < limit)


def plane(pin):
    """A linear surface near the pin. Bilinear sampling must reproduce it exactly, whatever the posting."""
    return lambda lat, lon: 500+3000*(lat-pin[0])+2000*((lon-pin[1]+180) % 360-180)


def write(path, y, x, pin, values, dtype, nodata=None, width=None, shift=0., crs=4326):
    """A sparse one-degree tile with data only within about 5.5 km of the pin."""
    width = width or posting(y)
    step = Affine(1/width, 0, x-.5/width+shift/width, 0, -1/3600, y+1+.5/3600)
    lats, lons = y+1-np.arange(3600)/3600, x+np.arange(width)/width
    rows = np.flatnonzero(abs(lats-pin[0]) < .05)
    cols = np.flatnonzero(abs((lons-pin[1]+180) % 360-180) < .05/math.cos(math.radians(pin[0])))
    with rasterio.open(path, "w", driver="GTiff", width=width, height=3600, count=1, dtype=dtype, crs=f"EPSG:{crs}",
                       transform=step, nodata=nodata, tiled=True, blockxsize=256, blockysize=256,
                       compress="deflate", SPARSE_OK=True) as out:
        if len(rows) and len(cols):
            lon, lat = np.meshgrid(lons[cols], lats[rows])
            win = Window(int(cols[0]), int(rows[0]), len(cols), len(rows))
            out.write(np.broadcast_to(values(lat, lon), lat.shape).astype(dtype), 1, window=win)


@contextmanager
def tiles(where, pin, surface=None, water=None, record=None, **dem):
    """Put generated tiles behind the live resolver, with its own hash, layout and metadata checks."""
    surface, water = surface or plane(pin), water or (lambda lat, lon: np.zeros_like(lat))
    with tempfile.TemporaryDirectory(dir=TESTS, prefix="landing-fixture-") as d:
        cache = Path(d)/"caches"/"expedition-dem"
        cache.mkdir(parents=True)
        for y, x in where:
            name = earth.tile_name(y, x)
            base = cache/name
            base.mkdir()
            write(base/(name+"DEM.tif"), y, x, pin, surface, "float32", **{"nodata": -32767, **dem})
            write(base/(name+"WBM.tif"), y, x, pin, water, "uint8")
            records = {}
            for role in ("DEM", "WBM"):
                f = base/(name+role+".tif")
                records[role] = dict(sha256=earth.digest(f), bytes=f.stat().st_size, width=posting(y), acquired_utc="test",
                                     url=earth.AWS+name+"DEM/"+("AUXFILES/" if role == "WBM" else "")+f.name)
            if record:
                record(records)
            (base/"source.json").write_text(json.dumps(records), encoding="utf8")
        with patch.multiple(earth, ROOT=Path(d), CACHE=cache):
            yield cache


class Fixtures(unittest.TestCase):
    def check_plane(self, pin, where, sampler=earth):
        """Every one of the 513 x 513 heights against the formula plus PROJ's own geoid."""
        with tiles(where, pin):
            a = lc.Landing(*pin, sampler)
        lat, lon = a.nodes()
        error = abs(a.mm/1000-plane(pin)(lat, lon)-lc.geoid(lat, lon))
        self.assertLess(error.max(), .002)
        return a

    def test_network_is_blocked(self):
        import socket
        with self.assertRaises(PermissionError):
            socket.create_connection(("192.0.2.1", 80), timeout=.1)

    def test_both_hemispheres(self):
        for lat in (45.52, -45.52):
            for lon in (10.47, -10.47):
                with self.subTest(lat=lat, lon=lon):
                    self.check_plane((lat, lon), [(math.floor(lat), math.floor(lon))])

    def test_posting_changes_with_latitude(self):
        for lat in (50., 60.003, 70., 80.001, -50., -60.002):
            with self.subTest(lat=lat):
                y = round(lat)
                self.assertNotEqual(posting(y), posting(y-1))
                self.check_plane((lat, 10.5), [(y, 10), (y-1, 10)])

    def test_tile_corner_and_antimeridian(self):
        self.check_plane((45.0004, 10.0003), [(45, 10), (45, 9), (44, 10), (44, 9)])
        self.check_plane((0.0004, -0.0003), [(0, 0), (0, -1), (-1, 0), (-1, -1)])
        self.check_plane((-16.5, 180.), [(-17, 179), (-17, -180)])
        self.check_plane((-16.5, 179.9995), [(-17, 179), (-17, -180)])

    def test_planted_sampler_faults_fail_these_fixtures(self):
        for name, swap, pin, where in (
                ("half a post east", ("(ew[mask]-x)*width", "(ew[mask]-x)*width+.5", 1), (45.52, 10.47), [(45, 10)]),
                ("next row from the same tile", ("south = 89-(row+j)//3600", "south = 89-row//3600", 1), (45.0004, 10.5), [(45, 10), (44, 10)]),
                ("one posting everywhere", ('width = source(y, x)[2]["DEM"]["width"]', "width = 2400", 1), (50., 10.5), [(50, 10), (49, 10)]),
                ("no wrap at 180 degrees", ("(x+181)%360-180 if cross", "x+1 if cross", 1), (-16.5, 180.), [(-17, 179), (-17, -180)])):
            with self.subTest(name):
                broken = lc.variant(swap)
                with tiles(where, pin), patch.multiple(broken, ROOT=earth.ROOT, CACHE=earth.CACHE):
                    try:
                        a = lc.Landing(*pin, broken)
                    except ValueError:
                        continue  # refused outright, which is also a visible failure
                lat, lon = a.nodes()
                self.assertGreater(abs(a.mm/1000-plane(pin)(lat, lon)-lc.geoid(lat, lon)).max(), .05)

    def test_missing_support_is_refused(self):
        pin, four = (45.0004, 10.0003), [(45, 10), (45, 9), (44, 10), (44, 9)]
        for gone in four:
            with self.subTest(gone=gone), tiles([t for t in four if t != gone], pin):
                with self.assertRaisesRegex(ValueError, "needs a terrain download"):
                    earth.grid(*pin, False)
        # The same absence online: the provider has no file for an open-ocean square.
        with tiles(four[1:], pin) as cache:
            absent = urllib.error.HTTPError(earth.AWS, 404, "Not Found", None, None)
            with patch.object(earth, "fetch", side_effect=absent), self.assertRaises(urllib.error.HTTPError):
                earth.grid(*pin, True)
            self.assertFalse((cache/earth.tile_name(45, 10)).exists())
            self.assertEqual([p.name for p in cache.iterdir() if p.name.startswith("tmp")], [])

    def test_holes_are_refused(self):
        pin = (45.52, 10.47)
        def hole(value):
            near = plane(pin)
            return lambda lat, lon: np.where(np.hypot(lat-pin[0]-.01, lon-pin[1]) < .0004, value, near(lat, lon))
        for name, value, tag in (("declared", -32767, -32767), ("undeclared", -32767, None), ("nan", math.nan, None),
                                 ("too high", 9100, None), ("too low", -600, None)):
            with self.subTest(name), tiles([(45, 10)], pin, hole(value), nodata=tag):
                with self.assertRaisesRegex(ValueError, "Missing or invalid terrain"):
                    earth.grid(*pin, False)

    def test_a_zero_floor_would_be_noticed(self):
        """Planted: the sampler fills holes with zero instead of refusing. The formula check must fail."""
        pin = (45.52, 10.47)
        near = plane(pin)
        hole = lambda lat, lon: np.where(np.hypot(lat-pin[0]-.01, lon-pin[1]) < .0004, -32767, near(lat, lon))
        lenient = lc.variant(('raise ValueError("Missing or invalid terrain samples")',
                              "vals = np.ma.array(np.ma.filled(vals, 0.))", 1))
        with tiles([(45, 10)], pin, hole):
            with patch.multiple(lenient, ROOT=earth.ROOT, CACHE=earth.CACHE):
                a = lc.Landing(*pin, lenient)
        lat, lon = a.nodes()
        wrong = abs(a.mm/1000-near(lat, lon)-lc.geoid(lat, lon)) > .002
        self.assertGreater(wrong.sum(), 20)
        self.assertLess(wrong.sum(), 400)

    def test_polar_request_stops_before_any_file(self):
        with patch.object(earth, "sources", side_effect=AssertionError("opened a tile")):
            for pin in ((89.95, 0), (-89.95, 20), (90, 0), (-90, 0)):
                with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, "four-tile"):
                    earth.grid(*pin, False)

    def test_water_pin_is_refused(self):
        pin = (45.52, 10.47)
        for kind in (1, 2, 3):  # ocean, lake, river
            with self.subTest(kind=kind), tiles([(45, 10)], pin, water=lambda lat, lon: np.full_like(lat, kind)):
                with self.assertRaisesRegex(ValueError, "over water"):
                    earth.grid(*pin, False)
        with tiles([(45, 10)], pin, water=lambda lat, lon: np.full_like(lat, 4)):
            with self.assertRaisesRegex(ValueError, "Missing or invalid terrain"):
                earth.grid(*pin, False)

    def test_cached_metadata_is_checked(self):
        pin, one = (45.52, 10.47), [(45, 10)]
        def edit(role, key, value):
            return lambda r: r[role].__setitem__(key, value)
        for name, message, options in (
                ("half a post east", "raster layout", dict(shift=.5)),
                ("another projection", "raster layout", dict(crs=3857)),
                ("another type", "raster layout", dict(dtype="float64")),
                ("another posting", "metadata mismatch", dict(width=2400)),
                ("hash", "identity mismatch", dict(record=edit("DEM", "sha256", "0"*64))),
                ("width", "metadata mismatch", dict(record=edit("DEM", "width", 2400))),
                ("size", "metadata mismatch", dict(record=edit("WBM", "bytes", 1))),
                ("address", "metadata mismatch", dict(record=edit("WBM", "url", "https://example.com/")))):
            with self.subTest(name):
                kind = options.pop("dtype", None)
                real = write
                def typed(path, y, x, p, values, dtype, **k):
                    real(path, y, x, p, values, kind if kind and dtype == "float32" else dtype, **k)
                with patch(f"{__name__}.write", typed), tiles(one, pin, **options):
                    with self.assertRaisesRegex(ValueError, message):
                        earth.grid(*pin, False)

    def test_download_limits_without_a_download(self):
        """The online path with a stand-in for the download. Nothing is published unless everything passes."""
        pin, want = (45.52, 10.47), earth.tile_name(45, 10)
        with tiles([(45, 10)], pin) as cache:
            stock = cache.parent/"stock"
            (cache/want).rename(stock)
            caps = []
            def deliver(url, path, cap):
                self.assertTrue(url.startswith(earth.AWS+want))
                caps.append(cap)
                shutil.copyfile(stock/path.name, path)
            with patch.object(earth, "fetch", side_effect=deliver):
                earth.grid(*pin, True)
            size = (stock/(want+"DEM.tif")).stat().st_size
            self.assertEqual(caps, [65_000_000, 65_000_000-size])
            saved = json.loads((cache/want/"source.json").read_bytes())
            self.assertEqual(saved["DEM"]["sha256"], earth.digest(stock/(want+"DEM.tif")))
            with patch.object(earth, "fetch", side_effect=AssertionError("second download")):
                earth.grid(*pin, True)

            shutil.rmtree(cache/want)
            def oversized(url, path, cap):
                deliver(url, path, cap)
                with path.open("ab") as f:
                    f.truncate(cap+1)
            with patch.object(earth, "fetch", side_effect=oversized), self.assertRaisesRegex(ValueError, "65 MB"):
                earth.grid(*pin, True)
            self.assertFalse((cache/want).exists())

            never = patch.object(earth, "fetch", side_effect=AssertionError("started a download"))
            with never, patch.object(earth.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(1, 1, 9_999_999_999)):
                with self.assertRaisesRegex(ValueError, "free space"):
                    earth.grid(*pin, True)
            with (cache/"full").open("wb") as f:
                f.truncate(1_999_995_000)  # leaves less than the 8 KB that the record file needs
            with never, self.assertRaisesRegex(ValueError, "cache full"):
                earth.grid(*pin, True)
            self.assertFalse((cache/want).exists())


class Real(unittest.TestCase):
    """The pinned Cumbrian tile and, when it is cached, the Swiss one."""
    @classmethod
    def setUpClass(cls):
        cls.sites = [s for s in lc.SITES if lc.available(*s.pin)]

    def test_h_is_H_plus_N_at_exact_posts(self):
        """Pins on a DEM post and a geoid node, so neither side interpolates. Eighths of a degree survive the
        sampler's rounding to 7 decimals. Other nodes move by up to 8 mm, which is 2 mm of height when steep."""
        worst = 0
        for lat, lon in ((54.125, -3.125), (54.5, -3.125), (54.875, -3.75), (46.125, 7.25), (46.625, 7.75), (46.875, 7.5)):
            if not lc.available(lat, lon):
                continue
            h = earth.grid(lat, lon, False)[0][256, 256]/1000
            H, N = lc.exact_post(lat, lon)
            worst = max(worst, abs(h-H-N))
            self.assertLess(abs(N-float(lc.geoid(lat, lon))), .0005)  # PROJ reads the same node
            self.assertGreater(N, 40)
        self.assertLess(worst, .0006)
        print(f"MEASURE exact_posts_worst_mm {worst*1000:.3f}")

    def test_every_node_matches_an_independent_read(self):
        for s in self.sites:
            a = lc.Landing(*s.pin)
            lat, lon = a.nodes()
            error = a.mm/1000-lc.surface(lat, lon)-lc.geoid(lat, lon)
            print(f"MEASURE nodes_worst_mm {s.name} {abs(error).max()*1000:.3f}")
            self.assertLess(abs(error).max(), .002)

    def test_frame_and_lookup(self):
        a = lc.Landing(*self.sites[0].pin)
        x, z = a.local(*lc.WGS84.fwd(a.lon, a.lat, 90, 500)[1::-1])
        self.assertLess(math.hypot(x-500, z), .01)
        x, z = a.local(*lc.WGS84.fwd(a.lon, a.lat, 0, 500)[1::-1])
        self.assertLess(math.hypot(x, z+500), .01)  # north is -Z
        lat, lon = a.world(np.array([-2048., 8.]), np.array([16., -2048.]))
        self.assertEqual(list(a.height(lat, lon)), [a.mm[258, 0]/1000, a.mm[0, 257]/1000])
        self.assertTrue((a.field(lat, lon) == a.habitat[[516, 0], [0, 514]]).all())

    def test_comparison_is_repeatable(self):
        s = self.sites[0]
        pins = s.pin, lc.neighbour(s.pin, 100, 30)
        first, again = (lc.compare(lc.Landing(*pins[0]), lc.Landing(*pins[1])) for _ in range(2))
        self.assertEqual(json.dumps(first), json.dumps(again))
        self.assertGreaterEqual(first["all"]["points"], 100)
        self.assertEqual(sum(first[k]["points"] for k in lc.SLOPES), first["all"]["points"])
        self.assertLess(first["map_offset_max_m"], .001)
        self.assertLess(first["source_difference_max_m"], .001)

    def test_a_landing_agrees_with_itself(self):
        a = lc.Landing(*self.sites[0].pin)
        same = lc.compare(a, a)
        self.assertEqual((same["all"]["bias"], same["all"]["worst"], same["water"]["disagree"]), (0, 0, 0))

    def test_planted_errors_are_caught(self):
        s = self.sites[0]
        there = lc.neighbour(s.pin, 500, 30)
        good = lc.Landing(*s.pin), lc.Landing(*there)
        clean = lc.compare(*good)["all"]
        limit = lc.LIMITS
        self.assertLess(abs(clean["bias"]), limit["bias"])
        self.assertLess(clean["rmse"], limit["rmse"])
        for name, swap in (("half post", HALF_POST), ("double geoid", DOUBLE_GEOID)):
            with self.subTest(name):
                broken = lc.variant(*swap)
                bad = lc.Landing(*s.pin, broken), lc.Landing(*there, broken)
                # One wrong landing: the pair disagrees.
                one = lc.compare(good[0], bad[1])["all"]
                self.assertTrue(abs(one["bias"]) > limit["bias"] or one["rmse"] > limit["rmse"], one)
                # Both wrong: the pair agrees, and only the independent read shows the error.
                both = lc.compare(*bad)["all"]
                self.assertLess(abs(both["bias"]), limit["bias"])
                self.assertLess(both["rmse"], limit["rmse"])
                lat, lon = bad[0].nodes()
                error = abs(bad[0].mm/1000-lc.surface(lat, lon)-lc.geoid(lat, lon)).max()
                self.assertGreater(error, 1)
                print(f"MEASURE planted {name}: one bias {one['bias']:.3f} rmse {one['rmse']:.3f}, "
                      f"both bias {both['bias']:.3f} rmse {both['rmse']:.3f}, independent {error:.2f} m")

    def test_the_live_placement_rule_is_the_one_measured(self):
        """landing_probe repeats these lines. If Codex changes them, this test asks for the probe to follow."""
        live = (REPO/"engine/app/Expedition.cpp").read_text("utf8")
        probe = (REPO/"tests/native/landing_probe.cpp").read_text("utf8")
        for line in ("h[3]>25 || h[1]>116 || flat(p)<5.0", "(.012+.16*wood*wood)*(1-h[2]/255.)", "wood = h[0]/255."):
            self.assertIn(line, live)
        for line in ("h[3]>25 || h[1]>116", "flat(p)<5.0", "(.012+.16*wood*wood)*(1-h[2]/255.)", "wood = h[0]/255."):
            self.assertIn(line, probe)
        lookup = "std::clamp(int(std::round(x/4))+512,0,1024), j = std::clamp(int(std::round(z/4))+512,0,1024)"
        self.assertIn(lookup, (REPO/"engine/app/WorldForgeNature.cpp").read_text("utf8"))
        self.assertIn(lookup, probe)

    def test_shared_vegetation_changes_only_the_vegetation(self):
        s = self.sites[0]
        there = lc.neighbour(s.pin, 100, 30)
        own, shared = lc.Landing(*there), lc.Landing(*there, lc.shared_vegetation(*s.pin))
        self.assertTrue((own.mm == shared.mm).all())
        self.assertTrue((own.habitat[..., 1:] == shared.habitat[..., 1:]).all())
        self.assertGreater((own.habitat[..., 0] != shared.habitat[..., 0]).mean(), .5)
        # At its own origin the shared pattern is the live pattern.
        home = lc.Landing(*s.pin, lc.shared_vegetation(*s.pin))
        self.assertLessEqual(abs(home.habitat.astype(int)-lc.Landing(*s.pin).habitat).max(), 1)


def measure(out):
    results = lc.measure(PROBE, TESTS)
    with out.open("x", encoding="utf8", newline="\n") as f:
        json.dump(results, f, indent=1)
    for line in lc.report(results):
        print(line)
    return all(p["within_limits"] for s in results["sites"] for p in s["pairs"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--measure", type=Path)
    args = parser.parse_args()
    ok = True
    for case in (Fixtures, Real):
        ok &= unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(case)).wasSuccessful()
    if not ok:
        raise SystemExit(1)
    if args.measure and not measure(args.measure):
        raise SystemExit("A pair of landings disagrees by more than landing_continuity.LIMITS")
