# SPDX-License-Identifier: GPL-3.0-or-later
"""New Geographic Project and Acquire Geographic Data (V1.3, brief §8). The heavy work runs in the external GIS
Python (geo_worker: EA LiDAR, Overture vectors, H0, alignment calibration) as a cancellable background task; then
the existing Generate Chunk / Load Chunk build and import editable terrain tiles."""
import json
from pathlib import Path
import time

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty

from .. import properties
from ..services import geo_project as G
from ..services import jobs, paths, tasks
from ..services import world as worldinfo
from ..services.common import write_json


class BOBBIN_OT_new_geo_project(bpy.types.Operator):
    """Create a real-world project for an area in British National Grid metres (EPSG:27700): world.json and the
    geographic worker configuration. Then run Acquire Geographic Data, then Generate / Load Chunk"""
    bl_idname = "bobbin.new_geo_project"
    bl_label = "New Geographic Project"
    bl_options = {"REGISTER"}
    directory: StringProperty(subtype="DIR_PATH")
    name: StringProperty(name="Name", default="Manchester")
    min_e: FloatProperty(name="Min easting", default=383000.0, precision=1)
    min_n: FloatProperty(name="Min northing", default=397500.0, precision=1)
    max_e: FloatProperty(name="Max easting", default=383500.0, precision=1)
    max_n: FloatProperty(name="Max northing", default=397750.0, precision=1)
    chunk_m: IntProperty(name="Chunk size (m)", default=250, min=50, max=2000)
    cell_m: IntProperty(name="Terrain tile size (m)", default=125, min=25, max=1000)
    spacing: FloatProperty(name="Terrain spacing (m)", default=1.0, min=0.5, max=10.0,
                           description="Distance between terrain vertices (the LiDAR is 1 m)")
    surface: EnumProperty(name="Terrain surface", default="dtm", items=[
        ("dtm", "DTM (bare earth)", "Ground without buildings and trees - for authoring"),
        ("dsm", "DSM (first return)", "Includes buildings and trees - for reference only")])

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        folder = Path(bpy.path.abspath(self.directory)) if self.directory else None
        if folder is None:
            self.report({"ERROR"}, "Choose an empty folder for the new world")
            return {"CANCELLED"}
        try:
            layout = G.plan_area(self.min_e, self.min_n, self.max_e, self.max_n, self.chunk_m, self.cell_m)
            geo = G.geo_record(layout, self.name, self.spacing, self.surface)
            if (folder / "world.json").exists():
                raise ValueError(f"{folder} already holds a world; choose an empty folder")
            if folder.exists() and any(p.name not in {".DS_Store", "Thumbs.db"} for p in folder.iterdir()):
                raise ValueError(f"{folder} is not empty; choose an empty or new folder")
            for sub in ("source", "store"):
                (folder / sub).mkdir(parents=True, exist_ok=True)
            write_json(folder / "world.json", G.world_record(layout))
            write_json(folder / "geo.json", geo)
        except (ValueError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        context.scene.bobbin_world.world_dir = str(folder)
        worldinfo.clear_cache()
        w, h = layout["size_m"]
        self.report({"INFO"}, f"{self.name}: origin {layout['origin_e']} E {layout['origin_n']} N, {len(layout['chunks'])} "
                              f"chunk(s), {layout['tiles']} terrain tile(s) over {w} x {h} m. Next: Acquire Geographic Data")
        return {"FINISHED"}


class BOBBIN_OT_acquire_geo(bpy.types.Operator):
    """Download (or reuse the offline cache of) the EA LiDAR DTM/DSM and Overture vectors for this world, fix its
    vertical datum H0 from the DTM and calibrate the vector alignment - in the external GIS Python, in the
    background. The report lists missing LiDAR cells and the coordinate transformation in use"""
    bl_idname = "bobbin.acquire_geo"
    bl_label = "Acquire Geographic Data"

    def execute(self, context):
        prefs, ereport, info, wreport, world, root = _paths(context)
        problems = [m for level, m in wreport.items if level == "ERROR"]
        if root is None or not (root / "geo.json").is_file():
            problems.append("this world has no geo.json: create it with New Geographic Project")
        if info.get("geo_worker") is None:
            problems.append("engine has no geo_worker/ (set the engine location)")
        python = properties.gis_python()
        problems += [m for level, m in paths.gis_python_report(python).items if level == "ERROR"]
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        if tasks.busy():
            self.report({"ERROR"}, f"'{tasks.current().title}' is still running")
            return {"CANCELLED"}
        # V1.4 (expansion): once chunks exist, the vector alignment is fixed - recalibrating would silently shift
        # newly generated content against the existing chunks. H0 is likewise kept (h0.py writes it only once).
        has_chunks = any((root / "source" / "chunks").glob("c_*_*/chunk.json")) if root else False
        steps = G.acquisition_steps(str(python), info["geo_worker"], root, calibrate=not has_chunks)
        env = jobs.child_env()
        results = {}

        logs = root / "source" / "worldbuilder" / "logs"
        stamp = time.strftime("%Y%m%d-%H%M%S")

        def done(task, job):
            # V1.4: every step's complete output is kept (source/worldbuilder/logs/acquire-<time>-<step>.log)
            try:
                logs.mkdir(parents=True, exist_ok=True)
                (logs / f"acquire-{stamp}-{job.title.split(' ')[0]}.log").write_text(
                    "$ " + " ".join(job.command) + f"\nexit {job.returncode}\n== stdout ==\n" + "\n".join(job.stdout)
                    + "\n== stderr ==\n" + "\n".join(job.stderr) + "\n", encoding="utf-8", newline="\n")
            except OSError:
                pass
            if job.title == "dependencies":
                out = job.last_json() or {}
                if job.state != "done" or not out.get("ok"):
                    bad = [f"{n} {p.get('problem')}" for n, p in (out.get("packages") or {}).items() if not p.get("ok")]
                    task.note("GIS Python is missing packages: " + "; ".join(bad or [job.tail(3)]))
                    if out.get("install"):
                        task.note("Install them with 'Install GIS Packages' (Project panel) or run: " + out["install"])
                    return False
                task.note(f"dependencies OK (Python {out.get('python')}; OSTN15 grid "
                          f"{'installed' if out.get('ostn15') else 'not installed - Helmert fallback'})")
                return True
            if job.state != "done":
                task.note(f"{job.title} failed: {job.tail(4)} (full output in source/worldbuilder/logs; run "
                          "Acquire Geographic Data again to retry - completed downloads are reused)")
                return job.title == "vector alignment"  # calibration is optional (no buildings, no overlap)
            out = job.last_json()
            results[job.title] = out
            if job.title == "vertical datum H0" and out:
                dtm = out.get("products", {}).get("dtm", {})
                t = out.get("transformation", {})
                task.note(f"H0 {out.get('h0_written', out.get('h0_kept'))} m; DTM missing {dtm.get('missing_fraction', '?')}; "
                          f"transformation: {t.get('note', '?')}")
            else:
                task.note(f"{job.title}: done")
            return True

        def finish(task):
            worldinfo.clear_cache()

        factories = [(lambda t, title=title, cmd=cmd: jobs.ProcessJob(title, cmd, env=env, timeout=3600,
                                                                      on_line=jobs.geo_progress))
                     for title, cmd in steps]
        task = tasks.ProcessTask("Acquire geographic data", factories, on_done=done, on_finish=finish)
        if has_chunks:
            task.note("vector alignment kept: the world already has generated chunks")
        tasks.start(task)
        self.report({"INFO"}, "Acquiring LiDAR and vectors in the background (see the task line in the panel)")
        return {"FINISHED"}


def _paths(context):
    from ..services.publish import context_paths
    return context_paths(context)


classes = (BOBBIN_OT_new_geo_project, BOBBIN_OT_acquire_geo)
