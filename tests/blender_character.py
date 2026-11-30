"""V1.2 Phase D: standard humanoid in Blender -> validated -> clips sampled and packed -> runtime character.

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_character.py -- \
        --zip dist/WorldBuilder_V1.2.zip [--runtime] [--out DIR]

  * Humanoid Template validates; Blender pose positions equal the packed clips' forward kinematics in the
    runtime frame (1e-4 m) - the export frame conversion is exact;
  * the starter walk moves the left foot forward at mid-swing and the character faces -Z in the runtime
    (feet point forward, left hand on -X) - no backwards characters;
  * a Mixamo-named rig without a root fails validation with a hint, Map Bone Names fixes it;
  * a rig facing +Y, a cm-scale rig and missing walk/run clips are refused;
  * --runtime: the engine loads <world>/characters/player (event), walks and runs with it.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.2.zip"
OUT = Path(ARGS[ARGS.index("--out") + 1]) if "--out" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def refused(_op, needle):
    g, f = _op.split(".")
    try:
        r = getattr(getattr(bpy.ops, g), f)()
    except RuntimeError as e:
        assert needle in str(e), (needle, str(e))
        return
    raise AssertionError(f"{_op} should refuse ({needle}), returned {r}")


def select(obj):
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        if o is not None:
            o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    H = addon.services.humanoid
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir = str(ROOT)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with tempfile.TemporaryDirectory(prefix="wb-character-") as tmp:
        world = Path(tmp) / "character world"
        op("bobbin.new_world", directory=str(world))
        op("bobbin.create_humanoid_template")
        arm = bpy.context.view_layer.objects.active
        arm_name = arm.name
        op("bobbin.validate_humanoid")
        op("bobbin.publish_character")
        pkg = world / "characters" / "player"
        doc = json.loads((pkg / "character.json").read_text())
        clips = {c["state"]: json.loads((pkg / c["file"]).read_text()) for c in doc["clips"]}
        assert set(clips) >= {"idle", "walk", "run", "seated"}, clips.keys()
        ok(f"template validated and published: {len(doc['skeleton']['joints'])} joints, clips {sorted(clips)}")

        # Exact export: Blender pose head positions (armature space -> runtime) == FK of the packed samples.
        # The walk is packed in place, so compare against Blender positions minus the pelvis drift.
        order = [j["name"] for j in doc["skeleton"]["joints"]]
        walk = bpy.data.actions["walk"]
        arm.animation_data.action = walk
        start = int(walk.frame_range[0])
        worst = 0.0
        speed = clips["walk"]["root_speed_mps"]
        fps = bpy.context.scene.render.fps
        n = len(clips["walk"]["samples"])
        for k in (0, 7, 15, 22):
            bpy.context.scene.frame_set(start + k)
            fk = H.forward_kinematics(doc["skeleton"], clips["walk"]["samples"][k])
            drift = speed * (k / (n - 1)) * (n - 1) / fps   # metres travelled forward (-Z) by frame k
            for name, p in zip(order, fk):
                b = H.point_to_runtime(list(arm.pose.bones[name].head))
                b[2] += drift  # remove the forward travel the packer removed
                worst = max(worst, math.dist(b, p))
        assert worst < 1e-4, worst
        ok(f"Blender pose == packed FK in the runtime frame (worst {worst:.1e} m); walk speed {speed:.2f} m/s")

        # Direction sanity: facing -Z; mid-swing left foot ahead of the right one.
        rest = H.forward_kinematics(doc["skeleton"], clips["idle"]["samples"][0])
        P = dict(zip(order, rest))
        assert P["ball_l"][2] < P["foot_l"][2] and P["hand_l"][0] < 0, (P["ball_l"], P["foot_l"], P["hand_l"])
        quarter = H.forward_kinematics(doc["skeleton"], clips["walk"]["samples"][(n - 1) // 4])
        Q = dict(zip(order, quarter))
        assert Q["foot_l"][2] < Q["foot_r"][2] - 0.2, (Q["foot_l"], Q["foot_r"])
        S = dict(zip(order, H.forward_kinematics(doc["skeleton"], clips["seated"]["samples"][0])))
        assert S["calf_l"][2] < S["pelvis"][2] - 0.3 and abs(S["pelvis"][1] - 0.56) < 0.02, (S["calf_l"], S["pelvis"])
        ok("faces -Z (toes ahead, left hand on -X); walk swings the left foot forward; seated knees forward, pelvis 0.56 m")

        # Mixamo-named rig without a root: refused with a hint, then mapped.
        mix = arm.copy()
        mix.data = arm.data.copy()
        bpy.context.collection.objects.link(mix)
        select(mix)
        bpy.ops.object.mode_set(mode="EDIT")
        eb = mix.data.edit_bones
        eb["pelvis"].parent = None
        eb.remove(eb["root"])
        bpy.ops.object.mode_set(mode="OBJECT")
        inv = {v: k for k, v in H.MIXAMO.items()}
        for b in mix.data.bones:
            if b.name in inv:
                b.name = "mixamorig:" + inv[b.name]
        refused("bobbin.validate_humanoid", "Map Bone Names")
        op("bobbin.map_bone_names")
        op("bobbin.validate_humanoid")
        ok("Mixamo-named rig without root: refused with hint, Map Bone Names -> valid")
        # Facing +Y and centimetre rigs are refused.
        mix.rotation_euler.z = math.pi
        bpy.ops.object.transform_apply(rotation=True)
        refused("bobbin.validate_humanoid", "faces +Y")
        mix.rotation_euler.z = math.pi
        bpy.ops.object.transform_apply(rotation=True)
        mix.scale = (100, 100, 100)
        bpy.ops.object.transform_apply(scale=True)
        refused("bobbin.validate_humanoid", "metres")
        bpy.data.objects.remove(mix)
        arm = bpy.data.objects[arm_name]
        select(arm)
        for name in ("walk", "run"):
            bpy.data.actions[name].name = name + "_old"
        refused("bobbin.publish_character", "walk")
        for name in ("walk", "run"):
            bpy.data.actions[name + "_old"].name = name
        ok("refused: rig facing +Y, centimetre rig, missing walk/run clips")

        if "--runtime" in ARGS:
            engine = ROOT / "build" / "linux" / "engine" / "BobbinMill"
            # A tiny world to walk on: ground + spawn.
            bm = bmesh.new()
            bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=40.0)
            uv = bm.loops.layers.uv.verify()
            for f in bm.faces:
                for loop in f.loops:
                    loop[uv].uv = (loop.vert.co.x / 4, loop.vert.co.y / 4)
            mesh = bpy.data.meshes.new("ground")
            bm.to_mesh(mesh)
            bm.free()
            mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
            ground = bpy.data.objects.new("ground", mesh)
            bpy.context.scene.collection.objects.link(ground)
            select(ground)
            op("bobbin.identify")
            bpy.context.scene.cursor.location = (0, 0, 0)
            op("bobbin.create_spawn")
            op("bobbin.publish", scope="ALL")
            addon.services.tasks.run_until_idle(600)
            out = OUT or Path(tmp) / "routes"
            out.mkdir(parents=True, exist_ok=True)
            route = out / "character_walk.route.json"
            route.write_text(json.dumps({"description": "authored character walks and runs", "steps": [
                {"t0": 0.0, "action": "yaw 0"}, {"t0": 1.0, "action": "expect event character 'player' loaded"},
                {"t0": 1.1, "action": "mark w"}, {"t0": 1.1, "t1": 4.0, "move_y": 1.0},
                {"t0": 3.5, "action": "expect state walk"}, {"t0": 4.1, "action": "expect moved_from_mark_gt 3.0"},
                {"t0": 4.2, "t1": 6.5, "move_y": 1.0, "sprint": True}, {"t0": 6.0, "action": "expect state run"}]}))
            run = subprocess.run([str(engine), "--world", str(world), "--headless", "--script", str(route), "--duration", "7",
                                  "--report", str(out / "character_walk")], capture_output=True, text=True, timeout=300)
            report = json.loads((out / "character_walk.json").read_text())
            failed = [r for r in report["script_results"] if r.get("pass") is False]
            events = [e["text"] for e in report["events"] if "character" in e["text"]]
            assert run.returncode == 0 and not failed, (run.returncode, failed, events, run.stdout[-1500:])
            ok(f"runtime loaded the published character and walked/ran with it: {events[0]}")
        addon.services.tasks.shutdown()
    ok(f"character test complete on Blender {bpy.app.version_string}")


main()
