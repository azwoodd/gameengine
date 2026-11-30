# SPDX-License-Identifier: GPL-3.0-or-later
"""Assets, materials, world collections and explicit deletions."""
import bpy
from bpy.props import BoolProperty, EnumProperty

from .. import properties
from ..services import materials as matlib
from ..services import scene as scenesvc
from ..services.common import new_uuid
from ..services.identity import ASSET, PLACEMENT


def _library_items(self, context):
    names = matlib.library_names(properties.engine_dir())
    _library_items.cache = [(n, n.replace("_", " ").title(), f"Starter library material '{n}'") for n in names]
    return _library_items.cache


class BOBBIN_OT_mark_asset(bpy.types.Operator):
    """Mark the selected objects as reusable assets in Blender's Asset Browser (asset IDs are kept)"""
    bl_idname = "bobbin.mark_asset"
    bl_label = "Mark as Reusable Asset"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        count = 0
        for obj in context.selected_objects:
            if obj.type != "MESH":
                continue
            obj.asset_mark()
            if obj.asset_data is not None:
                if obj.data.get(ASSET):
                    obj.asset_data.description = f"Bobbin Mill asset {obj.data[ASSET]}"
                tags = obj.asset_data.tags
                if "bobbin-mill" not in tags:
                    tags.new("bobbin-mill")
            count += 1
        if not count:
            self.report({"ERROR"}, "Select mesh objects to mark as assets")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Marked {count} object(s) as assets")
        return {"FINISHED"}


class BOBBIN_OT_assign_library_material(bpy.types.Operator):
    """Put a starter-library material (assets/starter_materials.json) into the active material slot of the
    selected meshes"""
    bl_idname = "bobbin.assign_library_material"
    bl_label = "Assign Library Material"
    bl_options = {"REGISTER", "UNDO"}
    bl_property = "name"
    name: EnumProperty(name="Material", items=_library_items)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        mat = scenesvc.ensure_library_material(self.name, properties.engine_dir())
        meshes = {o.data for o in context.selected_objects if o.type == "MESH"}
        if not meshes:
            self.report({"ERROR"}, "Select mesh objects")
            return {"CANCELLED"}
        for obj in context.selected_objects:
            if obj.type != "MESH":
                continue
            mesh = obj.data
            if mesh not in meshes:
                continue
            meshes.discard(mesh)
            if not mesh.materials:
                mesh.materials.append(mat)
            else:
                slot = min(obj.active_material_index, len(mesh.materials) - 1)
                mesh.materials[slot] = mat
        self.report({"INFO"}, f"Assigned library material {self.name}")
        return {"FINISHED"}


class BOBBIN_OT_validate_materials(bpy.types.Operator):
    """Check that every used material slot maps to a starter-library material or a valid PBR texture set"""
    bl_idname = "bobbin.validate_materials"
    bl_label = "Validate Materials"

    def execute(self, context):
        names = set(matlib.library_names(properties.engine_dir()))
        meshes = {o.data for o in context.scene.objects if scenesvc.is_placement_candidate(o)}
        problems = []
        for mesh in sorted(meshes, key=lambda m: m.name):
            problems += scenesvc.mesh_material_problems(mesh, names)
        self.problems = problems
        BOBBIN_OT_validate_materials.last = problems
        for p in problems[:30]:
            self.report({"ERROR"}, p)
        if problems:
            self.report({"ERROR"}, f"{len(problems)} material problem(s) in {len(meshes)} meshes")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Materials OK: {len(meshes)} meshes")
        return {"FINISHED"}


BOBBIN_OT_validate_materials.last = []


class BOBBIN_OT_refresh_library_previews(bpy.types.Operator):
    """Show every starter-library material with its real textures in Blender (V1.3). Materials made by V1.2 have
    only a flat colour; their name, library mapping and assignments are kept. A library material whose shader
    nodes already use images (for example edited by hand) is left alone unless Rebuild All is ticked"""
    bl_idname = "bobbin.refresh_library_previews"
    bl_label = "Show Library Textures"
    bl_options = {"REGISTER", "UNDO"}
    rebuild_all: BoolProperty(name="Rebuild All", default=False,
                              description="Also rebuild library materials whose nodes already hold images")

    def execute(self, context):
        engine = properties.engine_dir()
        if not engine:
            self.report({"ERROR"}, "Set the engine location in the add-on preferences first")
            return {"CANCELLED"}
        done = skipped = missing = 0
        for mat in bpy.data.materials:
            name = mat.bobbin.library
            if not name or mat.library is not None:
                continue
            if scenesvc._has_image_nodes(mat) and not self.rebuild_all:
                skipped += 1
                continue
            if scenesvc.build_library_nodes(mat, name, engine):
                done += 1
            else:
                missing += 1
        msg = f"{done} library material(s) now show their textures"
        if skipped:
            msg += f", {skipped} already textured (kept)"
        if missing:
            msg += f", {missing} without texture files (run scripts/fetch_materials.py in the engine folder)"
        self.report({"WARNING"} if missing else {"INFO"}, msg)
        return {"FINISHED"}


class BOBBIN_OT_mark_world_collection(bpy.types.Operator):
    """Give the active collection a world collection UUID so its membership is published"""
    bl_idname = "bobbin.mark_world_collection"
    bl_label = "Make World Collection"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        coll = context.collection
        if coll is None or coll == context.scene.collection:
            self.report({"ERROR"}, "Make a (non-scene) collection active in the Outliner first")
            return {"CANCELLED"}
        if not isinstance(coll.get(scenesvc.COLLECTION_ID), str):
            coll[scenesvc.COLLECTION_ID] = new_uuid()
        context.scene.bobbin_world.publish_collection = coll
        self.report({"INFO"}, f"{coll.name}: world collection {coll[scenesvc.COLLECTION_ID][:8]}")
        return {"FINISHED"}


class BOBBIN_OT_delete_from_world(bpy.types.Operator):
    """Delete the selected published placements/spawns from the world: records an explicit deletion
    (tombstone) published by the next delta, then removes the objects"""
    bl_idname = "bobbin.delete_from_world"
    bl_label = "Delete From World"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        stones = context.scene.bobbin_world.deletions
        removed = 0
        for obj in list(context.selected_objects):
            feature_list = {"SPAWN": "spawns", "WATER": "water", "VEHICLE": "vehicles"}.get(obj.bobbin.role)
            if feature_list and obj.get(scenesvc.FEATURE_ID):
                stone = stones.add()
                stone.target, stone.kind, stone.label = obj[scenesvc.FEATURE_ID], f"feature:{feature_list}", obj.name
                # A vehicle's template parts and a water body's exits go with it.
                for child in list(obj.children_recursive):
                    if child.bobbin.role in scenesvc.VEHICLE_PART_ROLES | {"WATER_EXIT"}:
                        bpy.data.objects.remove(child)
            elif obj.type == "MESH" and obj.get(PLACEMENT):
                stone = stones.add()
                stone.target, stone.kind, stone.label = obj[PLACEMENT], "placement", obj.name
            else:
                continue
            bpy.data.objects.remove(obj)
            removed += 1
        self.report({"INFO"}, f"{removed} object(s) deleted; publish a delta to remove them from the world")
        return {"FINISHED"}


classes = (BOBBIN_OT_mark_asset, BOBBIN_OT_assign_library_material, BOBBIN_OT_validate_materials,
           BOBBIN_OT_refresh_library_previews,
           BOBBIN_OT_mark_world_collection, BOBBIN_OT_delete_from_world)
