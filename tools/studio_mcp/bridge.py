"""Read-only backend for local BobbinMill MCP. No SDK dependency, shell, or write operation."""
import json
import re
import subprocess
import tempfile
import threading
from pathlib import Path

DIGEST = re.compile(r"[0-9a-f]{64}")
KINDS = {"assets", "placements", "materials", "cells"}
OUTPUT_LIMIT = 2 * 1024 * 1024

def bounded_text(path, maximum):
    with Path(path).open("rb") as f:
        raw = f.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("File exceeds bounded inspection limit")
    return raw.decode("utf-8")

def find_names(world_root, query="", limit=50):
    """Placements whose readable name contains `query`, from WorldBuilder's names.json (for people and agents; the
    UUID stays the identity). Empty when the world has no names yet."""
    try:
        doc = json.loads(bounded_text(Path(world_root) / "source" / "worldbuilder" / "names.json", 16 << 20))
        rows = doc["placements"]
        needle = query.lower()
        found = [{"id": pid, "name": v["name"], "collection": v.get("collection", "")} for pid, v in rows.items()
                 if isinstance(v, dict) and isinstance(v.get("name"), str) and needle in v["name"].lower()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"matches": 0, "entries": []}
    found.sort(key=lambda e: (e["name"], e["id"]))
    return {"matches": len(found), "entries": found[:limit]}

class WorldBridge:
    def __init__(self, world, catalogue):
        self.root = Path(world).resolve(strict=True)
        self.store = (self.root / "store").resolve(strict=True)
        self.catalogue = Path(catalogue).resolve(strict=True)
        if not self.catalogue.is_file() or not self.store.is_dir():
            raise ValueError("Supply the compiled bobbin_catalogue executable and world directory")
        if self.catalogue.name.lower() not in ("bobbin_catalogue", "bobbin_catalogue.exe"):
            raise ValueError("Catalogue executable must be bobbin_catalogue")
        self.lock = threading.Lock()

    def active(self):
        value = bounded_text(self.store / "active", 256).strip()
        if not DIGEST.fullmatch(value):
            raise ValueError("Invalid active revision pointer")
        return value

    def status(self):
        desired = self.active()
        try:
            runtime = json.loads(bounded_text(self.store / "runtime_status.json", 65536))
            if not isinstance(runtime, dict):
                raise ValueError("Invalid runtime status")
            age = max(0.0, __import__("time").time() - (self.store / "runtime_status.json").stat().st_mtime)
            return {"desired_revision": desired, "runtime_status": runtime,
                    "status_file_age_seconds": round(age, 2),
                    "runtime_status_stale": age > 5.0,
                    "revision_matches": runtime.get("active_revision") == desired}
        except FileNotFoundError:
            return {"desired_revision": desired, "runtime_status": None,
                    "runtime_status_stale": True, "revision_matches": False}

    def search(self, kind, query="", limit=50):
        if kind == "names" and isinstance(query, str) and len(query) <= 256 and type(limit) is int and 1 <= limit <= 100:
            return find_names(self.root, query, limit)
        if kind not in KINDS or not isinstance(query, str) or len(query) > 256 or "\x00" in query:
            raise ValueError("Invalid query or catalogue type")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100")
        # One catalogue subprocess at a time, no caller-supplied path, flags or shell.
        if not self.lock.acquire(blocking=False):
            raise RuntimeError("Catalogue busy; retry later")
        try:
            before = self.active()
            with tempfile.TemporaryFile() as out:
                result = subprocess.run([str(self.catalogue), str(self.store), kind, query, str(limit)],
                                        stdout=out, stderr=subprocess.DEVNULL, shell=False, timeout=30)
                out.seek(0)
                raw = out.read(OUTPUT_LIMIT + 1)
            if len(raw) > OUTPUT_LIMIT:
                raise ValueError("Catalogue response exceeds limit; narrow query")
            data = json.loads(raw)
            if result.returncode or not isinstance(data, dict) or data.get("ok") is not True:
                raise RuntimeError("Catalogue inspection failed")
            if before != data.get("revision") or before != self.active():
                raise RuntimeError("Revision changed during query; retry")
            return data
        finally:
            self.lock.release()

    def entity(self, placement_id):
        import uuid
        try:
            valid = isinstance(placement_id, str) and str(uuid.UUID(placement_id)) == placement_id
        except (ValueError, TypeError, AttributeError):
            valid = False
        if not valid:
            raise ValueError("Placement ID must be a canonical UUID")
        result = self.search("placements", placement_id, 100)
        found = [row for row in result["entries"] if row.get("id") == placement_id]
        if len(found) != 1:
            raise ValueError("Placement not found in active revision")
        return {"revision": result["revision"], "placement": found[0],
                "payloads_verified": False}


