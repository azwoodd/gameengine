"""V1.2 Phase C: vehicle template -> custom body/wheel models -> published definition -> drivable in the runtime.

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_vehicle.py -- \
        --zip dist/WorldBuilder_V1.3.zip [--routes] [--out DIR]

  * a blank world with a flat ground and a spawn; Vehicle Template at the origin;
  * publish: the fitted definition (wheel order/flags, tyre size from the wheel mesh, body box from the body
    mesh, seat/exits/centre of mass) and visual assets (body + one shared placeholder wheel) are in the revision;
  * an "imported" model at the wrong scale and orientation (cm-sized body; a wheel modelled with its axle
    along Z and rotated by its object transform) -> Set As Body / Set As Wheels fit them to the template;
    the republished definition follows the new meshes and is a delta (vehicle feature + new assets);
  * validation: a seat moved outside the body and a 3-wheel template are refused with clear messages;
  * --routes: the runtime loads the visual parts (all loaded), drives the custom car and the delta republish
    while the engine runs rebuilds the vehicle in place ("updated from the new revision").
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import addon_utils
import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
OUT = Path(ARGS[ARGS.index("--out") + 1]) if "--out" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def log(m):
    print(f"[{time.time() - T0:7.1f}s] {m}", flush=True)


def ok(m):
    log("PASS " + m)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def publish(addon, expect_error=None):
    try:
        op("bobbin.publish", scope="ALL")
    except RuntimeError as error:
        assert expect_error and expect_error in str(error), error
        return None
    assert expect_error is None, f"publish should have been refused ({expect_error})"
    task = addon.services.tasks.current()
    addon.services.tasks.run_until_idle(900)
    assert task is None or task.state == "done", (task.state, list(task.log)[-3:])
    return addon.services.publish.last


def active(world):
    p = Path(world) / "store" / "active"
    return p.read_text(encoding="utf-8").strip() if p.is_file() else "none"


def index(world):
    return json.loads((Path(world) / "store" / "revisions" / active(world)).read_bytes())


def select(objs, active_obj):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active_obj


def ground(addon):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=60.0)
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:
        for loop in f.loops:
            loop[uv].uv = (loop.vert.co.x / 4, loop.vert.co.y / 4)
    mesh = bpy.data.meshes.new("ground")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(addon.services.scene.ensure_library_material("asphalt", str(ROOT)))
    obj = bpy.data.objects.new("ground", mesh)
    bpy.context.scene.collection.objects.link(obj)
    select([obj], obj)
    op("bobbin.identify")
    bpy.context.scene.cursor.location = (0, -8, 0)
    op("bobbin.create_spawn")


def custom_models():
    """A body built in centimetres (scale 100, like many imports) and a wheel whose mesh axle is Z with the
    object rotated so the visible axle is X."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(180, 430, 90), verts=bm.verts)        # 1.8 x 4.3 x 0.9 m in cm
    bmesh.ops.translate(bm, vec=(0, 0, 45 + 22), verts=bm.verts)   # bottom 22 cm above the origin
    cab = bmesh.ops.create_cube(bm, size=1.0)["verts"]
    bmesh.ops.scale(bm, vec=(160, 220, 55), verts=cab)
    bmesh.ops.translate(bm, vec=(0, -30, 140), verts=cab)
    mesh = bpy.data.meshes.new("imported body")
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new("imported paint")
    mat.use_nodes = True
    mesh.materials.append(mat)
    body = bpy.data.objects.new("imported body", mesh)
    body.location = (5, 5, 0)
    bpy.context.scene.collection.objects.link(body)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=20, radius1=0.4, radius2=0.4, depth=0.25)  # axle along Z
    mesh = bpy.data.meshes.new("imported wheel")
    bm.to_mesh(mesh)
    bm.free()
    tyre = bpy.data.materials.new("imported tyre")
    tyre.use_nodes = True
    mesh.materials.append(tyre)
    wheel = bpy.data.objects.new("imported wheel", mesh)
    wheel.location = (8, 8, 1)
    wheel.rotation_euler = (0, math.pi / 2, 0)   # axle now along X in the scene
    bpy.context.scene.collection.objects.link(wheel)
    bpy.context.view_layer.update()
    return body, wheel


