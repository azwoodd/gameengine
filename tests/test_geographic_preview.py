"""Derived preview invariants: no fabricated terrain, shared samples and protected authored cells."""
import importlib.util
from pathlib import Path
import sys
import unittest
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "geo_worker"))
spec = importlib.util.spec_from_file_location("geographic_preview", ROOT / "geo_worker/preview.py")
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class PreviewTests(unittest.TestCase):
    def test_adjacent_tiles_share_heights_and_normal_apron(self):
        plane = lambda x, y: x * .03 + y * .01 + 17
        a = preview.make_tile(plane, -1000, 0, set(), 125)
        b = preview.make_tile(plane, 0, 0, set(), 125)
        aa = np.array(a["heights"]).reshape(35, 35)
        bb = np.array(b["heights"]).reshape(35, 35)
        np.testing.assert_array_equal(aa[:, -3:], bb[:, :3])
        self.assertEqual(sum(a["quads"]), 1024)

    def test_missing_data_is_not_zero_filled(self):
        a = preview.make_tile(lambda x, y: np.where(x < 400, 20, np.nan), 0, 0, set(), 125)
        self.assertIn(None, a["heights"])
        self.assertEqual(a["known_quads"], 12 * 32)
        self.assertEqual(sum(a["quads"]), a["known_quads"])

    def test_published_cells_are_excluded(self):
        a = preview.make_tile(lambda x, y: x * 0 + 20, -1000, -1000, {(-1, -1)}, 125)
        self.assertEqual(a["known_quads"], 1024)
        self.assertEqual(a["drawn_quads"], 1024 - 16)
        self.assertTrue(all(v == preview.PUBLISHED for v in np.array(a["quads"]).reshape(32, 32)[-4:, -4:].ravel()))
        self.assertEqual(a["published_quads"], 16)

    def test_non_aligned_cell_protects_intersecting_quads(self):
        a = preview.make_tile(lambda x, y: x * 0, 0, 0, {(0, 0)}, 100)
        self.assertEqual(a["drawn_quads"], 1024 - 16)

    def test_cache_path_cannot_escape(self):
        root = ROOT / "data/cache"
        self.assertEqual(preview.cache_path(root, "data/cache/ea/terrain.tif"), (root / "ea/terrain.tif").resolve())
        for path in ("../private", "data/cache/../../../private", "C:/private"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                preview.cache_path(root, path)

    def test_empty_clipped_vector_is_ignored(self):
        import shapely
        tile = preview.make_tile(lambda x, y: x * 0, 0, 0, set(), 125)
        # Bounding box touches the tile but the line itself remains outside it.
        line = shapely.LineString([(-2, 2), (2, -2.1)])
        preview.add_lines(tile, [(line, "road")], shapely.STRtree([line]), lambda x, y: x * 0)
        self.assertEqual(tile["lines"], [])

    def test_lines_are_clipped_out_of_published_cells(self):
        import shapely
        tile = preview.make_tile(lambda x, y: x * 0, 0, 0, set(), 125)
        line = shapely.LineString([(10, 60), (400, 60)])
        preview.add_lines(tile, [(line, "road")], shapely.STRtree([line]), lambda x, y: x * 0,
                          preview.protected_area({(0, 0)}, 125))
        xs = [v for seg in tile["lines"] for v in (seg[1], seg[4])]
        self.assertTrue(xs and min(xs) >= 125 - 1e-6)

    def test_layered_terrain_marks_sources_and_never_invents(self):
        from sources import Raster
        fine = lambda x, y: np.where(np.asarray(x) < 500, 20.0, np.nan)
        coarse = Raster(np.full((40, 40), 30.0), -500, 1500, 50.0)   # covers x -500..1500, y -500..1500
        a = preview.make_tile(preview.LayeredTerrain(fine, coarse), 0, 0, set(), 125)
        q = np.array(a["quads"]).reshape(32, 32)
        self.assertTrue((q[:, :15] == preview.EA1M).all())
        self.assertTrue((q[:, 17:] == preview.T50).all())
        self.assertEqual(a["missing_quads"], 0)
        far = preview.make_tile(preview.LayeredTerrain(fine, coarse), 2000, 2000, set(), 125)
        self.assertEqual(far["missing_quads"], 1024)
        self.assertTrue(all(v is None for v in far["heights"]))

    def test_blocks_heights_and_ownership(self):
        import shapely
        tile = preview.make_tile(lambda x, y: x * 0 + 5, 0, 0, set(), 125)
        polys = [(shapely.box(100, 100, 120, 110), {"height": 21.0}),
                 (shapely.box(300, 300, 310, 330), {"num_floors": 4}),
                 (shapely.box(600, 600, 612, 612), {}),
                 (shapely.box(990, 500, 1020, 520), {"height": 9.0}),   # centroid in the next tile
                 (shapely.box(130, 130, 140, 140), {"height": 9.0})]    # inside a published cell
        preview.add_blocks(tile, polys, shapely.STRtree([p for p, _ in polys]), lambda x, y: x * 0 + 5,
                           preview.protected_area({(1, 1)}, 125))
        self.assertEqual([(b[0], b[1], b[2]) for b in tile["blocks"]], [(5, 26, 0), (5, 17.8, 0), (5, 13.0, 1)])
        for b in tile["blocks"]:
            n = len(b[3]) // 2
            self.assertEqual(len(b[4]), 3 * (n - 2))
            self.assertTrue(all(0 <= k < n for k in b[4]))


if __name__ == "__main__":
    unittest.main()
