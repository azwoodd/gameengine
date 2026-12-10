# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from mathutils import Matrix, Quaternion, Vector
from ..properties import world_dir
from ..services.common import new_uuid
from ..services.identity import PLACEMENT, ASSET, local_editable
from ..services.manifest import compile_placement
from ..services.scene import placement_record, scale_problem
from ..services.studio_sync import read_selection, read_selections, read_edits, runtime_close, to_authoring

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
            packets = read_selections(root)
            targets=[]
            for packet in packets:
                matches=[o for o in context.view_layer.objects if o.get(PLACEMENT)==packet["placement"]]
                if len(matches)!=1:
                    raise ValueError("A selected entity is unloaded, missing or duplicated; load its chunk and resend")
                obj=matches[0]
                if obj.type!="MESH" or obj.data.get(ASSET)!=packet["asset"]:
                    raise ValueError("A selected source asset differs from the published revision")
                if not obj.visible_get() or obj.hide_select:
                    raise ValueError("A selected entity is hidden or locked")
                targets.append(obj)
            for other in context.selected_objects:
                other.select_set(False)
            for obj in targets:
                obj.select_set(True)
            context.view_layer.objects.active=targets[-1]
            self.report({"INFO"}, f"{len(targets)} Studio objects selected")
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

def runtime_transform(obj):
    """The object's placement transform as the publisher would compile it (runtime axes)."""
    rec = compile_placement(placement_record(obj), 1.0)
    return {"runtime_m": rec["runtime_m"], "rotation_xyzw": rec["rotation_xyzw"], "scale": rec["scale"]}


class BOBBIN_OT_apply_studio_edits(bpy.types.Operator):
    bl_idname = "bobbin.apply_studio_edits"
    bl_label = "Apply Studio edits"
    bl_description = ("Move the objects Studio edited (store/studio_edits.json) to their staged transforms and select "
                      "them for review; never publishes. Undo with Ctrl+Z")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "Switch to Object Mode before applying Studio edits")
            return {"CANCELLED"}
        root = world_dir(context)
        if not root:
            self.report({"WARNING"}, "Choose the world project first")
            return {"CANCELLED"}
        try:
            packet = read_edits(root)
        except (OSError, ValueError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        # Check every edit before changing anything (all or nothing).
        problems, targets = [], []
        for e in packet["edits"]:
            short = e["placement"][:8]
            matches = [o for o in context.view_layer.objects if o.get(PLACEMENT) == e["placement"]]
            if len(matches) != 1:
                problems.append(f"{short}: placement is unloaded, missing or duplicated in this scene")
                continue
            obj = matches[0]
            if not local_editable(obj) or obj.data.get(ASSET) != e["asset"] or obj.bobbin.role != "NONE":
                problems.append(f"{obj.name}: not the editable published mesh Studio edited")
            elif obj.parent or obj.constraints:
                problems.append(f"{obj.name}: parented or constrained objects are not supported for Studio edits")
            elif not obj.visible_get() or obj.hide_select:
                problems.append(f"{obj.name}: hidden or locked")
            elif scale_problem(obj):
                problems.append(scale_problem(obj))
            elif not runtime_close(runtime_transform(obj), e["before"]):
                problems.append(f"{obj.name}: moved in Blender since the published revision Studio edited "
                                "(publish or undo that change first)")
            else:
                targets.append((obj, e))
        if problems:
            for p in problems:
                print("Studio edits:", p)
            more = f" (+{len(problems) - 3} more, see the console)" if len(problems) > 3 else ""
            self.report({"WARNING"}, "; ".join(problems[:3]) + more)
            return {"CANCELLED"}
        original = {obj.name: obj.matrix_world.copy() for obj, e in targets if e["op"] == "transform"}
        moved, copies = [], []
        try:
            for obj, e in sorted(targets, key=lambda t: t[1]["op"] != "duplicate"):  # copy before anything moves
                if e["op"] == "delete":
                    continue
                if e["op"] == "duplicate":
                    new = obj.copy()                     # shares the mesh, so the same asset; its own placement
                    new[PLACEMENT] = new_uuid()
                    for collection in obj.users_collection:
                        collection.objects.link(new)
                    copies.append((new, e))
                else:
                    moved.append((obj, e))
                    new = obj
                pos, (qx, qy, qz, qw), s = to_authoring(e["after"])
                new.matrix_world = Matrix.LocRotScale(Vector(pos), Quaternion((qw, qx, qy, qz)), Vector((s, s, s)))
            context.view_layer.update()
            wrong = [obj.name for obj, e in moved + copies if not runtime_close(runtime_transform(obj), e["after"])]
            if wrong:
                raise ValueError("transform did not round-trip for " + ", ".join(wrong[:3]))
        except (ValueError, TypeError, RuntimeError) as exc:
            for new, _ in copies:
                bpy.data.objects.remove(new)
            for name, matrix in original.items():
                bpy.data.objects[name].matrix_world = matrix
            self.report({"WARNING"}, f"Studio edits not applied: {exc}")
            return {"CANCELLED"}
        for other in context.selected_objects:
            other.select_set(False)
        deleted = 0
        for obj, e in targets:                           # last: nothing can fail after this (Ctrl+Z restores)
            if e["op"] == "delete":
                stone = context.scene.bobbin_world.deletions.add()
                stone.target, stone.kind, stone.label, stone.approved = e["placement"], "placement", obj.name, True
                bpy.data.objects.remove(obj)
                deleted += 1
        for obj, _ in moved + copies:
            obj.select_set(True)
        if moved or copies:
            context.view_layer.objects.active = (moved + copies)[0][0]
        self.report({"INFO"}, f"Studio edits applied from revision {packet['revision'][:12]}: {len(moved)} moved, "
                              f"{len(copies)} copied, {deleted} deleted. Review, then Publish Selected (Delta).")
        return {"FINISHED"}


class BOBBIN_OT_mcp_inbox(bpy.types.Operator):
    """Turn the engine MCP inbox on or off for this Blender session (off by default, never saved): while on, the local
    BobbinMill MCP bridge may ask WorldBuilder to apply Studio edits, validate, Publish Selected, roll back or open
    an isolated session - the same operators as these buttons, nothing else"""
    bl_idname = "bobbin.mcp_inbox"
    bl_label = "Accept Engine MCP Requests"

    def execute(self, context):
        from ..services import mcp_inbox
        mcp_inbox.enable(not mcp_inbox.state["on"])
        self.report({"INFO"}, "Engine MCP requests: " + ("accepted" if mcp_inbox.state["on"] else "off"))
        return {"FINISHED"}


classes = (BOBBIN_OT_select_studio_entity, BOBBIN_OT_apply_studio_edits, BOBBIN_OT_mcp_inbox)
