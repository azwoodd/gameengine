# SPDX-License-Identifier: GPL-3.0-or-later
"""Chunk manager operators (V1.4 brief §9-§12): selection, batch generation with pause/cancel/retry/resume,
selective loading and unloading (parking edits), overview, reference lines and world expansion.
Logic: services/chunk_manager.py (pure) and services/large_world.py (Blender)."""
import json
import shutil
import time
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty

from .. import properties
from ..services import chunk_manager as CM
from ..services import large_world as LW
from ..services import jobs, paths, publish, tasks
from ..services import scene as scenesvc
from ..services import world as worldinfo
from ..services.common import read_json


# ---- selection ---------------------------------------------------------------------------------------------
def selection(context):
    out = []
    for part in (context.scene.bobbin_world.chunk_selection or "").split(";"):
        try:
            i, j = (int(v) for v in part.split(","))
        except ValueError:
            continue
        if (i, j) not in out:
            out.append((i, j))
    return out


def set_selection(context, keys):
    s = context.scene.bobbin_world
    s.chunk_selection = ";".join(f"{i},{j}" for i, j in keys)
    if keys:
        s.chunk_i, s.chunk_j = keys[-1]


def world_context(context):
    root = properties.world_dir(context)
    report, world = paths.world_report(root)
    if not report.ok or world is None:
        return None, None, None, report.lines()
    root = Path(root)
    geo = read_json(root / "geo.json") or {}
    return root, world, geo, []


def manager_rows(context, root, world, geo, detailed=True):
    """Chunk manager rows for the panel and the operators."""
    disk = worldinfo.chunks(str(root))
    st = LW.scene_state(context.scene, root, detailed=detailed)
    active = worldinfo.active(str(root))
    index = worldinfo.read_index(str(root), active) if active != "none" else None
    keys = {(c["i"], c["j"]) for c in disk}
    published = LW.published_chunks(world["id"], index, keys)
    batch = CM.load_batch(root)
    current = tasks.current()
    generating = getattr(current, "current", None) if isinstance(current, LW.BatchTask) and current.running else None
    failed = (batch or {}).get("failed", {})
    rows = CM.rows(world, geo, disk, loaded=st["loaded"], modified=st["modified"], published=published,
                   generating=generating, failed=failed, extra=selection(context))
    return rows, st, batch


class BOBBIN_OT_chunk_pick(bpy.types.Operator):
    """Select this chunk (Shift: add to / remove from the selection)"""
    bl_idname = "bobbin.chunk_pick"
    bl_label = "Pick Chunk"
    i: IntProperty()
    j: IntProperty()
    extend: BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        keys = selection(context)
        key = (self.i, self.j)
        if self.extend:
            keys = [k for k in keys if k != key] if key in keys else keys + [key]
        else:
            keys = [key]
        set_selection(context, keys)
        return {"FINISHED"}


class BOBBIN_OT_chunk_select(bpy.types.Operator):
    """Select chunks: the rectangle I/J from-to, every acquired chunk not generated yet, or nothing"""
    bl_idname = "bobbin.chunk_select"
    bl_label = "Select Chunks"
    what: EnumProperty(items=[("RECT", "Rectangle", ""), ("MISSING", "All missing", ""),
                              ("LOADED", "Loaded", ""), ("NONE", "None", "")])

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        s = context.scene.bobbin_world
        if self.what == "RECT":
            try:
                keys = CM.rect(s.range_i0, s.range_j0, s.range_i1, s.range_j1)
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
        elif self.what == "MISSING":
            rows, _, _ = manager_rows(context, root, world, geo, detailed=False)
            keys = CM.missing(rows)
        elif self.what == "LOADED":
            keys = sorted(LW.chunk_collections(context.scene), key=lambda k: (k[1], k[0]))
        else:
            keys = []
        set_selection(context, keys)
        self.report({"INFO"}, f"{len(keys)} chunk(s) selected")
        return {"FINISHED"}


