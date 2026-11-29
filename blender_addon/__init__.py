# SPDX-License-Identifier: GPL-3.0-or-later
import uuid
import bpy

class BOBBIN_OT_identify(bpy.types.Operator):
    bl_idname = "bobbin.identify"
    bl_label = "Assign Missing IDs"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objects = [o for o in context.selected_objects if o.type == "MESH"]
        if any(o.library or o.data.library for o in objects):
            self.report({"ERROR"}, "Select local editable meshes")
            return {"CANCELLED"}
        owners = {}
        for obj in bpy.data.objects:
            key = obj.get("bobbin_placement_id")
            if key:
                owners.setdefault(key, []).append(obj)
        duplicates = [o.name for o in objects if len(owners.get(o.get("bobbin_placement_id"), [])) > 1]
        if duplicates:
            self.report({"ERROR"}, "Duplicate placement IDs. Clear the copied object's ID before assigning.")
            return {"CANCELLED"}
        for obj in objects:
            if not obj.get("bobbin_placement_id"):
                obj["bobbin_placement_id"] = str(uuid.uuid4())
            if not obj.data.get("bobbin_asset_id"):
                obj.data["bobbin_asset_id"] = str(uuid.uuid4())
        self.report({"INFO"}, f"Identified {len(objects)} mesh placements")
        return {"FINISHED"}

class BOBBIN_PT_project(bpy.types.Panel):
    bl_label = "Bobbin Mill"
    bl_idname = "BOBBIN_PT_project"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "WorldBuilder"

    def draw(self, context):
        self.layout.label(text=f"Selected meshes: {sum(o.type=='MESH' for o in context.selected_objects)}")
        self.layout.operator("bobbin.identify")

classes = (BOBBIN_OT_identify, BOBBIN_PT_project)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