# ---- V1.5 write access: Studio and WorldBuilder inboxes ------------------------------------------------------
# Studio (--studio-inbox) and WorldBuilder ("Accept Engine MCP Requests") each read one request file at a time from
# store/<inbox>/ and answer with <id>.result.json. The bridge only writes request files built from validated,
# whitelisted fields: no paths, code or shell. WorldBuilder stays the only publisher.
import os
import sys
import time
import uuid as _uuid

STUDIO_STEPS = {"select", "select_first_instance", "pick_screen", "camera", "frame", "map_cell", "inspect",
                "send_to_blender", "view", "tool", "transform", "undo", "redo", "revert_edits", "edits", "send_edits",
                "screenshot", "wait_streaming", "wait_revision", "geographic_preview", "status", "drop_to_ground", "window_picture", "select_windows", "stage_delete", "stage_duplicate"}
WB_KINDS = {"apply_studio_edits", "validate", "publish_selected", "rollback", "open_session", "import_session",
            "apply_session"}
NAME = re.compile(r"[0-9A-Za-z][0-9A-Za-z_-]{0,63}")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
BACKENDS = ("d3d11", "d3d12", "vulkan")
HEARTBEAT_FRESH_S = 3.0
STUDIO_SECONDS = 3600            # the guard's own maximum; open Studio again to continue


def _request_id():
    return f"{time.time_ns():020d}-{_uuid.uuid4().hex[:8]}"


def _drop(folder, doc):
    folder.mkdir(exist_ok=True)
    tmp = folder / (doc["id"] + ".tmp")
    tmp.write_text(json.dumps(doc), encoding="utf-8")
    os.replace(tmp, folder / (doc["id"] + ".json"))


def _heartbeat(folder):
    try:
        doc = json.loads(bounded_text(folder / "heartbeat.json", 8192))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("time"), (int, float)):
        return None
    doc["age_seconds"] = round(max(0.0, time.time() - doc["time"]), 2)
    doc["alive"] = doc["age_seconds"] < HEARTBEAT_FRESH_S
    return doc


def _await(folder, rid, timeout):
    path = folder / (rid + ".result.json")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            try:
                doc = json.loads(bounded_text(path, OUTPUT_LIMIT))
            except ValueError:
                doc = None                      # being replaced; read again
            if isinstance(doc, dict) and (doc.get("completed") or doc.get("failed")):
                path.unlink(missing_ok=True)
                return doc
        time.sleep(0.1)
    raise TimeoutError(f"no answer to request {rid} within {timeout:.0f} s (it may still run)")


def _check_step(step):
    if not isinstance(step, dict) or step.get("do") not in STUDIO_STEPS:
        raise ValueError(f"step not allowed: {step.get('do') if isinstance(step, dict) else step!r}")
    for key in ("path", "out"):
        if key in step:
            v = step[key]
            ext = ".png" if key == "path" else ".json"
            if not (isinstance(v, str) and v.endswith(ext) and NAME.fullmatch(v[:-len(ext)])):
                raise ValueError(f"{key} must be a bare name{ext}")
    ids = step.get("placements")
    if ids is not None and not (step["do"] == "select" and isinstance(ids, list) and 1 <= len(ids) <= 256
                                and all(isinstance(i, str) and UUID_RE.fullmatch(i) for i in ids)):
        raise ValueError("placements must be 1..256 placement UUIDs of a select step")
    if len(json.dumps(step)) > (16384 if ids else 4096):
        raise ValueError("step too large")
    return step


