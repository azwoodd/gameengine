"""V1.3 motion-capture path in Blender (brief §16): BVH -> Map Bone Names -> animation source -> Motion Clean-up ->
Publish Character. Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wc/config BLENDER_USER_SCRIPTS=/tmp/wc/scripts BLENDER_USER_EXTENSIONS=/tmp/wc/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_mocap.py -- \
        --zip dist/WorldBuilder_V1.3.zip

A CMU-style BVH (the joint layout of the CMU / Bandai / most mocap libraries, with LHipJoint, LowerBack and Neck1
joints the standard does not have) is written here: a 0.8 m/s walk whose legs swing without regard to the
ground - so the feet slide like noisy capture - and a jittering spine. Blender's own BVH importer reads it; Map
Bone Names maps it; it becomes the Animation source of a standard humanoid; Motion Clean-up is set on its walk;
Publish Character writes the clips and reports the sliding before/after.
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

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
WORLD_ID = "8e3f4a5b-6c7d-4e8f-9a0b-1c2d3e4f5a6b"
T0 = time.time()

# joint, parent, offset from the parent (BVH: +Y up, the character faces +Z, its left is +X), metres
JOINTS = [("Hips", None, (0, 0.98, 0)), ("LHipJoint", "Hips", (0.05, -0.03, 0)), ("LeftUpLeg", "LHipJoint", (0.05, -0.02, 0)),
          ("LeftLeg", "LeftUpLeg", (0.0, -0.43, 0.0)), ("LeftFoot", "LeftLeg", (0.0, -0.42, 0.0)),
          ("LeftToeBase", "LeftFoot", (0.0, -0.06, 0.13)), ("RHipJoint", "Hips", (-0.05, -0.03, 0)),
          ("RightUpLeg", "RHipJoint", (-0.05, -0.02, 0)), ("RightLeg", "RightUpLeg", (0.0, -0.43, 0.0)),
          ("RightFoot", "RightLeg", (0.0, -0.42, 0.0)), ("RightToeBase", "RightFoot", (0.0, -0.06, 0.13)),
          ("LowerBack", "Hips", (0, 0.04, 0)), ("Spine", "LowerBack", (0, 0.08, 0)), ("Spine1", "Spine", (0, 0.15, 0)),
          ("Neck", "Spine1", (0, 0.25, 0)), ("Neck1", "Neck", (0, 0.05, 0)), ("Head", "Neck1", (0, 0.07, 0)),
          ("LeftShoulder", "Spine1", (0.03, 0.20, 0)), ("LeftArm", "LeftShoulder", (0.15, 0.0, 0)),
          ("LeftForeArm", "LeftArm", (0.0, -0.28, 0)), ("LeftHand", "LeftForeArm", (0.0, -0.25, 0)),
          ("RightShoulder", "Spine1", (-0.03, 0.20, 0)), ("RightArm", "RightShoulder", (-0.15, 0.0, 0)),
          ("RightForeArm", "RightArm", (0.0, -0.28, 0)), ("RightHand", "RightForeArm", (0.0, -0.25, 0))]
FPS, FRAMES, SPEED = 30, 90, 0.8


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def noise(k, salt):
    x = math.sin(k * 12.9898 + salt * 78.233) * 43758.5453
    return 2 * (x - math.floor(x)) - 1


def write_bvh(path):
    children = {}
    for n, p, _ in JOINTS:
        children.setdefault(p, []).append(n)
    offs = {n: o for n, _, o in JOINTS}
    lines = ["HIERARCHY"]

    def emit(n, depth):
        pad = "  " * depth
        lines.append(f"{pad}{'ROOT' if depth == 0 else 'JOINT'} {n}")
        lines.append(pad + "{")
        o = offs[n] if depth else (0.0, 0.0, 0.0)
        lines.append(f"{pad}  OFFSET {o[0]:.4f} {o[1]:.4f} {o[2]:.4f}")
        lines.append(f"{pad}  CHANNELS {'6 Xposition Yposition Zposition' if depth == 0 else '3'} Zrotation Xrotation Yrotation")
        if n in children:
            for c in children[n]:
                emit(c, depth + 1)
        else:
            lines.append(f"{pad}  End Site")
            lines.append(pad + "  {")
            lines.append(f"{pad}    OFFSET 0.0000 -0.0500 0.0000")
            lines.append(pad + "  }")
        lines.append(pad + "}")
    emit("Hips", 0)
    order = []

    def walk(n):
        order.append(n)
        for c in children.get(n, []):
            walk(c)
    walk("Hips")
    lines += ["MOTION", f"Frames: {FRAMES}", f"Frame Time: {1.0 / FPS:.6f}"]
    L = 0.85                                   # hip joint to ankle
    period, stance = FPS, 0.6                  # one gait cycle per second, 60 % of it planted
    # Hip angle amplitude that would keep a planted ankle still: the hips travel SPEED * stance seconds while the
    # foot is down. Capture-like error: the leg sweeps only 85 % of that, so every plant slides ~7 cm.
    theta = math.asin(0.85 * SPEED * stance / 2 / L)
    for k in range(FRAMES):
        rot = {n: [0.0, 0.0, 0.0] for n in order}   # Z X Y degrees
        hip_y = []
        for leg, knee, off in (("LeftUpLeg", "LeftLeg", 0.0), ("RightUpLeg", "RightLeg", 0.5)):
            u = (k / period + off) % 1.0
            if u < stance:                    # planted: foot ahead -> behind
                a = theta * (1 - 2 * u / stance)
                bend = 0.0
                hip_y.append(0.98 - L * (1 - math.cos(a)))
            else:                             # swing: back to the front, knee lifts the foot
                v = (u - stance) / (1 - stance)
                a = -theta + 2 * theta * v
                bend = 45 * math.sin(math.pi * v)
            rot[leg][1] = -math.degrees(a)    # BVH +X rotation pitches the leg backwards (the rig faces +Z)
            rot[knee][1] = bend
        rot["Spine"][0] = 3 * noise(k, 1)     # capture jitter
        rot["Spine1"][2] = 3 * noise(k, 2)
        rot["LeftArm"][0] = 70
        rot["RightArm"][0] = -70
        vals = [0.0, min(hip_y) if hip_y else 0.98, SPEED * k / FPS]
        for n in order:
            vals += rot[n]
        lines.append(" ".join(f"{v:.5f}" for v in vals))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-mocap-"))
    try:
        world = tmp / "mocap world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
            "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8", newline="\n")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.context.scene.render.fps = FPS
        bvh = tmp / "walk_capture.bvh"
        write_bvh(bvh)
        if not hasattr(bpy.ops.import_anim, "bvh"):
            addon_utils.enable("io_anim_bvh", default_set=True)
        op("import_anim.bvh", filepath=str(bvh), global_scale=1.0, frame_start=1, update_scene_fps=False,
           update_scene_duration=True, rotate_mode="NATIVE", axis_forward="-Z", axis_up="Y")
        cap = bpy.context.active_object
        assert cap.type == "ARMATURE" and len(cap.data.bones) == len(JOINTS), (cap.type, len(cap.data.bones))
        ok(f"Blender's BVH importer: {len(cap.data.bones)} joints, action {cap.animation_data.action.name!r}, "
           f"{int(cap.animation_data.action.frame_range[1])} frames")

        op("bobbin.map_bone_names")
        H = addon.services.humanoid
        bones = [{"name": b.name, "parent": b.parent.name if b.parent else None, "head": tuple(b.head_local)}
                 for b in cap.data.bones]
        problems = H.validate_animation_source(bones)
        assert problems == [], problems
        assert "LHipJoint" in cap.data.bones and "thigh_l" in cap.data.bones and "root" in cap.data.bones
        ok("Map Bone Names: CMU names mapped, extra mocap joints kept, root added; valid animation source")

        cap.animation_data.action.name = "walk"
        walk_action = cap.animation_data.action
        bpy.context.view_layer.objects.active = cap
        op("bobbin.create_humanoid_template")
        tpl = bpy.context.active_object
        for a in list(bpy.data.actions):           # the template's starter walk would shadow the capture
            if a != walk_action and a.name.startswith("walk"):
                a.name = "starter_walk_unused"
        tpl.bobbin.animation_source = cap

        def publish():
            bpy.context.view_layer.objects.active = tpl
            for o in bpy.context.scene.objects:
                o.select_set(o == tpl)
            info = addon.operators.character.publish_character(bpy.context, tpl, world / "characters" / "player")
            return info, json.loads((world / "characters" / "player" / "clips" / "walk.json").read_text(encoding="utf-8"))

        raw_info, raw_clip = publish()
        assert raw_info["cleanup"] == {}, raw_info["cleanup"]
        bpy.context.view_layer.objects.active = cap
        op("bobbin.motion_cleanup", smooth=5, foot_lock=True, ground=True, loop=False)
        assert json.loads(walk_action["bobbin_cleanup"])["foot_lock"] is True
        info, clip = publish()
        rep = info["cleanup"]["walk"]
        plants = sum(rep["contacts"].values())
        before = max(rep["slide_before_m"].values())
        after = max(rep["slide_after_m"].values())
        assert plants >= 2 and before > 0.05 and after < 0.01, rep
        assert len(clip["samples"]) == len(raw_clip["samples"]) and clip["samples"] != raw_clip["samples"]
        ok(f"Motion Clean-up at Publish Character: {plants} foot plants, sliding {before * 100:.1f} -> "
           f"{after * 100:.1f} cm, ground shift {rep.get('ground_shift_m', 0):+.3f} m; the action itself unchanged")

        def wobble(c):   # frame-to-frame change of the spine's local rotation (the jittered joints)
            total = 0.0
            for name in ("spine_01", "spine_02"):
                j = c["joints"].index(name)
                qs = [row[j][3:7] for row in c["samples"]]
                total += sum(1.0 - abs(sum(a * b for a, b in zip(qs[k], qs[k + 1]))) for k in range(len(qs) - 1))
            return total
        jw_raw, jw = wobble(raw_clip), wobble(clip)
        assert jw < 0.5 * jw_raw, (jw, jw_raw)
        ok(f"spine jitter smoothed: frame-to-frame rotation change {jw_raw:.2e} -> {jw:.2e}")
        ok(f"motion capture test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
