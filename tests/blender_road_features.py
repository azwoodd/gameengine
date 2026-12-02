"""V1.4 brief §16-§17, §26: zebra crossings, dropped kerbs and roundabouts, in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wrf/config BLENDER_USER_SCRIPTS=/tmp/wrf/scripts BLENDER_USER_EXTENSIONS=/tmp/wrf/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_road_features.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

A main road gets a zebra crossing (kerbs dropped to 25 mm both sides with tactile paving, stripes, zig-zags,
Belisha beacons even with street furniture off) and a vehicle dropped kerb; both survive Road From Curve with a new
preset. A roundabout at the 3D cursor trims two approach roads to it and joins them as entries; the closed ring has
no notch at its seam; the island is built; terrain is conformed and everything publishes.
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


def part(curve, name):
    o = next((o for o in bpy.data.objects if o.get("bobbin_road_source") == curve.name
              and o.get("bobbin_road_part") == name), None)
    assert o is not None, (name, sorted(str(x.get("bobbin_road_part")) for x in bpy.data.objects
                                        if x.get("bobbin_road_source") == curve.name))
    return [tuple(o.matrix_world @ v.co) for v in o.data.vertices]


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-roadf-"))
    try:
        world = tmp / "road features world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "2f3a4b5c-6d7e-4f8a-9b0c-1d2e3f4a5b6c", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        mesh = bpy.data.meshes.new("terrain")
        n = 50
        mesh.from_pydata([(-100 + 250 * i / n, -40 + 200 * j / n, -0.2) for j in range(n + 1) for i in range(n + 1)], [],
                         [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                          for j in range(n) for i in range(n)])
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x / 4, co.y / 4)
        mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        terrain = bpy.data.objects.new("terrain", mesh)
        bpy.context.scene.collection.objects.link(terrain)

        # ---- zebra crossing + vehicle dropped kerb on a main road
        road = poly("Deansgate", [(-60.0, 0.0, 0.0), (60.0, 0.0, 0.0)])
        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False) == {"FINISHED"}
        select([road], road)
        assert bpy.ops.bobbin.road_crossing(at=60.0, width=3.2) == {"FINISHED"}
        select([road], road)
        assert bpy.ops.bobbin.road_dropped_kerb(side="right", start=20.0, end=25.0) == {"FINISHED"}
        edge_z = -0.025 * 3.65
        for name, sign in (("pavement_left", 1), ("pavement_right", -1)):
            v = part(road, name)
            at_x = [q for q in v if abs(q[0] - 0.0) < 0.05 and abs(q[1] - sign * 3.65) < 0.01]    # station 60
            assert at_x and abs(max(q[2] for q in at_x) - (edge_z + 0.025)) < 1e-3, (name, at_x)
            away = [q for q in v if abs(q[0] + 30.0) < 1.01 and abs(q[1] - sign * 3.65) < 0.01]
            assert away and abs(max(q[2] for q in away) - (edge_z + 0.125)) < 1e-3, (name, away[:3])
        vr = part(road, "pavement_right")
        drop = [q for q in vr if -60 + 20 - 1e-3 <= q[0] <= -60 + 25 + 1e-3 and abs(q[1] + 3.65) < 0.01]
        assert len(drop) >= 3 and all(abs(q[2] - (edge_z + 0.025)) < 1e-3 for q in drop
                                      if q[2] > edge_z - 0.01), drop
        tactile = part(road, "tactile")
        assert tactile and all(-1.7 - 0.61 <= q[0] <= 1.7 + 0.61 for q in tactile), (min(q[0] for q in tactile),)
        white = part(road, "markings")
        stripes = {round(q[1], 2) for q in white if -1.5 < q[0] < 1.5}
        assert len(stripes) >= 12, sorted(stripes)
        beacons = [o for o in bpy.data.objects if o.get("bobbin_road_furniture") and
                   json.loads(o["bobbin_road_furniture"])[2].startswith("beacon")]
        assert len(beacons) == 4, [o.name for o in beacons]                       # 2 beacons x (post + globe)
        lamps = [o for o in bpy.data.objects if o.get("bobbin_road_furniture") and
                 json.loads(o["bobbin_road_furniture"])[2].startswith(("lamp", "tree"))]
        assert not lamps, [o.name for o in lamps]
        ok("zebra at 60 m: kerbs dropped to 25 mm both sides (125 mm elsewhere), tactile paving on the ramps, "
           f"stripes ({len(stripes) // 2}), Belisha beacons with street furniture off; vehicle dropped kerb at 20-25 m")

        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="residential", furniture=False) == {"FINISHED"}
        prm = json.loads(road["bobbin_road_params"])
        assert prm["crossings"][0]["at"] == 60.0 and prm["dropped"][0]["from"] == 20.0, prm
        ok("crossing and dropped kerb survive Road From Curve with a new preset")

        # ---- roundabout with two approaches
        south = poly("Bridge Street", [(0.0, 30.0, 0.0), (0.0, 110.0, 0.0)])
        east = poly("Quay Street", [(90.0, 110.0, 0.0), (0.0, 110.0, 0.0)])
        for r in (south, east):
            select([r], r)
            assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False) == {"FINISHED"}
        bpy.context.scene.cursor.location = (0.0, 110.0, 0.0)
        select([south, east], south)
        assert bpy.ops.bobbin.roundabout(diameter=36.0, width=8.0) == {"FINISHED"}
        ring = bpy.data.objects["Roundabout"]
        for r in (south, east):
            pts = [tuple(r.matrix_world @ p.co.xyz) for p in r.data.splines[0].points]
            near = min(pts, key=lambda q: math.hypot(q[0], q[1] - 110.0))
            assert abs(math.hypot(near[0], near[1] - 110.0) - 18.0) < 1e-3, (r.name, near)
        juncs = [o for o in bpy.data.objects if str(o.get("bobbin_junction", "")).find("Roundabout") >= 0]
        assert len(juncs) == 2, [o.name for o in juncs]
        outer = [q for q in part(ring, "pavement_left") if q[2] > -0.1]
        radii = [math.hypot(q[0], q[1] - 110.0) for q in outer]
        back = [r for r in radii if r > 19.0]                          # back of the outer footway, all round
        assert len(back) > 40 and all(abs(r - 20.0) < 0.05 for r in back), (min(back), max(back))   # no notch
        island = next(o for o in bpy.data.objects if o.get("bobbin_roundabout_island") == "Roundabout")
        assert abs(max(v.co.x for v in island.data.vertices) - island.location.x - (14.0 - 4.0 - 1.5)) < 0.1
        ok(f"roundabout: 2 approaches trimmed to the 36 m circle and joined as entries ({len(juncs)} junction "
           f"objects); closed ring, outer footway radius {max(radii):.2f} m everywhere (no seam notch); island built")

        select([terrain], terrain)
        assert bpy.ops.bobbin.conform_terrain() == {"FINISHED"}
        for o in bpy.context.scene.objects:
            if o is not None:
                o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = terrain
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        ok("terrain conformed; published")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"road features test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
