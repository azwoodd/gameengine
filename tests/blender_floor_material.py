"""V1.4 regression fixture for the user's imported "Floor" material (brief §6). Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wf/config BLENDER_USER_SCRIPTS=/tmp/wf/scripts BLENDER_USER_EXTENSIONS=/tmp/wf/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_floor_material.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--keep DIR]

Object "Object_12", mesh "Object_8.001", material "Floor":
  base colour  image <- Mapping (POINT, location (0, -1.4887923), scale 2.4887924) <- UV Map node "UVMap"
  roughness    Separate Color G <- metallic-roughness image, no UV node (the active map), identity transform
V1.3 refused it ("textures use different UV maps / transforms"); the workaround removed the roughness texture.
Now it publishes unchanged: the roughness texture is compiled into the ORM and the base colour keeps its own
transform (uv_transforms) while the shared UV layer is exported untransformed. Synthetic images (original).
"""
import json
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
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
KEEP = Path(ARGS[ARGS.index("--keep") + 1]) if "--keep" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
SCALE, OFFSET = 2.4887924, -1.4887923
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def png(path, w, h, pixel):
    raw = b"".join(b"\x00" + bytes(c for x in range(w) for c in pixel(x, y)) for y in range(h))

    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                           chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def floor_material(base_png, mr_png):
    mat = bpy.data.materials.new("Floor")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.vector_type = "POINT"
    mapping.inputs["Location"].default_value = (0.0, OFFSET, 0.0)
    mapping.inputs["Scale"].default_value = (SCALE, SCALE, 1.0)
    nt.links.new(uv.outputs["UV"], mapping.inputs["Vector"])
    base = nt.nodes.new("ShaderNodeTexImage")
    base.image = bpy.data.images.load(str(base_png))
    nt.links.new(mapping.outputs["Vector"], base.inputs["Vector"])
    nt.links.new(base.outputs["Color"], bsdf.inputs["Base Color"])
    mr = nt.nodes.new("ShaderNodeTexImage")            # no Vector input: the active UV map, identity
    mr.image = bpy.data.images.load(str(mr_png))
    mr.image.colorspace_settings.name = "Non-Color"
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(mr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    bsdf.inputs["Metallic"].default_value = 0.0
    return mat


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-floor-"))
    try:
        world = tmp / "floor world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        png(tmp / "floor_base.png", 64, 64, lambda x, y: (200, 60, 40) if (x // 8 + y // 8) % 2 else (40, 60, 200))
        png(tmp / "floor_mr.png", 64, 64, lambda x, y: (255, 204, 0))      # roughness 0.8 in G, metallic 0 in B
        bpy.ops.mesh.primitive_plane_add(size=4)
        obj = bpy.context.active_object
        obj.name = "Object_12"
        obj.data.name = "Object_8.001"
        obj.data.materials.append(floor_material(tmp / "floor_base.png", tmp / "floor_mr.png"))
        assert [l.name for l in obj.data.uv_layers] == ["UVMap"]
        scenesvc = addon.services.scene
        names = set(addon.services.materials.library_names(str(ROOT)))
        problems = scenesvc.validate_material(obj.data.materials[0], names) + scenesvc.mesh_material_problems(obj.data, names)
        assert problems == [], problems
        ok("Floor validates: implicit and explicit references resolve to UVMap; different transforms accepted")

        for o in bpy.context.scene.objects:
            o.select_set(o == obj)
        bpy.context.view_layer.objects.active = obj
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(900)
        last = addon.services.publish.last
        assert last["status"] == "published", last
        manifest = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        rec = next(m for m in manifest["materials"] if m["name"] == "Floor")
        assert rec["textures"]["roughness"] and rec["channels"] == {"roughness": 1}, rec
        m = rec["uv_transforms"]["base"]
        assert abs(m[0][0] - SCALE) < 1e-5 and abs(m[1][1] - SCALE) < 1e-5 and abs(m[1][2]) < 1e-5, m
        assert "orm" not in rec["uv_transforms"] and "normal" not in rec["uv_transforms"]
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())
        cm = next(x for x in rev["materials"].values() if x["name"] == "Floor")
        assert cm["textures"]["orm"] and cm["textures"]["base"] and cm["uv_transforms"]["base"] == m, cm
        ok(f"published: roughness texture kept (G channel -> ORM), base colour uv_transforms {m}; the compiled "
           "revision carries both")

        # The exported UVs are the plain UVMap (no transform baked in): the plane's corners stay at 0..1.
        asset = next(a for a in manifest["assets"] if a["id"] == obj.data["bobbin_asset_id"])
        data = (world / "source" / asset["glb"]).read_bytes()
        n = struct.unpack("<I", data[12:16])[0]
        doc = json.loads(data[20:20 + n])
        blob = data[20 + n + 8:]
        acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]]
        view = doc["bufferViews"][acc["bufferView"]]
        vals = struct.unpack_from(f"<{acc['count'] * 2}f", blob, view.get("byteOffset", 0) + acc.get("byteOffset", 0))
        assert min(vals) > -1e-5 and max(vals) < 1 + 1e-5, (min(vals), max(vals))
        ok("exported TEXCOORD_0 is the untransformed UVMap (0..1); each texture applies its own transform")
        if KEEP:
            shutil.rmtree(KEEP, ignore_errors=True)
            shutil.copytree(world, KEEP)
        ok(f"Floor fixture test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
