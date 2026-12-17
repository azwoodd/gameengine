"""Runs inside Blender (background, factory settings): reads FBX animation files and writes, per file, an .npz of
the armature's motion in a Y-up frame, the same numbers bvh.forward gives for a BVH, so the tested bvh.convert path
does the rest. No Euler angles, no exporter.

    blender -b --factory-startup --python tools/motion_library/blender_dump.py -- OUT_DIR FILE.fbx [FILE.fbx ...]

Per file OUT_DIR/<stem>.npz: names (J), parents (J, -1 for the root), rest (J, 3) rest head positions,
rot (F, J, 3, 3) world rotation of each bone relative to its rest orientation, pos (F, J, 3) world head positions,
tail_rest (J, 3) and tail (F, J, 3) bone tails (the direction of leaf bones, as BVH end sites), fps. Positions are in metres after the importer's own unit handling (units_to_m 1.0). Blender's world is Z up;
everything is turned to Y up ((x, y, z) -> (x, z, -y)) as BVH readers expect. A line "dump ok|fail <file> ..."
is printed per file; the exit code is 0 only when every file was written.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

C = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])   # Blender Z up -> Y up


def _clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def dump(fbx, out_dir):
    _clear()
    bpy.ops.import_scene.fbx(filepath=str(fbx), use_anim=True, ignore_leaf_bones=False,
                             automatic_bone_orientation=False)
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise RuntimeError(f"{len(arms)} armatures")
    ob = arms[0]
    act = ob.animation_data.action if ob.animation_data else None
    if act is None:
        raise RuntimeError("no animation on the armature")
    f0, f1 = (int(round(v)) for v in act.frame_range)
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    bones = list(ob.data.bones)
    names = [b.name for b in bones]
    index = {n: i for i, n in enumerate(names)}
    parents = [index[b.parent.name] if b.parent else -1 for b in bones]
    W = np.array(ob.matrix_world)
    rest_m = [W @ np.array(b.matrix_local) for b in bones]
    rest = np.array([C @ m[:3, 3] for m in rest_m])
    tail_rest = np.array([C @ (W @ np.array(list(b.tail_local) + [1.0]))[:3] for b in bones])
    rest_r_inv = [np.linalg.inv(m[:3, :3]) for m in rest_m]
    F = f1 - f0 + 1
    rot = np.zeros((F, len(bones), 3, 3))
    pos = np.zeros((F, len(bones), 3))
    tail = np.zeros((F, len(bones), 3))
    for k, f in enumerate(range(f0, f1 + 1)):
        scene.frame_set(f)
        for j, b in enumerate(bones):
            m = W @ np.array(ob.pose.bones[b.name].matrix)
            r = m[:3, :3] @ rest_r_inv[j]
            # scale left in by the importer (unit scale on the object) is removed from the rotation
            u, _, vt = np.linalg.svd(r)
            r = u @ vt
            rot[k, j] = C @ r @ C.T
            pos[k, j] = C @ m[:3, 3]
            tail[k, j] = C @ (W @ np.array(list(ob.pose.bones[b.name].tail) + [1.0]))[:3]
    out = Path(out_dir) / (Path(fbx).name.split(".")[0] + ".npz")
    tmp = out.with_name(out.name + ".partial")       # the collector's clean step removes stale *.partial files
    with open(tmp, "wb") as fh:
        np.savez_compressed(fh, names=np.array(names), parents=np.array(parents), rest=rest, rot=rot, pos=pos,
                            tail_rest=tail_rest, tail=tail, fps=np.array(fps))
    tmp.replace(out)
    return out, F, fps


def main(argv):
    out_dir, files = argv[0], argv[1:]
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    failed = 0
    for f in files:
        try:
            out, F, fps = dump(f, out_dir)
            print(f"dump ok {f} -> {out.name} {F} frames at {fps:g} fps", flush=True)
        except Exception as e:  # one bad file must not stop the batch
            failed += 1
            print(f"dump fail {f}: {e}", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
