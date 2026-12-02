# SPDX-License-Identifier: GPL-3.0-or-later
"""Project Decal (V1.4): mesh decals projected onto the selected surfaces at the 3D cursor."""
import json

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from ..services import decals as D
from ..services.common import new_uuid
from ..services.identity import ASSET, PLACEMENT

DECAL = "bobbin_decal"     # JSON parameters on the decal object (Re-project uses them)


def _materials(self, context):
    items = [(m.name, m.name, "") for m in bpy.data.materials if m.library is None and not m.is_grease_pencil]
    return items or [("NONE", "(no materials)", "")]


def _bvh(context, targets):
    depsgraph = context.evaluated_depsgraph_get()
    verts, polys = [], []
    for o in targets:
        ev = o.evaluated_get(depsgraph)
        me = ev.to_mesh()
        mw = o.matrix_world
        base = len(verts)
        verts += [mw @ v.co for v in me.vertices]
        polys += [[base + i for i in p.vertices] for p in me.polygons]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys) if polys else None


def build_decal(context, name, centre, params, material, targets, obj=None):
    """Create (or update `obj`) a decal mesh projected onto `targets`. Returns (object, dropped cells)."""
    tree = _bvh(context, targets)
    if tree is None:
        raise ValueError("select the surface mesh(es) to put the decal on")
    top = max(max((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in targets) + 10.0

    def cast(x, y):
        hit = tree.ray_cast(Vector((x, y, top)), Vector((0, 0, -1)), 1000.0)
        if hit[0] is None:
            return None
        n = hit[1] if hit[1].z >= 0 else -hit[1]
        return (tuple(hit[0]), tuple(n))
    verts, faces, uvs, dropped = D.project(centre, params, cast)
    if not faces:
        raise ValueError("the decal does not land on the selected surfaces")
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uvl = mesh.uv_layers.new(name="UVMap")
    for poly, corner in zip(mesh.polygons, uvs):
        for li, c in zip(poly.loop_indices, corner):
            uvl.data[li].uv = c
    mesh.materials.append(material)
    mesh[ASSET] = new_uuid()
    mesh.bobbin.collision = "none"
    mesh.bobbin.cast_shadow = False
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        obj[PLACEMENT] = new_uuid()
        context.collection.objects.link(obj)
    else:
        old, obj.data = obj.data, mesh
        if old.users == 0:
            bpy.data.meshes.remove(old)
    obj.matrix_world = obj.matrix_world.Identity(4)
    obj[DECAL] = json.dumps(dict(params, centre=list(centre), targets=[o.name for o in targets]))
    if material.bobbin.alpha == "opaque":
        material.bobbin.alpha = "blend"            # decals need alpha (opaque would hide the surface)
    return obj, dropped


class BOBBIN_OT_decal(bpy.types.Operator):
    """Project a decal (oil stain, repair patch, manhole, road wear, sign on a wall...) onto the selected surfaces at
    the 3D cursor: it follows road crowns, kerbs and slopes, floats a few millimetres above them, leaves gaps where
    it would bridge a step, has no collision and casts no shadow. Use a material with alpha (Blend or Mask)"""
    bl_idname = "bobbin.decal"
    bl_label = "Project Decal"
    bl_options = {"REGISTER", "UNDO"}
    material: EnumProperty(name="Material", items=_materials)
    size_x: FloatProperty(name="Width (m)", default=D.DEFAULTS["size_x"], min=0.05, max=50.0)
    size_y: FloatProperty(name="Length (m)", default=D.DEFAULTS["size_y"], min=0.05, max=50.0)
    rotation: FloatProperty(name="Rotation (deg)", default=0.0, min=-360.0, max=360.0)
    offset: FloatProperty(name="Lift (m)", default=D.DEFAULTS["offset"], min=0.001, max=0.1, precision=3,
                          description="Height above the surface (avoids flicker; a few millimetres)")
    divisions: IntProperty(name="Divisions", default=D.DEFAULTS["divisions"], min=1, max=64,
                           description="Grid cells per side: more follow curved or uneven surfaces more closely")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=380)

    def execute(self, context):
        targets = [o for o in context.selected_objects if o.type == "MESH" and not o.get(DECAL)]
        mat = bpy.data.materials.get(self.material)
        if mat is None:
            self.report({"ERROR"}, "Choose a material for the decal (one with alpha: Blend or Mask)")
            return {"CANCELLED"}
        params = {"size_x": self.size_x, "size_y": self.size_y, "rotation_deg": self.rotation, "offset": self.offset,
                  "divisions": self.divisions}
        try:
            obj, dropped = build_decal(context, f"decal {mat.name}", tuple(context.scene.cursor.location), params,
                                       mat, targets)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{obj.name}: {len(obj.data.polygons)} cells on {len(targets)} surface(s)"
                              + (f", {dropped} left out (off the surface or across a step)" if dropped else ""))
        return {"FINISHED"}


class BOBBIN_OT_decal_reproject(bpy.types.Operator):
    """Re-project the selected decals onto their surfaces (after the surface or the decal's position changed:
    move the 3D cursor to the new centre first, or leave it to keep the decal where it is)"""
    bl_idname = "bobbin.decal_reproject"
    bl_label = "Re-project Decals"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        done = 0
        for obj in [o for o in context.selected_objects if o.get(DECAL)]:
            prm = json.loads(obj[DECAL])
            targets = [bpy.data.objects[n] for n in prm.pop("targets", []) if n in bpy.data.objects]
            centre = tuple(prm.pop("centre"))
            try:
                build_decal(context, obj.name, centre, prm, obj.data.materials[0], targets, obj)
                done += 1
            except ValueError as error:
                self.report({"WARNING"}, f"{obj.name}: {error}")
        self.report({"INFO"}, f"{done} decal(s) re-projected")
        return {"FINISHED"}


classes = (BOBBIN_OT_decal, BOBBIN_OT_decal_reproject)
