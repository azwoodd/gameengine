# SPDX-License-Identifier: GPL-3.0-or-later
"""V1.5 road engineering in WorldBuilder: Audit Roads (findings as protected markers and a report) and
non-destructive Ground Class patches (paving, cobbles, concrete, tarmac, soil, gravel, grass, industrial)."""
import json
import math
from pathlib import Path

import bpy
from bpy.props import EnumProperty, FloatProperty
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from ..properties import engine_dir, world_dir
from ..services import road_audit as A
from ..services.common import new_uuid
from ..services.identity import ASSET, PLACEMENT

MARKERS = "Road audit (reference)"
AUDIT_TAG = "bobbin_road_audit"
GROUND = "bobbin_ground_patch"           # on a patch: JSON {class, outline, resolution, offset}
OUTLINE_OF = "bobbin_ground_outline"     # on the outline: the patch's object name
last = {"findings": [], "summary": {}, "notes": []}
RESOLUTION_M = (0.1, 5.0)
OFFSET_M = (0.002, 0.2)
MAX_SAMPLES = 400_000


def _clamp(value, bounds, default):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return min(bounds[1], max(bounds[0], v)) if math.isfinite(v) else default


def patch_spec(obj):
    """The validated ground-layer spec stored on a patch object, or None (custom properties in a .blend are not
    trusted: wrong types, unknown classes and out-of-range values are rejected or clamped)."""
    if obj is None or obj.type != "MESH" or not obj.get(GROUND):
        return None
    try:
        spec = json.loads(obj[GROUND])
    except (TypeError, ValueError):
        return None
    if not isinstance(spec, dict) or not isinstance(spec.get("class"), str) or not isinstance(spec.get("outline"), str):
        return None
    return {"class": spec["class"], "outline": spec["outline"],
            "resolution": _clamp(spec.get("resolution"), RESOLUTION_M, 0.5),
            "offset": _clamp(spec.get("offset"), OFFSET_M, 0.02)}


def config():
    base = engine_dir()
    path = Path(base) / "data" / "roads" / "engineering.json" if base else None
    return A.load_config(path if path is not None and path.is_file() else None)


def _road_curve_kind(obj):
    """'road' / 'rail' / None. WorldBuilder road and railway curves, and the LAG road-first convention used by the
    Castlefield project (centrelines with "Road index"/"Road class"; superseded curves skipped; LAG track curves)."""
    from .roads import PARAMS, ROAD_WIDTH_KEY
    if obj.type != "CURVE" or not obj.data.splines:
        return None
    if PARAMS in obj or ROAD_WIDTH_KEY in obj:
        return "road"
    if obj.get("bobbin_railway"):
        return "rail"
    if "Road index" in obj and "Road class" in obj and "Superseded by" not in obj:
        return "road"
    if obj.get("LAG Asset Browser source") == "train_track01" and "Superseded by" not in obj:
        return "rail"
    return None


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_terrain(obj):
    if obj.type != "MESH" or obj.bobbin.role != "NONE":
        return False
    if "terrain" in obj.name.lower():
        return True
    return any(m is not None and m.get("bobbin_terrain") for m in obj.data.materials)


def _bvh(objects, depsgraph=None):
    verts, polys = [], []
    for o in objects:
        mw = o.matrix_world
        base = len(verts)
        verts += [mw @ v.co for v in o.data.vertices]
        polys += [[base + i for i in p.vertices] for p in o.data.polygons]
    return BVHTree.FromPolygons(verts, polys) if polys else None


def _down(tree, x, y, top):
    if tree is None:
        return None
    hit = tree.ray_cast(Vector((x, y, top)), Vector((0, 0, -1)), 1e5)
    return hit if hit[0] is not None else None


def _boundary_lines(obj):
    """World-space boundary edges of a mesh (edges used by one face) as 2-point lines."""
    mw = obj.matrix_world
    count = {}
    for p in obj.data.polygons:
        for e in p.edge_keys:
            count[e] = count.get(e, 0) + 1
    v = obj.data.vertices
    return [[tuple(mw @ v[a].co), tuple(mw @ v[b].co)] for (a, b), n in count.items() if n == 1]


