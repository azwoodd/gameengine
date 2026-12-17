"""BVH reading, forward kinematics and structural mapping onto bobbin_humanoid_v1 (NumPy, no Blender).

Units, facing and sides are measured from the data instead of assumed: the rest skeleton's height picks
metres, centimetres or inches; the feet's rest direction gives the facing, which is turned to +Z before the
BVH frame (Y up) is rotated into the Blender armature frame the retargeter expects (Z up, facing -Y);
left-side joints must then lie on +X, otherwise the file is rejected (never silently mirrored)."""
import math
import re

import numpy as np

AXIS = {"X": 0, "Y": 1, "Z": 2}
TO_BLENDER = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])  # (x, y, z)bvh -> (x, -z, y): proper rotation


class BvhError(ValueError):
    pass


class Skeleton:
    def __init__(self):
        self.names, self.parents, self.offsets, self.channels, self.end = [], [], [], [], []

    def add(self, name, parent, end=False):
        self.names.append(name)
        self.parents.append(parent)
        self.offsets.append(np.zeros(3))
        self.channels.append([])
        self.end.append(end)
        return len(self.names) - 1


def read(path, max_frames=200000):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    head, sep, motion = text.partition("MOTION")
    if not sep or "HIERARCHY" not in head:
        raise BvhError("not a BVH file")
    tokens = head.split()
    sk, stack, i, pending = Skeleton(), [], tokens.index("HIERARCHY") + 1, None
    while i < len(tokens):
        t = tokens[i]
        if t in ("ROOT", "JOINT"):
            pending = sk.add(tokens[i + 1], stack[-1] if stack else -1)
            i += 2
        elif t == "End":
            pending = sk.add(sk.names[stack[-1]] + "_end", stack[-1], end=True)
            i += 2
        elif t == "{":
            stack.append(pending)
            i += 1
        elif t == "}":
            stack.pop()
            i += 1
        elif t == "OFFSET":
            sk.offsets[stack[-1]] = np.array([float(x) for x in tokens[i + 1:i + 4]])
            i += 4
        elif t == "CHANNELS":
            n = int(tokens[i + 1])
            sk.channels[stack[-1]] = tokens[i + 2:i + 2 + n]
            i += 2 + n
        else:
            i += 1
    if stack or not sk.names:
        raise BvhError("unbalanced hierarchy")
    lines = motion.strip().splitlines()
    frames = int(re.search(r"Frames:\s*(\d+)", lines[0]).group(1))
    frame_time = float(re.search(r"Frame Time:\s*([0-9.eE+-]+)", lines[1]).group(1))
    if not (0 < frames <= max_frames) or not (0.001 < frame_time < 1):
        raise BvhError(f"implausible motion header: {frames} frames, {frame_time} s")
    width = sum(len(c) for c in sk.channels)
    data = np.array(" ".join(lines[2:2 + frames]).split(), dtype=np.float64)
    if data.size < frames * width:
        frames = data.size // width
    data = data[:frames * width].reshape(frames, width)
    if not np.isfinite(data).all():
        raise BvhError("non-finite motion values")
    return sk, data, frame_time


def _axis_rot(axis, deg):
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    m = np.zeros(a.shape + (3, 3))
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    k = axis
    m[..., k, k] = 1
    m[..., i, i] = c
    m[..., j, j] = c
    m[..., i, j] = -s
    m[..., j, i] = s
    return m


def forward(sk, data):
    """World rotations (F, J, 3, 3) and positions (F, J, 3) in BVH space, and rest positions (J, 3)."""
    F, J = data.shape[0], len(sk.names)
    rot = np.zeros((F, J, 3, 3))
    pos = np.zeros((F, J, 3))
    rest = np.zeros((J, 3))
    col = 0
    for j in range(J):
        chans = sk.channels[j]
        local_r = np.broadcast_to(np.eye(3), (F, 3, 3)).copy()
        local_t = np.broadcast_to(sk.offsets[j], (F, 3)).copy()
        has_pos = False
        for k, ch in enumerate(chans):
            v = data[:, col + k]
            if ch.endswith("rotation"):
                local_r = local_r @ _axis_rot(AXIS[ch[0].upper()], v)
            elif ch.endswith("position"):
                if not has_pos:
                    local_t = np.zeros((F, 3))
                    has_pos = True
                local_t[:, AXIS[ch[0].upper()]] = v
        col += len(chans)
        p = sk.parents[j]
        if p < 0:
            rot[:, j], pos[:, j], rest[j] = local_r, local_t, sk.offsets[j]
        else:
            rot[:, j] = rot[:, p] @ local_r
            pos[:, j] = pos[:, p] + np.einsum("fab,fb->fa", rot[:, p], local_t)
            rest[j] = rest[p] + sk.offsets[j]
    return rot, pos, rest