# ---- batch generation --------------------------------------------------------------------------------------
def _start_batch(op, context, root, world, batch):
    from ..properties import gis_python
    prefs, ereport, info, wreport, _w, _r = publish.context_paths(context)
    problems = [m for level, m in wreport.items if level == "ERROR"]
    if info.get("geo_worker") is None:
        problems.append("engine has no geo_worker/ (set the engine location in the add-on preferences)")
    python = gis_python()
    problems += [m for level, m in paths.gis_python_report(python).items if level == "ERROR"]
    from ..services import geo_project
    problems += geo_project.readiness(root)
    if tasks.busy():
        problems.append(f"'{tasks.current().title}' is still running")
    if problems:
        for p in problems:
            op.report({"ERROR"}, p)
        return {"CANCELLED"}
    generate, assemble = LW.worker_commands(str(python), info["geo_worker"], root, batch["mode"],
                                            force=batch.get("force", False), offline=prefs.offline)
    task = LW.BatchTask(root, batch, generate, assemble, jobs.child_env())
    tasks.start(task)
    seconds, nbytes = CM.estimate(task.total, batch.get("timings"),
                                  LW.chunk_disk_sizes(root, [(c["i"], c["j"]) for c in worldinfo.chunks(str(root))
                                                             if c["status"] == "complete"][:12]))
    op.report({"INFO"}, f"Generating {task.total} chunk(s) one at a time in the background "
                        f"({CM.describe_estimate(seconds, nbytes)})")
    return {"FINISHED"}


class BOBBIN_OT_batch_generate(bpy.types.Operator):
    """Generate the selected chunks (or all acquired chunks not generated yet) one at a time in the background,
    then assemble once. Completed chunks are skipped; regenerating them needs Regenerate and a confirmation"""
    bl_idname = "bobbin.batch_generate"
    bl_label = "Generate Chunks"
    target: EnumProperty(items=[("SELECTION", "Selected", ""), ("MISSING", "All missing", "")], default="SELECTION")
    regenerate: BoolProperty(name="Regenerate completed chunks", default=False,
                             description="Replace completed chunks (locked records are kept; chunks loaded with "
                                         "unpublished edits are never regenerated)")

    def invoke(self, context, event):
        if self.regenerate:
            return context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        rows, _st, batch = manager_rows(context, root, world, geo)
        if CM.resumable(batch) and tasks.busy() is False and batch.get("status") != "failed":
            self.report({"WARNING"}, "An unfinished batch exists: Resume it, or Discard it first")
            return {"CANCELLED"}
        targets = CM.missing(rows) if self.target == "MISSING" else selection(context)
        queue, skipped = CM.plan_batch(targets, rows, force=self.regenerate)
        for key, why in list(skipped.items())[:6]:
            self.report({"WARNING"}, f"c_{key[0]}_{key[1]}: {why}")
        if not queue:
            self.report({"ERROR"}, "Nothing to generate" + (f" ({len(skipped)} skipped)" if skipped else ""))
            return {"CANCELLED"}
        batch = CM.new_batch(queue, context.scene.bobbin_world.generation_mode, force=self.regenerate)
        batch["skipped"] = {f"{k[0]},{k[1]}": v for k, v in skipped.items()}
        return _start_batch(self, context, root, world, batch)


class BOBBIN_OT_batch_control(bpy.types.Operator):
    """Pause (after the current chunk), cancel (now), resume or retry the failed chunks of the batch, or discard
    an unfinished batch record"""
    bl_idname = "bobbin.batch_control"
    bl_label = "Batch"
    action: EnumProperty(items=[("PAUSE", "Pause", ""), ("CANCEL", "Cancel", ""), ("RESUME", "Resume", ""),
                                ("RETRY", "Retry failed", ""), ("DISCARD", "Discard", "")])

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        current = tasks.current()
        running = isinstance(current, LW.BatchTask) and current.running
        if self.action == "PAUSE":
            if not running:
                self.report({"ERROR"}, "No batch is running")
                return {"CANCELLED"}
            current.request_pause()
            return {"FINISHED"}
        if self.action == "CANCEL":
            if not running:
                self.report({"ERROR"}, "No batch is running")
                return {"CANCELLED"}
            current.cancel()
            return {"FINISHED"}
        if running:
            self.report({"ERROR"}, "The batch is still running")
            return {"CANCELLED"}
        batch = CM.load_batch(root)
        if batch is None:
            self.report({"ERROR"}, "No batch to resume")
            return {"CANCELLED"}
        if self.action == "DISCARD":
            CM.batch_path(root).unlink()
            self.report({"INFO"}, "Batch record discarded (generated chunks are kept)")
            return {"FINISHED"}
        if self.action == "RETRY":
            keys = [tuple(int(v) for v in k.split(",")) for k in batch.get("failed", {})]
            if not keys:
                self.report({"ERROR"}, "No failed chunks")
                return {"CANCELLED"}
            batch = dict(CM.new_batch(keys, batch["mode"], batch.get("force", False)),
                         timings=batch.get("timings", {}))
        elif not CM.resumable(batch):
            self.report({"ERROR"}, "Nothing left to resume")
            return {"CANCELLED"}
        return _start_batch(self, context, root, world, batch)


