"""V1.3 geographic blockout (brief §9) in Blender: LiDAR heights, sloping sites, retaining walls, bridges, tunnels,
railways. Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/ws/config BLENDER_USER_SCRIPTS=/tmp/ws/scripts BLENDER_USER_EXTENSIONS=/tmp/ws/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_osm_sites.py -- \
        --zip dist/WorldBuilder_V1.3.zip --gis-python /path/to/python-with-rasterio-shapely

A synthetic .osm (written here) in the Castlefield frame: the Merchant's Warehouse footprint without height tags
(real position; its height must come from the cached EA LiDAR: 14.88 m in the validated chunk), a 12 m tagged
building on a synthetic 12 % slope, a bridge, an ordinary road and a tunnel across a 5 m deep valley, and a
two-track railway. Import with Level platform + retaining walls; Conform Terrain cuts the platforms; publish.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from xml.sax.saxutils import quoteattr

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
GIS = ARGS[ARGS.index("--gis-python") + 1] if "--gis-python" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()
WAREHOUSE = [(-2.2558825, 53.4740476), (-2.2560311, 53.4744015), (-2.2563314, 53.4743568), (-2.2561827, 53.4740029)]


def ok(message):
    print(f"[{time.time() - T0:7.1f}s] PASS {message}", flush=True)


def op(_op, **kwargs):
    group, fn = _op.split(".")
    result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    assert result == {"FINISHED"}, f"bpy.ops.{_op}({kwargs}) returned {result}"


def ground(x, y):
    """Synthetic terrain (frame metres above H0): 12 % slope to the north, a 5 m deep valley at x 150..170."""
    z = 3.0 + 0.12 * y
    if 145 <= x <= 175:
        z -= 5.0 * max(0.0, 1.0 - abs(x - 160) / 15.0)
    return z


def terrain(x0=40, y0=-30, x1=220, y1=130, step=1.0):
    nx, ny = int((x1 - x0) / step), int((y1 - y0) / step)
    verts = [(x0 + i * step, y0 + j * step, ground(x0 + i * step, y0 + j * step)) for j in range(ny + 1) for i in range(nx + 1)]
    faces = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i)
             for j in range(ny) for i in range(nx)]
    mesh = bpy.data.meshes.new("Terrain")
    mesh.from_pydata(verts, [], faces)
    mesh.uv_layers.new(name="UVMap")
    mesh.materials.append(sys.modules[MODULE].services.scene.ensure_library_material("grass", str(ROOT)))
    obj = bpy.data.objects.new("Terrain", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    assert GIS, "--gis-python is required (rasterio, shapely, numpy)"
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    O = addon.services.osm
    tmp = Path(tempfile.mkdtemp(prefix="wb-sites-"))
    try:
        world = tmp / "sites"
        world.mkdir()
        cf = ROOT / "worlds" / "castlefield"
        shutil.copy(cf / "world.json", world / "world.json")   # same frame and H0 as the validated chunk
        shutil.copy(cf / "geo.json", world / "geo.json")       # same calibrated vector offset
        info = json.loads((world / "world.json").read_text(encoding="utf-8"))
        shift = json.loads((world / "geo.json").read_text(encoding="utf-8"))["vector_alignment_offset_m"]
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.gis_python = GIS
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        addon.services.world.clear_cache()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)

        def latlon(x, y):
            """Inverse of the importer's projection (Newton on wgs84_to_bng) for frame point (x, y)."""
            e, n = x + info["origin_e"] - shift[0], y + info["origin_n"] - shift[1]
            lat, lon = 53.474, -2.256
            for _ in range(6):
                e0, n0 = O.wgs84_to_bng(lat, lon)
                e1, _ = O.wgs84_to_bng(lat, lon + 1e-5)
                _, n1 = O.wgs84_to_bng(lat + 1e-5, lon)
                lon += (e - e0) / ((e1 - e0) / 1e-5)
                lat += (n - n0) / ((n1 - n0) / 1e-5)
            return lat, lon

        nodes, ways, nid = [], [], [0]

        def node(lat, lon):
            nid[0] += 1
            nodes.append(f"<node id='{nid[0]}' lat='{lat:.9f}' lon='{lon:.9f}'/>")
            return nid[0]

        def way(wid, refs, tags):
            nd = "".join(f"<nd ref='{r}'/>" for r in refs)
            tg = "".join(f"<tag k={quoteattr(k)} v={quoteattr(v)}/>" for k, v in tags.items())
            ways.append(f"<way id='{wid}'>{nd}{tg}</way>")

        w_ids = [node(lat, lon) for lon, lat in WAREHOUSE]
        way(1, w_ids + [w_ids[0]], {"building": "yes", "name": "Merchant's Warehouse"})
        b_ids = [node(*latlon(x, y)) for x, y in ((60, 40), (70, 40), (70, 48), (60, 48))]
        way(2, b_ids + [b_ids[0]], {"building": "yes", "height": "12", "building:levels": "3"})
        for wid, y, tags in ((3, 90, {"highway": "primary", "bridge": "yes", "layer": "1"}),
                             (4, 100, {"highway": "residential"}),
                             (5, 110, {"highway": "residential", "tunnel": "yes", "layer": "-1"}),
                             (6, 0, {"railway": "rail", "tracks": "2"})):
            refs = [node(*latlon(x, y)) for x in (120, 140, 160, 180, 200)]
            way(wid, refs, tags)
        osm = tmp / "sites.osm"
        osm.write_text("<?xml version='1.0'?><osm version='0.6'>" + "".join(nodes) + "".join(ways) + "</osm>", encoding="utf-8", newline="\n")

        t = terrain()
        for o in bpy.context.scene.objects:
            o.select_set(o == t)
        bpy.context.view_layer.objects.active = t
        op("bobbin.import_osm", filepath=str(osm), detail="DETAILED", site="PLATFORM", heights="LIDAR",
           ground_floor=4.0)
        objs = {o.get("osm_id"): o for o in bpy.data.objects if o.get("osm_id") and o.type == "MESH" and "retaining" not in o.name}
        wh, b2 = objs["way/1"], objs["way/2"]
        assert wh["height_source"] == "LiDAR DSM - DTM" and abs(wh["osm_height_m"] - 14.88) < 0.6, \
            (wh.get("height_source"), wh.get("osm_height_m"))
        assert b2["height_source"] == "height tag" and b2["osm_height_m"] == 12.0, (b2.get("height_source"), b2.get("osm_height_m"))
        ok(f"heights: warehouse (no tags) {wh['osm_height_m']} m from EA LiDAR (validated chunk: 14.88 m); "
           f"tagged building keeps 12 m (LiDAR there: {b2.get('dsm_height_m')}, note: {b2.get('height_note')})")

        plat = json.loads(b2["bobbin_platform"])
        floor = b2.location.z
        assert abs(floor - (ground(60, 40) + 0.15)) < 0.05, (floor, ground(60, 40))      # lowest corner + step
        walls = [o for o in bpy.data.objects if o.name.startswith("retaining wall") and o.get("osm_id") == "way/2"]
        assert walls and walls[0]["retaining_wall_height_m"] > 1.0, [(o.name, o.get("retaining_wall_height_m")) for o in walls]
        zs = sorted({round(v.co.z, 2) for v in b2.data.vertices})
        assert abs(zs[0] - (-0.15 - 0.2)) < 0.02, zs[:3]          # plinth to just below the platform
        assert any(abs(z - 4.0) < 0.01 for z in zs), "ground floor 4 m"
        ok(f"site: floor {floor:.2f} m (lowest corner + 0.15), platform {len(plat['ring'])} corners, retaining wall "
           f"{walls[0]['retaining_wall_height_m']} m high, plinth, 4 m ground floor")

        curves = {o.get("osm_id"): o for o in bpy.data.objects if o.type == "CURVE"}

        def mid_z(o):
            pts = o.data.splines[0].points
            return pts[2].co.z, pts[2].co.x, pts[2].co.y
        bz, bx, by = mid_z(curves["way/3"])
        rz, rx, ry = mid_z(curves["way/4"])
        assert abs(rz - ground(rx, ry)) < 0.05 and bz > ground(bx, by) + 4.0, (bz, ground(bx, by), rz)
        cols = {c.name: c for c in bpy.data.collections}
        tunnel_col = next(c for n, c in cols.items() if n.startswith("OSM tunnels"))
        rail_col = next(c for n, c in cols.items() if n.startswith("OSM railways"))
        assert curves["way/5"].name in tunnel_col.objects and curves["way/6.1"]["osm_tracks"] == 2
        assert curves["way/3"]["osm_structure"] == "bridge" and curves["way/3"]["osm_layer"] == 1
        ok(f"structures: bridge deck {bz:.2f} m over valley ground {ground(bx, by):.2f} m; ordinary road draped; "
           f"tunnel and 2-track railway as reference curves ({len(rail_col.objects)} railway object(s))")

        for o in bpy.context.scene.objects:
            o.select_set(o == t)
        bpy.context.view_layer.objects.active = t
        op("bobbin.conform_terrain")
        mw = t.matrix_world
        cx, cy = 65.0, 44.0
        inside = min(t.data.vertices, key=lambda v: (v.co.x - cx) ** 2 + (v.co.y - cy) ** 2)
        far = min(t.data.vertices, key=lambda v: (v.co.x - 100) ** 2 + (v.co.y - 0) ** 2)
        assert abs((mw @ inside.co).z - (floor + plat["dz"])) < 1e-3, ((mw @ inside.co).z, floor + plat["dz"])
        assert abs(far.co.z - ground(far.co.x, far.co.y)) < 1e-4
        b2.location.x += 5.0                     # move the building: its platform follows
        bpy.context.view_layer.update()
        op("bobbin.conform_terrain")
        old_spot = min(t.data.vertices, key=lambda v: (v.co.x - 58.0) ** 2 + (v.co.y - 44.0) ** 2)
        assert abs(old_spot.co.z - ground(old_spot.co.x, old_spot.co.y)) < 1e-4, "old platform ground restored"
        ok("Conform Terrain cuts the platform level under the building, leaves other ground untouched, and the "
           "platform follows the building when it is moved (old site restored)")

        for o in bpy.context.scene.objects:
            o.select_set(o.type == "MESH")
        op("bobbin.identify")
        tasks = addon.services.tasks
        op("bobbin.publish", scope="ALL", mode="FULL")
        task = tasks.current()
        tasks.run_until_idle(1800)
        last = addon.services.publish.last
        code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
        assert code == 0, f"publish failed: {last['message']} | {list(task.log)[-6:]}"
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text(encoding="utf-8").strip()).read_bytes())
        ids = {o["bobbin_placement_id"] for o in walls}
        assert ids <= {p["id"] for p in rev["placements"]}
        ok(f"publish: buildings, plinths and retaining walls compiled ({len(rev['placements'])} placements)")
        ok(f"geographic blockout test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