class WriteBridge(WorldBridge):
    """WorldBridge plus control of a running Studio and requests to WorldBuilder (opt-in at both ends)."""

    def __init__(self, world, catalogue, studio_exe=None):
        super().__init__(world, catalogue)
        self.studio_box = self.store / "studio_inbox"
        self.wb_box = self.store / "worldbuilder_inbox"
        self.captures = self.root / "studio_captures"
        self.studio_exe = None
        if studio_exe:
            exe = Path(studio_exe).resolve(strict=True)
            if exe.name.lower() not in ("bobbinmill", "bobbinmill.exe"):
                raise ValueError("Studio executable must be BobbinMill")
            self.studio_exe = exe
        self.studio_lock = threading.Lock()

    def links(self):
        return {"studio": _heartbeat(self.studio_box), "worldbuilder": _heartbeat(self.wb_box)}

    def status(self):
        out = super().status()
        out.update(self.links())
        return out

    def history(self, limit=20):
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("limit must be 1..50")
        revs = [p for p in (self.store / "revisions").iterdir() if DIGEST.fullmatch(p.name)]
        revs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return {"active": self.active(), "revisions": [{"revision": p.name, "time": p.stat().st_mtime}
                                                       for p in revs[:limit]]}

    def studio_open(self, backend="d3d11"):
        if self.studio_exe is None:
            raise ValueError("the server was started without --studio-exe")
        if backend not in BACKENDS:
            raise ValueError(f"backend must be one of {BACKENDS}")
        hb = _heartbeat(self.studio_box)
        if hb and hb["alive"]:
            return {"already_running": True, "heartbeat": hb}
        # Same resource rules as every heavy job: preflight (refuse when the machine is busy), then scripts/guard.py
        # (CPU/memory caps, 89% whole-system ceiling, one heavy job at a time) for at most STUDIO_SECONDS.
        repo = Path(__file__).resolve().parents[2]
        pre = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              str(repo / "scripts" / "windows" / "Test-Preflight.ps1")], shell=False,
                             capture_output=True, text=True, timeout=60)
        if pre.returncode != 0:
            raise RuntimeError("machine busy, Studio not started: " + pre.stdout.strip().splitlines()[0])
        proc = subprocess.Popen([sys.executable, "-B", str(repo / "scripts" / "guard.py"),
                                 "--timeout", str(STUDIO_SECONDS), "--",
                                 str(self.studio_exe), "--studio", "--world", str(self.root), "--backend", backend,
                                 "--studio-inbox"], cwd=str(repo), shell=False, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            hb = _heartbeat(self.studio_box)
            if hb and hb["alive"] and hb.get("time", 0) > time.time() - 2:
                return {"started": True, "pid": proc.pid, "heartbeat": hb}
            if proc.poll() is not None:
                raise RuntimeError(f"Studio exited with code {proc.returncode}")
            time.sleep(0.25)
        raise TimeoutError("Studio did not answer within 60 s")

    def studio(self, steps, timeout=60.0):
        if not isinstance(steps, list) or not 1 <= len(steps) <= 32:
            raise ValueError("1..32 steps")
        steps = [_check_step(dict(s)) for s in steps]
        if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 300:
            raise ValueError("timeout must be 1..300 s")
        hb = _heartbeat(self.studio_box)
        if not hb or not hb["alive"]:
            raise RuntimeError("Studio is not running with --studio-inbox (studio_open, or start it with the "
                               "Start-StudioMcp script)")
        if not self.studio_lock.acquire(blocking=False):
            raise RuntimeError("another Studio request is running; retry")
        try:
            rid = _request_id()
            _drop(self.studio_box, {"version": 1, "id": rid, "steps": steps})
            result = _await(self.studio_box, rid, timeout)
        finally:
            self.studio_lock.release()
        shots = []
        for s in steps:
            if s["do"] in ("screenshot",) or (s["do"] == "inspect" and "out" in s):
                p = self.captures / s.get("path", s.get("out"))
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and not p.is_file():
                    time.sleep(0.1)
                shots.append(str(p) if p.is_file() else None)
        result["captures"] = shots
        return result

    def worldbuilder(self, kind, args=None, timeout=600.0):
        if kind not in WB_KINDS:
            raise ValueError(f"kind must be one of {sorted(WB_KINDS)}")
        args = dict(args or {})
        if "placements" in args:
            ids = args["placements"]
            if not isinstance(ids, list) or not 1 <= len(ids) <= 256 or not all(
                    isinstance(i, str) and UUID_RE.fullmatch(i) for i in ids):
                raise ValueError("placements must be 1..256 placement UUIDs")
        for key in ("revision", "expect_revision"):
            if key in args and not (isinstance(args[key], str) and DIGEST.fullmatch(args[key])):
                raise ValueError(f"{key} must be a 64-hex revision digest")
        if "session" in args and not (isinstance(args["session"], str) and UUID_RE.fullmatch(args["session"])):
            raise ValueError("session must be a session UUID")
        unknown = set(args) - {"placements", "revision", "expect_revision", "allow_materials", "surroundings", "session"}
        if unknown:
            raise ValueError(f"unknown arguments {sorted(unknown)}")
        hb = _heartbeat(self.wb_box)
        if not hb or not hb["alive"]:
            raise RuntimeError("WorldBuilder is not accepting requests: in Blender press WorldBuilder > Bobbin Mill > "
                               "Accept Engine MCP Requests (with this world chosen)")
        rid = _request_id()
        _drop(self.wb_box, {"version": 1, "id": rid, "kind": kind, "args": args})
        return _await(self.wb_box, rid, timeout)

    def wait_for_ack(self, revision, timeout=120.0):
        if not (isinstance(revision, str) and DIGEST.fullmatch(revision)):
            raise ValueError("revision must be a 64-hex digest")
        if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 300:
            raise ValueError("timeout must be 1..300 s")
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                last = json.loads(bounded_text(self.store / "runtime_ack.json", 65536))
            except (OSError, ValueError):
                last = None
            if isinstance(last, dict) and last.get("revision") == revision and last.get("state") in ("active", "rejected"):
                return {"acknowledged": last.get("state") == "active", "ack": last}
            time.sleep(0.25)
        return {"acknowledged": False, "ack": last, "timed_out": True}
