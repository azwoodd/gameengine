"""V1.4 brief §20: steel railway bridges and concrete road bridges, in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wbr/config BLENDER_USER_SCRIPTS=/tmp/wbr/scripts BLENDER_USER_EXTENSIONS=/tmp/wbr/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_bridges.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

On 2 % sloping ground with a main road crossing east-west: a steel plate-girder railway bridge, a steel lattice
truss and a concrete road bridge are built from alignments. Each keeps its supports out of the road, checks the
clearance under the deck, keeps materials at world scale (metal 1 m, concrete 2 m, brick 0.9 m per repeat), has
outward-facing deck surfaces and supports founded below the ground; explicit support stations rebuild with the
same IDs; a masonry viaduct switched to a steel bridge retires the viaduct's parts; an unmet clearance is reported;
everything publishes.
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


def parts(align):
    sid = align["bobbin_structure_id"]
    return {o["bobbin_railway_part"].split("|", 1)[1]: o for o in bpy.data.objects
            if str(o.get("bobbin_railway_part", "")).startswith(sid + "|")}


def uv_density(obj, slot_prefix):
    """UV area / world area for faces of one material (1 / repeat^2 when the material keeps its world scale)."""
    me = obj.data
    uvl = me.uv_layers.active.data
    out = []
    for poly in me.polygons:
        if not me.materials[poly.material_index].name.startswith(slot_prefix) or poly.area < 0.05:
            continue
        uvs = [uvl[li].uv for li in poly.loop_indices]
        a = abs(sum(uvs[i][0] * uvs[(i + 1) % len(uvs)][1] - uvs[(i + 1) % len(uvs)][0] * uvs[i][1]
                    for i in range(len(uvs)))) / 2
        out.append(a / poly.area)
    return out


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-bridge-"))
    try:
        world = tmp / "bridge world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "1e2f3a4b-5c6d-4e7f-8a9b-0c1d2e3f4a5b", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        mesh = bpy.data.meshes.new("terrain")
        n = 40
        mesh.from_pydata([(-60 + 320 * i / n, -20 + 160 * j / n, 0.02 * (-20 + 160 * j / n)) for j in range(n + 1)
                          for i in range(n + 1)], [],
                         [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                          for j in range(n) for i in range(n)])
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x / 4, co.y / 4)
        mesh.materials.append(addon.services.scene.ensure_library_material("grass", str(ROOT)))
        terrain = bpy.data.objects.new("terrain", mesh)
        bpy.context.scene.collection.objects.link(terrain)
        road = poly("Water Street", [(-50.0, 40.0, 0.8), (250.0, 40.0, 0.8)])
        select([road], road)
        assert bpy.ops.bobbin.road_from_curve(preset="main", furniture=False) == {"FINISHED"}

        S = sys.modules[MODULE + ".operators.structures"]
        B = sys.modules.get(MODULE + ".services.bridges")
        cases = (("steel_plate", 0.0, 9.0, "metal", 1.0), ("steel_lattice", 80.0, 8.0, "metal", 1.0),
                 ("concrete", 160.0, 8.0, "concrete", 2.0))
        aligns = {}
        for fam, x, deck, slot, rep in cases:
            a = poly(f"{fam} alignment", [(x, float(y), deck + 0.02 * y) for y in range(0, 101, 10)])
            aligns[fam] = a
            select([a, road], a)
            r = bpy.ops.bobbin.bridge(family=fam, clearance=5.0)
            assert r == {"FINISHED"}, r
            rep_ = S.build_bridge(bpy.context, a, fam, {}, None, (), 5.0)
            half = rep_["crossings"][0]["half_width"]
            pw = B.params_for(fam)["pier_width"] / 2 if B else 1.0
            assert all(not (40 - half - pw < s < 40 + half + pw) for s in rep_["piers"]), (fam, rep_["piers"], half)
            assert not [p for p in rep_["problems"] if "clearance" in p or "no opening" in p], rep_["problems"]
            ps = parts(a)
            spans = [o for k, o in ps.items() if k.startswith("bridge/span/")]
            piers = [o for k, o in ps.items() if k.startswith("bridge/pier/")]
            assert len(spans) == rep_["spans"] and len(piers) == len(rep_["piers"]), (fam, sorted(ps))
            assert "bridge/abutment/start" in ps and "bridge/abutment/end" in ps
            dens = [d for o in spans for d in uv_density(o, slot)]
            bad = [d for d in dens if abs(d * rep * rep - 1) > 0.03]
            assert dens and len(bad) <= len(dens) * 0.02 + 1, (fam, len(bad), len(dens), bad[:5])
            # deck surface faces near deck level point up; supports founded below the ground
            mw = spans[0].matrix_world
            ups = [p for p in spans[0].data.polygons if abs((mw @ p.center).z - (deck + 0.02 * (mw @ p.center).y)) < 0.02
                   and abs(p.normal.z) > 0.9 and p.area > 1.0 and abs((mw @ p.center).x - x) < 2.0]   # deck top only
            assert ups and all(p.normal.z > 0 for p in ups), (fam, [round(p.normal.z, 2) for p in ups][:6])
            for o in piers:
                lo = min((o.matrix_world @ v.co).z for v in o.data.vertices)
                cy = sum((o.matrix_world @ v.co).y for v in o.data.vertices) / len(o.data.vertices)
                assert lo < 0.02 * cy - 0.3, (fam, o.name, lo, 0.02 * cy)
            ok(f"{fam}: {rep_['spans']} span(s) on {len(rep_['piers'])} support(s) clear of the road at 40 m; "
               f"clearance OK; {slot} at {rep:g} m per repeat on {len(dens)} faces; deck faces up; supports "
               f"founded below the 2 % slope")

        # explicit support stations rebuild the same objects and IDs
        a = aligns["steel_plate"]
        before = {k: o["bobbin_placement_id"] for k, o in parts(a).items()}
        piers0 = S.build_bridge(bpy.context, a, "steel_plate", {}, None, (), 5.0)["piers"]
        select([a, road], a)
        assert bpy.ops.bobbin.bridge(family="steel_plate", piers=", ".join(f"{s + 1.0:g}" for s in piers0)) == {"FINISHED"}
        after = {k: o["bobbin_placement_id"] for k, o in parts(a).items()}
        assert after == before, (sorted(before), sorted(after))
        ok("explicit support stations (each moved 1 m) rebuild the same objects and IDs")

        # an unmet clearance is reported (warning, not refused)
        rep_ = S.build_bridge(bpy.context, aligns["concrete"], "concrete", {}, None, (), 12.0)
        assert any("clearance" in p for p in rep_["problems"]), rep_["problems"]
        S.build_bridge(bpy.context, aligns["concrete"], "concrete", {}, None, (), 5.0)
        ok(f"12 m required clearance over the road is reported: {rep_['problems'][0]}")

        # a masonry viaduct switched to a steel bridge: the viaduct's parts are retired
        v = poly("switch alignment", [(230.0, float(y), 10.0 + 0.02 * y) for y in range(0, 101, 10)])
        select([v, road], v)
        assert bpy.ops.bobbin.viaduct(span=9.144) == {"FINISHED"}
        assert any(k.startswith("span/") for k in parts(v))
        select([v, road], v)
        assert bpy.ops.bobbin.bridge(family="steel_lattice") == {"FINISHED"}
        keys = set(parts(v))
        assert keys and all(k.startswith("bridge/") for k in keys), sorted(keys)
        assert "bobbin_viaduct" not in v and json.loads(v["bobbin_bridge"])["family"] == "steel_lattice"
        ok(f"viaduct switched to a lattice bridge: {len(keys)} bridge parts, no viaduct parts left")

        for o in bpy.context.scene.objects:
            if o is not None:
                o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
        bpy.context.view_layer.objects.active = terrain
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(1800)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last.get("message")
        ok("published: three bridge families, the switched bridge, road and terrain")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"bridge test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
