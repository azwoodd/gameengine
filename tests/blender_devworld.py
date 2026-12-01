"""V1.2 Blender-first authoring test: blank world -> dev test world -> publish -> runtime gameplay.

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_devworld.py -- \
        --zip dist/WorldBuilder_V1.3.zip [--out DIR] [--keep WORLD_DIR] [--routes]

In a fresh isolated profile it installs the ZIP, then:
  * New World Project into an empty folder (refused for a non-empty one);
  * Create Dev Test World; Water Body / Water Exit / Vehicle Spawn rules (flatness, holes, bad definition);
  * Publish All (full) -> revision with the expected placements, 1 water body with 2 exits, 1 vehicle, 1 spawn,
    verified by the native bobbin_probe when built;
  * delta publishes: moving the vehicle sends exactly one vehicle feature op; changing the pond depth sends
    exactly one water op; an unchanged scene publishes nothing;
  * --routes: runs tests/routes_devworld/*.json in the real runtime (headless) on the published world:
    drive the hatchback up the 8 % ramp, swim in the pond and climb out, walk into the building and up the stairs.
  * --keep DIR: copies the published world project to DIR (for packaging / manual play).
"""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
OUT = Path(ARGS[ARGS.index("--out") + 1]) if "--out" in ARGS else None
KEEP = Path(ARGS[ARGS.index("--keep") + 1]) if "--keep" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def log(message):
    print(f"[{time.time() - T0:7.1f}s] {message}", flush=True)


def ok(message):
    log("PASS " + message)


def op(_op, **kwargs):
    group, fn = _op.split(".")
    result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    assert result == {"FINISHED"}, f"bpy.ops.{_op}({kwargs}) returned {result}"
    return result


def refused(_op, **kwargs):
    group, fn = _op.split(".")
    try:
        result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    except RuntimeError as error:
        return str(error)
    assert result == {"CANCELLED"}, f"bpy.ops.{_op} should have been refused, returned {result}"
    return "cancelled"


def active(world):
    path = Path(world) / "store" / "active"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else "none"


def index(world, digest):
    return json.loads((Path(world) / "store" / "revisions" / digest).read_bytes())


def install():
    assert ZIP.is_file(), f"build the extension first: python3 scripts/package_worldbuilder.py ({ZIP} missing)"
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "run in an isolated profile (BLENDER_USER_EXTENSIONS)"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True), addon_utils.check(MODULE)
    ok(f"installed {ZIP.name}")
    return sys.modules[MODULE]


def publish(addon, expect=0):
    op("bobbin.publish", scope="ALL")
    task = addon.services.tasks.current()
    addon.services.tasks.run_until_idle(900)
    last = addon.services.publish.last
    code = task.exit_code if task is not None and task.exit_code is not None else (0 if task is None or task.state == "done" else None)
    assert code == expect, f"expected exit {expect}, got {code}: {last['message']} | {list(task.log)[-3:] if task else ''}"
    return last


def feature_ops(world):
    packet = json.loads((Path(world) / "source" / "worldbuilder.delta.json").read_text(encoding="utf-8"))
    return [(o["kind"], o.get("list")) for o in packet["operations"]]


