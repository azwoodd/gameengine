# SPDX-License-Identifier: GPL-3.0-or-later
"""Chunk manager and batch generation planning (V1.4 brief §10). Pure Python (no bpy): tests/test_chunk_manager.py.

Chunk states, from what is on disk and what the scene says:

  not_acquired  outside the acquired geographic area (geo.json acquire_chunks + margin): expand the world first
  available     inside the acquired area, not generated
  generating    in the running batch (current chunk)
  generated     chunk.json complete on disk
  loaded        generated and its collection is in the Blender scene
  modified      loaded with edits not yet published (or parked with edits)
  published     its chunk collection is in the active revision
  failed        the last batch attempt failed (message kept)
  locked        it holds records locked in source/overrides.json (regeneration keeps them)

A chunk can be several at once (generated + loaded + modified + locked); `primary` picks the one to show.

Batches are planned here and persisted in source/worldbuilder/batch.json, so a paused, cancelled or interrupted
batch (Blender closed) can be resumed. A completed chunk is never in a queue unless the user explicitly asks for
regeneration (force).
"""
import json
import os
from pathlib import Path
import time

STATES = ("not_acquired", "available", "generating", "generated", "loaded", "modified", "published", "failed",
          "locked")
STATE_LABELS = {"not_acquired": "Not acquired", "available": "Available", "generating": "Generating",
                "generated": "Generated", "loaded": "Loaded", "modified": "Modified", "published": "Published",
                "failed": "Failed", "locked": "Locked"}
# display priority: the most important fact first
PRIORITY = ("generating", "failed", "modified", "loaded", "published", "generated", "available", "not_acquired")
MODES = ("full", "blockout", "reference", "terrain")
DEFAULT_SECONDS = 60.0              # per chunk, before any history exists
DEFAULT_BYTES = 40 << 20
BATCH_VERSION = 1


def context_box(world, i, j):
    """BNG [minE, minN, maxE, maxN] of chunk (i, j) with its buffer (same as geo_worker/grid.py)."""
    w, m = world["chunk_m"], world.get("buffer_m", 0)
    x, y = world["origin_e"] + i * w, world["origin_n"] + j * w
    return [x - m, y - m, x + w + m, y + w + m]


def acquired_box(world, geo):
    """The acquired area (geo_worker/acquire.py acquisition_bounds), or None before acquisition."""
    picks = (geo or {}).get("acquire_chunks") or []
    if not picks:
        return None
    boxes = [context_box(world, i, j) for i, j in picks]
    m = (geo or {}).get("acquire_margin_m", 0)
    return [min(b[0] for b in boxes) - m, min(b[1] for b in boxes) - m,
            max(b[2] for b in boxes) + m, max(b[3] for b in boxes) + m]


def is_available(world, geo, i, j):
    box = acquired_box(world, geo)
    if box is None:
        return False
    c = context_box(world, i, j)
    return c[0] >= box[0] - 1e-6 and c[1] >= box[1] - 1e-6 and c[2] <= box[2] + 1e-6 and c[3] <= box[3] + 1e-6


