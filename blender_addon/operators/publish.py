# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish (collection / all), rollback and diagnostics operators."""
import bpy
from bpy.props import EnumProperty, StringProperty

from .. import properties
from ..services import diagnostics, publish, publish_log, tasks
from ..services import world as worldinfo


class _PublishMixin:
    scope: EnumProperty(name="Scope", default="ALL", items=[
        ("ALL", "All", "Every object in the scene"),
        ("COLLECTION", "Collection", "Objects of the chosen world collection"),
        ("SELECTED", "Selected", "Only the selected objects, as a Delta against the active revision "
                                 "(V1.5 Studio edits); pending deletions stay pending")])
    mode: EnumProperty(name="Mode", default="SCENE", items=[
        ("SCENE", "Scene setting", "Use the mode chosen in the Publish panel"),
        ("AUTO", "Auto", ""), ("DELTA", "Delta", ""), ("FULL", "Full snapshot", "")])

    def run(self, context, on_finish=None, on_nothing=None):
        if tasks.busy():
            self.report({"ERROR"}, f"'{tasks.current().title}' is still running")
            return {"CANCELLED"}
        settings = context.scene.bobbin_world
        mode = settings.publish_mode if self.mode == "SCENE" else self.mode
        collection = settings.publish_collection or (context.collection if self.scope == "COLLECTION" else None)
        if self.scope == "COLLECTION" and collection == context.scene.collection:
            collection = None
        try:
            plan = publish.prepare_publish(context, self.scope, collection, mode)
        except publish.PublishError as error:
            publish.record_refusal(context, error.problems, self.scope, mode)
            for p in error.problems[:30]:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        for note in plan["notes"]:
            self.report({"WARNING"}, note)
        if plan.get("nothing"):
            publish._set_last("unchanged", "nothing to publish: the scene matches the active revision",
                              plan["expected"], plan.get("summary"))
            self.report({"INFO"}, "Nothing to publish: the scene matches the active revision")
            if on_nothing is not None:
                on_nothing()
            return {"FINISHED"}
        publish.start_publish(context, plan, on_finish=on_finish)
        self.report({"INFO"}, f"Publishing ({plan['mode'].lower()}, {plan['exported']} mesh export(s)) in the background")
        return {"FINISHED"}


class BOBBIN_OT_publish(_PublishMixin, bpy.types.Operator):
    """Export changed meshes to GLB, write a source manifest or delta packet and run tools/assetc/revision.py
    in the background with the expected parent; a failure leaves the previous revision active"""
    bl_idname = "bobbin.publish"
    bl_label = "Publish"

    def execute(self, context):
        return self.run(context)


class BOBBIN_OT_select_affected(bpy.types.Operator):
    """Select the objects the last publish problem concerns (the failing asset's objects, or the objects using
    the failing material)"""
    bl_idname = "bobbin.select_affected"
    bl_label = "Select Affected"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        names = publish.last.get("objects") or []
        objs = [context.scene.objects[n] for n in names if n in context.scene.objects]
        if not objs:
            self.report({"WARNING"}, "The last publish problem names no object in this scene")
            return {"CANCELLED"}
        for o in context.view_layer.objects:
            o.select_set(False)
        for o in objs:
            try:
                o.select_set(True)
            except RuntimeError:  # hidden / excluded from the view layer
                pass
        context.view_layer.objects.active = objs[0]
        self.report({"INFO"}, f"Selected {len(objs)} object(s): {', '.join(o.name for o in objs[:5])}")
        return {"FINISHED"}


class BOBBIN_OT_copy_publish_report(bpy.types.Operator):
    """Copy a full diagnostic report of the last publish (message, problems, objects, stage timings, compiler
    output tail) to the clipboard"""
    bl_idname = "bobbin.copy_publish_report"
    bl_label = "Copy Report"

    def execute(self, context):
        entry = publish.last.get("entry")
        if not entry:
            self.report({"WARNING"}, "No publish attempt recorded in this session")
            return {"CANCELLED"}
        context.window_manager.clipboard = publish_log.report_text(entry)
        self.report({"INFO"}, "Publish report copied to the clipboard")
        return {"FINISHED"}


