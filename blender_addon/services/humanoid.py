# SPDX-License-Identifier: GPL-3.0-or-later
"""Bobbin humanoid standard (V1.2, docs/v1.2/HUMANOID_STANDARD.md): skeleton, name maps, validation,
coordinate conversion and animation clip packing. Pure Python (no bpy): unit-tested in
tests/test_humanoid.py; the Blender operators feed it bone matrices.

Frames
  Blender armature space: the character faces -Y, +Z up, +X is the character's LEFT (Blender, Rigify, MPFB and
  imported Mixamo rigs all face -Y). Runtime character space: faces -Z, +Y up, +X is the character's RIGHT.
  The mapping P: (x, y, z) -> (-x, z, y) is a proper rotation (det +1): a 180-degree turn about the vertical
  plus Blender's Z-up to the runtime's Y-up. Joint frames are conjugated (P M P^-1), so local transforms and
  positions stay consistent and nothing is mirrored. Getting this wrong makes characters face or walk
  backwards (cf. V1.2 defect C01).
"""
import json
import math

SKELETON_NAME = "bobbin_humanoid_v1"
FORMAT_VERSION = 1

# name, parent, head position (Blender armature space, metres) for a 1.80 m A-pose rest. Bones point from
# their head to their child's head (tails are only for display). "root" sits on the ground between the feet.
STANDARD = [
    ("root", None, (0.0, 0.0, 0.0)),
    ("pelvis", "root", (0.0, 0.0, 0.98)),
    ("spine_01", "pelvis", (0.0, 0.01, 1.08)),
    ("spine_02", "spine_01", (0.0, 0.01, 1.20)),
    ("spine_03", "spine_02", (0.0, 0.0, 1.33)),
    ("neck_01", "spine_03", (0.0, -0.01, 1.52)),
    ("head", "neck_01", (0.0, -0.02, 1.62)),
    ("clavicle_l", "spine_03", (0.03, -0.02, 1.47)),
    ("upperarm_l", "clavicle_l", (0.18, 0.0, 1.46)),
    ("lowerarm_l", "upperarm_l", (0.38, 0.01, 1.28)),
    ("hand_l", "lowerarm_l", (0.55, -0.02, 1.12)),
    ("clavicle_r", "spine_03", (-0.03, -0.02, 1.47)),
    ("upperarm_r", "clavicle_r", (-0.18, 0.0, 1.46)),
    ("lowerarm_r", "upperarm_r", (-0.38, 0.01, 1.28)),
    ("hand_r", "lowerarm_r", (-0.55, -0.02, 1.12)),
    ("thigh_l", "pelvis", (0.10, 0.0, 0.93)),
    ("calf_l", "thigh_l", (0.11, -0.01, 0.50)),
    ("foot_l", "calf_l", (0.12, 0.03, 0.08)),
    ("ball_l", "foot_l", (0.12, -0.11, 0.02)),
    ("thigh_r", "pelvis", (-0.10, 0.0, 0.93)),
    ("calf_r", "thigh_r", (-0.11, -0.01, 0.50)),
    ("foot_r", "calf_r", (-0.12, 0.03, 0.08)),
    ("ball_r", "foot_r", (-0.12, -0.11, 0.02)),
]
REQUIRED = [name for name, _, _ in STANDARD]
PARENT = {name: parent for name, parent, _ in STANDARD}
# Optional bones (allowed, exported when present): fingers and twist bones under the standard parents.
OPTIONAL_PREFIXES = ("thumb_", "index_", "middle_", "ring_", "pinky_", "upperarm_twist", "lowerarm_twist",
                     "thigh_twist", "calf_twist", "ik_", "attach_")
STATES = ("idle", "walk", "run", "jump", "fall", "land", "swim", "seated")
REQUIRED_STATES = ("idle", "walk", "run")

# Common source rigs -> standard names. Retarget by renaming when the hierarchy matches.
MIXAMO = {"Hips": "pelvis", "Spine": "spine_01", "Spine1": "spine_02", "Spine2": "spine_03", "Neck": "neck_01",
          "Head": "head", "LeftShoulder": "clavicle_l", "LeftArm": "upperarm_l", "LeftForeArm": "lowerarm_l",
          "LeftHand": "hand_l", "RightShoulder": "clavicle_r", "RightArm": "upperarm_r", "RightForeArm": "lowerarm_r",
          "RightHand": "hand_r", "LeftUpLeg": "thigh_l", "LeftLeg": "calf_l", "LeftFoot": "foot_l",
          "LeftToeBase": "ball_l", "RightUpLeg": "thigh_r", "RightLeg": "calf_r", "RightFoot": "foot_r",
          "RightToeBase": "ball_r"}
