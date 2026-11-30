# SPDX-License-Identifier: GPL-3.0-or-later
"""Road tools (V1.2): Road From Curve (editable carriageway + kerbed pavements from a curve centreline) and
Conform Terrain To Roads (grade the selected terrain to the roads with embankments). Generated meshes are
ordinary placements; a generated mesh the user edited is never overwritten on regeneration."""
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

    def execute(self, context):
        curve = context.active_object
        engine = properties.engine_dir()
        params = {"width": self.width, "crossfall": self.crossfall / 100, "kerb": self.kerb, "pavement": self.pavement,
                  "step": self.step}
        try:
            parts, pts = R.road_geometry(centreline(curve), params)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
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
            mv, mf = R.markings(pts, params)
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
        a = R.analyse(pts)
        for w in R.warnings(pts, params):
            self.report({"WARNING"}, f"{curve.name}: {w}")
        for name in kept:
            self.report({"WARNING"}, f"{name} was edited by hand and was kept; the regenerated part was added beside it")
        self.report({"INFO"}, f"{curve.name}: road {len(pts)} sections, max gradient {a['max_gradient'] * 100:.1f} %, "
                              f"tightest bend {a['min_radius']:.0f} m. Conform Terrain To Roads next")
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
