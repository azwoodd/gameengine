"""BVH -> bobbin_humanoid_v1 clips with machine QA (data only; nothing here changes the game).

For each source BVH: structural joint mapping, unit/facing/side checks, decimation to 30 fps, the project's
own rest-relative retargeting (blender_addon/services/humanoid.py) onto the standard A-pose rig, the
project's own clean-up (motion_cleanup.py: smoothing, foot contacts, foot locking, grounding), then:
  * database sequences (<= 20 s, cut at left heel strikes, travel kept) for a future motion-matching search;
  * for steady locomotion, a two-stride loop (in place, root speed recorded) for a blend-tree state.
Every output gets QA numbers and a status: machine_pass or flagged (with reasons), or rejected. Nothing is
'approved' until a person has looked at it (review: pending_visual)."""
import hashlib
import importlib.util
import json
import math
import re
import sys
import time
import types
from pathlib import Path

import numpy as np

import asfamc
import npzmotion
import bvh
import rootmotion as RM
import ledger as ledger_mod

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PROCESSING_VERSION = "ayse-motion-process-5"
# The foot lock pins a planted foot's horizontal position only and keeps its captured height. Pinning the height too
# (the add-on's default) pulled a rising heel down to the plant's lowest point, and a nearly straight captured leg
# could only reach it by dropping the hips: 395 clips were flagged for that alone in version 3.
CLEANUP = {"smooth": 3, "loop": False, "lock_height": False}
TARGET_FPS = 30.0
SEQUENCE_FRAMES = 600
LOCOMOTION = re.compile(r"walk|run|jog|_fw|_bw|_fr|_br|_sw|_sr", re.I)


def _services():
    for name in ("wb_addon", "wb_addon.services"):
        sys.modules.setdefault(name, types.ModuleType(name))
    mods = {}
    for name in ("humanoid", "motion_cleanup"):
        spec = importlib.util.spec_from_file_location(f"wb_addon.services.{name}", REPO / f"blender_addon/services/{name}.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        mods[name] = mod
    return mods["humanoid"], mods["motion_cleanup"]


H, M = _services()
ORDER = [n for n, _, _ in H.STANDARD]
PARENTS = dict(H.PARENT)
TARGET_REST = {n: [[1.0, 0, 0, h[0]], [0, 1.0, 0, h[1]], [0, 0, 1.0, h[2]], [0, 0, 0, 1.0]] for n, _, h in H.STANDARD}


def library_skeleton():
    bones = [{"name": n, "parent": p, "head": list(h)} for n, p, h in H.STANDARD]
    return H.skeleton_record(bones, TARGET_REST)


ACTIONS = ("chop", "saw", "hammer", "nail", "dig", "rake", "sweep", "ladder", "swim", "stroke", "drink", "eat", "pick",
           "carry", "lift", "push", "pull", "drag", "crawl", "fish", "bow", "wash", "wipe", "mop", "throw", "toss",
           "catch", "reach", "climb", "sit", "lie", "lay", "get up", "fall", "stumble", "box", "suitcase", "kneel",
           "squat", "open")


NOT_THE_WORD = {"box": ("boxing", "boxer", "boxers")}   # an ending that changes the meaning
ALSO_SPELT = {"sidestep": ("side step",), "pick": ("pickup",), "kick": ("sidekick",),   # compounds and camelCase
              "start": ("startstop",), "stop": ("startstop",)}


def _tokens(text):
    """Lower-case words of a name or description, camelCase split (WalkTurnLeft45 -> walk turn left)."""
    return re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower())


def _inflects(token, word):
    if token == word:
        return True
    if not token.startswith(word) or token in NOT_THE_WORD.get(word, ()):
        return False
    rest = token[len(word):]
    if len(rest) > 1 and rest[0] == word[-1]:   # doubled consonant: swimming, chopping, getting
        rest = rest[1:]
    return rest in ("s", "es", "ing", "ed", "er", "ers")


def has_word(text, word):
    """Whether `word` (one or more words) appears as whole words in `text`, allowing -s, -ing, -ed endings."""
    toks = _tokens(text)
    for form in (word,) + ALSO_SPELT.get(word, ()):
        parts = form.split()
        if any(all(_inflects(toks[i + k], parts[k]) for k in range(len(parts))) for i in range(len(toks) - len(parts) + 1)):
            return True
    return False


