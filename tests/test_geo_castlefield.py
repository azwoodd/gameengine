"""Integration tests on the real Castlefield cache (skipped when data/cache or GIS deps are absent).

Needs: data/cache populated by geo_worker/acquire.py, rasterio, pyproj, shapely, numpy.
Run: python -B -m unittest tests.test_geo_castlefield -v
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / "worlds/castlefield"
sys.path.insert(0, str(ROOT / "geo_worker"))

try:
    import numpy  # noqa: F401
    import pyproj  # noqa: F401
    import rasterio  # noqa: F401
    import shapely  # noqa: F401
    DEPS = True
except ImportError:
    DEPS = False

CACHE = (ROOT / "data/cache/ea/index.json").exists() and (ROOT / "data/cache/ea/dtm").exists()


def digest_tree(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


@unittest.skipUnless(DEPS and CACHE, "real Castlefield cache (data/cache) and rasterio/pyproj not available")
class CastlefieldCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from generate import setup
        cls.plans, cls.present = setup(WORLD, offline=True)

    def test_provenance_gate(self):
        from provenance import validate, required_contexts
        prov = json.loads((WORLD / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(validate(prov, required_contexts(WORLD)), [])
        keys = {d["key"] for d in prov["datasets"]}
        self.assertTrue({"ea_dtm", "ea_dsm"} <= keys)

    def test_h0_fixed_from_dtm(self):
        import numpy as np
        world = json.loads((WORLD / "world.json").read_text(encoding="utf-8"))
        src = self.plans.src
        h0 = world["h0"]
        # min DTM over the two buffered contexts (authoring frame: x -25..525, y -25..275)
        r = src.dtm
        xs = r.x0 + (np.arange(r.data.shape[1]) + 0.5)
        ys = r.y1 - (np.arange(r.data.shape[0]) + 0.5)
        m = ((xs >= -25) & (xs < 525))[None, :] & ((ys >= -25) & (ys < 275))[:, None]
        self.assertEqual(round(float(np.nanmin(r.data[m])) + h0), h0)
        self.assertEqual(float(np.isnan(r.data[m]).mean()), 0.0)

    def test_order_independence_and_offline_rerun(self):
        from generate import run_chunk, order_test
        res = order_test(WORLD, (0, 0), (1, 0), offline=True)
        self.assertTrue(res["identical_outputs"], res["differing_files"][:5])
        self.assertTrue(res["terrain_east_west_equal"])
        self.assertEqual(res["duplicate_ids_across_chunks"], [])
        self.assertEqual(res["road_split_vertices_only_one_side_on_shared_edge"], [])
        published = WORLD / "source/chunks"
        if (published / "c_0_0/chunk.json").exists() and (published / "c_1_0/chunk.json").exists():
            with tempfile.TemporaryDirectory() as td:
                root = Path(td) / "source"
                root.mkdir()
                (root / "overrides.json").write_text((WORLD / "source/overrides.json").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
                for c in ((0, 0), (1, 0)):
                    run_chunk(WORLD, self.plans, self.present, c, out_root=root)
                fresh = digest_tree(root / "chunks")
                pub = {k: v for k, v in digest_tree(published).items() if k.startswith("c_0_0/") or k.startswith("c_1_0/")}
                self.assertEqual(fresh, pub, "published chunks are not reproducible from the cache")


if __name__ == "__main__":
    unittest.main()