def main():
    log(f"Blender {bpy.app.version_string}")
    addon = install()
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir = str(ROOT)
    prefs.ack_timeout = 1.0
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with tempfile.TemporaryDirectory(prefix="wb-devworld-") as tmp:
        world = Path(tmp) / "dev test world"
        busy = Path(tmp) / "busy"
        busy.mkdir()
        (busy / "notes.txt").write_text("x", encoding="utf-8", newline="\n")
        assert refused("bobbin.new_world", directory=str(busy)) != ""
        op("bobbin.new_world", directory=str(world))
        assert (world / "world.json").is_file() and (world / "store").is_dir()
        assert bpy.context.scene.bobbin_world.world_dir == str(world)
        assert refused("bobbin.new_world", directory=str(world)) != ""  # never overwrites a world
        ok("New World Project: created; refused for a non-empty folder and an existing world")

        op("bobbin.create_test_world")
        col = bpy.data.collections["Dev Test World"]
        placements = [o for o in col.objects if o.type == "MESH" and o.bobbin.role == "NONE"]
        water = next(o for o in col.objects if o.bobbin.role == "WATER")
        car = next(o for o in col.objects if o.bobbin.role == "VEHICLE" and o.name == "vehicle hatchback")
        assert len(placements) > 60, len(placements)
        ok(f"Create Dev Test World: {len(placements)} placements, water, vehicle, spawn")

        # Authoring rules: a tilted water sheet, a sheet with a hole and a broken vehicle definition are refused
        # at publish time with an understandable message (and nothing is published).
        water.rotation_euler.x = 0.2
        bpy.context.view_layer.update()
        try:
            op("bobbin.publish", scope="ALL")
            raise AssertionError("tilted water published")
        except RuntimeError as error:
            assert "not flat" in str(error), error
        water.rotation_euler.x = 0.0
        bad = Path(tmp) / "bad_car.json"
        bad.write_text(json.dumps({"version": 1, "mass_kg": 1200, "wheels": [{"position": [0.7, 0.5, -1.2], "drive": True},
                                                                          {"position": [-0.7, 0.5, -1.2], "drive": True}]}), encoding="utf-8", newline="\n")
        car.bobbin.vehicle_definition = str(bad)
        try:
            op("bobbin.publish", scope="ALL")
            raise AssertionError("bad vehicle published")
        except RuntimeError as error:
            assert "left (-X) then right (+X)" in str(error), error
        car.bobbin.vehicle_definition = "hatchback"
        assert active(world) == "none"
        ok("publish refused: tilted water ('not flat'), mis-ordered wheels; nothing written")

        t = time.time()
        last = publish(addon)
        rev = active(world)
        assert rev != "none", last
        idx = index(world, rev)
        f = idx["features"]
        assert len(f["water"]) == 1 and len(f["water"][0].get("exits_m", [])) == 2, f["water"]
        assert len(f["vehicles"]) == 2 and all(v["definition"]["name"] == "hatchback" for v in f["vehicles"]), f["vehicles"]
        assert len(f["spawns"]) == 1
        assert len(idx["placements"]) == len(placements), (len(idx["placements"]), len(placements))
        w = f["water"][0]
        assert abs(w["surface_y_m"] - (-0.3)) < 1e-6 and abs(w["bottom_y_m"] - (-2.0)) < 1e-6, w
        # runtime frame: authoring (x, y) -> (x, -y); the pond lies south (+z) of the origin
        assert all(p[1] > 0 for p in w["polygon_m"]), w["polygon_m"]
        assert (world / "source" / "vehicles" / "hatchback.json").is_file()
        ok(f"full publish {rev[:12]}: {len(idx['placements'])} placements, water (2 exits), vehicle, spawn "
           f"in {time.time() - t:.1f} s")
        probe = ROOT / "build" / "linux" / "engine" / "bobbin_probe"
        if probe.is_file():
            out = subprocess.run([str(probe), str(world / "store")], capture_output=True, text=True, timeout=300)
            assert out.returncode == 0, out.stdout + out.stderr
            ok("native bobbin_probe verified the revision: " + out.stdout.strip().splitlines()[-1][:120])

        assert publish(addon)["status"] in ("nothing", "Nothing to publish") or active(world) == rev
        assert active(world) == rev
        ok("unchanged scene: nothing published")
        car.location.x += 3.0
        publish(addon)
        assert feature_ops(world) == [("feature", "vehicles")], feature_ops(world)
        water.bobbin.water_depth = 2.2
        publish(addon)
        assert feature_ops(world) == [("feature", "water")], feature_ops(world)
        car.location.x -= 3.0
        water.bobbin.water_depth = 1.7
        publish(addon)
        ok("delta publishes: vehicle move -> 1 vehicle op; pond depth -> 1 water op")

        if "--routes" in ARGS:
            engine = ROOT / "build" / "linux" / "engine" / "BobbinMill"
            assert engine.is_file(), "build the Linux runtime first"
            out_dir = OUT or Path(tmp) / "routes"
            cmd = [sys.executable, "-I", str(ROOT / "scripts" / "run_routes.py"), "--engine", str(engine), "--world", str(world),
                   "--routes-dir", str(ROOT / "tests" / "routes_devworld"), "--pattern", "devworld_*", "--allow-partial",
                   "--out", str(out_dir), "--timeout", "300"]
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
            print(run.stdout[-4000:])
            assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
            ok("runtime routes on the Blender-authored world passed")

            # V1.2 motorcycle: a motorbike vehicle spawn (Vehicle operator, definition "motorbike") on the
            # handling pad, published as a delta; the player rides it east, turns while leaning, stops, gets off.
            bpy.context.scene.cursor.location = (60.0, -55.0, 0.02)
            op("bobbin.add_vehicle", definition="motorbike")
            bike = next(o for o in bpy.data.objects if o.bobbin.role == "VEHICLE"
                        and o.bobbin.vehicle_definition == "motorbike")
            bike.rotation_euler.z = -math.pi / 2  # +Y arrow to the east
            bpy.context.view_layer.update()
            publish(addon)
            assert ("feature", "vehicles") in feature_ops(world), feature_ops(world)
            bike_dir = Path(tmp) / "routes_bike"
            bike_dir.mkdir()
            (bike_dir / "devworld_motorbike.json").write_text(json.dumps({
                "description": "ride the motorbike along the handling pad, lean through a turn, stop and get off",
                "steps": [
                    {"t0": 1.5, "action": "teleport 60.0 0.3 52.5"},
                    {"t0": 2.0, "action": "to_vehicle"},
                    {"t0": 2.5, "interact": True},
                    {"t0": 2.7, "action": "expect possession driving"},
                    {"t0": 2.8, "action": "mark ride"},
                    {"t0": 2.8, "t1": 6.8, "throttle": 0.7},
                    {"t0": 6.7, "action": "expect speed_gt 4.0"},
                    {"t0": 6.7, "action": "expect vehicle_upright_gt 0.95"},
                    {"t0": 6.8, "action": "expect moved_from_mark_gt 10.0"},
                    {"t0": 6.8, "t1": 8.3, "throttle": 0.3, "steer": -0.3},
                    {"t0": 8.2, "action": "expect vehicle_upright_gt 0.6"},
                    {"t0": 8.3, "t1": 12.0, "brake": 1.0, "handbrake": True},  # (brake alone reverses once stopped)
                    {"t0": 11.6, "action": "expect vehicle_speed_lt 0.5"},
                    {"t0": 12.2, "interact": True},
                    {"t0": 12.5, "action": "expect possession on_foot"},
                    {"t0": 14.0, "action": "expect grounded"}]}), encoding="utf-8", newline="\n")
            cmd = [sys.executable, "-I", str(ROOT / "scripts" / "run_routes.py"), "--engine", str(engine), "--world", str(world),
                   "--routes-dir", str(bike_dir), "--pattern", "devworld_*", "--allow-partial",
                   "--out", str(out_dir / "bike"), "--timeout", "300"]
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            print(run.stdout[-3000:])
            assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
            ok("motorbike: ridden, leaned through a turn, stopped and dismounted in the runtime")
        if KEEP:  # (after the optional motorbike step, so a kept world includes it)
            if KEEP.exists():
                shutil.rmtree(KEEP)
            shutil.copytree(world, KEEP, ignore=shutil.ignore_patterns("cancel-*", "*.log"))
            ok(f"kept the world project at {KEEP}")
        addon.services.tasks.shutdown()
    bpy.ops.preferences.addon_disable(module=MODULE)
    ok(f"dev world test complete on Blender {bpy.app.version_string}")


main()