def tags_for(source_id, rel, desc=""):
    name = Path(rel).stem
    tags, category = [], "action"
    if source_id == "rocketbox-motions":
        # in-place studio animations named <f|m>_<what>_<variant>: crouch, drink, sit, idle variants, gestures
        for word in ("idle", "breathe", "neutral", "look_around", "stretch", "yawn", "scratch", "cough", "dust",
                     "crouch", "drink", "knock", "listen", "talk", "shrug", "thoughtful", "wave", "work", "sit", "chair",
                     "table", "door", "in", "out", "gestic"):
            if word in name.split("_") or (("_" in word) and word in name):
                tags.append({"gestic": "gesture", "in": "enter", "out": "exit"}.get(word, word))
        tags.append({"f": "female_set", "m": "male_set"}.get(name.split("_")[0], "unknown_set"))
        category = "idle" if name.split("_")[1:2] == ["idle"] else "action"
    elif source_id == "100style":
        parts = Path(rel).parts
        style = parts[-2] if len(parts) >= 2 else "unknown"
        code = name.split("_")[-1].upper()
        kinds = {"FW": ["walk", "forward"], "BW": ["walk", "backward"], "FR": ["run", "forward"], "BR": ["run", "backward"],
                 "SW": ["walk", "sidestep"], "SR": ["run", "sidestep"], "ID": ["idle"], "TR1": ["transition"],
                 "TR2": ["transition"], "TR3": ["transition"]}
        tags = ["style:" + style.lower()] + kinds.get(code, [code.lower()])
        category = "idle" if code == "ID" else "locomotion"
        if style.lower() != "neutral":
            tags.append("condition_candidate")
    else:
        for word in ("walk", "run", "jog", "stand", "idle", "turn", "left", "right", "jump", "hop", "kick", "punch",
                     "crouch", "gesture", "stop", "start", "backward", "sidestep", "stairs", "step over", "uneven",
                     "slope", "balance") + ACTIONS:
            if has_word(rel + " " + desc, word):
                tags.append(word.replace(" ", "_"))
        if any(has_word(rel + " " + desc, w) for w in ACTIONS):
            category = "action"       # "walk up to object, squat, pick up" is an action, not a gait
        elif any(t in tags for t in ("walk", "run", "jog")):
            category = "locomotion"
        elif any(t in tags for t in ("stand", "idle")):
            category = "idle"
    return category, tags


def _bones_for_validation(rest, mapping):
    """Heads relative to the pelvis horizontally (the add-on's side check compares absolute X)."""
    cx, cy = rest["pelvis"][0][3], rest["pelvis"][1][3]
    bones = []
    for n in mapping:
        p = PARENTS.get(n)
        while p is not None and p not in mapping:
            p = PARENTS.get(p)
        bones.append({"name": n, "parent": p, "head": [rest[n][0][3] - cx, rest[n][1][3] - cy, rest[n][2][3]]})
    return bones


def _quat_rows(frames):
    out = []
    for f in frames:
        L = M.locals_of(f, ORDER, PARENTS)
        out.append(np.array([H.decompose(L[b])[1] for b in ORDER]))
    return np.array(out)  # (F, J, 4)


