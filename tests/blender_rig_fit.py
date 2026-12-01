"""V1.3 automatic rigging assistance in Blender (brief §16): Fit Rig to Mesh on a humanoid mesh -> standard armature
at the fitted joints -> automatic weights -> Publish Character exports the skinned mesh.

    BLENDER_USER_CONFIG=/tmp/wr/config BLENDER_USER_SCRIPTS=/tmp/wr/scripts BLENDER_USER_EXTENSIONS=/tmp/wr/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_rig_fit.py -- \
        --zip dist/WorldBuilder_V1.3.zip

The mesh is a 1.70 m block figure in a T-pose (torso, head, two legs with feet pointing -Y, two arms), built here,
placed away from the origin to check the rig follows the mesh.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import addon_utils
import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def figure(height=1.70, offset=(3.0, -2.0, 0.0)):
    s = height / 1.80
    bm = bmesh.new()

    def block(c, half, cuts=3):
        geom = bmesh.ops.create_cube(bm, size=1.0)
        verts = geom["verts"]
        bmesh.ops.scale(bm, vec=(2 * half[0], 2 * half[1], 2 * half[2]), verts=verts)
        bmesh.ops.translate(bm, vec=Vector(c) * 1.0 + Vector(offset), verts=verts)
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.subdivide_edges(bm, edges=edges, cuts=cuts, use_grid_fill=True)
    block((0, 0, 1.25 * s), (0.17 * s, 0.10 * s, 0.30 * s))
    block((0, 0, 1.67 * s), (0.09 * s, 0.10 * s, 0.12 * s))
    for side in (1, -1):
        block((side * 0.10 * s, 0, 0.51 * s), (0.065 * s, 0.07 * s, 0.43 * s), cuts=6)
        block((side * 0.11 * s, -0.06 * s, 0.035 * s), (0.055 * s, 0.13 * s, 0.035 * s))
        block((side * 0.52 * s, 0, 1.47 * s), (0.33 * s, 0.045 * s, 0.045 * s), cuts=6)
    me = bpy.data.meshes.new("figure")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Figure", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-rig-"))
    try:
        world = tmp / "rig world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "9f4a5b6c-7d8e-4f9a-8b1c-2d3e4f5a6b7c", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8", newline="\n")
        bpy.context.preferences.addons[MODULE].preferences.engine_dir = str(ROOT)
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        fig = figure()
        for o in bpy.context.scene.objects:
            o.select_set(o == fig)
        bpy.context.view_layer.objects.active = fig
        op("bobbin.fit_rig_to_mesh")
        arm = fig.find_armature()
        assert arm is not None
        H = addon.services.humanoid
        bones = [{"name": b.name, "parent": b.parent.name if b.parent else None, "head": tuple(b.head_local)}
                 for b in arm.data.bones]
        assert H.validate_skeleton(bones) == [], H.validate_skeleton(bones)
        # The rig origin (root) is the centre of the figure's plan bounding box on the ground: x 3.0 exactly,
        # y shifted ~4 cm forward by the feet that stick out to -Y.
        xs = [(fig.matrix_world @ v.co).x for v in fig.data.vertices]
        ys = [(fig.matrix_world @ v.co).y for v in fig.data.vertices]
        assert abs(arm.location.x - (min(xs) + max(xs)) / 2) < 1e-4 and abs(arm.location.y - (min(ys) + max(ys)) / 2) < 1e-4
        assert abs(arm.location.x - 3.0) < 0.02 and abs(arm.location.y + 2.0) < 0.06, arm.location
        hand = arm.matrix_world @ arm.data.bones["hand_l"].head_local
        assert hand.x > 3.0 + 0.6, hand
        ok(f"Fit Rig to Mesh: standard rig at the figure ({arm.location.x:.2f}, {arm.location.y:.2f}), left hand at "
           f"x {hand.x - 3.0:.2f} m, valid standard skeleton")

        groups = {g.index: g.name for g in fig.vertex_groups}
        unweighted = [v.index for v in fig.data.vertices if not any(g.weight > 1e-6 for g in v.groups)]
        assert not unweighted, len(unweighted)
        tip = max(fig.data.vertices, key=lambda v: v.co.x)          # left fingertip
        best = max(tip.groups, key=lambda g: g.weight)
        assert groups[best.group] in ("hand_l", "lowerarm_l"), groups[best.group]
        foot = min(fig.data.vertices, key=lambda v: v.co.y + abs(v.co.x - 3.11) + v.co.z)
        bestf = max(foot.groups, key=lambda g: g.weight)
        assert groups[bestf.group] in ("foot_l", "ball_l", "calf_l"), groups[bestf.group]
        ok(f"automatic weights: every one of {len(fig.data.vertices)} vertices weighted; fingertip -> "
           f"{groups[best.group]}, toe -> {groups[bestf.group]}")

        for o in bpy.context.scene.objects:
            o.select_set(o == arm)
        bpy.context.view_layer.objects.active = arm
        op("bobbin.publish_character")
        folder = world / "characters" / "player"
        doc = json.loads((folder / "character.json").read_text(encoding="utf-8"))
        assert (folder / "body.skm").is_file() and {c["state"] for c in doc["clips"]} >= {"idle", "walk", "run"}
        ok(f"Publish Character: {len(doc['skeleton']['joints'])} joints, clips "
           f"{sorted(c['state'] for c in doc['clips'])}, skinned mesh {(folder / 'body.skm').stat().st_size} bytes")
        ok(f"rig fitting test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
