# SPDX-License-Identifier: GPL-3.0-or-later
"""Starter v0.2 identity operators, behaviour unchanged (tests/blender_smoke.py)."""
import uuid
import bpy

from ..services.identity import ASSET, PLACEMENT, identity_error, local_editable, owners, valid_id


class BOBBIN_OT_identify(bpy.types.Operator):
    """Assign missing placement UUIDs (objects) and asset UUIDs (shared mesh data) to the selected meshes"""
    bl_idname = "bobbin.identify"
    bl_label = "Assign Missing IDs"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objects = [o for o in context.selected_objects if o.type == "MESH"]
        error = identity_error(objects)
        if error:
            self.report({"ERROR"}, error)
            return {"CANCELLED"}
        for obj in objects:
            if PLACEMENT not in obj:
                obj[PLACEMENT] = str(uuid.uuid4())
            if ASSET not in obj.data:
                obj.data[ASSET] = str(uuid.uuid4())
        self.report({"INFO"}, f"Identified {len(objects)} mesh placements")
        return {"FINISHED"}


class BOBBIN_OT_copied_placement(bpy.types.Operator):
    """Give the single selected copied object a fresh placement UUID"""
    bl_idname = "bobbin.copied_placement"
    bl_label = "Identify Copied Placement"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if not obj or list(context.selected_objects) != [obj] or not local_editable(obj):
            self.report({"ERROR"}, "Select a single local copied placement.")
            return {"CANCELLED"}
        value = obj.get(PLACEMENT)
        if not valid_id(value) or len(owners(bpy.data.objects, PLACEMENT).get(value, [])) < 2:
            self.report({"ERROR"}, "This object does not carry a duplicate placement UUID.")
            return {"CANCELLED"}
        obj[PLACEMENT] = str(uuid.uuid4())
        return {"FINISHED"}


class BOBBIN_OT_make_unique(bpy.types.Operator):
    """Fork the selected placement's mesh into a new asset with a new asset UUID"""
    bl_idname = "bobbin.make_unique"
    bl_label = "Make Unique"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if not obj or list(context.selected_objects) != [obj] or not local_editable(obj):
            self.report({"ERROR"}, "Select a single local editable mesh placement.")
            return {"CANCELLED"}
        placement = obj.get(PLACEMENT)
        if not valid_id(placement) or len(owners(bpy.data.objects, PLACEMENT)[placement]) != 1:
            self.report({"ERROR"}, "Assign or repair the placement UUID first.")
            return {"CANCELLED"}
        old = obj.data
        asset = old.get(ASSET)
        if not valid_id(asset):
            self.report({"ERROR"}, "Assign or repair the source mesh UUID first.")
            return {"CANCELLED"}
        # Explicitly identifying an existing, independently copied mesh avoids
        # leaving an orphan with the same UUID as its source.
        duplicate = len(owners(bpy.data.meshes, ASSET)[asset]) > 1
        if duplicate and old.users > 1:
            self.report({"ERROR"}, "The conflicting mesh has multiple users. Resolve its asset ID on the intended source datablock first.")
            return {"CANCELLED"}
        if not duplicate:
            obj.data = old.copy()
        obj.data[ASSET] = str(uuid.uuid4())
        return {"FINISHED"}


classes = (BOBBIN_OT_identify, BOBBIN_OT_copied_placement, BOBBIN_OT_make_unique)
