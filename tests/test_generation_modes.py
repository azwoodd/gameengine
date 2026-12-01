"""V1.4 brief §11: geographic generation modes on the real Castlefield cache (skipped without data/cache or GIS deps).

full      V1.3 procedural detail (no reference records, no "mode" key: V1.3-identical output)
blockout  simple building volumes, road ribbons, water walls, reference records
reference terrain, water surfaces, reference records (no generated infrastructure)
terrain   terrain, water surfaces

Run: python -B -m unittest tests.test_generation_modes -v
"""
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
PUBLISHED_GEOMETRY = {"road", "bridge", "building", "water_wall", "tree"}


@unittest.skipUnless(DEPS and CACHE, "real Castlefield cache (data/cache) and rasterio/pyproj not available")
class GenerationModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import generate as G
        cls.G = G
        cls.tmp = tempfile.TemporaryDirectory(prefix="bobbin-modes-")
        plans, present = G.setup(str(WORLD), True)
        cls.docs = {}
        for mode in G.MODES:
            root = Path(cls.tmp.name) / mode / "source"
            root.mkdir(parents=True)
            doc, _ = G.run_chunk(str(WORLD), plans, present, (0, 0), out_root=root, mode=mode)
            cls.docs[mode] = doc
        root = Path(cls.tmp.name) / "full_refs" / "source"
        root.mkdir(parents=True)
        cls.docs["full_refs"], _ = G.run_chunk(str(WORLD), plans, present, (0, 0), out_root=root, references=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def kinds(self, mode):
        return {r["kind"] for r in self.docs[mode]["records"]}

    def test_full_is_unchanged(self):
        doc = self.docs["full"]
        self.assertNotIn("mode", doc)
        self.assertNotIn("reference", self.kinds("full"))
        self.assertNotIn("references", doc["report"]["counts"])
        self.assertTrue({"building", "road", "tree", "terrain"} <= self.kinds("full"))

    def test_terrain_only(self):
        self.assertEqual(self.docs["terrain"]["mode"], "terrain")
        self.assertFalse(self.kinds("terrain") & (PUBLISHED_GEOMETRY | {"reference", "road_feature"}))
        self.assertIn("terrain", self.kinds("terrain"))
        self.assertIn("spawn", self.kinds("terrain"))          # still playable

    def test_reference_layout(self):
        k = self.kinds("reference")
        self.assertFalse(k & (PUBLISHED_GEOMETRY | {"road_feature"}))
        cats = {r["category"] for r in self.docs["reference"]["records"] if r["kind"] == "reference"}
        self.assertTrue({"road_centreline", "building_footprint", "rail_centreline", "water_edge"} <= cats, cats)
        for r in self.docs["reference"]["records"]:
            if r["kind"] == "reference":
                self.assertNotIn("placement", r)               # never published
                self.assertNotIn("feature_list", r)
                self.assertGreaterEqual(len(r["reference"]["points_m"]), 2)
        # railways are referenced at every level, although ground-level rail is not generated as meshes
        self.assertGreater(self.docs["reference"]["report"]["counts"]["references"], 0)

    def test_blockout(self):
        k = self.kinds("blockout")
        self.assertIn("building", k)
        self.assertNotIn("tree", k)
        blocks = [r for r in self.docs["blockout"]["records"] if r["kind"] == "building"]
        full = [r for r in self.docs["full"]["records"] if r["kind"] == "building"]
        self.assertEqual([r["id"] for r in blocks], [r["id"] for r in full])    # same identities: promotable
        self.assertTrue(all(r["meta"].get("blockout") for r in blocks))
        self.assertIn("reference", k)

    def test_reference_ids_stable_across_modes(self):
        ref = {r["id"] for r in self.docs["reference"]["records"] if r["kind"] == "reference"}
        blk = {r["id"] for r in self.docs["blockout"]["records"] if r["kind"] == "reference"}
        fr = {r["id"] for r in self.docs["full_refs"]["records"] if r["kind"] == "reference"}
        self.assertEqual(ref, blk)
        self.assertEqual(ref, fr)
        self.assertEqual(self.docs["full_refs"]["mode"], "full")


if __name__ == "__main__":
    unittest.main()
