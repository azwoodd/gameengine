"""Knee hinges, footstep events and root motion for library clips. Frames throughout are lists of
{bone: 4x4 armature-space matrix} in Blender's frame (metres, Z up, facing -Y), as process.py has them.

Knee hinge. A knee bends about one axis. Some rigs (ACCAD Male1/Male2, Rocketbox) carry their thigh bones rolled
about their own length, so the standardised thigh points the right way but its sideways axis is not the knee's
hinge: on a skinned leg the thigh would twist and the kneecap point sideways. hinge_local() measures the hinge from
the motion itself (frames bent over 20 degrees) in the source thigh's own frame; consensus() settles one hinge per
performer from all their takes, so every take of theirs is turned alike and a glitchy take cannot steer it;
standardise() then turns the thigh's rest mapping about its length so the standard's hinge lands on it.

Footsteps. planted() finds where each foot is down: its ankle or its ball low and still. The clean-up's own test
watches the ankle only, which in a run rolls forward over the planted ball and is never still, so fast runs had no
contacts at all. events() turns the spans into strike and lift events, frame and time.

Root motion. A sequence's pose keeps its travel, as the runtime plays it; its root track (ground point under the
pelvis and facing, smoothed over the gait's sway) is stored beside it. A consumer that moves the character by the
track plays the pose relative to it (relative_to), so the root is applied exactly once.
"""
import math

import numpy as np

BEND_DEG = 20.0
MIN_BENT = 12
STEADY = 0.9          # a take's per-frame hinges must agree this well (mean of unit vectors) to count
AGREE_DEG = 25.0      # takes whose hinges lie within this of each other agree


def _pos(m):
    return np.array([m[0][3], m[1][3], m[2][3]], dtype=float)


def _rot(m):
    return np.array([row[:3] for row in m[:3]], dtype=float)


def hinge_local(frames, side):
    """The knee's hinge axis in the source thigh bone's own frame (unit 3-vector), or None when the take bends that
    knee over BEND_DEG in fewer than MIN_BENT frames, or its bent frames disagree (a glitch or a twisting fall). The
    axis points to the body's left for a knee bending forward (shin going back), whichever side."""
    thigh, calf, foot = f"thigh_{side}", f"calf_{side}", f"foot_{side}"
    acc, n = np.zeros(3), 0
    for f in frames:
        if thigh not in f or calf not in f or foot not in f:
            return None
        hip, knee, ankle = _pos(f[thigh]), _pos(f[calf]), _pos(f[foot])
        u, v = knee - hip, ankle - knee
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu < 1e-6 or nv < 1e-6:
            continue
        c = float(np.dot(u, v) / (nu * nv))
        if c > math.cos(math.radians(BEND_DEG)):
            continue
        h = np.cross(u, v)
        h /= np.linalg.norm(h)
        acc += _rot(f[thigh]).T @ h
        n += 1
    if n < MIN_BENT or np.linalg.norm(acc) < STEADY * n:
        return None
    return acc / np.linalg.norm(acc)


def consensus(hinges):
    """One hinge from a performer's per-take hinges (unit vectors): the mean of the largest group that agree within
    AGREE_DEG, if that group is more than half of them; else None (no turn: the take keeps its rest as before).
    Returns (axis, agreeing, total) or None."""
    hs = [np.asarray(h, dtype=float) for h in hinges if h is not None]
    if not hs:
        return None
    c = math.cos(math.radians(AGREE_DEG))
    groups = [[h for h in hs if float(np.dot(g, h)) > c] for g in hs]
    best = max(groups, key=len)
    if 2 * len(best) <= len(hs):
        return None
    m = np.mean(best, axis=0)
    return m / np.linalg.norm(m), len(best), len(hs)


def performer(source_id, rel):
    """Takes by one performer share a skeleton and its roll. ACCAD 'Male1_A9_LieDown', Rocketbox 'm_idle_01', CMU
    '79_01' and 100STYLE 'Neutral_FW' name theirs first (100STYLE has one performer; the style stands in)."""
    stem = rel.replace("\\", "/").rsplit("/", 1)[-1]
    return f"{source_id}:{stem.split('_', 1)[0].lower()}"


def twist_about(axis, frm, to):
    """Rotation about `axis` (unit) taking the part of `frm` across the axis onto the part of `to` across it."""
    a = axis / np.linalg.norm(axis)
    p = frm - np.dot(frm, a) * a
    q = to - np.dot(to, a) * a
    if np.linalg.norm(p) < 1e-9 or np.linalg.norm(q) < 1e-9:
        return np.eye(3), 0.0
    p, q = p / np.linalg.norm(p), q / np.linalg.norm(q)
    ang = math.atan2(float(np.dot(np.cross(p, q), a)), float(np.dot(p, q)))
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K), math.degrees(ang)


