"""ASF/AMC (Acclaim) reader for the CMU motion capture database.

It returns the same arrays as bvh.forward (a Skeleton, world rotations, joint positions and the rest pose), so
bvh.map_structure and bvh.convert take it from there. Acclaim maths, as in CMU's own tools: each bone has an axis
frame C (from `axis ax ay az XYZ`); a frame's rotation of the bone is C . Rz Ry Rx . C^-1 in its parent's frame; the
bone's segment (direction x length, in the rest frame) is carried by the bone itself, and its children start at its
end. Here every bone becomes a joint at its start (as in a BVH), so a child's offset is its parent's segment.
AMC files carry no frame rate; CMU captured at 120 Hz (some subjects may be 60 Hz: unverified per trial).
"""
import re

import numpy as np

from bvh import BvhError, Skeleton

CMU_FPS = 120.0
INCH = 0.0254


def _rot(axis, deg):
    """(F, 3, 3) rotations about one axis (0, 1, 2 = X, Y, Z) by angles in degrees."""
    r = np.radians(np.asarray(deg, dtype=float))
    c, s = np.cos(r), np.sin(r)
    m = np.zeros(r.shape + (3, 3))
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    m[..., axis, axis] = 1.0
    m[..., i, i] = c
    m[..., j, j] = c
    m[..., i, j] = -s
    m[..., j, i] = s
    return m


def euler_xyz(angles):
    """Acclaim 'XYZ' (static axes): R = Rz(z) . Ry(y) . Rx(x); angles (..., 3) in degrees."""
    a = np.asarray(angles, dtype=float)
    return _rot(2, a[..., 2]) @ _rot(1, a[..., 1]) @ _rot(0, a[..., 0])


