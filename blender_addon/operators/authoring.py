# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-first authoring (V1.2): new world project, water bodies, water exits, vehicle spawns and the
development test world. Every control here is backed by the publish path (services/scene.gather) and the
runtime (water swimming and vehicle physics), see docs/v1.2/WORLDBUILDER_V1.2.md."""
from pathlib import Path

import bpy
import bmesh
from bpy.props import FloatProperty, StringProperty

from .. import properties
from ..services import authoring
from ..services import scene as scenesvc
from ..services import testworld
from ..services import world as worldinfo
from ..services.common import new_uuid


def _link(context, obj, parent=None):
    collection = context.collection
    if parent is not None and parent.users_collection:
        collection = parent.users_collection[0]
    collection.objects.link(obj)
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


class BOBBIN_OT_new_world(bpy.types.Operator):
    """Create a new, empty Blender-authored world project (world.json, source/, store/) in an empty folder
    and make it this scene's world project"""
    bl_idname = "bobbin.new_world"
    bl_label = "New World Project"
    bl_options = {"REGISTER"}
    directory: StringProperty(subtype="DIR_PATH")
    origin_e: FloatProperty(name="Origin easting", default=0.0,
                            description="British National Grid easting of the world origin (0 for a fictional world)")
    origin_n: FloatProperty(name="Origin northing", default=0.0)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        folder = bpy.path.abspath(self.directory) if self.directory else ""
        if not folder:
            self.report({"ERROR"}, "Choose an empty folder for the new world")
            return {"CANCELLED"}
        try:
            doc = authoring.create_world_project(folder, self.origin_e, self.origin_n)
        except (ValueError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        context.scene.bobbin_world.world_dir = folder
        worldinfo.clear_cache()
        self.report({"INFO"}, f"Created world {doc['id'][:8]} in {folder}; add content, then Publish All")
        return {"FINISHED"}


class BOBBIN_OT_make_water(bpy.types.Operator):
    """Make the selected flat mesh a water body (its outline and height are the water surface), or add a
    10 x 10 m water sheet at the 3D cursor when no mesh is selected"""
    bl_idname = "bobbin.make_water"
    bl_label = "Water Body"
    bl_options = {"REGISTER", "UNDO"}
    depth: FloatProperty(name="Depth", default=1.8, min=0.05, max=1000.0, unit="LENGTH")

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or not obj.select_get():
            mesh = bpy.data.meshes.new("water")
            bm = bmesh.new()
            vs = [bm.verts.new(p) for p in ((-5, -5, 0), (5, -5, 0), (5, 5, 0), (-5, 5, 0))]
            bm.faces.new(vs)
            bm.to_mesh(mesh)
            bm.free()
            obj = bpy.data.objects.new("water", mesh)
            obj.location = context.scene.cursor.location
            _link(context, obj)
        if scenesvc.PLACEMENT in obj:
            del obj[scenesvc.PLACEMENT]  # a water body is a feature, not a rendered placement
        obj.bobbin.role = "WATER"
        obj.bobbin.water_depth = self.depth
        obj[scenesvc.FEATURE_ID] = obj.get(scenesvc.FEATURE_ID) or new_uuid()
        obj.display_type = "WIRE"
        context.view_layer.update()
        try:
            scenesvc.water_feature(obj)
        except ValueError as error:
            self.report({"WARNING"}, f"{obj.name}: {error}")
            return {"FINISHED"}
        self.report({"INFO"}, f"{obj.name} is a water body ({self.depth:.2f} m deep)")
        return {"FINISHED"}


class BOBBIN_OT_add_water_exit(bpy.types.Operator):
    """Add a swim exit at the 3D cursor for the active water body (place it on the bank, at ground height)"""
    bl_idname = "bobbin.add_water_exit"
    bl_label = "Water Exit"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.bobbin.role in {"WATER", "WATER_EXIT"}

    def execute(self, context):
        water = context.active_object
        if water.bobbin.role == "WATER_EXIT":
            water = water.parent
        if water is None or water.bobbin.role != "WATER":
            self.report({"ERROR"}, "Select a water body")
            return {"CANCELLED"}
        ex = bpy.data.objects.new("water exit", None)
        ex.empty_display_type = "SINGLE_ARROW"
        ex.bobbin.role = "WATER_EXIT"
        ex.parent = water
        ex.matrix_parent_inverse = water.matrix_world.inverted()
        ex.location = context.scene.cursor.location
        _link(context, ex, water)
        return {"FINISHED"}


class BOBBIN_OT_add_vehicle(bpy.types.Operator):
    """Add a drivable vehicle at the 3D cursor (heading = the empty's +Y axis; definition from
    data/vehicles or a JSON file)"""
    bl_idname = "bobbin.add_vehicle"
    bl_label = "Vehicle Spawn"
    bl_options = {"REGISTER", "UNDO"}
    definition: StringProperty(name="Definition", default="hatchback")

    def execute(self, context):
        car = bpy.data.objects.new(f"vehicle {Path(self.definition).stem}", None)
        car.empty_display_type = "ARROWS"
        car.empty_display_size = 2.0
        car.location = context.scene.cursor.location
        car.bobbin.role = "VEHICLE"
        car.bobbin.vehicle_definition = self.definition
        car[scenesvc.FEATURE_ID] = new_uuid()
        _link(context, car)
        return {"FINISHED"}


class BOBBIN_OT_create_test_world(bpy.types.Operator):
    """Build the Bobbin Mill development test world (terrain, roads, kerbs, ramp, bridge, pond, building,
    staircase, handling pad, spawn, vehicle) in a new world collection, ready to publish"""
    bl_idname = "bobbin.create_test_world"
    bl_label = "Create Dev Test World"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        engine = properties.engine_dir()
        if not engine or not (Path(engine) / "assets" / "starter_materials.json").is_file():
            self.report({"ERROR"}, "Set the engine location (it provides the starter material library)")
            return {"CANCELLED"}
        try:
            summary = testworld.build(context, engine, scenesvc.ensure_library_material)
        except (ValueError, KeyError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        context.scene.bobbin_world.publish_collection = bpy.data.collections[summary["collection"]]
        self.report({"INFO"}, f"Dev test world: {summary['placements']} placements in '{summary['collection']}'; "
                              "Publish All to send it to the engine")
        return {"FINISHED"}


classes = (BOBBIN_OT_new_world, BOBBIN_OT_make_water, BOBBIN_OT_add_water_exit, BOBBIN_OT_add_vehicle,
           BOBBIN_OT_create_test_world)
