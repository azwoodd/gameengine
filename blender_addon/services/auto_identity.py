# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic identities for duplicated data (V1.4, brief §5).

Blender copies custom properties with the datablock, so Shift+D, Alt+D, copy/paste and Duplicate Collection
produce two datablocks claiming one WorldBuilder ID. V1.2/V1.3 found this only at publish time and asked for
Identify Copied Placement / Make Unique. Now the copies are given new IDs as soon as they appear:

  Shift+D    the new object gets a new placement ID; its new mesh (when Blender copies the mesh) a new asset ID
  Alt+D      the new object gets a new placement ID; the shared mesh keeps its asset ID (instancing kept)
  copies of materials, collections, rooms/portals/spawns (feature IDs), interiors and doors likewise

Which datablock keeps the ID: the one that held it before (remembered per Blender session by session_uid), else
the one whose name matches the name recorded when the ID was assigned (`bobbin_id_anchor`), else the plainest name
("Wall" before "Wall.001"). Valid, unique IDs are never touched. The check runs on file load, undo/redo and on
dependency-graph updates only when the number of objects, meshes, materials or collections changed - which every
duplication and paste does - so ordinary edits cost nothing. `resolve` is pure Python (tests/test_auto_identity.py).
"""
import re
import uuid

ANCHOR = "bobbin_id_anchor"   # prefix: "bobbin_id_anchor:<kind>" = datablock name when that ID was assigned
# Datablocks whose ID is derived from their content (e.g. baked vehicle wheels: identical wheels share one asset on
# purpose) carry this flag and are never "repaired" - two of them with one ID are the same asset, not a copy.
DERIVED = "bobbin_derived_id"
SUFFIX = re.compile(r"\.\d{3,}$")

# (bpy.data collection name, custom property key)
KEYS = (("objects", "bobbin_placement_id"), ("objects", "bobbin_feature_id"), ("objects", "bobbin_interior_id"),
        ("objects", "bobbin_door_id"), ("meshes", "bobbin_asset_id"), ("materials", "bobbin_material_id"),
        ("collections", "bobbin_collection_id"))


def resolve(members, previous_uid=None):
    """members: [(uid, name, anchor_name)] sharing one ID. Returns the uid that keeps it."""
    if previous_uid is not None and any(m[0] == previous_uid for m in members):
        return previous_uid
    anchored = [m for m in members if m[2] and m[1] == m[2]]
    if len(anchored) == 1:
        return anchored[0][0]
    pool = anchored or members
    return min(pool, key=lambda m: (SUFFIX.search(m[1]) is not None, len(m[1]), m[1]))[0]


def anchor_key(key):
    return f"{ANCHOR}:{key.replace('bobbin_', '').replace('_id', '')}"


# ---- Blender side -----------------------------------------------------------------------------------------------
_known = {}       # (key, id) -> session_uid of the datablock holding it
_counts = None
_busy = False
log = []          # recent changes, newest last (shown by the Identity panel / tests)


def _uid(block):
    return getattr(block, "session_uid", id(block))


def _counts_now(bpy):
    return tuple(len(getattr(bpy.data, coll)) for coll in ("objects", "meshes", "materials", "collections"))


def fix_duplicates(bpy, record=True):
    """Give every duplicate holder except one a fresh ID. Returns the number of IDs assigned."""
    changed = 0
    for coll, key in KEYS:
        groups = {}
        for block in getattr(bpy.data, coll):
            if block.library is not None or getattr(block, "override_library", None) is not None:
                continue
            if block.get(DERIVED):
                continue
            value = block.get(key)
            if isinstance(value, str) and value:
                groups.setdefault(value, []).append(block)
        akey = anchor_key(key)
        for value, blocks in groups.items():
            if len(blocks) == 1:
                b = blocks[0]
                _known[(key, value)] = _uid(b)
                if b.get(akey) is None:
                    b[akey] = b.name
                continue
            keeper = resolve([(_uid(b), b.name, b.get(akey)) for b in blocks], _known.get((key, value)))
            for b in blocks:
                if _uid(b) == keeper:
                    _known[(key, value)] = keeper
                    b[akey] = b.name if b.get(akey) is None else b[akey]
                    continue
                new = str(uuid.uuid4())
                b[key] = new
                b[akey] = b.name
                _known[(key, new)] = _uid(b)
                changed += 1
                if record:
                    log.append(f"{b.name}: new {key.replace('bobbin_', '').replace('_', ' ')} (copy of "
                               f"{next(x.name for x in blocks if _uid(x) == keeper)})")
    del log[:-50]
    return changed


def on_load(bpy):
    global _counts
    _known.clear()
    fix_duplicates(bpy)
    _counts = _counts_now(bpy)


def on_update(bpy):
    """Cheap unless the datablock counts changed (duplication, paste, undo, deletion)."""
    global _counts, _busy
    if _busy:
        return
    now = _counts_now(bpy)
    if now == _counts:
        return
    _busy = True
    try:
        fix_duplicates(bpy)
    finally:
        _busy = False
        _counts = _counts_now(bpy)


def register():
    import bpy
    from bpy.app.handlers import persistent

    @persistent
    def _load(_a=None, _b=None):
        on_load(bpy)

    @persistent
    def _update(_a=None, _b=None):
        on_update(bpy)

    @persistent
    def _undo(_a=None, _b=None):
        global _counts
        _counts = None          # undo/redo can bring copies back: check on the next update
        on_update(bpy)
    register.handlers = ((bpy.app.handlers.load_post, _load), (bpy.app.handlers.depsgraph_update_post, _update),
                         (bpy.app.handlers.undo_post, _undo), (bpy.app.handlers.redo_post, _undo))
    for lst, fn in register.handlers:
        lst.append(fn)


def unregister():
    for lst, fn in getattr(register, "handlers", ()):
        if fn in lst:
            lst.remove(fn)
    register.handlers = ()