def main():
    log(f"Blender {bpy.app.version_string}")
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir = str(ROOT)
    prefs.ack_timeout = 1.0
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with tempfile.TemporaryDirectory(prefix="wb-vehicle-") as tmp:
        world = Path(tmp) / "vehicle world"
        op("bobbin.new_world", directory=str(world))
        ground(addon)
        bpy.context.scene.cursor.location = (0, 0, 0)
        op("bobbin.create_vehicle_template")
        root = bpy.context.view_layer.objects.active
        assert root.bobbin.role == "VEHICLE"
        parts = addon.services.scene.vehicle_parts(root)
        assert len(parts["VEHICLE_WHEEL"]) == 4 and len(parts["VEHICLE_BODY"]) == 1
        publish(addon)
        idx = index(world)
        v = idx["features"]["vehicles"][0]["definition"]
        base = json.loads((ROOT / "data/vehicles/hatchback.json").read_text(encoding="utf-8"))
        assert abs(v["tyres"]["radius"] - base["tyres"]["radius"]) < 1e-3, v["tyres"]
        for got, want in zip(v["wheels"], base["wheels"]):  # template reproduces the base hatchback layout
            assert all(abs(a - b) < 0.02 for a, b in zip(got["position"], want["position"])), (got, want)
            assert got["drive"] == want.get("drive", False) and got["steer"] == want.get("steer", False), (got, want)
        assert set(v["visual"]["wheels"]) | {v["visual"]["body"]} <= set(idx["assets"]), v["visual"]
        assert len(set(v["visual"]["wheels"])) == 1, v["visual"]["wheels"]  # identical placeholder wheels share one asset
        ok(f"template publish: definition fitted (wheels match the base layout within 2 cm), "
           f"{1 + len(set(v['visual']['wheels']))} visual assets")
        rev_template = active(world)

        # Imported models: fit to the template.
        body, wheel = custom_models()
        select([body, root], root)
        op("bobbin.set_vehicle_part", part="BODY")
        select([wheel, root], root)
        op("bobbin.set_vehicle_part", part="WHEEL")
        parts = addon.services.scene.vehicle_parts(root)
        assert len(parts["VEHICLE_WHEEL"]) == 4 and parts["VEHICLE_BODY"][0] is body
        assert not any(o.bobbin.role == "NONE" and o.type == "MESH" and o.name.startswith("imported") for o in bpy.context.scene.objects)
        bpy.context.view_layer.update()
        publish(addon)
        idx = index(world)
        v = idx["features"]["vehicles"][0]["definition"]
        length = 2 * v["body"]["half_extents"][2]
        assert abs(length - 4.0) < 0.02, v["body"]  # fitted to the template body length (4.0 m)
        assert abs(v["tyres"]["radius"] - base["tyres"]["radius"]) < 0.01, v["tyres"]  # wheel scaled to the tyre
        assert v["body"]["offset"][1] - v["body"]["half_extents"][1] > 0.1, v["body"]  # bottom stays at clearance
        assert len(set(v["visual"]["wheels"])) == 2, v["visual"]["wheels"]  # left and right (flipped) orientations
        ok(f"imported body (cm, 4.3 m) and Z-axle wheel fitted: body {length:.2f} m long, tyre r {v['tyres']['radius']:.3f} m")
        packet = json.loads((world / "source" / "worldbuilder.delta.json").read_text(encoding="utf-8"))
        kinds = sorted({(o["kind"], o.get("list")) for o in packet["operations"]})
        assert ("feature", "vehicles") in kinds and ("placement", None) not in kinds, kinds
        ok(f"republish is a delta: {kinds}")

        seat = parts["VEHICLE_SEAT"][0]
        old = seat.location.copy()
        seat.location.z += 5.0
        publish(addon, expect_error="driver seat is outside the body")
        seat.location = old
        bpy.data.objects.remove(parts["VEHICLE_WHEEL"][0])
        publish(addon, expect_error="4, 6 or 8 wheels")
        ok("refused: seat outside the body; three wheels")

        if "--routes" in ARGS:
            # Rebuild four wheels from the template again for the runtime part.
            select([root], root)
            assert bpy.ops.bobbin.delete_from_world("EXEC_DEFAULT") == {"FINISHED"}  # tombstone + parts removed
            assert not [o for o in bpy.data.objects if o.bobbin.role in addon.services.scene.VEHICLE_PART_ROLES]
            bpy.context.scene.cursor.location = (0, 0, 0)
            op("bobbin.create_vehicle_template")
            root = bpy.context.view_layer.objects.active
            body, wheel = custom_models()
            select([body, root], root)
            op("bobbin.set_vehicle_part", part="BODY")
            select([wheel, root], root)
            op("bobbin.set_vehicle_part", part="WHEEL")
            bpy.context.view_layer.update()
            publish(addon)
            assert len(index(world)["features"]["vehicles"]) == 1, index(world)["features"]["vehicles"]
            engine = ROOT / "build" / "linux" / "engine" / "BobbinMill"
            out = OUT or Path(tmp) / "routes"
            out.mkdir(parents=True, exist_ok=True)
            route = out / "vehicle_template_drive.route.json"
            route.write_text(json.dumps({"description": "custom vehicle from a WorldBuilder template", "steps": [
                {"t0": 2.0, "action": "expect vehicle_visuals_loaded"},
                {"t0": 2.1, "action": "to_vehicle"}, {"t0": 2.5, "interact": True},
                {"t0": 2.7, "action": "expect possession driving"}, {"t0": 2.8, "action": "mark d"},
                {"t0": 2.8, "t1": 5.8, "throttle": 1.0}, {"t0": 5.9, "action": "expect moved_from_mark_gt 8.0"},
                {"t0": 6.0, "action": "expect vehicle_upright_gt 0.95"}]}), encoding="utf-8", newline="\n")
            run = subprocess.run([str(engine), "--world", str(world), "--headless", "--script", str(route), "--duration", "8",
                                  "--report", str(out / "vehicle_template_drive")], capture_output=True, text=True, timeout=300)
            report = json.loads((out / "vehicle_template_drive.json").read_text(encoding="utf-8"))
            failed = [r for r in report["script_results"] if r.get("pass") is False]
            assert run.returncode == 0 and not failed, (run.returncode, failed, run.stdout[-1500:])
            vis = report["final"]["vehicle"]
            ok(f"runtime: {vis['visual_parts_loaded']}/{vis['visual_parts']} visual parts loaded, custom car driven "
               f"(tyre r {vis['wheel_radius']:.3f} m)")
            # Hot update while the engine runs: move the wheels out by 5 cm, publish, expect an in-place rebuild.
            prefs.ack_timeout = 60.0
            prefs.runtime_args = "--headless --duration 120"
            op("bobbin.launch_engine")
            try:
                deadline = time.time() + 60
                while time.time() < deadline:
                    ack = addon.services.world.runtime_ack(world)
                    if ack and ack.get("revision") == active(world) and ack.get("state") == "active":
                        break
                    time.sleep(0.5)
                for w in addon.services.scene.vehicle_parts(root)["VEHICLE_WHEEL"]:
                    w.location.x += 0.05 if w.location.x > 0 else -0.05
                bpy.context.view_layer.update()
                last = publish(addon)
                assert last["status"] == "active", last
                packet = json.loads((world / "source" / "worldbuilder.delta.json").read_text(encoding="utf-8"))
                log("hot delta: " + str(sorted({(o["kind"], o.get("list")) for o in packet["operations"]})))
                logfile = world / "worldbuilder-engine.log"
                if "--keep" in ARGS:
                    import shutil
                    keep = Path(ARGS[ARGS.index("--keep") + 1])
                    shutil.rmtree(keep, ignore_errors=True)
                    shutil.copytree(world, keep)
                deadline = time.time() + 20
                while time.time() < deadline and "updated from the new revision" not in logfile.read_text(errors="replace", encoding="utf-8"):
                    time.sleep(0.5)
                assert "updated from the new revision" in logfile.read_text(errors="replace", encoding="utf-8"), logfile.read_text(encoding="utf-8")[-2000:]
                ok("engine running: republished template rebuilt the vehicle in place")
            finally:
                op("bobbin.stop_engine")
        addon.services.tasks.shutdown()
    ok(f"vehicle template test complete on Blender {bpy.app.version_string}")


main()
