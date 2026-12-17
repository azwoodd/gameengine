# SPDX-License-Identifier: GPL-3.0-or-later
"""Motion capture clean-up (V1.3, brief §16: retarget to the standard humanoid, correct foot sliding, generate
useful clips). Pure Python (no bpy): tests/test_motion_cleanup.py.

Captured motion (FreeMoCap, MediaPipe, a BVH from any mocap system) is noisy: joints jitter, feet slide while
they should be planted, the ground is not at zero and takes do not loop. Every step works on the armature-space
pose matrices Publish Character samples (Blender frame: +Z up, metres), after retargeting to the standard
skeleton and before the clip is packed, so the user's Blender actions are never modified:

  smooth     Gaussian smoothing of every joint's LOCAL rotation (hemisphere-continuous quaternions) and of the
             root/pelvis translation; bone lengths are kept (forward kinematics rebuilds the pose)
  contacts   foot plants: the ankle or ball within `height_tol` of its lowest height in the clip and moving
             slower than `speed_tol` (world space; None = height only, for treadmill/in-place captures)
  foot lock  during a plant the ankle is pinned at the plant's average position (two-bone IK on thigh + calf,
             knee kept on its side, foot orientation kept), blended in and out over `blend` frames; with
             `lock_height` off only its horizontal position is pinned and the captured height is kept (a rising
             heel then needs no hip drop on a nearly straight leg)
  ground     the planted ball height is moved onto the rest pose's ball height (the floor is z = 0)
  loop       the clip is trimmed to the pair of frames, one near each end, whose poses match best

Nothing here estimates poses from video: that is FreeMoCap's / MediaPipe's job (docs/v1.2/MOTION_RESEARCH.md).
"""
import math

from .humanoid import _align, compose, decompose, inverse_rigid, matmul

LEGS = (("thigh_l", "calf_l", "foot_l", "ball_l"), ("thigh_r", "calf_r", "foot_r", "ball_r"))
DEFAULTS = {"smooth": 5, "foot_lock": True, "ground": True, "loop": False, "height_tol": 0.04, "speed_tol": 0.25,
            "blend": 3, "min_contact": 3, "lock_height": True}


# ---- small vector helpers ------------------------------------------------------------------------------------
def _pos(m):
    return [m[0][3], m[1][3], m[2][3]]


def _sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def _add(a, b):
    return [a[i] + b[i] for i in range(3)]


def _mul(a, s):
    return [a[i] * s for i in range(3)]


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _len(a):
    return math.sqrt(_dot(a, a))


def _norm(a):
    n = _len(a)
    return [a[i] / n for i in range(3)] if n > 1e-12 else [0.0, 0.0, 0.0]


def _rot(m):
    return [[m[i][j] for j in range(3)] for i in range(3)]


