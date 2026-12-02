"""V1.4 Phase E: mesh decals in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wdc/config BLENDER_USER_SCRIPTS=/tmp/wdc/scripts BLENDER_USER_EXTENSIONS=/tmp/wdc/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_decals.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

An oil-stain decal (a generated RGBA texture: dark centre fading out) is projected onto a crowned main road at the
3D cursor: it follows the crown 8 mm above it, leaves out cells that would bridge the kerb, has no collision and no
shadow, its material becomes alpha-blended, Re-project follows the road after it is moved up, and it publishes.
"""
import json
import math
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


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def select(objs, active):
    for o in bpy.context.scene.objects:
        if o is not None:
            o.select_set(o in objs)
    bpy.context.view_layer.objects.active = active


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-decal-"))
    try:
        world = tmp / "decal world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "3a4b5c6d-7e8f-4a9b-8c0d-1e2f3a4b5c6d", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.ops.mesh.primitive_plane_add(size=120, location=(0, 0, -0.3))
        terrain = bpy.context.active_object
        terrain.data.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        cu = bpy.data.curves.new("Whitworth Street", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        sp.points.add(1)
        sp.points[0].co, sp.points[1].co = (-40, 0, 0, 1), (40, 0, 0, 1)
        road = bpy.data.objects.new("Whitworth Street", cu)
        bpy.context.scene.collection.objects.link(road)
        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False, markings=False) == {"FINISHED"}
        surfaces = [o for o in bpy.data.objects if o.get("bobbin_road_source") == road.name and o.type == "MESH"]

        # an oil stain: dark, slightly glossy, alpha fading out from the centre (generated, CC0 by construction)
        n = 64
        img = bpy.data.images.new("oil_stain", n, n, alpha=True)
        px = []
        for j in range(n):
            for i in range(n):
                r = math.hypot(i / (n - 1) - 0.5, j / (n - 1) - 0.5) * 2
                a = max(0.0, 1.0 - r) ** 0.7 * (0.8 + 0.2 * math.sin(i * 0.9 + j * 0.7))
                px += [0.03, 0.03, 0.035, max(0.0, min(1.0, a))]
        img.pixels = px
        path = tmp / "oil_stain.png"
        img.filepath_raw = str(path)
        img.file_format = "PNG"
        img.save()
        mat = bpy.data.materials.new("oil stain")
        addon.operators.material_browser.build_pbr_nodes(mat, {"base": str(path)}, alpha_from_base=True)

        bpy.context.scene.cursor.location = (-8.0, 2.8, 2.0)                # near the kerb: part of it over the kerb
        select(surfaces, surfaces[0])
        r = bpy.ops.bobbin.decal(material=mat.name, size_x=2.5, size_y=2.5, rotation=20.0, divisions=10)
        assert r == {"FINISHED"}, r
        dec = next(o for o in bpy.data.objects if o.get("bobbin_decal"))
        zs = [(dec.matrix_world @ v.co) for v in dec.data.vertices]
        on_road = [v for v in zs if abs(v.y) < 3.5]
        assert on_road and all(abs(v.z - (-0.025 * abs(v.y) + 0.008)) < 2e-3 for v in on_road), \
            [(round(v.y, 2), round(v.z, 4)) for v in on_road[:5]]
        cells = len(dec.data.polygons)
        assert 0 < cells < 100, cells                                       # cells across the kerb left out
        assert dec.data.bobbin.collision == "none" and not dec.data.bobbin.cast_shadow
        assert mat.bobbin.alpha == "blend"
        ok(f"oil-stain decal: {cells} of 100 cells on the road, 8 mm above the 2.5 % crown; cells across the kerb "
           "left out; no collision, no shadow; material alpha-blended")

        for o in surfaces:                                                  # the road is raised 0.5 m
            o.location.z += 0.5
        bpy.context.view_layer.update()
        select([dec], dec)
        assert bpy.ops.bobbin.decal_reproject() == {"FINISHED"}
        zs2 = [(dec.matrix_world @ v.co) for v in dec.data.vertices]
        assert all(abs(v.z - (0.5 - 0.025 * abs(v.y) + 0.008)) < 2e-3 for v in zs2 if abs(v.y) < 3.5)
        ok("Re-project follows the road after it moved up 0.5 m")

        for o in bpy.context.scene.objects:
            if o is not None:
                o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = terrain
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        manifest = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        rec = next(m for m in manifest["materials"] if m["name"] == "oil_stain")      # published name (sanitised)
        assert rec["alpha"] == "blend", rec
        asset = next(a for a in manifest["assets"] if a["id"] == dec.data["bobbin_asset_id"])
        assert "collision" not in asset or asset["collision"] in ("none", None, {"kind": "none"}), \
            {k: v for k, v in asset.items() if k != "lods"}
        ok("published: the decal is an alpha-blended placement without collision")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"decal test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
