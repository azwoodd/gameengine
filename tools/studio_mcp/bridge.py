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
