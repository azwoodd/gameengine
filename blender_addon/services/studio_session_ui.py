# SPDX-License-Identifier: GPL-3.0-or-later
"""Tools inside an isolated Studio edit session. Registers only what editing a building needs (WorldBuilder's data
properties, Assign Window material, a small panel): there is deliberately no way to publish from a session."""
import bpy

from .. import properties
from ..operators.material_browser import BOBBIN_OT_assign_window_material
from .studio_sessions import EDITABLE_NAME, MEMBER

MODE = "studio_material_mode"


def parts(scene):
    return [o for o in scene.objects if o.type == "MESH" and (o.get(MEMBER) or o.name == EDITABLE_NAME)]


class BOBBIN_OT_session_parts(bpy.types.Operator):
    """Select every editable part of this session"""
    bl_idname = "bobbin.session_parts"
    bl_label = "Select all parts"

    def execute(self, context):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for obj in context.selected_objects:
            obj.select_set(False)
        found = parts(context.scene)
        for obj in found:
            obj.select_set(True)
        if found:
            context.view_layer.objects.active = found[0]
        return {"FINISHED"}


class BOBBIN_OT_session_save(bpy.types.Operator):
    """Save the session. Then, in your WorldBuilder Blender, choose Import Studio edit as preview"""
    bl_idname = "bobbin.session_save"
    bl_label = "Save for return"

    def execute(self, context):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.wm.save_mainfile()
        self.report({"INFO"}, "Saved. In WorldBuilder: Import Studio edit as preview")
        return {"FINISHED"}


class BOBBIN_PT_session(bpy.types.Panel):
    bl_label = "Studio session"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Bobbin Mill"

    def draw(self, context):
        layout = self.layout
        editable = context.scene.get(MODE) == "edit"
        layout.label(text=f"{len(parts(context.scene))} part(s) from Studio")
        layout.label(text="Materials: editable" if editable else "Materials: locked")
        if not editable:
            layout.label(text="Reopen with Allow material editing")
        layout.operator("bobbin.session_parts", icon="RESTRICT_SELECT_OFF")
        column = layout.column()
        column.enabled = editable
        column.operator("bobbin.assign_window_material", icon="MOD_LATTICE")
        material = context.object.active_material if context.object is not None else None
        if editable and material is not None and material.bobbin.window:
            box = layout.box()
            box.label(text=material.name, icon="MATERIAL")
            names = (("window_curve", "window_projection", "window_columns", "window_rows")
                     if material.bobbin.window_picture else
                     ("window_type", "window_width", "window_height", "window_depth"))
            for name in names + ("window_mapping", "window_lit", "window_seed"):
                box.prop(material.bobbin, name)
        layout.operator("bobbin.session_save", icon="FILE_TICK")
        layout.label(text="Keep every part; join new geometry into one")


CLASSES = (BOBBIN_OT_assign_window_material, BOBBIN_OT_session_parts, BOBBIN_OT_session_save, BOBBIN_PT_session)


def register(material_mode):
    if not hasattr(bpy.types.Material, "bobbin"):
        properties.register()
    for cls in CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.context.scene[MODE] = material_mode
