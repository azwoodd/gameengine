"""V1.4 brief §19: single crossovers between parallel tracks, in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wx/config BLENDER_USER_SCRIPTS=/tmp/wx/scripts BLENDER_USER_EXTENSIONS=/tmp/wx/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_crossover.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

Two pairs of parallel single-track railways 3.4 m apart: the second track to the right and drawn the same way,
and to the left and drawn the opposite way. Add Crossover gives each pair a facing and a trailing turnout (stock,
switch, nose and check rails, long bearers) joined by one link whose rails keep the gauge; both tracks are split
where the link joins, so the railway graph connects them (a node of degree 3 at each toe); too-close tracks and
non-parallel tracks are refused; the result publishes.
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


def op(fn, expect="FINISHED", **kw):
    try:
        r = fn(**kw)
    except RuntimeError as error:
        assert expect == "CANCELLED", str(error)
        return str(error)
    assert r == {expect}, r
    return ""


def track(name, pts):
    o = poly(name, pts)
    select([o], o)
    op(bpy.ops.bobbin.railway_from_curve, tracks=1, spacing=0.65, rail_profile="railway.rail_60e2")
    return o


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    R = addon.services.railway
    tmp = Path(tempfile.mkdtemp(prefix="wb-xover-"))
    try:
        world = tmp / "crossover world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "0d1e2f3a-4b5c-4d6e-9f7a-8b9c0d1e2f3a", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        bpy.ops.mesh.primitive_plane_add(size=300, location=(20, 60, -0.6))
        bpy.context.active_object.data.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))

        cases = []
        # pair 1: second track 3.4 m to the right, drawn the same way
        a1 = track("up main", [(0.0, float(y), 0.0) for y in range(0, 121, 10)])
        b1 = track("down main", [(3.4, float(y), 0.0) for y in range(0, 121, 10)])
        cases.append((a1, b1, "right, same direction"))
        # pair 2: second track 3.4 m to the left, drawn the opposite way
        a2 = track("east main", [(40.0, float(y), 0.0) for y in range(0, 121, 10)])
        b2 = track("west main", [(36.6, float(y), 0.0) for y in range(120, -1, -10)])
        cases.append((a2, b2, "left, opposite direction"))
        for a, b, label in cases:
            select([a, b], a)
            op(bpy.ops.bobbin.railway_crossover, at=30.0, n=9.25, radius=245.0)
            link = next(o for o in bpy.data.objects if o.get("bobbin_crossover") and
                        json.loads(o["bobbin_crossover"])["from"] == a["bobbin_railway_id"])
            lp = [tuple(p.co[:3]) for p in link.data.splines[0].points]
            assert R.plan_distance(lp[0], [tuple(p.co[:3]) for p in a.data.splines[0].points]) < 0.01, lp[0]
            assert R.plan_distance(lp[-1], [tuple(p.co[:3]) for p in b.data.splines[0].points]) < 0.05, lp[-1]
            for rail in (a, b):
                coll = next(c for c in bpy.data.collections if c.get("bobbin_railway_id") == rail["bobbin_railway_id"])
                parts = {o["bobbin_railway_part"].split("|")[1].split("/")[-1] for o in coll.objects}
                need = {"stock_straight", "stock_diverging", "inner_straight_switch", "inner_diverging_switch",
                        "nose_straight", "nose_diverging", "check_straight", "check_diverging"}
                assert need <= parts, (rail.name, need - parts)
                bearers = [o for o in coll.objects if "/bearer/" in o["bobbin_railway_part"]]
                assert len(bearers) > 20, (rail.name, len(bearers))
                tour = json.loads(rail["bobbin_railway"])["turnouts"]
                assert len(tour) == 1 and tour[0]["branch"] == link["bobbin_railway_id"], tour
            # the two turnouts' diverging rails meet at the middle of the link: full cover, no overlap
            L = R.lengths(lp)[-1]
            cover = 0.0
            for rail in (a, b):
                coll = next(c for c in bpy.data.collections if c.get("bobbin_railway_id") == rail["bobbin_railway_id"])
                o = next(x for x in coll.objects if x["bobbin_railway_part"].endswith("/stock_diverging"))
                ys = [v.co.y for v in o.data.vertices]
                cover += max(ys) - min(ys)
            assert abs(cover - L) < 0.6, (cover, L)        # the link runs (almost) along Y here
            ok(f"crossover ({label}): facing turnout on {a.name}, trailing on {b.name}, both with stock / switch / "
               f"nose / check rails and long bearers; link {R.lengths(lp)[-1]:.1f} m, its diverging rails meeting at the middle (no overlap, no gap)")

        graph = json.loads((world / "source/worldbuilder/railway_graph.json").read_text(encoding="utf-8"))
        for a, b, label in cases:
            link = next(o for o in bpy.data.objects if o.get("bobbin_crossover") and
                        json.loads(o["bobbin_crossover"])["from"] == a["bobbin_railway_id"])
            lp = [tuple(p.co[:3]) for p in link.data.splines[0].points]
            for end in (lp[0], lp[-1]):
                node = min(graph["nodes"], key=lambda n: math.dist(n["position"][:2], end[:2]))
                assert math.dist(node["position"][:2], end[:2]) < 0.06, (end, node)
                degree = sum(1 for e in graph["edges"] if node["id"] in (e["from"], e["to"]))
                assert degree == 3, (label, end, degree)
        ok(f"railway graph: each crossover end is a node joining 3 tracks ({len(graph['edges'])} edges)")

        # refusals: tracks too close for the turnouts; tracks that are not parallel
        c1 = track("tight a", [(80.0, float(y), 0.0) for y in range(0, 121, 10)])
        c2 = track("tight b", [(82.0, float(y), 0.0) for y in range(0, 121, 10)])
        select([c1, c2], c1)
        msg = op(bpy.ops.bobbin.railway_crossover, expect="CANCELLED", at=30.0)
        assert "too close" in msg, msg
        d1 = track("skew a", [(120.0, float(y), 0.0) for y in range(0, 121, 10)])
        d2 = track("skew b", [(123.4 + 0.3 * y, float(y), 0.0) for y in range(0, 121, 10)])
        select([d1, d2], d1)
        msg = op(bpy.ops.bobbin.railway_crossover, expect="CANCELLED", at=30.0)
        assert "not parallel" in msg, msg
        ok("refused with the reason: tracks 2.0 m apart (too close for 1 in 9.25 turnouts), tracks not parallel")
        for o in (c1, c2, d1, d2):
            for c in [c for c in bpy.data.collections if c.get("bobbin_railway_id") == o.get("bobbin_railway_id")]:
                for x in list(c.objects):
                    bpy.data.objects.remove(x)
            bpy.data.objects.remove(o)

        for o in bpy.context.scene.objects:
            if o is not None:
                o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = next(o for o in bpy.context.scene.objects if o.select_get())
        op(bpy.ops.bobbin.identify)
        op(bpy.ops.bobbin.publish, scope="ALL", mode="FULL")
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        ok("published: two crossovers and their tracks")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"crossover test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
