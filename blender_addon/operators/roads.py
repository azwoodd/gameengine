# SPDX-License-Identifier: GPL-3.0-or-later
"""Road tools (V1.2): Road From Curve (editable carriageway + kerbed pavements from a curve centreline) and
Conform Terrain To Roads (grade the selected terrain to the roads with embankments). Generated meshes are
ordinary placements; a generated mesh the user edited is never overwritten on regeneration."""
import json
import math

import bmesh
import bpy
from bpy.props import FloatProperty
from mathutils import Vector

from .. import properties
from ..services import roads as R
from ..services import scene as scenesvc
from ..services.common import new_uuid
from ..services.identity import ASSET, PLACEMENT

SOURCE = "bobbin_road_source"   # generated object -> curve name
PART = "bobbin_road_part"       # road / pavement_left / pavement_right
FP = "bobbin_road_fp"           # mesh fingerprint when generated (edit detection)
PARAMS = "bobbin_road_params"   # on the curve: the cross-section it was built with (for junctions)
JUNCTION = "bobbin_junction"    # generated junction patch -> key
MATERIAL = {"road": "asphalt", "pavement_left": "pavement", "pavement_right": "pavement"}


def _paint_material():
    mat = bpy.data.materials.get("road marking paint")
    if mat is None:
        mat = bpy.data.materials.new("road marking paint")
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (0.85, 0.85, 0.82, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.55
        mat.diffuse_color = (0.85, 0.85, 0.82, 1.0)
    return mat


def centreline(obj):
    """World-space centreline points of the curve's first spline (Bezier or poly)."""
    from mathutils.geometry import interpolate_bezier
    if obj.type != "CURVE" or not obj.data.splines:
        raise ValueError(f"{obj.name}: select a curve (Add > Curve) drawn along the road centre")
    sp = obj.data.splines[0]
    mw = obj.matrix_world
    pts = []
    if sp.type == "BEZIER":
        bps = list(sp.bezier_points)
        segs = list(zip(bps, bps[1:])) + ([(bps[-1], bps[0])] if sp.use_cyclic_u else [])
        for a, b in segs:
            seg = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, 16)
            pts += [mw @ p for p in (seg if not pts else seg[1:])]
    else:
        pts = [mw @ Vector(p.co[:3]) for p in sp.points]
    if len(pts) < 2:
        raise ValueError(f"{obj.name}: the curve needs at least 2 points")
    return [tuple(p) for p in pts]


def road_network(context, extra=None):
    """{curve name: (resampled points, params)} for every curve with generated roads (+ `extra` (curve, params))."""
    net = {}
    names = {o[SOURCE] for o in bpy.data.objects if o.get(SOURCE)}
    for name in names:
        c = bpy.data.objects.get(name)
        if c is None or c.type != "CURVE":
            continue
        params = json.loads(c.get(PARAMS, "{}"))
        try:
            net[name] = (R.road_points(centreline(c), params), params)
        except ValueError:
            continue
    if extra is not None:
        c, params = extra
        net[c.name] = (R.road_points(centreline(c), params), params)
    return net


def junction_exclusions(net, name):
    return [(j["x"], j["y"], j["radius"]) for j in R.junctions(net) if name in j["roads"]]


def build_junction_patches(context, engine):
    """(Re)build one asphalt patch per junction of the road network. Hand-edited patches are kept."""
    net = road_network(context)
    js = R.junctions(net)
    existing = {o[JUNCTION]: o for o in bpy.data.objects if o.get(JUNCTION) and o.type == "MESH"}
    made = 0
    seen = set()
    for j in js:
        key = "+".join(sorted(j["roads"])) + f"@{round(j['x'])},{round(j['y'])}"
        seen.add(key)
        edges = []
        for name in j["roads"]:
            pts, params = net[name]
            p = dict(R.DEFAULTS, **params)
            half = p["width"] / 2
            excl = [(x["x"], x["y"], x["radius"]) for x in js if name in x["roads"]]
            keep = R.segment_keep(pts, excl)
            fr = R.frames(pts)
            for i in range(len(pts)):
                before = i > 0 and keep[i - 1]
                after = i < len(pts) - 1 and keep[i]
                boundary = before != after or (i in (0, len(pts) - 1) and not (before or after))
                q, _, nrm = fr[i]
                if boundary and math.hypot(q[0] - j["x"], q[1] - j["y"]) < j["radius"] + 2 * p["step"]:
                    for off in (half, -half):
                        edges.append((q[0] + nrm[0] * off, q[1] + nrm[1] * off, q[2] - p["crossfall"] * half))
        verts, faces = R.junction_patch(j, edges)
        if not verts:
            continue
        obj = existing.get(key)
        if obj is not None and obj.get(FP) != scenesvc.fingerprint(obj.data):
            continue  # edited by hand: keep
        centre = Vector((j["x"], j["y"], j["z"]))
        bm = bmesh.new()
        vs = [bm.verts.new(Vector(v) - centre) for v in verts]
        for f in faces:
            try:
                bm.faces.new([vs[i] for i in f])
            except ValueError:
                pass
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        uvl = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for loop in f.loops:
                loop[uvl].uv = ((loop.vert.co.x + centre.x) / 4, (loop.vert.co.y + centre.y) / 4)
        if obj is None:
            mesh = bpy.data.meshes.new(f"junction {key}")
            mesh[ASSET] = new_uuid()
            obj = bpy.data.objects.new(f"junction {key}", mesh)
            obj[PLACEMENT] = new_uuid()
            obj[JUNCTION] = key
            first = bpy.data.objects.get(sorted(j["roads"])[0])
            (first.users_collection[0] if first and first.users_collection else context.collection).objects.link(obj)
            mesh.materials.append(scenesvc.ensure_library_material("asphalt", engine))
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.bobbin.collision = "mesh"
        obj.location = centre
        obj[FP] = scenesvc.fingerprint(obj.data)
        made += 1
    for key, obj in existing.items():  # junctions that no longer exist (unedited patches only)
        if key not in seen and obj.get(FP) == scenesvc.fingerprint(obj.data):
            bpy.data.objects.remove(obj)
    return made


