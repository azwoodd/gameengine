# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit Real-World UVs (V1.3, brief §10.3): texture repeats sized in metres from the material, written into the
mesh's UV map so Blender's preview and the published asset match exactly (services/uv_tools.py)."""
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from .. import properties
from ..services import materials as matlib
from ..services import uv_tools as UV

BACKUP = "UVMap (before WorldBuilder fit)"


class BOBBIN_OT_fit_uvs(bpy.types.Operator):
    """Give the selected meshes UVs at real-world scale: one texture repeat per the material's size in metres
    (the starter library's measured size, or the material's Texture size). Box keeps wall textures upright; Align
    uses the active face (sloped roofs). The previous UV map is kept once as a backup"""
    bl_idname = "bobbin.fit_uvs"
    bl_label = "Fit Real-World UVs"
    bl_options = {"REGISTER", "UNDO"}
    mode: EnumProperty(name="Projection", default="BOX", items=[
        ("BOX", "Box", "Each face from its dominant direction; walls upright"),
        ("PLANAR_Z", "Planar (top)", ""), ("PLANAR_X", "Planar (X)", ""), ("PLANAR_Y", "Planar (Y)", ""),
        ("ALIGN", "Align to active face", "u along the active face's first edge")])
    rotation: FloatProperty(name="Rotation", default=0.0, min=-360.0, max=360.0, description="Degrees")
    scale_u: FloatProperty(name="Scale U", default=1.0, min=0.01, max=100.0)
    scale_v: FloatProperty(name="Scale V", default=1.0, min=0.01, max=100.0)
    offset_u: FloatProperty(name="Offset U", default=0.0, min=-100.0, max=100.0, description="In texture repeats")
    offset_v: FloatProperty(name="Offset V", default=0.0, min=-100.0, max=100.0)
    selected_faces: BoolProperty(name="Selected faces only", default=False,
                                 description="Only faces selected in Edit Mode (others keep their UVs)")
    active_material: BoolProperty(name="Active material only", default=False,
                                  description="Only faces using the active material slot")

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"] or \
            ([context.active_object] if context.active_object and context.active_object.type == "MESH" else [])
        if not objs:
            self.report({"ERROR"}, "Select mesh objects")
            return {"CANCELLED"}
        mode_was = context.object.mode if context.object else "OBJECT"
        if mode_was != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        library = matlib.library(properties.engine_dir())
        done = 0
        try:
            for obj in objs:
                done += self._fit(obj, library)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        finally:
            if mode_was != "OBJECT":
                bpy.ops.object.mode_set(mode=mode_was)
        self.report({"INFO"}, f"Fitted real-world UVs on {done} face(s) in {len(objs)} object(s)")
        return {"FINISHED"}

    def _fit(self, obj, library):
        mesh = obj.data
        scale = obj.matrix_world.to_scale()
        if not mesh.uv_layers:
            mesh.uv_layers.new(name="UVMap")
        layer = next((l for l in mesh.uv_layers if l.active_render), mesh.uv_layers[0])
        if BACKUP not in mesh.uv_layers and len(mesh.uv_layers) < 8:
            backup = mesh.uv_layers.new(name=BACKUP, do_init=False)
            for a, b in zip(layer.data, backup.data):
                b.uv = a.uv
            layer.active_render = True  # the fitted map stays the one materials sample
        polys = [p for p in mesh.polygons if (not self.selected_faces or p.select)
                 and (not self.active_material or p.material_index == obj.active_material_index)]
        reference = None
        if self.mode == "ALIGN":
            ref = mesh.polygons[mesh.polygons.active] if mesh.polygons.active is not None else None
            if ref is None:
                raise ValueError(f"{obj.name}: Align needs an active face (select one in Edit Mode)")
            reference = ([tuple(mesh.vertices[i].co[k] * scale[k] for k in range(3)) for i in ref.vertices], tuple(ref.normal))
        for p in polys:
            mat = mesh.materials[p.material_index] if p.material_index < len(mesh.materials) else None
            entry = library.get(mat.bobbin.library) if mat is not None and mat.bobbin.library else None
            tile = UV.tile_size(entry, mat.bobbin.tile_size if mat is not None else None)
            pts = [tuple(mesh.vertices[i].co[k] * scale[k] for k in range(3)) for i in p.vertices]
            mode = "PLANAR" if self.mode.startswith("PLANAR") else self.mode
            uvs = UV.project([(tuple(p.normal), pts)], mode, tile, self.rotation, (self.scale_u, self.scale_v),
                             (self.offset_u, self.offset_v), axis=self.mode[-1], reference=reference)[0]
            for loop_index, uv in zip(p.loop_indices, uvs):
                layer.data[loop_index].uv = uv
        mesh.update()
        return len(polys)


classes = (BOBBIN_OT_fit_uvs,)
