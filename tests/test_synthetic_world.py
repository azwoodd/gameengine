"""SYNTHETIC 1 km benchmark world (tools/synth/synthetic_world.py): determinism, counts, IDs, bounds.

No network, no native tools. Two generations into temporary directories must be byte-identical.
"""
import hashlib
import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/synth"))
sys.path.insert(0, str(ROOT / "tools/assetc"))
sys.path.insert(0, str(ROOT / "geo_worker"))

import synthetic_world as sw  # noqa: E402
from glb import read_glb  # noqa: E402


def tree_hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


class SyntheticWorldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="bobbin-synth-")
        cls.a = Path(cls.tmp.name) / "a"
        cls.b = Path(cls.tmp.name) / "b"
        cls.report = sw.generate(cls.a)
        sw.generate(cls.b)
        cls.manifest = json.loads((cls.a / "source/manifest.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_deterministic(self):
        ha, hb = tree_hashes(self.a), tree_hashes(self.b)
        self.assertEqual(ha, hb)
        self.assertIn("source/manifest.json", ha)
        self.assertGreater(len([k for k in ha if k.endswith(".glb")]), 150)

    def test_schema_and_world(self):
        import v3
        v3.check(self.manifest, v3.SOURCE_SCHEMA)
        world = json.loads((self.a / "world.json").read_text(encoding="utf-8"))
        self.assertEqual(world["id"], self.manifest["id"])
        self.assertEqual(world["crs"], "EPSG:27700")
        self.assertEqual(world["cell_m"], 125)
        self.assertEqual(self.manifest["cell_m"], 125)
        self.assertTrue(self.report["synthetic"])
        self.assertNotEqual(world["id"], json.loads((ROOT / "worlds/castlefield/world.json").read_text(encoding="utf-8"))["id"])

    def test_counts(self):
        m, r = self.manifest, self.report
        self.assertTrue(2000 <= len(m["placements"]) <= 10000, len(m["placements"]))
        kinds = r["placements_by_kind"]
        self.assertEqual(kinds["terrain"], 64)
        self.assertGreaterEqual(kinds["streetlight"], 1000)
        self.assertGreaterEqual(kinds["tree"], 200)
        self.assertGreaterEqual(kinds["building"] + kinds["landmark"], 300)
        self.assertGreaterEqual(kinds["landmark"], 3)
        for k in ("bench", "bollard", "bus_shelter", "litter_bin", "road", "pavement"):
            self.assertGreater(kinds[k], 0, k)
        names = {a["glb"].split("/")[-1][:-4] for a in m["assets"]}
        self.assertEqual(len([s for s in sw.arch.BUILDINGS if s[0] in names]), 10)
        self.assertLessEqual(r["max_terrain_vertices_per_cell"], 10000)
        self.assertEqual(len(m["features"]["spawns"]), 1)
        self.assertEqual(len(m["features"]["vehicles"]), 1)
        self.assertEqual(len(m["features"]["water"]), 1)
        self.assertGreaterEqual(len(m["features"]["water"][0]["exits"]), 4)
        self.assertEqual(len(m["features"]["roads"]), 20)
        self.assertEqual(len(m["collections"]), 64)

    def test_assets_lod_collision(self):
        by = {a["glb"].split("/")[-1][:-4]: a for a in self.manifest["assets"]}
        for s in sw.arch.BUILDINGS + sw.arch.LANDMARKS:
            self.assertEqual(by[s[0]]["collision"], "mesh")
            self.assertEqual(by[s[0]]["lod"]["ratios"], [0.5, 0.25])
        for name, (_, col) in sw.arch.PROPS.items():
            self.assertEqual(by[name]["collision"], col)
            self.assertIsNotNone(by[name]["lod"])
        for n, a in by.items():
            if n.startswith(("terrain_", "road_", "pavement_")):
                self.assertEqual(a["collision"], "mesh", n)
        mats = {m["id"]: m for m in self.manifest["materials"]}
        for a in self.manifest["assets"]:
            for mid in a["materials"]:
                self.assertIn(mid, mats)
        for m in self.manifest["materials"]:
            self.assertEqual(m["id"], str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:material:" + m["name"])))
            for rel in m["textures"].values():
                if rel:
                    self.assertTrue((self.a / "source" / rel).is_file(), rel)

    def test_ids_unique(self):
        m = self.manifest
        ids = [m["id"]] + [x["id"] for x in m["materials"]] + [x["id"] for x in m["assets"]] + \
            [x["id"] for x in m["placements"]] + list(m["collections"]) + \
            [f["id"] for lst in m["features"].values() for f in lst]
        self.assertEqual(len(ids), len(set(ids)))
        for i in ids:
            self.assertEqual(str(uuid.UUID(i)), i)
        members = [p for v in m["collections"].values() for p in v]
        self.assertEqual(sorted(members), sorted(p["id"] for p in m["placements"]))

    def test_placements_inside_world(self):
        assets = {a["id"] for a in self.manifest["assets"]}
        for p in self.manifest["placements"]:
            x, y, z = p["position_m"]
            self.assertTrue(0.0 <= x < 1000.0 and 0.0 <= y < 1000.0, p)
            self.assertTrue(-50 < z < 100, p)
            self.assertIn(p["asset"], assets)
            self.assertAlmostEqual(sum(q * q for q in p["rotation_xyzw"]), 1.0, places=6)
        for f in self.manifest["features"]["spawns"] + self.manifest["features"]["vehicles"]:
            x, y, _ = f["position_m"]
            self.assertTrue(0.0 <= x < 1000.0 and 0.0 <= y < 1000.0)

    def test_terrain_cells_tile_and_seams(self):
        """Terrain cells cover 125 m each and share bit-identical edge heights with neighbours."""
        src = self.a / "source"
        by = {a["glb"].split("/")[-1][:-4]: a for a in self.manifest["assets"]}
        edges = {}
        for ci in range(8):
            for cj in range(8):
                _, prims = read_glb((src / by[f"terrain_{ci}_{cj}"]["glb"]).read_bytes())
                pts = [p["POSITION"] for p in prims]
                import numpy as np
                pts = np.concatenate(pts)
                # glTF: x east, y up, z = -north (relative to the cell's SW corner)
                self.assertLessEqual(pts[:, 0].max(), 125.0 + 1e-4)
                self.assertGreaterEqual(-pts[:, 2].min(), 0.0 - 1e-4)
                east = {round(float(p[2]), 4): float(p[1]) for p in pts if abs(p[0] - 125.0) < 1e-4}
                west = {round(float(p[2]), 4): float(p[1]) for p in pts if abs(p[0]) < 1e-4}
                edges[ci, cj] = (east, west)
        for ci in range(7):
            for cj in range(8):
                e, w = edges[ci, cj][0], edges[ci + 1, cj][1]
                for k in set(e) & set(w):
                    self.assertEqual(e[k], w[k])

    def test_vehicle_definition(self):
        v = self.manifest["features"]["vehicles"][0]
        self.assertEqual((self.a / "source" / v["definition"]).read_bytes(),
                         (ROOT / "data/vehicles/hatchback.json").read_bytes())

    def test_committed_world_matches_generator(self):
        """worlds/synthetic/source/manifest.json, if present, is what the generator produces."""
        committed = ROOT / "worlds/synthetic/source/manifest.json"
        if not committed.exists():
            self.skipTest("worlds/synthetic not generated")
        self.assertEqual(committed.read_bytes(), (self.a / "source/manifest.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
