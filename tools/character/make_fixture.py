"""Write fixtures/character/standard/: a bobbin_humanoid_v1 character with procedural clips, plus golden
forward-kinematics positions for runtime_tests (Python FK vs ozz sampling must agree).

    python3 -B tools/character/make_fixture.py [OUT_DIR]

Clips are authored in Blender armature space (the character faces -Y) exactly as WorldBuilder samples a
Blender action, then packed with blender_addon/services/humanoid.py. The walk drifts the pelvis forward at
1.4 m/s (as Mixamo clips do); packing must remove that drift and report it as root_speed_mps.
"""
import importlib.util
import json
import math
from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parents[2]


def load_humanoid():
    for name in ("wb_addon", "wb_addon.services"):
        sys.modules.setdefault(name, types.ModuleType(name))
    spec = importlib.util.spec_from_file_location("wb_addon.services.humanoid", ROOT / "blender_addon/services/humanoid.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


H = load_humanoid()


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return [[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]]


def translate(t):
    return [[1, 0, 0, t[0]], [0, 1, 0, t[1]], [0, 0, 1, t[2]], [0, 0, 0, 1]]


def pose(heads, local_rot, pelvis_offset=(0, 0, 0)):
    """Armature-space matrices: rest frames are axis-aligned at the bone heads; local_rot rotates a bone (and its
    children) about its head. Blender X is the character's lateral axis, so rot_x swings limbs fore/aft."""
    out = {}
    for name, parent, head in H.STANDARD:
        rel = [head[k] - (heads[parent][k] if parent else 0.0) for k in range(3)]
        if name == "pelvis":
            rel = [rel[k] + pelvis_offset[k] for k in range(3)]
        local = H.matmul(translate(rel), local_rot.get(name, [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]))
        out[name] = local if parent is None else H.matmul(out[parent], local)
    return out


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "fixtures" / "character" / "standard"
    (out / "clips").mkdir(parents=True, exist_ok=True)
    heads = {n: h for n, _, h in H.STANDARD}
    bones = [{"name": n, "parent": p, "head": h} for n, p, h in H.STANDARD]
    assert H.validate_skeleton(bones) == [], H.validate_skeleton(bones)
    rest = pose(heads, {})
    skeleton = H.skeleton_record(bones, rest)
    order = [j["name"] for j in skeleton["joints"]]
    parents = {n: p for n, p, _ in H.STANDARD}
    fps = 30
    clips = {}
    # Blender, character facing -Y: a limb hanging along -Z swings FORWARD (-Y) under rot_x(-a) and backward under
    # rot_x(+a); knees flex with rot_x(+a) (shin back). idle: a slow breath; walk/run: contralateral swing,
    # pelvis drifting forward (as Mixamo clips do).
    idle = [pose(heads, {"spine_02": rot_x(0.03 * math.sin(2 * math.pi * k / 72))}) for k in range(73)]
    walk = []
    for k in range(31):
        ph = 2 * math.pi * k / 30
        rots = {"thigh_l": rot_x(-0.45 * math.sin(ph)), "thigh_r": rot_x(0.45 * math.sin(ph)),
                "calf_l": rot_x(0.5 * max(0.0, math.cos(ph))), "calf_r": rot_x(0.5 * max(0.0, -math.cos(ph))),
                "upperarm_l": rot_x(0.3 * math.sin(ph)), "upperarm_r": rot_x(-0.3 * math.sin(ph))}
        walk.append(pose(heads, rots, pelvis_offset=(0.0, -1.4 * k / fps, 0.02 * math.cos(2 * ph))))
    run = []
    for k in range(21):
        ph = 2 * math.pi * k / 20
        rots = {"thigh_l": rot_x(-0.8 * math.sin(ph)), "thigh_r": rot_x(0.8 * math.sin(ph)),
                "calf_l": rot_x(1.1 * max(0.0, math.cos(ph))), "calf_r": rot_x(1.1 * max(0.0, -math.cos(ph))),
                "spine_01": rot_x(0.15)}
        run.append(pose(heads, rots, pelvis_offset=(0.0, -4.2 * k / fps, 0.0)))
    seated = [pose(heads, {"thigh_l": rot_x(-1.57), "thigh_r": rot_x(-1.57), "calf_l": rot_x(1.0), "calf_r": rot_x(1.0)},
                   pelvis_offset=(0.0, 0.0, -0.42))] * 2
    for name, frames, loop in (("idle", idle, True), ("walk", walk, True), ("run", run, True), ("seated", seated, True)):
        clips[name] = H.clip_record(name, fps, frames, order, parents, in_place=True, loop=loop)
        (out / "clips" / f"{name}.json").write_text(H.dumps(clips[name]))
    doc = H.character_document(skeleton, clips, {n: n for n in clips})
    (out / "character.json").write_text(json.dumps(doc, indent=1))
    # Golden: runtime-frame model positions at chosen frames (Python FK on the packed local samples).
    golden = {}
    for name, frame in (("walk", 0), ("walk", 7), ("walk", 15), ("run", 5), ("seated", 0)):
        pos = H.forward_kinematics(skeleton, clips[name]["samples"][frame])
        golden[f"{name}@{frame}"] = {"time_s": frame / fps, "positions": {n: [round(c, 6) for c in p] for n, p in zip(order, pos)}}
    (out / "golden_fk.json").write_text(json.dumps({"fps": fps, "frames": golden}, indent=1))
    # Skinned body: a box segment around every bone (runtime frame), rigidly weighted to the bone, with
    # blended weights (50/50) at the knees and elbows; plus golden skinned positions for the walk at frame 7.
    rest_rows = [j["t"] + j["r"] + j["s"] for j in skeleton["joints"]]
    rest_pos = H.forward_kinematics(skeleton, rest_rows)
    jindex = {n: i for i, n in enumerate(order)}
    verts, idx = [], []
    blend = {"calf_l": "thigh_l", "calf_r": "thigh_r", "lowerarm_l": "upperarm_l", "lowerarm_r": "upperarm_r"}
    for name, parent, _ in H.STANDARD:
        if parent is None or name == "root":
            continue
        a, b = rest_pos[jindex[parent]], rest_pos[jindex[name]]
        lo = [min(a[k], b[k]) - 0.04 for k in range(3)]
        hi = [max(a[k], b[k]) + 0.04 for k in range(3)]
        base = len(verts)
        for c in range(8):
            p = [hi[0] if c & 1 else lo[0], hi[1] if c & 2 else lo[1], hi[2] if c & 4 else lo[2]]
            joints, weights = [jindex[parent]], [1.0]
            if parent in blend and p[1] > (a[1] + b[1]) / 2:  # upper end of a shin/forearm segment blends
                joints, weights = [jindex[parent], jindex[blend[parent]]], [0.5, 0.5]
            n = [p[k] - (lo[k] + hi[k]) / 2 for k in range(3)]
            ln = math.sqrt(sum(x * x for x in n)) or 1.0
            verts.append({"p": p, "n": [x / ln for x in n], "t": [1.0, 0.0, 0.0, 1.0], "uv": [0.0, 0.0],
                          "joints": joints, "weights": weights})
        for f in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)):
            idx += [base + f[0], base + f[1], base + f[2], base + f[0], base + f[2], base + f[3]]
    sub = [{"first": 0, "count": len(idx), "rgba": [0.7, 0.55, 0.45, 1.0], "metallic": 0.0, "roughness": 0.7}]
    (out / "body.skm").write_bytes(H.pack_skm1(order, verts, idx, sub))
    posed = H.skin_reference(verts, skeleton, rest_rows, clips["walk"]["samples"][7])
    (out / "golden_skin.json").write_text(json.dumps({"clip": "walk", "frame": 7, "time_s": 7 / fps,
                                                      "positions": [[round(c, 6) for c in p] for p in posed[::5]],
                                                      "stride": 5}, indent=0))
    print(f"wrote {out}: {len(order)} joints, clips {sorted(clips)}, walk root speed {clips['walk']['root_speed_mps']} m/s "
          f"(source {clips['walk']['motion_source']})")


if __name__ == "__main__":
    main()