RIGIFY_DEF = {"DEF-spine": "pelvis", "DEF-spine.001": "spine_01", "DEF-spine.002": "spine_02",
              "DEF-spine.003": "spine_03", "DEF-spine.004": "neck_01", "DEF-spine.006": "head",
              "DEF-shoulder.L": "clavicle_l", "DEF-upper_arm.L": "upperarm_l", "DEF-forearm.L": "lowerarm_l",
              "DEF-hand.L": "hand_l", "DEF-shoulder.R": "clavicle_r", "DEF-upper_arm.R": "upperarm_r",
              "DEF-forearm.R": "lowerarm_r", "DEF-hand.R": "hand_r", "DEF-thigh.L": "thigh_l", "DEF-shin.L": "calf_l",
              "DEF-foot.L": "foot_l", "DEF-toe.L": "ball_l", "DEF-thigh.R": "thigh_r", "DEF-shin.R": "calf_r",
              "DEF-foot.R": "foot_r", "DEF-toe.R": "ball_r"}


# V1.3: motion-capture skeletons. CMU-style BVH (also Blender's BVH importer output for most mocap libraries)
# shares Mixamo's limb names; these are its spine/neck names. Joints not listed (LHipJoint, LowerBack, Neck1,
# fingers ...) stay as they are: an animation source only needs the standard joints it has (retargeting works in
# armature space, so extra joints in between do not matter).
CMU_BVH = {"Spine": "spine_01", "Spine1": "spine_02", "Spine2": "spine_03", "Neck": "neck_01", "Head": "head",
           "Chest": "spine_03", "Chest2": "spine_03", "LeftCollar": "clavicle_l", "RightCollar": "clavicle_r",
           "LeftUpArm": "upperarm_l", "RightUpArm": "upperarm_r", "LeftLowArm": "lowerarm_l",
           "RightLowArm": "lowerarm_r", "LeftUpLeg": "thigh_l", "RightUpLeg": "thigh_r", "LeftLowLeg": "calf_l",
           "RightLowLeg": "calf_r", "LeftToe": "ball_l", "RightToe": "ball_r"}
# Core joints an animation source must have (fingers, clavicles, balls and spine_02/03 are optional there).
SOURCE_CORE = ("pelvis", "spine_01", "head", "upperarm_l", "lowerarm_l", "hand_l", "upperarm_r", "lowerarm_r",
               "hand_r", "thigh_l", "calf_l", "foot_l", "thigh_r", "calf_r", "foot_r")


def map_name(name):
    """Standard name for a bone of a known source rig (None when unknown). Handles 'mixamorig:' prefixes."""
    base = name.split(":", 1)[-1]
    if base in MIXAMO:
        return MIXAMO[base]
    if name in RIGIFY_DEF:
        return RIGIFY_DEF[name]
    if base in CMU_BVH:
        return CMU_BVH[base]
    return name if name in PARENT else None


def validate_animation_source(bones):
    """Problems of a rig used only as an animation source (motion capture, a library rig): the core standard
    joints must exist, each below a joint that is its standard ancestor (extra joints in between are allowed),
    with left/right on the correct sides and the character facing -Y. (V1.3: V1.2 required the full standard
    skeleton, so a mocap rig with LHipJoint/LowerBack joints could not be used.)"""
    by = {b["name"]: b for b in bones}
    missing = [n for n in SOURCE_CORE if n not in by]
    if missing:
        return [f"animation source is missing {', '.join(missing[:8])} - use Map Bone Names"]
    problems = []

    def ancestors(n):
        out, p = [], by[n]["parent"]
        while p is not None and p in by and len(out) < 64:
            out.append(p)
            p = by[p]["parent"]
        return out
    for n in SOURCE_CORE:
        want = PARENT[n]
        while want is not None and want not in by:
            want = PARENT[want]
        if want is not None and want not in ancestors(n):
            problems.append(f"bone {n}: must be below {want}")
    h = lambda n: by[n]["head"]  # noqa: E731
    if not h("hand_l")[0] > 0 > h("hand_r")[0] or not h("thigh_l")[0] > 0 > h("thigh_r")[0]:
        problems.append("left/right are swapped: *_l bones must be on +X (the character's left when it faces -Y)")
    if h("pelvis")[2] < h("calf_l")[2]:
        problems.append("pelvis is below the knees (upside down? BVH imports may need Y-up / -Z forward)")
    return problems


