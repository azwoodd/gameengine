"""V1.3 road network regression fixtures in Blender (docs/v1.3/DEFECTS.md R01-R06).

    BLENDER_USER_CONFIG=/tmp/wr/config BLENDER_USER_SCRIPTS=/tmp/wr/scripts BLENDER_USER_EXTENSIONS=/tmp/wr/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_road_network.py -- \
        --zip dist/WorldBuilder_V1.3.zip

Builds, with the real operators:
  * a curving street drawn as two curves sharing an end (an OSM way split) + a side street T + a second side
    street 16 m further along (closely spaced junctions);
  * then adds a crossing road and checks no earlier road lost surface it should keep;
  * makes a built road invalid and checks the rebuild changes nothing (transactional);
  * repairs a sharp, surveyed-looking bend with Repair Alignment and builds it;
  * conforms two terrain tiles sharing an edge and checks the actual triangles: no terrain above any road, the
    shared tile edge identical on both tiles.
"""
import json
import math
import os
from pathlib import Path
import sys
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
    return r


def refuse(_op, **kw):
    g, f = _op.split(".")
    try:
        r = getattr(getattr(bpy.ops, g), f)(**kw)
    except RuntimeError as error:
        return str(error)
    assert r == {"CANCELLED"}, f"{_op} should be refused -> {r}"
    return ""


def select(*objs):
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        if o is not None:
            o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[-1]


def curve(name, pts):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    sp = data.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts):
        p.co = (c[0], c[1], c[2], 1.0)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def arc(cx, cy, r, a0, a1, n, z=0.0):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n)), z)
            for k in range(n + 1)]


def road_area(name):
    """Plan area of a road's carriageway top surface (world)."""
    total = 0.0
    for o in bpy.data.objects:
        if o.get("bobbin_road_source") == name and o.get("bobbin_road_part") == "road":
            m = o.data
            m.calc_loop_triangles()
            mw = o.matrix_world
            for t in m.loop_triangles:
                if (mw.to_3x3() @ t.normal).z > 0.3:
                    a, b, c = (mw @ m.vertices[i].co for i in t.vertices)
                    total += abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) / 2
    return total


def junction_keys():
    return sorted(o["bobbin_junction"] for o in bpy.data.objects if o.get("bobbin_junction"))


