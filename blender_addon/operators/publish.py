# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish (collection / all), rollback and diagnostics operators."""
import bpy
from bpy.props import EnumProperty, StringProperty

from .. import properties
from ..services import diagnostics, publish, tasks
from ..services import world as worldinfo


class _PublishMixin:
    scope: EnumProperty(name="Scope", default="ALL", items=[
        ("ALL", "All", "Every object in the scene"),
        ("COLLECTION", "Collection", "Objects of the chosen world collection")])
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
            publish._set_last("failed", "not published: " + "; ".join(error.problems[:3]))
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


classes = (BOBBIN_OT_publish, BOBBIN_OT_publish_and_play, BOBBIN_OT_rollback, BOBBIN_OT_diagnostics)
