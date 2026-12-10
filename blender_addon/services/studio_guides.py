# SPDX-License-Identifier: GPL-3.0-or-later
"""V1.5 building guides for isolated Studio edit sessions.

Every guide is built from what the user's scene already holds (no invented data), expressed in the edited object's
local frame (the isolated file edits the mesh at the identity transform), and is a protected Reference:
unselectable, locked, hidden from renders, role REFERENCE, tagged `studio_reference`. Only BM_EDITABLE ever comes
back from a session, so guides can never be published.

  BM_GREEN_ENVELOPE_REFERENCE   height envelope: the original's bounding box (wire)
  BM_GREEN_FOOTPRINT_REFERENCE  footprint: convex hull of the original at its base, plus a 1 m-inset outline
  BM_GROUND_REFERENCE           foundation ground: the loaded scene's surfaces under and around the footprint
  BM_ROAD_REFERENCE             carriageway and pavement edges of nearby WorldBuilder road curves
  BM_SURROUNDINGS_REFERENCE     optional: nearby published meshes (wire), so massing can be judged in context
  BM_NORTH_REFERENCE            world north arrow and a 10 m scale bar with 1 m ticks
"""
import math

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

GREEN = (0.05, 1.0, 0.15, 1.0)
COLOURS = {"BM_GREEN_ENVELOPE_REFERENCE": GREEN, "BM_GREEN_FOOTPRINT_REFERENCE": GREEN,
           "BM_GROUND_REFERENCE": (0.55, 0.42, 0.25, 1.0), "BM_ROAD_REFERENCE": (1.0, 0.8, 0.1, 1.0),
           "BM_SURROUNDINGS_REFERENCE": (0.6, 0.65, 0.75, 1.0), "BM_NORTH_REFERENCE": (1.0, 0.15, 0.1, 1.0)}
NAMES = tuple(COLOURS)
GROUND_MARGIN_M = 6.0
MAX_GROUND_SAMPLES = 64
SURROUND_RADIUS_M = 40.0
MAX_SURROUND_VERTS = 200_000
ROAD_RADIUS_M = 60.0


def _protect(obj, collection, wire=True):
    collection.objects.link(obj)
    obj.display_type = "WIRE" if wire else "SOLID"
    obj.show_in_front = wire
    obj.color = COLOURS.get(obj.name, GREEN)
    obj.hide_render = True
    obj.hide_select = True
    obj.lock_location = obj.lock_rotation = obj.lock_scale = (True, True, True)
    obj["studio_reference"] = True
    obj.bobbin.role = "REFERENCE"
    return obj


def _mesh_object(collection, name, verts, edges=(), faces=(), wire=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], list(edges), list(faces))
    mesh.update()
    return _protect(bpy.data.objects.new(name, mesh), collection, wire), mesh