CMU_BONE = r"(?=(hipjoint|femur|tibia|foot|toes|clavicle|humerus|radius|wrist|hand|fingers|thumb)$)"


def side_of(name):
    if re.match(r"^l" + CMU_BONE, name, re.I):   # CMU ASF: lfemur, lhumerus...
        return "l"
    if re.match(r"^r" + CMU_BONE, name, re.I):
        return "r"
    if re.search(r"left", name, re.I) or re.match(r"^l(?=[A-Z_.\d])", name) or re.search(r"[_.]l$", name, re.I):
        return "l"
    if re.search(r"right", name, re.I) or re.match(r"^r(?=[A-Z_.\d])", name) or re.search(r"[_.]r$", name, re.I):
        return "r"
    side = re.search(r"(?:^|[\s_.:|-])([LR])(?=[\s_.:|-])", name)   # 3ds Max Biped: "Bip01 L Thigh"
    return side.group(1).lower() if side else None


def _children(sk):
    ch = {i: [] for i in range(len(sk.names))}
    for i, p in enumerate(sk.parents):
        if p >= 0:
            ch[p].append(i)
    return ch


def _path(sk, a, b):
    out = [b]
    while out[-1] != a and out[-1] >= 0:
        out.append(sk.parents[out[-1]])
    return out[::-1] if out[-1] == a else None


