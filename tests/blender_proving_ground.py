"""V1.4 brief §26: infrastructure proving ground in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wp/config BLENDER_USER_SCRIPTS=/tmp/wp/scripts BLENDER_USER_EXTENSIONS=/tmp/wp/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_proving_ground.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

Builds the proving ground, checks bays / statuses / cameras / scale references, that pending bays are empty and
labelled, that the engine camera arguments look the same way as the Blender cameras, runs the validation report
(which must find the placeholders' open connectors and no errors), replaces a placeholder with a registered asset,
and publishes the whole ground (reference objects excluded). --keep copies the world for engine renders.
"""
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import addon_utils
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
KEEP = Path(ARGS[ARGS.index("--keep") + 1]) if "--keep" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    import importlib
    PG = importlib.import_module(MODULE + ".services.proving_ground")  # noqa: F841 (imported lazily by the add-on)
    tmp = Path(tempfile.mkdtemp(prefix="wb-pg-"))
    try:
        world = tmp / "proving ground"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "5e6f7a8b-9c0d-4e1f-8a2b-3c4d5e6f7a8b", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout, prefs.infra_library = str(ROOT), 1.0, str(tmp / "kit")
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)

        assert bpy.ops.bobbin.proving_ground() == {"FINISHED"}
        summary = json.loads(bpy.data.texts["proving_ground.json"].as_string())
        bays = {b["key"]: b for b in summary["bays"]}
        required = ["road_narrow", "road_wide", "road_transition", "road_camber", "road_curved", "junction_t",
                    "junction_cross", "roundabout", "dropped_kerb", "crossing", "kerb_transition", "rail_straight",
                    "rail_curved", "rail_double", "turnout", "crossover", "viaduct_brick", "bridge_steel",
                    "bridge_over_road", "bridge_over_canal", "canal_wall", "towpath", "terrain_grading"]
        assert sorted(bays) == sorted(required), sorted(set(required) ^ set(bays))
        for k, b in bays.items():
            assert len(b["cameras"]) == 5 and {c["name"] for c in b["cameras"]} == {"closeup", "eye", "vehicle", "overview", "distant"}
            if b["status"] == "pending":
                assert b["objects"] == [], (k, b["objects"])
            else:
                assert b["objects"], k
        statuses = {s: sum(1 for b in bays.values() if b["status"] == s) for s in ("built", "placeholder", "pending")}
        ok(f"proving ground: {len(bays)} bays {statuses}; 5 cameras each; pending bays empty and labelled")

        roads = [o for o in bpy.data.objects if o.name.startswith("PG ") and o.type == "CURVE"]
        surfaces = [o for o in bpy.data.objects if o.type == "MESH" and "road" in o.name.lower() and o.bobbin.role == "NONE"]
        assert len(roads) >= 9 and surfaces, (len(roads), len(surfaces))
        sleepers = [o for o in bpy.data.objects if o.get("bobbin_proving_placeholder") == "sleeper.concrete" or
                    (o.type == "MESH" and o.data.get("bobbin_asset_id") and o.data.name.startswith("sleeper"))]
        meshes = {o.data.name for o in bpy.data.objects if o.type == "MESH" and o.data.name.startswith("sleeper.concrete")}
        assert len(meshes) <= 4, meshes            # one shared mesh per track (instancing-friendly)
        refs = [o for o in bpy.data.objects if o.bobbin.role == "REFERENCE"]
        assert any(o.name.startswith("scale person") for o in refs) and any(o.name.startswith("CAM ") for o in refs)
        ok(f"{len(roads)} road curves built with Road From Curve; sleepers share {len(meshes)} mesh(es); scale and "
           f"cameras are reference objects ({len(refs)})")

        # engine camera arguments look where the Blender camera looks
        cam = bpy.data.objects["CAM road_wide eye"]
        e = next(c for c in bays["road_wide"]["cameras"] if c["name"] == "eye")["engine_camera"]
        fwd_blender = (cam.matrix_world.to_3x3() @ Vector((0, 0, -1))).normalized()
        yaw, pitch = math.radians(e[3]), math.radians(e[4])
        fwd_rt = Vector((-math.sin(yaw) * math.cos(pitch), math.sin(pitch), -math.cos(yaw) * math.cos(pitch)))
        fwd_rt_in_blender = Vector((fwd_rt.x, -fwd_rt.z, fwd_rt.y))
        assert fwd_blender.dot(fwd_rt_in_blender) > 0.999, (fwd_blender, fwd_rt_in_blender)
        assert abs(e[1] - cam.location.z) < 1e-3 and abs(e[2] + cam.location.y) < 1e-3
        ok(f"engine --camera {e} matches the Blender camera direction")

        assert bpy.ops.bobbin.proving_validate() == {"FINISHED"}
        rep = addon.operators.infrastructure.BOBBIN_OT_proving_validate.last
        assert rep["errors"] == [], rep["errors"][:5]
        assert rep["summary"]["open_connectors"] > 0 and "visual approval" in rep["note"]
        ok(f"validation report: {rep['summary']}")

        # replace an HB2 kerb placeholder with a registered asset (here: the template registered as is)
        infra = addon.operators.infrastructure
        prof = infra.profiles()["kerb.hb2"]
        root = infra.build_template(bpy.context, prof)
        for o in bpy.context.view_layer.objects:
            o.select_set(o == root)
        bpy.context.view_layer.objects.active = root
        assert bpy.ops.bobbin.infra_register(profile="kerb.hb2") == {"FINISHED"}
        bpy.context.window_manager.bobbin_infra.choice = json.loads(root["bobbin_infra_asset"])["asset_id"]
        ph = next(o for o in bpy.data.objects if o.get("bobbin_proving_placeholder") == "kerb.hb2"
                  and o.bobbin.role != "REFERENCE" and o is not root)
        pid = ph.get("bobbin_placement_id")
        for o in bpy.context.view_layer.objects:
            o.select_set(o == ph)
        assert bpy.ops.bobbin.infra_replace() == {"FINISHED"} and ph.data == root.data
        assert ph.get("bobbin_placement_id") == pid
        tcoll = root.users_collection[0]
        for o in list(tcoll.all_objects):
            bpy.data.objects.remove(o)
        bpy.data.collections.remove(tcoll)
        ok("HB2 kerb placeholder replaced by a registered asset (transform and placement ID kept)")

        for o in bpy.context.view_layer.objects:
            o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = next(o for o in bpy.context.view_layer.objects if o.select_get())
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        last = addon.services.publish.last
        assert last["status"] == "published", last.get("message")
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())
        ok(f"published: {len(rev['placements'])} placements, {len(rev['assets'])} assets (reference objects excluded)")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
            (KEEP / "proving_ground.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        ok(f"proving ground test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
