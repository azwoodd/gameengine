"""Unit tests for the WorldBuilder extension's pure-Python services (no Blender needed).

    python3 -B -m unittest tests.test_worldbuilder -v
"""
import copy
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "blender_addon"


def _load_services():
    """Import blender_addon/services/* without executing blender_addon/__init__.py (which needs bpy)."""
    pkg = types.ModuleType("wb_addon")
    pkg.__path__ = [str(ADDON)]
    sys.modules.setdefault("wb_addon", pkg)
    sub = types.ModuleType("wb_addon.services")
    sub.__path__ = [str(ADDON / "services")]
    sys.modules.setdefault("wb_addon.services", sub)
    out = {}
    for name in ("common", "paths", "world", "schema", "manifest", "interiors", "materials", "jobs"):
        spec = importlib.util.spec_from_file_location(f"wb_addon.services.{name}", ADDON / "services" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        out[name] = module
    return types.SimpleNamespace(**out)


S = _load_services()
sys.path.insert(0, str(ROOT / "tools" / "assetc"))
import assetc  # noqa: E402  (reference implementation of placement conversion)

CASTLEFIELD = ROOT / "worlds" / "castlefield"
WORLD_ID = "6a1b7d0e-2f3c-4d5e-8f90-0a1b2c3d4e5f"


def material(name):
    return S.materials.library_record(name, ROOT, None, stage=False)


def snapshot_one(position=(1.0, 2.0, 3.0)):
    snap = S.manifest.Snapshot()
    m = material("concrete")
    snap.materials[m["id"]] = m
    snap.library_materials.add(m["id"])
    asset = {"id": "11111111-1111-4111-8111-111111111111", "glb": "worldbuilder/meshes/a/x.glb",
             "materials": [m["id"]], "collision": "box", "lod": None, "cast_shadow": True}
    snap.assets[asset["id"]] = asset
    for k, pid in enumerate(("22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333")):
        snap.placements[pid] = {"id": pid, "asset": asset["id"], "position_m": [position[0] + 10 * k, position[1], position[2]],
                                "rotation_xyzw": [0.0, 0.0, 0.0, 1.0], "scale": 1.0}
        snap.present.add(pid)
    cid = "44444444-4444-4444-8444-444444444444"
    snap.collections[cid] = sorted(snap.placements)
    return snap


def index_from_manifest(manifest, cell_m=125):
    """Stand-in for revision.py's v3 index (placements/collections/features only; asset records opaque)."""
    return {"version": 3, "parent": "none", "world": manifest["id"], "cell_m": cell_m,
            "assets": {a["id"]: {"mesh": "0" * 64} for a in manifest["assets"]},
            "materials": {m["id"]: {} for m in manifest["materials"]},
            "placements": [assetc.compile_placement(p, cell_m) for p in manifest["placements"]],
            "collections": copy.deepcopy(manifest["collections"]),
            "features": {k: [S.manifest.compile_feature(k, f) or f for f in v] for k, v in manifest["features"].items()}}


class CommonTests(unittest.TestCase):
    def test_ids_match_geo_worker(self):
        sys.path.insert(0, str(ROOT / "geo_worker"))
        try:
            import common as geo_common
        finally:
            sys.path.remove(str(ROOT / "geo_worker"))
        self.assertEqual(S.common.material_id("brick"), geo_common.material_id("brick"))
        world = "b0682fd8-4ac7-4461-a097-a3cda8af455f"
        self.assertEqual(S.common.chunk_collection_id(world, 1, 0),
                         geo_common.stable_id("bobbinmill", f"collection/{world}/chunk/1/0", "collection"))

    @unittest.skipUnless((CASTLEFIELD / "source" / "manifest.json").is_file(), "castlefield manifest absent")
    def test_chunk_collection_ids_match_castlefield(self):
        manifest = json.loads((CASTLEFIELD / "source" / "manifest.json").read_text(encoding="utf-8"))
        expected = {S.common.chunk_collection_id(manifest["id"], i, j) for i, j in ((0, 0), (1, 0))}
        self.assertEqual(set(manifest["collections"]), expected)

    def test_basis_and_safe_paths(self):
        self.assertEqual(S.common.basis([1, 2, 3]), [1.0, 3.0, -2.0])
        self.assertTrue(S.common.safe_relative("worldbuilder/meshes/a/b.glb"))
        for bad in ("../x.glb", "/abs.glb", "a//b", "a/./b", "con.glb", "a/b.", ""):
            self.assertFalse(S.common.safe_relative(bad), bad)

    def test_quaternion_canonical(self):
        self.assertEqual(S.common.normalised_quat([0, 0, 0, -2]), [0.0, 0.0, 0.0, 1.0])
        q = S.common.normalised_quat([0.1, 0.2, 0.3, 0.9])
        self.assertAlmostEqual(sum(c * c for c in q), 1.0, places=7)


class PathTests(unittest.TestCase):
    def test_engine_report_on_repo(self):
        report, info = S.paths.engine_report(ROOT, environ={})
        self.assertEqual(info["revision_py"], ROOT / "tools/assetc/revision.py")
        self.assertEqual(info["geo_worker"], ROOT / "geo_worker")
        if (ROOT / "build/tools/bobbin_meshtool").is_file():
            self.assertTrue(report.ok, report.lines())
            self.assertEqual(info["tools"], ROOT / "build/tools")

    def test_engine_report_errors(self):
        report, _ = S.paths.engine_report(None)
        self.assertFalse(report.ok)
        with tempfile.TemporaryDirectory() as tmp:
            report, info = S.paths.engine_report(tmp, environ={})
            self.assertFalse(report.ok)
            self.assertTrue(any("revision.py" in m for m in report.lines()))

    def test_tools_override_and_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in S.paths.TOOL_NAMES:
                Path(tmp, name + S.paths.EXE).write_bytes(b"")
            self.assertEqual(S.paths.find_tools_dir(None, tmp, environ={}), Path(tmp))
            self.assertEqual(S.paths.find_tools_dir(None, None, environ={"BOBBIN_TOOLS_DIR": tmp}), Path(tmp))
            self.assertIsNone(S.paths.find_tools_dir(None, None, environ={}))

    def test_world_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report, world = S.paths.world_report(tmp)
            self.assertFalse(report.ok)
            Path(tmp, "world.json").write_text(json.dumps({"version": 1, "id": WORLD_ID, "crs": "EPSG:27700",
                                                           "origin_e": 0, "origin_n": 0, "h0": 0.0, "chunk_m": 250,
                                                           "cell_m": 125, "buffer_m": 25}), encoding="utf-8", newline="\n")
            report, world = S.paths.world_report(tmp)
            self.assertTrue(report.ok, report.lines())
            Path(tmp, "world.json").write_text(json.dumps({"version": 1, "id": "nope"}), encoding="utf-8", newline="\n")
            report, _ = S.paths.world_report(tmp)
            self.assertFalse(report.ok)

    @unittest.skipUnless((CASTLEFIELD / "world.json").is_file(), "castlefield absent")
    def test_castlefield_world_and_chunks(self):
        report, world = S.paths.world_report(CASTLEFIELD)
        self.assertTrue(report.ok, report.lines())
        chunks = S.world.chunks(CASTLEFIELD)
        self.assertEqual({(c["i"], c["j"]) for c in chunks} >= {(0, 0), (1, 0)}, True)
        self.assertTrue(all(c["status"] == "complete" for c in chunks))
        bounds = S.world.world_bounds(CASTLEFIELD)
        self.assertEqual(bounds[:2], (0, 0))
        chain = S.world.chain(CASTLEFIELD)
        self.assertTrue(chain and chain[0]["digest"] == S.world.active(CASTLEFIELD))


class ManifestTests(unittest.TestCase):
    def test_full_manifest_schema_and_merge(self):
        snap = snapshot_one()
        manifest, problems = S.manifest.full_manifest(WORLD_ID, 125, snap)
        self.assertEqual(problems, [])
        self.assertEqual(S.schema.check_source_v2(manifest), [])
        base = copy.deepcopy(manifest)
        other = {"id": "55555555-5555-4555-8555-555555555555", "asset": manifest["assets"][0]["id"],
                 "position_m": [100.0, 0, 0], "rotation_xyzw": [0, 0, 0, 1], "scale": 1}
        base["placements"].append(other)
        cid = next(iter(base["collections"]))
        base["collections"][cid].append(other["id"])
        base["features"]["roads"] = [{"id": "66666666-6666-4666-8666-666666666666", "kind": "residential", "name": None,
                                      "lanes": 2, "oneway": False, "width_m": 6, "points_m": [[0, 0, 0], [1, 0, 0]]}]
        moved = snapshot_one(position=(1.00001, 2.0, 3.0))   # within float32 tolerance: base record kept verbatim
        merged, problems = S.manifest.full_manifest(WORLD_ID, 125, moved, base)
        self.assertEqual(problems, [])
        self.assertIn(other["id"], merged["collections"][cid])
        self.assertEqual(len(merged["features"]["roads"]), 1)
        self.assertEqual(merged["placements"], sorted(base["placements"], key=lambda p: p["id"]))

    def test_full_manifest_leaves_out_replaced_buildings(self):
        """V1.4 §27: a generated building replaced by an authored one is left out of a full snapshot (placements
        and base collections), and nothing else in the base changes."""
        snap = snapshot_one()
        manifest, _ = S.manifest.full_manifest(WORLD_ID, 125, snap)
        base = copy.deepcopy(manifest)
        gen = {"id": "77777777-7777-4777-8777-777777777777", "asset": manifest["assets"][0]["id"],
               "position_m": [40.0, 0, 0], "rotation_xyzw": [0, 0, 0, 1], "scale": 1}
        base["placements"].append(gen)
        cid = next(iter(base["collections"]))
        base["collections"][cid].append(gen["id"])
        kept, problems = S.manifest.full_manifest(WORLD_ID, 125, snap, base)
        self.assertEqual(problems, [])
        self.assertIn(gen["id"], {p["id"] for p in kept["placements"]})
        out, problems = S.manifest.full_manifest(WORLD_ID, 125, snap, base, excluded={gen["id"]})
        self.assertEqual(problems, [])
        self.assertEqual(S.schema.check_source_v2(out), [])
        self.assertNotIn(gen["id"], {p["id"] for p in out["placements"]})
        self.assertNotIn(gen["id"], out["collections"][cid])
        self.assertEqual(len(out["placements"]), len(kept["placements"]) - 1)

    def test_replacement_registry(self):
        spec = importlib.util.spec_from_file_location("wb_addon.services.replacements",
                                                      ADDON / "services" / "replacements.py")
        R = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = R
        spec.loader.exec_module(R)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(R.load(tmp), {"version": 1, "replaced": {}})       # no file yet
            doc = R.add(R.load(tmp), "gen-1", "Mill No. 3", "rec-9", ["b", "a", "a"])
            R.save(tmp, doc)
            back = R.load(tmp)
            self.assertEqual(back["replaced"]["gen-1"], {"name": "Mill No. 3", "record": "rec-9", "by": ["a", "b"]})
            self.assertEqual(R.excluded(back), {"gen-1"})
            self.assertEqual(R.conflicts(back, {"a", "b"}), [])                 # the replacement alone: fine
            clash = R.conflicts(back, {"a", "gen-1"})                            # both would be published
            self.assertEqual(len(clash), 1)
            self.assertIn("Mill No. 3", clash[0])
            self.assertEqual(R.remove(back, "gen-1")["record"], "rec-9")
            self.assertEqual(R.excluded(back), set())
            R.path(tmp).write_text("[]", encoding="utf-8")                       # a malformed registry is not trusted
            self.assertEqual(R.load(tmp)["replaced"], {})

    def test_full_manifest_rejects_missing_references_and_deletions(self):
        snap = snapshot_one()
        snap.materials.clear()
        snap.deletions.append("22222222-2222-4222-8222-222222222222")
        _, problems = S.manifest.full_manifest(WORLD_ID, 125, snap)
        self.assertTrue(any("material" in p for p in problems))
        self.assertTrue(any("deletions" in p for p in problems))

    def test_transform_only_delta_has_only_placement_ops(self):
        snap = snapshot_one()
        manifest, _ = S.manifest.full_manifest(WORLD_ID, 125, snap)
        index = index_from_manifest(manifest)
        known = {"assets": {a["id"]: a for a in manifest["assets"]}, "materials": {m["id"]: m for m in manifest["materials"]}}
        packet, summary, problems = S.manifest.delta_packet(WORLD_ID, index, snap, known)
        self.assertIsNone(packet, "unchanged scene must produce no packet")
        moved = snapshot_one()
        pid = "22222222-2222-4222-8222-222222222222"
        moved.placements[pid]["position_m"] = [5.0, 6.0, 7.0]
        packet, summary, problems = S.manifest.delta_packet(WORLD_ID, index, moved, known)
        self.assertEqual(problems, [])
        self.assertEqual([op["kind"] for op in packet["operations"]], ["placement"])
        self.assertEqual(packet["operations"][0]["value"]["id"], pid)
        self.assertEqual(summary["assets"], 0)

    def test_delta_without_known_state_recompiles_assets(self):
        snap = snapshot_one()
        manifest, _ = S.manifest.full_manifest(WORLD_ID, 125, snap)
        packet, summary, _ = S.manifest.delta_packet(WORLD_ID, index_from_manifest(manifest), snap, None)
        self.assertEqual(summary["assets"], 1)      # unknown provenance: let the compiler (cache) decide
        self.assertEqual(summary["materials"], 0)   # library records are deterministic

    def test_collection_moves_and_deletions(self):
        snap = snapshot_one()
        manifest, _ = S.manifest.full_manifest(WORLD_ID, 125, snap)
        index = index_from_manifest(manifest)
        known = {"assets": {a["id"]: a for a in manifest["assets"]}, "materials": {}}
        moved = snapshot_one()
        old_cid = next(iter(moved.collections))
        pid = "33333333-3333-4333-8333-333333333333"
        new_cid = "77777777-7777-4777-8777-777777777777"
        moved.collections[old_cid].remove(pid)
        moved.collections[new_cid] = [pid]
        moved.deletions.append("22222222-2222-4222-8222-222222222222")
        packet, summary, problems = S.manifest.delta_packet(WORLD_ID, index, moved, known)
        ops = {(op["kind"], op.get("id")): op for op in packet["operations"]}
        self.assertEqual(ops[("collection", old_cid)]["detach"], [pid])
        self.assertEqual(ops[("collection", new_cid)]["attach"], [pid])
        self.assertIn(("delete", "22222222-2222-4222-8222-222222222222"), ops)

    def test_delta_rejects_foreign_index(self):
        _, _, problems = S.manifest.delta_packet(WORLD_ID, {"version": 2}, snapshot_one())
        self.assertTrue(problems)

    def test_compile_placement_matches_assetc(self):
        p = {"id": "x", "asset": "y", "position_m": [123.5, -77.25, 4.0], "rotation_xyzw": [0, 0, 0.6, 0.8], "scale": 2}
        self.assertEqual(S.manifest.compile_placement(p, 125), assetc.compile_placement(p, 125))

    def test_state_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = S.manifest.State(Path(tmp) / "state.json")
            snap = snapshot_one()
            manifest, _ = S.manifest.full_manifest(WORLD_ID, 125, snap)
            state.record_full("a" * 64, manifest)
            state.set_mesh("asset", "fp", "worldbuilder/meshes/asset/x.glb")
            state.save()
            again = S.manifest.State(Path(tmp) / "state.json")
            self.assertEqual(set(again.known("a" * 64)["assets"]), {a["id"] for a in manifest["assets"]})
            packet = {"operations": [{"kind": "asset", "value": dict(manifest["assets"][0], cast_shadow=False)}]}
            again.record_delta("b" * 64, "a" * 64, packet)
            self.assertFalse(again.known("b" * 64)["assets"][manifest["assets"][0]["id"]]["cast_shadow"])
            self.assertEqual(again.mesh("asset")["fingerprint"], "fp")

    def test_exit_messages(self):
        for code in (0, 1, 2, 4, 5, 6):
            self.assertTrue(S.manifest.exit_message(code))
        self.assertIn("previous revision stays active", S.manifest.exit_message(6))
        self.assertIn("unexpected", S.manifest.exit_message(9))


class InteriorTests(unittest.TestCase):
    def golden(self):
        doc = json.loads((ROOT / "fixtures/golden/interior.json").read_text(encoding="utf-8"))
        interior = {k: doc[k] for k in ("id", "shell", "rooms", "portals")}
        door = {"id": "c3f17fdb-d51c-4dd2-8500-000000000016", "placement": "c3f17fdb-d51c-4dd2-8500-000000000017",
                "hinge_local_m": [0, 0, 1], "open_deg": 90, "portal": "c3f17fdb-d51c-4dd2-8500-000000000013", "open": False}
        return interior, door

    def test_golden_interior_valid(self):
        interior, door = self.golden()
        placements = {interior["shell"], door["placement"]}
        self.assertEqual(S.interiors.validate([interior], [door], placements), [])
        schema = S.schema.load("source.v2.schema.json")["properties"]["features"]["properties"]
        self.assertEqual(S.schema.errors(interior, schema["interiors"]["items"]), [])
        self.assertEqual(S.schema.errors(door, schema["doors"]["items"]), [])

    def test_graph_errors(self):
        interior, door = self.golden()
        placements = {interior["shell"], door["placement"]}
        bad = copy.deepcopy(interior)
        bad["portals"][1]["b"] = "c3f17fdb-d51c-4dd2-8500-0000000000ff"
        bad["rooms"][1]["id"] = bad["rooms"][0]["id"]
        problems = S.interiors.validate([bad], [door], placements)
        self.assertTrue(any("reuses UUID" in p for p in problems))
        self.assertTrue(any("not a room" in p for p in problems))
        unbound = dict(door, portal="c3f17fdb-d51c-4dd2-8500-000000000014")
        problems = S.interiors.validate([interior], [unbound], placements)
        self.assertTrue(any("binding" in p or "bound to" in p for p in problems), problems)
        problems = S.interiors.validate([interior], [door], {door["placement"]})
        self.assertTrue(any("shell" in p for p in problems))

    def test_local_runtime_frame(self):
        self.assertEqual(S.interiors.local_runtime([1, 2, 3]), [1.0, 3.0, -2.0])
        self.assertEqual(S.interiors.bounds_of([[0, 0, 0], [4, 3, -4], [1, 1, -1]]), [[0.0, 0.0, -4.0], [4.0, 3.0, 0.0]])


class MaterialTests(unittest.TestCase):
    def test_library_records_match_castlefield(self):
        path = CASTLEFIELD / "source" / "manifest.json"
        if not path.is_file():
            self.skipTest("castlefield manifest absent")
        published = {m["name"]: m for m in json.loads(path.read_text(encoding="utf-8"))["materials"]}
        names = S.materials.library_names(ROOT)
        # Library materials added after the Castlefield source was generated (V1.2: foliage, lamp_glow, window_lit)
        # and V1.3: gravel, rock - terrain layers, ADR-024) are not in it; every other library record must match the
        # published one exactly.
        self.assertLessEqual(set(names) - set(published), {"foliage", "lamp_glow", "window_lit", "gravel", "rock"})
        for name in names:
            if name in published:
                self.assertEqual(S.materials.library_record(name, ROOT, None, stage=False), published[name], name)

    def test_custom_record_stages_content_addressed(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "base.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
            source = Path(tmp) / "source"
            source.mkdir()
            record = S.materials.custom_record("88888888-8888-4888-8888-888888888888", "My Mat!", [0.5, 0.5, 0.5, 1],
                                               0, 0.7, "opaque", 0.5, "wood", 512, {"base": png}, source)
            self.assertTrue(record["textures"]["base"].startswith("worldbuilder/tex/"))
            self.assertTrue((source / record["textures"]["base"]).is_file())
            self.assertEqual(record["name"], "My_Mat_")
            mat_schema = S.schema.load("source.v2.schema.json")["properties"]["materials"]["items"]
            self.assertEqual(S.schema.errors(record, mat_schema), [])
            Path(tmp, "bad.png").write_bytes(b"GIF89a")
            with self.assertRaises(ValueError):
                S.materials.stage_texture(Path(tmp, "bad.png"), source)


class JobTests(unittest.TestCase):
    def test_process_job_success_and_progress(self):
        code = ("import json,sys;print(json.dumps({'event':'asset'}),file=sys.stderr,flush=True);"
                "print(json.dumps({'active':'x'}))")
        job = S.jobs.ProcessJob("t", [sys.executable, "-c", code], on_line=S.jobs.revision_progress)
        job.expected_assets = 2
        job.start().wait(30)
        self.assertEqual(job.state, "done")
        self.assertEqual(job.last_json(), {"active": "x"})
        self.assertEqual(job.progress, 0.5)

    def test_process_job_cancel_file_then_terminate(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancel = Path(tmp) / "cancel"
            code = ("import os,sys,time\nwhile not os.path.exists(sys.argv[1]): time.sleep(0.02)\nsys.exit(5)")
            job = S.jobs.ProcessJob("t", [sys.executable, "-c", code, str(cancel)], cancel_file=cancel).start()
            job.cancel(grace=5)
            job.wait(30)
            self.assertEqual((job.state, job.returncode), ("cancelled", 5))
            stubborn = S.jobs.ProcessJob("t", [sys.executable, "-c", "import time; time.sleep(60)"]).start()
            stubborn.cancel()
            stubborn.wait(30)
            self.assertEqual(stubborn.state, "cancelled")

    def test_missing_executable(self):
        job = S.jobs.ProcessJob("t", ["/nonexistent/python"]).start()
        self.assertEqual(job.state, "failed")

    def test_child_env_strips_python_vars(self):
        os.environ["PYTHONPATH"] = "/evil"
        try:
            self.assertNotIn("PYTHONPATH", S.jobs.child_env())
        finally:
            del os.environ["PYTHONPATH"]


class SchemaTests(unittest.TestCase):
    def test_bundled_schemas_identical_to_repo(self):
        for name in ("source.v2.schema.json", "revision.v3.schema.json", "interior.schema.json", "world.schema.json"):
            self.assertEqual((ADDON / "schemas" / name).read_bytes(), (ROOT / "schemas" / name).read_bytes(), name)

    def test_errors_detects_bad_values(self):
        schema = {"type": "object", "required": ["a"], "additionalProperties": False,
                  "properties": {"a": {"type": "number", "minimum": 0}}}
        self.assertEqual(S.schema.errors({"a": 1}, schema), [])
        self.assertTrue(S.schema.errors({"a": -1}, schema))
        self.assertTrue(S.schema.errors({"a": float("nan")}, schema))
        self.assertTrue(S.schema.errors({"b": 1}, schema))

    @unittest.skipUnless((CASTLEFIELD / "source" / "manifest.json").is_file(), "castlefield manifest absent")
    def test_castlefield_manifest_passes_preflight(self):
        manifest = json.loads((CASTLEFIELD / "source" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(S.schema.check_source_v2(manifest), [])


if __name__ == "__main__":
    unittest.main()
