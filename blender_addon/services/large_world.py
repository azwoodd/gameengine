# SPDX-License-Identifier: GPL-3.0-or-later
"""Large-world authoring in Blender (V1.4 brief §10-§12): chunk scene state, unloading without losing edits,
lightweight overview, reference lines and batch generation.

Distinctions the brief asks for:
  hidden       in the scene, hidden in the viewport: still published
  unloaded     not in the scene; its content stays in chunk.json / the active revision; never deleted
  parked       unloaded with edits: the chunk's objects are saved to source/worldbuilder/parked/c_<i>_<j>.blend and
               come back exactly on reload (IDs, transforms, meshes, materials)
  deleted      only through Delete Placement (an explicit tombstone)
  modified     changed since it was loaded or last published (transform, mesh, materials) or added by the author
  unpublished  modified or parked edits not yet in the active revision

Publishing while chunks are unloaded or parked uses a delta (only what the scene holds changes); a full snapshot
is refused then, because it would rebuild those chunks from the generated source and drop their published edits.
"""
import hashlib
import json
from pathlib import Path
import time

import bpy

from . import chunk_manager as CM
from . import jobs, overview, tasks
from .common import chunk_collection_id, read_json
from .identity import ASSET, PLACEMENT

SIG = "bobbin_sig"                  # object: signature when loaded / last published
CHUNK = "bobbin_chunk"              # object / collection: [i, j]
OVERVIEW_COLLECTION = "WorldBuilder Overview"
REFERENCE_PREFIX = "reference c_"
REF_COLOURS = {"road_centreline": (0.9, 0.85, 0.2, 1), "rail_centreline": (0.85, 0.3, 0.9, 1),
               "building_footprint": (0.9, 0.5, 0.2, 1), "water_edge": (0.2, 0.6, 1.0, 1),
               "bridge": (1.0, 0.2, 0.2, 1), "tunnel": (0.5, 0.5, 0.5, 1)}


def parked_path(world_dir, i, j):
    return Path(world_dir) / "source" / "worldbuilder" / "parked" / f"c_{i}_{j}.blend"


def parked_chunks(world_dir):
    folder = Path(world_dir) / "source" / "worldbuilder" / "parked"
    out = []
    for p in sorted(folder.glob("c_*_*.blend")) if folder.is_dir() else []:
        try:
            _, i, j = p.stem.split("_")
            out.append((int(i), int(j)))
        except ValueError:
            continue
    return out


# ---- signatures (modified detection) ---------------------------------------------------------------------
def signature(obj):
    from .scene import fingerprint
    h = hashlib.sha256()
    h.update(repr([round(v, 5) for row in obj.matrix_world for v in row]).encode())
    if obj.type == "MESH":
        h.update(str(fingerprint(obj.data)).encode())
        h.update(repr([m.name if m else None for m in obj.data.materials]).encode())
    h.update(repr(obj.hide_viewport).encode())
    return h.hexdigest()[:32]


def stamp(objects):
    for o in objects:
        if CHUNK in o or PLACEMENT in o:
            o[SIG] = signature(o)


def chunk_collections(scene):
    """{(i, j): collection} of generated-chunk collections linked in the scene."""
    out = {}
    for coll in scene.collection.children_recursive:
        key = coll.get(CHUNK)
        if key is not None and not coll.name.startswith(REFERENCE_PREFIX):
            out[(int(key[0]), int(key[1]))] = coll
    return out


def chunk_edits(coll):
    """{"modified": [names], "added": [names]} for one chunk collection."""
    modified, added = [], []
    for o in coll.all_objects:
        if o.get(SIG) is None:
            if PLACEMENT in o or o.type == "MESH":
                added.append(o.name)
            continue
        if signature(o) != o[SIG]:
            modified.append(o.name)
    return {"modified": modified, "added": added}


EDIT_CACHE = {"modified": set(), "edits": {}, "checked": None}


