# SPDX-License-Identifier: GPL-3.0-or-later
"""V1.5 WorldBuilder side of the engine MCP (tools/studio_mcp): an opt-in inbox, off by default and never saved
with the file, through which the local MCP bridge asks WorldBuilder - the only publisher - to act.

The user turns it on with "Accept Engine MCP Requests" (WorldBuilder > Bobbin Mill). While it is on, a timer
reads one request at a time from <world>/store/worldbuilder_inbox/<id>.json and writes <id>.result.json.
Only these requests exist; each calls the same operator a person would press:

  apply_studio_edits  Apply Studio edits (store/studio_edits.json) to the scene - never publishes
  validate            check the named placements: present, status against the active revision, world target
  publish_selected    Publish Selected (Delta) for the named placements only (optionally only if the active
                      revision is still `expect_revision`)
  rollback            Roll Back To Revision `revision`
  open_session        Open isolated Studio edit session for Studio's current selection (separate Blender)
  import_session      Import a saved session of this world as non-publishing previews
  apply_session       Apply that preview to the original objects - never publishes

No paths, code or shell commands are accepted. A heartbeat file tells the bridge the inbox is on."""
import json
import os
from pathlib import Path
import re
import time

import bpy

KINDS = ("apply_studio_edits", "validate", "publish_selected", "rollback", "open_session", "import_session",
         "apply_session")