def planted(frames, fps, M):
    """{foot: [(start, end)]}: where the ankle (the clean-up's test) or the ball of the foot is low and still."""
    ankle = M.contacts(frames, fps)
    ball = M.contacts(frames, fps, legs=tuple((t, c, b, b) for t, c, _, b in M.LEGS))
    out = {}
    for _, _, foot, b in M.LEGS:
        flags = [False] * len(frames)
        for a, z in ankle.get(foot, []) + ball.get(b, []):
            for k in range(a, z + 1):
                flags[k] = True
        spans, k = [], 0
        while k < len(flags):
            if flags[k]:
                j = k
                while j + 1 < len(flags) and flags[j + 1]:
                    j += 1
                spans.append((k, j))
                k = j + 1
            else:
                k += 1
        out[foot] = spans
    return out


def events(contacts, fps, frames):
    """Strike and lift events from {foot: [(start, end)]} planted spans. A span starting at frame 0 was already down,
    and one ending on the last frame is still down: neither is an event."""
    out = []
    for foot, spans in sorted(contacts.items()):
        for a, b in spans:
            if a > 0:
                out.append({"frame": int(a), "time_s": round(a / fps, 4), "event": "strike", "foot": foot})
            if b < frames - 1:
                out.append({"frame": int(b) + 1, "time_s": round((b + 1) / fps, 4), "event": "lift", "foot": foot})
    return sorted(out, key=lambda e: (e["frame"], e["foot"], e["event"]))


def _smooth(x, sigma):
    """Gaussian smoothing along axis 0. The ends are padded by odd reflection (2 x0 - x[k]), so steady travel or a
    steady turn comes through exactly to the last frame; holding the end value would pull the ends inward."""
    if sigma <= 0 or len(x) < 3:
        return x.copy()
    r = min(int(math.ceil(3 * sigma)), len(x) - 1)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.concatenate([2 * x[:1] - x[r:0:-1], x, 2 * x[-1:] - x[-2:-r - 2:-1]])
    return np.stack([np.convolve(pad[:, i], k, mode="valid") for i in range(x.shape[1])], axis=1)


def facing(f):
    """Yaw (radians, about +Z) of a frame's facing, 0 when it faces -Y: from the hip and shoulder lines."""
    left = np.zeros(2)
    for a, b in (("thigh_r", "thigh_l"), ("upperarm_r", "upperarm_l")):
        if a in f and b in f:
            v = (_pos(f[b]) - _pos(f[a]))[:2]
            n = np.linalg.norm(v)
            if n > 1e-6:
                left += v / n
    fwd = np.array([-left[1], left[0]])  # left x up: left +X, up +Z -> forward -Y
    return math.atan2(fwd[0], -fwd[1]) if np.linalg.norm(fwd) > 1e-9 else 0.0


def root_track(frames, fps, sigma_s=0.15):
    """Per frame [x, y, yaw]: the ground point under the pelvis and the facing, smoothed over the gait's sway
    (Gaussian, sigma_s seconds). Blender frame."""
    p = np.array([_pos(f["pelvis"])[:2] for f in frames])
    yaw = np.unwrap(np.array([facing(f) for f in frames]))
    s = max(0.0, sigma_s * fps)
    p = _smooth(p, s)
    yaw = _smooth(yaw[:, None], s)[:, 0]
    return np.column_stack([p, yaw])


def relative_to(frames, track):
    """The frames as seen from their root track: each frame moved and turned so its root sits at the origin facing
    -Y. The root bone is set to the origin; everything else keeps its place relative to the pelvis."""
    out = []
    for f, (x, y, yaw) in zip(frames, track):
        c, s = math.cos(-yaw), math.sin(-yaw)
        inv = np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]]) @ \
            np.array([[1, 0, 0, -x], [0, 1, 0, -y], [0, 0, 1, 0], [0, 0, 0, 1.0]])
        g = {n: (inv @ np.array(m)).tolist() for n, m in f.items() if n != "root"}
        g["root"] = np.eye(4).tolist()
        out.append(g)
    return out


def to_runtime(track):
    """A Blender-frame track ([x, y, yaw] about +Z) in the runtime frame (Y up, facing -Z): [x, z, yaw] about +Y.
    The runtime point of Blender (x, y, z) is (-x, z, y) (humanoid.point_to_runtime), a proper rotation taking +Z to
    +Y, so the yaw keeps its sign."""
    return [[round(float(-x), 5), round(float(y), 5), round(float(yaw), 6)] for x, y, yaw in track]


def mean_speed(track, fps):
    """Straight-line ground speed from the first to the last frame, as clip_record has it, m/s."""
    if len(track) < 2:
        return 0.0
    return float(np.hypot(track[-1][0] - track[0][0], track[-1][1] - track[0][1]) * fps / (len(track) - 1))