def quality(frames, fps, report, category, tags=()):
    """QA numbers and flags for cleaned standard frames."""
    flags, q = [], {}
    if category == "locomotion":
        # A wrong timebase (a 60 Hz take read as 120 Hz, or the reverse) shows as an impossible cadence.
        strikes = _left_strikes(frames, fps)
        if len(strikes) >= 4 and strikes[-1] > strikes[0]:
            a, b = strikes[0], strikes[-1]
            hz = (len(strikes) - 1) / ((b - a) / fps)
            pa, pb = np.array(frames[a]["pelvis"])[:2, 3], np.array(frames[b]["pelvis"])[:2, 3]
            speed = float(np.linalg.norm(pb - pa)) / ((b - a) / fps)
            q["stride_hz"] = round(hz, 3)
            running = any(t in tags for t in ("run", "jog"))
            lo, hi = (1.0, 1.9) if running else (0.55, 1.35)
            # Only a segment that really walks or runs has a cadence to judge: starts, stops and turns on the spot
            # inside a take named for a gait shuffle slowly, and a wrong timebase scales speed and cadence together.
            if speed < (1.2 if running else 0.5):
                q["stride_check"] = f"skipped: {speed:.2f} m/s is slower than a {'run' if running else 'walk'}"
            elif not lo <= hz <= hi:
                flags.append(f"stride rate {hz:.2f} Hz is unusual (wrong timebase?)")
    arr = np.array([[f[b] for b in ORDER] for f in frames], dtype=float)
    if not np.isfinite(arr).all():
        return {"status": "rejected", "flags": ["non-finite values"]}
    pz = arr[:, ORDER.index("pelvis"), 2, 3]
    q["pelvis_height_m"] = [round(float(pz.min()), 3), round(float(np.median(pz)), 3), round(float(pz.max()), 3)]
    if category == "locomotion" and not 0.7 < np.median(pz) < 1.15:
        flags.append(f"pelvis height {np.median(pz):.2f} m")
    feet = arr[:, [ORDER.index("ball_l"), ORDER.index("ball_r")], 2, 3]
    q["lowest_toe_m"] = round(float(feet.min()), 3)
    if feet.min() < -0.03:
        flags.append(f"toe {feet.min():.3f} m below the ground")
    quats = _quat_rows(frames)
    if len(quats) > 1:
        dots = np.abs(np.sum(quats[1:] * quats[:-1], axis=2)).clip(0, 1)
        speed = np.degrees(2 * np.arccos(dots)) * fps  # deg/s per joint
        q["angular_speed_p99_deg_s"] = round(float(np.percentile(speed, 99)), 1)
        q["angular_speed_max_deg_s"] = round(float(speed.max()), 1)
        worst = ORDER[int(np.unravel_index(speed.argmax(), speed.shape)[1])]
        q["fastest_joint"] = worst
        limit = 1500 if category in ("locomotion", "idle") else 2500
        if speed.max() > limit:
            flags.append(f"pop: {worst} turns {speed.max():.0f} deg/s")
    bad, bent = 0, 0
    for f in frames:
        fwd = np.array(f["pelvis"])[:3, :3] @ np.array([0.0, -1.0, 0.0])
        for s in "lr":
            hip, knee, ankle = (np.array(f[b])[:3, 3] for b in (f"thigh_{s}", f"calf_{s}", f"foot_{s}"))
            line = ankle - hip
            t = np.dot(knee - hip, line) / max(1e-9, np.dot(line, line))
            off = knee - (hip + t * line)
            if np.linalg.norm(off) < 0.02:
                continue
            bent += 1
            if np.dot(off / np.linalg.norm(off), fwd) < -0.3:
                bad += 1
    q["inverted_knee_fraction"] = round(bad / max(1, bent), 4)
    if bad > 0.02 * max(1, bent):
        flags.append(f"knees bend backwards in {100 * bad / max(1, bent):.1f}% of bent frames")
    # Knee roll: a knee is a hinge, so the shin bends in the thigh's own forward plane (the standard thigh's -Y/+Y).
    # A rest pose whose legs are turned about their length (ACCAD Male1 and Male2: the knees face along the hip
    # line) carries that turn onto the standard thigh. Every joint stays where it was, so the limb-direction check
    # cannot see it, but a skinned leg would twist. Folded so a knee bent backwards reads as no roll (that is the
    # check above); each leg on its own, as turned-in legs mirror each other.
    roll = {}
    for s in "lr":
        found = []
        for f in frames:
            R = np.array(f[f"thigh_{s}"])[:3, :3]
            hip, knee, ankle = (np.array(f[b])[:3, 3] for b in (f"thigh_{s}", f"calf_{s}", f"foot_{s}"))
            u, v = knee - hip, ankle - knee
            if np.dot(u, v) > np.cos(np.radians(30)) * np.linalg.norm(u) * np.linalg.norm(v):
                continue                                     # bent under 30 degrees: no plane to read
            d = R.T @ v
            found.append(np.degrees(np.arctan2(d[0] * (1 if d[1] >= 0 else -1), abs(d[1]))))
        if len(found) >= 10:
            roll[s] = round(float(np.median(found)), 1)
    q["knee_roll_deg"] = roll
    worst = max(roll.values(), key=abs, default=0.0)
    if abs(worst) > 20:
        flags.append(f"knee bends {abs(worst):.0f} deg off the thigh's forward plane (thigh bone rolled)")
    # Slide after clean-up is pinned to ~0 by the foot lock, so it only proves the lock ran; how much the lock had
    # to pull (the source's own slide) and how far the hips dropped to reach are what show a doubtful clean-up.
    before, after = report.get("slide_before_m", {}), report.get("slide_after_m", {})
    q["foot_slide_before_m"] = before
    q["foot_slide_after_m"] = after
    q["hip_drop_max_m"] = report.get("hip_drop_max_m", 0.0)
    q["contacts"] = report.get("contacts", {})
    if after and max(after.values()) > 0.03:
        flags.append(f"planted foot slides {max(after.values()):.3f} m")
    if before and max(before.values()) > 0.10:
        flags.append(f"foot lock pulled a planted foot {max(before.values()):.3f} m")
    if q["hip_drop_max_m"] > 0.03:
        flags.append(f"hips dropped {q['hip_drop_max_m']:.3f} m to keep the feet planted")
    return {"status": "flagged" if flags else "machine_pass", "flags": flags, "metrics": q, "review": "pending_visual"}


LIMBS = [("upperarm_l", "lowerarm_l"), ("lowerarm_l", "hand_l"), ("upperarm_r", "lowerarm_r"), ("lowerarm_r", "hand_r"),
         ("thigh_l", "calf_l"), ("calf_l", "foot_l"), ("thigh_r", "calf_r"), ("calf_r", "foot_r"),
         ("spine_01", "neck_01"), ("neck_01", "head"),
         ("thigh_r", "thigh_l"), ("upperarm_r", "upperarm_l")]  # hip and shoulder lines: catch twist, not only aim