# ---- loading / unloading -----------------------------------------------------------------------------------
def load_steps(task, scene, root, world, keys, engine):
    task.counts = {"chunks": 0, "parked_reloaded": 0}
    for i, j in keys:
        if (i, j) in LW.chunk_collections(scene):
            continue
        if LW.parked_path(root, i, j).is_file():
            coll = LW.reload_parked(scene, root, i, j)
            task.counts["parked_reloaded"] += 1
            task.note(f"c_{i}_{j}: parked edits reloaded ({len(coll.all_objects)} objects)")
        else:
            sub = tasks.StepTask(f"chunk c_{i}_{j}", lambda t: scenesvc.load_chunk_steps(t, scene, root, world, i, j,
                                                                                         engine))
            while sub.running:
                sub.step()
                yield
            if sub.state != "done":
                raise RuntimeError(f"c_{i}_{j}: {sub.message}")
            coll = LW.chunk_collections(scene).get((i, j))
            if coll is not None:
                LW.stamp(coll.all_objects)
        LW.hide_overview_for(scene, {(i, j)}, True)
        LW.scene_state(scene, root, detailed=True)
        task.counts["chunks"] += 1
        task.progress = task.counts["chunks"] / max(len(keys), 1)
        yield


class BOBBIN_OT_chunks_load(bpy.types.Operator):
    """Load the selected chunks at editable detail (parked edits come back exactly as they were left); their
    overview meshes are hidden"""
    bl_idname = "bobbin.chunks_load"
    bl_label = "Load Selected"

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        keys = selection(context)
        if not keys:
            problems.append("Select chunks first")
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        scene, engine = context.scene, properties.engine_dir()
        try:
            tasks.start(tasks.StepTask(f"Load {len(keys)} chunk(s)",
                                       lambda t: load_steps(t, scene, root, world, keys, engine)))
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class BOBBIN_OT_chunks_unload(bpy.types.Operator):
    """Unload the selected chunks from the scene. Nothing is deleted: unedited chunks reload from their generated
    files; chunks with edits are parked (saved to their own .blend) and come back exactly on Load"""
    bl_idname = "bobbin.chunks_unload"
    bl_label = "Unload Selected"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        if tasks.busy():
            self.report({"ERROR"}, f"'{tasks.current().title}' is still running")
            return {"CANCELLED"}
        keys = [k for k in selection(context) if k in LW.chunk_collections(context.scene)]
        if not keys:
            self.report({"ERROR"}, "None of the selected chunks is loaded")
            return {"CANCELLED"}
        for i, j in keys:
            try:
                note = LW.unload_chunk(context.scene, root, i, j)
            except (RuntimeError, OSError) as error:
                self.report({"ERROR"}, f"c_{i}_{j}: {error}")
                return {"CANCELLED"}
            LW.hide_overview_for(context.scene, {(i, j)}, False)
            self.report({"INFO"}, f"c_{i}_{j}: {note}")
        LW.scene_state(context.scene, root, detailed=True)
        return {"FINISHED"}


class BOBBIN_OT_check_edits(bpy.types.Operator):
    """Find which loaded chunks have edits not yet published (transforms, meshes, materials, added objects)"""
    bl_idname = "bobbin.check_chunk_edits"
    bl_label = "Check Edits"

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        st = LW.scene_state(context.scene, root, detailed=True)
        n = sum(len(e["modified"]) + len(e["added"]) for e in st["edits"].values())
        self.report({"INFO"}, f"{len(st['modified'])} chunk(s) with unpublished edits ({n} object(s)); "
                              f"{len(st['parked'])} parked")
        return {"FINISHED"}


