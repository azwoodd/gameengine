# SPDX-License-Identifier: GPL-3.0-or-later
"""Source manifest v2 and v2 delta/transaction packets from a neutral scene snapshot (pure Python, no bpy).

The Blender layer (services/scene.py) turns objects into a Snapshot; this module decides what to publish:

* full_manifest(): base manifest (geo_worker's source/manifest.json, if any) overlaid with the scene;
* delta_packet(): only the differences against the active revision index (docs/ASSET_CONTRACT_V1.md 3.1).
  A transform-only edit produces `placement` operations only, so revision.py stores no new objects.
"""
import copy
import math
import time

from .common import FEATURE_LISTS, basis, read_json, write_json

POSITION_TOLERANCE_M = 1e-4   # float32 Blender transforms vs. JSON float64 values
ROTATION_TOLERANCE = 1e-5
SCALE_TOLERANCE = 1e-6
STATE_REVISIONS_KEPT = 32


class Snapshot:
    """Everything the scene contributes to one publish, in source-manifest form (authoring axes)."""

    def __init__(self):
        self.materials = {}          # id -> source material record
        self.library_materials = set()  # ids of starter-library materials (deterministic records)
        self.assets = {}             # id -> source asset record
        self.placements = {}         # id -> source placement record
        self.collections = {}        # collection id -> sorted placement ids that are in it in the scene
        self.present = set()         # placement ids present in the scene scope
        self.features = {name: {} for name in FEATURE_LISTS}
        self.deletions = []          # placement ids explicitly deleted (tombstones)
        self.feature_deletions = []  # (list, id) explicitly deleted


def cell(runtime_m, cell_m):
    return [math.floor(runtime_m[0] / cell_m), math.floor(-runtime_m[2] / cell_m)]


def compile_placement(p, cell_m):
    """Same conversion as tools/assetc/assetc.py compile_placement()."""
    q = p["rotation_xyzw"]
    pos = basis(p["position_m"])
    return {"id": p["id"], "asset": p["asset"], "runtime_m": pos, "rotation_xyzw": basis(q[:3]) + [q[3]],
            "scale": p["scale"], "owner_cell": cell(pos, cell_m)}


def _quat_close(a, b):
    same = max(abs(x - y) for x, y in zip(a, b))
    flipped = max(abs(x + y) for x, y in zip(a, b))
    return min(same, flipped) <= ROTATION_TOLERANCE


def runtime_placement_close(a, b):
    return (a["asset"] == b["asset"] and abs(a["scale"] - b["scale"]) <= SCALE_TOLERANCE
            and max(abs(x - y) for x, y in zip(a["runtime_m"], b["runtime_m"])) <= POSITION_TOLERANCE_M
            and _quat_close(a["rotation_xyzw"], b["rotation_xyzw"]))


def source_placement_close(a, b):
    return (a["asset"] == b["asset"] and abs(a["scale"] - b["scale"]) <= SCALE_TOLERANCE
            and max(abs(x - y) for x, y in zip(a["position_m"], b["position_m"])) <= POSITION_TOLERANCE_M
            and _quat_close(a["rotation_xyzw"], b["rotation_xyzw"]))


def compile_feature(name, value, source_dir=None):
    """Runtime form of the feature kinds WorldBuilder authors (for comparison with the active index).
    None means "cannot compare": the feature is always sent."""
    if name == "spawns":
        return {"id": value["id"], "position_m": basis(value["position_m"]), "yaw_deg": value["yaw_deg"]}
    if name in ("interiors", "doors"):
        return copy.deepcopy(value)
    if name == "water":  # V1.2: authored in Blender
        from .authoring import compile_water
        return compile_water(value)
    if name == "vehicles" and source_dir is not None:
        from .authoring import compile_vehicle
        try:
            return compile_vehicle(value, source_dir)
        except (OSError, ValueError, KeyError):
            return None
    if name == "roads":  # V1.2: Road From Curve centre lines (traffic lanes); same as assetc v3
        road = copy.deepcopy(value)
        road["points_m"] = [basis(p) for p in value["points_m"]]
        return road
    return None


