"""V1.2 Import OSM in Blender: synthetic .osm fixture -> buildings + road curves on the terrain -> Roads From
Selected Curves -> Conform Terrain -> publish -> runtime.

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_osm.py -- \
        --zip dist/WorldBuilder_V1.3.zip [--runtime] [--keep DIR]
"""
import json
import math
import os
from pathlib import Path
import shutil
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


def refused_block(fixture):
    """Real-World Block on a fictional world that is already published must be refused."""
    with tempfile.TemporaryDirectory(prefix="wb-osm-fict-") as t:
        w = Path(t) / "fictional"
        saved = bpy.context.scene.bobbin_world.world_dir
        op("bobbin.new_world", directory=str(w))
        (w / "store" / "active").write_text("0" * 64, encoding="utf-8", newline="\n")  # stands in for a published revision
        try:
            r = bpy.ops.bobbin.osm_block(filepath=str(fixture))
        except RuntimeError:
            r = {"CANCELLED"}
        bpy.context.scene.bobbin_world.world_dir = saved
        return "cancelled" if r == {"CANCELLED"} else str(r)


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    bpy.context.preferences.addons[MODULE].preferences.engine_dir = str(ROOT)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with tempfile.TemporaryDirectory(prefix="wb-osm-") as tmp:
        world = Path(tmp) / "osm world"
        op("bobbin.new_world", directory=str(world), origin_e=383000.0, origin_n=397500.0)
        doc = json.loads((world / "world.json").read_text(encoding="utf-8"))
        assert (doc["origin_e"], doc["origin_n"]) == (383000.0, 397500.0)
        bm = bmesh.new()
        n, step = 76, 4.0
        grid = [[bm.verts.new((-150 + i * step, -150 + j * step, 2.0 + 0.02 * (-150 + i * step))) for i in range(n)] for j in range(n)]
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
        # heights="OSM": this test checks tag heights; LiDAR heights are covered by tests/blender_osm_sites.py.
        op("bobbin.import_osm", filepath=str(ROOT / "fixtures" / "osm" / "synthetic_block.osm"), heights="OSM")
        buildings = [o for o in bpy.data.objects if str(o.get("osm_id", "")).startswith("way/") and o.type == "MESH"]
        roads = [o for o in bpy.data.objects if str(o.get("osm_id", "")).startswith("way/") and o.type == "CURVE"]
        assert len(buildings) == 3 and len(roads) == 2, (len(buildings), len(roads))
        mill = next(o for o in buildings if o.name == "Test Mill")
        zs = [v.co.z for v in mill.data.vertices]
        # V1.3 (brief §9, default "Plinth" site): the 15.5 m shell stands on a level ground floor at the highest
        # ground under the footprint + the 0.15 m entrance step; a plinth reaches 0.2 m below the lowest ground.
        xs = [v.co.x + mill.location.x for v in mill.data.vertices if abs(v.co.z) < 1e-6]
        g_lo, g_hi = 2.0 + 0.02 * min(xs), 2.0 + 0.02 * max(xs)
        assert abs(max(zs) - 15.5) < 1e-4, max(zs)
        assert abs(mill.location.z - (g_hi + 0.15)) < 0.02, (mill.location.z, g_hi)
        assert abs((mill.location.z + min(zs)) - (g_lo - 0.2)) < 0.02, (mill.location.z + min(zs), g_lo)
        # The fixture was drawn in metres (Mill centred 20 m E / 16 m N of its local origin, building 102 at
        # 14 m E / 43 m N): their separation must survive the projection to within a few centimetres.
        other = next(o for o in buildings if o.get("osm_id") == "way/102")
        dx, dy = other.location.x - mill.location.x, other.location.y - mill.location.y
        assert abs(dx - (-6.0)) < 0.2 and abs(dy - 27.0) < 0.2, (dx, dy)
        prov = json.loads((world / "source" / "osm_provenance.json").read_text(encoding="utf-8"))
        assert prov["imports"][0]["licence"] == "ODbL-1.0" and prov["imports"][0]["buildings"] == 3
        ok(f"Import OSM: 3 buildings (heights from tags, on the terrain), 2 road curves, ODbL provenance recorded")
        select(*roads)
        op("bobbin.roads_from_selected")
        built = {o.get("bobbin_road_source") for o in bpy.data.objects if o.get("bobbin_road_source")}
        assert len(built) == 2, built
        primary = next(o for o in roads if o.get("osm_highway") == "primary")
        road_mesh = next(o for o in bpy.data.objects if o.get("bobbin_road_source") == primary.name and o.get("bobbin_road_part") == "road")
        pts = [p.co for p in primary.data.splines[0].points]
        d = (pts[-1].xy - pts[0].xy).normalized()
        nrm = (-d.y, d.x)  # measure across the road (grid north differs from true north by ~0.2 deg here)
        across = [v.co.x * nrm[0] + v.co.y * nrm[1] for v in road_mesh.data.vertices]
        assert abs((max(across) - min(across)) - 9.0) < 0.05, max(across) - min(across)  # OSM width 9 m
        patches = [o for o in bpy.data.objects if o.get("bobbin_junction")]
        assert len(patches) == 1, [o.name for o in patches]  # Test Street crosses the primary road once
        jx, jy = patches[0].location.x, patches[0].location.y
        for o in bpy.data.objects:
            if str(o.get("bobbin_road_part", "")).startswith("pavement"):
                near = min((o.matrix_world @ v.co - patches[0].location).xy.length for v in o.data.vertices)
                assert near > 3.0, (o.name, near)  # no pavement runs across the junction
        extras = {json.loads(o["bobbin_junction_part"])[1]: o for o in bpy.data.objects if o.get("bobbin_junction_part")}
        assert set(extras) == {"corners", "give_way"}, list(extras)
        assert extras["corners"].data.bobbin.collision == "mesh" and extras["give_way"].data.bobbin.collision == "none"
        corner_world = [extras["corners"].matrix_world @ v.co for v in extras["corners"].data.vertices]
        assert max((c - patches[0].location).xy.length for c in corner_world) < 25.0
        minor = next(o for o in roads if o.get("osm_highway") != "primary")
        mpts = [minor.matrix_world @ p.co.xyz for p in minor.data.splines[0].points]
        for v in extras["give_way"].data.vertices:  # give-way lines lie across the minor road only
            w = extras["give_way"].matrix_world @ v.co
            dmin = min((w.xy - (a.xy + (b.xy - a.xy) * max(0.0, min(1.0, (w.xy - a.xy).dot(b.xy - a.xy) / max(1e-9, (b.xy - a.xy).length_squared))))).length
                       for a, b in zip(mpts, mpts[1:]))
            assert dmin < 4.0, dmin
        select(terrain)
        faces_before = len(terrain.data.polygons)
        op("bobbin.conform_terrain")
        assert len(terrain.data.polygons) > faces_before, "terrain near the roads was not refined"
        assert max(len(p.vertices) for p in terrain.data.polygons) <= 4  # tangents need tris/quads
        # No ground pokes through the road, pavements or junction: ray-cast a 0.25 m grid around the junction.
        dg = bpy.context.evaluated_depsgraph_get()
        sc = bpy.context.scene
        poke, paved = [], 0
        for i in range(-80, 81):
            for k in range(-80, 81):
                x, y = jx + i * 0.25, jy + k * 0.25
                hit, loc, _, _, obj, _ = sc.ray_cast(dg, Vector((x, y, 50)), Vector((0, 0, -1)))
                if hit and obj.name != "terrain":
                    paved += 1
                elif hit:
                    under, loc2, _, _, obj2, _ = sc.ray_cast(dg, loc + Vector((0, 0, -0.001)), Vector((0, 0, -1)), distance=1.0)
                    if under and obj2.name != "terrain":
                        poke.append((round(x - jx, 2), round(y - jy, 2), obj2.name, round(loc.z - loc2.z, 3)))
        assert paved > 5000 and not poke, (paved, len(poke), poke[:10])
        ok(f"Roads From Selected Curves (OSM widths, rounded corners, junction patch + kerb returns + give-way on the minor road) + Conform Terrain")
        bpy.context.scene.cursor.location = (-20, -15, 3)
        op("bobbin.create_spawn")
        op("bobbin.publish", scope="ALL")
        addon.services.tasks.run_until_idle(900)
        idx = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text(encoding="utf-8").strip()).read_bytes())
        assert len(idx["placements"]) >= 3 + 2 * 4 + 1, len(idx["placements"])
        ok(f"published: {len(idx['placements'])} placements")
        if "--runtime" in ARGS:
            engine = ROOT / "build" / "linux" / "engine" / "BobbinMill"
            route = Path(tmp) / "walk.json"
            route.write_text(json.dumps({"description": "walk in an OSM-imported block", "steps": [
                {"t0": 1.5, "action": "expect grounded"}, {"t0": 1.6, "action": "mark a"},
                {"t0": 1.6, "t1": 4.0, "move_y": 1.0}, {"t0": 4.1, "action": "expect moved_from_mark_gt 3.0"}]}), encoding="utf-8", newline="\n")
            run = subprocess.run([str(engine), "--world", str(world), "--headless", "--script", str(route), "--duration", "4.5",
                                  "--report", str(Path(tmp) / "walk")], capture_output=True, text=True, timeout=300)
            rep = json.loads((Path(tmp) / "walk.json").read_text(encoding="utf-8"))
            failed = [r for r in rep["script_results"] if r.get("pass") is False]
            assert run.returncode == 0 and not failed, (failed, run.stdout[-1000:])
            ok("runtime: walked in the imported block")
        if "--keep" in ARGS:
            keep = Path(ARGS[ARGS.index("--keep") + 1])
            shutil.rmtree(keep, ignore_errors=True)
            shutil.copytree(world, keep)
            bpy.ops.wm.save_as_mainfile(filepath=str(keep / "osm_block.blend"), copy=True)

        # ---- one step: Real-World Block From OSM on a brand-new world (origin 0, 0) ----
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        block = Path(tmp) / "block world"
        op("bobbin.new_world", directory=str(block))
        fixture = ROOT / "fixtures" / "osm" / "synthetic_block.osm"
        op("bobbin.osm_block", filepath=str(fixture))
        doc = json.loads((block / "world.json").read_text(encoding="utf-8"))
        e, n = addon.services.osm.centre_bng(fixture.read_bytes())
        assert (doc["origin_e"], doc["origin_n"]) == (e, n) and e % 10 == 0 and 380000 < e < 386000, doc
        terrain = bpy.data.objects.get("terrain")
        assert terrain is not None and terrain.data.bobbin.collision == "mesh"
        assert len([o for o in bpy.data.objects if str(o.get("osm_id", "")).startswith("way/") and o.type == "MESH"]) == 3
        assert len({o.get("bobbin_road_source") for o in bpy.data.objects if o.get("bobbin_road_source")}) == 2
        assert len([o for o in bpy.data.objects if o.get("bobbin_junction")]) == 1
        spawn = next(o for o in bpy.data.objects if o.bobbin.role == "SPAWN")
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        hit, loc, _, _, under, _ = bpy.context.scene.ray_cast(dg, spawn.location + Vector((0, 0, 0.5)), Vector((0, 0, -1)))
        assert hit and "pavement" in under.name and 0.0 < spawn.location.z - loc.z < 0.3, (under.name if hit else None, spawn.location)
        car = next(o for o in bpy.data.objects if o.bobbin.role == "VEHICLE")
        hit, cloc, _, _, below, _ = bpy.context.scene.ray_cast(dg, car.location + Vector((0, 0, 0.5)), Vector((0, 0, -1)))
        assert hit and below.name.endswith(" road") and abs(car.location.z - cloc.z) < 0.2, (below.name if hit else None)
        assert abs(math.cos(car.rotation_euler.z - spawn.rotation_euler.z)) > 0.9  # parked along the same road
        assert refused_block(fixture) == "cancelled"  # a published fictional world is not re-anchored (checked below)
        ok(f"Real-World Block From OSM: origin {e:.0f} E {n:.0f} N from the data, terrain, 3 buildings, 2 roads, "
           f"1 junction, spawn on the pavement ({under.name})")
        if "--runtime" in ARGS:
            addon.services.publish.engine["proc"] = None
            prefs = bpy.context.preferences.addons[MODULE].preferences
            prefs.runtime_args = "--headless --virtual-fps 30 --duration 3"
            bpy.context.scene.bobbin_world.wait_for_ack = False
            op("bobbin.publish_and_play", scope="ALL")
            addon.services.tasks.run_until_idle(900)
            proc = addon.services.publish.engine["proc"]
            assert proc is not None, addon.services.publish.last
            assert proc.wait(timeout=120) == 0
            ack = json.loads((block / "store" / "runtime_ack.json").read_text(encoding="utf-8"))
            assert ack["state"] == "active" and ack["revision"] == (block / "store" / "active").read_text(encoding="utf-8").strip(), ack
            if "--keep" in ARGS:
                kb = Path(ARGS[ARGS.index("--keep") + 1] + "_block")
                shutil.rmtree(kb, ignore_errors=True)
                shutil.copytree(block, kb)
                bpy.ops.wm.save_as_mainfile(filepath=str(kb / "block.blend"), copy=True)
            route = Path(tmp) / "walk_route.json"  # (the first walk's report overwrote walk.json)
            route.write_text(json.dumps({"description": "walk from the generated spawn", "steps": [
                {"t0": 1.5, "action": "expect grounded"}, {"t0": 1.6, "action": "mark a"},
                {"t0": 1.6, "t1": 4.0, "move_y": 1.0}, {"t0": 4.1, "action": "expect moved_from_mark_gt 3.0"}]}), encoding="utf-8", newline="\n")
            run = subprocess.run([str(engine), "--world", str(block), "--headless", "--script", str(route), "--duration", "4.5",
                                  "--report", str(Path(tmp) / "walk_block")], capture_output=True, text=True, timeout=300)
            assert (Path(tmp) / "walk_block.json").is_file(), (run.returncode, run.stdout[-1500:], run.stderr[-1500:])
            rep = json.loads((Path(tmp) / "walk_block.json").read_text(encoding="utf-8"))
            failed = [r for r in rep["script_results"] if r.get("pass") is False]
            assert run.returncode == 0 and not failed, (failed, run.stdout[-1000:])
            assert "vehicle 'hatchback' ready" in run.stdout, run.stdout[-800:]
            ok("Publish & Play on the block: engine started headless and acknowledged the revision; the player spawns "
               "grounded on the pavement and walks; the parked car is ready")
            # Traffic: the road curves are published as road features; AI cars drive their lanes.
            active_digest = (block / "store" / "active").read_text(encoding="utf-8").strip()
            idx = json.loads((block / "store" / "revisions" / active_digest).read_bytes())
            roads_f = idx["features"]["roads"]
            assert len(roads_f) == 2 and all(r["lanes"] == 2 and len(r["points_m"]) > 10 for r in roads_f), roads_f[:1]
            troute = Path(tmp) / "traffic_route.json"
            troute.write_text(json.dumps({"description": "traffic on the OSM block", "steps": [
                {"t0": 8, "action": "expect traffic_gt 1"}, {"t0": 20, "action": "expect traffic_moving_gt 0"},
                {"t0": 30, "action": "expect traffic_on_lanes"},
                {"t0": 10, "action": "expect pedestrians_gt 4"}, {"t0": 30, "action": "expect pedestrians_moving_gt 3"}]}), encoding="utf-8", newline="\n")
            run = subprocess.run([str(engine), "--world", str(block), "--headless", "--virtual-fps", "60", "--duration", "31",
                                  "--traffic", "6", "--pedestrians", "8", "--script", str(troute),
                                  "--report", str(Path(tmp) / "traffic_rep")],
                                 capture_output=True, text=True, timeout=300)
            rep = json.loads((Path(tmp) / "traffic_rep.json").read_text(encoding="utf-8"))
            failed = [r for r in rep["script_results"] if r.get("pass") is False]
            assert run.returncode == 0 and not failed, (failed, run.stdout[-1500:])
            tr = rep["final"]["traffic"]
            pe = rep["final"]["pedestrians"]
            ok(f"traffic on the block: {tr['lanes']} lanes, {tr['cars']} cars, {tr['moving']} moving, "
               f"{tr['distance_m']:.0f} m driven, max lane error {tr['max_lane_error']:.2f} m; "
               f"{pe['walkers']} pedestrians on {pe['lines']} walk lines, {pe['moving']} walking")
        addon.services.tasks.shutdown()
    ok(f"OSM import test complete on Blender {bpy.app.version_string}")


main()
