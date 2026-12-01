"""V1.3 layered terrain materials in Blender (ADR-024, brief §11). Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wt/config BLENDER_USER_SCRIPTS=/tmp/wt/scripts BLENDER_USER_EXTENSIONS=/tmp/wt/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_terrain_layers.py -- \
        --zip dist/WorldBuilder_V1.3.zip [--keep DIR]

Two neighbouring 50 m terrain tiles (a valley: flat floor, soil banks, rock cliff) and an asphalt road strip.
Paint Terrain Layers on both tiles -> one splat per tile with identical weights along the shared edge, a splat UV
map in [0, 1], the Blender preview node tree; publish with the real compiler -> the source record names the four
library layers + splat, the compiled revision holds textures.splat (BC7) and terrain.layers/tile_m, and the
exported GLB's TEXCOORD_0 on the terrain faces is the splat UV. --keep copies the published world to DIR (for an
engine screenshot).
"""
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time
import zlib

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.3.zip"
KEEP = Path(ARGS[ARGS.index("--keep") + 1]) if "--keep" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
WORLD_ID = "5c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f"
T0 = time.time()


def ok(message):
    print(f"[{time.time() - T0:7.1f}s] PASS {message}", flush=True)


def op(_op, **kwargs):
    group, fn = _op.split(".")
    result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    assert result == {"FINISHED"}, f"bpy.ops.{_op}({kwargs}) returned {result}"


def height(x, y):
    """Valley across x: flat floor, 22 degree bank, 56 degree cliff (world metres)."""
    if x < 40:
        return 0.0
    if x < 70:
        return 0.4 * (x - 40)
    return 12.0 + 1.5 * (x - 70)


def tile(name, x0, y0, size=50.0, step=1.0, material=None):
    n = int(round(size / step))
    verts = [(x0 + i * step, y0 + j * step, height(x0 + i * step, y0 + j * step)) for j in range(n + 1) for i in range(n + 1)]
    faces = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
             for j in range(n) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.uv_layers.new(name="UVMap")
    if material is not None:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def read_png(path):
    data = Path(path).read_bytes()
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    return w, h, [raw[r * (3 * w + 1) + 1:(r + 1) * (3 * w + 1)] for r in range(h)]


def glb_doc(path):
    data = Path(path).read_bytes()
    n = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20 + n])
    blob = data[20 + n + 8:]
    return doc, blob


def accessor(doc, blob, index):
    a = doc["accessors"][index]
    v = doc["bufferViews"][a["bufferView"]]
    width = {"VEC2": 2, "VEC3": 3, "SCALAR": 1}[a["type"]]
    off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    vals = struct.unpack_from(f"<{a['count'] * width}f", blob, off)
    return [vals[k * width:(k + 1) * width] for k in range(a["count"])]


