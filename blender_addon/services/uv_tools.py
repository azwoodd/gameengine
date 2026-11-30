# SPDX-License-Identifier: GPL-3.0-or-later
"""Real-world UV projection (V1.3, brief §10.3). Pure Python (no bpy): tests/test_uv_tools.py.

UVs are written into the mesh (a real UV map), so Blender's preview and the exported GLB use the same coordinates
- no shader-side mapping the engine would have to reproduce. One texture repeat covers `tile` metres (the
starter library's measured `tile_m`, or the material's own size), so a 3 m brick texture on a 1.5 m wall shows
half a repeat, not one enormous rotated brick.

Projections (positions in metres, the object's local frame scaled to real size):
  * box: each face uses the plane of its dominant normal axis; walls get u along the wall and v up (+Z), so
    courses stay horizontal; floors and roofs get u = +X, v = +Y; mirrored faces (facing -X/-Y) flip u so the
    texture reads correctly from the front;
  * planar X / Y / Z: one projection for every face;
  * align: the frame of a reference face - u along its first edge, v = normal x u - for sloped roofs or angled walls.
Then rotation (degrees), scale (u, v) and offset (u, v, in repeats) are applied in that order.
"""
import math


def _norm(v):
    ln = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / ln for c in v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def box_axes(normal):
    """(u axis, v axis) for box projection of a face with `normal` (unit, z up)."""
    n = _norm(normal)
    ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
    if az >= ax and az >= ay:          # floor / roof: plan
        return (1.0, 0.0, 0.0), (0.0, 1.0 if n[2] >= 0 else -1.0, 0.0)
    if ax >= ay:                       # wall facing +-X: u along -+Y so it reads left-to-right from the front
        return (0.0, 1.0 if n[0] >= 0 else -1.0, 0.0), (0.0, 0.0, 1.0)
    return (-1.0 if n[1] >= 0 else 1.0, 0.0, 0.0), (0.0, 0.0, 1.0)


def planar_axes(axis):
    return {"X": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), "Y": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            "Z": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))}[axis]


def face_axes(points, normal):
    """(u, v) of a reference face: u along its first edge (made perpendicular to the normal), v = normal x u."""
    n = _norm(normal)
    e = tuple(points[1][k] - points[0][k] for k in range(3))
    e = tuple(e[k] - _dot(e, n) * n[k] for k in range(3))
    u = _norm(e)
    v = _norm(_cross(n, u))
    return u, v


def transform_uv(u, v, tile_u, tile_v, rotation_deg=0.0, scale=(1.0, 1.0), offset=(0.0, 0.0)):
    """Metres along the axes -> UV repeats, then rotation, scale and offset."""
    x, y = u / tile_u, v / tile_v
    r = math.radians(rotation_deg)
    c, s = math.cos(r), math.sin(r)
    x, y = c * x - s * y, s * x + c * y
    return x / scale[0] + offset[0], y / scale[1] + offset[1]


def project(faces, mode="BOX", tile=(1.0, 1.0), rotation_deg=0.0, scale=(1.0, 1.0), offset=(0.0, 0.0), axis="Z",
            reference=None):
    """faces: [(normal, [corner positions in metres])]. reference: (points, normal) for mode ALIGN.
    Returns [[(u, v) per corner] per face]."""
    if not (tile[0] > 0 and tile[1] > 0 and scale[0] != 0 and scale[1] != 0):
        raise ValueError("tile size and scale must be non-zero")
    fixed = None
    if mode == "ALIGN":
        if reference is None:
            raise ValueError("align needs a reference face")
        fixed = face_axes(*reference)
    elif mode == "PLANAR":
        fixed = planar_axes(axis)
    out = []
    for normal, points in faces:
        ua, va = fixed if fixed is not None else box_axes(normal)
        out.append([transform_uv(_dot(p, ua), _dot(p, va), tile[0], tile[1], rotation_deg, scale, offset)
                    for p in points])
    return out


def tile_size(library_entry, material_tile=None):
    """(u, v) metres one texture repeat covers: the material's own value, else the library's measured tile_m,
    else 1 m."""
    if material_tile and material_tile > 0:
        return (float(material_tile), float(material_tile))
    t = (library_entry or {}).get("tile_m")
    if isinstance(t, (int, float)) and t > 0:
        return (float(t), float(t))
    if isinstance(t, (list, tuple)) and len(t) == 2 and all(isinstance(x, (int, float)) and x > 0 for x in t):
        return (float(t[0]), float(t[1]))
    return (1.0, 1.0)
