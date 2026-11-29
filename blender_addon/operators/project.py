# SPDX-License-Identifier: GPL-3.0-or-later
"""Project setup, task control and engine process operators."""
import bpy
from bpy.props import IntProperty

from .. import properties
from ..services import paths, publish, tasks
from ..services import world as worldinfo


def _report_lines(op, report):
    for level, message in report.items:
        op.report({level if level != "INFO" else "INFO"}, message)


class BOBBIN_OT_check_project(bpy.types.Operator):
    """Validate the engine location, world project folder and GIS Python and report what is missing"""
    bl_idname = "bobbin.check_project"
    bl_label = "Check Project"

    def execute(self, context):
        p = properties.prefs()
        report, _ = paths.engine_report(properties.engine_dir(), p.tools_dir)
        wreport, _ = paths.world_report(properties.world_dir(context))
        report.extend(wreport)
        gis = properties.gis_python()
        g = paths.gis_python_report(gis)
        for level, message in g.items:
            report.warning(message)  # GIS Python only gates chunk generation
        worldinfo.clear_cache()
        lines = report.lines()
        text = bpy.data.texts.get("WorldBuilder Project") or bpy.data.texts.new("WorldBuilder Project")
        text.clear()
        text.write("\n".join(lines) + "\n")
        _report_lines(self, report)
        return {"FINISHED"} if report.ok else {"CANCELLED"}


class BOBBIN_OT_check_gis_python(bpy.types.Operator):
    """Run the external GIS Python in the background and check it can import numpy and shapely"""
    bl_idname = "bobbin.check_gis_python"
    bl_label = "Check GIS Python"

    def execute(self, context):
        python = properties.gis_python()
        report = paths.gis_python_report(python)
        if not report.ok:
            _report_lines(self, report)
            return {"CANCELLED"}
        try:
            publish.start_gis_check(python)
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class BOBBIN_OT_refresh(bpy.types.Operator):
    """Re-read world.json, chunk status and the revision store"""
    bl_idname = "bobbin.refresh"
    bl_label = "Refresh"

    def execute(self, context):
        worldinfo.clear_cache()
        return {"FINISHED"}


class BOBBIN_OT_cancel_task(bpy.types.Operator):
    """Cancel the running WorldBuilder task (publish: cancel file, then terminate; generation: terminate)"""
    bl_idname = "bobbin.cancel_task"
    bl_label = "Cancel"

    def execute(self, context):
        if not tasks.busy():
            self.report({"INFO"}, "Nothing is running")
            return {"CANCELLED"}
        tasks.cancel_current()
        self.report({"INFO"}, f"Cancelling {tasks.current().title}")
        return {"FINISHED"}


class BOBBIN_OT_select_chunk(bpy.types.Operator):
    """Select this chunk for generation and loading"""
    bl_idname = "bobbin.select_chunk"
    bl_label = "Select Chunk"
    i: IntProperty()
    j: IntProperty()

    def execute(self, context):
        settings = context.scene.bobbin_world
        settings.chunk_i, settings.chunk_j = self.i, self.j
        return {"FINISHED"}


class BOBBIN_OT_launch_engine(bpy.types.Operator):
    """Start the runtime on this world; it watches store/active and acknowledges new revisions"""
    bl_idname = "bobbin.launch_engine"
    bl_label = "Launch Engine"

    def execute(self, context):
        try:
            proc = publish.launch_engine(context)
        except (publish.PublishError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Engine started (pid {proc.pid})")
        return {"FINISHED"}


class BOBBIN_OT_stop_engine(bpy.types.Operator):
    """Stop the runtime started by Launch Engine"""
    bl_idname = "bobbin.stop_engine"
    bl_label = "Stop Engine"

    def execute(self, context):
        publish.stop_engine()
        return {"FINISHED"}


classes = (BOBBIN_OT_check_project, BOBBIN_OT_check_gis_python, BOBBIN_OT_refresh, BOBBIN_OT_cancel_task,
           BOBBIN_OT_select_chunk, BOBBIN_OT_launch_engine, BOBBIN_OT_stop_engine)
