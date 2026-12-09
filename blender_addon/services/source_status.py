# SPDX-License-Identifier: GPL-3.0-or-later
"""V1.5 source-versus-published status and world-target safeguards.

The store (store/active -> store/revisions/<digest>) is the record of what is published; WorldBuilder's
state.json remembers the geometry fingerprint each asset was exported with. Comparing the scene with both tells
the user, per object, whether it is published and unchanged, changed since publishing, not published, or a
reference that is never published - before they press Publish.

World target: chunk collections carry an ID derived from their world's ID. An object loaded from another world's
chunks must never be published into this one (it would duplicate or overwrite unrelated content)."""
import json
from pathlib import Path

from .common import chunk_collection_id, is_digest
from .identity import ASSET, PLACEMENT

COLLECTION_ID = "bobbin_collection_id"
MAX_REVISION_BYTES = 256 << 20
STATES = ("published", "changed", "moved", "new asset", "not published", "reference", "other world")
_cache = {}
last = {"world": "", "revision": "", "counts": {}, "objects": {}}


def foreign_world(objects, world_id):
    """Problems for objects that belong to chunk collections of a different world."""
    problems = []
    for obj in objects:
        for coll in obj.users_collection:
            ij = coll.get("bobbin_chunk")
            cid = coll.get(COLLECTION_ID)
            if ij is None or not isinstance(cid, str):
                continue
            try:
                i, j = int(ij[0]), int(ij[1])
            except (TypeError, ValueError, IndexError):
                continue
            if cid != chunk_collection_id(world_id, i, j):
                problems.append(f"{obj.name}: loaded from chunk c_{i}_{j} of a different world (collection "
                                f"{coll.name}); this world's publish refuses it - load the chunk from this world")
                break
    return problems


def published(root):
    """(revision digest, {placement id: placement}, {asset id}) of the active revision, cached by file time."""
    root = Path(root)
    try:
        head = (root / "store" / "active").read_text("ascii").strip()
    except OSError:
        return "none", {}, set()
    if not is_digest(head):
        return "none", {}, set()
    path = root / "store" / "revisions" / head
    try:
        stat = path.stat()
    except OSError:
        return head, {}, set()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if _cache.get("key") != key:
        if stat.st_size > MAX_REVISION_BYTES:
            raise ValueError("active revision too large to inspect")
        doc = json.loads(path.read_bytes())
        _cache.update(key=key, placements={p["id"]: p for p in doc.get("placements", [])},
                      assets=set(doc.get("assets", {})))
    return head, _cache["placements"], _cache["assets"]


def _runtime(position_m):
    x, y, z = position_m
    return (x, z, -y)


def classify(obj, placements, assets, state, world_id):
    from .scene import IMPORT_FP, fingerprint, placement_record
    if obj.type != "MESH":
        return None
    if obj.bobbin.role != "NONE":
        return "reference"
    if foreign_world([obj], world_id):
        return "other world"
    pid, aid = obj.get(PLACEMENT), obj.data.get(ASSET)
    if not pid or pid not in placements:
        return "not published"
    if not aid or aid not in assets:
        return "new asset"
    known = (state or {}).get("meshes", {}).get(aid, {}).get("fingerprint") or obj.data.get(IMPORT_FP)
    if known and fingerprint(obj.data, obj) != known:
        return "changed"
    p = placements[pid]
    rec = placement_record(obj)
    if p.get("asset") != aid:
        return "new asset"
    if "runtime_m" in p and max(abs(a - b) for a, b in zip(_runtime(rec["position_m"]), p["runtime_m"])) > 0.01:
        return "moved"
    if abs(float(p.get("scale", 1.0)) - rec["scale"]) > 1e-4:
        return "moved"
    q1, q2 = rec["rotation_xyzw"], p.get("rotation_xyzw", [0.0, 0.0, 0.0, 1.0])
    # runtime quaternions are the authoring rotation re-expressed in the Y-up frame; compare the angle only
    if abs(abs(q1[3]) - abs(q2[3])) > 1e-4:
        return "moved"
    return "published"


def status(context, objects):
    from ..properties import world_dir
    from .common import read_json
    root = world_dir(context)
    if not root:
        raise ValueError("Choose the world project first")
    world = read_json(Path(root) / "world.json")
    head, placements, assets = published(root)
    state = read_json(Path(root) / "source" / "worldbuilder" / "state.json", None)
    result = {}
    for obj in objects:
        s = classify(obj, placements, assets, state, world["id"])
        if s is not None:
            result[obj.name] = s
    counts = {k: sum(1 for v in result.values() if v == k) for k in STATES}
    last.update(world=str(world.get("name") or world["id"]), revision=head, counts=counts, objects=result)
    return head, counts, result
