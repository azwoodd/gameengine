# SPDX-License-Identifier: GPL-3.0-or-later
import uuid
import bpy

PLACEMENT = "bobbin_placement_id"
ASSET = "bobbin_asset_id"


def owners(blocks, field):
    result = {}
    for block in blocks:
        value = block.get(field)
        if isinstance(value, str):
            result.setdefault(value, []).append(block)
    return result


def local_editable(obj):
    return (obj.type == "MESH" and obj.library is None and obj.data.library is None
            and obj.override_library is None and obj.data.override_library is None)


def valid_id(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def identity_error(objects):
    placements = owners(bpy.data.objects, PLACEMENT)
    assets = owners(bpy.data.meshes, ASSET)
    for obj in objects:
        if not local_editable(obj):
            return "Use local editable mesh data; create a local copy of linked or overridden data first."
        for block, field in ((obj, PLACEMENT), (obj.data, ASSET)):
            if field in block and not valid_id(block[field]):
                return f"{block.name}: invalid {field}. Repair the custom property before publishing."
        placement = obj.get(PLACEMENT)
        asset = obj.data.get(ASSET)
        if placement in assets or asset in placements:
            return f"{obj.name}: asset and placement UUIDs must be distinct."
        if len(placements.get(placement, [])) > 1:
            return f"{obj.name}: select just the copied object and use Identify Copied Placement."
        if len(assets.get(asset, [])) > 1:
            return f"{obj.data.name}: distinct meshes share an asset ID. Select the variant and use Make Unique."
    return None


class BOBBIN_OT_identify(bpy.types.Operator):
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


class BOBBIN_PT_project(bpy.types.Panel):
    bl_label = "Bobbin Mill"
    bl_idname = "BOBBIN_PT_project"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "WorldBuilder"

    def draw(self, context):
        self.layout.label(text=f"Selected meshes: {sum(o.type=='MESH' for o in context.selected_objects)}")
        self.layout.operator("bobbin.identify")
        self.layout.operator("bobbin.copied_placement")
        self.layout.operator("bobbin.make_unique")

classes = (BOBBIN_OT_identify, BOBBIN_OT_copied_placement, BOBBIN_OT_make_unique, BOBBIN_PT_project)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