# The bone each joint aims at in the standard skeleton; joints without one (head, hands, balls) keep their parent's.
AIM = {"pelvis": "spine_01", "spine_01": "spine_02", "spine_02": "spine_03", "spine_03": "neck_01", "neck_01": "head",
       "clavicle_l": "upperarm_l", "upperarm_l": "lowerarm_l", "lowerarm_l": "hand_l",
       "clavicle_r": "upperarm_r", "upperarm_r": "lowerarm_r", "lowerarm_r": "hand_r",
       "thigh_l": "calf_l", "calf_l": "foot_l", "foot_l": "ball_l", "thigh_r": "calf_r", "calf_r": "foot_r", "foot_r": "ball_r"}


def _swing(a, b):
    """Smallest rotation taking direction a onto direction b."""
    return np.array(H._align(list(a), list(b)))


def _frame2(primary, secondary):
    e1 = primary / np.linalg.norm(primary)
    e2 = secondary - np.dot(secondary, e1) * e1
    e2 = e2 / np.linalg.norm(e2)
    return np.stack([e1, e2, np.cross(e1, e2)], axis=1)


# The standard's knee hinge at rest, Blender frame: a knee bending forward swings the shin back (+Y), about +X.
STD_HINGE = np.array([1.0, 0.0, 0.0])
TWIST_MIN_DEG = 5.0   # a measured roll smaller than this is noise, and the thigh is left as it was


def standardise(rest, frames, hinges=None, twists=None):
    """Re-express a source on the standard rest pose, so the retargeter needs no rest alignment at all.
    C[n] is the rotation from a standard bone's rest to the source bone's rest: the pelvis from its hip line (and
    world up), the chest from its aim and shoulder line, every other bone as a swing from its parent's (end bones:
    the parent's).
    New rest = the standard rotations at the source's own proportions; new pose rotations = pose . rest^-1 . C.
    Without this, rigs whose rest poses lie down (ACCAD Male1/Male2) lose their twist, and end bones (which have no
    child to aim at) are aligned by their rest matrices' raw axes - 90 degrees out for BVH.
    hinges: {"thigh_l": axis, "thigh_r": axis}, the knee hinge in the source thigh's own frame (rootmotion.hinge_local).
    The thigh's mapping is then turned about its length so the standard's hinge lands on it; the calf and foot inherit
    the turn. twists, if given, receives the degrees turned per thigh."""
    P = {n: np.array(m)[:3, 3] for n, m in rest.items()}
    T = {n: np.array(m)[:3, 3] for n, m in TARGET_REST.items()}
    C = {"root": np.eye(3)}
    for n in ORDER:
        if n == "root":
            continue
        parent = PARENTS[n]
        aim = AIM.get(n)
        if n == "pelvis" and all(k in P for k in ("thigh_l", "thigh_r")):
            # like the add-on, the pelvis keeps its rest relation to the world (its spine aim differs between rigs:
            # the standard's leans 5.7 degrees); only the hip line's heading and roll are matched
            up = np.array([0.0, 0.0, 1.0])
            C[n] = _frame2(P["thigh_l"] - P["thigh_r"], up) @ _frame2(T["thigh_l"] - T["thigh_r"], up).T
        elif n == "spine_03" and all(k in P for k in (n, aim, "upperarm_l", "upperarm_r")):
            C[n] = _frame2(P[aim] - P[n], P["upperarm_l"] - P["upperarm_r"]) @ \
                _frame2(T[aim] - T[n], T["upperarm_l"] - T["upperarm_r"]).T
        elif aim and n in P and aim in P:
            base = C[parent]
            C[n] = _swing(base @ (T[aim] - T[n]), P[aim] - P[n]) @ base
            if hinges and hinges.get(n) is not None:
                want = np.array(rest[n])[:3, :3] @ hinges[n]      # the source's hinge, rest pose, armature frame
                W, deg = RM.twist_about(P[aim] - P[n], C[n] @ STD_HINGE, want)
                if abs(deg) >= TWIST_MIN_DEG:
                    C[n] = W @ C[n]
                if twists is not None:
                    twists[n] = round(deg, 1)
        else:
            C[n] = C[parent]
    new_rest, new_pos = {}, {}
    for n in ORDER:
        parent = PARENTS[n]
        if n not in P:
            continue
        if parent is None or n == "pelvis" or parent not in new_pos:
            new_pos[n] = P[n]
        else:
            new_pos[n] = new_pos[parent] + C[parent].T @ (P[n] - P[parent])
        R = np.array(TARGET_REST[n])[:3, :3]
        new_rest[n] = [list(R[0]) + [new_pos[n][0]], list(R[1]) + [new_pos[n][1]], list(R[2]) + [new_pos[n][2]],
                       [0.0, 0.0, 0.0, 1.0]]
    fix = {n: np.array(rest[n])[:3, :3].T @ C[n] @ np.array(TARGET_REST[n])[:3, :3] for n in new_rest}
    out = []
    for f in frames:
        g = {}
        for n, m in f.items():
            if n not in fix:
                g[n] = m
                continue
            M = np.array(m)
            M[:3, :3] = M[:3, :3] @ fix[n]
            g[n] = M.tolist()
        out.append(g)
    return new_rest, out


