"""V1.4 Phase T.7: road surface variation authored in WorldBuilder and published. Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wv/config BLENDER_USER_SCRIPTS=/tmp/wv/scripts BLENDER_USER_EXTENSIONS=/tmp/wv/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_road_variation.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

Two 40 x 10 m strips of the starter asphalt cross the cell boundary at x = 125 m (each strip is two meshes, one per
cell, with world-aligned UVs). The north strip's asphalt has surface variation (macro, wear, damp, detail); the south
strip's has none. Checks: the varied material is a derived library record (own id and name, `variation` block),
the plain one is the unchanged shared library record; both compile into the revision. With --keep the world is
copied for rendering (tests/render_road_variation.sh).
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
KEEP = Path(ARGS[ARGS.index("--keep") + 1]) if "--keep" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()
TILE_M = 4.0


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def strip(name, x0, x1, y0, y1, mat):
    """A flat quad grid (1 m cells) with UVs = world metres / TILE_M, so the texture is continuous across meshes."""
    import bmesh
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    nx, ny = int(x1 - x0), int(y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2          # origin at the strip centre: it decides the owner cell
    verts = [[bm.verts.new((x0 + i - cx, y0 + j - cy, 0.0)) for j in range(ny + 1)] for i in range(nx + 1)]
    uv = bm.loops.layers.uv.new("UVMap")
    for i in range(nx):
        for j in range(ny):
            f = bm.faces.new((verts[i][j], verts[i + 1][j], verts[i + 1][j + 1], verts[i][j + 1]))
            for loop in f.loops:
                co = loop.vert.co
                loop[uv].uv = ((co.x + cx) / TILE_M, (co.y + cy) / TILE_M)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (cx, cy, 0.0)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-var-"))
    try:
        world = tmp / "variation world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "4d5e6f7a-8b9c-4d0e-9f1a-2b3c4d5e6f7a", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        scenesvc = addon.services.scene
        plain = scenesvc.ensure_library_material("asphalt", str(ROOT))
        varied = plain.copy()
        varied.name = "asphalt worn"
        b = varied.bobbin
        b.var_macro, b.var_wear, b.var_damp, b.var_detail, b.var_scale, b.var_seed = 0.8, 0.6, 0.7, 0.5, 6.0, 7
        objs = [strip("north_w", 105, 125, 1, 11, varied), strip("north_e", 125, 145, 1, 11, varied),
                strip("south_w", 105, 125, -11, -1, plain), strip("south_e", 125, 145, -11, -1, plain)]
        for o in bpy.context.scene.objects:
            o.select_set(o in objs)
        bpy.context.view_layer.objects.active = objs[0]
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(900)
        last = addon.services.publish.last
        assert last["status"] == "published", last
        manifest = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        recs = {m["name"]: m for m in manifest["materials"]}
        lib = addon.services.materials.library_record("asphalt", str(ROOT), str(world / "source"), stage=False)
        assert recs["asphalt"]["id"] == lib["id"] and "variation" not in recs["asphalt"], recs["asphalt"]
        vname = next(n for n in recs if n.startswith("asphalt_var"))
        v = recs[vname]
        assert v["id"] != lib["id"] and v["textures"] == recs["asphalt"]["textures"], v
        assert v["variation"] == {"macro": 0.8, "wear": 0.6, "damp": 0.7, "detail": 0.5, "scale_m": 6.0, "seed": 7}, v
        ok(f"varied asphalt is a derived library record ({vname}); the shared asphalt record is unchanged")
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())
        compiled = {m["name"]: m for m in rev["materials"].values()}
        assert compiled[vname]["variation"] == v["variation"] and "variation" not in compiled["asphalt"]
        cells = {tuple(p["owner_cell"]) for p in rev["placements"]}
        assert {c[0] for c in cells} == {0, 1}, cells       # both sides of the x = 125 m cell edge
        ok(f"revision compiled: variation in the runtime record; strips span cells {sorted(cells)}")
        # the same parameters again give the same id (deterministic), different ones another
        again = addon.services.materials.varied_library_record(lib, dict(v["variation"]))
        other = addon.services.materials.varied_library_record(lib, dict(v["variation"], seed=8))
        assert again["id"] == v["id"] and other["id"] != v["id"]
        ok("derived ids are deterministic per parameter set")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"road variation test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