def main():
    assert ZIP.is_file(), f"build the extension first ({ZIP} missing)"
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-terrain-"))
    try:
        world = tmp / "terrain world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
            "chunk_m": 250, "cell_m": 125, "buffer_m": 25}, indent=1), encoding="utf-8", newline="\n")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.gis_python = shutil.which("python3") or sys.executable
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        addon.services.world.clear_cache()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        scenesvc = addon.services.scene
        grass = scenesvc.ensure_library_material("grass", str(ROOT))
        asphalt = scenesvc.ensure_library_material("asphalt", str(ROOT))
        a = tile("Terrain A", 0.0, 0.0, material=grass)
        b = tile("Terrain B", 50.0, 0.0, material=grass)
        # Road strip across both tiles, 10 cm above the floor (y 30..34): roadside gravel on both sides.
        rmesh = bpy.data.meshes.new("Road")
        rmesh.from_pydata([(0, 30, 0.1), (35, 30, 0.1), (35, 34, 0.1), (0, 34, 0.1)], [], [(0, 1, 2, 3)])
        rmesh.uv_layers.new(name="UVMap")
        rmesh.materials.append(asphalt)
        road = bpy.data.objects.new("Road", rmesh)
        bpy.context.scene.collection.objects.link(road)

        bpy.context.view_layer.update()
        for o in bpy.context.scene.objects:
            o.select_set(o.name in ("Terrain A", "Terrain B"))
        bpy.context.view_layer.objects.active = a
        op("bobbin.paint_terrain_layers", texel_m=1.0)
        settings = {o.name: json.loads(o.data.materials[-1]["bobbin_terrain"]) for o in (a, b)}
        sa, sb = settings["Terrain A"], settings["Terrain B"]
        assert sa["layers"] == ["grass", "soil", "gravel", "rock"] and sa["size"] == [52, 52], sa
        wa, ha, ra = read_png(world / "source" / sa["splat"])
        wb, hb, rb = read_png(world / "source" / sb["splat"])
        east = [r[3 * (wa - 1):3 * wa] for r in ra]
        west = [r[0:3] for r in rb]
        assert east == west, "shared edge weights differ"
        rock = sum(1 for r in rb for k in range(0, len(r), 3) if r[k + 2] == 255)
        soil = sum(1 for r in rb for k in range(0, len(r), 3) if r[k] > 60)
        gravel = sum(1 for r in ra for k in range(0, len(r), 3) if r[k + 1] == 255)
        assert rock > 500 and soil > 300 and gravel > 100, (rock, soil, gravel)
        ok(f"Paint Terrain Layers: 2 tiles, 52x52 splats, shared edge identical; tile B rock {rock} / soil {soil} "
           f"texels, tile A roadside gravel {gravel} texels")

        for o in (a, b):
            layer = o.data.uv_layers.get("bobbin_splat")
            assert layer is not None and o.data.uv_layers["UVMap"].active_render
            us = [d.uv[0] for d in layer.data]
            vs = [d.uv[1] for d in layer.data]
            assert abs(min(us)) < 1e-6 and abs(max(us) - 1) < 1e-6 and abs(min(vs)) < 1e-6 and abs(max(vs) - 1) < 1e-6
            mat = o.data.materials[-1]
            assert all(p.material_index == len(o.data.materials) - 1 for p in o.data.polygons)
            images = sorted(Path(n.image.filepath).name for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
            assert len(images) == 5, images      # splat + 4 layer base colours
            assert scenesvc.validate_material(mat, set(addon.services.materials.library_names(str(ROOT)))) == []
        ok("splat UV map spans [0, 1] per tile (UVMap stays the render map); all grass faces use the terrain "
           "material; preview = splat + 4 layer textures")

        # Manual override: tile A's splat painted by hand (here: a blue (rock) patch written to the file) is kept by
        # the next run; tile B is regenerated; "Overwrite hand-painted splats" regenerates A.
        pa = world / "source" / sa["splat"]
        generated = pa.read_bytes()
        painted = [bytearray(r) for r in ra]
        for r in painted[:10]:
            r[0:30] = bytes((0, 0, 255)) * 10
        addon_tl = sys.modules[MODULE + ".services.terrain_layers"]
        pa.write_bytes(addon_tl.png_rgb(wa, ha, [bytes(r) for r in painted]))
        hand = pa.read_bytes()
        for o in bpy.context.scene.objects:
            o.select_set(o.name in ("Terrain A", "Terrain B"))
        op("bobbin.paint_terrain_layers", texel_m=1.0)
        assert pa.read_bytes() == hand, "a hand-painted splat was overwritten"
        op("bobbin.paint_terrain_layers", texel_m=1.0, overwrite_edits=True)
        assert pa.read_bytes() == generated
        ok("manual override: hand-painted splat kept by a re-run, regenerated only with 'Overwrite hand-painted "
           "splats'")

        for o in bpy.context.scene.objects:
            o.select_set(o.name in ("Terrain A", "Terrain B", "Road"))
        op("bobbin.identify")
        op("bobbin.validate_materials")
        tasks = addon.services.tasks
        op("bobbin.publish", scope="ALL", mode="FULL")
        task = tasks.current()
        tasks.run_until_idle(1800)
        last = addon.services.publish.last
        code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
        assert code == 0, f"publish failed: {last['message']} | {list(task.log)[-6:]}"
        active = (world / "store" / "active").read_text(encoding="utf-8").strip()
        ok(f"publish -> revision {active[:12]}")

        manifest = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        by_id = {m["id"]: m for m in manifest["materials"]}
        terr = [m for m in manifest["materials"] if m.get("terrain")]
        assert len(terr) == 2, [m["name"] for m in manifest["materials"]]
        layer_names = [by_id[i]["name"] for i in terr[0]["terrain"]["layers"]]
        assert layer_names == ["grass", "soil", "gravel", "rock"], layer_names
        assert terr[0]["terrain"]["splat"] and (world / "source" / terr[0]["terrain"]["splat"]).is_file()
        ok(f"source records: terrain layers {layer_names}, tile_m {terr[0]['terrain']['tile_m']}, splat staged")

        rev = json.loads((world / "store" / "revisions" / active).read_bytes())
        mats = rev["materials"]
        compiled = [m for m in mats.values() if m.get("terrain")]
        assert len(compiled) == 2 and all(m["textures"].get("splat") for m in compiled), compiled
        for m in compiled:
            for lid in m["terrain"]["layers"]:
                assert lid in mats and not mats[lid].get("terrain")
        ok("compiled revision: 2 terrain materials with textures.splat and terrain.layers resolving to library "
           "materials")

        asset = next(x for x in manifest["assets"] if x["id"] == b.data["bobbin_asset_id"])
        doc, blob = glb_doc(world / "source" / asset["glb"])
        prims = doc["meshes"][0]["primitives"]
        uv = accessor(doc, blob, prims[0]["attributes"]["TEXCOORD_0"])
        us = [p[0] for p in uv]
        vs = [p[1] for p in uv]
        assert min(us) > -1e-5 and max(us) < 1 + 1e-5 and min(vs) > -1e-5 and max(vs) < 1 + 1e-5, (min(us), max(us), min(vs), max(vs))
        ok(f"exported GLB: TEXCOORD_0 of the terrain is the splat UV ({len(uv)} vertices in [0, 1])")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
            ok(f"world kept at {KEEP}")
        ok(f"layered terrain test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
