"""V1.4 brief §10: chunk manager states, ranges, batch planning and the persistent batch file (no Blender)."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_chunk_manager_t", ROOT / "blender_addon/services/chunk_manager.py")
CM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CM)
sys.path.insert(0, str(ROOT / "geo_worker"))
from grid import bounds as grid_bounds  # noqa: E402

WORLD = {"version": 1, "id": "w", "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
         "chunk_m": 250, "cell_m": 125, "buffer_m": 25}
GEO = {"acquire_chunks": [[0, 0], [1, 0]], "acquire_margin_m": 100}


class States(unittest.TestCase):
    def test_context_matches_worker_grid(self):
        for i, j in ((0, 0), (-3, 2), (5, -7)):
            self.assertEqual(CM.context_box(WORLD, i, j), grid_bounds(WORLD, i, j)["context"])

    def test_acquired_area(self):
        self.assertEqual(sorted(CM.acquired_chunks(WORLD, GEO)), [(0, 0), (1, 0)])
        big = {"acquire_chunks": [[-1, -1], [2, 1]], "acquire_margin_m": 0}
        self.assertEqual(len(CM.acquired_chunks(WORLD, big)), 12)           # the rectangle hull, negative too
        self.assertTrue(CM.is_available(WORLD, big, -1, 0))
        self.assertFalse(CM.is_available(WORLD, big, 3, 0))
        self.assertEqual(CM.acquired_chunks(WORLD, {}), [])

    def test_rows_and_priority(self):
        disk = [{"i": 0, "j": 0, "status": "complete", "locked": 2, "placements": 10},
                {"i": 5, "j": 5, "status": "complete", "locked": 0, "placements": 1}]
        rows = CM.rows(WORLD, GEO, disk, loaded=[(0, 0)], modified=[(0, 0)], published=[(0, 0)],
                       failed={"1,0": "worker refused"}, extra=[(2, 0)])
        self.assertEqual(rows[(0, 0)]["flags"], {"generated", "locked", "loaded", "modified", "published"})
        self.assertEqual(rows[(0, 0)]["primary"], "modified")
        self.assertEqual(rows[(1, 0)]["primary"], "failed")
        self.assertEqual(rows[(1, 0)]["error"], "worker refused")
        self.assertEqual(rows[(2, 0)]["primary"], "not_acquired")
        self.assertEqual(rows[(5, 5)]["primary"], "generated")     # generated earlier, outside today's area
        rows = CM.rows(WORLD, GEO, disk, generating=(1, 0))
        self.assertEqual(rows[(1, 0)]["primary"], "generating")


class Expansion(unittest.TestCase):
    def test_expand_keeps_everything_else(self):
        geo = dict(GEO, vector_alignment_offset_m=[-0.5, -2.5], h0_reason="x")
        new, added = CM.expanded_geo(geo, CM.rect(-1, -1, 1, 0))
        self.assertEqual(sorted(added), [(-1, -1), (-1, 0), (0, -1), (1, -1)])
        self.assertEqual(new["vector_alignment_offset_m"], [-0.5, -2.5])
        self.assertEqual(len(new["acquire_chunks"]), 6)
        self.assertEqual(new["expansions"][-1]["added"], [[-1, -1], [0, -1], [1, -1], [-1, 0]])
        self.assertEqual(geo["acquire_chunks"], [[0, 0], [1, 0]])          # input not modified
        self.assertTrue(CM.is_available(WORLD, new, -1, -1))
        same, none = CM.expanded_geo(new, [(0, 0)])
        self.assertEqual(none, [])
        self.assertEqual(len(same["expansions"]), 1)


class Batches(unittest.TestCase):
    def setUp(self):
        disk = [{"i": 0, "j": 0, "status": "complete", "locked": 0}]
        geo = {"acquire_chunks": [[-1, 0], [2, 1]], "acquire_margin_m": 0}
        self.rows = CM.rows(WORLD, geo, disk, loaded=[(0, 0)])
        self.geo = geo

    def test_rect_missing_and_plan(self):
        self.assertEqual(CM.rect(1, 1, 0, 0), [(0, 0), (1, 0), (0, 1), (1, 1)])
        with self.assertRaises(ValueError):
            CM.rect(0, 0, 100, 100)
        miss = CM.missing(self.rows)
        self.assertEqual(len(miss), 7)
        self.assertNotIn((0, 0), miss)
        queue, skipped = CM.plan_batch([(0, 0), (1, 0), (1, 0), (9, 9)], self.rows)
        self.assertEqual(queue, [(1, 0)])
        self.assertIn("already generated", skipped[(0, 0)])
        self.assertIn("outside the acquired area", skipped[(9, 9)])
        queue, _ = CM.plan_batch([(0, 0)], self.rows, force=True)
        self.assertEqual(queue, [(0, 0)])                              # explicit regeneration only
        rows = CM.rows(WORLD, self.geo, [{"i": 0, "j": 0, "status": "complete", "locked": 0}], loaded=[(0, 0)],
                       modified=[(0, 0)])
        queue, skipped = CM.plan_batch([(0, 0)], rows, force=True)
        self.assertEqual(queue, [])
        self.assertIn("unpublished edits", skipped[(0, 0)])

    def test_persistent_batch_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(CM.load_batch(tmp))
            b = CM.new_batch([(1, 0), (2, 0), (-1, 0)], mode="reference")
            CM.record_result(b, (1, 0), True, 42.0)
            CM.record_result(b, (2, 0), False, 3.0, "worker refused: provenance")
            b["status"] = "paused"
            CM.save_batch(tmp, b)
            again = CM.load_batch(tmp)
            self.assertEqual(again["mode"], "reference")
            self.assertEqual(CM.remaining(again), [(2, 0), (-1, 0)])      # failed chunk retried on resume
            self.assertTrue(CM.resumable(again))
            CM.record_result(again, (2, 0), True, 40.0)
            CM.record_result(again, (-1, 0), True, 38.0)
            self.assertEqual(again["failed"], {})
            self.assertFalse(CM.resumable(again))
            CM.batch_path(tmp).write_text("{broken", encoding="utf-8")
            self.assertIsNone(CM.load_batch(tmp))

    def test_estimates(self):
        s, b = CM.estimate(3)
        self.assertEqual((s, b), (3 * CM.DEFAULT_SECONDS, 3 * CM.DEFAULT_BYTES))
        s, b = CM.estimate(4, {"0,0": 30.0, "1,0": 50.0}, [10 << 20, 30 << 20])
        self.assertEqual((s, b), (160.0, 80 << 20))
        self.assertIn("min", CM.describe_estimate(160.0, 80 << 20))


if __name__ == "__main__":
    unittest.main()