def _hull(points):
    """2D convex hull (monotone chain), counter-clockwise."""
    pts = sorted(set((round(p[0], 4), round(p[1], 4)) for p in points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _inset(ring, d):
    """Ring moved inward by d metres (each vertex along its bisector), CCW input."""
    out = []
    n = len(ring)
    for k in range(n):
        p, a, b = Vector(ring[k]), Vector(ring[k - 1]), Vector(ring[(k + 1) % n])
        e1, e2 = (p - a).normalized(), (b - p).normalized()
        n1, n2 = Vector((-e1.y, e1.x)), Vector((-e2.y, e2.x))
        bis = (n1 + n2)
        if bis.length < 1e-6:
            bis = n1
        bis.normalize()
        out.append(p + bis * (d / max(0.3, bis.dot(n1))))
    return out


def frame_for(points):
    """Rigid points -> modelling coordinates: the longest footprint edge on an axis, centred on X/Y, base on Z=0.
    Points in one vertical plane (panes of one facade) still straighten along that plane."""
    ring = _hull(points)
    angle = 0.0
    if len(ring) >= 2:
        a, b = max(zip(ring, ring[1:] + ring[:1]), key=lambda pair:
                   (pair[1][0]-pair[0][0])**2 + (pair[1][1]-pair[0][1])**2)
        angle = math.atan2(b[1]-a[1], b[0]-a[0])
        angle = (angle + math.pi/4) % (math.pi/2) - math.pi/4
    rotation = Matrix.Rotation(-angle, 4, 'Z')
    turned = [rotation @ p for p in points]
    centre = Vector(((min(p.x for p in turned)+max(p.x for p in turned))/2,
                     (min(p.y for p in turned)+max(p.y for p in turned))/2,
                     min(p.z for p in turned)))
    return Matrix.Translation(-centre) @ rotation


def modelling_frame(obj):
    """Rigid source-local -> modelling coordinates for a single-object session."""
    points = [v.co for v in obj.data.vertices]
    return frame_for(points) if len(_hull(points)) >= 3 else Matrix.Identity(4)


def envelope(collection, obj):
    corners = [Vector(c) for c in obj.bound_box]
    lo = [min(p[k] for p in corners) for k in range(3)]
    hi = [max(p[k] for p in corners) for k in range(3)]
    verts = [(hi[0] if i & 1 else lo[0], hi[1] if i & 2 else lo[1], hi[2] if i & 4 else lo[2]) for i in range(8)]
    edges = [(i, i ^ bit) for i in range(8) for bit in (1, 2, 4) if not i & bit]
    return _mesh_object(collection, "BM_GREEN_ENVELOPE_REFERENCE", verts, edges)


def footprint(collection, obj):
    zs = [v.co.z for v in obj.data.vertices]
    base = min(zs)
    ring = _hull([v.co for v in obj.data.vertices])
    if len(ring) < 3:
        return None, None
    inner = _inset(ring, 1.0)
    n = len(ring)
    verts = [(x, y, base) for x, y in ring] + [(p.x, p.y, base) for p in inner]
    edges = [(k, (k + 1) % n) for k in range(n)] + [(n + k, n + (k + 1) % n) for k in range(n)]
    return _mesh_object(collection, "BM_GREEN_FOOTPRINT_REFERENCE", verts, edges, [list(range(n))])


def _excluded(scene, obj):
    """The original and every placement sharing its mesh (they are what is being edited)."""
    return {o for o in scene.objects if o.type == "MESH" and o.data == obj.data}


def ground(collection, context, obj, exclude=None):
    """Sample only identified ground; roofs, walls and other building parts never become foundations."""
    scene = context.scene
    excluded = {o.name for o in (_excluded(scene, obj) if exclude is None else exclude)}
    mw = obj.matrix_world
    world = [mw @ Vector(c) for c in obj.bound_box]
    x0, x1 = min(p.x for p in world) - GROUND_MARGIN_M, max(p.x for p in world) + GROUND_MARGIN_M
    y0, y1 = min(p.y for p in world) - GROUND_MARGIN_M, max(p.y for p in world) + GROUND_MARGIN_M
    from ..operators.road_engineering import _is_terrain
    from ..operators.roads import PART, JUNCTION, JUNCTION_PART
    ground_verts, ground_faces = [], []
    for candidate in scene.objects:
        if candidate.type != "MESH" or candidate.name in excluded or candidate.hide_get() or candidate.bobbin.role != "NONE":
            continue
        recognised = (_is_terrain(candidate) or candidate.get("studio_ground") is True or
                      candidate.get(PART) in ("road", "pavement_left", "pavement_right") or
                      candidate.get(JUNCTION) or '"corners"' in str(candidate.get(JUNCTION_PART, "")))
        if not recognised:
            continue
        cm = candidate.matrix_world
        corners = [cm @ Vector(c) for c in candidate.bound_box]
        if max(c.x for c in corners)<x0 or min(c.x for c in corners)>x1 or max(c.y for c in corners)<y0 or min(c.y for c in corners)>y1:
            continue
        if len(ground_verts)+len(candidate.data.vertices)>1_000_000:
            raise ValueError("Foundation reference exceeds geometry budget; load fewer ground tiles")
        base = len(ground_verts)
        ground_verts.extend(cm @ v.co for v in candidate.data.vertices)
        ground_faces.extend([base+i for i in face.vertices] for face in candidate.data.polygons)
    if not ground_faces:
        return None, None
    tree = BVHTree.FromPolygons(ground_verts, ground_faces)
    top = max(p.z for p in world) + 100.0
    step = max(0.5, max(x1 - x0, y1 - y0) / MAX_GROUND_SAMPLES)
    nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
    inv = mw.inverted()
    index, verts = {}, []
    for j in range(ny):
        for i in range(nx):
            origin = Vector((x0 + i * step, y0 + j * step, top))
            loc, _normal, _face, _distance = tree.ray_cast(origin, Vector((0, 0, -1)), 1e5)
            if loc is not None:
                index[(i, j)] = len(verts)
                verts.append(inv @ loc)
    faces = [[index[(i, j)], index[(i + 1, j)], index[(i + 1, j + 1)], index[(i, j + 1)]]
             for j in range(ny - 1) for i in range(nx - 1)
             if all(k in index for k in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)))]
    if not faces:
        return None, None
    return _mesh_object(collection, "BM_GROUND_REFERENCE", verts, (), faces, wire=False)


def _road_curves(scene, centre, radius):
    from ..operators.roads import PARAMS, ROAD_WIDTH_KEY
    for o in scene.objects:
        if o.type == "CURVE" and (PARAMS in o or ROAD_WIDTH_KEY in o) and o.data.splines:
            w = [o.matrix_world @ Vector(c) for c in o.bound_box]
            lo, hi = Vector([min(p[k] for p in w) for k in range(3)]), Vector([max(p[k] for p in w) for k in range(3)])
            if all(lo[k] - radius <= centre[k] <= hi[k] + radius for k in range(2)):
                yield o


