"""V1.4 automatic identities in Blender (brief §5). Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wi/config BLENDER_USER_SCRIPTS=/tmp/wi/scripts BLENDER_USER_EXTENSIONS=/tmp/wi/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_identity.py -- \
        --zip dist/WorldBuilder_V1.4.zip

Shift+D, Alt+D, a duplicated hierarchy of several selected objects, copied materials and collections, saving and
reopening the file, publishing both original and copy, then deleting the copy: the original never changes.
(Copy/paste between files and interactive undo need a window: NOT RUN in background mode.)
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
P, A = "bobbin_placement_id", "bobbin_asset_id"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def select(*objs):
    for o in bpy.context.scene.objects:
        o.select_set(o in objs)
    bpy.context.view_layer.objects.active = objs[0]


def update():
    bpy.context.view_layer.update()


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-ident-"))
    try:
        world = tmp / "ident world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        brick = addon.services.scene.ensure_library_material("brick", str(ROOT))
        bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
        wall = bpy.context.active_object
        wall.name = "Wall"
        wall.data.materials.append(brick)
        select(wall)
        op("bobbin.identify")
        p0, a0 = wall[P], wall.data[A]
        update()

        # Shift+D: new object and new mesh -> both new IDs
        op("object.duplicate", linked=False)
        copy = bpy.context.active_object
        update()
        assert copy.data != wall.data and copy[P] != p0 and copy.data[A] != a0, (copy[P], copy.data[A])
        assert (wall[P], wall.data[A]) == (p0, a0)
        ok(f"Shift+D: copy {copy.name} has a new placement and a new asset ID; {wall.name} unchanged")

        # Alt+D: new object sharing the mesh -> new placement, same asset (instancing kept)
        select(wall)
        op("object.duplicate", linked=True)
        inst = bpy.context.active_object
        update()
        assert inst.data == wall.data and inst[P] not in (p0, copy[P]) and inst.data[A] == a0
        ok(f"Alt+D: {inst.name} has a new placement ID and shares asset {a0[:8]}")

        # Several selected objects in a hierarchy
        bpy.ops.object.empty_add(location=(10, 0, 0))
        root = bpy.context.active_object
        root.name = "Gate"
        kids = []
        for k in range(3):
            bpy.ops.mesh.primitive_cube_add(size=0.5, location=(10 + k, 0, 0.25))
            c = bpy.context.active_object
            c.name = f"Gate post {k}"
            c.data.materials.append(brick)
            c.parent = root
            kids.append(c)
        select(*kids)
        op("bobbin.identify")
        before = {c.name: (c[P], c.data[A]) for c in kids}
        select(root, *kids)
        op("object.duplicate", linked=False)
        dup = [o for o in bpy.context.selected_objects if o.type == "MESH"]
        update()
        ids = {o[P] for o in kids + dup}
        assets = {o.data[A] for o in kids + dup}
        assert len(dup) == 3 and len(ids) == 6 and len(assets) == 6, (len(dup), len(ids), len(assets))
        assert {c.name: (c[P], c.data[A]) for c in kids} == before
        ok("duplicated hierarchy (empty + 3 meshes): 3 new placements and 3 new assets, originals unchanged")

        # Copied material and collection keep distinct IDs
        mat = bpy.data.materials.new("Painted steel")
        mat["bobbin_material_id"] = "6f1b8a2e-0c3d-4e5f-8a9b-1c2d3e4f5a6b"
        mat2 = mat.copy()
        col = bpy.data.collections.new("Street")
        col["bobbin_collection_id"] = "7a1b8a2e-0c3d-4e5f-8a9b-1c2d3e4f5a6b"
        bpy.context.scene.collection.children.link(col)
        col2 = col.copy()
        bpy.context.scene.collection.children.link(col2)
        update()
        assert mat2["bobbin_material_id"] != mat["bobbin_material_id"] == "6f1b8a2e-0c3d-4e5f-8a9b-1c2d3e4f5a6b"
        assert col2["bobbin_collection_id"] != col["bobbin_collection_id"] == "7a1b8a2e-0c3d-4e5f-8a9b-1c2d3e4f5a6b"
        ok("copied material and collection: the copies get new IDs, the originals keep theirs")

        # A move or an edit (no new datablocks) never changes IDs
        snapshot = {o.name: o.get(P) for o in bpy.data.objects}
        wall.location.x += 3
        update()
        assert {o.name: o.get(P) for o in bpy.data.objects} == snapshot
        ok("moving objects does not touch any ID")

        # Save and reopen: IDs persist, nothing reassigned
        blend = tmp / "ident.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend))
        all_ids = sorted((o.name, o.get(P)) for o in bpy.data.objects)
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        assert sorted((o.name, o.get(P)) for o in bpy.data.objects) == all_ids
        ok("save + reopen: every ID unchanged")

        # A file saved with duplicates (e.g. by V1.3) is repaired on load, keeping the original's ID
        wall = bpy.data.objects["Wall"]
        bad = bpy.data.objects["Wall.001"]
        auto = sys.modules[MODULE + ".services.auto_identity"]
        auto.unregister()
        bad[P] = wall[P]
        bad["bobbin_id_anchor:placement"] = "Wall"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend))
        auto.register()
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        wall, bad = bpy.data.objects["Wall"], bpy.data.objects["Wall.001"]
        assert wall[P] == p0 and bad[P] != p0
        ok("file with a duplicated placement ID: repaired on load, the original keeps its ID")

        # Publish: originals and copies are distinct placements; deleting the copy leaves the original
        bpy.context.scene.bobbin_world.world_dir = str(world)
        tasks = addon.services.tasks
        for o in bpy.context.scene.objects:
            o.select_set(o.type == "MESH")
        op("bobbin.publish", scope="ALL", mode="FULL")
        tasks.run_until_idle(900)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())
        placements = {p["id"] for p in rev["placements"]}
        meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        assert {o[P] for o in meshes} <= placements and len(placements) >= len(meshes)
        copy = bpy.data.objects["Wall.001"]
        cid = copy[P]
        select(copy)
        op("bobbin.delete_from_world")
        op("bobbin.publish", scope="ALL", mode="DELTA")
        tasks.run_until_idle(900)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())
        ids = {p["id"] for p in rev["placements"]}
        assert p0 in ids and cid not in ids
        ok(f"published {len(meshes)} distinct placements; deleting the copy removed only it")
        ok(f"identity test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