def face_forward(frames):
    """Turn a clip about the vertical (not its static root) so its average facing is Blender -Y; returns degrees."""
    left = np.zeros(3)
    for f in frames:
        for a, b in (("thigh_r", "thigh_l"), ("upperarm_r", "upperarm_l")):
            v = np.array(f[b])[:3, 3] - np.array(f[a])[:3, 3]
            v[2] = 0
            n = np.linalg.norm(v)
            if n > 1e-6:
                left += v / n
    fwd = np.cross(left, [0.0, 0.0, 1.0])  # left x up: left +X, up +Z -> forward -Y
    if np.linalg.norm(fwd) < 1e-6:
        return frames, 0.0
    turn = -math.pi / 2 - math.atan2(fwd[1], fwd[0])
    c, s = math.cos(turn), math.sin(turn)
    Rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
    centre = np.array([frames[0]["pelvis"][0][3], frames[0]["pelvis"][1][3], 0.0])
    out = []
    for f in frames:
        g = {}
        for name, m in f.items():
            if name == "root":
                g[name] = m
                continue
            M = np.array(m)
            M[:3, :3] = Rz @ M[:3, :3]
            M[:3, 3] = Rz @ (M[:3, 3] - centre) + centre
            g[name] = M.tolist()
        out.append(g)
    return out, math.degrees(turn)


def direction_error(src_frames, std_frames):
    """Mean and max angle (degrees) between source and retargeted limb directions over all frames."""
    errs = []
    for fs, ft in zip(src_frames, std_frames):
        for a, b in LIMBS:
            if a not in fs or b not in fs:
                continue
            u = np.array(fs[b])[:3, 3] - np.array(fs[a])[:3, 3]
            v = np.array(ft[b])[:3, 3] - np.array(ft[a])[:3, 3]
            c = np.dot(u, v) / max(1e-9, np.linalg.norm(u) * np.linalg.norm(v))
            errs.append(math.degrees(math.acos(max(-1.0, min(1.0, c)))))
    return (round(float(np.mean(errs)), 2), round(float(np.max(errs)), 2)) if errs else (0.0, 0.0)


def round_trip_error(clip, frames):
    """Largest joint position difference (m) between the clip's own forward kinematics and the frames it encodes."""
    skel = library_skeleton()
    worst = 0.0
    for row, f in zip(clip["samples"], frames):
        got = H.forward_kinematics(skel, [row[k] for k in range(len(ORDER))])
        for k, name in enumerate(ORDER):
            want = H.point_to_runtime([f[name][i][3] for i in range(3)])
            worst = max(worst, max(abs(got[k][i] - want[i]) for i in range(3)))
    return worst


def _left_strikes(frames, fps):
    return [s for s, _ in M.contacts(frames, fps).get("foot_l", [])]


def _segments(frames, fps):
    n = len(frames)
    if n <= SEQUENCE_FRAMES:
        return [(0, n)]
    strikes = _left_strikes(frames, fps)
    cuts, start = [], 0
    while n - start > SEQUENCE_FRAMES:
        target = start + SEQUENCE_FRAMES
        near = [s for s in strikes if start + SEQUENCE_FRAMES // 2 < s <= target]
        end = max(near) if near else target
        cuts.append((start, end + 1))
        start = end
    cuts.append((start, n))
    return [c for c in cuts if c[1] - c[0] >= 15]


def _best_loop(frames, fps):
    """(mismatch, first, last frame) of the best loop, or None: two strides between left heel strikes, skipping the
    first and last strides (starts and stops). A take too short for that (runs: a capture space holds two or three
    running strides) gives one stride, the first and last skipped when there are three; with only two strikes, the
    stride between them. Such takes are found by the ball of the foot too (rootmotion.planted), as a running ankle is
    never still. The mismatch of the loop's ends is judged by the caller either way."""
    strikes = _left_strikes(frames, fps)
    if len(strikes) < 3:
        by_ball = [a for a, _ in RM.planted(frames, fps, M).get("foot_l", [])]
        strikes = by_ball if len(by_ball) > len(strikes) else strikes
    if len(strikes) >= 5:
        span, starts, bounds = 2, range(1, len(strikes) - 3), (0.6, 4.0)
    elif len(strikes) >= 2:
        span, starts, bounds = 1, range(1 if len(strikes) == 4 else 0, len(strikes) - 1 - (len(strikes) == 4)), (0.3, 2.0)
    else:
        return None
    quats = _quat_rows(frames)
    pz = np.array([f["pelvis"][2][3] for f in frames])
    best = None
    for i in starts:
        a, b = strikes[i], strikes[i + span]
        if not bounds[0] * fps <= b - a <= bounds[1] * fps:
            continue
        d = float(np.sum(1 - np.abs(np.sum(quats[a] * quats[b], axis=1))) + abs(pz[a] - pz[b]))
        if best is None or d < best[0]:
            best = (d, a, b)
    return best


def _write(lib, led, path, doc):
    data = H.dumps(doc).encode()
    with led.reserve(len(data), f"write {path.name}"):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".partial")
        tmp.write_bytes(data)
        tmp.replace(path)
    return hashlib.sha256(data).hexdigest(), len(data)


