# SPDX-License-Identifier: GPL-3.0-or-later
"""Interior authoring: room volumes, portals, doors with hinges, spawns; portal-graph validation and export."""
from pathlib import Path

import bpy
from bpy.props import BoolProperty, FloatProperty
from mathutils import Vector

from .. import properties
from ..services import interiors as interior_records
from ..services import scene as scenesvc
from ..services.common import new_uuid, write_json
from ..services.identity import PLACEMENT


def _shell(context):
    obj = context.active_object
    if obj is None:
        return None
    if obj.bobbin.role in {"ROOM", "PORTAL"}:
        return obj.bobbin.interior_shell
    if obj.type == "MESH" and obj.bobbin.role == "NONE":
        return obj
    return None


def _link(context, obj, near=None):
    collection = (near.users_collection[0] if near is not None and near.users_collection else context.collection)
    collection.objects.link(obj)
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


class BOBBIN_OT_create_room(bpy.types.Operator):
    """Create a room volume for the active shell placement: a box empty at the 3D cursor, or fitted to the
    selected mesh's bounds"""
    bl_idname = "bobbin.create_room"
    bl_label = "Create Room Volume"
    bl_options = {"REGISTER", "UNDO"}
    fit_selected: BoolProperty(name="Fit selected mesh bounds", default=False)
    size: FloatProperty(name="Half size", default=2.0, min=0.05)

    def execute(self, context):
        shell = _shell(context)
        if shell is None or not shell.get(PLACEMENT):
            self.report({"ERROR"}, "Make the shell (a mesh placement with IDs) active first")
            return {"CANCELLED"}
        room = bpy.data.objects.new(f"room {len([o for o in context.scene.objects if o.bobbin.role == 'ROOM']) + 1}", None)
        room.empty_display_type = "CUBE"
        room.empty_display_size = 1.0
        source = [o for o in context.selected_objects if o.type == "MESH" and o != shell]
        if self.fit_selected and source:
            corners = [source[0].matrix_world @ Vector(c) for c in source[0].bound_box]
            lo = Vector([min(c[i] for c in corners) for i in range(3)])
            hi = Vector([max(c[i] for c in corners) for i in range(3)])
            room.location = (lo + hi) / 2
            room.scale = (hi - lo) / 2
        else:
            room.location = context.scene.cursor.location
            room.scale = (self.size, self.size, self.size)
        room.bobbin.role = "ROOM"
        room.bobbin.interior_shell = shell
        room[scenesvc.FEATURE_ID] = new_uuid()
        _link(context, room, shell)
        return {"FINISHED"}


class BOBBIN_OT_create_portal(bpy.types.Operator):
    """Create a portal quad (1 x 2 m, vertical, facing +Y) at the 3D cursor for the active shell; set its
    rooms (or outside), see/walk flags and door in the WorldBuilder Interiors panel"""
    bl_idname = "bobbin.create_portal"
    bl_label = "Create Portal"
    bl_options = {"REGISTER", "UNDO"}
    width: FloatProperty(name="Width", default=1.0, min=0.05)
    height: FloatProperty(name="Height", default=2.0, min=0.05)

    def execute(self, context):
        shell = _shell(context)
        if shell is None or not shell.get(PLACEMENT):
            self.report({"ERROR"}, "Make the shell (a mesh placement with IDs) or one of its rooms active first")
            return {"CANCELLED"}
        mesh = bpy.data.meshes.new("portal")
        w, h = self.width / 2, self.height
        mesh.from_pydata([(-w, 0, 0), (w, 0, 0), (w, 0, h), (-w, 0, h)], [], [(0, 1, 2, 3)])
        mesh.update()
        portal = bpy.data.objects.new("portal", mesh)
        portal.location = context.scene.cursor.location
        portal.bobbin.role = "PORTAL"
        portal.bobbin.interior_shell = shell
        portal[scenesvc.FEATURE_ID] = new_uuid()
        portal.display_type = "WIRE"
        portal.hide_render = True
        _link(context, portal, shell)
        return {"FINISHED"}