def _mul3(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _with(rot, pos):
    return [rot[0] + [pos[0]], rot[1] + [pos[1]], rot[2] + [pos[2]], [0.0, 0.0, 0.0, 1.0]]


# ---- hierarchy -------------------------------------------------------------------------------------------------
def locals_of(frame, order, parents):
    out = {}
    for n in order:
        p = parents.get(n)
        out[n] = frame[n] if p is None or p not in frame else matmul(inverse_rigid(frame[p]), frame[n])
    return out


def fk(locals_, order, parents, overrides=None):
    overrides = overrides or {}
    out = {}
    for n in order:
        if n in overrides:
            out[n] = overrides[n]
            continue
        p = parents.get(n)
        out[n] = locals_[n] if p is None or p not in out else matmul(out[p], locals_[n])
    return out


# ---- smoothing -------------------------------------------------------------------------------------------------
def smooth(frames, order, parents, window=5, loop=False):
    """Gaussian-smoothed local rotations (and root/pelvis translations). window: frames (odd; <= 1 = off)."""
    if window <= 1 or len(frames) < 3:
        return frames
    half = window // 2
    sigma = max(window / 4.0, 0.5)
    weights = [math.exp(-0.5 * (k / sigma) ** 2) for k in range(-half, half + 1)]
    locs = [locals_of(f, order, parents) for f in frames]
    n = len(frames)
    parts = {}
    for b in order:
        qs, ts, ss = [], [], []
        prev = None
        for L in locs:
            t, q, s = decompose(L[b])
            if prev is not None and sum(q[i] * prev[i] for i in range(4)) < 0:
                q = [-c for c in q]           # hemisphere continuity
            prev = q
            qs.append(q)
            ts.append(t)
            ss.append(s)
        parts[b] = (qs, ts, ss)
    out_locs = [dict() for _ in range(n)]
    for b in order:
        qs, ts, ss = parts[b]
        smooth_t = parents.get(b) is None or b == "pelvis"
        for k in range(n):
            acc_q = [0.0, 0.0, 0.0, 0.0]
            acc_t = [0.0, 0.0, 0.0]
            wsum = 0.0
            for o, w in zip(range(-half, half + 1), weights):
                j = k + o
                if loop:
                    j %= n
                elif j < 0 or j >= n:
                    continue
                q = qs[j]
                if sum(q[i] * qs[k][i] for i in range(4)) < 0:
                    q = [-c for c in q]
                acc_q = [acc_q[i] + w * q[i] for i in range(4)]
                acc_t = [acc_t[i] + w * ts[j][i] for i in range(3)]
                wsum += w
            qn = math.sqrt(sum(c * c for c in acc_q)) or 1.0
            q = [c / qn for c in acc_q]
            t = [c / wsum for c in acc_t] if smooth_t else ts[k]
            out_locs[k][b] = compose(t, q, ss[k])
    return [fk(L, order, parents) for L in out_locs]


# ---- contacts --------------------------------------------------------------------------------------------------
def _percentile(values, p):
    v = sorted(values)
    if not v:
        return 0.0
    return v[min(len(v) - 1, max(0, int(round(p / 100.0 * (len(v) - 1)))))]


def contacts(frames, fps, legs=LEGS, height_tol=0.04, speed_tol=0.25, min_contact=3, gap=2):
    """{foot bone: [(start, end)] inclusive frame ranges where the foot is planted}."""
    out = {}
    n = len(frames)
    for _, _, foot, ball in legs:
        if foot not in frames[0]:
            continue
        az = [f[foot][2][3] for f in frames]
        bz = [f[ball][2][3] for f in frames] if ball in frames[0] else az
        a0, b0 = _percentile(az, 5), _percentile(bz, 5)
        flags = []
        for k in range(n):
            low = az[k] - a0 < height_tol or bz[k] - b0 < height_tol
            slow = True
            if speed_tol is not None and n > 1:
                i, j = max(0, k - 1), min(n - 1, k + 1)
                pa, pb = _pos(frames[i][foot]), _pos(frames[j][foot])
                speed = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) * fps / max(1, j - i)
                slow = speed < speed_tol
            flags.append(low and slow)
        # fill short gaps, then keep runs of at least min_contact frames
        k = 0
        while k < n:
            if not flags[k]:
                j = k
                while j < n and not flags[j]:
                    j += 1
                if 0 < k and j < n and j - k <= gap:
                    for m in range(k, j):
                        flags[m] = True
                k = j
            else:
                k += 1
        segs, k = [], 0
        while k < n:
            if flags[k]:
                j = k
                while j + 1 < n and flags[j + 1]:
                    j += 1
                if j - k + 1 >= min_contact:
                    segs.append((k, j))
                k = j + 1
            else:
                k += 1
        out[foot] = segs
    return out


def slide(frames, segs, foot):
    """Largest horizontal travel of the ankle within any plant (metres)."""
    worst = 0.0
    for s, e in segs:
        p0 = _pos(frames[s][foot])
        for k in range(s, e + 1):
            p = _pos(frames[k][foot])
            worst = max(worst, math.hypot(p[0] - p0[0], p[1] - p0[1]))
    return worst