def acquired_chunks(world, geo):
    """Every chunk whose buffered context lies inside the acquired area."""
    box = acquired_box(world, geo)
    if box is None:
        return []
    w, m = world["chunk_m"], world.get("buffer_m", 0)
    i0 = int((box[0] + m - world["origin_e"]) // w) - 1
    i1 = int((box[2] - m - world["origin_e"]) // w) + 1
    j0 = int((box[1] + m - world["origin_n"]) // w) - 1
    j1 = int((box[3] - m - world["origin_n"]) // w) + 1
    return [(i, j) for j in range(j0, j1 + 1) for i in range(i0, i1 + 1) if is_available(world, geo, i, j)]


def rect(i0, j0, i1, j1):
    """Chunks of an inclusive rectangle (corners in any order), row by row from the south-west."""
    ia, ib = sorted((int(i0), int(i1)))
    ja, jb = sorted((int(j0), int(j1)))
    if (ib - ia + 1) * (jb - ja + 1) > 4096:
        raise ValueError("a rectangle of more than 4096 chunks")
    return [(i, j) for j in range(ja, jb + 1) for i in range(ia, ib + 1)]


def rows(world, geo, disk, loaded=(), modified=(), published=(), generating=None, failed=None, extra=()):
    """{(i, j): {"flags": set, "primary": state, ...}} for every chunk that is acquired, on disk, loaded or in
    `extra` (e.g. a selection). disk: worldinfo.chunks() entries ({"i", "j", "status", "locked", ...})."""
    failed = failed or {}
    on_disk = {(c["i"], c["j"]): c for c in disk}
    keys = set(acquired_chunks(world, geo)) | set(on_disk) | set(map(tuple, loaded)) | set(map(tuple, extra))
    out = {}
    for key in keys:
        flags = set()
        c = on_disk.get(key)
        if c is not None and c.get("status") == "complete":
            flags.add("generated")
        elif is_available(world, geo, *key):
            flags.add("available")
        else:
            flags.add("not_acquired")
        if c is not None and c.get("locked"):
            flags.add("locked")
        if key in set(map(tuple, loaded)):
            flags.add("loaded")
        if key in set(map(tuple, modified)):
            flags.add("modified")
        if key in set(map(tuple, published)):
            flags.add("published")
        if generating is not None and tuple(generating) == key:
            flags.add("generating")
        if f"{key[0]},{key[1]}" in failed:
            flags.add("failed")
        primary = next(s for s in PRIORITY if s in flags)
        out[key] = {"flags": flags, "primary": primary, "mode": (c or {}).get("mode") or ("full" if c else None),
                    "placements": (c or {}).get("placements", 0), "error": failed.get(f"{key[0]},{key[1]}")}
    return out


def plan_batch(targets, state_rows, force=False):
    """(queue, skipped {key: reason}) for generating `targets` in order: completed chunks are skipped unless
    `force` (explicit regeneration), unacquired chunks are refused, duplicates dropped."""
    queue, skipped, seen = [], {}, set()
    for key in map(tuple, targets):
        if key in seen:
            continue
        seen.add(key)
        r = state_rows.get(key)
        flags = r["flags"] if r else {"not_acquired"}
        if "not_acquired" in flags:
            skipped[key] = "outside the acquired area (Expand World first)"
        elif "generated" in flags and not force:
            skipped[key] = "already generated (regenerate explicitly to replace it)"
        elif "generated" in flags and "modified" in flags:
            skipped[key] = "loaded with unpublished edits: publish or unload them before regenerating"
        else:
            queue.append(key)
    return queue, skipped


def missing(state_rows):
    """Acquired chunks that are not generated yet (Generate All Missing)."""
    return sorted((k for k, r in state_rows.items() if "available" in r["flags"]), key=lambda k: (k[1], k[0]))


# ---- expansion ---------------------------------------------------------------------------------------------
def expanded_geo(geo, keys):
    """(new geo.json dict, added chunks) with `keys` added to the acquired chunks. Everything else is kept: world
    UUID, origin and H0 live in world.json and are never touched; existing chunk coordinates stay valid (expansion
    in any direction, negative included); the vector alignment is not recalibrated (see Acquire)."""
    picks = [tuple(k) for k in (geo.get("acquire_chunks") or [])]
    have = set(picks)
    added = [tuple(k) for k in keys if tuple(k) not in have]
    if len(have) + len(added) > 4096:
        raise ValueError("more than 4096 acquired chunks")
    new = dict(geo)
    new["acquire_chunks"] = [list(k) for k in sorted(have | set(added), key=lambda k: (k[1], k[0]))]
    if added:
        new.setdefault("expansions", []).append({"date": time.strftime("%Y-%m-%d"),
                                                "added": [list(k) for k in sorted(added, key=lambda k: (k[1], k[0]))]})
    return new, added


# ---- persistent batch ------------------------------------------------------------------------------------
def batch_path(world_dir):
    return Path(world_dir) / "source" / "worldbuilder" / "batch.json"


def new_batch(queue, mode="full", force=False):
    return {"version": BATCH_VERSION, "mode": mode, "force": bool(force), "status": "queued",
            "queue": [list(k) for k in queue], "done": [], "failed": {}, "skipped": {}, "timings": {},
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "assembled": False}


def load_batch(world_dir):
    try:
        data = json.loads(batch_path(world_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == BATCH_VERSION else None


def save_batch(world_dir, batch):
    path = batch_path(world_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(batch, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def remaining(batch):
    """Chunks of the batch not yet done (failed ones included, so Retry/Resume picks them up)."""
    done = {tuple(k) for k in batch.get("done", [])}
    return [tuple(k) for k in batch.get("queue", []) if tuple(k) not in done]


def resumable(batch):
    return bool(batch) and batch.get("status") in ("paused", "cancelled", "interrupted", "running", "failed") \
        and bool(remaining(batch))


def record_result(batch, key, ok, seconds, message=None):
    k = f"{key[0]},{key[1]}"
    batch["timings"][k] = round(float(seconds), 2)
    if ok:
        if list(key) not in batch["done"]:
            batch["done"].append(list(key))
        batch["failed"].pop(k, None)
    else:
        batch["failed"][k] = (message or "failed")[:400]


# ---- estimates -------------------------------------------------------------------------------------------
def folder_bytes(folder):
    total = 0
    for root, _dirs, files in os.walk(folder):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def estimate(n, timings=None, sizes=None):
    """(seconds, bytes) for generating `n` chunks from earlier timings (batch.json) and chunk folder sizes;
    defaults before any history exists. Rough: terrain complexity and building density vary by area."""
    t = [float(v) for v in (timings or {}).values() if v and v > 0]
    s = [int(v) for v in (sizes or []) if v and v > 0]
    per_s = sum(t) / len(t) if t else DEFAULT_SECONDS
    per_b = sum(s) / len(s) if s else DEFAULT_BYTES
    return n * per_s, int(n * per_b)


def describe_estimate(seconds, nbytes):
    m = seconds / 60.0
    when = f"{m:.0f} min" if m >= 1.5 else f"{seconds:.0f} s"
    return f"about {when}, {nbytes / (1 << 20):.0f} MiB on disk"
