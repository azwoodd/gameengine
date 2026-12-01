"""V1.4 coverage-aware geographic cache (geo_worker/geocache.py): small/large/unrelated/overlapping projects,
multiple EA tiles, missing coverage, interrupted downloads and tampered extracts. Standard library only."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "geo_worker"))
spec = importlib.util.spec_from_file_location("geocache", ROOT / "geo_worker/geocache.py")
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)

SMALL = [-2.2600, 53.4735, -2.2520, 53.4765]
LARGE = [-2.2700, 53.4690, -2.2400, 53.4820]
ELSEWHERE = [-1.5600, 53.7900, -1.5400, 53.8000]     # Leeds


def make_extract(dataset_dir, name, bbox, features=3, legacy=False):
    d = Path(dataset_dir) if legacy else Path(dataset_dir) / "extracts" / name
    d.mkdir(parents=True, exist_ok=True)
    fc = {"type": "FeatureCollection", "features": [{"id": f"f{k}"} for k in range(features)]}
    (d / "features.geojson").write_text(json.dumps(fc), encoding="utf-8")
    sel = {"bbox_wgs84": bbox, "features_sha256": hashlib.sha256((d / "features.geojson").read_bytes()).hexdigest()}
    (d / "selection.json").write_text(json.dumps(sel), encoding="utf-8")
    return d


class Extracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ds = Path(self.tmp.name) / "buildings-building"

    def tearDown(self):
        self.tmp.cleanup()

    def test_small_then_large_does_not_reuse_the_small_extract(self):
        make_extract(self.ds, "small", SMALL)
        self.assertIsNotNone(G.find_extract(self.ds, SMALL))
        self.assertIsNone(G.find_extract(self.ds, LARGE))           # V1.3 reused it: data missing at the edges

    def test_large_then_small_reuses_the_covering_extract(self):
        big = make_extract(self.ds, "large", LARGE)
        self.assertEqual(G.find_extract(self.ds, SMALL), big)

    def test_smallest_covering_extract_is_chosen_and_unrelated_ignored(self):
        make_extract(self.ds, "large", LARGE)
        small = make_extract(self.ds, "small", SMALL)
        make_extract(self.ds, "leeds", ELSEWHERE)
        self.assertEqual(G.find_extract(self.ds, [-2.2590, 53.4740, -2.2530, 53.4760]), small)
        self.assertEqual(G.find_extract(self.ds, ELSEWHERE).name, "leeds")

    def test_overlapping_but_not_containing_is_not_reused(self):
        make_extract(self.ds, "small", SMALL)
        shifted = [SMALL[0] + 0.004, SMALL[1], SMALL[2] + 0.004, SMALL[3]]
        self.assertIsNone(G.find_extract(self.ds, shifted))

    def test_tampered_or_interrupted_extract_is_never_reused(self):
        d = make_extract(self.ds, "large", LARGE)
        (d / "features.geojson").write_text('{"type": "FeatureCollection", "features": []}', encoding="utf-8")
        self.assertIsNone(G.find_extract(self.ds, SMALL))
        d2 = make_extract(self.ds, "partial", LARGE)
        (d2 / "features.geojson").unlink()
        self.assertIsNone(G.find_extract(self.ds, SMALL))

    def test_v13_extract_is_still_found(self):
        legacy = make_extract(self.ds, None, LARGE, legacy=True)
        self.assertEqual(G.find_extract(self.ds, SMALL), legacy)

    def test_extract_keys(self):
        k1 = G.extract_key("overture", "2026-11-18.0", "buildings/building", SMALL)
        self.assertEqual(k1, G.extract_key("overture", "2026-11-18.0", "buildings/building", list(SMALL)))
        for other in (G.extract_key("overture", "2026-12-01.0", "buildings/building", SMALL),
                      G.extract_key("overture", "2026-11-18.0", "base/water", SMALL),
                      G.extract_key("overture", "2026-11-18.0", "buildings/building", LARGE),
                      G.extract_key("overture", "2026-11-18.0", "buildings/building", SMALL, version=2)):
            self.assertNotEqual(k1, other)


class ProjectSources(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a = Path(self.tmp.name) / "a"
        self.b = Path(self.tmp.name) / "b"
        self.a.mkdir()
        self.b.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_projects_are_independent(self):
        G.update_sources(self.a, "ea", {"products": {"dtm": {"tiles": [{"tile_label": "SJ89nw"}]}}})
        G.update_sources(self.b, "ea", {"products": {"dtm": {"tiles": [{"tile_label": "SE23ne"}]}}})
        G.update_sources(self.a, "overture", {"release": "r", "datasets": {"buildings-building": "data/x"}})
        self.assertEqual(G.ea_index(self.a)["products"]["dtm"]["tiles"][0]["tile_label"], "SJ89nw")
        self.assertEqual(G.ea_index(self.b)["products"]["dtm"]["tiles"][0]["tile_label"], "SE23ne")
        self.assertEqual(set(G.read_sources(self.a)), {"version", "ea", "overture"})   # sections merged

    def test_v13_projects_fall_back_to_the_shared_index(self):
        cache = Path(self.tmp.name) / "cache"
        (cache / "ea").mkdir(parents=True)
        (cache / "ea" / "index.json").write_text('{"products": {"dtm": {"tiles": []}}}', encoding="utf-8")
        self.assertIn("products", G.ea_index(self.a, cache))
        with self.assertRaises(SystemExit):
            G.ea_index(self.b, Path(self.tmp.name) / "empty")


class RasterCoverage(unittest.TestCase):
    def tile(self, x0, y0):
        return {"bounds_bng": [x0, y0, x0 + 5000, y0 + 5000]}

    def test_multiple_tiles_and_missing_coverage(self):
        two = {"products": {"dtm": {"tiles": [self.tile(380000, 395000), self.tile(385000, 395000)]}}}
        self.assertEqual(G.raster_covers(two, [384000, 397000, 386000, 398500]), [])       # spans both tiles
        one = {"products": {"dtm": {"tiles": [self.tile(380000, 395000)]}}}
        self.assertTrue(G.raster_covers(one, [384000, 397000, 386000, 398500]))
        gap = {"products": {"dtm": {"tiles": [self.tile(380000, 395000), self.tile(385000, 400000)]}}}
        self.assertTrue(G.raster_covers(gap, [384000, 399000, 386000, 401000]))           # L-shaped hole
        self.assertTrue(G.raster_covers({"products": {"dsm": {"tiles": []}}}, [0, 0, 1, 1]))


class Downloads(unittest.TestCase):
    def test_interrupted_archive_is_detected(self):
        try:
            import requests  # noqa: F401  (acquire.py imports it lazily; the helper itself needs only zipfile)
        except ImportError:
            pass
        sys.path.insert(0, str(ROOT / "geo_worker"))
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "t.zip"
            with zipfile.ZipFile(good, "w") as z:
                z.writestr("SJ89nw_DTM_1m.tif", b"x" * 100000)
            data = good.read_bytes()
            cut = Path(tmp) / "cut.zip"
            cut.write_bytes(data[: len(data) // 2])
            spec2 = importlib.util.spec_from_file_location("acquire_mod", ROOT / "geo_worker/acquire.py")
            A = importlib.util.module_from_spec(spec2)
            spec2.loader.exec_module(A)
            self.assertTrue(A._zip_ok(good))
            self.assertFalse(A._zip_ok(cut))


if __name__ == "__main__":
    unittest.main()