# ---- two-bone IK ------------------------------------------------------------------------------------------------
def solve_leg(frame, thigh, calf, foot, target):
    """New model matrices {thigh, calf, foot} putting the foot joint at `target`; the knee stays in the plane of
    the current hip-knee-ankle triangle, the foot keeps its orientation, bone lengths are unchanged."""
    H, K, A = _pos(frame[thigh]), _pos(frame[calf]), _pos(frame[foot])
    a, b = _len(_sub(K, H)), _len(_sub(A, K))
    d_vec = _sub(target, H)
    d = min(max(_len(d_vec), abs(a - b) + 1e-4), a + b - 1e-4)
    u = _norm(d_vec) if _len(d_vec) > 1e-9 else _norm(_sub(A, H))
    # Knee direction: where the knee already bends, measured off the current hip-ankle line; a (nearly) straight
    # leg bends forward (the standard faces -Y). Comparing against the NEW line instead, or choosing a side from
    # a vanishing cross product, flips the knee from frame to frame.
    ha = _sub(A, H)
    hk = _sub(K, H)
    w = _sub(hk, _mul(ha, _dot(hk, ha) / max(_dot(ha, ha), 1e-12)))
    if _len(w) < 0.02 * a:
        w = [0.0, -1.0, 0.0]
    v = _sub(w, _mul(u, _dot(w, u)))
    if _len(v) < 1e-6:
        fwd = [0.0, -1.0, 0.0]
        v = _sub(fwd, _mul(u, _dot(fwd, u)))
    v = _norm(v)
    cos_a = max(-1.0, min(1.0, (a * a + d * d - b * b) / (2 * a * d)))
    sin_a = math.sqrt(max(0.0, 1 - cos_a * cos_a))
    K2 = _add(H, _add(_mul(u, a * cos_a), _mul(v, a * sin_a)))
    T = _add(H, _mul(u, d))
    r1 = _align(_norm(_sub(K, H)), _norm(_sub(K2, H)))
    after = [sum(r1[i][k] * (A[k] - K[k]) for k in range(3)) for i in range(3)]
    r2 = _align(_norm(after), _norm(_sub(T, K2)))
    return {thigh: _with(_mul3(r1, _rot(frame[thigh])), H),
            calf: _with(_mul3(r2, _mul3(r1, _rot(frame[calf]))), K2),
            foot: _with(_rot(frame[foot]), T)}


def _hip_drop(frame, legs, targets, slack=0.005):
    """How far the hips must come down so every pinned ankle is within reach of its leg (0 when it already is)."""
    drop = 0.0
    for thigh, calf, foot, _ in legs:
        if foot not in targets:
            continue
        T = targets[foot]
        H, K, A = _pos(frame[thigh]), _pos(frame[calf]), _pos(frame[foot])
        reach = _len(_sub(K, H)) + _len(_sub(A, K)) - slack
        horiz2 = (T[0] - H[0]) ** 2 + (T[1] - H[1]) ** 2
        if _len(_sub(T, H)) <= reach or horiz2 >= reach * reach:
            continue
        drop = max(drop, (H[2] - T[2]) - math.sqrt(reach * reach - horiz2))
    return max(drop, 0.0)


def lock_feet(frames, order, parents, segs_by_foot, legs=LEGS, blend=3, report=None, height=True):
    """Pin each planted ankle at the plant's average position (blended in/out over `blend` frames). With `height`
    off only the horizontal position is pinned; the ankle keeps its captured height."""
    n = len(frames)
    targets = [dict() for _ in range(n)]       # frame -> {foot: (target, weight)}
    for thigh, calf, foot, _ in legs:
        for s, e in segs_by_foot.get(foot, []):
            # The plant's average position: the smallest correction either way (pinning where the plant began asks
            # the leg to reach the whole slide further at the end, beyond a straight captured leg's length).
            pts = [_pos(frames[k][foot]) for k in range(s, e + 1)]
            anchor = [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts), min(p[2] for p in pts)]
            for k in range(max(0, s - blend), min(n - 1, e + blend) + 1):
                w = 1.0 if s <= k <= e else 1.0 - (s - k if k < s else k - e) / (blend + 1.0)
                prev = targets[k].get(foot)
                if prev is None or w > prev[1]:
                    targets[k][foot] = (anchor, w)
    out = []
    worst_drop = 0.0
    for k, f in enumerate(frames):
        if not targets[k]:
            out.append(f)
            continue
        want = {}
        for thigh, calf, foot, _ in legs:
            if foot in targets[k]:
                anchor, w = targets[k][foot]
                cur = _pos(f[foot])
                want[foot] = [cur[i] + (anchor[i] - cur[i]) * w for i in range(3 if height else 2)] + ([] if height else [cur[2]])
        # A captured leg that is already straight cannot reach a pinned ankle further away: lower the hips (the
        # pelvis and everything on it) just enough, as an animator would.
        drop = _hip_drop(f, legs, want)
        if drop > 0:
            worst_drop = max(worst_drop, drop)
            root = next((n for n in order if parents.get(n) is None), None)
            f = {n: (m if n == root else [m[0][:], m[1][:], [m[2][0], m[2][1], m[2][2], m[2][3] - drop], m[3][:]])
                 for n, m in f.items()}
        L = locals_of(f, order, parents)
        over = {}
        for thigh, calf, foot, _ in legs:
            if foot in want:
                over.update(solve_leg(f, thigh, calf, foot, want[foot]))
        out.append(fk(L, order, parents, over))
    if report is not None:
        report["hip_drop_max_m"] = round(worst_drop, 4)
    return out


