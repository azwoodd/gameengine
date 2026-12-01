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
            publish.start_gis_check(python, properties.engine_dir())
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


class BOBBIN_OT_install_gis_packages(bpy.types.Operator):
    """Install or upgrade the packages the geographic worker needs into the external GIS Python with pip, after
    showing you the exact command. Nothing is installed without your confirmation"""
    bl_idname = "bobbin.install_gis_packages"
    bl_label = "Install GIS Packages"
    command_text: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        import json
        import subprocess
        from ..services import jobs
        python = properties.gis_python()
        if not paths.gis_python_report(python).ok:
            self.report({"ERROR"}, "Set the GIS Python in the add-on preferences first")
            return {"CANCELLED"}
        try:
            proc = subprocess.run(paths.gis_python_command(python, properties.engine_dir()), capture_output=True,
                                  timeout=120, env=jobs.child_env())
            report = json.loads(proc.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as error:
            self.report({"ERROR"}, f"could not check the GIS Python: {error}")
            return {"CANCELLED"}
        if not report.get("install"):
            self.report({"INFO"}, "Every package the geographic worker needs is already installed")
            return {"CANCELLED"}
        self.command_text = report["install"]
        return context.window_manager.invoke_props_dialog(self, width=640)

    def draw(self, context):
        col = self.layout.column()
        col.label(text="This runs in your GIS Python (internet access needed):")
        for k in range(0, len(self.command_text), 90):
            col.label(text=self.command_text[k:k + 90])
        col.label(text="Press OK to install, or press Esc to cancel.")

    def execute(self, context):
        import shlex
        from ..services import jobs, tasks
        python = properties.gis_python()
        args = [python, "-m", "pip", "install", "--upgrade"] + [a for a in shlex.split(self.command_text)
                                                                 if a.startswith(("numpy", "shapely", "pyproj",
                                                                                  "rasterio", "requests", "pyarrow"))]
        if len(args) <= 5:
            self.report({"ERROR"}, "nothing to install")
            return {"CANCELLED"}

        def done(task, job):
            task.note("pip finished - run Check GIS Python" if job.state == "done" else f"pip failed: {job.tail(6)}")
            return True
        tasks.start(tasks.ProcessTask("Install GIS packages", [lambda t: jobs.ProcessJob(
            "pip", args, env=jobs.child_env(), timeout=1800)], on_done=done))
        self.report({"INFO"}, "Installing in the background: " + " ".join(args[5:]))
        return {"FINISHED"}


classes = (BOBBIN_OT_check_project, BOBBIN_OT_check_gis_python, BOBBIN_OT_install_gis_packages, BOBBIN_OT_refresh, BOBBIN_OT_cancel_task,
           BOBBIN_OT_select_chunk, BOBBIN_OT_launch_engine, BOBBIN_OT_stop_engine)