class BOBBIN_OT_make_door(bpy.types.Operator):
    """Turn the active mesh placement into a door: adds a hinge empty (child) at its bounding-box min-X edge
    and binds it to the selected portal, if one is also selected"""
    bl_idname = "bobbin.make_door"
    bl_label = "Make Door"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        door = context.active_object
        if door is None or door.type != "MESH" or door.bobbin.role != "NONE" or not door.get(PLACEMENT):
            self.report({"ERROR"}, "Make a mesh placement with IDs active (use Assign Missing IDs first)")
            return {"CANCELLED"}
        portal = next((o for o in context.selected_objects if o.bobbin.role == "PORTAL"), None)
        door.bobbin.is_door = True
        if not door.get(scenesvc.DOOR_ID):
            door[scenesvc.DOOR_ID] = new_uuid()
        if door.bobbin.hinge is None:
            hinge = bpy.data.objects.new(f"{door.name} hinge", None)
            hinge.empty_display_type = "SINGLE_ARROW"
            hinge.empty_display_size = 0.3
            box = [Vector(c) for c in door.bound_box]
            hinge.parent = door
            hinge.location = (min(c.x for c in box), min(c.y for c in box), min(c.z for c in box))
            hinge.bobbin.role = "HINGE"
            for coll in door.users_collection:
                coll.objects.link(hinge)
            door.bobbin.hinge = hinge
        if portal is not None:
            door.bobbin.door_portal = portal
        return {"FINISHED"}


class BOBBIN_OT_create_spawn(bpy.types.Operator):
    """Create a player spawn empty at the 3D cursor (yaw from its +Y axis; 0 = north, counter-clockwise)"""
    bl_idname = "bobbin.create_spawn"
    bl_label = "Create Spawn"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        spawn = bpy.data.objects.new("spawn", None)
        spawn.empty_display_type = "SINGLE_ARROW"
        spawn.location = context.scene.cursor.location
        spawn.rotation_euler = (0, 0, 0)
        spawn.bobbin.role = "SPAWN"
        spawn[scenesvc.FEATURE_ID] = new_uuid()
        _link(context, spawn)
        return {"FINISHED"}


def collect(context):
    problems = []
    ints, doors = scenesvc.interior_features(context.scene, None, problems)
    placements = {o[PLACEMENT] for o in context.scene.objects if o.type == "MESH" and isinstance(o.get(PLACEMENT), str)}
    problems += interior_records.validate(ints, doors, placements)
    return ints, doors, problems


class BOBBIN_OT_validate_interiors(bpy.types.Operator):
    """Validate the portal graph: rooms exist, IDs unique, every room reachable, door-portal binding"""
    bl_idname = "bobbin.validate_interiors"
    bl_label = "Validate Interiors"

    def execute(self, context):
        ints, doors, problems = collect(context)
        BOBBIN_OT_validate_interiors.last = problems
        for p in problems[:30]:
            self.report({"ERROR"}, p)
        if problems:
            return {"CANCELLED"}
        self.report({"INFO"}, f"Portal graph OK: {len(ints)} interior(s), {len(doors)} door(s)")
        return {"FINISHED"}


BOBBIN_OT_validate_interiors.last = []


class BOBBIN_OT_export_interiors(bpy.types.Operator):
    """Write the interiors/doors manifest features (shell-local runtime frame) to
    source/worldbuilder/interiors.json for inspection; publishing includes them automatically"""
    bl_idname = "bobbin.export_interiors"
    bl_label = "Export Interiors JSON"

    def execute(self, context):
        root = properties.world_dir(context)
        if not root:
            self.report({"ERROR"}, "Set the world project folder first")
            return {"CANCELLED"}
        ints, doors, problems = collect(context)
        path = Path(root) / "source" / "worldbuilder" / "interiors.json"
        write_json(path, {"interiors": ints, "doors": doors, "problems": problems})
        BOBBIN_OT_export_interiors.last_path = str(path)
        if problems:
            for p in problems[:30]:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        self.report({"INFO"}, f"Wrote {path}")
        return {"FINISHED"}


classes = (BOBBIN_OT_create_room, BOBBIN_OT_create_portal, BOBBIN_OT_make_door, BOBBIN_OT_create_spawn,
           BOBBIN_OT_validate_interiors, BOBBIN_OT_export_interiors)
