# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuildable readable names; never an identity authority or part of the published store."""
import json
from pathlib import Path

from .common import atomic_write, read_json, valid_uuid
from .identity import ASSET, PLACEMENT
from .source_status import foreign_world

MAX_BYTES = 64 << 20
LIMITS = {"placements": 262144, "assets": 16384, "collections": 16384}


def update(scene, root):
    root = Path(root).resolve()
    world = read_json(root / "world.json")
    if not isinstance(world, dict) or not valid_uuid(world.get("id")):
        raise ValueError("Choose a valid world project before refreshing Explorer names")
    path = root / "source/worldbuilder/names.json"
    if not path.resolve().is_relative_to(root):
        raise ValueError("Explorer names path escapes the selected world")
    if path.exists() and path.stat().st_size > MAX_BYTES:
        raise ValueError("Explorer names file exceeds the metadata budget")
    doc = read_json(path, {"version": 1, "placements": {}, "assets": {}, "collections": {}})
    if not isinstance(doc, dict) or doc.get("version") != 1:
        raise ValueError("Unsupported Explorer names file; previous file preserved")
    for key, limit in LIMITS.items():
        values = doc.get(key)
        if not isinstance(values, dict) or len(values) > limit or any(not valid_uuid(k) for k in values):
            raise ValueError("Invalid Explorer names index; previous file preserved")
    placements, assets, collections = {}, {}, {}
    mesh_owners = {}
    for obj in scene.objects:
        if obj.type != "MESH" or getattr(obj.bobbin, "role", "NONE") != "NONE" or foreign_world([obj], world["id"]):
            continue
        pid, aid = obj.get(PLACEMENT), obj.data.get(ASSET)
        if not valid_uuid(pid) or not valid_uuid(aid):
            continue  # refreshing labels must never assign or repair identities
        if pid in placements or (aid in mesh_owners and mesh_owners[aid] != obj.data):
            raise ValueError("Duplicate identity in scene; previous Explorer names preserved")
        mesh_owners[aid] = obj.data
        owners = sorted(obj.users_collection, key=lambda c: c.name)
        placements[pid] = {"name": obj.name, "collection": owners[0].name if owners else ""}
        assets[aid] = {"name": obj.data.name or obj.name}
        for coll in owners:
            cid = coll.get("bobbin_collection_id")
            if valid_uuid(cid):
                if cid in collections and collections[cid] != coll.name:
                    raise ValueError("Duplicate collection identity; previous Explorer names preserved")
                collections[cid] = coll.name
    # Unloaded chunks keep their labels; this sidecar is not a deletion or publishing mechanism.
    for key, values in (("placements", placements), ("assets", assets), ("collections", collections)):
        doc[key].update(values)
        if len(doc[key]) > LIMITS[key]:
            raise ValueError("Explorer names index exceeds its entry budget")
    data = json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("Explorer names file exceeds the metadata budget")
    atomic_write(path, data)
    return {key: len(values) for key, values in (("placements", placements), ("assets", assets), ("collections", collections))}
