"""V1.4 brief §14-§15: infrastructure templates, registration, library browser and placement in Blender 5.3.

    BLENDER_USER_CONFIG=/tmp/wi/config BLENDER_USER_SCRIPTS=/tmp/wi/scripts BLENDER_USER_EXTENSIONS=/tmp/wi/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_infrastructure.py -- \
        --zip dist/WorldBuilder_V1.4.zip

* every component profile's template is built and registers against its own contract (reference geometry at the
  exact dimensions, connectors, material slots, UVs);
* a user-modelled kerb that was scaled down is refused with the reason; modelled at size it registers, and
  re-registering a changed model bumps its version;
* the library is written (infrastructure_library.json), filtered, and the asset is marked for the asset browser;
* Place snaps a second kerb's start connector onto the first's end; Repeat Along Curve lays sleepers at 0.65 m
  sharing one mesh; Replace Selected swaps a placeholder for the asset; a template saves as .blend.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import addon_utils
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, expect="FINISHED", **kw):
    g, f = _op.split(".")
    try:
        r = getattr(getattr(bpy.ops, g), f)(**kw)
    except RuntimeError as error:
        assert expect == "CANCELLED", f"{_op} raised {error}"
        return str(error)
    assert r == {expect}, f"{_op} -> {r}"
    return ""


def select_only(obj):
    for o in bpy.context.view_layer.objects:
        o.select_set(o == obj)
    bpy.context.view_layer.objects.active = obj


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    infra = addon.operators.infrastructure
    IC = addon.services.infra_contract
    tmp = Path(tempfile.mkdtemp(prefix="wb-infra-"))
    try:
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.infra_library = str(ROOT), str(tmp / "kit")
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        profiles = infra.profiles()
        assert len(profiles) >= 19, sorted(profiles)

        # ---- every template satisfies its own profile
        for pid, prof in sorted(profiles.items()):
            root = infra.build_template(bpy.context, prof)
            conns = [c for c in root.children if c.name.startswith("CONN_")]
            assert len(conns) == len(prof["connectors"]), (pid, [c.name for c in conns])
            assert (prof.get("cross_section") is None) == (not any(c.name.startswith("PROFILE") for c in root.children)), pid
            asset, uv, has_geo = infra.measure(root, pid)
            problems, _ = IC.asset_findings(asset, prof, uv_layers=uv, has_geometry=has_geo)
            assert problems == [], (pid, problems)
        ok(f"{len(profiles)} templates built; each registers cleanly against its own profile")
        for coll in [c for c in bpy.data.collections if c.name.startswith("TEMPLATE ")]:
            for o in list(coll.all_objects):
                bpy.data.objects.remove(o)
            bpy.data.collections.remove(coll)

        # ---- the user's kerb: first scaled down (refused), then at size
        op("bobbin.infra_template", profile="kerb.hb2", save_to=str(tmp / "templates"))
        assert (tmp / "templates" / "kerb.hb2.blend").is_file()
        root = bpy.context.active_object
        assert root.get("bobbin_infra_template") == "kerb.hb2"
        for v in root.data.vertices:          # "my kerb", modelled 20 % too small
            v.co *= 0.8
        select_only(root)
        msg = op("bobbin.infra_register", expect="CANCELLED", profile="kerb.hb2")
        assert "width is 0.100" in msg and "model it at full size" in msg, msg
        for v in root.data.vertices:
            v.co /= 0.8
        root.data.polygons[0].material_index = 0
        op("bobbin.infra_register", profile="kerb.hb2", tags="castlefield, concrete")
        meta = json.loads(root["bobbin_infra_asset"])
        assert meta["asset_version"] == 1 and meta["tags"] == ["castlefield", "concrete"], meta
        lib = json.loads((tmp / "kit" / "infrastructure_library.json").read_text(encoding="utf-8"))
        assert [a["name"] for a in lib["assets"]] == [root.name]
        assert root.asset_data is not None and "kerb" in [t.name for t in root.asset_data.tags]
        for v in root.data.vertices:          # bevel the top edge a little: same size, new geometry
            if v.co.z > 0.12:
                v.co.z -= 0.002
        op("bobbin.infra_register", profile="kerb.hb2")
        assert json.loads(root["bobbin_infra_asset"])["asset_version"] == 2
        ok("kerb scaled to 80 % refused ('model it at full size'); at size registered v1 with tags, asset-browser "
           "entry; changed geometry re-registered as v2")

        # ---- browser + placement
        wm = bpy.context.window_manager
        wm.bobbin_infra.search = "hb2"
        found = infra.browser_assets(bpy.context)
        assert [a["name"] for a in found] == [root.name], found
        wm.bobbin_infra.choice = found[0]["asset_id"]
        bpy.context.scene.cursor.location = (10, 0, 0)
        select_only(root)
        op("bobbin.infra_place", snap_connector="start", to_connector="end")
        second = bpy.context.active_object
        end1 = infra.connector_matrix(root, "end")
        start2 = infra.connector_matrix(second, "start")
        assert (end1.translation - start2.translation).length < 1e-5, (end1.translation, start2.translation)
        f1 = end1.to_3x3() @ Vector((0, 1, 0))
        f2 = start2.to_3x3() @ Vector((0, 1, 0))
        assert f1.dot(f2) < -0.999, (f1, f2)
        assert second.data == root.data
        ok(f"Place: second kerb's start connector on the first's end ({tuple(round(v, 3) for v in end1.translation)}), "
           "facing it, sharing the mesh")

        # ---- repeat sleepers along a 10 m curve
        sl = infra.build_template(bpy.context, profiles["sleeper.concrete"])
        select_only(sl)
        op("bobbin.infra_register", profile="sleeper.concrete")
        wm.bobbin_infra.search = ""
        wm.bobbin_infra.choice = json.loads(sl["bobbin_infra_asset"])["asset_id"]
        bpy.ops.curve.primitive_bezier_curve_add()
        curve = bpy.context.active_object
        sp = curve.data.splines[0]
        sp.bezier_points[0].co, sp.bezier_points[1].co = (0, 20, 0), (10, 20, 0)
        for p in sp.bezier_points:
            p.handle_left_type = p.handle_right_type = "VECTOR"
        select_only(curve)
        op("bobbin.infra_repeat")
        coll = bpy.data.collections[f"repeat {sl.name}"]
        n = len(coll.objects)
        assert 15 <= n <= 16 and len({o.data.name for o in coll.objects}) == 1, (n, {o.data.name for o in coll.objects})
        ys = sorted(o.matrix_world.translation.x for o in coll.objects)
        assert abs((ys[1] - ys[0]) - 0.65) < 1e-3, ys[:3]
        ok(f"Repeat Along Curve: {n} sleepers every 0.65 m along 10 m, one shared mesh")

        # ---- replace a placeholder
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -5, 0))
        cube = bpy.context.active_object
        cube["bobbin_placement_id"] = "6f1c2d3e-4b5a-4c6d-8e7f-000000000001"
        wm.bobbin_infra.choice = json.loads(root["bobbin_infra_asset"])["asset_id"]
        select_only(cube)
        op("bobbin.infra_replace")
        assert cube.data == root.data and cube["bobbin_placement_id"].endswith("0001")
        assert tuple(cube.location) == (0, -5, 0)
        ok("Replace Selected: placeholder now uses the registered kerb, transform and placement ID kept")
        ok(f"infrastructure test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
