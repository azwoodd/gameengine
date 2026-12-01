"""Offline tests for geo_worker (synthetic inputs; no network, no GIS runtime beyond numpy/shapely).

Run: python -B -m unittest tests.test_geo_worker -v
"""
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "geo_worker"))

try:
    import numpy as np
    import shapely  # noqa: F401
    HAVE_DEPS = True
except ImportError:  # pragma: no cover
    HAVE_DEPS = False


def tree_digest(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


class GridTests(unittest.TestCase):
    def test_grid_cli_unchanged(self):
        out = subprocess.run([sys.executable, "-B", str(ROOT / "geo_worker/grid.py"), "0", "0"],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), {"crs": "EPSG:27700", "tile": [0, 0], "bounds": [383000, 397500, 383250, 397750],
                                           "context": [382975, 397475, 383275, 397775], "h0": None,
                                           "ownership": "half-open"})

    def test_castlefield_windows(self):
        from grid import bounds
        world = json.loads((ROOT / "worlds/castlefield/world.json").read_text(encoding="utf-8"))
        self.assertEqual(world["id"], "b0682fd8-4ac7-4461-a097-a3cda8af455f")
        self.assertEqual(bounds(world, 0, 0)["context"], [382975, 397475, 383275, 397775])
        self.assertEqual(bounds(world, 1, 0)["bounds"], [383250, 397500, 383500, 397750])
        self.assertIsInstance(world["h0"], (int, float))

    @unittest.skipUnless(HAVE_DEPS, "numpy/shapely required")
    def test_half_open_ownership_negative(self):
        from common import chunk_of
        cases = {(-0.01, 0.0): (-1, 0), (0.0, 0.0): (0, 0), (249.999, 0): (0, 0), (250.0, 0): (1, 0),
                 (-250.0, -250.0): (-1, -1), (-250.01, -0.001): (-2, -1), (-125.0, 124.99): (-1, 0)}
        for (x, y), want in cases.items():
            self.assertEqual(chunk_of(x, y, 250), want, (x, y))