# ---- small matrix helpers (row-major 4x4 lists; column vectors: p' = M p) --------------------------------------
P = [[-1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
P_INV = [[-1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]]  # P is its own inverse


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def inverse_rigid(m):
    """Inverse of a rotation(+uniform scale)+translation matrix."""
    r = [[m[j][i] for j in range(3)] for i in range(3)]  # transpose
    s2 = sum(m[0][k] ** 2 for k in range(3)) or 1.0
    r = [[r[i][j] / s2 for j in range(3)] for i in range(3)]
    t = [-sum(r[i][k] * m[k][3] for k in range(3)) for i in range(3)]
    return [r[0] + [t[0]], r[1] + [t[1]], r[2] + [t[2]], [0.0, 0.0, 0.0, 1.0]]


def to_runtime(m):
    """Conjugate a Blender-armature-space joint matrix into the runtime character frame."""
    return matmul(matmul(P, m), P_INV)


def point_to_runtime(p):
    return [-p[0] + 0.0, p[2] + 0.0, p[1] + 0.0]


def decompose(m):
    """(translation, quaternion xyzw, scale) of a 4x4 with positive scale."""
    sx = math.sqrt(sum(m[i][0] ** 2 for i in range(3)))
    sy = math.sqrt(sum(m[i][1] ** 2 for i in range(3)))
    sz = math.sqrt(sum(m[i][2] ** 2 for i in range(3)))
    r = [[m[i][0] / sx, m[i][1] / sy, m[i][2] / sz] for i in range(3)]
    tr = r[0][0] + r[1][1] + r[2][2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = [(r[2][1] - r[1][2]) / s, (r[0][2] - r[2][0]) / s, (r[1][0] - r[0][1]) / s, 0.25 * s]
    elif r[0][0] > r[1][1] and r[0][0] > r[2][2]:
        s = math.sqrt(1.0 + r[0][0] - r[1][1] - r[2][2]) * 2
        q = [0.25 * s, (r[0][1] + r[1][0]) / s, (r[0][2] + r[2][0]) / s, (r[2][1] - r[1][2]) / s]
    elif r[1][1] > r[2][2]:
        s = math.sqrt(1.0 + r[1][1] - r[0][0] - r[2][2]) * 2
        q = [(r[0][1] + r[1][0]) / s, 0.25 * s, (r[1][2] + r[2][1]) / s, (r[0][2] - r[2][0]) / s]
    else:
        s = math.sqrt(1.0 + r[2][2] - r[0][0] - r[1][1]) * 2
        q = [(r[0][2] + r[2][0]) / s, (r[1][2] + r[2][1]) / s, 0.25 * s, (r[1][0] - r[0][1]) / s]
    n = math.sqrt(sum(c * c for c in q))
    q = [c / n for c in q]
    if q[3] < 0:
        q = [-c for c in q]
    return [m[0][3], m[1][3], m[2][3]], q, [sx, sy, sz]


def compose(t, q, s=(1.0, 1.0, 1.0)):
    x, y, z, w = q
    r = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [[r[i][0] * s[0], r[i][1] * s[1], r[i][2] * s[2], t[i]] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def _r(v, n=6):
    return [round(x, n) + 0.0 for x in v]


# ---- validation -------------------------------------------------------------------------------------------
def validate_skeleton(bones):
    """bones: [{"name", "parent" (name or None), "head": (x, y, z) armature space}] in the armature's rest pose.
    Returns a list of problems (empty = valid)."""
    problems = []
    names = [b["name"] for b in bones]
    by_name = {b["name"]: b for b in bones}
    missing = [n for n in REQUIRED if n not in by_name]
    if missing:
        unknown = [n for n in names if n not in PARENT and not n.startswith(OPTIONAL_PREFIXES)]
        mappable = [n for n in unknown if map_name(n)]
        hint = " - use Map Bone Names (Mixamo/Rigify names detected)" if mappable else ""
        problems.append(f"missing standard bones: {', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''}{hint}")
        return problems
    if len(set(names)) != len(names):
        problems.append("duplicate bone names")
    for name in REQUIRED:
        want = PARENT[name]
        got = by_name[name]["parent"]
        if got != want:
            problems.append(f"bone {name}: parent must be {want or '(none)'}, is {got or '(none)'}")
    for b in bones:
        if b["name"] not in PARENT and not b["name"].startswith(OPTIONAL_PREFIXES):
            problems.append(f"bone {b['name']}: not part of the standard (rename it, or prefix extra bones with attach_)")
    if problems:
        return problems
    head = lambda n: by_name[n]["head"]
    height = head("head")[2] + 0.12 - head("root")[2]
    if not 1.2 <= height <= 2.4:
        problems.append(f"character height {height:.2f} m is outside 1.2 .. 2.4 m (is the rig in metres? apply scale)")
    if any(abs(c) > 0.05 for c in head("root")):
        problems.append("root must be at the armature origin (ground, between the feet)")
    # Facing: the toes (ball) are in front of the ankles. Blender standard: the character faces -Y.
    fwd = (head("ball_l")[1] - head("foot_l")[1]) + (head("ball_r")[1] - head("foot_r")[1])
    if fwd > 0:
        problems.append("the character faces +Y; the standard faces -Y (rotate the armature 180 degrees about Z and apply)")
    # Left side is +X when facing -Y.
    if not head("hand_l")[0] > 0 > head("hand_r")[0] or not head("thigh_l")[0] > 0 > head("thigh_r")[0]:
        problems.append("left/right are swapped: *_l bones must be on +X (the character's left when it faces -Y)")
    if head("pelvis")[2] < head("calf_l")[2]:
        problems.append("pelvis is below the knees (upside down?)")
    return problems


# ---- packing ------------------------------------------------------------------------------------------------
def order_bones(bones):
    """Parents before children; standard bones in standard order, extra bones after their parents."""
    by_name = {b["name"]: b for b in bones}
    out, seen = [], set()

    def visit(name):
        if name in seen:
            return
        parent = by_name[name]["parent"]
        if parent:
            visit(parent)
        seen.add(name)
        out.append(name)

    for name in REQUIRED:
        visit(name)
    for b in bones:
        visit(b["name"])
    return out


def skeleton_record(bones, rest_matrices):
    """bones: as validate_skeleton (validated); rest_matrices: name -> 4x4 armature-space rest matrix.
    Returns the runtime skeleton record (local rest transforms in the runtime frame)."""
    order = order_bones(bones)
    index = {n: i for i, n in enumerate(order)}
    parent = {b["name"]: b["parent"] for b in bones}
    joints = []
    for name in order:
        model = to_runtime(rest_matrices[name])
        p = parent[name]
        local = model if p is None else matmul(inverse_rigid(to_runtime(rest_matrices[p])), model)
        t, q, s = decompose(local)
        joints.append({"name": name, "parent": index[p] if p else -1, "t": _r(t), "r": _r(q, 7), "s": _r(s, 5)})
    return {"version": FORMAT_VERSION, "skeleton": SKELETON_NAME, "frame": "runtime: -Z forward, +Y up, metres",
            "joints": joints}


def clip_record(name, fps, frames, order, parents, in_place=True, loop=True):
    """frames: list (per frame) of {bone: 4x4 armature-space pose matrix}. Returns the clip record: per frame,
    per joint local (t, r, s) in the runtime frame. With in_place, the root's horizontal motion and yaw are
    removed (physics moves the character) and the average horizontal root speed is recorded for gait sync."""
    if fps <= 0 or not frames:
        raise ValueError(f"clip {name}: no frames")
    if len(frames) > 2400:
        raise ValueError(f"clip {name}: {len(frames)} frames (at most 2400)")
    # Locomotion drift: the root's horizontal travel, or the pelvis's when the root is static (Mixamo-style
    # clips move the hips). Only the straight start->end trend is removed, so the gait's sway is kept.
    def horizontal(f, bone):
        p = point_to_runtime([f[bone][i][3] for i in range(3)])
        return p[0], p[2]
    source = "root"
    r0, r1 = horizontal(frames[0], "root"), horizontal(frames[-1], "root")
    if math.dist(r0, r1) < 0.05:
        source = "pelvis"
    a, b = horizontal(frames[0], source), horizontal(frames[-1], source)
    count = len(frames)
    duration = (count - 1) / fps if count > 1 else 1.0 / fps
    speed = math.dist(a, b) / duration if count > 1 else 0.0
    samples = []
    for k, f in enumerate(frames):
        model = {name: to_runtime(f[name]) for name in order}
        if in_place:
            u = k / (count - 1) if count > 1 else 0.0
            dx, dz = (b[0] - a[0]) * u, (b[1] - a[1]) * u
            rt, rq, rs = decompose(model["root"])
            # root: keep its height, drop its yaw and horizontal travel; everything else follows the root
            fixed = compose([rt[0] - dx if source == "pelvis" else 0.0, rt[1], rt[2] - dz if source == "pelvis" else 0.0],
                            [0.0, 0.0, 0.0, 1.0], rs)
            if source == "root":
                fixed = compose([0.0, rt[1], 0.0], [0.0, 0.0, 0.0, 1.0], rs)
            delta = matmul(fixed, inverse_rigid(model["root"]))
            model = {name: matmul(delta, m) for name, m in model.items()}
        row = []
        for n in order:
            p = parents[n]
            local = model[n] if p is None else matmul(inverse_rigid(model[p]), model[n])
            t, q, s = decompose(local)
            row.append(_r(t, 5) + _r(q, 6) + _r(s, 4))
        samples.append(row)
    return {"version": FORMAT_VERSION, "name": name, "skeleton": SKELETON_NAME, "fps": fps, "loop": bool(loop),
            "root_speed_mps": round(speed, 4), "motion_source": source, "joints": list(order), "samples": samples}


def forward_kinematics(skeleton, local_rows):
    """Model-space positions (runtime frame) from local (t, r, s) rows; for golden tests."""
    out = []
    mats = []
    for j, row in zip(skeleton["joints"], local_rows):
        m = compose(row[0:3], row[3:7], row[7:10])
        if j["parent"] >= 0:
            m = matmul(mats[j["parent"]], m)
        mats.append(m)
        out.append([m[0][3], m[1][3], m[2][3]])
    return out


def character_document(skeleton, clips, states):
    """character.json: the skeleton plus the clip files bound to gameplay states."""
    missing = [s for s in REQUIRED_STATES if s not in states]
    if missing:
        raise ValueError(f"character needs clips for {', '.join(missing)} (name actions idle/walk/run or bind them)")
    return {"version": FORMAT_VERSION, "skeleton": skeleton, "clips": [{"state": s, "file": f"clips/{states[s]}.json"}
                                                                       for s in STATES if s in states]}


def dumps(doc):
    return json.dumps(doc, separators=(",", ":"))


# ---- skinned mesh (SKM1, ADR-018) ---------------------------------------------------------------------------
def pack_skm1(joint_names, vertices, indices, submeshes):
    """SKM1 payload. joint_names: skeleton joint order used by the joint indices. vertices: dicts with
    p (3), n (3), t (4: xyz + handedness), uv (2), joints (<=4 ints), weights (<=4, normalised here) - all in
    the runtime character frame. indices: triangle list. submeshes: [{"first", "count", "rgba", "metallic",
    "roughness"}]."""
    import struct
    if not 3 <= len(vertices) <= 262144 or not 3 <= len(indices) <= 1572864 or len(indices) % 3:
        raise ValueError(f"skinned mesh: {len(vertices)} vertices / {len(indices)} indices out of range")
    if not 1 <= len(submeshes) <= 16:
        raise ValueError("skinned mesh: 1..16 materials")
    if not 1 <= len(joint_names) <= 256:
        raise ValueError("skinned mesh: 1..256 joints")
    out = bytearray(b"SKM1")
    out += struct.pack("<7I", 1, len(vertices), len(indices), len(submeshes), len(joint_names), 0, 0)
    for name in joint_names:
        raw = name.encode("utf-8")
        if not 0 < len(raw) < 32:
            raise ValueError(f"skinned mesh: joint name {name!r} must be 1..31 bytes")
        out += raw + b"\0" * (32 - len(raw))
    for s in submeshes:
        out += struct.pack("<2I6f", s["first"], s["count"], *s["rgba"], s["metallic"], s["roughness"])
    for v in vertices:
        pairs = sorted(zip(v["weights"], v["joints"]), reverse=True)[:4]
        total = sum(w for w, _ in pairs)
        if total <= 0:
            raise ValueError("skinned mesh: a vertex has no bone weights (weight-paint every vertex)")
        pairs = [(w / total, j) for w, j in pairs] + [(0.0, 0)] * (4 - len(pairs))
        out += struct.pack("<12f", *v["p"], *v["n"], *v["t"], *v["uv"])
        out += struct.pack("<4H", *[j for _, j in pairs])
        out += struct.pack("<4f", *[w for w, _ in pairs])
    out += struct.pack(f"<{len(indices)}I", *indices)
    return bytes(out)


def skin_reference(vertices, skeleton, rest_rows, pose_rows):
    """Python reference of the runtime CPU skinning: positions for (pose) given local rows of rest and pose."""
    def models(rows):
        mats = []
        for j, row in zip(skeleton["joints"], rows):
            m = compose(row[0:3], row[3:7], row[7:10])
            mats.append(m if j["parent"] < 0 else matmul(mats[j["parent"]], m))
        return mats
    rest, pose = models(rest_rows), models(pose_rows)
    skin = [matmul(pose[j], inverse_rigid(rest[j])) for j in range(len(rest))]
    out = []
    for v in vertices:
        pairs = sorted(zip(v["weights"], v["joints"]), reverse=True)[:4]
        total = sum(w for w, _ in pairs)
        p = [0.0, 0.0, 0.0]
        for w, j in pairs:
            m = skin[j]
            for i in range(3):
                p[i] += (w / total) * (m[i][0] * v["p"][0] + m[i][1] * v["p"][1] + m[i][2] * v["p"][2] + m[i][3])
        out.append(p)
    return out


# ---- retargeting (V1.2): share one animation library between differently proportioned characters ---------
def _rot3(m):
    return [[m[i][j] for j in range(3)] for i in range(3)]


def _mul3(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _t3(a):
    return [[a[j][i] for j in range(3)] for i in range(3)]


def _orthonormal(m):
    """Rotation part with scale removed (columns normalised)."""
    cols = [[m[i][j] for i in range(3)] for j in range(3)]
    cols = [[c / (math.sqrt(sum(x * x for x in col)) or 1.0) for c in col] for col in cols]
    return [[cols[j][i] for j in range(3)] for i in range(3)]


def _align(a, b):
    """Smallest rotation (3x3) taking unit vector a onto unit vector b (Rodrigues)."""
    na, nb = math.sqrt(sum(x * x for x in a)) or 1.0, math.sqrt(sum(x * x for x in b)) or 1.0
    a = [x / na for x in a]
    b = [x / nb for x in b]
    v = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
    c = sum(x * y for x, y in zip(a, b))
    if c < -0.999999:  # opposite: 180 degrees about any axis perpendicular to a
        axis = [0.0, -a[2], a[1]] if abs(a[0]) < 0.9 else [-a[2], 0.0, a[0]]
        n = math.sqrt(sum(x * x for x in axis))
        u = [x / n for x in axis]
        return [[2 * u[i] * u[j] - (1.0 if i == j else 0.0) for j in range(3)] for i in range(3)]
    k = 1.0 / (1.0 + c)
    vx = [[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]]
    vx2 = _mul3(vx, vx)
    return [[(1.0 if i == j else 0.0) + vx[i][j] + vx2[i][j] * k for j in range(3)] for i in range(3)]


def _bone_direction(rest, name, children):
    """Rest direction of a bone: head to its (first) child's head, else its own Y axis (Blender bone axis)."""
    for c in children.get(name, []):
        if c in rest:
            d = [rest[c][i][3] - rest[name][i][3] for i in range(3)]
            if sum(x * x for x in d) > 1e-12:
                return d
    return [rest[name][i][1] for i in range(3)]


def retarget_frames(order, parents, src_rest, src_frames, tgt_rest, align_rest=True):
    """Armature-space pose matrices of a target rig from a source rig's animation (both standard skeletons).
    order: joints, parents first; parents: name -> parent name; *_rest: name -> 4x4 rest matrix; src_frames:
    [{name: 4x4 pose}]. Rotations transfer relative to each rig's rest pose (delta = Rsrc_pose Rsrc_rest^-1,
    target = delta Rtgt_rest), so different bone rolls do not matter; the target keeps its own bone lengths;
    the pelvis travel and bob are scaled by the ratio of pelvis heights. align_rest: rigs whose rest poses
    differ (an A-pose target for a T-pose animation, or the reverse) are matched bone by bone: each target
    bone is first turned onto the source rest direction (smallest rotation), so limbs point where the source's
    point instead of keeping the rest-pose difference (V1.2)."""
    children = {}
    for n in order:
        if parents.get(n) is not None:
            children.setdefault(parents[n], []).append(n)
    align = {}
    for n in order:
        if align_rest and n in src_rest and n in tgt_rest and n not in ("root", "pelvis"):
            align[n] = _align(_bone_direction(tgt_rest, n, children), _bone_direction(src_rest, n, children))
        else:
            align[n] = [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
    # Leg length = pelvis height above the ankles in the rest pose (V1.3). V1.2 used the pelvis height above the
    # root, which is 0 for motion capture (a BVH rest pose has the hips at the origin and the real height in the
    # position channels), so the travel scale exploded. For two standard rigs both give the same result.
    def ankle_z(r):
        zs = [r[n][2][3] for n in ("foot_l", "foot_r") if n in r]
        return min(zs) if zs else r["root"][2][3]
    src_ankle, tgt_ankle = ankle_z(src_rest), ankle_z(tgt_rest)
    scale = (tgt_rest["pelvis"][2][3] - tgt_ankle) / max(1e-6, src_rest["pelvis"][2][3] - src_ankle)
    # Where the source's ground is in its pose space: a rig whose rest pose stands on its root (every standard
    # rig) has it in the rest pose; a floating rest pose (BVH: hips at the origin) only shows it in the motion -
    # the ankle level while standing (low percentile of the lower ankle over the clip).
    src_level = src_ankle
    standing = "root" in src_rest and src_rest["pelvis"][2][3] - src_rest["root"][2][3] > 0.3
    if not standing:
        lows = sorted(min(f[n][2][3] for n in ("foot_l", "foot_r") if n in f) for f in src_frames
                      if "foot_l" in f or "foot_r" in f)
        if lows:
            src_level = lows[len(lows) // 20]
    out = []
    for f in src_frames:
        pose, deltas = {}, {}
        for name in order:
            if name in f and name in src_rest:
                delta = _mul3(_orthonormal(f[name]), _t3(_orthonormal(src_rest[name])))
            else:  # a bone only the target has (fingers, twist): follow its parent rigidly
                delta = deltas.get(parents[name]) or [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
            deltas[name] = delta
            rot = _mul3(delta, _mul3(align[name], _orthonormal(tgt_rest[name])))
            p = parents[name]
            if p is None or name == "pelvis":
                sp = [f[name][i][3] - src_rest[name][i][3] for i in range(3)] if name in f else [0.0, 0.0, 0.0]
                pos = [tgt_rest[name][i][3] + sp[i] * scale for i in range(3)]
                if name == "pelvis" and name in f:   # height above the ankles, scaled
                    pos[2] = tgt_ankle + (f[name][2][3] - src_level) * scale
                if p is None:
                    pos = [f[name][i][3] * scale for i in range(3)] if name == "root" else pos
            else:
                # child head relative to the parent, in the parent's rest frame, carried by the parent's pose
                pr, cr = tgt_rest[p], tgt_rest[name]
                off = [cr[i][3] - pr[i][3] for i in range(3)]
                local = [sum(_orthonormal(pr)[k][i] * off[k] for k in range(3)) for i in range(3)]  # R^T off
                ppose = pose[p]
                prot = _orthonormal(ppose)
                pos = [ppose[i][3] + sum(prot[i][k] * local[k] for k in range(3)) for i in range(3)]
            pose[name] = [rot[0] + [pos[0]], rot[1] + [pos[1]], rot[2] + [pos[2]], [0.0, 0.0, 0.0, 1.0]]
        out.append(pose)
    return out
