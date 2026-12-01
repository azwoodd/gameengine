"""V1.3 Material Browser in Blender (brief §10.2). Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wm/config BLENDER_USER_SCRIPTS=/tmp/wm/scripts BLENDER_USER_EXTENSIONS=/tmp/wm/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_material_browser.py -- \
        --zip dist/WorldBuilder_V1.4.zip

A user texture library (synthetic, licence-free PNG sets written here: a Poly Haven-style set with an ARM map and an
ambientCG-style set with only a DirectX normal map) -> browse/search/category with thumbnails, assign library and
imported materials to slots and to selected faces, duplicate as a variation, replace everywhere, merge duplicates,
check textures (missing file found), publish the imported material through the real compiler (base/normal/orm).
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
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
WORLD_ID = "6d2e3f4a-5b6c-4d7e-8f9a-0b1c2d3e4f5a"
T0 = time.time()


def ok(message):
    print(f"[{time.time() - T0:7.1f}s] PASS {message}", flush=True)


def op(_op, **kwargs):
    group, fn = _op.split(".")
    result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    assert result == {"FINISHED"}, f"bpy.ops.{_op}({kwargs}) returned {result}"


def png(w, h, pixel):
    raw = b"".join(b"\x00" + bytes(c for x in range(w) for c in pixel(x, y)) for y in range(h))

    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def write_library(root):
    ph = root / "polyhaven" / "mossy_planks"
    ph.mkdir(parents=True)
    (ph / "mossy_planks_diff_1k.png").write_bytes(png(64, 64, lambda x, y: (90 + x, 70, 40)))
    (ph / "mossy_planks_nor_gl_1k.png").write_bytes(png(64, 64, lambda x, y: (128, 128, 255)))
    (ph / "mossy_planks_arm_1k.png").write_bytes(png(64, 64, lambda x, y: (255, 200, 0)))
    (ph / "mossy_planks_disp_1k.png").write_bytes(png(64, 64, lambda x, y: (128, 128, 128)))
    acg = root / "ambientcg" / "Tiles012"
    acg.mkdir(parents=True)
    (acg / "Tiles012_1K-PNG_Color.png").write_bytes(png(32, 32, lambda x, y: (200, 200, 200)))
    (acg / "Tiles012_1K-PNG_NormalDX.png").write_bytes(png(32, 32, lambda x, y: (128, 128, 255)))
    return ph


def items(wm):
    prop = wm.bobbin_browser.bl_rna.properties["choice"]
    return [(i.identifier, i.icon) for i in prop.enum_items_static] if prop.enum_items_static else \
        [(i[0], i[3]) for i in sys.modules[MODULE + ".operators.material_browser"]._choice_items(None, bpy.context)]


def main():
    assert ZIP.is_file(), f"build the extension first ({ZIP} missing)"
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    browser = sys.modules[MODULE + ".operators.material_browser"]
    scenesvc = addon.services.scene
    tmp = Path(tempfile.mkdtemp(prefix="wb-browser-"))
    try:
        world = tmp / "browser world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
            "chunk_m": 250, "cell_m": 125, "buffer_m": 25}, indent=1), encoding="utf-8", newline="\n")
        texlib = tmp / "My Textures"
        planks_dir = write_library(texlib)
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.gis_python = shutil.which("python3") or sys.executable
        prefs.ack_timeout = 1.0
        prefs.texture_libraries = str(texlib)
        bpy.context.scene.bobbin_world.world_dir = str(world)
        addon.services.world.clear_cache()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        wm = bpy.context.window_manager
        b = wm.bobbin_browser

        # Library: categories, search, thumbnails.
        b.source, b.category, b.search = "LIBRARY", "GROUND", ""
        got = dict(browser._choice_items(b, bpy.context)[k][0:4:3] for k in range(len(browser._choice_items(b, bpy.context))))
        assert {"lib:grass", "lib:soil", "lib:gravel", "lib:rock"} <= set(got) and "lib:brick" not in got, sorted(got)
        thumbs = sum(1 for v in got.values() if v)
        files = [e.get("thumb") for e in browser.browser_entries(bpy.context)]
        assert files and all(f and Path(f).is_file() for f in files if f is not None), files
        b.category, b.search = "ALL", "rock face"
        ids = [i[0] for i in browser._choice_items(b, bpy.context)]
        assert ids == ["lib:rock"], ids
        ok(f"library browser: Ground category {sorted(got)}, {thumbs} thumbnail icon(s) generated (background mode may not draw previews), thumbnail images present; search 'rock face' -> {ids}")

        bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
        cube = bpy.context.active_object
        cube.name = "Crate"
        b.choice = "lib:rock"
        op("bobbin.browser_assign", mode="SLOT")
        assert cube.data.materials[0].bobbin.library == "rock"
        ok("assign library material to the active slot")

        # User texture library: scan, problems, import.
        b.source, b.category, b.search = "USER", "ALL", ""
        op("bobbin.browser_rescan")
        entries = browser.browser_entries(bpy.context)
        names = [e["name"] for e in entries]
        assert names == ["mossy_planks", "tiles012"], names
        sets = browser.user_sets()
        # V1.4 Phase T: a DirectX-only set is no longer refused - it imports with the green flip, and the
        # analyser reads the flip back (normal_options.flip_green at publish).
        assert sets[1]["problems"] == [] and sets[1]["flip_green"], sets[1]
        b.choice = next(e["id"] for e in entries if e["name"] == "tiles012")
        bpy.ops.mesh.primitive_plane_add(size=2, location=(-5, 0, 0))
        op("bobbin.browser_assign", mode="SLOT")
        tiles = bpy.context.active_object.data.materials[0]
        for o in bpy.context.scene.objects:
            o.select_set(o == cube)
        bpy.context.view_layer.objects.active = cube
        assert tiles.name.startswith("tiles012"), tiles.name
        names_lib = set(addon.services.materials.library_names(str(ROOT)))
        assert scenesvc.validate_material(tiles, names_lib) == [], scenesvc.validate_material(tiles, names_lib)
        _, plan, problems = scenesvc.custom_material_plan(tiles)
        assert problems == [] and plan["normal_options"] == {"flip_green": True}, (problems, plan["normal_options"])
        ok("DirectX-only set imported with the green flip (V1.4 Phase T; V1.3 refused it)")
        b.choice = next(e["id"] for e in entries if e["name"] == "mossy_planks")
        bpy.ops.mesh.primitive_plane_add(size=4, location=(5, 0, 0))
        plane = bpy.context.active_object
        plane.name = "Deck"
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.subdivide(number_cuts=1)
        bpy.ops.object.mode_set(mode="OBJECT")
        plane.data.materials.append(scenesvc.ensure_library_material("concrete", str(ROOT)))
        bpy.context.tool_settings.mesh_select_mode = (False, False, True)
        for v in plane.data.vertices:
            v.select = False
        for e in plane.data.edges:
            e.select = False
        for k, p in enumerate(plane.data.polygons):
            p.select = k < 2
            if k < 2:
                for vi in p.vertices:
                    plane.data.vertices[vi].select = True
        bpy.ops.object.mode_set(mode="EDIT")
        op("bobbin.browser_assign", mode="AUTO")      # Edit Mode -> selected faces
        bpy.ops.object.mode_set(mode="OBJECT")
        planks = next(m for m in plane.data.materials if m.name == "mossy_planks")
        slot = list(plane.data.materials).index(planks)
        assert [p.material_index for p in plane.data.polygons].count(slot) == 2
        analysis, plan, problems = scenesvc.custom_material_plan(planks)
        assert problems == [] and plan["orm"] is not None and plan["normal"] is not None and plan["base"] is not None, (problems, plan)
        assert scenesvc.validate_material(planks, set(addon.services.materials.library_names(str(ROOT)))) == []
        again = browser.resolve_choice(bpy.context)
        assert again == planks       # one shared definition, not a copy per assignment
        ok("texture library: 2 sets found (DirectX-only set imported with the flip), mossy_planks imported as one "
           "shared material (base + OpenGL normal + ARM as ORM) and assigned to 2 selected faces")

        # Variation of the library rock material.
        bpy.context.view_layer.objects.active = cube
        op("bobbin.material_variation", tint=(0.8, 0.6, 0.5), roughness_scale=0.5, tile_scale=2.0)
        var = cube.data.materials[0]
        assert var.name == "rock variation" and not var.bobbin.library, var.name
        a, _plan, problems = scenesvc.custom_material_plan(var)
        assert problems == [], problems
        assert all(abs(x - y) < 1e-4 for x, y in zip(a.base_color, (0.8, 0.6, 0.5))), a.base_color
        assert abs(a.roughness - 0.5) < 1e-4 and abs(var.bobbin.tile_size - 5.4) < 1e-3, (a.roughness, var.bobbin.tile_size)
        rock = scenesvc.ensure_library_material("rock", str(ROOT))
        assert rock.bobbin.library == "rock"
        ok(f"variation: {var.name} tint (0.8, 0.6, 0.5), roughness x0.5, texture size 2.7 -> 5.4 m; rock unchanged")

        # Replace everywhere, then duplicates.
        b.source = "LIBRARY"
        b.search = ""
        b.choice = "lib:brick"
        op("bobbin.replace_material")
        assert cube.data.materials[0].bobbin.library == "brick"
        bpy.ops.mesh.primitive_plane_add(size=2, location=(10, 0, 0))
        other = bpy.context.active_object
        dup = planks.copy()
        other.data.materials.append(dup)
        assert dup.name == "mossy_planks.001"
        op("bobbin.merge_duplicate_materials")
        assert other.data.materials[0] == planks and "mossy_planks.001" not in bpy.data.materials
        ok("replace everywhere (variation -> brick); mossy_planks.001 merged into mossy_planks")

        # Texture check: a missing file is reported.
        op("bobbin.check_textures")
        assert not [m for lvl, m in browser.BOBBIN_OT_check_textures.last if lvl == "ERROR"], browser.BOBBIN_OT_check_textures.last
        moved = planks_dir / "mossy_planks_nor_gl_1k.png"
        hold = tmp / "hold.png"
        shutil.move(moved, hold)
        op("bobbin.check_textures")
        errors = [m for lvl, m in browser.BOBBIN_OT_check_textures.last if lvl == "ERROR"]
        assert any("normal texture missing" in e for e in errors), browser.BOBBIN_OT_check_textures.last
        shutil.move(hold, moved)
        ok(f"check textures: clean, then the removed normal map reported ({errors[0][:80]})")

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
        active = (world / "store" / "active").read_text(encoding="utf-8").strip()
        rev = json.loads((world / "store" / "revisions" / active).read_bytes())
        compiled = next(m for m in rev["materials"].values() if m["name"] == "mossy_planks")
        assert compiled["textures"]["base"] and compiled["textures"]["normal"] and compiled["textures"]["orm"], compiled
        ok(f"publish -> revision {active[:12]}: mossy_planks compiled with base/normal/orm")
        ok(f"material browser test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
