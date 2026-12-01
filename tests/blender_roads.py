"""V1.2 road tools in Blender: Road From Curve + Conform Terrain To Roads -> publish -> drive it in the runtime.

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_roads.py -- \
        --zip dist/WorldBuilder_V1.3.zip [--runtime] [--out DIR]
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
OUT = Path(ARGS[ARGS.index("--out") + 1]) if "--out" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, **kw):
    g, f = _op.split(".")
    r = getattr(getattr(bpy.ops, g), f)(**kw)
    assert r == {"FINISHED"}, f"{_op} -> {r}"


def select(*objs):
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        if o is not None:
            o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[-1]


def ground_height(x, y):
    return 1.5 * math.sin(x / 9.0) * math.cos(y / 11.0)  # bumpy ground the road must cut/fill through


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    R = addon.services.roads
    bpy.context.preferences.addons[MODULE].preferences.engine_dir = str(ROOT)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with tempfile.TemporaryDirectory(prefix="wb-roads-") as tmp:
        world = Path(tmp) / "road world"
        op("bobbin.new_world", directory=str(world))
        bm = bmesh.new()
        n, step = 61, 2.0
        grid = [[bm.verts.new((-60 + i * step, -60 + j * step, ground_height(-60 + i * step, -60 + j * step))) for i in range(n)] for j in range(n)]
        for j in range(n - 1):
            for i in range(n - 1):
                bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for loop in f.loops:
                loop[uv].uv = (loop.vert.co.x / 4, loop.vert.co.y / 4)
        mesh = bpy.data.meshes.new("terrain")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        terrain = bpy.data.objects.new("terrain", mesh)
        bpy.context.scene.collection.objects.link(terrain)
        select(terrain)
        op("bobbin.identify")
        # Centreline: a Bezier from the south-west, bending east, climbing 3 m (about 4 %).
        cd = bpy.data.curves.new("high street", "CURVE")
        cd.dimensions = "3D"
        sp = cd.splines.new("BEZIER")
        sp.bezier_points.add(2)
        for bp, co in zip(sp.bezier_points, [(-50, -40, 0.0), (-10, -10, 1.5), (45, 0, 3.0)]):
            bp.co = co
            bp.handle_left_type = bp.handle_right_type = "AUTO"
        curve = bpy.data.objects.new("high street", cd)
        bpy.context.scene.collection.objects.link(curve)
        select(curve)
        op("bobbin.road_from_curve")
        roads = [o for o in bpy.data.objects if o.get("bobbin_road_source") == "high street"]
        assert sorted(o["bobbin_road_part"] for o in roads) == ["markings", "pavement_left", "pavement_right", "road"], roads
        marks = next(o for o in roads if o["bobbin_road_part"] == "markings")
        assert marks.data.bobbin.collision == "none" and len(marks.data.polygons) > 50
        ids = {o["bobbin_road_part"]: o[addon.services.identity.PLACEMENT] for o in roads}
        ok(f"Road From Curve: carriageway, 2 kerbed pavements, markings ({len(marks.data.polygons)} quads, no collision)")

        pts = R.resample(addon.operators.roads.centreline(curve), 2.0)
        before = [ (terrain.matrix_world @ v.co).z for v in terrain.data.vertices]
        select(terrain)
        op("bobbin.conform_terrain")
        worst_above, far_changed = -1e9, 0
        for v, z0 in zip(terrain.data.vertices, before):
            w = terrain.matrix_world @ v.co
            d, rz, side = R.nearest_on_polyline(pts, w.x, w.y)
            if d <= 7.3 / 2 + 2.0 - 0.01:
                surface = rz - 0.025 * min(abs(side), 3.65) + (0.125 if abs(side) > 3.65 else 0.0)
                worst_above = max(worst_above, w.z - surface)
            elif d > 7.3 / 2 + 2.0 + 12:
                far_changed += abs(w.z - z0) > 1e-6
        assert worst_above < 0, worst_above
        assert far_changed == 0, far_changed
        ok(f"Conform Terrain: ground stays below the road everywhere (max {worst_above:.3f} m), far ground untouched")

        select(curve)
        op("bobbin.road_from_curve")  # unchanged meshes update in place, same placement IDs
        roads2 = [o for o in bpy.data.objects if o.get("bobbin_road_source") == "high street"]
        assert len(roads2) == 4 and {o["bobbin_road_part"]: o[addon.services.identity.PLACEMENT] for o in roads2} == ids
        edited = next(o for o in roads2 if o["bobbin_road_part"] == "road")
        edited.data.vertices[0].co.z += 0.3  # a hand edit
        z_edit = edited.data.vertices[0].co.z
        select(curve)
        op("bobbin.road_from_curve")
        roads3 = [o for o in bpy.data.objects if o.get("bobbin_road_source") == "high street"]
        assert len(roads3) == 5 and edited.name in [o.name for o in roads3], [o.name for o in roads3]
        assert abs(edited.data.vertices[0].co.z - z_edit) < 1e-6  # the hand edit survived
        bpy.data.objects.remove(next(o for o in roads3 if o is not edited and o["bobbin_road_part"] == "road"))
        ok("regenerate: unedited parts keep their IDs; a hand-edited mesh is kept, never overwritten")

        # Street furniture: lamps and trees along the road, four shared meshes (one asset each), posts and
        # trunks collide, arms and crowns do not; regeneration keeps IDs; a hand-moved lamp stays put.
        PL = addon.services.identity.PLACEMENT
        furn = [o for o in bpy.data.objects if o.get("bobbin_road_furniture")]
        kinds = {json.loads(o["bobbin_road_furniture"])[2] for o in furn}
        assert {"lamp:post", "lamp:head"} <= kinds and len({o.data.name for o in furn}) <= 4, kinds
        assert all(o.data.bobbin.collision == ("convex" if json.loads(o["bobbin_road_furniture"])[2] in ("lamp:post", "tree:trunk") else "none")
                   for o in furn)
        fids = {o["bobbin_road_furniture"]: o[PL] for o in furn}
        lamp = next(o for o in furn if json.loads(o["bobbin_road_furniture"])[2] == "lamp:post")
        lamp.location.x += 1.0
        moved = tuple(lamp.location)
        select(curve)
        op("bobbin.road_from_curve")
        furn2 = {o["bobbin_road_furniture"]: o for o in bpy.data.objects if o.get("bobbin_road_furniture")}
        assert {k: o[PL] for k, o in furn2.items()} == fids
        assert tuple(furn2[lamp["bobbin_road_furniture"]].location) == moved
        ok(f"street furniture: {len(furn)} pieces on {len({o.data.name for o in furn})} shared meshes; IDs stable, "
           "a hand-moved lamp kept")

        steep = bpy.data.curves.new("ramp", "CURVE")
        steep.dimensions = "3D"
        s2 = steep.splines.new("POLY")
        s2.points.add(1)
        s2.points[0].co = (0, 40, 0, 1)
        s2.points[1].co = (20, 40, 6, 1)  # 30 %
        steep_obj = bpy.data.objects.new("ramp", steep)
        bpy.context.scene.collection.objects.link(steep_obj)
        select(steep_obj)
        try:
            op("bobbin.road_from_curve")
            raise AssertionError("30 % road accepted")
        except RuntimeError as error:
            assert "gradient" in str(error), error
        bpy.data.objects.remove(steep_obj)
        ok("refused: 30 % gradient road")

        # Spawn and a car at the road start, heading along it; publish.
        start, nxt = Vector(pts[2]), Vector(pts[4])
        bpy.context.scene.cursor.location = (start.x + 6, start.y - 4, start.z + 1)
        op("bobbin.create_spawn")
        bpy.context.scene.cursor.location = start + Vector((0, 0, 0.3))
        op("bobbin.add_vehicle")
        car = bpy.context.view_layer.objects.active
        d = (nxt - start).normalized()
        car.rotation_euler.z = math.atan2(-d.x, d.y)
        bpy.context.view_layer.update()
        op("bobbin.publish", scope="ALL")
        addon.services.tasks.run_until_idle(900)
        assert (world / "store" / "active").is_file()
        ok("published the road, graded terrain, spawn and car")
        if "--runtime" in ARGS:
            engine = ROOT / "build" / "linux" / "engine" / "BobbinMill"
            out = OUT or Path(tmp) / "routes"
            out.mkdir(parents=True, exist_ok=True)
            route = out / "road_drive.route.json"
            route.write_text(json.dumps({"description": "drive along a Blender road built from a curve over graded terrain",
                                         "steps": [{"t0": 2.0, "action": "to_vehicle"}, {"t0": 2.5, "interact": True},
                                                   {"t0": 2.7, "action": "expect possession driving"}, {"t0": 2.8, "action": "mark r"},
                                                   {"t0": 2.8, "t1": 6.5, "throttle": 0.8},
                                                   {"t0": 6.6, "action": "expect moved_from_mark_gt 15.0"},
                                                   {"t0": 6.6, "action": "expect vehicle_upright_gt 0.95"}]}), encoding="utf-8", newline="\n")
            run = subprocess.run([str(engine), "--world", str(world), "--headless", "--script", str(route), "--duration", "7",
                                  "--report", str(out / "road_drive")], capture_output=True, text=True, timeout=300)
            rep = json.loads((out / "road_drive.json").read_text(encoding="utf-8"))
            failed = [r for r in rep["script_results"] if r.get("pass") is False]
            assert run.returncode == 0 and not failed, (failed, run.stdout[-1500:])
            ok(f"runtime: drove {[r for r in rep['script_results'] if 'distance' in r.get('detail', {})][0]['detail']['distance']:.1f} m along the road, upright")
        if "--keep" in ARGS:
            import shutil
            keep = Path(ARGS[ARGS.index("--keep") + 1])
            shutil.rmtree(keep, ignore_errors=True)
            shutil.copytree(world, keep)
        addon.services.tasks.shutdown()
    ok(f"road tools test complete on Blender {bpy.app.version_string}")


main()