def tile(name, x0, y0, size, n):
    bm = bmesh.new()
    verts = {}
    for j in range(n + 1):
        for i in range(n + 1):
            x, y = x0 + size * i / n, y0 + size * j / n
            verts[(i, j)] = bm.verts.new((x, y, 0.6 * math.sin(x / 13.0) + 0.4 * math.cos(y / 9.0) + 0.3))
    for j in range(n):
        for i in range(n):
            bm.faces.new((verts[(i, j)], verts[(i + 1, j)], verts[(i + 1, j + 1)], verts[(i, j + 1)]))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    roads_ops = addon.operators.roads
    bpy.context.preferences.addons[MODULE].preferences.engine_dir = str(ROOT)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)

    # 1. Curving street split into two ways (OSM), with two side streets 16 m apart.
    w1 = curve("deansgate a", arc(0, -200, 200, 70, 90, 10))
    w2 = curve("deansgate b", arc(0, -200, 200, 90, 110, 10))
    s1 = curve("side 1", [(-8.0, 0.6, 0.0), (-8.0, 45.0, 0.0)])
    s2 = curve("side 2", [(8.0, 0.6, 0.0), (8.0, 45.0, 0.0)])
    for c in (w1, w2, s1, s2):
        select(c)
        op("bobbin.road_from_curve", furniture=False)
    keys = junction_keys()
    assert not any("deansgate a" in k and "deansgate b" in k for k in keys), keys  # the split is a joint
    assert len(keys) == 2, keys
    full_b = road_area("deansgate b")
    length_a = sum(math.dist(a, b) for a, b in zip(roads_ops.centreline(w1), roads_ops.centreline(w1)[1:]))
    # whole carriageway except the side street's T (at most 2 x 10 m of it)
    assert road_area("deansgate a") > 0.95 * 7.3 * (length_a - 20.0), (road_area("deansgate a"), 7.3 * length_a)
    ok(f"split OSM way is a joint (no junction, V1.2 cut ~30 m); side streets 16 m apart -> 2 junctions {keys}")

    # 2. Add a crossing road far along the street: earlier roads keep their surface outside the new junction.
    before = {n: road_area(n) for n in ("deansgate a", "deansgate b", "side 1", "side 2")}
    cross = curve("cross", [(-70.0, -25.0, 0.0), (-30.0, 15.0, 0.0)])   # crosses deansgate b near x = -48
    select(cross)
    op("bobbin.road_from_curve", furniture=False)
    after = {n: road_area(n) for n in before}
    assert after["side 1"] == before["side 1"] and after["side 2"] == before["side 2"], (before, after)
    lost = before["deansgate a"] + before["deansgate b"] - after["deansgate a"] - after["deansgate b"]
    assert lost < 2 * 7.3 * 20, lost   # only the new junction's own cut, not tens of metres
    assert len(junction_keys()) == 3, junction_keys()
    ok(f"adding a crossing road removes only its junction area ({lost:.0f} m2 of the street), side streets untouched")

    # 3. Transactional: make a built road invalid (a 0.5 m kink) -> rebuild refused, nothing changes.
    snapshot = {o.name: (tuple(o.location), len(o.data.vertices)) for o in bpy.data.objects if o.type == "MESH"}
    sp = s2.data.splines[0]
    sp.points[1].co = (8.0, 45.0, 30.0, 1.0)   # 66 % gradient
    msg = refuse("bobbin.rebuild_roads")
    now = {o.name: (tuple(o.location), len(o.data.vertices)) for o in bpy.data.objects if o.type == "MESH"}
    assert now == snapshot, "a refused rebuild must not change any generated mesh"
    sp.points[1].co = (8.0, 45.0, 0.0, 1.0)
    op("bobbin.rebuild_roads")
    ok("invalid edit to a built road: rebuild refused, every generated mesh unchanged; fixed -> rebuilt")

    # 4. Repair a sharp surveyed bend (V1.2: "Bend radius 0.8 m is tighter than the road's half width").
    bend = curve("osm bend", [(100, 0, 0), (120, 0, 0), (121.5, 1.2, 0), (123, 4, 0), (124, 20, 0)])
    select(bend)
    msg = refuse("bobbin.road_from_curve")
    assert "bend radius" in msg.lower() or msg == "", msg
    op("bobbin.repair_alignment", max_offset=3.0, vertical=False, rebuild=False)
    assert bend.get("bobbin_road_original")
    op("bobbin.road_from_curve", furniture=False)
    assert road_area("osm bend") > 100
    op("bobbin.restore_alignment")
    assert not bend.get("bobbin_road_original")
    pts = roads_ops.centreline(bend)
    assert abs(pts[2][0] - 121.5) < 1e-4, pts[:3]
    select(bend)
    op("bobbin.repair_alignment", max_offset=3.0, vertical=False, rebuild=True)
    ok("sharp surveyed bend: refused with a hint, Repair Alignment (<= 3 m) builds it, Restore puts the survey back")

    # 5. Conform two terrain tiles sharing an edge; check the actual triangles.
    t1 = tile("tile 0 0", -80.0, -60.0, 80.0, 20)
    t2 = tile("tile 1 0", 0.0, -60.0, 80.0, 20)
    select(t1, t2)
    op("bobbin.conform_terrain", spacing=1.0)
    road_tris = roads_ops._road_top_triangles()
    R = addon.services.roads
    left = R.protrusions(roads_ops._terrain_triangles(t1) + roads_ops._terrain_triangles(t2), road_tris)
    if left and os.environ.get("WB_DEBUG"):
        x, y = left[0][0], left[0][1]
        for o in bpy.data.objects:
            if o.type != "MESH" or not (o.get("bobbin_road_part") or o.get("bobbin_junction") or o.get("bobbin_junction_part")):
                continue
            m = o.data
            m.calc_loop_triangles()
            for t in m.loop_triangles:
                tri = [tuple(o.matrix_world @ m.vertices[i].co) for i in t.vertices]
                z = R._tri_z(tri, x, y)
                if z is not None:
                    print("DEBUG owner", o.name, round(z, 3), "normal z", round(t.normal.z, 2))
    assert not left, left[:3]
    edge1 = sorted((round(v.co.y, 4), round(v.co.z, 5)) for v in t1.data.vertices if abs(v.co.x) < 1e-6)
    edge2 = sorted((round(v.co.y, 4), round(v.co.z, 5)) for v in t2.data.vertices if abs(v.co.x) < 1e-6)
    common = set(y for y, _ in edge1) & set(y for y, _ in edge2)
    h1 = {y: z for y, z in edge1 if y in common}
    h2 = {y: z for y, z in edge2 if y in common}
    assert h1 == h2, [(y, h1[y], h2[y]) for y in common if h1[y] != h2[y]][:5]
    # Non-destructive: move the cross road away and re-conform - the ground it vacated returns to the survey.
    src = list(t1.data.attributes["bobbin_source_z"].data)
    assert len(src) == len(t1.data.vertices)
    for p in cross.data.splines[0].points:
        p.co = (p.co[0], p.co[1] - 30.0, p.co[2], 1.0)
    select(cross)
    op("bobbin.road_from_curve", furniture=False)
    select(t1, t2)
    op("bobbin.conform_terrain", spacing=1.0)
    def off_old_line(v):  # distance to the cross road's old line, and far from every remaining road
        x, y = v.co.x + 70.0, v.co.y + 25.0
        t = max(0.0, min(1.0, (x * 40 + y * 40) / 3200.0))
        return math.hypot(x - 40 * t, y - 40 * t)
    current = [roads_ops.centreline(c) for c in bpy.data.objects if c.type == "CURVE" and c.get("bobbin_road_params")]
    far = lambda v: min(R.nearest_on_polyline(pts, v.co.x, v.co.y)[0] for pts in current) > 12.0  # noqa: E731
    vacated = [v for v in t1.data.vertices if off_old_line(v) < 0.6 and far(v)]
    restored = [abs(v.co.z - (0.6 * math.sin(v.co.x / 13.0) + 0.4 * math.cos(v.co.y / 9.0) + 0.3)) for v in vacated]
    assert vacated and max(restored) < 0.02, max(restored) if restored else "no vertices"
    left = R.protrusions(roads_ops._terrain_triangles(t1) + roads_ops._terrain_triangles(t2), roads_ops._road_top_triangles())
    assert not left, left[:3]
    ok(f"conform over 2 tiles: no terrain triangle above any road ({len(road_tris)} road triangles checked), shared "
       f"edge identical ({len(common)} vertices); moving a road restores the ground it left (max {max(restored):.3f} m)")
    # 6. UK presets and markings (provisional dimensions, data/road_markings_uk.json).
    res_road = curve("high street", [(-60.0, 80.0, 0.0), (60.0, 80.0, 0.0)])
    select(res_road)
    op("bobbin.road_from_curve", preset="residential", left_kerb="double_yellow", furniture=False)
    op("bobbin.add_marking_range", start=20.0, end=40.0, side="right", kind="single_yellow")
    parts = {o.get("bobbin_road_part"): o for o in bpy.data.objects if o.get("bobbin_road_source") == "high street"}
    assert "yellow_lines" in parts and parts["yellow_lines"].data.materials[0].name == "road marking yellow", parts
    ys = [(parts["yellow_lines"].matrix_world @ v.co).y for v in parts["yellow_lines"].data.vertices]
    assert min(ys) > 80.0 - 2.75 - 0.01 and max(ys) < 80.0 + 2.75 + 0.01, (min(ys), max(ys))
    right = [parts["yellow_lines"].matrix_world @ v.co for v in parts["yellow_lines"].data.vertices]
    right = [v for v in right if v.y < 80.0]    # right of travel (eastbound): south
    assert right and min(v.x for v in right) > -60 + 20 - 0.01 and max(v.x for v in right) < -60 + 40 + 0.01
    assert "markings" not in parts or not parts["markings"].data.polygons, "residential preset: no centre line"
    dual = curve("ring road", [(-60.0, 140.0, 0.0), (60.0, 140.0, 0.0)])
    select(dual)
    op("bobbin.road_from_curve", preset="dual_carriageway", furniture=False)
    dparts = {o.get("bobbin_road_part"): o for o in bpy.data.objects if o.get("bobbin_road_source") == "ring road"}
    assert "reservation" in dparts and dparts["reservation"].data.materials[0].name.startswith("grass"), dparts
    assert dparts["markings"].data.polygons, "dual carriageway lane / edge lines"
    feature = addon.services.scene.road_feature(dual)
    assert feature["width_m"] > 17 and feature["lanes"] == 2
    cyc = curve("canal cycle route", [(-60.0, 200.0, 0.0), (60.0, 200.0, 0.0)])
    select(cyc)
    op("bobbin.road_from_curve", preset="cycle_route", furniture=False)
    assert addon.services.scene.road_feature(cyc)["lanes"] == 0
    ok("UK presets: residential with double yellows + a single-yellow range on the right only, dual carriageway "
       "with a grass central reservation and lane lines, cycle route without traffic lanes")

    flipped = 0
    for o in bpy.data.objects:
        if o.type == "MESH" and (o.get("bobbin_junction") or '"corners"' in str(o.get("bobbin_junction_part", ""))):
            polys = [[tuple(o.matrix_world @ o.data.vertices[i].co) for i in p.vertices] for p in o.data.polygons]
            want = R.orient_slab_faces(polys)
            for p, w in zip(o.data.polygons, want):
                if w is not None and (p.normal.z > 0) != w:
                    flipped += 1
    assert flipped == 0, f"{flipped} junction faces point the wrong way"
    ok("junction patches and corner pavements: every top face points up, every underside down")
    ok(f"road network test complete on Blender {bpy.app.version_string}")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