def map_structure(sk):
    """{standard name: joint index} from the hierarchy (names only decide sides and which end is the hand)."""
    names = [n.split(":")[-1] for n in sk.names]
    low = [n.lower() for n in names]
    ch = _children(sk)
    real = [i for i in range(len(names)) if not sk.end[i]]
    twist = lambda i: any(w in low[i] for w in ("roll", "twist"))  # noqa: E731

    def find(pred, pool=real):
        return [i for i in pool if pred(i)]
    fingers = r"thumb|index|middle|ring|pinky|finger|end"
    hand = {s: find(lambda i: side_of(names[i]) == s and re.search(r"hand|wrist", low[i]) and not re.search(fingers, low[i]))
            for s in "lr"}
    foot = {s: find(lambda i: side_of(names[i]) == s and re.search(r"foot|ankle", low[i]) and not re.search(r"toe|ball|end", low[i]))
            for s in "lr"}
    head = find(lambda i: re.search(r"^head$|head(?!.*(top|end|nub))", low[i]) is not None)
    if not all(hand.values()) or not all(foot.values()) or not head:
        raise BvhError("could not find both hands, both feet and the head by name")
    hand = {s: min(v, key=lambda i: len(_path(sk, 0, i) or [])) for s, v in hand.items()}
    foot = {s: min(v, key=lambda i: len(_path(sk, 0, i) or [])) for s, v in foot.items()}
    head = min(head, key=lambda i: len(_path(sk, 0, i) or []))
    # pelvis: deepest common ancestor of both feet; spine top: deepest common ancestor of both hands and the head
    def common(*js):
        paths = [_path(sk, 0, j) for j in js]
        out = None
        for nodes in zip(*paths):
            if len(set(nodes)) != 1:
                break
            out = nodes[0]
        return out
    pelvis = common(foot["l"], foot["r"])
    chest = common(hand["l"], hand["r"], head)
    if pelvis is None or chest is None:
        raise BvhError("hierarchy has no common pelvis/chest")
    m = {"pelvis": pelvis}
    spine = [i for i in _path(sk, pelvis, chest)[1:] if not twist(i)]
    if not spine:
        raise BvhError("no spine joints between pelvis and chest")
    m["spine_01"] = spine[0]
    if len(spine) >= 3:
        m["spine_02"] = spine[len(spine) // 2]
    if len(spine) >= 2:
        m["spine_03"] = spine[-1]
    neck = [i for i in _path(sk, chest, head)[1:-1] if not twist(i)]
    if neck:
        m["neck_01"] = neck[0]
    m["head"] = head
    for s in "lr":
        arm = [i for i in _path(sk, chest, hand[s])[1:] if not twist(i)]
        if len(arm) < 3:
            raise BvhError(f"{s} arm has fewer than three joints")
        m[f"hand_{s}"], m[f"lowerarm_{s}"], m[f"upperarm_{s}"] = arm[-1], arm[-2], arm[-3]
        if len(arm) >= 4:
            m[f"clavicle_{s}"] = arm[-4]
        leg = [i for i in _path(sk, pelvis, foot[s])[1:] if not twist(i)]
        if len(leg) < 3:
            raise BvhError(f"{s} leg has fewer than three joints")
        m[f"foot_{s}"], m[f"calf_{s}"], m[f"thigh_{s}"] = leg[-1], leg[-2], leg[-3]
        toes = [c for c in ch[foot[s]] if not sk.end[c]]
        if toes:
            m[f"ball_{s}"] = toes[0]
    return m


def _chain_length(sk, a, b):
    path = _path(sk, a, b)
    return None if not path else float(sum(np.linalg.norm(sk.offsets[j]) for j in path[1:]))


UNIT_RANGES = ((0.8, 2.0, 1.0), (80.0, 200.0, 0.01), (31.5, 79.0, 0.0254), (8.0, 20.0, 0.1), (800.0, 2000.0, 0.001))


def _tip(sk, mapping, side):
    f = mapping[f"foot_{side}"]
    tip = mapping.get(f"ball_{side}")
    if tip is None:
        ch = _children(sk)[f]
        tip = ch[0] if ch else None
    if tip is None:
        raise BvhError("feet have no toe or end site to tell the facing")
    return f, tip


def frame_transform(sk, rest, mapping, known_units=None, pos=None):
    """Scale to metres and the source -> Blender rotation (BVH is Y up; the take's opening facing becomes -Y).
    Nothing here trusts the rest pose: some rigs (ACCAD Male1/Male2) store a posed, lying-down skeleton in their
    offsets and stand it up with every frame's rotations. So units come from bone-chain lengths (thigh to ankle plus
    pelvis to head, about 0.84 of standing height), the facing from the animated hip and shoulder lines over the
    opening frames, and handedness from a rotation-invariant triple product (left x trunk . toes) voted over the take."""
    pos = rest[None] if pos is None else pos
    legs = [_chain_length(sk, mapping[f"thigh_{s}"], mapping[f"foot_{s}"]) for s in "lr"]
    trunk = _chain_length(sk, mapping["pelvis"], mapping["head"])
    if None in legs or trunk is None:
        raise BvhError("cannot measure the legs and trunk")
    chain = sum(legs) / 2 + trunk
    units = known_units
    if units is None:
        units = next((scale for lo, hi, scale in UNIT_RANGES if lo <= chain <= hi), None)
    if units is None or not 0.8 <= chain * units <= 2.0:
        raise BvhError(f"legs plus trunk measure {chain:.2f} units; no plausible unit")
    tl, tr, al, ar = (mapping[k] for k in ("thigh_l", "thigh_r", "upperarm_l", "upperarm_r"))

    def unit(v):
        n = np.linalg.norm(v, axis=-1, keepdims=True)
        return np.where(n > 1e-9, v / np.maximum(n, 1e-9), 0.0)
    left = unit(pos[:, tl] - pos[:, tr]) + unit(pos[:, al] - pos[:, ar])          # (F, 3)
    # handedness: rotation-invariant, so it holds lying, crawling or upside down
    (fl, tipl), (fr, tipr) = _tip(sk, mapping, "l"), _tip(sk, mapping, "r")
    toes = unit(pos[:, tipl] - pos[:, fl]) + unit(pos[:, tipr] - pos[:, fr])
    trunk_dir = pos[:, mapping["head"]] - pos[:, mapping["pelvis"]]
    chir = np.einsum("fa,fa->f", left, np.cross(trunk_dir, toes))
    votes = chir[np.abs(chir) > 1e-6]
    if votes.size == 0 or np.mean(votes > 0) <= 0.5:
        raise BvhError("left joints are not on the character's left (mirrored rig?)")
    # upside down (a Y-down capture): the head well below the pelvis nearly all the time. Lying takes keep the
    # head about level with the pelvis, so they pass.
    below = trunk_dir[:, 1] < -0.25 * trunk
    if np.mean(below) > 0.8:
        raise BvhError("the head is below the pelvis in most frames (upside down, or not Y up?)")
    # facing: left x up (BVH: left +X, up +Y -> forward +Z), horizontal, over the opening half second
    fwd_all = np.cross(left, np.array([0.0, 1.0, 0.0]))
    fwd_all[:, 1] = 0
    fwd = fwd_all[:15].sum(axis=0)
    if np.linalg.norm(fwd) < 0.3 * min(15, len(fwd_all)):
        fwd = fwd_all.sum(axis=0)          # opening frames lying flat: use the whole take
    if np.linalg.norm(fwd) < 1e-6:
        raise BvhError("cannot tell the facing")
    yaw = math.atan2(fwd[0], fwd[2])      # rotate about Y so fwd -> +Z
    c, s = math.cos(-yaw), math.sin(-yaw)
    Ry = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return units, TO_BLENDER @ Ry


def blender_frames(sk, data, mapping, every=1):
    """(rest, frames) as {standard name: 4x4 list} in the Blender armature frame, metres; plus a static root."""
    rot, pos, rest = forward(sk, data[::every])
    return convert(sk, rest, rot, pos, mapping)


def convert(sk, rest, rot, pos, mapping, known_units=None):
    """Joint world rotations/positions (Y-up source frame) to the retargeter's input; see blender_frames."""
    # Centre the rest skeleton on its hips and start the take's travel at the origin: BVH root offsets and
    # positions are wherever the actor stood in the capture volume.
    pelvis = mapping["pelvis"]
    rest = rest - np.array([rest[pelvis, 0], 0.0, rest[pelvis, 2]])
    pos = pos - np.array([pos[0, pelvis, 0], 0.0, pos[0, pelvis, 2]])
    units, A = frame_transform(sk, rest, mapping, known_units, pos)

    def mat(R, t):
        return [list(R[0]) + [t[0]], list(R[1]) + [t[1]], list(R[2]) + [t[2]], [0.0, 0.0, 0.0, 1.0]]
    ident = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]
    rest_m = {"root": ident}
    for name, j in mapping.items():
        rest_m[name] = mat(A.tolist(), (A @ rest[j] * units).tolist())
    R = np.einsum("ab,fjbc->fjac", A, rot)
    P = np.einsum("ab,fjb->fja", A, pos) * units
    frames = []
    for f in range(R.shape[0]):
        fr = {"root": ident}
        for name, j in mapping.items():
            fr[name] = mat(R[f, j].tolist(), P[f, j].tolist())
        frames.append(fr)
    _fill_trunk(rest_m, frames)
    return rest_m, frames, units


TRUNK = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head")


def _fill_trunk(rest, frames):
    """Supply standard trunk joints the source lacks (a two-joint spine has no spine_02), evenly spaced between the
    joints around them and carried rigidly by the one below. The retargeter otherwise moves a bone the source lacks
    with its parent's raw rotation and no rest alignment, which twists it when the source's rest pose is not
    upright."""
    have = [n for n in TRUNK if n in rest]
    for k, name in enumerate(TRUNK):
        if name in rest:
            continue
        below = next((n for n in reversed(TRUNK[:k]) if n in rest), None)
        above = next((n for n in TRUNK[k + 1:] if n in have), None)
        if below is None or above is None:
            continue
        gap = [n for n in TRUNK[TRUNK.index(below) + 1:TRUNK.index(above)]]
        w = (gap.index(name) + 1) / (len(gap) + 1)
        for m in [rest] + frames:
            lo, hi = m[below], m[above]
            t = [lo[i][3] + w * (hi[i][3] - lo[i][3]) for i in range(3)]
            m[name] = [lo[0][:3] + [t[0]], lo[1][:3] + [t[1]], lo[2][:3] + [t[2]], [0.0, 0.0, 0.0, 1.0]]