def _read(path, rel):
    """(skeleton, rest, frames, fps, decimation, source fps, mapping, units, timebase) of a BVH, AMC or Blender dump."""
    timebase = "file"
    if path.suffix.lower() == ".amc":
        asf = path.with_name(Path(rel).stem.split("_")[0] + ".asf")
        if not asf.exists():
            raise bvh.BvhError(f"no skeleton {asf.name} beside {path.name}")
        sk, rot, pos, rest_pos, src_fps, units_hint = asfamc.load(asf, path)
        timebase = f"assumed {src_fps:g} Hz (AMC files carry none; CMU's stated rate, unverified per trial)"
        every = max(1, round(src_fps / TARGET_FPS))
        mapping_idx = bvh.map_structure(sk)
        rest, frames, units = bvh.convert(sk, rest_pos, rot[::every], pos[::every], mapping_idx, units_hint)
    elif path.suffix.lower() == ".npz":          # an FBX read by Blender (convert.py, blender_dump.py)
        sk, rot, pos, rest_pos, src_fps, units_hint = npzmotion.load(path)
        timebase = "file (FBX, read by Blender)"
        every = max(1, round(src_fps / TARGET_FPS))
        mapping_idx = bvh.map_structure(sk)
        rest, frames, units = bvh.convert(sk, rest_pos, rot[::every], pos[::every], mapping_idx, units_hint)
    else:
        sk, data, frame_time = bvh.read(path)
        src_fps = 1.0 / frame_time
        every = max(1, round(src_fps / TARGET_FPS))
        mapping_idx = bvh.map_structure(sk)
        rest, frames, units = bvh.blender_frames(sk, data, mapping_idx, every)
    return sk, rest, frames, src_fps / every, every, src_fps, mapping_idx, units, timebase


def performer_hinges(source_id, files, log=print):
    """{performer: {"thigh_l": (axis, agreeing, takes), ...}} from every take of the performers in `files`
    ([(path, rel)]): a first pass that reads the motion only."""
    book = {}
    for path, rel in files:
        try:
            frames = _read(path, rel)[2]
        except (bvh.BvhError, ValueError, KeyError, IndexError):
            continue                               # the main pass reports it
        known = book.setdefault(RM.performer(source_id, rel), {"l": [], "r": []})
        for s in "lr":
            known[s].append(RM.hinge_local(frames, s))
    out = {}
    for who, known in sorted(book.items()):
        out[who] = {f"thigh_{s}": c for s in "lr" if (c := RM.consensus(known[s])) is not None}
        log(f"  knee hinge {who}: " + ", ".join(f"{k} from {c[1]} of {c[2]} takes" for k, c in out[who].items())
            + (f" (of {len(known['l'])} takes)" if not out[who] else ""))
    return out