def _close_json(a, b, tol=1e-5):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_close_json(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close_json(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) <= tol
    return a == b


# ---- checks shared by both publish forms ----------------------------------------------------------------
def reference_problems(materials, assets, placements, collections):
    problems = []
    for a in assets.values():
        for m in a["materials"]:
            if m not in materials:
                problems.append(f"asset {a['id']} references material {m} that is neither in the scene nor the base manifest")
    for p in placements.values():
        if p["asset"] not in assets:
            problems.append(f"placement {p['id']} references asset {p['asset']} that is not available")
    owner = {}
    for cid, members in collections.items():
        for pid in members:
            if pid in owner and owner[pid] != cid:
                problems.append(f"placement {pid} is in two world collections ({owner[pid]}, {cid})")
            owner[pid] = cid
            if pid not in placements:
                problems.append(f"collection {cid} lists unknown placement {pid}")
    return problems


def _merge_collections(base, snap, excluded=()):
    groups = {cid: set(members) - set(excluded) for cid, members in (base or {}).items()}
    for cid, members in groups.items():
        scene_members = set(snap.collections.get(cid, ()))
        groups[cid] = {p for p in members if p not in snap.present or p in scene_members}
    for cid, members in snap.collections.items():
        groups.setdefault(cid, set()).update(members)
    return {cid: sorted(members) for cid, members in sorted(groups.items())}


def full_manifest(world_id, cell_m, snap, base=None, excluded=()):
    """Version-2 source manifest: base manifest records overlaid with the scene. Returns (manifest, problems).
    excluded (V1.4): base placements left out (generated buildings replaced by authored ones)."""
    problems = []
    if base is not None and (base.get("version") != 2 or base.get("id") != world_id):
        problems.append("base source/manifest.json is not a version-2 manifest of this world; it was ignored")
        base = None
    base = base or {}
    materials = {m["id"]: m for m in base.get("materials", [])}
    materials.update(snap.materials)
    assets = {a["id"]: a for a in base.get("assets", [])}
    assets.update(snap.assets)
    placements = {p["id"]: p for p in base.get("placements", []) if p["id"] not in excluded}
    for pid, p in snap.placements.items():
        prior = placements.get(pid)
        placements[pid] = prior if prior is not None and source_placement_close(prior, p) else p
    if snap.deletions or snap.feature_deletions:
        problems.append("explicit deletions cannot be published as a full snapshot; publish changes as a delta")
    collections = _merge_collections(base.get("collections"), snap, excluded)
    features = {}
    for name in FEATURE_LISTS:
        items = {f["id"]: f for f in (base.get("features") or {}).get(name, [])}
        items.update(snap.features.get(name, {}))
        features[name] = sorted(items.values(), key=lambda f: f["id"])
    problems += reference_problems(materials, assets, placements, collections)
    manifest = {"version": 2, "id": world_id, "cell_m": cell_m,
                "materials": sorted(materials.values(), key=lambda m: m["id"]),
                "assets": sorted(assets.values(), key=lambda a: a["id"]),
                "placements": sorted(placements.values(), key=lambda p: p["id"]),
                "collections": collections, "features": features}
    return manifest, problems


def delta_packet(world_id, index, snap, known=None, source_dir=None):
    """Version-2 transaction packet with only the changes against `index` (the active v3 revision).
    known: WorldBuilder's record of the source asset/material records behind that revision, or None.
    Returns (packet or None when nothing changed, summary dict, problems)."""
    problems = []
    if not index or index.get("version") != 3 or index.get("world") != world_id:
        return None, {}, ["the active revision is not a version-3 revision of this world; publish a full snapshot"]
    known = known or {}
    known_materials, known_assets = known.get("materials", {}), known.get("assets", {})
    cell_m = index["cell_m"]
    ops = {"material": [], "asset": [], "placement": [], "collection": [], "feature": [], "delete": []}
    for mid, record in sorted(snap.materials.items()):
        if mid not in index["materials"]:
            ops["material"].append({"kind": "material", "value": record})
        elif mid in known_materials:
            if known_materials[mid] != record:
                ops["material"].append({"kind": "material", "value": record})
        elif mid not in snap.library_materials:
            ops["material"].append({"kind": "material", "value": record})
    for aid, record in sorted(snap.assets.items()):
        if aid not in index["assets"] or known_assets.get(aid) != record:
            ops["asset"].append({"kind": "asset", "value": record})
    published = {p["id"]: p for p in index["placements"]}
    for pid, record in sorted(snap.placements.items()):
        prior = published.get(pid)
        if prior is None or not runtime_placement_close(prior, compile_placement(record, cell_m)):
            ops["placement"].append({"kind": "placement", "value": record})
    index_groups = {cid: set(m) for cid, m in index.get("collections", {}).items()}
    changes = {}
    for cid, members in snap.collections.items():
        members = set(members)
        current = index_groups.get(cid, set())
        attach = members - current
        detach = {p for p in current if p in snap.present and p not in members}
        if attach or detach or cid not in index_groups:
            changes[cid] = [attach, detach]
        for pid in attach:  # moved from a collection the scene does not hold
            for other, other_members in index_groups.items():
                if other != cid and other not in snap.collections and pid in other_members:
                    changes.setdefault(other, [set(), set()])[1].add(pid)
    for cid, (attach, detach) in sorted(changes.items()):
        ops["collection"].append({"kind": "collection", "id": cid, "attach": sorted(attach), "detach": sorted(detach)})
    for name in FEATURE_LISTS:
        published_features = {f["id"]: f for f in index.get("features", {}).get(name, [])}
        for fid, value in sorted(snap.features.get(name, {}).items()):
            runtime = compile_feature(name, value, source_dir)
            prior = published_features.get(fid)
            if prior is None or runtime is None or not _close_json(prior, runtime):
                ops["feature"].append({"kind": "feature", "list": name, "value": value})
    for pid in sorted(set(snap.deletions)):
        if pid in published:
            ops["delete"].append({"kind": "delete", "type": "placement", "id": pid})
        else:
            problems.append(f"deleted placement {pid} is not in the active revision; nothing to delete")
    for name, fid in sorted(set(snap.feature_deletions)):
        if any(f["id"] == fid for f in index.get("features", {}).get(name, [])):
            ops["delete"].append({"kind": "delete", "type": f"feature:{name}", "id": fid})
    operations = [op for kind in ("material", "asset", "placement", "collection", "feature", "delete") for op in ops[kind]]
    summary = {kind + "s": len(v) for kind, v in ops.items()}
    if not operations:
        return None, summary, problems
    return {"version": 2, "world": world_id, "kind": "transaction", "operations": operations}, summary, problems


# ---- WorldBuilder publish state (source/worldbuilder/state.json) ---------------------------------------
class State:
    """Which source records produced which revision (so deltas can skip unchanged assets), plus the mesh
    fingerprint -> exported GLB cache. The store, not this file, is the record of what was published."""

    def __init__(self, path):
        self.path = path
        data = read_json(path, None)
        if not isinstance(data, dict) or data.get("version") != 1:
            data = {"version": 1, "revisions": {}, "meshes": {}}
        self.data = data

    def known(self, revision):
        return self.data["revisions"].get(revision)

    def mesh(self, asset_id):
        return self.data["meshes"].get(asset_id)

    def set_mesh(self, asset_id, fingerprint, glb):
        self.data["meshes"][asset_id] = {"fingerprint": fingerprint, "glb": glb}

    def record_full(self, revision, manifest):
        self.data["revisions"][revision] = {
            "time": time.time(), "kind": "full",
            "assets": {a["id"]: a for a in manifest["assets"]},
            "materials": {m["id"]: m for m in manifest["materials"]}}
        self._trim()

    def record_delta(self, revision, parent, packet):
        base = copy.deepcopy(self.known(parent) or {"assets": {}, "materials": {}})
        for op in packet["operations"]:
            if op["kind"] == "asset":
                base["assets"][op["value"]["id"]] = op["value"]
            elif op["kind"] == "material":
                base["materials"][op["value"]["id"]] = op["value"]
        base.update(time=time.time(), kind="delta")
        self.data["revisions"][revision] = base
        self._trim()

    def record_rollback(self, revision):
        entry = self.known(revision)
        if entry is not None:
            entry["time"] = time.time()

    def _trim(self):
        revs = self.data["revisions"]
        for key in sorted(revs, key=lambda k: revs[k].get("time", 0))[:-STATE_REVISIONS_KEPT]:
            del revs[key]

    def save(self):
        write_json(self.path, self.data, indent=None)


EXIT_MESSAGES = {
    0: "Published: the new revision is selected in the store.",
    1: "Rejected: invalid input or validation failure. Nothing changed; the previous revision stays active.",
    2: "Internal error: revision.py rejected the command line (usage error). Nothing changed.",
    4: "Conflict: the active revision changed or another publisher holds the store lock. Nothing changed; "
       "refresh and publish again.",
    5: "Cancelled. Nothing was selected; the previous revision stays active.",
    6: "Compile/IO failure (native tool, GLB, texture or disk). Nothing changed; the previous revision stays active.",
}


def exit_message(code):
    return EXIT_MESSAGES.get(code, f"revision.py exited with unexpected code {code}; the previous revision stays active.")