# ---- ground and loop ---------------------------------------------------------------------------------------------
def ground_offset(frames, segs_by_foot, rest, legs=LEGS):
    """Vertical offset that puts the planted balls (or ankles) at their rest height."""
    diffs = []
    for _, _, foot, ball in legs:
        bone = ball if ball in rest and ball in frames[0] else foot
        for s, e in segs_by_foot.get(foot, []):
            diffs += [frames[k][bone][2][3] - rest[bone][2][3] for k in range(s, e + 1)]
    return -_percentile(diffs, 50) if diffs else 0.0


def shift(frames, dz):
    if abs(dz) < 1e-9:
        return frames
    out = []
    for f in frames:
        g = {}
        for n, m in f.items():
            m2 = [row[:] for row in m]
            m2[2][3] += dz
            g[n] = m2
        out.append(g)
    return out


def loop_trim(frames, order, parents, min_fraction=0.5):
    """(start, end) exclusive end, such that frames[end] ~ frames[start]: the best-matching pair with start in the
    first quarter and end in the last quarter (and at least min_fraction of the clip kept). Returns (0, n) when
    the clip is too short. Distance: local rotation difference over all joints plus pelvis height."""
    n = len(frames)
    if n < 8:
        return 0, n, 0.0
    feats = []
    for f in frames:
        L = locals_of(f, order, parents)
        v = []
        for b in order:
            _, q, _ = decompose(L[b])
            v.append(q)
        feats.append((v, f["pelvis"][2][3] if "pelvis" in f else 0.0))

    def dist(i, j):
        (qa, ha), (qb, hb) = feats[i], feats[j]
        s = sum(1.0 - abs(sum(x[c] * y[c] for c in range(4))) for x, y in zip(qa, qb))
        return s + abs(ha - hb)
    best = (float("inf"), 0, n - 1)
    q = max(1, n // 4)
    for i in range(0, q):
        for j in range(n - q, n):
            if j - i < min_fraction * n:
                continue
            d = dist(i, j)
            if d < best[0]:
                best = (d, i, j)
    d, i, j = best
    return i, j, d


# ---- the whole clean-up ----------------------------------------------------------------------------------------
def cleanup(frames, order, parents, fps, rest=None, settings=None):
    """Apply the enabled steps. Returns (frames, report)."""
    s = dict(DEFAULTS, **(settings or {}))
    report = {"frames_in": len(frames)}
    if s["smooth"] and s["smooth"] > 1:
        frames = smooth(frames, order, parents, int(s["smooth"]) | 1, loop=False)
        report["smooth"] = int(s["smooth"]) | 1
    segs = contacts(frames, fps, height_tol=s["height_tol"], speed_tol=s["speed_tol"], min_contact=s["min_contact"])
    report["contacts"] = {foot: len(v) for foot, v in segs.items()}
    report["slide_before_m"] = {foot: round(slide(frames, v, foot), 4) for foot, v in segs.items()}
    if s["foot_lock"]:
        frames = lock_feet(frames, order, parents, segs, blend=int(s["blend"]), report=report, height=bool(s["lock_height"]))
        report["slide_after_m"] = {foot: round(slide(frames, v, foot), 4) for foot, v in segs.items()}
    if s["ground"] and rest is not None:
        dz = ground_offset(frames, segs, rest)
        frames = shift(frames, dz)
        report["ground_shift_m"] = round(dz, 4)
    if s["loop"]:
        i, j, d = loop_trim(frames, order, parents)
        frames = frames[i:j]
        report["loop"] = {"start": i, "end": j, "mismatch": round(d, 4)}
    report["frames_out"] = len(frames)
    return frames, report