def read_asf(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = [ln.strip() for ln in f]
    units = {"length": 1.0, "angle": "deg"}
    root = {"order": ["TX", "TY", "TZ", "RX", "RY", "RZ"], "axis": "XYZ", "position": np.zeros(3), "orientation": np.zeros(3)}
    bones, children, section, cur = {}, {}, None, None
    for ln in lines:
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith(":"):
            section = ln[1:].split()[0].lower()
            continue
        tok = ln.split()
        key = tok[0].lower()
        if section == "units" and len(tok) >= 2:
            units[key] = float(tok[1]) if key in ("length", "mass") else tok[1].lower()
        elif section == "root":
            if key == "order":
                root["order"] = [t.upper() for t in tok[1:]]
            elif key == "axis":
                root["axis"] = tok[1].upper()
            elif key in ("position", "orientation"):
                root[key] = np.array([float(v) for v in tok[1:4]])
        elif section == "bonedata":
            if key == "begin":
                cur = {"dof": [], "axis": np.zeros(3), "axis_order": "XYZ"}
            elif key == "end":
                if "name" not in cur:
                    raise BvhError(f"{path}: a bone has no name")
                bones[cur["name"]] = cur
                cur = None
            elif cur is not None:
                if key == "name":
                    cur["name"] = tok[1]
                elif key == "direction":
                    cur["direction"] = np.array([float(v) for v in tok[1:4]])
                elif key == "length":
                    cur["length"] = float(tok[1])
                elif key == "axis":
                    cur["axis"] = np.array([float(v) for v in tok[1:4]])
                    cur["axis_order"] = tok[4].upper() if len(tok) > 4 else "XYZ"
                elif key == "dof":
                    cur["dof"] = [t.lower() for t in tok[1:]]
        elif section == "hierarchy":
            if key in ("begin", "end"):
                continue
            children.setdefault(tok[0], []).extend(tok[1:])
    if not bones or "root" not in children:
        raise BvhError(f"{path}: no bones or no hierarchy")
    for name, b in bones.items():
        if b["axis_order"] != "XYZ" or root["axis"] != "XYZ":
            raise BvhError(f"{path}: bone {name} axis order {b['axis_order']} is not handled")
        if any(d not in ("rx", "ry", "rz") for d in b["dof"]):
            raise BvhError(f"{path}: bone {name} has translation or length channels {b['dof']}")
        if "direction" not in b or "length" not in b:
            raise BvhError(f"{path}: bone {name} lacks a direction or length")
    if units.get("angle", "deg") not in ("deg", "degrees"):
        raise BvhError(f"{path}: angles in {units['angle']}; only degrees are handled")
    return {"units": units, "root": root, "bones": bones, "children": children}


def read_amc(path, bone_dofs, max_frames=200000):
    """{bone: (F, n) array} for the bones present, in the order of each bone's dof line; root has 6 values."""
    data, frame = {}, -1
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            if not ln or ln[0] in "#:":
                if ln.upper().startswith(":RADIANS"):
                    raise BvhError(f"{path}: radians are not handled")
                continue
            if re.fullmatch(r"\d+", ln):
                frame += 1
                if frame >= max_frames:
                    raise BvhError(f"{path}: more than {max_frames} frames")
                continue
            tok = ln.split()
            data.setdefault(tok[0], []).append((frame, [float(v) for v in tok[1:]]))
    count = frame + 1
    if count < 2:
        raise BvhError(f"{path}: fewer than two frames")
    out = {}
    for name, rows in data.items():
        width = 6 if name == "root" else len(bone_dofs.get(name, []))
        arr = np.zeros((count, width))
        for k, vals in rows:
            if len(vals) != width:
                raise BvhError(f"{path}: frame {k + 1} bone {name} has {len(vals)} values, expected {width}")
            arr[k] = vals
        if len({k for k, _ in rows}) != count:
            raise BvhError(f"{path}: bone {name} is missing from some frames")
        out[name] = arr
    if "root" not in out:
        raise BvhError(f"{path}: no root motion")
    return out


def load(asf_path, amc_path, fps=CMU_FPS):
    """(Skeleton, rot (F,J,3,3), pos (F,J,3), rest (J,3), fps, units_to_m) in the file's own length units."""
    asf = read_asf(asf_path)
    bones, kids = asf["bones"], asf["children"]
    motion = read_amc(amc_path, {n: b["dof"] for n, b in bones.items()})
    F = len(motion["root"])
    sk = Skeleton()
    order, seg = [], {}           # joints in parents-first order; seg[j] = that bone's own segment
    stack = [("root", -1)]
    while stack:
        name, parent = stack.pop()
        j = sk.add(name, parent)
        order.append(name)
        if name != "root":
            b = bones[name]
            seg[j] = b["direction"] / max(1e-12, np.linalg.norm(b["direction"])) * b["length"]
            sk.offsets[j] = seg[parent] if parent in seg else np.zeros(3)
        if not kids.get(name) and name != "root":
            e = sk.add(name + "_end", j, end=True)
            sk.offsets[e] = seg[j]
        for c in reversed(kids.get(name, [])):
            if c not in bones:
                raise BvhError(f"{asf_path}: hierarchy names unknown bone {c}")
            stack.append((c, j))
    J = len(sk.names)
    rot = np.zeros((F, J, 3, 3))
    pos = np.zeros((F, J, 3))
    rest = np.zeros((J, 3))
    r = asf["root"]
    vals = motion["root"]
    trans = np.zeros((F, 3))
    angles = np.zeros((F, 3))
    for k, ch in enumerate(r["order"]):
        (trans if ch[0] == "T" else angles)[:, "XYZ".index(ch[1])] = vals[:, k]
    C = euler_xyz(r["orientation"])
    rot[:, 0] = C @ euler_xyz(angles) @ C.T
    pos[:, 0] = trans
    rest[0] = r["position"]
    for j in range(1, J):
        p = sk.parents[j]
        name = sk.names[j]
        pos[:, j] = pos[:, p] + np.einsum("fab,b->fa", rot[:, p], sk.offsets[j])
        rest[j] = rest[p] + sk.offsets[j]
        if sk.end[j]:
            rot[:, j] = rot[:, p]
            continue
        b = bones[name]
        a = np.zeros((F, 3))
        for k, d in enumerate(b["dof"]):
            if name in motion:
                a[:, "xyz".index(d[1])] = motion[name][:, k]
        Cb = euler_xyz(b["axis"])
        rot[:, j] = rot[:, p] @ (Cb @ euler_xyz(a) @ Cb.T)
    scale = asf["units"].get("length", 1.0)
    units_to_m = INCH / scale if scale > 0 else None   # CMU: 'length 0.45' means file units are inches x 0.45
    return sk, rot, pos, rest, fps, units_to_m
