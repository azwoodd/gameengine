# SPDX-License-Identifier: GPL-3.0-or-later
"""Publishing, rollback, chunk generation and runtime acknowledgement as background tasks.

Main thread: gather the scene, export GLBs, write the manifest or delta packet. Child process:
tools/assetc/revision.py with Blender's own Python (sys.executable), --cancel-file and --progress. A failed or
cancelled publish leaves the previous revision active (revision.py's guarantee)."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

import bpy

from . import jobs, paths, publish_log, tasks
from . import world as worldinfo
from .common import material_id
from .common import read_json, write_json
from .manifest import State, delta_packet, exit_message, full_manifest
from .schema import check_source_v2
from .identity import ASSET
from .scene import COLLECTION_ID, MATERIAL_ID, gather

last = {"status": "", "message": "", "revision": "", "time": None, "summary": {}, "entry": None, "objects": [],
        "materials": []}
engine = {"proc": None, "world": None, "log": None}


class PublishError(Exception):
    def __init__(self, problems):
        super().__init__("; ".join(problems[:3]))
        self.problems = list(problems)


def _set_last(status, message, revision="", summary=None):
    last.update(status=status, message=message, revision=revision, time=time.time(), summary=summary or {},
                entry=None, objects=[], materials=[])


def affected(scene, subject=None, problems=()):
    """(object names, material names) a failure concerns: the asset/material named by the compiler (subject) and
    meshes/materials named in gather problems. Lets the panel select them (V1.3 brief §14)."""
    meshes_named, mats_named = publish_log.names_in_problems(problems)
    objects, materials = set(), set()
    kind = (subject or {}).get("kind")
    ident = (subject or {}).get("id")
    for o in scene.objects:
        if o.type != "MESH":
            continue
        data = o.data
        if (kind == "asset" and data.get(ASSET) == ident) or data.name in meshes_named:
            objects.add(o.name)
        for m in data.materials:
            if m is None:
                continue
            mid = m.get(MATERIAL_ID) if not m.bobbin.library else material_id(m.bobbin.library)
            if (kind == "material" and mid == ident) or m.name in mats_named:
                objects.add(o.name)
                materials.add(m.name)
    return sorted(objects), sorted(materials)


def record(scene, root, entry, problems=(), subject=None):
    """Complete a log entry (objects, versions, world), append it to the world's publish log and expose it as
    last["entry"]."""
    objects, materials = affected(scene, subject, problems) if scene is not None else ([], [])
    entry.setdefault("time", time.time())
    entry.update(objects=objects, materials=materials, blender=bpy.app.version_string,
                 worldbuilder=_addon_version(), world=str(root) if root else None)
    if problems:
        entry["problems"] = list(problems)
    if subject:
        entry["subject"] = subject
    if root:
        publish_log.append(root, entry)
    last.update(entry=entry, objects=objects, materials=materials)
    return entry


def _addon_version():
    try:
        import tomllib
        return tomllib.loads((Path(__file__).resolve().parents[1] / "blender_manifest.toml").read_text(encoding="utf-8"))["version"]
    except Exception:  # noqa: BLE001 - informational only
        return "?"


def record_refusal(context, problems, scope, mode):
    """A publish refused before compiling (validation problems): logged with the objects concerned."""
    root = None
    try:
        root = context_paths(context)[5]
    except Exception:  # noqa: BLE001
        pass
    _set_last("failed", "not published: " + "; ".join(problems[:3]))
    record(context.scene, root, {"status": "refused", "exit": None, "mode": mode, "scope": scope,
                                 "message": f"{len(problems)} problem(s) before compiling; nothing was published"},
           problems=problems)


def context_paths(context):
    from ..properties import engine_dir, prefs, world_dir
    p = prefs()
    report, info = paths.engine_report(engine_dir(), p.tools_dir)
    wreport, world = paths.world_report(world_dir(context))
    return p, report, info, wreport, world, Path(world_dir(context)) if world_dir(context) else None


def revision_command(info, prefs, store, expected, args, cancel_file):
    command = [sys.executable, "-E", "-s", str(info["revision_py"]), str(store), expected, *args,
               "--progress", "--tools-dir", str(info["tools"])]
    if cancel_file is not None:
        command += ["--cancel-file", str(cancel_file)]
    cache = (prefs.cache_dir or "").strip()
    if cache:
        command += ["--cache-dir", str(Path(bpy.path.abspath(cache)))]
    return command


# ---- runtime acknowledgement ----------------------------------------------------------------------------
class AckWait(tasks.Task):
    """Waits (without blocking) for store/runtime_ack.json to name `revision`."""
    kind = "ack"

    def __init__(self, world_dir, revision, timeout):
        super().__init__(f"runtime ack {revision[:12]}")
        self.world_dir, self.revision, self.deadline = world_dir, revision, time.monotonic() + timeout
        self.timeout = timeout
        self.note("published, waiting for the runtime to activate it")

    def step(self):
        ack = worldinfo.runtime_ack(self.world_dir)
        if ack and ack.get("revision") == self.revision:
            state = ack.get("state")
            if state == "active":
                self.finish("done", f"active in the runtime ({ack.get('reason', '')})")
                if last.get("revision") == self.revision:
                    last.update(status="active", message=self.message)
            else:
                self.finish("failed", f"rejected by the runtime: {ack.get('reason', '')}")
                if last.get("revision") == self.revision:
                    last.update(status="rejected", message=self.message)
            return True
        if time.monotonic() > self.deadline:
            self.finish("done", f"published but not acknowledged within {self.timeout:.0f} s (is an engine running "
                                "on this world?)")
            if last.get("revision") == self.revision:
                last.update(status="published", message=self.message)
            return True
        return False


def wait_for_ack(world_dir, revision, timeout):
    for task in tasks.watchers():
        if isinstance(task, AckWait):
            task.cancel()
    return tasks.start(AckWait(world_dir, revision, timeout), watcher=True)


# ---- publish ---------------------------------------------------------------------------------------------
def scope_objects(context, scope, collection):
    if scope == "ALL":
        return list(context.scene.objects)
    if scope == "SELECTED":  # V1.5: one Studio edit without the scene's other unpublished work
        objects = [o for o in context.selected_objects if o.name in context.scene.objects]
        if not objects and not any(s.approved for s in context.scene.bobbin_world.deletions):
            raise PublishError(["select the objects to publish"])
        return objects
    if collection is None:
        raise PublishError(["choose a collection to publish (WorldBuilder > Publish > Collection)"])
    if not isinstance(collection.get(COLLECTION_ID), str):
        from .common import new_uuid
        collection[COLLECTION_ID] = new_uuid()
    return [o for o in collection.all_objects if o.name in context.scene.objects]


def prepare_publish(context, scope="ALL", collection=None, mode="AUTO"):
    """Main-thread part of a publish. Returns a dict plan; raises PublishError with problems."""
    prefs, ereport, info, wreport, world, root = context_paths(context)
    problems = [m for level, m in ereport.items + wreport.items if level == "ERROR"]
    if problems:
        raise PublishError(problems)
    source = root / "source"
    wb = source / "worldbuilder"
    source.mkdir(exist_ok=True)
    wb.mkdir(exist_ok=True)
    state = State(wb / "state.json")
    objects = scope_objects(context, scope, collection)
    from .source_status import foreign_world      # V1.5: never publish another world's loaded chunks into this one
    problems = foreign_world(objects, world["id"])
    if problems:
        raise PublishError(problems)
    snap, problems, gathered = gather(context, objects, str(info["engine"]), source, state, wb / "meshes")
    state.save()  # exported-mesh cache entries are valid whatever happens next
    if problems:
        raise PublishError(problems)
    if scope == "SELECTED":
        # Tombstones belong to the whole scene, not to the selection: they wait for Publish Collection / All - except
        # those applied from Studio, which were chosen object by object.
        approved = {s.target for s in context.scene.bobbin_world.deletions if s.approved}
        chosen = [d for d in snap.deletions if d in approved]
        waiting = len(snap.deletions) - len(chosen) + len(snap.feature_deletions)
        if chosen:
            gathered["notes"].append(f"{len(chosen)} deletion(s) applied from Studio are included")
        if waiting:
            gathered["notes"].append(f"{waiting} pending deletion(s) are not part of Publish Selected and stay pending")
        snap.deletions, snap.feature_deletions = chosen, []
    from . import replacements                       # V1.4 brief §27: never publish a building and its replacement
    rdoc = replacements.load(root)
    clash = replacements.conflicts(rdoc, set(snap.placements))
    if clash:
        raise PublishError(clash)
    active = worldinfo.active(root)
    index = worldinfo.read_index(root, active) if active != "none" else None
    known = state.known(active) if active != "none" else None
    has_deletions = bool(snap.deletions or snap.feature_deletions)
    # V1.4 (brief §12): with chunks unloaded or parked, only a delta preserves them - a full snapshot rebuilds every
    # chunk from the generated source and would drop their published and parked edits.
    from . import large_world
    generated = {(c["i"], c["j"]) for c in worldinfo.chunks(str(root)) if c.get("status") == "complete"}
    loaded = set(large_world.chunk_collections(context.scene))
    parked = set(large_world.parked_chunks(root))
    unloaded = sorted(generated - loaded)
    if parked and index is None:
        raise PublishError([f"{len(parked)} chunk(s) are parked with unpublished edits "
                            f"({', '.join(f'c_{i}_{j}' for i, j in sorted(parked)[:6])}): load them before the "
                            "first publish"])
    if mode == "FULL" and index is not None and (parked or unloaded):
        raise PublishError([f"a full snapshot would rebuild the unloaded chunks "
                            f"({', '.join(f'c_{i}_{j}' for i, j in (sorted(parked) or unloaded)[:6])}) from the "
                            "generated source and drop their published or parked edits: publish with Auto or "
                            "Delta (only what the scene holds changes), or load them first"])
    if mode == "AUTO" and index is not None and index.get("version") == 3 and (parked or unloaded):
        mode = "DELTA"
    if mode == "AUTO":
        if index is None or index.get("version") != 3:
            mode = "FULL"
        elif scope == "ALL" and known is None and not has_deletions:
            mode = "FULL"
        else:
            mode = "DELTA"
    if scope == "SELECTED" and mode != "DELTA":
        raise PublishError(["Publish Selected only publishes a Delta against the active revision: publish a full "
                            "snapshot with Publish All first"])
    plan = {"mode": mode, "scope": scope, "expected": active, "root": root, "state": state, "info": info,
            "prefs": prefs, "notes": gathered["notes"], "exported": gathered["exported"],
            "object_names": [o.name for o in objects]}
    if mode == "FULL":
        base_path = source / "manifest.json"
        base = read_json(base_path) if base_path.is_file() else None
        manifest, problems = full_manifest(world["id"], world["cell_m"], snap, base,
                                           excluded=replacements.excluded(rdoc))
        problems += check_source_v2(manifest)
        if problems:
            raise PublishError(problems)
        path = source / "worldbuilder.manifest.json"
        write_json(path, manifest)
        plan.update(document=manifest, path=path, args=["--source", str(path)], expected_assets=len(manifest["assets"]),
                    summary={"assets": len(manifest["assets"]), "placements": len(manifest["placements"]),
                             "materials": len(manifest["materials"]), "base_manifest": base is not None})
    else:
        if index is None:
            raise PublishError(["no active revision: publish a full snapshot first"])
        packet, summary, problems = delta_packet(world["id"], index, snap, known, source)
        if problems:
            raise PublishError(problems)
        plan.update(summary=summary)
        if packet is None:
            plan["nothing"] = True
            return plan
        path = source / "worldbuilder.delta.json"
        write_json(path, packet)
        plan.update(document=packet, path=path, args=["--delta", str(path)], expected_assets=summary.get("assets", 0))
    plan["cancel_file"] = wb / f"cancel-{os.getpid()}-{int(time.time() * 1000)}"
    plan["command"] = revision_command(info, prefs, root / "store", active, plan["args"], plan["cancel_file"])
    return plan


def _clear_tombstones(scene, document):
    deleted = {op["id"] for op in document.get("operations", []) if op.get("kind") == "delete"}
    stones = scene.bobbin_world.deletions
    for k in reversed(range(len(stones))):
        if stones[k].target in deleted:
            stones.remove(k)


def start_publish(context, plan, on_finish=None):
    """Run revision.py in the background. Returns the ProcessTask. on_finish(task) runs once when it ends
    (task.revision is set when a revision was activated)."""
    scene = context.scene

    def factory(task):
        job = jobs.ProcessJob("revision.py", plan["command"], env=jobs.child_env(), cancel_file=plan["cancel_file"],
                              on_line=jobs.revision_progress)
        job.expected_assets = plan.get("expected_assets", 0)
        job.expected_materials = (plan.get("summary") or {}).get("materials", 0)
        job.t_start = time.monotonic()
        return job

    def done(task, job):
        result = job.last_json() or {}
        code = job.returncode
        stamp = time.strftime("%Y%m%d-%H%M%S")
        entry = {"mode": plan["mode"], "scope": plan["scope"], "expected_parent": plan["expected"],
                 "summary": plan.get("summary"), "exported_meshes": plan.get("exported"),
                 "stages": publish_log.stage_durations(getattr(job, "marks", {}), getattr(job, "t_start", time.monotonic()),
                                                       time.monotonic()),
                 "stats": {k: v for k, v in (getattr(job, "selected", None) or {}).items() if k not in ("event", "revision")},
                 "notes": getattr(job, "notes", [])[:50], "stderr_tail": [l for l in list(job.stderr)[-40:]
                                                                          if not l.startswith('{"event"')]}
        out = publish_log.save_output(plan["root"], stamp, list(job.stdout), list(job.stderr))
        if out is not None:
            entry["output_file"] = str(out)
        if job.state == "done" and code == 0 and "active" in result:
            rev = result["active"]
            state = plan["state"]
            if plan["mode"] == "FULL":
                state.record_full(rev, plan["document"])
            else:
                state.record_delta(rev, plan["expected"], plan["document"])
                try:
                    _clear_tombstones(scene, plan["document"])
                except ReferenceError:
                    pass
            state.save()
            try:
                from . import explorer_names
                explorer_names.update(scene, plan["root"])
            except Exception as exc:
                task.note(f"Published successfully; Explorer names could not be refreshed: {exc}")
            task.revision = rev
            _set_last("published", f"{exit_message(0)} {rev[:12]} ({plan['mode'].lower()})", rev, plan.get("summary"))
            from . import large_world   # V1.4: published objects are no longer "modified"
            large_world.stamp([bpy.data.objects[n] for n in plan.get("object_names", []) if n in bpy.data.objects])
            large_world.EDIT_CACHE["modified"] = set()
            record(scene, plan["root"], dict(entry, status="published", exit=0, revision=rev, message=last["message"]))
            task.note(last["message"])
            if plan["prefs"] is not None and getattr(scene.bobbin_world, "wait_for_ack", True):
                wait_for_ack(plan["root"], rev, float(plan["prefs"].ack_timeout))
        else:
            if job.state == "cancelled" and code is None:
                code = 5
            # The compiler prints {"error", "exit", "subject"} on stdout; anything else (a crash) shows the last
            # non-progress lines of its output, never progress JSON (V1.2 showed truncated progress events).
            plain = [l for l in list(job.stderr) + list(job.stdout) if not l.startswith('{"event"')]
            error = result.get("error") or "\n".join(plain[-6:]) or job.message
            status = "cancelled" if code == 5 else "failed"
            _set_last(status, f"{exit_message(code)} ({error})", "", plan.get("summary"))
            record(scene, plan["root"], dict(entry, status=status, exit=code, message=str(error)),
                   subject=result.get("subject"))
            task.note(last["message"])
            task.exit_code = code
        try:
            plan["cancel_file"].unlink()
        except OSError:
            pass
        worldinfo.clear_cache()
        return True

    task = tasks.ProcessTask(f"Publish ({plan['mode'].lower()})", [factory], on_done=done, on_finish=on_finish)
    task.plan = plan
    task.exit_code = None
    task.revision = None
    _set_last("publishing", f"publishing {plan['mode'].lower()} ...")
    return tasks.start(task)


def start_rollback(context, digest):
    prefs, ereport, info, wreport, world, root = context_paths(context)
    problems = [m for level, m in ereport.items + wreport.items if level == "ERROR"]
    if problems:
        raise PublishError(problems)
    active = worldinfo.active(root)
    if active == digest:
        raise PublishError([f"{digest[:12]} is already active"])
    if worldinfo.read_index(root, digest) is None:
        raise PublishError([f"revision {digest[:12]} is not in the store"])
    command = revision_command(info, prefs, root / "store", active, ["--rollback", digest], None)

    def done(task, job):
        result = job.last_json() or {}
        if job.returncode == 0:
            State(root / "source" / "worldbuilder" / "state.json").record_rollback(digest)
            _set_last("published", f"rolled back: {digest[:12]} selected", digest)
            if getattr(context.scene.bobbin_world, "wait_for_ack", True):
                wait_for_ack(root, digest, float(prefs.ack_timeout))
        else:
            _set_last("failed", f"{exit_message(job.returncode)} ({result.get('error') or job.tail(3)})")
        task.exit_code = job.returncode
        task.note(last["message"])
        worldinfo.clear_cache()
        return True

    task = tasks.ProcessTask(f"Rollback to {digest[:12]}",
                             [lambda t: jobs.ProcessJob("revision.py --rollback", command, env=jobs.child_env())],
                             on_done=done)
    task.exit_code = None
    return tasks.start(task)


# ---- chunk generation ------------------------------------------------------------------------------------
def start_generation(context, i, j):
    from ..properties import gis_python
    prefs, ereport, info, wreport, world, root = context_paths(context)
    problems = [m for level, m in wreport.items if level == "ERROR"]
    if info.get("geo_worker") is None:
        problems.append("engine has no geo_worker/ (set the engine location in the add-on preferences)")
    python = gis_python()
    problems += [m for level, m in paths.gis_python_report(python).items if level == "ERROR"]
    if root is not None:
        from . import geo_project
        problems += geo_project.readiness(root)
    if problems:
        raise PublishError(problems)
    geo = info["geo_worker"]
    generate = [python, "-B", str(geo / "generate.py"), "--world", str(root), "--chunk", str(i), str(j)]
    if prefs.offline:
        generate.append("--offline")
    assemble = [python, "-B", str(geo / "assemble.py"), "--world", str(root)]
    env = jobs.child_env()

    def done(task, job):
        if job.state != "done":
            text = job.tail(3)
            refusal = next((line for line in reversed(job.stderr) if "refus" in line.lower()), None)
            task.note(f"worker refused: {refusal}" if refusal else f"{job.title} failed: {text}")
            task.refused = refusal is not None
            return False
        task.note(f"{job.title}: ok {job.last_json() or ''}")
        return True

    def finish(task):
        worldinfo.clear_cache()

    task = tasks.ProcessTask(f"Generate chunk ({i}, {j})",
                             [lambda t: jobs.ProcessJob("generate.py", generate, env=env, timeout=3600),
                              lambda t: jobs.ProcessJob("assemble.py", assemble, env=env, timeout=1800)],
                             on_done=done, on_finish=finish)
    task.refused = False
    return tasks.start(task)


def start_gis_check(python, engine_dir=None):
    def done(task, job):
        info = paths.parse_gis_check("\n".join(job.stdout))
        if info and "packages" in info:          # V1.4 deps.py report
            for name, p in info["packages"].items():
                task.note(f"{name} {p.get('version') or '-'} (needs {p['required']}): "
                          f"{'OK' if p['ok'] else p['problem']}")
            if info.get("install"):
                task.note("Missing or too old - use Install GIS Packages, or run: " + info["install"])
            task.ok = bool(info.get("ok"))
            task.note(f"GIS Python {info.get('python')}: {'ready' if task.ok else 'NOT ready'}")
            return True
        task.note(f"GIS Python OK: {info}" if info and job.state == "done" else
                  f"GIS Python check failed: {job.tail(3) or job.message}")
        task.ok = info is not None and job.state == "done"
        return True
    task = tasks.ProcessTask("Check GIS Python",
                             [lambda t: jobs.ProcessJob("GIS check", paths.gis_python_command(python, engine_dir),
                                                        env=jobs.child_env(), timeout=120)], on_done=done)
    task.ok = False
    return tasks.start(task)


# ---- runtime process -------------------------------------------------------------------------------------
def engine_running():
    proc = engine["proc"]
    return proc is not None and proc.poll() is None


def launch_engine(context):
    prefs, ereport, info, wreport, world, root = context_paths(context)
    if info.get("runtime") is None:
        raise PublishError(["no runtime executable found under the engine location (bin/ or build/)"])
    if not wreport.ok:
        raise PublishError([m for level, m in wreport.items if level == "ERROR"])
    if engine_running():
        raise PublishError(["the engine is already running"])
    log = root / "worldbuilder-engine.log"
    command = [str(info["runtime"]), "--world", str(root), "--log", str(log)] + shlex.split(prefs.runtime_args or "")
    traffic = int(getattr(prefs, "traffic", 0) or 0)
    if traffic > 0 and "--traffic" not in command:
        command += ["--traffic", str(traffic)]
    walkers = int(getattr(prefs, "pedestrians", 0) or 0)
    if walkers > 0 and "--pedestrians" not in command:
        command += ["--pedestrians", str(walkers)]
    data = info["engine"] / "data"
    if data.is_dir():
        command += ["--data", str(data)]
    engine["proc"] = subprocess.Popen(command, cwd=str(info["engine"]), stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    engine["world"], engine["log"] = root, log
    return engine["proc"]


def play(context):
    """Publish & Play's last step: start the engine on the world's active revision unless it is already
    running (a running engine picks the new revision up by itself). Returns 'started', 'running' or raises
    PublishError."""
    if engine_running():
        return "running"
    root = context_paths(context)[5]
    if root is None or not (root / "store" / "active").is_file():
        raise PublishError(["nothing has been published yet: fix the problems listed and publish again"])
    launch_engine(context)
    return "started"


def stop_engine():
    proc = engine["proc"]
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    engine["proc"] = None
