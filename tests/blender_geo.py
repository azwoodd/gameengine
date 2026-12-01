"""V1.3 native geographic project workflow in Blender (brief §8), on REAL data.

    BLENDER_USER_CONFIG=/tmp/wg/config BLENDER_USER_SCRIPTS=/tmp/wg/scripts BLENDER_USER_EXTENSIONS=/tmp/wg/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_geo.py -- \
        --zip dist/WorldBuilder_V1.3.zip --gis-python /path/to/python-with-rasterio-pyproj-shapely-requests-pyarrow

New Geographic Project for the user's Manchester authoring area (E 383000-383500, N 397500-397750) -> Acquire
Geographic Data (EA LiDAR 2022 DTM/DSM + Overture, H0, alignment, provenance; network or the data/cache copy) ->
Generate Chunk (0,0) -> Load Chunk. Checks H0 = 22.0 m, the transformation report, and that every generated GLB
is byte-identical to the validated Castlefield chunk (same area, same data).
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
GIS = ARGS[ARGS.index("--gis-python") + 1] if "--gis-python" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def digests(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*.glb"))}


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert GIS, "--gis-python is required (rasterio, pyproj, shapely, requests, pyarrow)"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir = str(ROOT)
    prefs.gis_python = GIS
    tasks = addon.services.tasks
    with tempfile.TemporaryDirectory(prefix="wb-geo-") as tmp:
        world = Path(tmp) / "manchester"
        op("bobbin.new_geo_project", directory=str(world), name="Manchester", min_e=383000, min_n=397500,
           max_e=383500, max_n=397750)
        geo = json.loads((world / "geo.json").read_text(encoding="utf-8"))
        assert geo["acquire_chunks"] == [[0, 0], [1, 0]] and geo["h0_pending"]
        ok("New Geographic Project: origin 383000 E 397500 N, 2 chunks, H0 pending")

        op("bobbin.acquire_geo")
        task = tasks.current()
        tasks.run_until_idle(3600)
        assert task.state == "done", list(task.log)
        world_doc = json.loads((world / "world.json").read_text(encoding="utf-8"))
        geo = json.loads((world / "geo.json").read_text(encoding="utf-8"))
        assert world_doc["h0"] == 22.0 and not geo["h0_pending"], (world_doc["h0"], geo.get("h0_reason"))
        t = geo["transformation"]
        assert t["available"] and (t["ostn15"] or t["fallback"]), t
        assert geo["vector_alignment_offset_m"] == [-0.5, -2.5], geo["vector_alignment_offset_m"]
        assert (world / "provenance.json").is_file()
        ok(f"Acquire Geographic Data: H0 {world_doc['h0']} m; transformation: "
           f"{'OSTN15' if t['ostn15'] else 'Helmert fallback (reported)'}; alignment {geo['vector_alignment_offset_m']}")

        op("bobbin.generate_chunk", i=0, j=0)
        task = tasks.current()
        tasks.run_until_idle(3600)
        assert task.state == "done", list(task.log)
        mine = digests(world / "source/chunks/c_0_0")
        ref = digests(ROOT / "worlds/castlefield/source/chunks/c_0_0")
        assert mine == ref, (len(mine), len(ref), sorted(set(mine.items()) ^ set(ref.items()))[:4])
        ok(f"Generate Chunk (0,0): {len(mine)} GLBs byte-identical to the validated Castlefield chunk")

        op("bobbin.load_chunk", i=0, j=0)
        task = tasks.current()
        tasks.run_until_idle(1800)
        assert task.state == "done", list(task.log)
        terrain = [o for o in bpy.context.scene.objects if o.type == "MESH" and "terrain" in o.name.lower()]
        assert len(terrain) >= 4, [o.name for o in bpy.context.scene.objects][:10]
        ok(f"Load Chunk: {len(bpy.context.scene.objects)} objects in the scene, {len(terrain)} terrain tiles")
    ok(f"geographic project test complete on Blender {bpy.app.version_string}")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
