# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic rigging assistance (V1.3, brief §16): estimate the standard humanoid's joint positions from a
character mesh. Pure Python (no bpy): tests/test_rig_fit.py.

Input: the mesh's vertices in its object space - metres, standing on z = 0 or above, facing -Y (the standard),
arms out in a T- or A-pose. Output: {standard bone name: head (x, y, z)} for Fit Rig to Mesh, which builds the
standard armature at those positions and binds the mesh with Blender's automatic weights.

Landmarks come from the silhouette, not from guesses about one body type:
  height and ground      vertex extent
  crotch (pelvis)        the highest level where the legs are still two separate clusters left and right
  hips, knees, ankles    the leg clusters' centres; knees halfway; ankles at 4.5 % of the height
  feet / balls           the most forward vertices near the ground on each side
  hands                  the farthest vertices left and right beyond the torso (T or A pose alike)
  shoulders              the torso's width at chest height
  elbows                 halfway along the arm, nudged backwards like a relaxed arm
  spine, neck, head      fractions of the pelvis-to-top span (the standard's own proportions)
The result keeps the standard's conventions: the character's left is +X, it faces -Y.
"""
import math

STD_HEIGHT = 1.80


def _bucket(verts, z0, z1):
    return [v for v in verts if z0 <= v[2] < z1]


def _clusters_x(points, gap):
    """Split points into runs along x separated by more than `gap`. Returns [(xmin, xmax, points)]."""
    pts = sorted(points, key=lambda p: p[0])
    runs, cur = [], [pts[0]] if pts else []
    for p in pts[1:]:
        if p[0] - cur[-1][0] > gap:
            runs.append(cur)
            cur = [p]
        else:
            cur.append(p)
    if cur:
        runs.append(cur)
    return [(r[0][0], r[-1][0], r) for r in runs]


def _centre(points):
    n = len(points)
    return (sum(p[0] for p in points) / n, sum(p[1] for p in points) / n, sum(p[2] for p in points) / n)


def fit_landmarks(verts):
    """{bone: head} for the standard skeleton, or raises ValueError with a reason the user can act on."""
    if len(verts) < 50:
        raise ValueError("the mesh has too few vertices to find a body shape (need a humanoid mesh)")
    zs = [v[2] for v in verts]
    z0, z1 = min(zs), max(zs)
    H = z1 - z0
    if not 1.0 <= H <= 2.6:
        raise ValueError(f"the mesh is {H:.2f} m tall: a humanoid in metres (1-2.6 m) is expected - apply scale")
    s = H / STD_HEIGHT
    band = 0.012 * H            # the legs are apart where no vertex lies this close to the centre line
    step = 0.01 * H
    reach = 0.25 * H            # legs (and the torso) lie within this of the centre line; hands beyond it

    def slice_(zc):
        return [v for v in _bucket(verts, zc - step, zc + step) if abs(v[0]) < reach]
    # Crotch: scanning down from 60 % of the height, the first level whose slice has vertices on both sides of
    # the centre line and none near it (works for dense and for low-poly meshes alike).
    crotch = None
    z = z0 + 0.60 * H
    while z > z0 + 0.25 * H:
        sl = slice_(z)
        if (sl and any(v[0] > band for v in sl) and any(v[0] < -band for v in sl)
                and not any(abs(v[0]) <= band for v in sl)):
            crotch = z
            break
        z -= step
    if crotch is None:
        raise ValueError("could not find two separate legs (the legs must not touch; A- or T-pose, feet apart)")

    def leg_centres(zc):
        # Widen the slice until both legs have vertices (low-poly legs may have a vertex ring only every 10+ cm),
        # never reaching above the crotch into the torso.
        for half in (step, 2 * step, 4 * step, 8 * step):
            sl = [v for v in _bucket(verts, zc - half, min(zc + half, crotch - 1e-6)) if abs(v[0]) < reach]
            left = [v for v in sl if v[0] > 0]
            right = [v for v in sl if v[0] < 0]
            if left and right:
                return _centre(left), _centre(right)
        raise ValueError(f"legs not found at {zc - z0:.2f} m above the ground")
    hip_z = crotch - 0.03 * H
    hip_l, hip_r = leg_centres(hip_z)
    ankle_z = z0 + 0.045 * H
    ank_l, ank_r = leg_centres(z0 + 0.10 * H)
    # Feet: most forward (-Y) vertices near the ground on each side
    low = _bucket(verts, z0, z0 + 0.06 * H)
    toes_l = min((v for v in low if v[0] > 0), key=lambda v: v[1], default=None)
    toes_r = min((v for v in low if v[0] < 0), key=lambda v: v[1], default=None)
    if toes_l is None or toes_r is None:
        raise ValueError("could not find both feet near the ground")
    # Hands: farthest vertices beyond the torso on each side, above the hips
    upper = [v for v in verts if v[2] > crotch]
    hand_l = max(upper, key=lambda v: v[0])
    hand_r = min(upper, key=lambda v: v[0])
    if hand_l[0] < 0.25 * H or hand_r[0] > -0.25 * H:
        raise ValueError("arms not found away from the body: use a T-pose or an A-pose with the arms apart")
    # Torso half-width below the arms (72 % of the height: under T-pose arms; A-pose arms are separated from the
    # torso by a gap there), walking outwards from the centre line while the vertices stay contiguous.
    chest_z = z0 + 0.72 * H
    sl = []
    for half in (step, 2 * step, 4 * step):   # widen for low-poly torsos, staying below T-pose arms
        sl = [v for v in _bucket(verts, chest_z - half, chest_z + half) if abs(v[0]) < reach]
        if any(v[0] > 0 for v in sl) and any(v[0] < 0 for v in sl):
            break
    if not sl:
        raise ValueError("no torso found at chest height")
    width = 0.0
    for sign in (1.0, -1.0):
        xs = sorted(sign * v[0] for v in sl if sign * v[0] >= 0)
        edge = 0.0
        for x in xs:
            if x - edge > 0.03 * H:
                break
            edge = x
        width = max(width, edge)
    sh_x = width * 1.05
    top = z1
    pelvis_z = crotch + 0.05 * H
    span = top - pelvis_z

    def spine(f):
        return (0.0, 0.0, pelvis_z + f * span)
    out = {
        "root": (0.0, 0.0, z0),
        "pelvis": (0.0, 0.0, pelvis_z),
        "spine_01": spine(0.12), "spine_02": spine(0.27), "spine_03": spine(0.43),
        "neck_01": spine(0.65), "head": spine(0.77),
        "thigh_l": (hip_l[0], 0.0, hip_z), "thigh_r": (hip_r[0], 0.0, hip_z),
        "foot_l": (ank_l[0], 0.03 * s, ankle_z), "foot_r": (ank_r[0], 0.03 * s, ankle_z),
        "ball_l": (toes_l[0], toes_l[1] + 0.05 * s, z0 + 0.02 * s), "ball_r": (toes_r[0], toes_r[1] + 0.05 * s, z0 + 0.02 * s),
    }
    for side, hip, ank in (("l", out["thigh_l"], out["foot_l"]), ("r", out["thigh_r"], out["foot_r"])):
        out[f"calf_{side}"] = ((hip[0] + ank[0]) / 2, -0.01 * s, (hip[2] + ank[2]) / 2)
    sh_z = out["spine_03"][2] + 0.12 * span
    for side, sign, hand in (("l", 1.0, hand_l), ("r", -1.0, hand_r)):
        shoulder = (sign * sh_x, 0.0, sh_z)
        # wrist: a hand's length in from the fingertips, along the arm
        d = [hand[i] - shoulder[i] for i in range(3)]
        n = math.sqrt(sum(c * c for c in d)) or 1.0
        wrist = tuple(hand[i] - d[i] / n * 0.10 * s for i in range(3))
        out[f"clavicle_{side}"] = (sign * 0.03 * s, -0.02 * s, sh_z + 0.01 * s)
        out[f"upperarm_{side}"] = shoulder
        out[f"lowerarm_{side}"] = ((shoulder[0] + wrist[0]) / 2, 0.01 * s, (shoulder[2] + wrist[2]) / 2)
        out[f"hand_{side}"] = wrist
    return out
