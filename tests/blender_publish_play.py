"""V1.2 Publish & Play: one button publishes the world and starts the engine on it.

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_publish_play.py -- \
        --zip dist/WorldBuilder_V1.4.zip

Needs the Linux runtime (build/linux/engine/BobbinMill), started headless through the extension's
"runtime arguments" preference. Checks:
  * a publish with problems (tilted water sheet) starts nothing and says why;
  * on a never-published world, Publish & Play publishes a full snapshot, then starts the engine, which
    acknowledges that revision as active;
  * with nothing changed, Publish & Play just starts the engine on the active revision;
  * with the engine already running, Publish & Play publishes a delta and the running engine acknowledges it
    (hot reload) - no second engine is started.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def log(message):
    print(f"[{time.time() - T0:7.1f}s] {message}", flush=True)


def ok(message):
    log("PASS " + message)


def play(addon):
    try:
        result = bpy.ops.bobbin.publish_and_play(scope="ALL")
    except RuntimeError as error:  # an operator reporting ERROR raises in background mode
        result = {"CANCELLED", str(error)}
    addon.services.tasks.run_until_idle(900)
    return result


def active(world):
    path = Path(world) / "store" / "active"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


def wait_ack(world, revision, timeout=60.0):
    path = Path(world) / "store" / "runtime_ack.json"
    end = time.time() + timeout
    while time.time() < end:
        try:
            ack = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ack = {}
        if ack.get("revision") == revision and ack.get("state") in ("active", "rejected"):
            return ack
        time.sleep(0.2)
    raise AssertionError(f"no runtime ack for {revision[:12]} within {timeout} s (last: {path.read_text(encoding="utf-8") if path.is_file() else 'none'})")


def wait_exit(publish, timeout=60.0):
    proc = publish.engine["proc"]
    proc.wait(timeout=timeout)
    return proc.returncode


def main():
    log(f"Blender {bpy.app.version_string}")
    engine_exe = ROOT / "build" / "linux" / "engine" / "BobbinMill"
    assert engine_exe.is_file(), "build the Linux runtime first"
    assert ZIP.is_file(), f"build the extension first: python3 scripts/package_worldbuilder.py ({ZIP} missing)"
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "run in an isolated profile (BLENDER_USER_EXTENSIONS)"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    publish = addon.services.publish
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir = str(ROOT)
    prefs.ack_timeout = 1.0
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with tempfile.TemporaryDirectory(prefix="wb-play-") as tmp:
        world = Path(tmp) / "play world"
        assert bpy.ops.bobbin.new_world(directory=str(world)) == {"FINISHED"}
        assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
        col = bpy.data.collections["Dev Test World"]
        water = next(o for o in col.objects if o.bobbin.role == "WATER")
        bpy.context.scene.bobbin_world.wait_for_ack = False

        # 1. Problems: nothing is published and no engine starts.
        water.rotation_euler.x = 0.2
        bpy.context.view_layer.update()
        result = play(addon)
        assert "FINISHED" not in result, result
        assert not publish.engine_running() and active(world) is None
        ok(f"Publish & Play with a problem: refused, no engine ({publish.last['message'][:70]})")
        water.rotation_euler.x = 0.0
        bpy.context.view_layer.update()

        # 2. First publish then launch (headless, fixed length).
        prefs.runtime_args = "--headless --virtual-fps 30 --duration 4"
        assert play(addon) == {"FINISHED"}
        first = active(world)
        assert first is not None, publish.last
        assert publish.engine_running() or publish.engine["proc"] is not None, "engine was not started"
        ack = wait_ack(world, first)
        assert ack["state"] == "active", ack
        assert wait_exit(publish) == 0
        ok(f"never-published world: full publish {first[:12]}, engine started and acknowledged it")

        # 3. Nothing changed: just starts the engine.
        proc_before = publish.engine["proc"]
        assert play(addon) == {"FINISHED"}
        assert publish.engine["proc"] is not proc_before, "engine not started for an unchanged scene"
        assert active(world) == first
        assert wait_exit(publish) == 0
        ok("unchanged scene: no publish, engine started on the active revision")

        # 4. Engine running: delta publish, hot reload, no second engine.
        prefs.runtime_args = "--headless --duration 60"  # real time: still running for the second publish
        assert play(addon) == {"FINISHED"}
        running = publish.engine["proc"]
        wait_ack(world, first)
        car = next(o for o in col.objects if o.bobbin.role == "VEHICLE" and o.name == "vehicle hatchback")
        car.location.x += 3.0
        bpy.context.view_layer.update()
        assert play(addon) == {"FINISHED"}
        second = active(world)
        assert second != first
        assert publish.engine["proc"] is running and publish.engine_running(), "a second engine was started"
        assert "running engine" in publish.last["message"], publish.last
        ack = wait_ack(world, second)
        assert ack["state"] == "active", ack
        publish.stop_engine()
        ok(f"engine running: delta {second[:12]} hot-loaded by the same engine (ack active)")
    log("ALL PASS")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.modules[MODULE].services.publish.stop_engine()
    sys.exit(1)