def gather(context):
    """(roads, rails, water, ground, surface_profiles, bridge_parts, notes) from the scene."""
    from .roads import PARAMS, ROAD_WIDTH_KEY, centreline
    from . import structures as S
    scene = context.scene
    roads, rails, water, notes = [], [], [], []
    for o in scene.objects:
        kind = _road_curve_kind(o)
        if kind is None:
            continue
        try:
            pts = [tuple(p) for p in centreline(o)]
        except ValueError:
            continue
        if kind == "road" and "Road index" in o and PARAMS not in o:          # LAG road-first centreline
            cls = str(o.get("Road class") or "default")
            roads.append({"name": o.name, "kind": cls if cls != "unknown" else "default", "points": pts,
                          "width_m": _number(o.get("Road width")),
                          "on_structure": str(o.get("Contains bridge spans")) == "True"})
        elif kind == "road":
            p = json.loads(o.get(PARAMS, "{}")) if isinstance(o.get(PARAMS, "{}"), str) else dict(o[PARAMS])
            width = p.get("width") or (float(o[ROAD_WIDTH_KEY]) if ROAD_WIDTH_KEY in o else None)
            k = str(o.get("osm_highway") or {"cycle_route": "cycleway", "pedestrian_area": "pedestrian"}.get(
                p.get("preset"), "residential"))
            roads.append({"name": o.name, "kind": k, "points": pts, "width_m": width,
                          "on_structure": bool(o.get(S.BRIDGE) or o.get(S.VIADUCT))})
        else:
            rails.append({"name": o.name, "kind": "rail", "points": pts})
    for o in scene.objects:
        if o.type == "MESH" and o.bobbin.role == "WATER" and o.data.vertices:
            level = sum((o.matrix_world @ v.co).z for v in o.data.vertices) / len(o.data.vertices)
            water.append({"name": o.name, "lines": _boundary_lines(o), "level": level})
    if any(r.get("on_structure") for r in roads):
        notes.append(f"{sum(1 for r in roads if r.get('on_structure'))} road(s) contain bridge spans: cuttings and "
                     "embankments are not checked on them")
    terrain = [o for o in scene.objects if _is_terrain(o)]
    tree = _bvh(terrain)
    top = max([max((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in terrain] or [0.0]) + 50.0
    if tree is None:
        notes.append("no terrain mesh found: cuttings and embankments were not checked")

    def ground(x, y):
        h = _down(tree, x, y, top)
        return None if h is None else h[0].z
    # Bridges: collision of every generated part, and the surface across each end joint.
    parts, profiles = [], []
    surfaces = [o for o in scene.objects if o.type == "MESH" and o.bobbin.role == "NONE" and o.visible_get()]
    surf_tree = _bvh(surfaces)
    for o in scene.objects:
        if o.type != "CURVE" or not o.get(S.BRIDGE):
            continue
        sid = o.get(S.STRUCT_ID, "")
        for part in scene.objects:
            if part.type == "MESH" and str(part.get(S.PART, "")).startswith(f"{sid}|bridge/span"):
                parts.append({"name": part.name, "collision": part.data.bobbin.collision,
                              "at": tuple(part.matrix_world.translation)})
        line = [Vector(p) for p in S.curve_points(o)]
        for label, end, inner in (("start", line[0], line[1]), ("end", line[-1], line[-2])):
            d = (end - inner)
            d.z = 0
            if d.length < 1e-6:
                continue
            d.normalize()
            pts = []
            for k in range(-12, 13):
                q = end + d * (k * 0.5)
                h = _down(surf_tree, q.x, q.y, end.z + 15.0)
                if h is not None:
                    pts.append(tuple(h[0]))
            if len(pts) >= 2:
                profiles.append({"name": f"{o.name} {label} joint", "points": pts})
    return roads, rails, water, (ground if tree is not None else None), profiles, parts, notes


def markers(context, findings):
    """Replace the previous audit markers. Only objects this tool made (empties tagged AUDIT_TAG, role REFERENCE)
    are ever removed, from the collection tagged as the audit's own - never by display name alone."""
    coll = next((c for c in bpy.data.collections if c.get(AUDIT_TAG) is True and c.library is None), None)
    if coll is None:
        coll = bpy.data.collections.new(MARKERS)
        coll[AUDIT_TAG] = True
    if coll.name not in context.scene.collection.children and coll not in context.scene.collection.children_recursive:
        context.scene.collection.children.link(coll)
    for o in list(coll.objects):
        if o.type == "EMPTY" and AUDIT_TAG in o and o.bobbin.role == "REFERENCE":
            bpy.data.objects.remove(o, do_unlink=True)
    size = {"error": 3.0, "warning": 2.0, "info": 1.2}
    shape = {"error": "SPHERE", "warning": "CONE", "info": "PLAIN_AXES"}
    for f in findings:
        e = bpy.data.objects.new(f"{f['severity']}: {f['kind']} - {f['subject']}"[:63], None)
        e.empty_display_type = shape[f["severity"]]
        e.empty_display_size = size[f["severity"]]
        e.location = f["at"]
        e.show_in_front = True
        e.bobbin.role = "REFERENCE"
        e[AUDIT_TAG] = json.dumps(f)
        coll.objects.link(e)
    return coll


class BOBBIN_OT_audit_roads(bpy.types.Operator):
    """Check every road and railway curve, water body and bridge in the scene: gradients, steps, dips, cuttings and
    embankments, crossings (at-grade, level, overpass, footbridge, over water) and their separations, wrong-level
    junctions, gameplay widths and turning radii, bridge collision and approach steps. Findings become markers
    (never published) and a report in the world's source folder"""
    bl_idname = "bobbin.audit_roads"
    bl_label = "Audit Roads"

    def execute(self, context):
        try:
            cfg = config()
            roads, rails, water, ground, profiles, parts, notes = gather(context)
            findings = A.audit(roads, rails, water, ground, cfg, profiles) + A.deck_collision(parts)
        except (ValueError, OSError, KeyError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        markers(context, findings)
        summ = A.summary(findings)
        last.update(findings=findings, summary=summ, notes=notes)
        root = world_dir(context)
        if root:
            out = Path(root) / "source" / "worldbuilder"
            out.mkdir(parents=True, exist_ok=True)
            (out / "road_audit.json").write_text(json.dumps(
                {"version": 1, "roads": len(roads), "rails": len(rails), "water": len(water),
                 "bridge_joints": len(profiles), "notes": notes, "summary": summ, "findings": findings},
                indent=1), encoding="utf-8")
        for n in notes:
            self.report({"WARNING"}, n)
        errors = sum(summ.get("error", {}).values())
        warnings = sum(summ.get("warning", {}).values())
        self.report({"WARNING"} if errors else {"INFO"},
                    f"{len(roads)} roads, {len(rails)} railways, {len(water)} water bodies: {errors} error(s), "
                    f"{warnings} warning(s), {len(findings) - errors - warnings} note(s); markers in '{MARKERS}'")
        return {"FINISHED"}


# ---- ground class patches ---------------------------------------------------------------------------------
def _classes(self, context):
    try:
        names = list(config()["ground_classes"])
    except (OSError, ValueError, KeyError):
        names = []
    return [(n, n.capitalize(), f"{n} ground layer") for n in names] or [("NONE", "(no config)", "")]


def class_material(name, cfg):
    from ..services.scene import ensure_library_material
    spec = cfg["ground_classes"][name]
    mat_name = f"Ground {name}"
    for m in bpy.data.materials:
        if m.get(GROUND) == name and m.library is None:
            return m
    base = ensure_library_material(spec["library"], engine_dir() or None)
    mat = base.copy()
    mat.name = mat_name
    mat.bobbin.library = spec["library"]
    v = spec.get("variation") or {}
    for k in ("macro", "wear", "damp", "detail"):
        setattr(mat.bobbin, "var_" + k, float(v.get(k, 0.0)))
    mat.bobbin.var_scale = float(v.get("scale_m", 12.0))
    mat.bobbin.var_seed = sum(ord(c) for c in name) & 0xFFFF
    mat[GROUND] = name
    return mat


def outline_of(obj):
    """Closed plan outline (world xy) of a curve or a flat mesh (its boundary loop)."""
    from .roads import centreline
    if obj.type == "CURVE":
        pts = [tuple(p[:2]) for p in centreline(obj)]
    elif obj.type == "MESH":
        lines = _boundary_lines(obj)
        if not lines:
            raise ValueError(f"{obj.name}: needs faces (a flat outline)")
        nxt = {}
        for a, b in lines:
            ka, kb = tuple(round(c, 4) for c in a[:2]), tuple(round(c, 4) for c in b[:2])
            nxt.setdefault(ka, []).append(kb)
            nxt.setdefault(kb, []).append(ka)
        start = min(nxt)
        pts, prev, cur = [start], None, start
        while True:
            cand = [c for c in nxt[cur] if c != prev]
            if not cand:
                break
            prev, cur = cur, cand[0]
            if cur == start:
                break
            pts.append(cur)
            if len(pts) > 100000:
                break
    else:
        raise ValueError("Make a closed curve or a flat mesh outline active")
    if len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-4:
        pts = pts[:-1]
    if len(pts) < 3:
        raise ValueError(f"{obj.name}: the outline needs at least 3 points")
    return pts


def build_patch(context, outline_obj, name, cls, resolution=0.5, offset=0.02, patch=None):
    """Project the outline onto the terrain (only the terrain: roads, buildings and other patches are never
    covered by mistake) as a dense triangulated overlay. The terrain is not modified."""
    from mathutils.geometry import delaunay_2d_cdt
    cfg = config()
    if cls not in cfg["ground_classes"]:
        raise ValueError(f"unknown ground class {cls!r}")
    resolution = _clamp(resolution, RESOLUTION_M, 0.5)
    offset = _clamp(offset, OFFSET_M, 0.02)
    if patch is not None:
        spec = patch_spec(patch)
        if spec is None or spec["outline"] != outline_obj.name or _is_terrain(patch):
            patch = None                    # never overwrite an object this outline did not make
    ring = outline_of(outline_obj)
    terrain = [o for o in context.scene.objects if _is_terrain(o)]
    tree = _bvh(terrain)
    if tree is None:
        raise ValueError("no terrain mesh in the scene to put the ground layer on")
    top = max(max((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in terrain) + 50.0
    # Size check before allocating anything: boundary samples plus interior grid points.
    perimeter = sum(math.dist(a, b) for a, b in zip(ring, ring[1:] + ring[:1]))
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    nx, ny = int((max(xs) - min(xs)) / resolution), int((max(ys) - min(ys)) / resolution)
    if perimeter / resolution + len(ring) + (nx + 1) * (ny + 1) > MAX_SAMPLES:
        raise ValueError(f"outline too large for this resolution (over {MAX_SAMPLES:,} samples): split it or coarsen")
    # Boundary resampled at the resolution, plus interior grid points; constrained Delaunay keeps the exact outline.
    bound = []
    for a, b in zip(ring, ring[1:] + ring[:1]):
        n = max(1, int(math.dist(a, b) / resolution))
        bound += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n)]
    inner = [(min(xs) + i * resolution, min(ys) + j * resolution) for j in range(1, ny) for i in range(1, nx)]
    verts2 = [Vector(p) for p in bound + inner]
    nb = len(bound)
    out = delaunay_2d_cdt(verts2, [], [list(range(nb))], 2, 1e-6)    # 2: inside the constraint face only
    v2, faces = out[0], out[2]
    verts, index = [], {}
    for k, p in enumerate(v2):
        h = _down(tree, p.x, p.y, top)
        if h is None:
            continue
        nrm = h[1] if h[1].z >= 0 else -h[1]
        index[k] = len(verts)
        verts.append(tuple(h[0] + nrm.normalized() * offset))
    tris = [tuple(index[k] for k in f) for f in faces if all(k in index for k in f)]
    if not tris:
        raise ValueError("the outline does not lie over the terrain")
    uv_m = float(cfg["ground_classes"][cls].get("uv_m", 2.0))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], tris)
    uvl = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = verts[mesh.loops[li].vertex_index]
            uvl.data[li].uv = (co[0] / uv_m, co[1] / uv_m)
    mesh.update()
    mesh.materials.append(class_material(cls, cfg))
    mesh[ASSET] = new_uuid()
    mesh.bobbin.collision = "none"
    mesh.bobbin.cast_shadow = False
    if patch is None:
        patch = bpy.data.objects.new(name, mesh)
        patch[PLACEMENT] = new_uuid()
        context.scene.collection.objects.link(patch)
    else:
        old, patch.data = patch.data, mesh
        if old.users == 0:
            bpy.data.meshes.remove(old)
    patch[GROUND] = json.dumps({"class": cls, "outline": outline_obj.name, "resolution": resolution, "offset": offset})
    outline_obj[OUTLINE_OF] = patch.name
    outline_obj.bobbin.role = "REFERENCE"          # the outline is authoring data, never published
    outline_obj.hide_render = True
    return patch, len(tris)


class BOBBIN_OT_ground_patch(bpy.types.Operator):
    """Lay a ground layer (paving, cobbles, concrete, tarmac, soil, gravel, grass, industrial) over the terrain inside
    the active closed curve or flat mesh outline. Non-destructive: the terrain is not changed; the layer is its own
    placement that Rebuild Ground Layers re-projects after terrain edits and that can simply be deleted"""
    bl_idname = "bobbin.ground_patch"
    bl_label = "Ground Layer From Outline"
    bl_options = {"REGISTER", "UNDO"}
    ground_class: EnumProperty(name="Ground", items=_classes)
    resolution: FloatProperty(name="Resolution (m)", default=0.5, min=0.1, max=5.0)
    offset: FloatProperty(name="Lift (m)", default=0.02, min=0.002, max=0.2,
                          description="Height above the terrain (avoids depth fighting)")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.active_object
        if obj is None or context.mode != "OBJECT":
            self.report({"ERROR"}, "Make a closed curve or a flat mesh outline active (Object Mode)")
            return {"CANCELLED"}
        ref = obj.get(OUTLINE_OF)
        patch = bpy.data.objects.get(ref) if isinstance(ref, str) else None
        try:
            patch, n = build_patch(context, obj, f"Ground {self.ground_class} - {obj.name}", self.ground_class,
                                   self.resolution, self.offset, patch)
        except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{patch.name}: {n} triangles over the terrain (terrain unchanged)")
        return {"FINISHED"}


class BOBBIN_OT_rebuild_ground_patches(bpy.types.Operator):
    """Re-project every ground layer onto the current terrain (after terrain edits)"""
    bl_idname = "bobbin.rebuild_ground_patches"
    bl_label = "Rebuild Ground Layers"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        done, problems = 0, []
        for patch in [o for o in context.scene.objects if o.get(GROUND) and o.type == "MESH"]:
            spec = patch_spec(patch)
            if spec is None:
                problems.append(f"{patch.name}: invalid ground layer settings (patch kept as it is)")
                continue
            outline = bpy.data.objects.get(spec["outline"])
            if outline is None:
                problems.append(f"{patch.name}: outline {spec['outline']} missing (patch kept as it is)")
                continue
            try:
                build_patch(context, outline, patch.name, spec["class"], spec["resolution"], spec["offset"], patch)
                done += 1
            except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
                problems.append(f"{patch.name}: {exc}")
        for p in problems:
            self.report({"WARNING"}, p)
        self.report({"INFO"}, f"{done} ground layer(s) rebuilt")
        return {"FINISHED"}


classes = (BOBBIN_OT_audit_roads, BOBBIN_OT_ground_patch, BOBBIN_OT_rebuild_ground_patches)