class BOBBIN_OT_load_overview(bpy.types.Operator):
    """Show every generated chunk as one lightweight mesh (coarse terrain + structure boxes), read directly from
    the chunk files - the whole district at a glance; not selectable, never published"""
    bl_idname = "bobbin.load_overview"
    bl_label = "Load Overview"

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        keys = [(c["i"], c["j"]) for c in worldinfo.chunks(str(root)) if c["status"] == "complete"]
        if not keys:
            self.report({"ERROR"}, "No generated chunks")
            return {"CANCELLED"}
        scene, step = context.scene, context.scene.bobbin_world.overview_step
        loaded = set(LW.chunk_collections(scene))

        def steps(t):
            yield from LW.overview_steps(t, scene, root, world, keys, step)
            LW.hide_overview_for(scene, loaded, True)
        tasks.start(tasks.StepTask("Load overview", steps))
        return {"FINISHED"}


class BOBBIN_OT_load_references(bpy.types.Operator):
    """Show the selected chunks' reference lines (road and rail centrelines, building footprints, water edges,
    bridges, tunnels) - generate chunks in Reference, Blockout or Full+references mode to have them"""
    bl_idname = "bobbin.load_references"
    bl_label = "Load Reference Lines"

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        keys = selection(context) or [(c["i"], c["j"]) for c in worldinfo.chunks(str(root or "."))
                                      if c.get("references")]
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        scene = context.scene
        tasks.start(tasks.StepTask("Load reference lines", lambda t: LW.reference_steps(t, scene, root, keys)))
        return {"FINISHED"}


class BOBBIN_OT_reference_visibility(bpy.types.Operator):
    """Show or hide one category of reference lines (they stay in the chunk files either way)"""
    bl_idname = "bobbin.reference_visibility"
    bl_label = "Reference Visibility"
    category: StringProperty()
    visible: BoolProperty(default=True)

    def execute(self, context):
        n = LW.set_reference_visibility(self.category, self.visible)
        self.report({"INFO"}, f"{self.category}: {n} object(s) {'shown' if self.visible else 'hidden'}")
        return {"FINISHED"}


# ---- expansion ---------------------------------------------------------------------------------------------
class BOBBIN_OT_expand_world(bpy.types.Operator):
    """Add the I/J rectangle to the world's acquired area (any direction, negative chunks included), then acquire
    the missing data. World UUID, origin, H0, existing chunks, IDs, edits and revisions are unchanged; geo.json is
    backed up first"""
    bl_idname = "bobbin.expand_world"
    bl_label = "Expand World"
    bl_options = {"REGISTER"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        root, world, geo, problems = world_context(context)
        if not problems and not (root / "geo.json").is_file():
            problems.append("this world has no geo.json (not a geographic project)")
        if problems:
            for p in problems:
                self.report({"ERROR"}, p)
            return {"CANCELLED"}
        s = context.scene.bobbin_world
        try:
            new, added = CM.expanded_geo(geo, CM.rect(s.range_i0, s.range_j0, s.range_i1, s.range_j1))
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if not added:
            self.report({"INFO"}, "The rectangle is already part of the world")
            return {"CANCELLED"}
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(root / "geo.json", root / f"geo.json.bak-{stamp}")
        before = (root / "world.json").read_bytes()
        tmp = root / "geo.json.tmp"
        tmp.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(root / "geo.json")
        if (root / "world.json").read_bytes() != before:      # never expected: expansion only writes geo.json
            self.report({"ERROR"}, "world.json changed during expansion - restore it from version control")
            return {"CANCELLED"}
        worldinfo.clear_cache()
        self.report({"INFO"}, f"{len(added)} chunk(s) added to the acquired area (geo.json backed up as "
                              f"geo.json.bak-{stamp}); acquiring their data")
        return bpy.ops.bobbin.acquire_geo()


classes = (BOBBIN_OT_chunk_pick, BOBBIN_OT_chunk_select, BOBBIN_OT_batch_generate, BOBBIN_OT_batch_control,
           BOBBIN_OT_chunks_load, BOBBIN_OT_chunks_unload, BOBBIN_OT_check_edits, BOBBIN_OT_load_overview, BOBBIN_OT_load_references,
           BOBBIN_OT_reference_visibility, BOBBIN_OT_expand_world)
