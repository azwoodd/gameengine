"""V1.4 Phase T acceptance: an existing DDS texture folder with legacy game-style names is browsed, roles are
assigned, materials are created and published - without renaming or converting the source files. Run in a fresh,
isolated profile:

    BLENDER_USER_CONFIG=/tmp/wd/config BLENDER_USER_SCRIPTS=/tmp/wd/scripts BLENDER_USER_EXTENSIONS=/tmp/wd/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_dds_import.py -- \
        --zip dist/WorldBuilder_V1.4.zip

Synthetic, original textures only (tests/ddsgen.py); the names imitate a legacy library layout:
  im_road_001.dds (BC1 base) / _n (ATI2 two-channel normal) / _s (DXT5, gloss in alpha - assigned by the user)
  im_kerb_02.dds (DXT5) / _n (DXT5, DirectX convention - set by the user)
  sign_arrow.dds (RGBA8 with alpha: a single-texture cut-out material)
  sky.dds (BC6H HDR: listed, refused with the reason)
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import ddsgen  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def enc(v):
    return int(round((v * 0.5 + 0.5) * 255))


def make_library(d):
    d.mkdir(parents=True)
    ddsgen.write(d / "im_road_001.dds", 64, 64,
                 lambda x, y: (70, 70, 75, 255) if (x // 16 + y // 16) % 2 else (110, 110, 115, 255), "DXT1")
    ddsgen.write(d / "im_road_001_n.dds", 64, 64, lambda x, y: (enc(0.2), enc(0.1), 0, 255), "ATI2")
    ddsgen.write(d / "im_road_001_s.dds", 64, 64, lambda x, y: (128, 128, 128, 64), "DXT5")     # gloss 0.25 in A
    ddsgen.write(d / "im_kerb_02.dds", 32, 32, lambda x, y: (150, 150, 140, 255), "DXT5")
    ddsgen.write(d / "im_kerb_02_n.dds", 32, 32, lambda x, y: (enc(0.0), enc(-0.3), enc(0.95), 255), "DXT5")
    # DXT5nm (BC3, X in alpha, Y in green, colour channels unused): the layout is read from the data
    ddsgen.write(d / "im_wall_03.dds", 32, 32, lambda x, y: (120, 80, 60, 255), "DXT1")
    ddsgen.write(d / "im_wall_03_n.dds", 32, 32, lambda x, y: (255, enc(-0.2), 0, enc(0.3)), "DXT5")
    ddsgen.write(d / "sign_arrow.dds", 32, 32, lambda x, y: (250, 250, 250, 255 if x < 16 else 0), "RGBA8")
    ddsgen.write(d / "sky.dds", 16, 16, lambda x, y: (0, 0, 0, 0), "BC6H")
    # orientation probe: top half red, bottom half blue, as DDS and as PNG
    ddsgen.write(d / "probe_ori.dds", 16, 16, lambda x, y: (255, 0, 0, 255) if y < 8 else (0, 0, 255, 255), "RGBA8")


def snapshot(d):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir())}


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    tmp = Path(tempfile.mkdtemp(prefix="wb-dds-"))
    try:
        lib = tmp / "legacy textures"
        make_library(lib)
        before = snapshot(lib)
        world = tmp / "dds world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": "3c4d5e6f-7a8b-4c9d-8e0f-1a2b3c4d5e6f", "crs": "EPSG:27700", "origin_e": 383000,
            "origin_n": 397500, "h0": 22.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)

        # Blender reads DDS with the same orientation as PNG (preview = engine: texc reads DDS rows like PNG rows)
        img = bpy.data.images.load(str(lib / "probe_ori.dds"))
        px = list(img.pixels[:])
        bottom, top = px[0:4], px[(15 * 16) * 4:(15 * 16) * 4 + 4]
        assert bottom[2] > 0.9 and bottom[0] < 0.1 and top[0] > 0.9 and top[2] < 0.1, (bottom, top)
        bpy.data.images.remove(img)
        ok("Blender shows DDS the right way up (top rows at the top, like PNG)")

        state = bpy.context.window_manager.bobbin_tex_import
        state.profile = "legacy"
        assert bpy.ops.bobbin.texture_import_scan(directory=str(lib)) == {"FINISHED"}
        rows = {Path(r.path).name: r for r in state.rows}
        assert len(rows) == 10, sorted(rows)
        assert rows["im_road_001.dds"].role == "base" and rows["im_road_001.dds"].fmt == "DDS BC1"
        assert rows["im_road_001_n.dds"].role == "normal" and rows["im_road_001_n.dds"].channels == 2
        assert rows["im_road_001_s.dds"].role == "unassigned" and "ambiguous" in rows["im_road_001_s.dds"].note
        assert "BC6H" in rows["sky.dds"].problem
        assert (rows["im_road_001_n.dds"].layout, rows["im_kerb_02_n.dds"].layout, rows["im_wall_03_n.dds"].layout) \
            == ("rg", "rgb", "ag"), [(n, r.layout) for n, r in rows.items() if r.role == "normal"]
        ok("legacy folder listed: roles suggested from suffixes, '_s' left unassigned, BC6H named; normal channels "
           "read from the files (BC5 -> RG, DXT5 RGB normal -> RGB, DXT5nm -> AG)")

        # thumbnails are created for drawn rows (lazy): exercise the same call the list uses
        icon = addon.operators.material_browser._preview_icon("tex:" + rows["im_road_001.dds"].path,
                                                               rows["im_road_001.dds"].path)
        assert isinstance(icon, int)

        # the user looks at _s: gloss in alpha -> roughness = 1 - A; the kerb normal is DirectX; skip probes
        s = rows["im_road_001_s.dds"]
        s.role, s.channel = "gloss", "A"
        rows["im_kerb_02_n.dds"].convention = "DIRECTX"
        rows["probe_ori.dds"].include = False
        assert bpy.ops.bobbin.texture_import_create() == {"FINISHED"}
        mats = {m.name: m for m in bpy.data.materials if m.get("bobbin_pbr_source")}
        assert sorted(mats) == ["im_kerb_02", "im_road_001", "im_wall_03", "sign_arrow"], sorted(mats)
        groups = {n.node_tree.name for n in mats["im_wall_03"].node_tree.nodes if n.type == "GROUP"}
        assert any(g.startswith("Bobbin Two-Channel Normal (AG") for g in groups), groups
        groups = {n.node_tree.name for n in mats["im_road_001"].node_tree.nodes if n.type == "GROUP"}
        assert any(g.startswith("Bobbin Two-Channel Normal (RG") for g in groups), groups
        scenesvc = addon.services.scene
        names = set(addon.services.materials.library_names(str(ROOT)))
        for m in mats.values():
            assert scenesvc.validate_material(m, names) == [], (m.name, scenesvc.validate_material(m, names))
        assert mats["sign_arrow"].bobbin.alpha == "mask"
        ok("materials created (sky refused, probe excluded); each validates; alpha base -> cut-out")

        # remembered: a rescan restores the gloss assignment
        s.role = "unassigned"
        assert bpy.ops.bobbin.texture_import_scan(rescan=True) == {"FINISHED"}
        rows = {Path(r.path).name: r for r in state.rows}
        assert rows["im_road_001_s.dds"].role == "gloss" and rows["im_road_001_s.dds"].channel == "A"
        assert rows["im_kerb_02_n.dds"].convention == "DIRECTX"
        ok("choices remembered per folder (user config) and restored on rescan")

        objs = []
        for i, name in enumerate(("im_road_001", "im_kerb_02", "sign_arrow", "im_wall_03")):
            bpy.ops.mesh.primitive_plane_add(size=2, location=(i * 3.0, 0, 0))
            o = bpy.context.active_object
            o.name = f"dds_{name}"
            o.data.materials.append(mats[name])
            objs.append(o)
        # atlas: a 2x2 grid on the road material (64 px texture); the road plane goes into the top-right cell
        for o in bpy.context.scene.objects:
            o.select_set(o == objs[0])
        bpy.context.view_layer.objects.active = objs[0]
        assert bpy.ops.bobbin.atlas_add_grid.poll()
        atlas = bpy.context.window_manager.bobbin_atlas
        atlas.cols, atlas.rows, atlas.padding = 2, 2, 2
        assert bpy.ops.bobbin.atlas_add_grid() == {"FINISHED"}
        atlas.region = "cell_0_1"
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        assert bpy.ops.bobbin.atlas_assign() == {"FINISHED"}
        bpy.ops.object.mode_set(mode="OBJECT")
        uvs = [tuple(d.uv) for d in objs[0].data.uv_layers.active.data]
        lo, hi = 0.5 + 2 / 64, 1.0 - 2 / 64
        assert all(abs(min(c) - lo) < 1e-5 or min(c) >= lo for c in zip(*uvs)), uvs
        assert abs(min(u for u, _ in uvs) - lo) < 1e-5 and abs(max(v for _, v in uvs) - hi) < 1e-5, uvs
        ok("atlas: grid regions stored on the material; faces mapped into cell_0_1 with 2 px padding")

        for o in bpy.context.scene.objects:
            o.select_set(o in objs)
        bpy.context.view_layer.objects.active = objs[0]
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        addon.services.tasks.run_until_idle(900)
        last = addon.services.publish.last
        assert last["status"] == "published", last
        manifest = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        rec = {m["name"]: m for m in manifest["materials"]}
        road = rec["im_road_001"]
        assert road["textures"]["base"].endswith(".dds") and road["textures"]["normal"].endswith(".dds"), road
        assert road["textures"]["roughness"].endswith(".dds") and road["channels"] == {"roughness": 3}, road
        assert road["channel_ops"] == {"roughness": {"invert": True}}, road
        assert rec["im_kerb_02"]["normal_options"] == {"flip_green": True}, rec["im_kerb_02"]
        assert rec["im_wall_03"]["normal_options"] == {"layout": "ag"}, rec["im_wall_03"]
        assert road["normal_options"] == {"layout": "rg"}, road
        assert rec["sign_arrow"]["alpha"] == "mask"
        for r in (road, rec["im_kerb_02"]):
            for rel in r["textures"].values():
                if rel:
                    assert (world / "source" / rel).read_bytes()[:4] == b"DDS ", rel   # staged as DDS, not PNG
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())
        compiled = {m["name"]: m for m in rev["materials"].values()}
        assert compiled["im_road_001"]["textures"]["orm"] and compiled["im_road_001"]["textures"]["normal"]
        assert compiled["im_wall_03"]["textures"]["normal"]
        ok("published: DDS staged unchanged, gloss(A) -> inverted roughness, DirectX kerb normal flipped, "
           "two-channel normals as layout rg (BC5) / ag (DXT5nm, compiled with Z rebuilt), "
           "cut-out sign; revision compiled")

        # the published mesh carries the atlas UVs (the runtime just renders them)
        asset = next(a for a in manifest["assets"] if a["id"] == objs[0].data["bobbin_asset_id"])
        data = (world / "source" / asset["glb"]).read_bytes()
        n = struct.unpack("<I", data[12:16])[0]
        doc = json.loads(data[20:20 + n])
        blob = data[20 + n + 8:]
        acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]]
        view = doc["bufferViews"][acc["bufferView"]]
        vals = struct.unpack_from(f"<{acc['count'] * 2}f", blob, view.get("byteOffset", 0) + acc.get("byteOffset", 0))
        us, vs = vals[0::2], vals[1::2]           # glTF v = 1 - Blender v
        assert abs(min(us) - lo) < 1e-5 and abs(max(us) - hi) < 1e-5, (min(us), max(us))
        assert abs(min(vs) - (1 - hi)) < 1e-5 and abs(max(vs) - (1 - lo)) < 1e-5, (min(vs), max(vs))
        ok("published TEXCOORD_0 lies in the atlas cell (the top-right cell in both UV conventions)")

        # the compiled ORM object: an enveloped BC7 DDS
        sys.path.insert(0, str(ROOT / "tools" / "assetc"))
        import v3  # noqa: E402
        key = compiled["im_road_001"]["textures"]["orm"]
        payload = bytes(v3.unwrap((world / "store" / "objects" / key).read_bytes(), v3.OBJECT_LIMIT))
        assert payload[:4] == b"DDS " and struct.unpack_from("<I", payload, 128)[0] == 98, payload[:4]
        # the record's semantics give the expected value: gloss 0.25 in A -> roughness 0.75 (~191)
        texc = next((p for p in (ROOT / "build/tools/bobbin_texc", ROOT / "build/tools/bobbin_texc.exe")
                     if p.is_file()), None)
        if texc is not None:
            import subprocess
            out = tmp / "check.dds"
            r = subprocess.run([str(texc), "--role", "orm", "--out", str(out), "--quality", "quick", "--decode-check",
                                "--roughness", str(world / "source" / road["textures"]["roughness"]),
                                "--roughness-channel", "3", "--roughness-invert", "--ao-const", "1",
                                "--metallic-const", "0"], capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stderr
            mean = json.loads(r.stdout.strip().splitlines()[-1])["decode_check"]["levels"][0]["mean"]
            assert abs(mean[1] - 191) < 3, mean
            ok(f"compiled ORM is BC7; gloss(A)=0.25 compiles to roughness {mean[1]:.0f}/255 (expected 191)")
        else:
            ok("compiled ORM is BC7 (bobbin_texc not built here: value check skipped)")

        assert snapshot(lib) == before, "source folder changed"
        assert not any(p.suffix == ".png" for p in lib.iterdir())
        ok("source folder untouched: no renames, conversions or new files")
        ok(f"DDS import acceptance complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
