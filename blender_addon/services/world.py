# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only views of a world project: world.json, chunk status, revision store and runtime acknowledgement.
Pure Python (no bpy). Results are cached by file modification time so panels can redraw cheaply."""
import json
import math
from pathlib import Path
import re
import time

from .common import FEATURE_LISTS, is_digest, read_json

CHUNK_DIR = re.compile(r"c_(-?\d+)_(-?\d+)")
_cache = {}


def _cached(key, paths, loader):
    stamp = []
    for p in paths:
        try:
            st = Path(p).stat()
            stamp.append((st.st_mtime_ns, st.st_size))
        except OSError:
            stamp.append(None)
    hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    value = loader()
    _cache[key] = (stamp, value)
    return value


def clear_cache():
    _cache.clear()


def world_info(world_dir):
    path = Path(world_dir) / "world.json"
    return _cached(("world", str(path)), [path], lambda: read_json(path))


def overrides(world_dir):
    path = Path(world_dir) / "source" / "overrides.json"
    return _cached(("overrides", str(path)), [path], lambda: read_json(path, {}) or {})


def _chunk_summary(folder):
    """Counts and status of one chunk. An unreadable chunk (bad encoding, malformed JSON) is reported as
    status "unreadable" with the error, so one bad file never hides the other chunks (V1.4 defect U01)."""
    try:
        doc = read_json(folder / "chunk.json") or {}
        conflicts = read_json(folder / "conflicts.json") or {}
    except (ValueError, OSError) as error:   # TextEncodingError and json.JSONDecodeError are ValueErrors
        return {"status": "unreadable", "error": str(error)[:400], "chunk": None, "world": None, "records": 0,
                "placements": 0, "features": 0, "record_ids": set(), "bounds_bng": None, "conflicts": 0,
                "generator": None}
    records = doc.get("records", [])
    placements = sum(1 for r in records if "placement" in r)
    return {"status": doc.get("status", "incomplete"), "chunk": doc.get("chunk"), "world": doc.get("world"),
            "records": len(records), "placements": placements, "features": len(records) - placements,
            "record_ids": {r.get("id") for r in records}, "bounds_bng": doc.get("bounds_bng"),
            "conflicts": len(conflicts.get("conflicts", [])), "generator": (doc.get("generator") or {}).get("version"),
            "mode": doc.get("mode", "full"),
            "references": sum(1 for r in records if r.get("kind") == "reference")}


def chunks(world_dir):
    """List chunks under source/chunks with status, counts, locked records and conflicts."""
    root = Path(world_dir) / "source" / "chunks"
    if not root.is_dir():
        return []
    locks = {entry.get("id") for entry in overrides(world_dir).get("locks", [])}
    out = []
    for folder in sorted(root.iterdir()):
        m = CHUNK_DIR.fullmatch(folder.name)
        if not m or not folder.is_dir():
            continue
        files = [folder / "chunk.json", folder / "conflicts.json"]
        summary = dict(_cached(("chunk", str(folder)), files, lambda f=folder: _chunk_summary(f)))
        summary["i"], summary["j"] = int(m.group(1)), int(m.group(2))
        summary["locked"] = len(summary["record_ids"] & locks)
        summary["name"] = folder.name
        out.append(summary)
    out.sort(key=lambda c: (c["j"], c["i"]))
    return out


def chunk_state_label(c):
    parts = [c["status"]]
    if c["locked"]:
        parts.append(f"{c['locked']} locked")
    if c["conflicts"]:
        parts.append(f"{c['conflicts']} conflicts")
    return ", ".join(parts)


def world_bounds(world_dir, world=None):
    """Authoring-frame XY bounds of the world: union of generated chunk bounds, else geo.json acquisition chunks.
    Returns (minx, miny, maxx, maxy) or None when the world declares no extent."""
    world = world or world_info(world_dir) or {}
    if not world:
        return None
    oe, on = world.get("origin_e", 0), world.get("origin_n", 0)
    boxes = [c["bounds_bng"] for c in chunks(world_dir) if c.get("bounds_bng")]
    if boxes:
        return (min(b[0] for b in boxes) - oe, min(b[1] for b in boxes) - on,
                max(b[2] for b in boxes) - oe, max(b[3] for b in boxes) - on)
    geo = read_json(Path(world_dir) / "geo.json") or {}
    size = world.get("chunk_m")
    picks = geo.get("acquire_chunks") or []
    if picks and size:
        return (min(i for i, _ in picks) * size, min(j for _, j in picks) * size,
                (max(i for i, _ in picks) + 1) * size, (max(j for _, j in picks) + 1) * size)
    return None


def chunk_of(x, y, chunk_m):
    return math.floor(x / chunk_m), math.floor(y / chunk_m)


# ---- revision store ---------------------------------------------------------------------------------------
def store_dir(world_dir):
    return Path(world_dir) / "store"


def active(world_dir):
    path = store_dir(world_dir) / "active"
    try:
        value = path.read_text("ascii").strip()
    except (OSError, UnicodeDecodeError):
        return "none"
    return value if is_digest(value) else "none"


def runtime_ack(world_dir):
    path = store_dir(world_dir) / "runtime_ack.json"
    try:
        value = read_json(path)
    except (ValueError, OSError):
        return None
    if isinstance(value, dict):
        try:
            value = dict(value, mtime=path.stat().st_mtime)
        except OSError:
            pass
        return value
    return None


def read_index(world_dir, digest):
    """Load one revision index (immutable, cached by digest)."""
    if not is_digest(digest):
        return None
    path = store_dir(world_dir) / "revisions" / digest
    key = ("index", str(path))
    hit = _cache.get(key)
    if hit:
        return hit[1]
    try:
        value = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    _cache[key] = (None, value)
    return value


def summarise(world_dir, digest):
    index = read_index(world_dir, digest)
    path = store_dir(world_dir) / "revisions" / digest
    try:
        stamp = path.stat().st_mtime
    except OSError:
        stamp = None
    if index is None:
        return {"digest": digest, "missing": True, "time": stamp}
    features = index.get("features") or {}
    return {"digest": digest, "version": index.get("version"), "parent": index.get("parent", "none"),
            "assets": len(index.get("assets", {})), "materials": len(index.get("materials", {})),
            "placements": len(index.get("placements", [])), "collections": len(index.get("collections", {})),
            "features": {k: len(features.get(k, [])) for k in FEATURE_LISTS}, "time": stamp,
            "time_text": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp)) if stamp else "?"}


def chain(world_dir, limit=200):
    """Revisions from the active one back along `parent`, newest first."""
    out, seen = [], set()
    digest = active(world_dir)
    while is_digest(digest) and digest not in seen and len(out) < limit:
        seen.add(digest)
        info = summarise(world_dir, digest)
        out.append(info)
        digest = info.get("parent", "none")
    return out


def all_revisions(world_dir):
    folder = store_dir(world_dir) / "revisions"
    if not folder.is_dir():
        return []
    names = [p.name for p in folder.iterdir() if is_digest(p.name)]
    return sorted((summarise(world_dir, n) for n in names), key=lambda r: r.get("time") or 0, reverse=True)