def scene_state(scene, world_dir, detailed=True):
    """{"loaded": set, "modified": set, "parked": set, "edits": {key: edits}}. detailed=False (panel redraws) uses
    the edits found by the last check (Check Edits, load, unload, publish) instead of hashing every mesh."""
    colls = chunk_collections(scene)
    loaded = {k for k, c in colls.items() if len(c.all_objects)}
    if detailed:
        edits = {k: chunk_edits(c) for k, c in colls.items()}
        EDIT_CACHE.update(edits=edits, modified={k for k, e in edits.items() if e["modified"] or e["added"]},
                          checked=time.time())
    edits = {k: e for k, e in EDIT_CACHE["edits"].items() if k in loaded}
    parked = set(parked_chunks(world_dir)) if world_dir else set()
    modified = (EDIT_CACHE["modified"] & loaded) | parked
    return {"loaded": loaded, "modified": modified, "parked": parked, "edits": edits}


def published_chunks(world_id, index, keys):
    """Chunks (of `keys`) whose collection is in the active revision index."""
    colls = set(((index or {}).get("collections") or {}).keys())
    return {tuple(k) for k in keys if chunk_collection_id(world_id, *k) in colls}


# ---- unload / reload -------------------------------------------------------------------------------------
def unload_chunk(scene, world_dir, i, j):
    """Remove a loaded chunk from the scene without deleting anything: an unedited chunk is simply removed (it
    reloads from chunk.json); a chunk with edits is parked first (saved to its own .blend). Returns a message."""
    colls = chunk_collections(scene)
    coll = colls.get((i, j))
    if coll is None:
        return f"c_{i}_{j} is not loaded"
    edits = chunk_edits(coll)
    objs = list(coll.all_objects)
    note = "unloaded (reloads from the generated chunk)"
    if edits["modified"] or edits["added"]:
        path = parked_path(world_dir, i, j)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise RuntimeError(f"{path.name} already holds parked edits of c_{i}_{j}: reload them first")
        coll["bobbin_parked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        bpy.data.libraries.write(str(path), {coll, *objs}, fake_user=False, compress=True)
        note = (f"parked: {len(edits['modified'])} modified and {len(edits['added'])} added object(s) saved to "
                f"{path.name}")
    meshes = {o.data for o in objs if o.type == "MESH"}
    for o in objs:
        bpy.data.objects.remove(o)
    for m in meshes:
        if m.users == 0:
            bpy.data.meshes.remove(m)
    bpy.data.collections.remove(coll)
    return note


def reload_parked(scene, world_dir, i, j):
    """Append a parked chunk back exactly as it was saved; the parked file is kept as .reloaded backup."""
    path = parked_path(world_dir, i, j)
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.collections = [n for n in src.collections if n.startswith("chunk c_")]
    if not dst.collections:
        raise RuntimeError(f"{path.name} holds no chunk collection")
    coll = dst.collections[0]
    scene.collection.children.link(coll)
    backup = path.with_suffix(".reloaded.blend")
    if backup.exists():
        backup.unlink()
    path.rename(backup)
    return coll


# ---- overview and references -----------------------------------------------------------------------------
def _collection(scene, name, parent=None):
    coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    holder = parent or scene.collection
    if coll.name not in holder.children:
        holder.children.link(coll)
    return coll


def _reference_object(name, coll, data_type="MESH", data=None):
    obj = bpy.data.objects.new(name, data)
    obj.bobbin.role = "REFERENCE"
    obj.hide_select = True
    coll.objects.link(obj)
    return obj


def overview_steps(task, scene, world_dir, world, keys, step_m=10.0):
    """StepTask generator: one lightweight mesh per generated chunk in the 'WorldBuilder Overview' collection."""
    source = Path(world_dir) / "source"
    coll = _collection(scene, OVERVIEW_COLLECTION)
    task.counts = {"chunks": 0, "source_vertices": 0, "overview_vertices": 0}
    for n, (i, j) in enumerate(keys):
        doc = read_json(source / "chunks" / f"c_{i}_{j}" / "chunk.json")
        if not doc or doc.get("status") != "complete":
            continue
        verts, faces, stats = overview.chunk_overview(source, doc, step_m)
        name = f"overview c_{i}_{j}"
        old = bpy.data.objects.get(name)
        if old is not None:
            mesh_old = old.data
            bpy.data.objects.remove(old)
            if mesh_old and mesh_old.users == 0:
                bpy.data.meshes.remove(mesh_old)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        obj = _reference_object(name, coll, data=mesh)
        obj[CHUNK + "_overview"] = [i, j]
        obj.display_type = "SOLID"
        obj.color = (0.55, 0.55, 0.5, 1.0)
        task.counts["chunks"] += 1
        task.counts["source_vertices"] += stats["terrain_source_vertices"]
        task.counts["overview_vertices"] += stats["overview_vertices"]
        task.progress = (n + 1) / max(len(keys), 1)
        yield
    task.note(f"overview: {task.counts['chunks']} chunk(s), {task.counts['overview_vertices']} vertices "
              f"(from {task.counts['source_vertices']} terrain vertices)")


def hide_overview_for(scene, keys, hide=True):
    """Hide the overview mesh of chunks loaded at full detail (and show it again when they unload)."""
    for o in bpy.data.objects:
        k = o.get(CHUNK + "_overview")
        if k is not None and (int(k[0]), int(k[1])) in keys:
            o.hide_viewport = hide


def reference_steps(task, scene, world_dir, keys):
    """StepTask generator: reference records of each chunk as curves, one object per category, in
    'reference c_<i>_<j>' (never published, not selectable; hide or delete freely - the chunk file keeps them)."""
    source = Path(world_dir) / "source"
    task.counts = {"chunks": 0, "lines": 0}
    for n, (i, j) in enumerate(keys):
        doc = read_json(source / "chunks" / f"c_{i}_{j}" / "chunk.json")
        refs = [r for r in (doc or {}).get("records", []) if r.get("kind") == "reference"]
        if not refs:
            continue
        coll = bpy.data.collections.get(f"{REFERENCE_PREFIX}{i}_{j}")
        if coll is not None:
            for o in list(coll.objects):
                data = o.data
                bpy.data.objects.remove(o)
                if data is not None and data.users == 0:
                    bpy.data.curves.remove(data)
        coll = _collection(scene, f"{REFERENCE_PREFIX}{i}_{j}")
        coll[CHUNK] = [i, j]
        by_cat = {}
        for r in refs:
            by_cat.setdefault(r["category"], []).append(r)
        for cat, recs in sorted(by_cat.items()):
            curve = bpy.data.curves.new(f"ref {cat} c_{i}_{j}", "CURVE")
            curve.dimensions = "3D"
            for r in recs:
                pts = r["reference"]["points_m"]
                spline = curve.splines.new("POLY")
                spline.points.add(len(pts) - 1)
                for p, (x, y, z) in zip(spline.points, pts):
                    p.co = (x, y, z + 0.15, 1.0)
                spline.use_cyclic_u = bool(r["reference"].get("closed"))
            obj = _reference_object(f"ref {cat} c_{i}_{j}", coll, data=curve)
            obj["bobbin_reference_category"] = cat
            obj.color = REF_COLOURS.get(cat, (1, 1, 1, 1))
            obj.show_in_front = True
            task.counts["lines"] += len(recs)
        task.counts["chunks"] += 1
        task.progress = (n + 1) / max(len(keys), 1)
        yield


def set_reference_visibility(category, visible):
    n = 0
    for o in bpy.data.objects:
        if o.get("bobbin_reference_category") == category:
            o.hide_viewport = not visible
            n += 1
    return n


# ---- batch generation --------------------------------------------------------------------------------------
class BatchTask(tasks.ProcessTask):
    """Generates the batch's remaining chunks one worker process at a time (bounded: never two at once), then
    assembles once. A failed chunk is recorded and the batch continues; Pause stops after the current chunk;
    Cancel stops the current chunk (the worker only renames a finished chunk into place, so nothing half-written
    remains). Progress and results are saved to batch.json after every chunk, so Resume continues after a
    restart."""

    def __init__(self, world_dir, batch, generate_cmd, assemble_cmd, env):
        self.world_dir, self.batch = world_dir, batch
        self.generate_cmd, self.assemble_cmd, self.env = generate_cmd, assemble_cmd, env
        self.pause_requested = False
        self.current = None
        self.generated_now = 0
        self.chunk_started = None
        keys = CM.remaining(batch)
        self.total = len(keys)
        factories = [self._factory(k) for k in keys] + [self._assemble_factory]
        super().__init__(f"Generate {self.total} chunk(s) ({batch['mode']})", factories, on_done=self._done,
                         on_finish=self._finished)
        batch["status"] = "running"
        CM.save_batch(world_dir, batch)

    def _factory(self, key):
        def make(task):
            if self.pause_requested:
                return None
            doc = read_json(Path(self.world_dir) / "source" / "chunks" / f"c_{key[0]}_{key[1]}" / "chunk.json")
            if doc and doc.get("status") == "complete" and not self.batch.get("force"):
                CM.record_result(self.batch, key, True, 0.0)          # completed meanwhile: skip, never redo
                self.batch["skipped"][f"{key[0]},{key[1]}"] = "already generated"
                CM.save_batch(self.world_dir, self.batch)
                return None
            self.current = key
            self.chunk_started = time.time()
            self.batch["current"] = list(key)
            CM.save_batch(self.world_dir, self.batch)
            done = len(self.batch["done"])
            self.progress = done / max(self.total, 1)
            return jobs.ProcessJob(f"chunk ({key[0]}, {key[1]})", self.generate_cmd(key), env=self.env,
                                   timeout=3600)
        return make

    def _assemble_factory(self, task):
        if not self.generated_now:
            return None
        return jobs.ProcessJob("assemble.py", self.assemble_cmd, env=self.env, timeout=1800)

    def _done(self, task, job):
        if job.title == "assemble.py":
            self.batch["assembled"] = job.state == "done"
            CM.save_batch(self.world_dir, self.batch)
            return True
        key = self.current
        ok = job.state == "done"
        message = None
        if not ok:
            refusal = next((l for l in reversed(job.stderr) if "refus" in l.lower()), None)
            message = refusal or job.tail(3) or job.message
        CM.record_result(self.batch, key, ok, time.time() - (self.chunk_started or time.time()), message)
        if ok:
            self.generated_now += 1
        self.batch.pop("current", None)
        self.current = None
        CM.save_batch(self.world_dir, self.batch)
        self.note(f"chunk ({key[0]}, {key[1]}): {'generated' if ok else 'FAILED - ' + str(message)[:200]}")
        return True

    def step(self):
        """ProcessTask.step, except that a failed chunk is recorded and the batch goes on (Retry picks it up)."""
        if not self.running:
            return True
        if self.job is None:
            if not self.factories:
                self.finish("done")
                self._end()
                return True
            factory = self.factories.pop(0)
            self.job = factory(self)
            if self.job is None:
                return False
            self.jobs.append(self.job)
            self.job.start()
            self.note(f"{self.job.title}: started")
        finished = self.job.poll()
        if self.job.message:
            self.message = f"{self.job.title}: {self.job.message}"
        self.progress = len(self.batch.get("done", [])) / max(self.total, 1)
        if not finished:
            return False
        job, self.job = self.job, None
        self._done(self, job)
        if job.state == "cancelled":
            self.finish("cancelled", f"{job.title}: cancelled")
            self._end()
            return True
        return False

    def request_pause(self):
        self.pause_requested = True
        self.note("pause requested: stopping after the current chunk")

    def _finished(self, task):
        if self.state == "cancelled":
            self.batch["status"] = "cancelled"
        elif self.pause_requested and CM.remaining(self.batch):
            self.batch["status"] = "paused"
        elif self.batch["failed"]:
            self.batch["status"] = "failed"
        else:
            self.batch["status"] = "done"
        self.batch.pop("current", None)
        self.batch["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        CM.save_batch(self.world_dir, self.batch)
        from . import world as worldinfo
        worldinfo.clear_cache()


def worker_commands(python, geo_worker, world_dir, mode, force=False, offline=False):
    def generate(key):
        cmd = [python, "-B", str(Path(geo_worker) / "generate.py"), "--world", str(world_dir), "--chunk",
               str(key[0]), str(key[1]), "--mode", mode]
        if force:
            cmd.append("--force")
        if offline:
            cmd.append("--offline")
        return cmd
    assemble = [python, "-B", str(Path(geo_worker) / "assemble.py"), "--world", str(world_dir)]
    return generate, assemble


def batch_status_text(batch):
    if not batch:
        return None
    done, total = len(batch.get("done", [])), len(batch.get("queue", []))
    failed = len(batch.get("failed", {}))
    text = f"batch {batch.get('status')}: {done}/{total} done ({batch.get('mode')})"
    if failed:
        text += f", {failed} failed"
    if batch.get("status") == "running" and not tasks.busy():
        text = f"batch interrupted: {done}/{total} done - Resume continues"
    return text


def chunk_disk_sizes(world_dir, keys):
    return [CM.folder_bytes(Path(world_dir) / "source" / "chunks" / f"c_{i}_{j}") for i, j in keys]


def dump(obj):
    return json.dumps(obj, sort_keys=True)
