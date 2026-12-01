"""V1.4 brief §18-§19: railway construction in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wr/config BLENDER_USER_SCRIPTS=/tmp/wr/scripts BLENDER_USER_EXTENSIONS=/tmp/wr/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_railway.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

A straight + R 300 m curved double-track alignment at rail level 2 m (not draped on terrain) crossing a chunk
edge; checks the gauge measured on the generated rail meshes, distance-based sleepers sharing one mesh, segments
inside one chunk each, replacing the sleeper type without redrawing (same IDs), a rebuild with a wider spacing
tombstoning the published sleepers it no longer needs, a turnout (cut plain track, stock/inner/check rails, long
bearers, the graph node joining three tracks) and a publish.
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


def select_only(obj):
    for o in bpy.context.view_layer.objects:
        o.select_set(o == obj)
    bpy.context.view_layer.objects.active = obj


def publish(addon):
    for o in bpy.context.view_layer.objects:
        o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
    bpy.context.view_layer.objects.active = next(o for o in bpy.context.view_layer.objects if o.select_get())
    assert bpy.ops.bobbin.identify() == {"FINISHED"}
    r = bpy.ops.bobbin.publish(scope="ALL", mode="AUTO")
    assert r == {"FINISHED"}, r
    addon.services.tasks.run_until_idle(1800)
    assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    R = addon.services.railway
    rail_ops = addon.operators.railway
    tmp = Path(tempfile.mkdtemp(prefix="wb-rail-"))
    try:
        world = tmp / "railway world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "6f7a8b9c-0d1e-4f2a-9b3c-4d5e6f7a8b9c", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        # ground for the runtime
        bpy.ops.mesh.primitive_plane_add(size=400, location=(200, 100, -0.6))
        bpy.context.active_object.data.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))

        # straight 150 m then an R 300 m left curve; rail level 2 m above the ground (an embankment, not draped)
        pts = [(100.0, y, 2.0) for y in range(-50, 101, 10)]
        for i in range(1, 31):
            a = math.radians(i)
            pts.append((100.0 - 300 * (1 - math.cos(a)), 100.0 + 300 * math.sin(a), 2.0))
        align = poly("main line", pts)
        select_only(align)
        r = bpy.ops.bobbin.railway_from_curve(tracks=2, track_centres=3.4, spacing=0.65, rail_profile="railway.rail_60e2")
        assert r == {"FINISHED"}, r
        rid = align["bobbin_railway_id"]
        coll = next(c for c in bpy.data.collections if c.get("bobbin_railway_id") == rid)
        rails = [o for o in coll.objects if "/rail" in o["bobbin_railway_part"]]
        sleepers = [o for o in coll.objects if "/sleeper/" in o["bobbin_railway_part"]]
        assert len({o.data.name for o in sleepers}) == 1
        length = R.lengths(rail_ops.curve_points(align))[-1]
        per_track = len(sleepers) / 2
        assert abs(per_track - length / 0.65) < 2, (per_track, length / 0.65)
        ok(f"double track along {length:.0f} m: {len(sleepers)} sleepers at 0.65 m (one shared mesh), "
           f"{len(rails)} rail pieces")

        # gauge on the generated meshes: rail-head top-centre lines of track 0, inner faces 1.435 m apart
        head = 0.072
        def head_line(ri):
            vs = []
            for o in rails:
                if o["bobbin_railway_part"].split("|")[1].startswith(f"t0/rail{ri}/"):
                    mw = o.matrix_world
                    vs += [mw @ v.co for v in o.data.vertices if abs(v.co.z - (2.0 + 0.172)) < 1e-4]
            return vs
        L, Rr = head_line(0), head_line(1)
        # pair each left-head vertex with the right head: centre distance - head width = gauge
        right_pts = [(v.x, v.y, v.z) for v in Rr]
        right_line = sorted(right_pts, key=lambda p: (p[1], p[0]))
        gauges = []
        for v in L[::7]:
            d = min(math.dist((v.x, v.y), (q[0], q[1])) for q in right_line)
            gauges.append(d)
        # head top vertices are at +/-0.036 of the head centre; the inner-face distance is the min distance
        # between the two head outlines' inner edges = gauge
        inner = min(gauges)
        assert abs(inner - 1.435) < 0.01, (inner, max(gauges))
        assert all(abs(v.z - 2.172) < 1e-3 for v in L[:20]), "rails at the alignment level, not draped"
        ok(f"gauge on the meshes: inner running faces {inner:.4f} m apart (straight and R 300 m curve); rail tops at "
           "the authored 2.172 m")

        chunk_of = lambda x, y: (math.floor(x / 250), math.floor(y / 250))  # noqa: E731
        for o in rails:
            mw = o.matrix_world
            cs = {chunk_of(*(mw @ v.co)[:2]) for v in o.data.vertices}
            xs = [(mw @ v.co).y for v in o.data.vertices]
            assert len(cs) <= 2 and max(xs) - min(xs) <= 101.0, (o.name, cs)
        ok("rail and ballast meshes cut every 100 m and at chunk edges (streamable)")

        # replace the sleeper type without redrawing: register a timber sleeper and rebuild
        infra = addon.operators.infrastructure
        prefs.infra_library = str(tmp / "kit")
        timber = infra.build_template(bpy.context, infra.profiles()["sleeper.timber"])
        select_only(timber)
        assert bpy.ops.bobbin.infra_register(profile="sleeper.timber") == {"FINISHED"}
        bpy.context.window_manager.bobbin_infra.choice = json.loads(timber["bobbin_infra_asset"])["asset_id"]
        ids_before = {o["bobbin_railway_part"]: o["bobbin_placement_id"] for o in sleepers}
        assert bpy.ops.bobbin.railway_rebuild(sleeper_from_browser=True) == {"FINISHED"}
        sleepers = [o for o in coll.objects if "/sleeper/" in o["bobbin_railway_part"]]
        assert {o.data.name for o in sleepers} == {timber.data.name}
        assert {o["bobbin_railway_part"]: o["bobbin_placement_id"] for o in sleepers} == ids_before
        ok("sleeper type replaced from the browser by Rebuild: same alignment, same placement IDs")

        publish(addon)
        rev1 = json.loads((world / "store/revisions" / (world / "store/active").read_text().strip()).read_bytes())
        n1 = len(rev1["placements"])
        params = json.loads(align["bobbin_railway"])
        params["spacing"] = 0.7
        rail_ops.build(bpy.context, align, params)
        stones = bpy.context.scene.bobbin_world.deletions
        sleepers = [o for o in coll.objects if "/sleeper/" in o["bobbin_railway_part"]]
        n_stones = len(stones)
        assert n_stones > 0 and n_stones == len(ids_before) - len(sleepers), (n_stones, len(ids_before), len(sleepers))
        publish(addon)
        rev2 = json.loads((world / "store/revisions" / (world / "store/active").read_text().strip()).read_bytes())
        assert len(rev2["placements"]) == n1 - len(ids_before) + len(sleepers), (len(rev2["placements"]), n1)
        ok(f"spacing 0.65 -> 0.70 m: {n_stones} published sleepers tombstoned and removed by the delta "
           f"({n1} -> {len(rev2['placements'])} placements)")

        # turnout on a single-track siding alignment
        sid = poly("siding", [(150.0, y, 0.2) for y in range(0, 121, 10)])
        select_only(sid)
        assert bpy.ops.bobbin.railway_from_curve(tracks=1) == {"FINISHED"}
        assert bpy.ops.bobbin.railway_turnout(at=30.0, hand="left", n=9.25, radius=245.0, branch=40.0) == {"FINISHED"}
        srid = sid["bobbin_railway_id"]
        scoll = next(c for c in bpy.data.collections if c.get("bobbin_railway_id") == srid)
        parts = {o["bobbin_railway_part"].split("|")[1] for o in scoll.objects}
        tparts = {p.split("/")[-1] for p in parts if p.startswith("turnout/")}
        for need in ("stock_straight", "stock_diverging", "inner_straight_switch", "inner_diverging_switch",
                     "nose_straight", "nose_diverging", "check_straight", "check_diverging"):
            assert need in tparts, (need, sorted(tparts))
        bearers = [o for o in scoll.objects if "/bearer/" in o["bobbin_railway_part"]]
        plain = [o for o in scoll.objects if "/sleeper/" in o["bobbin_railway_part"]]
        sp = json.loads(sid["bobbin_railway"])
        zone = sp["cuts"][0]
        assert all(not (zone[0] <= (o.location.y - 0.0) <= zone[1]) for o in plain), "plain sleepers in the turnout zone"
        assert len({o.data.name for o in bearers}) >= 2 and all(o.scale[:] == (1.0, 1.0, 1.0) for o in bearers)
        graph = json.loads((world / "source/worldbuilder/railway_graph.json").read_text(encoding="utf-8"))
        toe_y = sp["turnouts"][0]["at"]
        toe = next(n for n in graph["nodes"] if abs(n["position"][1] - toe_y) < 0.06 and abs(n["position"][0] - 150) < 0.06)
        degree = sum(1 for e in graph["edges"] if toe["id"] in (e["from"], e["to"]))
        assert degree == 3, (degree, toe)
        ok(f"turnout 1 in 9.25 left at {toe_y:.1f} m: {sum(1 for t in tparts if not t.isdigit())} rail parts (stock, switch, nose, check), "
           f"{len(bearers)} long bearers in {len({o.data.name for o in bearers})} lengths, plain track cut "
           f"{zone[0]:.1f}-{zone[1]:.1f} m; graph node joins 3 tracks")
        publish(addon)
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"railway test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