MAX_REQUEST = 64 * 1024
MAX_PLACEMENTS = 256
ID = re.compile(r"^[0-9A-Za-z][0-9A-Za-z_-]{0,63}$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
state = {"on": False, "pending": None, "served": 0, "refused": 0, "last": ""}


def inbox_dir(root):
    return Path(root) / "store" / "worldbuilder_inbox"


def _write(path, doc):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _placements(args):
    ids = args.get("placements")
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_PLACEMENTS or not all(
            isinstance(i, str) and UUID.fullmatch(i) for i in ids):
        raise ValueError(f"placements must be 1..{MAX_PLACEMENTS} placement UUIDs")
    return ids


def _objects_for(context, ids):
    from .identity import PLACEMENT
    by_id = {o.get(PLACEMENT): o for o in context.scene.objects if o.get(PLACEMENT)}
    missing = [i for i in ids if i not in by_id]
    return [by_id[i] for i in ids if i in by_id], missing


def _select(context, objects):
    for o in context.selected_objects:
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    if objects:
        context.view_layer.objects.active = objects[0]


def _op(call):
    """Run an operator; (ok, error message)."""
    try:
        r = call()
    except RuntimeError as exc:
        return False, str(exc).strip()
    return r == {"FINISHED"}, "" if r == {"FINISHED"} else f"operator returned {sorted(r)}"


def handle(context, root, kind, args):
    """Returns a finished result dict, or ("pending", task, extra) for publish/rollback."""
    from . import tasks, source_status
    from .world import active
    if kind in ("publish_selected", "rollback") and tasks.busy():
        raise ValueError(f"WorldBuilder is busy: {tasks.current().title}")
    if context.mode != "OBJECT":
        raise ValueError("WorldBuilder is not in Object Mode")
    if kind == "apply_studio_edits":
        ok, err = _op(lambda: bpy.ops.bobbin.apply_studio_edits())
        from .identity import PLACEMENT
        return {"ok": ok, "error": err, "selected": [o.get(PLACEMENT) for o in context.selected_objects],
                "deleted": [s.target for s in context.scene.bobbin_world.deletions if s.approved]}
    if kind == "validate":
        ids = _placements(args)
        gone = {s.target for s in context.scene.bobbin_world.deletions if s.approved}  # deletions to publish
        objects, missing = _objects_for(context, [i for i in ids if i not in gone])
        _, counts, statuses = source_status.status(context, objects)
        problems = [f"placement {i} is not in the open scene (load its chunk)" for i in missing]
        problems += [f"{n}: loaded from another world" for n, s in statuses.items() if s == "other world"]
        from .scene import scale_problem
        problems += [p for p in (scale_problem(o) for o in objects) if p]
        edits = None
        try:
            from .studio_sync import read_edits
            edits = read_edits(root)
            edits = {"count": len(edits.get("edits", [])) if isinstance(edits, dict) else None}
        except FileNotFoundError:
            edits = {"count": 0}
        except (ValueError, OSError) as exc:
            problems.append(f"store/studio_edits.json: {exc}")
        from .identity import PLACEMENT
        return {"ok": not problems, "problems": problems, "status": {o.get(PLACEMENT): statuses.get(o.name)
                                                                     for o in objects},
                "counts": counts, "studio_edits": edits, "active_revision": active(root)}
    if kind == "publish_selected":
        ids = _placements(args)
        expect = args.get("expect_revision")
        if expect is not None and (not isinstance(expect, str) or active(root) != expect):
            raise ValueError("the active revision changed: validate again before publishing")
        gone = {s.target for s in context.scene.bobbin_world.deletions if s.approved}
        unnamed = sorted(gone - set(ids))   # a request publishes only what it names
        if unnamed:
            raise ValueError(f"{len(unnamed)} Studio deletion(s) are pending and would publish too: name them in "
                             f"placements as well, or undo them in Blender: {unnamed[:3]}")
        objects, missing = _objects_for(context, [i for i in ids if i not in gone])
        if missing:
            raise ValueError(f"{len(missing)} placement(s) not in the open scene: {missing[:3]}")
        _select(context, objects)
        ok, err = _op(lambda: bpy.ops.bobbin.publish(scope="SELECTED", mode="DELTA"))
        if not ok:
            raise ValueError(err or "publish refused")
        return ("pending", tasks.current(), {"before": active(root)})
    if kind == "rollback":
        digest = args.get("revision")
        if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
            raise ValueError("revision must be a 64-hex digest")
        ok, err = _op(lambda: bpy.ops.bobbin.rollback(digest=digest))
        if not ok:
            raise ValueError(err or "rollback refused")
        return ("pending", tasks.current(), {"before": active(root)})
    if kind == "open_session":
        allow = args.get("allow_materials", False)
        if not isinstance(allow, bool):
            raise ValueError("allow_materials must be true or false")
        ok, err = _op(lambda: bpy.ops.bobbin.select_studio_entity())
        if not ok:
            return {"ok": False, "error": err or "Studio's selection is not in the open scene"}
        from .studio_sessions import session_parent
        parent = session_parent(root)
        before = {p.name for p in parent.iterdir()} if parent.is_dir() else set()
        ok, err = _op(lambda: bpy.ops.bobbin.open_studio_session(allow_materials=allow,
                                                                 include_surroundings=bool(args.get("surroundings", True))))
        new = sorted({p.name for p in parent.iterdir()} - before) if ok and parent.is_dir() else []
        return {"ok": ok, "error": err, "session": new[0] if new else None}
    if kind in ("import_session", "apply_session"):
        from .identity import PLACEMENT
        from .studio_sessions import session_parent
        sid = args.get("session")
        if not isinstance(sid, str) or not UUID.fullmatch(sid):
            raise ValueError("session must be a session UUID")
        if kind == "import_session":
            path = session_parent(root) / sid / "edit.blend"
            if not path.is_file():
                raise ValueError("that session has no saved edit.blend yet (press Save in the session window)")
            ok, err = _op(lambda: bpy.ops.bobbin.import_studio_preview(filepath=str(path)))
            return {"ok": ok, "error": err,
                    "previews": [o.name for o in context.scene.objects if o.get("studio_session") == sid]}
        shown = [o for o in context.scene.objects
                 if o.get("studio_session") == sid and o.type == "MESH" and o.bobbin.role == "REFERENCE"]
        if not shown:
            raise ValueError("import that session first: it has no preview in the open scene")
        _select(context, shown)
        ok, err = _op(lambda: bpy.ops.bobbin.apply_studio_preview())
        return {"ok": ok, "error": err,
                "placements": [o.get(PLACEMENT) for o in context.selected_objects] if ok else []}
    raise ValueError(f"unknown request kind {kind!r}")


def poll(context=None):
    """One inbox step. Returns the seconds until the next call, or None when the inbox is off."""
    from ..properties import world_dir
    from .world import active
    if not state["on"]:
        return None
    context = context or bpy.context
    root = world_dir(context)
    if not root or not (Path(root) / "store").is_dir():
        return 1.0
    box = inbox_dir(root)
    box.mkdir(exist_ok=True)
    _write(box / "heartbeat.json", {"version": 1, "time": time.time(), "pid": os.getpid(),
                                    "busy": state["pending"] is not None, "served": state["served"],
                                    "refused": state["refused"], "kinds": list(KINDS)})
    pending = state["pending"]
    if pending is not None:
        rid, task, extra = pending
        if task is not None and task.state == "running":
            return 0.25
        code = task.exit_code if task is not None and task.exit_code is not None else (
            0 if task is not None and task.state == "done" else None)
        _write(box / f"{rid}.result.json", {"id": rid, "completed": True, "ok": code == 0, "exit_code": code,
                                            "message": getattr(task, "message", ""), "before": extra["before"],
                                            "active_revision": active(root)})
        state["pending"] = None
        return 0.25
    waiting = sorted(p for p in box.glob("*.json") if not p.name.endswith(".result.json") and p.name != "heartbeat.json")
    if not waiting:
        return 0.5
    req = waiting[0]
    rid = req.stem
    try:
        if not ID.fullmatch(rid):
            raise ValueError("invalid request id")
        if req.stat().st_size > MAX_REQUEST:
            raise ValueError("request too large")
        doc = json.loads(req.read_text(encoding="utf-8"))
        req.unlink()
        if not isinstance(doc, dict) or doc.get("version") != 1 or doc.get("id") != rid or doc.get("kind") not in KINDS:
            raise ValueError("request needs version 1, its own id and a known kind")
        args = doc.get("args") or {}
        if not isinstance(args, dict):
            raise ValueError("args must be an object")
        state["last"] = f"{doc['kind']} {rid}"
        out = handle(context, root, doc["kind"], args)
        state["served"] += 1
        if isinstance(out, tuple):
            state["pending"] = (rid, out[1], out[2])
        else:
            _write(box / f"{rid}.result.json", dict(out, id=rid, completed=True))
    except (ValueError, OSError, TypeError, KeyError) as exc:
        if req.exists():
            req.unlink()
        state["refused"] += 1
        if ID.fullmatch(rid):
            _write(box / f"{rid}.result.json", {"id": rid, "completed": True, "ok": False, "refused": str(exc)})
    return 0.25


def _timer():
    try:
        return poll()
    except Exception as exc:  # noqa: BLE001 - a timer must not raise; switch off and report
        state["on"] = False
        print("WorldBuilder MCP inbox stopped:", exc)
        return None


def enable(on):
    state["on"] = bool(on)
    if on and not bpy.app.timers.is_registered(_timer):
        bpy.app.timers.register(_timer, first_interval=0.25, persistent=False)
    if not on and bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