class BOBBIN_OT_open_publish_log(bpy.types.Operator):
    """Open the world's publish log folder (publish-log.jsonl and full compiler output of recent publishes)"""
    bl_idname = "bobbin.open_publish_log"
    bl_label = "Open Publish Log"

    def execute(self, context):
        root = worldinfo_root(context)
        if root is None:
            self.report({"ERROR"}, "No world project")
            return {"CANCELLED"}
        folder = publish_log.wb_dir(root)
        folder.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.path_open(filepath=str(folder))
        return {"FINISHED"}


def worldinfo_root(context):
    from pathlib import Path
    from ..properties import world_dir
    d = world_dir(context)
    return Path(d) if d else None


class BOBBIN_OT_rollback(bpy.types.Operator):
    """Select an earlier revision again (revision.py --rollback with the current active revision as expected parent)"""
    bl_idname = "bobbin.rollback"
    bl_label = "Roll Back To Revision"
    digest: StringProperty(name="Revision")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        if tasks.busy():
            self.report({"ERROR"}, f"'{tasks.current().title}' is still running")
            return {"CANCELLED"}
        try:
            publish.start_rollback(context, self.digest)
        except (publish.PublishError, RuntimeError) as error:
            for p in getattr(error, "problems", [str(error)]):
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        return {"FINISHED"}


class BOBBIN_OT_diagnostics(bpy.types.Operator):
    """Report missing/duplicate IDs, unsupported scale, material problems, objects outside the world bounds and
    portal-graph errors (also written to the 'WorldBuilder Diagnostics' text)"""
    bl_idname = "bobbin.diagnostics"
    bl_label = "Run Diagnostics"

    def execute(self, context):
        report = diagnostics.run(context, properties.engine_dir(), properties.world_dir(context))
        diagnostics.write_text(report)
        BOBBIN_OT_diagnostics.last = report.items
        errors = sum(1 for level, _ in report.items if level == "ERROR")
        for level, message in report.items[:40]:
            self.report({level}, message)
        self.report({"ERROR" if errors else "INFO"},
                    f"Diagnostics: {errors} error(s), {sum(1 for l, _ in report.items if l == 'WARNING')} warning(s)")
        return {"FINISHED"}


BOBBIN_OT_diagnostics.last = []

def play_step(task=None):
    """After a publish (or with nothing to publish): start the engine on the active revision. A failed
    publish leaves the engine alone; the Publish panel shows why."""
    if task is not None and getattr(task, "revision", None) is None:
        publish._set_last(publish.last["status"] or "failed",
                          (publish.last["message"] or "publish failed") + "; the engine was not started")
        return None
    try:
        outcome = publish.play(bpy.context)
    except (publish.PublishError, OSError) as error:
        problems = getattr(error, "problems", None) or [str(error)]
        publish._set_last("failed", "not started: " + "; ".join(problems[:3]))
        return None
    if outcome == "running":
        publish.last["message"] += " (the running engine loads it)"
    return outcome


class BOBBIN_OT_publish_and_play(_PublishMixin, bpy.types.Operator):
    """Publish everything that changed, then start Bobbin Mill on the world. If the engine is already
    running it loads the new revision by itself. Nothing starts if the publish finds problems"""
    bl_idname = "bobbin.publish_and_play"
    bl_label = "Publish & Play"

    def execute(self, context):
        result = self.run(context, on_finish=play_step, on_nothing=play_step)
        if result == {"FINISHED"} and not tasks.busy() and publish.last["status"] == "failed":
            self.report({"ERROR"}, publish.last["message"])
            return {"CANCELLED"}
        return result


classes = (BOBBIN_OT_publish, BOBBIN_OT_publish_and_play, BOBBIN_OT_rollback, BOBBIN_OT_diagnostics,
           BOBBIN_OT_select_affected, BOBBIN_OT_copy_publish_report, BOBBIN_OT_open_publish_log)
