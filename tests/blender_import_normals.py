"""V1.4 Phase A: normal and winding diagnostics in Prepare Imported Asset. Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wn/config BLENDER_USER_SCRIPTS=/tmp/wn/scripts BLENDER_USER_EXTENSIONS=/tmp/wn/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_import_normals.py -- \
        --zip dist/WorldBuilder_V1.4.zip

Three typical import faults under one root Empty: an inside-out closed box (every face inwards), a box with one
flipped face, and a plane whose custom split normals point away from the face. Inspect reports all three without
changing anything; Prepare fixes the winding of the first two (outward, consistent) and only warns about the custom
normals (an authoring decision).
"""
import os
from pathlib import Path
import sys
import time

import addon_utils
import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def cube(name, parent, flip_all=False, flip_one=False):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    if flip_all:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    if flip_one:
        bm.faces.ensure_lookup_table()
        bmesh.ops.reverse_faces(bm, faces=[bm.faces[0]])
    bm.to_mesh(mesh)
    bm.free()
    o = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent
    return o


def volume(o):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    v = bm.calc_volume(signed=True)
    bm.free()
    return v


def main():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    bpy.context.preferences.addons[MODULE].preferences.engine_dir = str(ROOT)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    root = bpy.data.objects.new("imported_root", None)
    bpy.context.scene.collection.objects.link(root)
    lib = addon.services.scene.ensure_library_material("brick", str(ROOT))
    inv = cube("box_inside_out", root, flip_all=True)
    one = cube("box_one_flipped", root, flip_one=True)
    one.location.x = 4
    bpy.ops.mesh.primitive_plane_add(size=2, location=(8, 0, 0))
    plane = bpy.context.active_object
    plane.name = "panel_custom_normals"
    plane.parent = root
    plane.data.normals_split_custom_set([(0.0, 0.0, -1.0)] * len(plane.data.loops))   # opposite to the face (+Z)
    for o in (inv, one, plane):
        o.data.materials.append(lib)
    assert volume(inv) < 0 and plane.data.has_custom_normals
    for o in bpy.context.view_layer.objects:
        o.select_set(o == root)
    bpy.context.view_layer.objects.active = root
    before = [tuple(p.normal) for p in inv.data.polygons]

    assert bpy.ops.bobbin.prepare_imported(inspect_only=True) == {"FINISHED"}
    rep = addon.operators.prepare.BOBBIN_OT_prepare_imported.last
    text = rep.text()
    assert any("box_inside_out" in c and "inside out" in c for c in rep.changes), text
    assert any("box_one_flipped" in c and "opposite directions" in c for c in rep.changes), text
    assert any("panel_custom_normals" in w and "custom (split) normals" in w for w in rep.warnings), text
    assert [tuple(p.normal) for p in inv.data.polygons] == before, "inspect must not change anything"
    ok("inspect: inside-out box, one flipped face and backwards custom normals reported; nothing changed")

    assert bpy.ops.bobbin.prepare_imported() == {"FINISHED"}
    rep = addon.operators.prepare.BOBBIN_OT_prepare_imported.last
    assert volume(inv) > 7.9 and volume(one) > 7.9, (volume(inv), volume(one))
    for o in (inv, one):
        r = addon.services.prepare.winding_report([tuple(v.co) for v in o.data.vertices],
                                                  [list(p.vertices) for p in o.data.polygons])
        assert r["inconsistent_edges"] == 0 and not r["inside_out"] and r["closed"], (o.name, r)
    assert plane.data.has_custom_normals, "custom normals are the author's decision: reported, not cleared"
    assert any("custom (split) normals" in w for w in rep.warnings), rep.text()
    assert not any(w.startswith("after recalculation") for w in rep.warnings), rep.text()
    ok(f"prepare: both boxes wound outwards and consistently (volume {volume(inv):.1f} m3); custom normals warned")
    ok(f"import normal diagnostics complete on Blender {bpy.app.version_string}")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
