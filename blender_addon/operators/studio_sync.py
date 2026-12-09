# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from ..properties import world_dir
from ..services.identity import PLACEMENT, ASSET
from ..services.studio_sync import read_selection

class BOBBIN_OT_select_studio_entity(bpy.types.Operator):
    bl_idname = "bobbin.select_studio_entity"
    bl_label = "Select Studio entity"
    bl_description = "Select the already loaded Blender object matching the current Studio selection; never publishes"
    bl_options = {"REGISTER"}

    def execute(self, context):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "Switch to Object Mode before selecting a Studio entity")
            return {"CANCELLED"}
        root = world_dir(context)
        if not root:
            self.report({"WARNING"}, "Choose the world project first")
            return {"CANCELLED"}
        try:
            packet = read_selection(root)
            matches = [obj for obj in context.view_layer.objects if obj.get(PLACEMENT) == packet["placement"]]
            if len(matches) != 1:
                raise ValueError("Selected entity is unloaded, missing or duplicated; load its chunk and resend")
            obj = matches[0]
            if obj.type != "MESH" or obj.data.get(ASSET) != packet["asset"]:
                raise ValueError("Selected source asset differs from the published revision")
            if not obj.visible_get() or obj.hide_select:
                raise ValueError("Selected entity is hidden or locked")
            # No geometry or publication changes. Do not clear other selections until checks pass.
            for other in context.selected_objects:
                other.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj
            self.report({"INFO"}, "Studio entity selected: " + obj.name)
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

classes = (BOBBIN_OT_select_studio_entity,)
