"""V1.4 brief §20: masonry viaduct from an alignment, in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wv2/config BLENDER_USER_SCRIPTS=/tmp/wv2/scripts BLENDER_USER_EXTENSIONS=/tmp/wv2/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_viaduct.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

Sloping ground (2 %), a main road crossing beneath, a double-track railway alignment at deck level 12 m: the
viaduct keeps its piers out of the road, pier heights follow the slope, the road's clearance is checked, brick
UVs keep 0.9 m per repeat on every span, explicit pier stations rebuild with the same IDs, and it publishes.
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


def poly(name, pts):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, co in zip(sp.points, pts):
        p.co = (*co, 1.0)
    o = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(o)
    return o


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
    tmp = Path(tempfile.mkdtemp(prefix="wb-via-"))
    try:
        world = tmp / "viaduct world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "7a8b9c0d-1e2f-4a3b-8c4d-5e6f7a8b9c0d", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        # 2 % slope rising to the north, with world-metre UVs
        mesh = bpy.data.meshes.new("terrain")
        n = 30
        verts = [(-150 + 300 * i / n, -50 + 200 * j / n, 0.02 * (-50 + 200 * j / n)) for j in range(n + 1) for i in range(n + 1)]
        faces = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                 for j in range(n) for i in range(n)]
        mesh.from_pydata(verts, [], faces)
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x / 4, co.y / 4)
        mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        terrain = bpy.data.objects.new("terrain", mesh)
        bpy.context.scene.collection.objects.link(terrain)

        road = poly("Castle Street", [(-60.0, 40.0, 0.02 * 40), (60.0, 40.0, 0.02 * 40)])   # east-west under it
        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False) == {"FINISHED"}
        align = poly("MSJ&AR line", [(0.0, y, 12.0) for y in range(0, 121, 10)])
        select([align], align)
        assert bpy.ops.bobbin.railway_from_curve(tracks=2, rail_profile="railway.rail_60e2") == {"FINISHED"}
        select([align, road], align)
        r = bpy.ops.bobbin.viaduct(span=9.144, pier_width=2.0, deck_width=8.534, arch="semicircular")
        assert r == {"FINISHED"}, r
        S = sys.modules[MODULE + ".operators.structures"]
        report = S.build_viaduct(bpy.context, align, json.loads(align["bobbin_viaduct"]) | {}, None, (), 5.0)
        cross = report["crossings"]
        assert len(cross) == 1 and abs(cross[0]["station"] - 40.0) < 0.5, cross
        half = cross[0]["half_width"]
        for s in report["piers"]:
            assert not (40 - half - 1.0 < s < 40 + half + 1.0), (s, half)
        assert all("clearance" not in p and "pier" not in p for p in report["problems"]), report["problems"]
        flat = [p for p in report["problems"] if "flattened" in p]
        h0, h1 = report["pier_heights"]
        assert h0 >= 0.99, (h0, h1)                           # springings at least 1 m above the ground
        assert h1 - h0 > 1.5, (h0, h1)                       # 2 % over ~100 m: supports change height
        ok(f"viaduct over {len(report['piers'])} piers: none within the road's {2 * half:.1f} m footprint at 40 m; "
           f"pier heights {h0:.1f}-{h1:.1f} m on the 2 % slope; clearance over the road OK; {flat}")

        coll = next(c for c in bpy.data.collections if c.get("bobbin_structure_id") == align["bobbin_structure_id"])
        spans = [o for o in coll.objects if "/span/" in "/" + o["bobbin_railway_part"].split("|")[1]]
        assert len(spans) == report["spans"], (len(spans), report["spans"])
        for o in spans:
            uvl = o.data.uv_layers[0].data
            us = [uvl[li].uv[0] for poly in o.data.polygons
                  if o.data.materials[poly.material_index].name.startswith("brick") and abs(poly.normal.x) > 0.9
                  for li in poly.loop_indices]
            span_len = max(v.co.y for v in o.data.vertices) - min(v.co.y for v in o.data.vertices)
            assert abs((max(us) - min(us)) * 0.9 - span_len) < 0.5, (o.name, max(us) - min(us), span_len)
        ok(f"{len(spans)} spans: brick UVs at 0.9 m per repeat on every span (bricks never stretched)")

        ids = {o["bobbin_railway_part"]: o["bobbin_placement_id"] for o in coll.objects}
        piers = report["piers"]
        moved = [piers[0] + 1.0] + piers[1:]
        select([align, road], align)
        assert bpy.ops.bobbin.viaduct(piers=", ".join(f"{p:g}" for p in moved)) == {"FINISHED"}
        after = {o["bobbin_railway_part"]: o["bobbin_placement_id"] for o in coll.objects}
        assert after == ids, "explicit pier stations rebuild in place (same IDs)"
        spans2 = sorted((o for o in coll.objects if "span/" in o["bobbin_railway_part"]), key=lambda o: o.name)
        ok("explicit pier stations (first pier moved 1 m) rebuild the same objects and IDs")

        for o in bpy.context.view_layer.objects:
            o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = terrain
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        ok("published: viaduct, railway on its deck, road and terrain")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"viaduct test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
