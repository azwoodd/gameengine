"""Revision index version 3: v2 source snapshots, v2 delta packets, transactions, features, deletion, rollback,
stale parents, cancellation and compiler failure. Requires the native tools (build/tools or BOBBIN_TOOLS_DIR)."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/assetc"))
GOLDEN = ROOT/"fixtures/golden"

from assetc import envelope, unwrap  # noqa: E402
from glbwrite import grid, uv_sphere, write_glb, write_png  # noqa: E402
from toolchain import Cancelled, CompileError, tools_available  # noqa: E402

NATIVE = tools_available()
SKIP = "native tools not built: cmake -S tools/native -B build/tools -G Ninja && cmake --build build/tools -j2"


def uid(n):
    return str(uuid.UUID(int=0xb0bb1e00_0000_4000_8000_000000000000 + n))


WORLD, MAT_BRICK, MAT_PLAIN, MAT_NEW = uid(1), uid(2), uid(3), uid(4)
ASSET_SPHERE, ASSET_BOX, ASSET_NEW = uid(10), uid(11), uid(12)
P1, P2, P3, P_NEW = uid(20), uid(21), uid(22), uid(23)
GROUP = uid(30)
SPAWN, WATER, INTERIOR, ROOM_A, ROOM_B, PORTAL_OUT, PORTAL_AB, DOOR, VEHICLE, ROAD = (uid(n) for n in range(40, 50))


def make_inputs(root):
    """Small deterministic textures and meshes for a two-material world."""
    (root/"tex").mkdir()
    (root/"meshes").mkdir()
    (root/"vehicles").mkdir()
    rng = np.random.default_rng(7)
    y, x = np.mgrid[0:64, 0:64]
    base = np.stack([(x*4) % 256, (y*4) % 256, np.full_like(x, 96)], axis=2).astype(np.uint8)
    write_png(root/"tex/base.png", base)
    n = np.stack([np.sin(x/5)*0.3, np.cos(y/7)*0.3], axis=2)
    nz = np.sqrt(1 - (n**2).sum(axis=2))
    normal = np.concatenate([n, nz[:, :, None]], axis=2)
    write_png(root/"tex/normal.png", ((normal*0.5 + 0.5)*65535).astype(np.uint16))
    write_png(root/"tex/rough.png", rng.integers(100, 200, (64, 64), dtype=np.uint8))
    write_png(root/"tex/ao.png", np.full((32, 32), 230, np.uint8))
    p, nr, uv, i = uv_sphere(12, 24, 0.5)
    gp, _, guv, gi = grid(8, 2.0, z=-0.5, offset=(-1, -1))
    write_glb(root/"meshes/sphere.glb", [dict(positions=p, normals=nr, uv=uv, indices=i, material=0),
                                         dict(positions=gp, uv=guv, indices=gi, material=1)])
    bp, bn, buv, bi = grid(2, 1.0)
    write_glb(root/"meshes/slab.glb", [dict(positions=bp, normals=bn, uv=buv, indices=bi)])
    (root/"vehicles/hatchback.json").write_text(json.dumps({"name": "hatchback", "mass_kg": 1100,
                                                            "wheels": [[0.8, 0.3, 1.2], [-0.8, 0.3, 1.2]]}), encoding="utf-8", newline="\n")


def source_document():
    materials = [
        {"id": MAT_BRICK, "name": "brick", "base_color": [1, 1, 1, 1], "metallic": 0, "roughness": 0.9,
         "alpha": "opaque", "alpha_cutoff": 0.5, "surface": "brick", "max_size": 32,
         "textures": {"base": "tex/base.png", "normal": "tex/normal.png", "orm": None, "ao": "tex/ao.png",
                      "roughness": "tex/rough.png", "metallic": None}},
        {"id": MAT_PLAIN, "name": "plain", "base_color": [0.5, 0.5, 0.5, 1], "metallic": 0, "roughness": 0.6,
         "alpha": "opaque", "alpha_cutoff": 0.5, "surface": "concrete", "textures": {}},
    ]
    assets = [
        {"id": ASSET_SPHERE, "glb": "meshes/sphere.glb", "materials": [MAT_BRICK, MAT_PLAIN], "collision": "convex",
         "lod": {"ratios": [0.5, 0.25], "max_error": 0.05}, "cast_shadow": True},
        {"id": ASSET_BOX, "glb": "meshes/slab.glb", "materials": [MAT_PLAIN], "collision": "mesh", "lod": None,
         "cast_shadow": False, "streaming": "always"},
    ]
    placements = [
        {"id": P1, "asset": ASSET_SPHERE, "position_m": [10, 20, 2], "rotation_xyzw": [0, 0, 0, 1], "scale": 1},
        {"id": P2, "asset": ASSET_SPHERE, "position_m": [-0.25, 125, 3],
         "rotation_xyzw": [0, 0, 0.7071067811865476, 0.7071067811865476], "scale": 1},
        {"id": P3, "asset": ASSET_BOX, "position_m": [130, -5, 0], "rotation_xyzw": [0, 0, 0, 1], "scale": 2},
    ]
    interior = json.loads((GOLDEN/"interior.json").read_text(encoding="utf-8"))
    interior = {"id": INTERIOR, "shell": P3,
                "rooms": [dict(r, id=k) for r, k in zip(interior["rooms"], (ROOM_A, ROOM_B))],
                "portals": [dict(interior["portals"][0], id=PORTAL_OUT, b=ROOM_A, door=DOOR),
                            dict(interior["portals"][1], id=PORTAL_AB, a=ROOM_A, b=ROOM_B)]}
    features = {
        "spawns": [{"id": SPAWN, "position_m": [10, 20, 2], "yaw_deg": 90}],
        "water": [{"id": WATER, "polygon_m": [[0, 0], [10, 0], [10, 5]], "surface_z_m": 1.5, "bottom_z_m": -1,
                   "exits": [[10, 20, 2]]}],
        "interiors": [interior],
        "doors": [{"id": DOOR, "placement": P3, "hinge_local_m": [0, 0, 1], "open_deg": 90, "portal": PORTAL_OUT,
                   "open": False}],
        "vehicles": [{"id": VEHICLE, "definition": "vehicles/hatchback.json", "position_m": [1, 2, 0], "yaw_deg": 0}],
        "roads": [{"id": ROAD, "kind": "residential", "name": "Liverpool Road", "lanes": 2, "oneway": False,
                   "width_m": 7.5, "layer": 0, "points_m": [[0, 0, 0], [100, 50, 0]], "source": {"osm_way": 1},
                   "surface": "asphalt"}],
    }
    return {"version": 2, "id": WORLD, "cell_m": 125, "materials": materials, "assets": assets,
            "placements": placements, "collections": {GROUP: [P1, P2]}, "features": features}


@unittest.skipUnless(NATIVE, SKIP)
class RevisionV3(unittest.TestCase):
    def setUp(self):
        from revision import change, current, verify
        self.change, self.current, self.verify = change, current, verify
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root/"store"
        self.cache = self.root/"cache"
        make_inputs(self.root)
        self.doc = source_document()
        self.src = self.root/"world.json"
        self.src.write_text(json.dumps(self.doc), encoding="utf-8", newline="\n")
        self.packet = self.root/"packet.json"
        self.start = self.publish(source=self.src)
        self.head = self.start

    def publish(self, expected="none", **kw):
        kw.setdefault("cache", self.cache)
        return self.change(self.store, expected, **kw)

    def delta(self, kind, **fields):
        self.packet.write_text(json.dumps(dict(version=2, world=WORLD, kind=kind, **fields)), encoding="utf-8", newline="\n")
        self.head = self.change(self.store, self.head, delta=self.packet, cache=self.cache)
        return self.verify(self.store, self.head)

    def _move_packet(self):
        path = self.root/"move.json"
        path.write_text(json.dumps({"version": 2, "world": WORLD, "kind": "placement",
                                    "value": dict(self.doc["placements"][1], position_m=[7, 7, 7])}), encoding="utf-8", newline="\n")
        return path

    def objects(self):
        return {p.name for p in (self.store/"objects").iterdir()}

    def payload(self, key):
        return unwrap((self.store/"objects"/key).read_bytes(), 64 << 20)

    def test_snapshot_records_and_object_types(self):
        index = self.verify(self.store, self.start)
        self.assertEqual(index["version"], 3)
        self.assertEqual(set(index["features"]), {"spawns", "water", "interiors", "doors", "vehicles", "roads"})
        sphere, box = index["assets"][ASSET_SPHERE], index["assets"][ASSET_BOX]
        self.assertEqual(self.payload(sphere["mesh"])[:4], b"MSH2")
        self.assertEqual(self.payload(sphere["collision"])[:4], b"COL1")
        self.assertEqual(struct.unpack_from("<I", self.payload(sphere["collision"]), 8)[0], 2)  # convex
        self.assertEqual(struct.unpack_from("<I", self.payload(box["collision"]), 8)[0], 1)     # mesh
        self.assertEqual(struct.unpack_from("<I", self.payload(sphere["collision"]), 20)[0], 8)  # brick surface
        self.assertEqual((sphere["streaming"], box["streaming"]), ("cell", "always"))
        head = struct.unpack_from("<6f", self.payload(sphere["mesh"]), 32)
        self.assertEqual(sphere["bounds"], list(head))
        brick = index["materials"][MAT_BRICK]
        formats = {role: struct.unpack_from("<I", self.payload(brick["textures"][role]), 128)[0]
                   for role in ("base", "normal", "orm")}
        self.assertEqual(formats, {"base": 99, "normal": 83, "orm": 98})
        self.assertEqual(index["materials"][MAT_PLAIN]["textures"], {"base": None, "normal": None, "orm": None})
        # Features in runtime axes.
        f = index["features"]
        self.assertEqual(f["spawns"][0]["position_m"], [10, 2, -20])
        self.assertEqual(f["water"][0]["polygon_m"], [[0, 0], [10, 0], [10, -5]])
        self.assertEqual((f["water"][0]["surface_y_m"], f["water"][0]["bottom_y_m"]), (1.5, -1))
        self.assertEqual(f["water"][0]["exits_m"], [[10, 2, -20]])
        self.assertEqual(f["roads"][0]["points_m"], [[0, 0, 0], [100, 0, -50]])
        self.assertEqual(f["roads"][0]["surface"], "asphalt")
        self.assertEqual(f["vehicles"][0]["definition"]["mass_kg"], 1100)
        self.assertEqual(f["vehicles"][0]["position_m"], [1, 0, -2])
        self.assertEqual(f["doors"][0]["hinge_local_m"], [0, 0, 1])
        p3 = next(p for p in index["placements"] if p["id"] == P3)
        self.assertEqual((p3["runtime_m"], p3["owner_cell"]), ([130, 0, 5], [1, -1]))  # 5 m south -> cell -1
        self.assertEqual(index["collections"], {GROUP: [P1, P2]})

    def test_transform_only_reuses_objects_and_cache(self):
        before = self.objects()
        moved = self.delta("placement", value=dict(self.doc["placements"][0], position_m=[300, 20, 2]))
        self.assertEqual(self.objects(), before)
        self.assertEqual(next(p for p in moved["placements"] if p["id"] == P1)["owner_cell"], [2, 0])
        # A full snapshot with identical inputs hits the compile cache and stores nothing new.
        events = []
        self.doc["placements"][0]["position_m"] = [301, 20, 2]
        self.src.write_text(json.dumps(self.doc), encoding="utf-8", newline="\n")
        self.head = self.change(self.store, self.head, self.src, cache=self.cache, progress=events.append)
        selected = [e for e in events if e["event"] == "selected"][0]
        self.assertEqual(selected["texture_compiles"], 0)
        self.assertEqual(selected["mesh_compiles"], 0)
        self.assertGreaterEqual(selected["texture_cache_hits"], 3)
        self.assertEqual(self.objects(), before)

    def test_feature_and_material_deltas_and_delete(self):
        spawn2 = {"id": uid(60), "position_m": [0, -10, 0], "yaw_deg": -45}
        index = self.delta("feature", list="spawns", value=spawn2)
        self.assertEqual(index["features"]["spawns"][1]["position_m"], [0, 0, 10])
        index = self.delta("feature", list="spawns", value=dict(spawn2, yaw_deg=10))
        self.assertEqual([s["yaw_deg"] for s in index["features"]["spawns"]], [90, 10])
        index = self.delta("delete", type="feature:spawns", id=spawn2["id"])
        self.assertEqual(len(index["features"]["spawns"]), 1)
        new = dict(self.doc["materials"][1], id=MAT_NEW, name="glass", surface="glass", alpha="blend",
                   base_color=[0.8, 0.9, 0.9, 0.3], textures={"base": "tex/base.png"})
        index = self.delta("material", value=new)
        self.assertEqual(struct.unpack_from("<I", self.payload(index["materials"][MAT_NEW]["textures"]["base"]),
                                            128)[0], 99)
        index = self.delta("delete", type="material", id=MAT_NEW)
        self.assertNotIn(MAT_NEW, index["materials"])
        # Referenced records cannot be deleted; the active revision survives every rejection.
        head = self.head
        for kind, fields in [("delete", {"type": "material", "id": MAT_PLAIN}),
                             ("delete", {"type": "feature:doors", "id": DOOR}),
                             ("delete", {"type": "placement", "id": P3}),
                             ("delete", {"type": "asset", "id": ASSET_BOX}),
                             ("delete", {"type": "collection", "id": GROUP}),
                             ("delete", {"type": "feature:bogus", "id": DOOR}),
                             ("feature", {"list": "doors", "value": dict(self.doc["features"]["doors"][0],
                                                                         placement=uid(999))}),
                             ("asset", {"value": dict(self.doc["assets"][1], materials=[uid(998)])}),
                             ("asset", {"value": dict(self.doc["assets"][1], glb="../slab.glb")}),
                             ("placement", {"value": dict(self.doc["placements"][0], asset=uid(997))})]:
            with self.subTest(kind=kind, fields=fields), self.assertRaises(ValueError):
                self.delta(kind, **fields)
            self.assertEqual(self.current(self.store), head)

    def test_transaction_is_atomic(self):
        before = self.verify(self.store, self.start)
        material = dict(self.doc["materials"][1], id=MAT_NEW, name="metal", surface="metal")
        asset = dict(self.doc["assets"][1], id=ASSET_NEW, materials=[MAT_NEW], collision="box")
        placement = dict(self.doc["placements"][2], id=P_NEW, asset=ASSET_NEW)
        ops = [{"kind": "material", "value": material}, {"kind": "asset", "value": asset},
               {"kind": "placement", "value": placement},
               {"kind": "collection", "id": GROUP, "attach": [P_NEW], "detach": [P1]}]
        # Order matters: an asset before its material is rejected, and nothing changes.
        with self.assertRaisesRegex(ValueError, "unknown material"):
            self.delta("transaction", operations=[ops[1], ops[0]])
        # A failing last operation rolls back the whole transaction.
        with self.assertRaises(ValueError):
            self.delta("transaction", operations=ops + [{"kind": "delete", "type": "asset", "id": uid(5)}])
        self.assertEqual(self.current(self.store), self.start)
        with self.assertRaisesRegex(ValueError, "nested"):
            self.delta("transaction", operations=[{"kind": "transaction", "operations": []}])
        index = self.delta("transaction", operations=ops)
        self.assertIn(MAT_NEW, index["materials"])
        self.assertEqual(struct.unpack_from("<I", self.payload(index["assets"][ASSET_NEW]["collision"]), 8)[0], 3)
        self.assertEqual(sorted(index["collections"][GROUP]), sorted([P2, P_NEW]))
        self.assertEqual(self.verify(self.store, self.start), before)
        # Rollback restores the first revision exactly.
        self.assertEqual(self.change(self.store, self.head, rollback=self.start), self.start)
        self.assertEqual(self.verify(self.store, self.start), before)

    def test_stale_parent_cancel_and_compiler_failure_preserve_active(self):
        from revision import ParentConflict
        self.delta("placement", value=dict(self.doc["placements"][0], position_m=[1, 2, 3]))
        with self.assertRaises(ParentConflict):
            self.change(self.store, self.start, delta=self.packet, cache=self.cache)
        self.assertEqual(self.current(self.store), self.head)
        cancel = self.root/"cancel"
        cancel.write_text("stop", encoding="utf-8", newline="\n")
        with self.assertRaises(Cancelled):
            self.change(self.store, self.head, self.src, cancel=cancel, cache=self.cache)
        self.assertEqual(self.current(self.store), self.head)
        cancel.unlink()
        # Cancellation after the new revision is stored and verified, just before pointer replacement.
        import revision
        from unittest import mock
        real = revision.verify
        calls = []

        def verify_then_cancel(root, rev):
            result = real(root, rev)
            calls.append(rev)
            if len(calls) == 2:  # 1: prior, 2: the new revision
                cancel.write_text("late", encoding="utf-8", newline="\n")
            return result
        with mock.patch.object(revision, "verify", verify_then_cancel), self.assertRaises(Cancelled):
            self.change(self.store, self.head, delta=self.packet.__class__(self._move_packet()), cancel=cancel,
                        cache=self.cache)
        self.assertEqual(self.current(self.store), self.head)
        self.assertTrue((self.store/"revisions"/calls[1]).exists())
        cancel.unlink()
        # A missing or failing native tool is a compile failure; nothing is selected.
        broken = copy.deepcopy(self.doc)
        broken["assets"][0]["lod"]["ratios"] = [0.4]
        self.src.write_text(json.dumps(broken), encoding="utf-8", newline="\n")
        with self.assertRaises(CompileError):
            self.change(self.store, self.head, self.src, tools=self.root/"no-tools", cache=self.root/"cold")
        self.assertEqual(self.current(self.store), self.head)

    def test_omitted_ids_and_version_mixing_rejected(self):
        for drop in ("materials", "features", "collections"):
            subset = copy.deepcopy(self.doc)
            if drop == "materials":
                subset["materials"].append(dict(subset["materials"][1], id=MAT_NEW))
                self.src.write_text(json.dumps(subset), encoding="utf-8", newline="\n")
                self.head = self.change(self.store, self.head, self.src, cache=self.cache)
                subset["materials"].pop()
            elif drop == "features":
                subset["features"]["spawns"] = []
            else:
                subset["collections"] = {}
            self.src.write_text(json.dumps(subset), encoding="utf-8", newline="\n")
            with self.subTest(drop=drop), self.assertRaisesRegex(ValueError, "explicit deletion"):
                self.change(self.store, self.head, self.src, cache=self.cache)
        # Version-1 sources and packets cannot be applied to a version-3 store.
        shutil.copy(GOLDEN/"wedge.glb", self.root)
        legacy = json.loads((GOLDEN/"source.json").read_text(encoding="utf-8"))
        legacy["id"] = WORLD
        (self.root/"legacy.json").write_text(json.dumps(legacy), encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(ValueError, "version 3"):
            self.change(self.store, self.head, self.root/"legacy.json")
        self.packet.write_text(json.dumps({"version": 1, "world": WORLD, "kind": "delete", "type": "placement",
                                           "id": P1}), encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(ValueError, "version-2 delta"):
            self.change(self.store, self.head, delta=self.packet)

    def forge(self, mutate_asset=None, mutate_material=None, payload=None):
        index = json.loads((self.store/"revisions"/self.start).read_bytes())
        if payload is not None:
            data = envelope(payload)
            key = hashlib.sha256(data).hexdigest()
            (self.store/"objects"/key).write_bytes(data)
            if mutate_asset:
                mutate_asset(index["assets"][ASSET_SPHERE], key)
            if mutate_material:
                mutate_material(index["materials"][MAT_BRICK], key)
        elif mutate_asset:
            mutate_asset(index["assets"][ASSET_SPHERE], None)
        index["parent"] = self.start
        raw = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
        rev = hashlib.sha256(raw).hexdigest()
        (self.store/"revisions"/rev).write_bytes(raw)
        return rev

    def test_forged_revisions_cannot_activate(self):
        index = self.verify(self.store, self.start)
        mesh = bytearray(self.payload(index["assets"][ASSET_SPHERE]["mesh"]))
        col = self.payload(index["assets"][ASSET_SPHERE]["collision"])
        base = self.payload(index["materials"][MAT_BRICK]["textures"]["base"])
        normal = self.payload(index["materials"][MAT_BRICK]["textures"]["normal"])
        bad_normal = bytearray(mesh)
        first_vertex = 64 + 4*2 + 3*(8 + 8*2)
        struct.pack_into("<f", bad_normal, first_vertex + 12, 5.0)   # normal.x -> not unit
        set_mesh = lambda a, k: a.update(mesh=k)  # noqa: E731
        cases = {
            "MSH2 bad normal": dict(payload=bytes(bad_normal), mutate_asset=set_mesh),
            "collision used as mesh": dict(payload=col, mutate_asset=set_mesh),
            "mesh used as collision": dict(payload=bytes(mesh), mutate_asset=lambda a, k: a.update(collision=k)),
            "texture used as mesh": dict(payload=base, mutate_asset=set_mesh),
            "normal map as base colour": dict(payload=normal,
                                              mutate_material=lambda m, k: m["textures"].update(base=k)),
            "sRGB map as normal": dict(payload=base, mutate_material=lambda m, k: m["textures"].update(normal=k)),
            "bounds disagree": dict(mutate_asset=lambda a, k: a.update(bounds=[0, 0, 0, 1, 1, 1])),
            "slot without material": dict(mutate_asset=lambda a, k: a.update(materials=[MAT_BRICK])),
        }
        for name, case in cases.items():
            with self.subTest(name=name):
                rev = self.forge(**case)
                with self.assertRaises(ValueError):
                    self.verify(self.store, rev)
                with self.assertRaises(ValueError):
                    self.change(self.store, self.start, rollback=rev)
                self.assertEqual(self.current(self.store), self.start)

    def test_cli_exit_codes(self):
        script = ROOT/"tools/assetc/revision.py"

        def run(*args):
            return subprocess.run([sys.executable, "-B", str(script), str(self.store), *map(str, args),
                                   "--cache-dir", str(self.cache)], capture_output=True, timeout=600)
        self.packet.write_text(json.dumps({"version": 2, "world": WORLD, "kind": "placement",
                                           "value": dict(self.doc["placements"][0], position_m=[5, 5, 5])}), encoding="utf-8", newline="\n")
        self.assertEqual(run("not-a-digest", "--delta", self.packet).returncode, 1)  # invalid input
        stale = run("none", "--delta", self.packet)
        self.assertEqual(stale.returncode, 4, stale.stdout)
        cancel = self.root/"cancel"
        cancel.write_text("x", encoding="utf-8", newline="\n")
        cancelled = run(self.start, "--delta", self.packet, "--cancel-file", cancel)
        self.assertEqual(cancelled.returncode, 5, cancelled.stdout)
        cancel.unlink()
        broken = copy.deepcopy(self.doc)
        broken["assets"][1]["lod"] = {"ratios": [0.3], "max_error": 0.01}
        self.src.write_text(json.dumps(broken), encoding="utf-8", newline="\n")
        missing = subprocess.run([sys.executable, "-B", str(script), str(self.store), self.start, "--source",
                                  str(self.src), "--tools-dir", str(self.root/"none"), "--cache-dir",
                                  str(self.root/"cold")], capture_output=True, timeout=600)
        self.assertEqual(missing.returncode, 6, missing.stdout)
        ok = run(self.start, "--delta", self.packet, "--progress")
        self.assertEqual(ok.returncode, 0, ok.stdout)
        self.assertIn(b'"event": "selected"', ok.stderr)
        self.assertEqual(self.current(self.store), json.loads(ok.stdout)["active"])


@unittest.skipUnless(NATIVE, SKIP)
class MigrationV2toV3(unittest.TestCase):
    def test_v2_store_migrates_to_v3_and_rolls_back(self):
        from revision import change, current, verify
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            store = root/"store"
            shutil.copy(GOLDEN/"wedge.glb", root)
            shutil.copy(GOLDEN/"source.json", root)
            v2 = change(store, "none", root/"source.json")
            self.assertEqual(verify(store, v2)["version"], 2)
            legacy = json.loads((GOLDEN/"source.json").read_text(encoding="utf-8"))
            mat = uid(500)
            doc = {"version": 2, "id": legacy["id"], "cell_m": legacy["cell_m"],
                   "materials": [{"id": mat, "name": "plain", "base_color": [1, 1, 1, 1], "metallic": 0,
                                  "roughness": 1, "alpha": "opaque", "alpha_cutoff": 0.5, "surface": "stone",
                                  "textures": {}}],
                   "assets": [{"id": a["id"], "glb": a["glb"], "materials": [mat], "collision": "box",
                               "lod": None, "cast_shadow": True} for a in legacy["assets"]],
                   "placements": legacy["placements"], "collections": {}, "features": {}}
            (root/"world.json").write_text(json.dumps(doc), encoding="utf-8", newline="\n")
            v3 = change(store, v2, root/"world.json", cache=root/"cache")
            index = verify(store, v3)
            self.assertEqual(index["version"], 3)
            self.assertEqual(index["placements"], verify(store, v2)["placements"])
            self.assertEqual(change(store, v3, rollback=v2), v2)
            self.assertEqual(current(store), v2)


if __name__ == "__main__":
    unittest.main()
