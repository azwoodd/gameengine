"""V1.4 brief §21-§22: canal wall with exact terrain integration, in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wc2/config BLENDER_USER_SCRIPTS=/tmp/wc2/scripts BLENDER_USER_EXTENSIONS=/tmp/wc2/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_canal_wall.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

A LiDAR-like 1 m terrain (deterministic noise, a jagged water edge at the mapped water level) and a curved 12 m
canal with a wall on each bank: before grading, terrain triangles rise through the planned walls (the user's
reported defect); after Canal Wall From Curve on both banks none do, no terrain edge crosses either wall's face
lines, the water zone is at the authored bed, the far side of each zone rises as a slope (no cliff), the second
wall does not undo the first, re-grading does not compound, both water surfaces are added and the result
publishes.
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


def bank_x(y):
    return 3.0 * math.sin(y / 25.0)                 # a gently curving bank


WIDTH = 12.0                                        # canal width between the two walls' water faces


def lidar_z(x, y):
    noise = 0.15 * math.sin(x * 1.7 + y * 0.9) * math.cos(y * 1.3 - x * 0.4)
    if bank_x(y) - WIDTH + 0.6 < x < bank_x(y) - 0.6:   # the canal: LiDAR returns the water surface, noisy edges
        return 0.3 + 0.03 * math.sin(x * 3 + y * 2)
    return 1.25 + 0.01 * abs(x - bank_x(y)) + noise


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    W = sys.modules.get(MODULE + ".services.walls")
    if W is None:
        import importlib
        W = importlib.import_module(MODULE + ".services.walls")
    tmp = Path(tempfile.mkdtemp(prefix="wb-canal-"))
    try:
        world = tmp / "canal world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "8b9c0d1e-2f3a-4b4c-9d5e-6f7a8b9c0d1e", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        n = 60
        verts = [(-30 + i, -10 + j, lidar_z(-30 + i, -10 + j)) for j in range(n + 1) for i in range(n + 1)]
        faces = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                 for j in range(n) for i in range(n)]
        mesh = bpy.data.meshes.new("terrain")
        mesh.from_pydata(verts, [], faces)
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x / 4, co.y / 4)
        mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        terrain = bpy.data.objects.new("terrain", mesh)
        bpy.context.scene.collection.objects.link(terrain)
        banks = []
        for name, dx, side in (("Rochdale Canal towpath bank", 0.0, "left"), ("Rochdale Canal offside", -WIDTH, "right")):
            pts = [(bank_x(y) + dx, float(y), 1.0) for y in range(0, 41, 2)]
            cu = bpy.data.curves.new(name, "CURVE")
            cu.dimensions = "3D"
            sp = cu.splines.new("POLY")
            sp.points.add(len(pts) - 1)
            for p, co in zip(sp.points, pts):
                p.co = (*co, 1.0)
            bank = bpy.data.objects.new(name, cu)
            bpy.context.scene.collection.objects.link(bank)
            banks.append((bank, [tuple(p) for p in pts],
                          {"water_side": side, "water_level": 0.3, "depth": 1.5, "canal_half_width": WIDTH / 2}))
        mesh.calc_loop_triangles()
        tris0 = [tuple(tuple(mesh.vertices[i].co) for i in lt.vertices) for lt in mesh.loop_triangles]
        before = sum(len(W.protrusions(tris0, line, params)) for _, line, params in banks)
        assert before > 50, before
        ok(f"before: {before} LiDAR terrain triangles rise through the planned walls / water zone (the reported defect)")

        def build(bank, params):
            for o in bpy.context.scene.objects:
                o.select_set(o in (terrain, bank))
            bpy.context.view_layer.objects.active = bank
            r = bpy.ops.bobbin.canal_wall(towpath=2.0, blend=3.0, **params)
            assert r == {"FINISHED"}, r

        def far_band_steep(line, params):
            """Terrain edges in the band beyond the water zone's far edge steeper than 45 degrees (a cliff)."""
            steep = 0
            m = terrain.data
            for e in m.edges:
                a, b = m.vertices[e.vertices[0]].co, m.vertices[e.vertices[1]].co
                sa, sb = W.station(line, a.x, a.y), W.station(line, b.x, b.y)
                if not sa or not sb or sa[3] or sb[3]:
                    continue
                ia, ib = -W.side_sign(params) * sa[0], -W.side_sign(params) * sb[0]
                lo, hi = -WIDTH / 2 - 3.0 - 1e-3, -WIDTH / 2 + 1e-3
                if lo <= ia <= hi and lo <= ib <= hi:
                    run = math.hypot(a.x - b.x, a.y - b.y)
                    if run > 0.05 and abs(a.z - b.z) / run > 1.0:
                        steep += 1
            return steep

        build(banks[0][0], banks[0][2])
        steep = far_band_steep(banks[0][1], banks[0][2])
        assert steep == 0, steep
        ok("one wall: beyond the water zone's far edge the ground rises back to the survey as a slope (no edge "
           "steeper than 45 degrees, no cliff)")
        build(banks[1][0], banks[1][2])
        mesh = terrain.data
        mesh.calc_loop_triangles()
        tris = [tuple(tuple(mesh.vertices[i].co) for i in lt.vertices) for lt in mesh.loop_triangles]
        for bank, line, params in banks:
            after = W.protrusions(tris, line, params)
            assert after == [], (bank.name, len(after))
            # no terrain edge crosses the wall's water face or back face lines inside the wall's extent
            crossing = 0
            for e in mesh.edges:
                a, b = mesh.vertices[e.vertices[0]].co, mesh.vertices[e.vertices[1]].co
                sa = W.station(line, a.x, a.y)
                sb = W.station(line, b.x, b.y)
                if sa is None or sb is None or not (2.0 < sa[2] < 38.0):
                    continue
                for dist in (0.0, 0.45):
                    da = (-W.side_sign(params) * sa[0]) - dist      # metres into the bank, relative to the face line
                    db = (-W.side_sign(params) * sb[0]) - dist
                    if da * db < -1e-6 and abs(da) > 1e-3 and abs(db) > 1e-3:
                        crossing += 1
            assert crossing == 0, (bank.name, crossing)
            zs_water = []
            for v in mesh.vertices:                     # 0.5 m out into the canal to the centreline, alongside
                st = W.station(line, v.co.x, v.co.y)
                if st and st[3] == 0.0 and 0.5 < W.side_sign(params) * st[0] < WIDTH / 2 - 0.01 and 3 < st[2] < 37:
                    zs_water.append(v.co.z)
            assert zs_water and max(zs_water) <= 0.3 - 1.5 + 1e-4, (bank.name, max(zs_water))
        ok(f"after (both banks): 0 protrusions, no terrain edge crosses either wall's face lines, the whole canal at "
           f"the authored bed ({0.3 - 1.5:.2f} m); the second wall did not undo the first")

        def water_bodies():
            out = []
            for o in bpy.context.scene.objects:
                if o.bobbin.role == "WATER":
                    vs = [(v.co.x, v.co.y) for v in o.data.vertices]
                    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(vs, vs[1:] + vs[:1]))) / 2
                    out.append((o, area, {round(v.co.z, 4) for v in o.data.vertices}))
            return out
        water = water_bodies()
        assert len(water) == 1, [o.name for o, _, _ in water]          # one body face to face: no centreline seam
        o, area, zs = water[0]
        assert zs == {0.3} and abs(area - WIDTH * 40.0) < 2.0, (zs, area)
        ok(f"one water body spans the canal from face to face ({area:.0f} m2 at 0.30 m): no seam at the centreline")

        snapshot = [tuple(v.co) for v in mesh.vertices]
        build(*[banks[0][i] for i in (0, 2)])
        assert len(mesh.vertices) == len(snapshot), (len(snapshot), len(mesh.vertices))   # cuts are idempotent
        moved = max(abs(a[2] - b.co.z) for a, b in zip(snapshot, mesh.vertices))
        assert moved < 1e-4, moved
        assert len(water_bodies()) == 1
        ok("re-grading the first wall leaves the terrain (and the second wall's grading) unchanged: no new cuts")

        for o in bpy.context.view_layer.objects:
            o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = terrain
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        ok("published: walls, towpaths, water surfaces and graded terrain")
        # removing the offside wall's curve and re-grading the towpath wall restores the survey on the far side
        off_line, off_params = banks[1][1], banks[1][2]
        bpy.data.objects.remove(banks[1][0])
        build(banks[0][0], banks[0][2])
        survey = terrain.data.attributes["bobbin_surveyed_z"].data
        restored = checked = 0
        for v in terrain.data.vertices:
            st = W.station(off_line, v.co.x, v.co.y)
            mine = W.grade(v.co.x, v.co.y, survey[v.index].value, banks[0][1], banks[0][2])[1]
            if st and st[3] == 0.0 and 0.1 < -W.side_sign(off_params) * st[0] < 4.0 and mine == "outside":
                checked += 1
                restored += abs(v.co.z - survey[v.index].value) < 1e-4
        assert checked > 50 and restored == checked, (checked, restored)
        assert json.loads(terrain["bobbin_graded_walls"]).keys() == {banks[0][0]["bobbin_structure_id"]}
        water = water_bodies()
        assert len(water) == 1 and abs(water[0][1] - WIDTH / 2 * 40.0) < 2.0, [(o.name, a) for o, a, _ in water]
        ok(f"offside wall removed: re-grading restores the surveyed terrain behind it ({checked} vertices) and the "
           "remaining wall gets its own water body back")
        # the published shared body is retired with a tombstone, so a delta leaves exactly one water body
        FID = addon.services.scene.FEATURE_ID
        stones = [s for s in bpy.context.scene.bobbin_world.deletions if s.kind == "feature:water"]
        assert len(stones) == 1, [(s.target, s.kind) for s in bpy.context.scene.bobbin_world.deletions]
        assert bpy.ops.bobbin.publish(scope="ALL", mode="DELTA") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        index = addon.services.world.read_index(str(world), addon.services.world.active(str(world)))
        pub = [f["id"] for f in index["features"]["water"]]
        assert pub == [water[0][0][FID]], (pub, water[0][0][FID], stones[0].target)
        ok("delta: the shared water body it replaced is removed from the game (tombstone), only the new body "
           "is published")
        # V1.4 D03 regression: a coarser 2 m grid whose vertices are offset from the wall (ends inside cells, a
        # cut vertex already on the line from the previous cell) - faces through which the line runs from an
        # existing vertex must still be cut
        ox, oy, step, n = 300.0, 0.0, 2.0, 35
        m2 = bpy.data.meshes.new("coarse terrain")
        m2.from_pydata([(ox - 35 + i * step, oy - 35 + j * step, 0.0) for j in range(n + 1) for i in range(n + 1)], [],
                       [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                        for j in range(n) for i in range(n)])
        coarse = bpy.data.objects.new("coarse terrain", m2)
        bpy.context.scene.collection.objects.link(coarse)
        line3 = [(ox, oy - 20 + 2 * k, 0.0) for k in range(21)]
        bank3 = bpy.data.objects.new("coarse bank", bpy.data.curves.new("coarse bank", "CURVE"))
        bank3.data.dimensions = "3D"
        sp = bank3.data.splines.new("POLY")
        sp.points.add(len(line3) - 1)
        for q, co in zip(sp.points, line3):
            q.co = (*co, 1.0)
        bpy.context.scene.collection.objects.link(bank3)
        p3 = {"water_side": "left", "water_level": -0.6, "depth": 1.5, "canal_half_width": 8.0}
        for o in bpy.context.scene.objects:
            o.select_set(o in (coarse, bank3))
        bpy.context.view_layer.objects.active = bank3
        assert bpy.ops.bobbin.canal_wall(towpath=2.0, blend=3.0, **p3) == {"FINISHED"}
        m2.calc_loop_triangles()
        tris3 = [tuple(tuple(m2.vertices[i].co) for i in lt.vertices) for lt in m2.loop_triangles]
        bad3 = W.protrusions(tris3, line3, p3)
        assert bad3 == [], len(bad3)
        ok("2 m grid offset from the wall (ends inside cells): 0 protrusions")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"canal wall test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