def process_file(lib, led, src, rec_key, rec, path, rel, out_dir, clips, hinges=None):
    """hinges: the performer's from performer_hinges(), or None (the rest kept as it is)."""
    t0 = time.monotonic()
    source_id = src["id"]
    desc = src.get("trials", {}).get(Path(rel).stem, "")
    category, tags = tags_for(source_id, rel, desc)
    base_id = re.sub(r"[^a-z0-9]+", "_", f"{Path(rel).with_suffix('').as_posix()}".lower()).strip("_")
    base_id = f"{source_id}.{base_id}"
    sk, rest, frames, fps, every, src_fps, mapping_idx, units, timebase = _read(path, rel)
    hinges = hinges or {}
    twists = {}
    rest, frames = standardise(rest, frames, {k: c[0] for k, c in hinges.items()}, twists)
    # The add-on's check: every core bone below its standard ancestor, sides and "pelvis above knees". Sides and
    # uprightness were already decided over the whole take (bvh.frame_transform votes; a single frame misleads:
    # hands cross the midline when boxing or carrying, a crouch-to-lie never stands), so it reads the standardised
    # rest, where those always hold, and acts as the structural check.
    problems = H.validate_animation_source(_bones_for_validation(rest, mapping_idx))
    if problems:
        raise bvh.BvhError("; ".join(problems))
    std = H.retarget_frames(ORDER, PARENTS, rest, frames, TARGET_REST, align_rest=True)
    dir_mean, dir_max = direction_error(frames, std)
    lineage = {"source_asset_id": rec["asset_id"], "archive": rec_key, "member": rel, "source_sha256": rec["sha256"],
               "licence_ref": rec["licence_id"], "attribution": rec.get("attribution"),
               "commercial_runtime_ok": rec["commercial_runtime_ok"], "open_sdk_ok": rec["open_sdk_ok"],
               "mapping": {k: sk.names[v] for k, v in mapping_idx.items()}, "units_to_m": units,
               "source_fps": round(src_fps, 3), "timebase": timebase, "description": desc or None,
               "decimation": every, "processing_version": PROCESSING_VERSION,
               "retarget_direction_error_deg": [dir_mean, dir_max],
               "knee_hinge_twist_deg": {k: v for k, v in twists.items()},
               "knee_hinge_from": {k: f"{RM.performer(source_id, rel)}: {c[1]} of {c[2]} takes agree"
                                   for k, c in hinges.items()} or None}
    retarget_flag = f"retarget limb error mean {dir_mean} deg, max {dir_max} deg" if dir_mean > 5 or dir_max > 25 else None
    made = []
    for k, (a, b) in enumerate(_segments(std, fps)):
        seg, rep = M.cleanup(std[a:b], ORDER, PARENTS, fps, rest=TARGET_REST, settings=CLEANUP)
        qa = quality(seg, fps, rep, category, tags)
        cid = f"{base_id}.seq{k:02d}"
        if qa["status"] == "rejected":
            made.append((cid, qa))
            continue
        # Root motion: the pose keeps its travel as before (the runtime plays it through the pelvis); the travel is
        # also given as a root track (ground path under the pelvis and facing, smoothed over the gait's sway), for a
        # consumer that moves the character by it and plays the pose relative to it (rootmotion.relative_to).
        track = RM.root_track(seg, fps)
        ev = RM.events(RM.planted(seg, fps, M), fps, len(seg))
        clip = H.clip_record(cid, fps, seg, ORDER, PARENTS, in_place=False, loop=False)
        clip.update(root_track=RM.to_runtime(track), root_track_frame="runtime: [x, z, yaw about +Y], metres, radians",
                    events=ev)
        rt = round_trip_error(clip, seg)
        qa["metrics"]["round_trip_error_m"] = round(rt, 6)
        for flag in ([retarget_flag] if retarget_flag else []) + ([f"round trip off by {rt:.4f} m"] if rt > 0.001 else []):
            qa["flags"].append(flag)
            qa["status"] = "flagged"
        out = out_dir / "sequences" / f"{cid}.json"
        digest, size = _write(lib, led, out, clip)
        clips[cid] = dict(lineage, id=cid, kind="sequence", file=str(out.relative_to(lib.root)), output_sha256=digest,
                          bytes=size, skeleton_version=H.SKELETON_NAME, fps=fps, frames=len(seg),
                          duration_s=round((len(seg) - 1) / fps, 3), category=category, tags=tags,
                          motion_mode="root_travel_kept", root_track=True, mean_speed_mps=clip["root_speed_mps"], loop=False,
                          contact_tracks=["foot_l", "foot_r"], events=ev, cleanup=rep, qa_status=qa["status"], qa=qa,
                          range=[a * every, (b - 1) * every])
        made.append((cid, qa))
    if category == "locomotion" and LOCOMOTION.search(rel + " " + desc):
        cleaned, rep = M.cleanup(std, ORDER, PARENTS, fps, rest=TARGET_REST, settings=CLEANUP)
        best = _best_loop(cleaned, fps)
        if best is not None:
            d, a, b = best
            loop_frames, turned = face_forward(cleaned[a:b + 1])
            qa = quality(loop_frames, fps, rep, category, tags)
            qa.setdefault("metrics", {})["loop_mismatch"] = round(d, 4)
            qa["metrics"]["turned_to_face_forward_deg"] = round(turned, 1)
            qa["metrics"]["loop_strides"] = 2 if len(_left_strikes(cleaned, fps)) >= 5 else 1
            if d > 0.15:
                qa["flags"].append(f"loop ends differ ({d:.3f})")
                qa["status"] = "flagged" if qa["status"] != "rejected" else "rejected"
            cid = f"{base_id}.loop"
            if qa["status"] != "rejected":
                clip = H.clip_record(cid, fps, loop_frames, ORDER, PARENTS, in_place=True, loop=True)
                ev = RM.events(RM.planted(loop_frames, fps, M), fps, len(loop_frames))
                clip["events"] = ev
                out = out_dir / "loops" / f"{cid}.json"
                digest, size = _write(lib, led, out, clip)
                clips[cid] = dict(lineage, id=cid, kind="loop", file=str(out.relative_to(lib.root)), output_sha256=digest,
                                  bytes=size, skeleton_version=H.SKELETON_NAME, fps=fps, frames=len(loop_frames),
                                  duration_s=round((len(loop_frames) - 1) / fps, 3), category=category, tags=tags + ["cycle"],
                                  motion_mode="in_place", mean_speed_mps=clip["root_speed_mps"], loop=True,
                                  contact_tracks=["foot_l", "foot_r"], events=ev, qa_status=qa["status"], qa=qa,
                                  range=[a * every, b * every])
            made.append((cid, qa))
    return made, time.monotonic() - t0


