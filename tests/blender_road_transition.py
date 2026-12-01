"""V1.4 brief §17: road width transitions in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wr2/config BLENDER_USER_SCRIPTS=/tmp/wr2/scripts BLENDER_USER_EXTENSIONS=/tmp/wr2/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_road_transition.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

A 120 m main road (7.3 m, 2.5 m pavements) narrows at 40 m over 15 m to 5.5 m with a 3.5 m left pavement and no
right pavement, and a side street meets it in the narrow part. Checks: one continuous carriageway whose edge
follows the taper, the pavement starts exactly at the kerb line (no overlapping or gapping strips), the kerb
upstand stays 0.125 m, carriageway and pavement UVs keep 4 m per repeat through the taper, the edge line follows
the width, the junction is built, the change survives Road From Curve with new settings, Road Edge Curves follow
the kerb, a registered HB2 kerb repeated along the tapering edge is placed at its own size (never scaled), and
the result publishes.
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


def part(curve, suffix):
    objs = [o for o in bpy.data.objects if o.get("bobbin_road_source") == curve.name and o.type == "MESH"
            and o.name.split(" ")[-1].startswith(suffix)]
    assert objs, (suffix, sorted(o.name for o in bpy.data.objects if o.get("bobbin_road_source") == curve.name))
    verts, faces, uvs = [], [], []
    for o in objs:
        mw = o.matrix_world
        base = len(verts)
        verts += [tuple(mw @ v.co) for v in o.data.vertices]
        uvl = o.data.uv_layers.active.data if o.data.uv_layers else None
        for poly in o.data.polygons:
            faces.append([base + i for i in poly.vertices])
            uvs.append([tuple(uvl[li].uv) for li in poly.loop_indices] if uvl else None)
    return verts, faces, uvs


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    R = addon.services.roads
    tmp = Path(tempfile.mkdtemp(prefix="wb-roadtr-"))
    try:
        world = tmp / "road world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "9c0d1e2f-3a4b-4c5d-8e6f-7a8b9c0d1e2f", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout, prefs.infra_library = str(ROOT), 1.0, str(tmp / "kit")
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        mesh = bpy.data.meshes.new("terrain")
        n = 40
        mesh.from_pydata([(-20 + 160 * i / n, -40 + 80 * j / n, 0.0) for j in range(n + 1) for i in range(n + 1)], [],
                         [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                          for j in range(n) for i in range(n)])
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x / 4, co.y / 4)
        mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        terrain = bpy.data.objects.new("terrain", mesh)
        bpy.context.scene.collection.objects.link(terrain)

        road = poly("Liverpool Road", [(0.0, 0.0, 0.0), (120.0, 0.0, 0.0)])
        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False) == {"FINISHED"}
        select([road], road)
        r = bpy.ops.bobbin.road_section(station=40.0, taper=15.0, width=5.5, pavement_left=3.5, pavement_right=0.0,
                                        kerb=0.125, lanes=2)
        assert r == {"FINISHED"}, r
        params = json.loads(road["bobbin_road_params"])
        assert len(params["sections"]) == 1, params
        # a side street meeting the narrow part from the north (left side)
        side = poly("Collier Street", [(90.0, 2.75, 0.0), (90.0, 40.0, 0.0)])
        select([side], side)
        assert bpy.ops.bobbin.road_from_curve(preset="residential", furniture=False) == {"FINISHED"}
        ok("Liverpool Road narrows 7.3 -> 5.5 m at 40 m over 15 m (left pavement 2.5 -> 3.5 m, right 2.5 -> 0); "
           "Collier Street joins it at 90 m")

        rv, rf, ruv = part(road, "road")
        pv, pf, puv = part(road, "pavement_left")
        for x in (10.0, 44.0, 47.5, 51.0, 70.0):
            near = [v for v in rv if abs(v[0] - x) < 1.01]
            # carriageway edge at the vertices nearest this station
            xs = sorted({round(v[0], 4) for v in near}, key=lambda vx: abs(vx - x))
            x0 = xs[0]
            e = max(v[1] for v in rv if abs(v[0] - x0) < 1e-4)
            qe = R.section_at(params, x0)
            assert abs(e - qe["width"] / 2) < 1e-3, (x0, e, qe["width"] / 2)
            pin = [v for v in pv if abs(v[0] - x0) < 1e-4]
            assert pin and abs(min(v[1] for v in pin) - e) < 1e-3, (x0, min(v[1] for v in pin), e)
            road_edge_z = max(v[2] for v in rv if abs(v[0] - x0) < 1e-4 and abs(v[1] - e) < 1e-3)
            kerb_top = max(v[2] for v in pin if abs(v[1] - e) < 1e-3)
            assert abs(kerb_top - road_edge_z - 0.125) < 1e-4, (x0, kerb_top - road_edge_z)
        ok("one continuous carriageway: its edge follows the taper, the left pavement starts exactly at the kerb line "
           "(no overlapping or gapping strips) and the kerb upstand stays 0.125 m")

        def ratios(verts, faces, uvs):
            out = []
            for f, uv in zip(faces, uvs):
                if uv is None or len(f) < 3:
                    continue
                p = [verts[i] for i in f]
                zs = [v[2] for v in p]
                if max(zs) - min(zs) > 0.2:
                    continue                                    # kerb faces / walls
                area = abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p)))) / 2
                uva = abs(sum(uv[i][0] * uv[(i + 1) % len(uv)][1] - uv[(i + 1) % len(uv)][0] * uv[i][1] for i in range(len(uv)))) / 2
                if area > 0.5:
                    out.append((uva / area, sum(v[0] for v in p) / len(p)))
            return out
        rr = ratios(rv, rf, ruv) + ratios(pv, pf, puv)
        taper = [r for r, x in rr if 40 < x < 55]
        assert taper and all(abs(r * 16 - 1) < 0.03 for r, _ in rr), sorted({round(r * 16, 3) for r, _ in rr})
        ok(f"carriageway and pavement UVs at 4 m per repeat on all {len(rr)} surface faces, {len(taper)} of them in "
           "the taper (no stretching while widening or narrowing)")

        assert any("junction" in o.name.lower() for o in bpy.data.objects if o.type == "MESH"), \
            sorted(o.name for o in bpy.data.objects)
        lamps = [o for o in bpy.data.objects if o.get("bobbin_road_furniture") and
                 json.loads(o["bobbin_road_furniture"])[0] in (road.name, side.name)]
        assert not lamps, [o.name for o in lamps]                  # built with furniture off: none after rebuilds
        ok("the side street's T-junction in the narrowed section is built; no furniture (switched off) after rebuilds")

        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False, update_neighbours=True) == {"FINISHED"}
        assert json.loads(road["bobbin_road_params"]).get("sections") == params["sections"]
        ok("the cross-section change survives Road From Curve with new settings")

        select([road], road)
        assert bpy.ops.bobbin.road_edge_curves() == {"FINISHED"}
        edge = next(o for o in bpy.data.objects if o.get("bobbin_road_edge_of") == f"{road.name}|left|kerb")
        pts = [tuple(p.co[:3]) for p in edge.data.splines[0].points]
        for x, y, z in pts:
            q = R.section_at(params, x)
            assert abs(y - q["width"] / 2) < 1e-4 and abs(z - (-0.025 * q["width"] / 2 + 0.125)) < 1e-4, (x, y, z)
        n_edge = len(bpy.data.objects)
        assert bpy.ops.bobbin.road_edge_curves() == {"FINISHED"} and len(bpy.data.objects) == n_edge
        ok(f"Road Edge Curves: the left kerb curve follows the taper ({len(pts)} points); re-running updates in place")

        # the user's HB2 kerb, registered, repeated along the tapering kerb line: placed, never scaled
        infra = addon.operators.infrastructure
        prof = infra.profiles()["kerb.hb2"]
        root = infra.build_template(bpy.context, prof)
        select([root], root)
        assert bpy.ops.bobbin.infra_register(profile="kerb.hb2") == {"FINISHED"}
        bpy.context.window_manager.bobbin_infra.choice = json.loads(root["bobbin_infra_asset"])["asset_id"]
        select([edge], edge)
        assert bpy.ops.bobbin.infra_repeat() == {"FINISHED"}
        coll = next(c for c in bpy.data.collections if c.name.startswith("repeat "))
        kerbs = list(coll.objects)
        assert len(kerbs) > 100, len(kerbs)
        for o in kerbs:
            sc = o.matrix_world.to_scale()
            assert max(abs(c - 1.0) for c in sc) < 1e-4, (o.name, tuple(sc))
            x, y = o.matrix_world.translation.x, o.matrix_world.translation.y
            q = R.section_at(params, x)
            assert abs(y - q["width"] / 2) < 0.02, (x, y, q["width"] / 2)
        assert len({o.data.name for o in kerbs}) == 1
        ok(f"{len(kerbs)} registered HB2 kerbs along the tapering kerb line: all at scale 1.0 (placed, never "
           "stretched), one shared mesh, each on the kerb line")
        for o in kerbs:
            bpy.data.objects.remove(o)
        for o in [o for o in bpy.data.objects if o.get("bobbin_infra_template") or o.get("bobbin_road_edge_of")]:
            bpy.data.objects.remove(o)

        select([terrain], terrain)
        assert bpy.ops.bobbin.conform_terrain() == {"FINISHED"}
        tz = {round(v.co.x, 1): v.co.z for v in terrain.data.vertices if abs(v.co.y + 4.0) < 0.6 and 70 < v.co.x < 85}
        assert tz and max(tz.values()) > -0.05, tz                  # 4 m south at 70-85 m: no pavement there now
        ok("Conform Terrain follows the narrowed footprint (open ground where the right pavement has ended)")
        for o in bpy.context.scene.objects:
            if o is not None:
                o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = terrain
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        ok("published: tapering road, junction and terrain")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"road transition test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
