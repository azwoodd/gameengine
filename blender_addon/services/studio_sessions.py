# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated, non-publishing Studio edit sessions. Session files are never authoritative."""
import json
import math
import uuid
from pathlib import Path
from .studio_sync import canonical_uuid, DIGEST, read_bounded

SESSION_VERSION = 1
EDITABLE_NAME = "BM_EDITABLE"
MAX_DESCRIPTOR = 16384

def session_parent(world_dir):
    return Path(world_dir).resolve() / "studio_sessions"

def create_directory(world_dir):
    parent = session_parent(world_dir)
    parent.mkdir(exist_ok=True)
    path = parent / str(uuid.uuid4())
    path.mkdir()
    return path

def write_descriptor(path, packet, matrix, source_fingerprint):
    descriptor = {
        "version": SESSION_VERSION, "session": path.name,
        "selection": packet, "source_matrix": [list(row) for row in matrix],
        "source_fingerprint": source_fingerprint,
    }
    # A new directory belongs to this session only. No existing file is replaced.
    with (path / "session.json").open("x", encoding="utf-8") as f:
        json.dump(descriptor, f, indent=2, allow_nan=False)
    return descriptor

def load_descriptor(world_dir, edited_file):
    root = Path(world_dir).resolve()
    edited = Path(edited_file).resolve()
    parent = session_parent(root).resolve()
    if edited.name != "edit.blend" or edited.parent.parent != parent or not canonical_uuid(edited.parent.name):
        raise ValueError("Choose edit.blend in this world's studio_sessions folder")
    doc = json.loads(read_bounded(edited.parent / "session.json", MAX_DESCRIPTOR))
    if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc["version"] != SESSION_VERSION or doc.get("session") != edited.parent.name:
        raise ValueError("Invalid edit session descriptor")
    packet = doc.get("selection")
    if not isinstance(packet, dict) or set(packet) != {"version", "world", "revision", "placement", "asset"} or type(packet["version"]) is not int or packet["version"] != 1:
        raise ValueError("Invalid edit session selection")
    if any(not canonical_uuid(packet[key]) for key in ("world", "placement", "asset")):
        raise ValueError("Invalid edit session identity")
    if not isinstance(packet["revision"], str) or not DIGEST.fullmatch(packet["revision"]):
        raise ValueError("Invalid edit session revision")
    world = json.loads(read_bounded(root / "world.json", 1 << 20))
    if world.get("id") != packet["world"]:
        raise ValueError("Edit session belongs to a different world")
    if read_bounded(root / "store" / "active", 256).strip() != packet["revision"]:
        raise ValueError("Edit session is stale; reopen from the current revision before importing")
    matrix = doc.get("source_matrix")
    if not isinstance(matrix, list) or len(matrix) != 4 or any(not isinstance(row, list) or len(row) != 4 or any(type(x) not in (int, float) or not math.isfinite(x) for x in row) for row in matrix):
        raise ValueError("Invalid edit session transform")
    h = doc.get("source_fingerprint")
    if not isinstance(h, str) or not DIGEST.fullmatch(h):
        raise ValueError("Invalid source fingerprint")
    if not edited.is_file():
        raise ValueError("Save the isolated Blender file before importing")
    return doc