def _road_objects(curve_name):
    return [o for o in bpy.data.objects if o.get(SOURCE) == curve_name and o.type == "MESH"]


class BOBBIN_OT_road_from_curve(bpy.types.Operator):
    """Build an editable road (crowned carriageway, kerbs, pavements) along the active curve. Run again after
    moving the curve: unedited road meshes update in place (same IDs); hand-edited ones are kept"""
    bl_idname = "bobbin.road_from_curve"
    bl_label = "Road From Curve"
    bl_options = {"REGISTER", "UNDO"}
    width: FloatProperty(name="Carriageway width", default=R.DEFAULTS["width"], min=2.5, max=40.0, unit="LENGTH")
    crossfall: FloatProperty(name="Crossfall", default=R.DEFAULTS["crossfall"] * 100, min=0.0, max=8.0,
                             description="Camber from the crown to each edge, percent")
    kerb: FloatProperty(name="Kerb height", default=R.DEFAULTS["kerb"], min=0.0, max=0.4, unit="LENGTH")
    pavement: FloatProperty(name="Pavement width", default=R.DEFAULTS["pavement"], min=0.0, max=10.0, unit="LENGTH")
    step: FloatProperty(name="Segment length", default=R.DEFAULTS["step"], min=0.25, max=20.0, unit="LENGTH")
    markings: bpy.props.BoolProperty(name="Road markings", default=True,
                                     description="Dashed centre line and edge lines (no collision)")
    update_neighbours: bpy.props.BoolProperty(name="Update crossing roads", default=True, options={"SKIP_SAVE"},
                                              description="Rebuild roads that cross this one so both leave the junction open")

    def execute(self, context):
        curve = context.active_object
        engine = properties.engine_dir()
        params = {"width": self.width, "crossfall": self.crossfall / 100, "kerb": self.kerb, "pavement": self.pavement,
                  "step": self.step}
        try:
            net = road_network(context, extra=(curve, params))
            excl = junction_exclusions(net, curve.name)
            parts, pts = R.road_geometry(centreline(curve), params, exclusions=excl)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        stored_params = dict(params)
        params = dict(R.DEFAULTS, **params)
        bad = R.problems(pts, params)
        if bad:
            for p in bad:
                self.report({"ERROR"}, f"{curve.name}: {p}")
            return {"CANCELLED"}
        existing = {o.get(PART): o for o in _road_objects(curve.name)}
        kept = []
        collection = curve.users_collection[0] if curve.users_collection else context.collection
        if self.markings:
            mv, mf = R.markings(pts, params, exclusions=excl)
            parts = dict(parts)
            parts["markings"] = (mv, mf, [tuple((0.0, 0.0) for _ in f) for f in mf])
        elif "markings" in existing and existing["markings"].get(FP) == scenesvc.fingerprint(existing["markings"].data):
            bpy.data.objects.remove(existing.pop("markings"))
        for name, (verts, faces, uvs) in parts.items():
            if name != "road" and self.pavement <= 0:
                continue
            bm = bmesh.new()
            vs = [bm.verts.new(v) for v in verts]
            uvl = bm.loops.layers.uv.verify()
            for f, uv in zip(faces, uvs):
                try:
                    face = bm.faces.new([vs[i] for i in f])
                except ValueError:
                    continue
                for loop, c in zip(face.loops, uv):
                    loop[uvl].uv = c
            # n-gon end caps break tangent generation on export: triangulate them
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            centre = Vector(pts[len(pts) // 2])
            for v in bm.verts:
                v.co -= centre
            obj = existing.get(name)
            if obj is not None and obj.get(FP) != scenesvc.fingerprint(obj.data):
                kept.append(obj.name)  # edited by hand: keep it, build the new geometry beside it
                obj = None
            if obj is None:
                mesh = bpy.data.meshes.new(f"{curve.name} {name}")
                mesh[ASSET] = new_uuid()
                obj = bpy.data.objects.new(f"{curve.name} {name}", mesh)
                obj[PLACEMENT] = new_uuid()
                obj[SOURCE] = curve.name
                obj[PART] = name
                collection.objects.link(obj)
                mesh.materials.append(_paint_material() if name == "markings" else scenesvc.ensure_library_material(MATERIAL[name], engine))
            mesh = obj.data
            bm.to_mesh(mesh)
            bm.free()
            mesh.bobbin.collision = "none" if name == "markings" else "mesh"
            mesh.bobbin.cast_shadow = name != "markings"
            obj.location = centre
            obj.rotation_euler = (0, 0, 0)
            obj.scale = (1, 1, 1)
            obj[FP] = scenesvc.fingerprint(mesh)
        curve[PARAMS] = json.dumps(stored_params)
        # Neighbouring roads must leave room for this road's junctions too: rebuild those that cross it
        # (unedited parts only), then the junction patches.
        if self.update_neighbours:
            for other in sorted({n for j in R.junctions(road_network(context)) if curve.name in j["roads"] for n in j["roads"]} - {curve.name}):
                oc = bpy.data.objects.get(other)
                if oc is not None:
                    op = json.loads(oc.get(PARAMS, "{}"))
                    sel = context.view_layer.objects.active
                    context.view_layer.objects.active = oc
                    try:
                        bpy.ops.bobbin.road_from_curve(update_neighbours=False, **{k: (v * 100 if k == "crossfall" else v) for k, v in op.items()})
                    except (RuntimeError, TypeError):
                        pass
                    context.view_layer.objects.active = sel
        junction_count = build_junction_patches(context, engine)
        a = R.analyse(pts)
        for w in R.warnings(pts, params):
            self.report({"WARNING"}, f"{curve.name}: {w}")
        for name in kept:
            self.report({"WARNING"}, f"{name} was edited by hand and was kept; the regenerated part was added beside it")
        self.report({"INFO"}, f"{curve.name}: road {len(pts)} sections, max gradient {a['max_gradient'] * 100:.1f} %, "
                              f"tightest bend {a['min_radius']:.0f} m, {len(excl)} junction(s) "
                              f"({junction_count} patch(es) in the network). Conform Terrain To Roads next")
        return {"FINISHED"}


class BOBBIN_OT_conform_terrain(bpy.types.Operator):
    """Grade the active terrain mesh to every road built from a curve (cut/fill under the road and pavements,
    embankments blending back to the original ground). Undo with Ctrl+Z"""
    bl_idname = "bobbin.conform_terrain"
    bl_label = "Conform Terrain To Roads"
    bl_options = {"REGISTER", "UNDO"}
    embankment: FloatProperty(name="Embankment slope", default=0.5, min=0.1, max=2.0,
                              description="Rise per metre of the cut/fill slopes beside the road (0.5 = 1:2)")

    def execute(self, context):
        terrain = context.active_object
        if terrain is None or terrain.type != "MESH" or terrain.get(SOURCE):
            self.report({"ERROR"}, "Select the terrain mesh (not a road)")
            return {"CANCELLED"}
        curves = sorted({o[SOURCE] for o in bpy.data.objects if o.get(SOURCE)})
        roads = []
        for name in curves:
            c = bpy.data.objects.get(name)
            if c is not None and c.type == "CURVE":
                roads.append(R.resample(centreline(c), R.DEFAULTS["step"]))
        if not roads:
            self.report({"ERROR"}, "No roads: build one with Road From Curve first")
            return {"CANCELLED"}
        mw = terrain.matrix_world
        inv = mw.inverted()
        world = [tuple(mw @ v.co) for v in terrain.data.vertices]
        new_z, worst = R.conform(world, roads, embankment=self.embankment)
        for v, (x, y, _), z in zip(terrain.data.vertices, world, new_z):
            v.co = inv @ Vector((x, y, z))
        terrain.data.update()
        self.report({"INFO"}, f"{terrain.name}: graded to {len(roads)} road(s); largest change {worst:.2f} m")
        return {"FINISHED"}


classes = (BOBBIN_OT_road_from_curve, BOBBIN_OT_conform_terrain)