def roads(collection, context, obj):
    """Kerb (carriageway edge) and back-of-pavement lines either side of each nearby road centreline."""
    import json
    from ..operators.roads import PARAMS, ROAD_WIDTH_KEY, centreline
    from . import roads as R
    inv = obj.matrix_world.inverted()
    centre = obj.matrix_world.translation
    verts, edges = [], []
    for curve in _road_curves(context.scene, centre, ROAD_RADIUS_M):
        p = dict(R.DEFAULTS, **json.loads(curve.get(PARAMS, "{}")))
        if PARAMS not in curve and ROAD_WIDTH_KEY in curve:
            p["width"] = float(curve[ROAD_WIDTH_KEY])
        try:
            pts = [Vector(tuple(q)[:3]) for q in centreline(curve)]
        except ValueError:
            continue
        if len(pts) < 2:
            continue
        for offset in (p["width"] / 2, p["width"] / 2 + p["pavement"]):
            for side in (-1.0, 1.0):
                start = len(verts)
                for k, q in enumerate(pts):
                    t = (pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)])
                    t.z = 0
                    if t.length < 1e-6:
                        continue
                    t.normalize()
                    nrm = Vector((-t.y, t.x, 0.0))
                    verts.append(inv @ (q + nrm * side * offset))
                edges += [(a, a + 1) for a in range(start, len(verts) - 1)]
    if not edges:
        return None, None
    return _mesh_object(collection, "BM_ROAD_REFERENCE", verts, edges)


def surroundings(collection, context, obj, excluded):
    """`excluded`: the objects being edited."""
    scene = context.scene
    centre = obj.matrix_world.translation
    inv = obj.matrix_world.inverted()
    verts, faces = [], []
    near = []
    for o in scene.objects:
        if o.type != "MESH" or o in excluded or o.bobbin.role != "NONE" or o.hide_get():
            continue
        w = [o.matrix_world @ Vector(c) for c in o.bound_box]
        lo = Vector([min(p[k] for p in w) for k in range(3)])
        hi = Vector([max(p[k] for p in w) for k in range(3)])
        d = Vector([max(lo[k] - centre[k], 0.0, centre[k] - hi[k]) for k in range(2)]).length
        if d <= SURROUND_RADIUS_M:
            near.append((d, o))
    for _d, o in sorted(near, key=lambda t: t[0]):
        m = inv @ o.matrix_world
        mesh = o.data
        if len(verts) + len(mesh.vertices) > MAX_SURROUND_VERTS:
            break
        base = len(verts)
        verts += [m @ v.co for v in mesh.vertices]
        faces += [[base + i for i in poly.vertices] for poly in mesh.polygons]
    if not faces:
        return None, None
    return _mesh_object(collection, "BM_SURROUNDINGS_REFERENCE", verts, (), faces)


def north(collection, obj):
    """Arrow pointing to world north (+Y in the authoring frame) and a 10 m scale bar, at the footprint base."""
    inv3 = obj.matrix_world.to_3x3().inverted()
    scale = obj.matrix_world.to_scale()
    base = min(v.co.z for v in obj.data.vertices)
    corners = [Vector(c) for c in obj.bound_box]
    x0, y0 = min(c.x for c in corners), min(c.y for c in corners)
    origin = Vector((x0 - 3.0 / max(scale.x, 1e-6), y0 - 3.0 / max(scale.y, 1e-6), base))

    def w(v):  # world metres/direction -> local frame offset
        return inv3 @ Vector(v)
    n = w((0, 1, 0))
    e = w((1, 0, 0))
    tip = origin + n * 5.0
    verts = [origin, tip, tip - n * 1.2 + e * 0.6, tip - n * 1.2 - e * 0.6]
    edges = [(0, 1), (1, 2), (1, 3), (2, 3)]
    # "N": three strokes beyond the tip
    a = tip + n * 0.6 - e * 0.4
    verts += [a, a + n * 1.2, a + e * 0.8, a + e * 0.8 + n * 1.2]
    edges += [(4, 5), (5, 6), (6, 7)]
    s = len(verts)
    verts += [origin + e * k for k in range(11)]
    edges += [(s + k, s + k + 1) for k in range(10)]
    for k in range(11):
        t = len(verts)
        verts.append(origin + e * k - n * (0.5 if k % 5 == 0 else 0.25))
        edges.append((s + k, t))
    return _mesh_object(collection, "BM_NORTH_REFERENCE", verts, edges)


def make_guides(collection, context, obj, include_surroundings=True, exclude=None):
    """All guides for `obj`; returns (objects, meshes) so the caller can clean up. `obj` needs only .data,
    .matrix_world and .bound_box; `exclude` is what is being edited (default: obj's mesh instances)."""
    exclude = _excluded(context.scene, obj) if exclude is None else exclude
    objects, meshes = [], []
    builders = [lambda: envelope(collection, obj), lambda: footprint(collection, obj),
                lambda: ground(collection, context, obj, exclude), lambda: roads(collection, context, obj),
                lambda: north(collection, obj)]
    if include_surroundings:
        builders.append(lambda: surroundings(collection, context, obj, exclude))
    for build in builders:
        o, m = build()
        if o is not None:
            objects.append(o)
            meshes.append(m)
    return objects, meshes


def guide_objects(scene_or_collection):
    return [o for o in scene_or_collection.objects if o.get("studio_reference")]