def _merge_clips(lib, path, updates):
    """Add this run's clips to catalogue/clips.json under a lock (another source may be processing alongside)."""
    if not updates:
        return
    with ledger_mod.file_lock(lib.root / "catalogue" / "clips.lock"):
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        doc.update(updates)
        lib._write_json(path, doc)


def run(lib, source_id, limit=0):
    reg, srcs = lib.sources(source_id=source_id)
    if not srcs:
        raise SystemExit(f"unknown source {source_id}")
    src = srcs[0]
    ok, lic = lib.licence_ok(reg, src)
    if not ok:
        raise SystemExit(f"{source_id}: licence {lic['class']} - not processed")
    led = lib.ledger()
    cat = lib.catalogue()
    clips_path = lib.root / "catalogue" / "clips.json"
    clips = json.loads(clips_path.read_text(encoding="utf-8")) if clips_path.exists() else {}
    out_dir = lib.root / "processed" / "motions" / source_id
    skel = lib.root / "processed" / "motions" / "skeleton.json"
    if not skel.exists():
        _write(lib, led, skel, library_skeleton())
    done = {c["member"] for c in clips.values() if c.get("archive", "").startswith(f"raw/motion/{source_id}") or
            c.get("archive", "").startswith(f"raw\\motion\\{source_id}")}
    failures, count, summary = {}, 0, {"machine_pass": 0, "flagged": 0, "rejected": 0}
    written = set(clips)
    converted = set()
    hinges = {}

    def one(key, rec, path, rel):
        try:
            made, secs = process_file(lib, led, src, key, rec, path, rel, out_dir, clips,
                                      hinges.get(RM.performer(source_id, rel)))
            converted.add(rel)
            for cid, qa in made:
                summary[qa["status"]] = summary.get(qa["status"], 0) + 1
            lib.log(f"  {rel}: {len(made)} outputs in {secs:.1f} s "
                    + ", ".join(f"{qa['status']}" + (f" ({'; '.join(qa['flags'][:2])})" if qa.get("flags") else "")
                                for _, qa in made[:3]))
        except (bvh.BvhError, ValueError, KeyError, IndexError) as e:
            failures[rel] = str(e)
            summary["rejected"] += 1
            lib.log(f"  {rel}: REJECTED {e}")
        _merge_clips(lib, clips_path, {k: clips[k] for k in clips if k not in written})
        written.update(clips)
    every_take, todo = [], []
    for key, rec in sorted(cat.items()):
        if rec.get("source_id") != source_id or "extracted_to" not in rec:
            continue
        base = lib.root / rec["extracted_to"]
        for path in sorted(base.rglob("*")):
            if path.suffix.lower() not in (".bvh", ".amc", ".npz") or not path.is_file():
                continue
            rel = path.relative_to(base).as_posix()
            every_take.append((path, rel))
            if rel not in done and not (limit and len(todo) >= limit):
                todo.append((key, rec, path, rel))
    # Each performer's knee hinge, settled over all their takes (done ones too) before any is processed.
    who = {RM.performer(source_id, rel) for *_, rel in todo}
    hinges.update(performer_hinges(source_id, [t for t in every_take if RM.performer(source_id, t[1]) in who], lib.log))
    for key, rec, path, rel in todo:
        ledger_mod.wait_for_headroom(lib.config()["machine_limit_percent"], lib.log)
        count += 1
        one(key, rec, path, rel)
    fails_path = lib.root / "reports" / f"process-{source_id}-rejections.json"
    old = json.loads(fails_path.read_text(encoding="utf-8")) if fails_path.exists() else {}
    for rel in converted:        # a file that converts now is no longer a rejection
        old.pop(rel, None)
    old.update(failures)
    fails_path.write_text(json.dumps(old, indent=1), encoding="utf-8")
    lib.log(f"process {source_id}: {count} files; outputs {summary}")
    return summary