@unittest.skipUnless(HAVE_DEPS, "numpy/shapely required")
class IdTests(unittest.TestCase):
    def test_stable_ids(self):
        from common import stable_id, material_id
        a = stable_id("overture", "abc", "asset")
        self.assertEqual(a, str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:overture:abc:asset")))
        self.assertEqual(a, stable_id("overture", "abc", "asset"))
        self.assertNotEqual(a, stable_id("overture", "abc", "placement"))
        self.assertEqual(material_id("brick"), str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:material:brick")))


@unittest.skipUnless(HAVE_DEPS, "numpy/shapely required")
class SplitTests(unittest.TestCase):
    def test_split_vertex_shared(self):
        from common import split_polyline_on_grid, partition_by_chunk
        pts = [(240.123, 10.5), (261.987, 30.25), (510.0, -3.0)]
        v = split_polyline_on_grid(pts, 250, max_step=2.0)
        runs = partition_by_chunk(v, 250)
        self.assertEqual([c for c, _ in runs], [(0, 0), (1, 0), (1, -1), (2, -1)])
        for (_, a), (_, b) in zip(runs, runs[1:]):
            self.assertEqual(a[-1], b[0])                  # same vertex object closes one run, opens next
            self.assertEqual(v[a[-1]][4], "grid")
        # recomputing from the reversed-direction caller still yields bit-identical split points
        v2 = split_polyline_on_grid(pts, 250, max_step=2.0)
        self.assertEqual([x[:2] for x in v if x[4] == "grid"], [x[:2] for x in v2 if x[4] == "grid"])
        g = [x for x in v if x[4] == "grid"]
        self.assertEqual(g[0][0], 250.0)


@unittest.skipUnless(HAVE_DEPS, "numpy/shapely required")
class GlbTests(unittest.TestCase):
    def test_roundtrip_profile(self):
        from glb import write_glb, read_glb, to_gltf
        pos = to_gltf([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 1]])
        prim = {"positions": pos, "normals": [[0, 1, 0]] * 4, "uvs": [[0, 0], [1, 0], [1, 1], [0, 1]],
                "indices": [0, 1, 2, 0, 2, 3]}
        data = write_glb([prim, prim], ["brick", "glass"])
        self.assertEqual(len(data) % 4, 0)
        meta, prims = read_glb(data)
        self.assertEqual(len(meta["scenes"]), 1)
        self.assertEqual(meta["nodes"], [{"mesh": 0}])
        self.assertEqual([m["name"] for m in meta["materials"]], ["brick", "glass"])
        self.assertNotIn("images", meta)
        self.assertNotIn("extensionsUsed", meta)
        self.assertTrue(np.array_equal(prims[1]["POSITION"], np.asarray(pos, dtype=np.float32)))
        self.assertEqual(prims[0]["INDICES"].dtype, np.dtype("<u4"))
        # authoring (x east, y north, z up) -> glTF (x, z, -y)
        self.assertEqual(list(prims[0]["POSITION"][3]), [0.0, 1.0, -1.0])
        self.assertEqual(data, write_glb([prim, prim], ["brick", "glass"]))   # deterministic bytes

    def test_rejects_bad(self):
        from glb import write_glb, read_glb
        prim = {"positions": [[0, 0, 0]] * 3, "normals": [[0, 1, 0]] * 3, "uvs": [[0, 0]] * 3, "indices": [0, 1, 3]}
        with self.assertRaises(ValueError):
            write_glb([prim], ["a"])
        good = write_glb([dict(prim, indices=[0, 1, 2])], ["a"])
        with self.assertRaises(ValueError):
            read_glb(good[:-4])


@unittest.skipUnless(HAVE_DEPS, "numpy/shapely required")
class GenerationTests(unittest.TestCase):
    """Synthetic world: generation order, seams, ownership, overrides."""

    def gen(self, root, order, src=None, force=False):
        import synthetic
        from generate import run_chunk
        wd = synthetic.world_dir(root)
        plans = synthetic.plans(src)
        docs = {}
        for c in order:
            docs[c] = run_chunk(wd, plans, False, c, force=force)[0]
        return wd, docs

    def test_order_independence_and_seams(self):
        from glb import read_glb
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            wa, da = self.gen(a, [(0, 0), (1, 0)])
            wb, db = self.gen(b, [(1, 0), (0, 0)])
            self.assertEqual(tree_digest(wa / "source"), tree_digest(wb / "source"))
            # rerun is byte-identical too
            wa2, _ = self.gen(a, [(0, 0), (1, 0)], force=True)
            self.assertEqual(tree_digest(wa / "source"), tree_digest(wb / "source"))
            d0, d1 = da[(0, 0)], da[(1, 0)]
            self.assertEqual(d0["report"]["seams"]["east"]["sha256_f32"], d1["report"]["seams"]["west"]["sha256_f32"])

            # absolute terrain vertices on x = 250 from both sides are identical (placement + float32 local)
            def edge(doc, x):
                pts = set()
                for r in doc["records"]:
                    if r["kind"] != "terrain":
                        continue
                    _, prims = read_glb((wa / "source" / r["asset"]["glb"]).read_bytes())
                    o = r["placement"]["position_m"]
                    for p in prims:
                        P = p["POSITION"].astype(np.float64)
                        ax = P[:, 0] + o[0]
                        ay = -P[:, 2] + o[1]
                        az = P[:, 1] + o[2]
                        m = ax == x
                        pts |= {(float(u), float(v), float(w)) for u, v, w in zip(ax[m], ay[m], az[m])}
                return pts
            e0, e1 = edge(d0, 250.0), edge(d1, 250.0)
            self.assertEqual(len(e0), 51)          # 5 m spacing, 250 m edge
            self.assertEqual(e0, e1)
            # road split points: same piece, same vertex on both sides of x = 250
            v0 = {(v["piece"], tuple(v["vertex"])) for v in d0["report"]["seams"]["road_boundary_vertices"]}
            v1 = {(v["piece"], tuple(v["vertex"])) for v in d1["report"]["seams"]["road_boundary_vertices"]}
            on = lambda s: {x for x in s if x[1][0] == 250.0}
            self.assertTrue(on(v0))
            self.assertEqual(on(v0), on(v1))
            # feature polylines meet at the split vertex
            roads0 = {r["feature"]["source"]["piece"]: r["feature"]["points_m"] for r in d0["records"]
                      if r.get("feature_list") == "roads"}
            roads1 = {r["feature"]["source"]["piece"]: r["feature"]["points_m"] for r in d1["records"]
                      if r.get("feature_list") == "roads"}
            self.assertEqual(roads0["road-1#0"][-1], roads1["road-1#0"][0])
            self.assertEqual(roads0["road-1#0"][-1][0], 250.0)

    def test_building_centroid_ownership_and_unique_ids(self):
        with tempfile.TemporaryDirectory() as a:
            _, d = self.gen(a, [(0, 0), (1, 0)])
            names = {c: sorted(r["meta"]["name"] for r in d[c]["records"] if r["kind"] == "building") for c in d}
            self.assertEqual(names[(0, 0)], ["West Shed"])
            self.assertEqual(names[(1, 0)], ["East Block", "Straddle Mill"])
            ids0 = {r["id"] for r in d[(0, 0)]["records"]}
            ids1 = {r["id"] for r in d[(1, 0)]["records"]}
            self.assertFalse(ids0 & ids1)
            west = [r for r in d[(0, 0)]["records"] if r["kind"] == "building"][0]
            self.assertEqual(west["meta"]["roof"], "gabled")
            self.assertIn("height_tag", west["meta"]["height_method"])
            east = [r for r in d[(1, 0)]["records"] if r["meta"].get("name") == "East Block"][0]
            self.assertEqual(east["meta"]["confidence"], "none")      # no tag/levels/DSM signal -> default

    def test_water_bridge_trees_spawn(self):
        with tempfile.TemporaryDirectory() as a:
            _, d = self.gen(a, [(0, 0), (1, 0)])
            recs = d[(0, 0)]["records"] + d[(1, 0)]["records"]
            water = [r["feature"] for r in recs if r["kind"] == "water"]
            self.assertEqual(len(water), 2)
            self.assertEqual(len({w["surface_z_m"] for w in water}), 1)      # same level in both chunks
            for w in water:
                self.assertAlmostEqual(w["surface_z_m"] - w["bottom_z_m"], 1.5)
                self.assertTrue(3 <= len(w["polygon_m"]) <= 256)
            bridges = [r for r in recs if r["kind"] == "bridge"]
            self.assertTrue(bridges)
            trees = [r for r in recs if r["kind"] == "tree"]
            self.assertTrue(trees)
            self.assertEqual({r["placement"]["asset"] for r in trees}, {trees[0]["placement"]["asset"]})
            # terrain inside the canal is cut to the bed
            terr = d[(0, 0)]["report"]["terrain"]
            self.assertGreater(terr["0,0"]["water_bed_fraction"], 0)
            for r in recs:
                if r.get("feature_list") == "roads":
                    self.assertEqual(r["feature"]["source"]["driving_side"], "left")
            spawns = [r for r in recs if r["kind"] == "spawn"]
            for s in spawns:
                self.assertEqual(s["source"]["id"], "spawn/castlefield/main")

    def test_refuse_overwrite_and_overrides(self):
        from generate import run_chunk
        import synthetic
        with tempfile.TemporaryDirectory() as a:
            wd, d = self.gen(a, [(0, 0), (1, 0)])
            plans = synthetic.plans()
            with self.assertRaises(SystemExit):
                run_chunk(wd, plans, False, (1, 0))
            recs = {r["meta"].get("name"): r for r in d[(1, 0)]["records"] if r["kind"] == "building"}
            locked = recs["Straddle Mill"]
            gone = recs["East Block"]
            road = next(r for r in d[(1, 0)]["records"] if r["kind"] == "road")
            ov = {"version": 1,
                  "locks": [{"id": locked["id"], "reason": "hand-edited facade", "record_hash": locked["hash"]}],
                  "deletions": [{"id": gone["id"], "reason": "test"}],
                  "replacements": [{"id": road["id"], "placement": {"position_m": [1.0, 2.0, 3.0]}, "reason": "test"}],
                  "additions": [{"id": "11111111-2222-4333-8444-555555555555", "kind": "manual",
                                 "feature_list": "spawns",
                                 "feature": {"id": "11111111-2222-4333-8444-555555555555",
                                             "position_m": [300.0, 100.0, 2.0], "yaw_deg": 90.0}}]}
            (wd / "source/overrides.json").write_text(json.dumps(ov), encoding="utf-8", newline="\n")
            old_glb = (wd / "source" / locked["asset"]["glb"]).read_bytes()
            # the locked building's source disappears upstream
            src = synthetic.sources(drop={"bldg-straddle"})
            doc, conflicts = run_chunk(wd, synthetic.plans(src), False, (1, 0), force=True)
            by_id = {r["id"]: r for r in doc["records"]}
            self.assertIn(locked["id"], by_id)
            self.assertTrue(by_id[locked["id"]]["meta"]["locked"])
            self.assertEqual((wd / "source" / locked["asset"]["glb"]).read_bytes(), old_glb)
            self.assertIn("locked_source_disappeared", {c["type"] for c in conflicts})
            self.assertNotIn(gone["id"], by_id)
            self.assertEqual(by_id[road["id"]]["placement"]["position_m"], [1.0, 2.0, 3.0])
            self.assertIn("11111111-2222-4333-8444-555555555555", by_id)
            # regenerating the neighbour reports the locked border record that crosses into it
            _, conf0 = run_chunk(wd, synthetic.plans(src), False, (0, 0), force=True)
            self.assertIn("locked_neighbour_record_crosses_chunk", {c["type"] for c in conf0})


@unittest.skipUnless(HAVE_DEPS, "numpy/shapely required")
class ProvenanceTests(unittest.TestCase):
    def good(self):
        return {"datasets": [{"key": "dtm", "provider": "EA", "dataset": "DTM", "version": "2022",
                              "licence": "OGL-UK-3.0", "attribution": "(c) EA", "crs": "EPSG:27700",
                              "vertical_datum": "ODN", "coverage_bounds": [0, 0, 100, 100],
                              "acquired": "2026-11-29", "source_url": "https://example.invalid/x",
                              "sha256": "a" * 64}]}

    def test_accepts_good(self):
        from provenance import validate
        self.assertEqual(validate(self.good(), [[10, 10, 90, 90]], check_files=False), [])

    def test_rejections(self):
        from provenance import validate
        for field, value, needle in (("licence", None, "licence"), ("licence", "proprietary", "licence"),
                                     ("crs", "", "crs"), ("vertical_datum", None, "vertical_datum"),
                                     ("sha256", None, "sha256"), ("sha256", "xyz", "sha256"),
                                     ("coverage_bounds", [20, 20, 100, 100], "coverage"),
                                     ("attribution", " ", "attribution")):
            p = self.good()
            p["datasets"][0][field] = value
            bad = validate(p, [[10, 10, 90, 90]], check_files=False)
            self.assertTrue(any(needle in b for b in bad), (field, value, bad))
        self.assertTrue(validate({"datasets": []}, None))

    def test_digest_mismatch(self):
        from provenance import validate
        with tempfile.NamedTemporaryFile(dir=ROOT / "data" if (ROOT / "data").exists() else None, delete=False) as f:
            f.write(b"payload")
        try:
            p = self.good()
            p["datasets"][0]["file"] = str(Path(f.name).relative_to(ROOT)) if Path(f.name).is_relative_to(ROOT) else f.name
            bad = validate(p, None, check_files=True)
            self.assertTrue(any("digest mismatch" in b for b in bad), bad)
        finally:
            Path(f.name).unlink()


    def test_repacked_archive_with_identical_members_is_accepted(self):
        # V1.3: EA re-zips every download (different archive bytes, identical files inside).
        import hashlib
        import zipfile
        from provenance import validate
        folder = ROOT / "data" if (ROOT / "data").exists() else Path(tempfile.gettempdir())
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            members = {"tile_DTM_1m.tif": b"raster bytes", "tile_DTM_1m.tfw": b"1.0\n"}
            digests = {k: hashlib.sha256(v).hexdigest() for k, v in members.items()}
            first, second = Path(tmp) / "a.zip", Path(tmp) / "b.zip"
            with zipfile.ZipFile(first, "w") as z:
                for k, v in members.items():
                    z.writestr(k, v)
            with zipfile.ZipFile(second, "w", compression=zipfile.ZIP_DEFLATED) as z:   # re-packed differently
                for k, v in reversed(list(members.items())):
                    z.writestr(k, v)
            from acquire import sha256_file
            p = self.good()
            rel = lambda q: str(q.relative_to(ROOT)) if q.is_relative_to(ROOT) else str(q)  # noqa: E731
            p["datasets"][0].update(file=rel(second), sha256=sha256_file(first), members_sha256=digests)
            self.assertNotEqual(sha256_file(first), sha256_file(second))
            self.assertFalse(any("digest mismatch" in b for b in validate(p, None, check_files=True)))
            with zipfile.ZipFile(second, "w") as z:   # a changed member is still refused
                z.writestr("tile_DTM_1m.tif", b"different raster")
                z.writestr("tile_DTM_1m.tfw", b"1.0\n")
            self.assertTrue(any("digest mismatch" in b for b in validate(p, None, check_files=True)))


if __name__ == "__main__":
    unittest.main()
