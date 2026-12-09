"""V1.5 native Window material, end to end in WorldBuilder: a fixture building in a new world, window faces given
Window materials with the "Assign Window material" operator (UV-mapped residential front, world-grid commercial
side), Publish (full), and the published revision carries validated `window` records on exactly those materials
while every other material is unchanged.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_window_material.py <persistent world folder>

The world folder is created (must not exist) and kept, so Studio can render it afterwards
(tests/studio/window_material.json). Never touches any other world.
"""
import json
import os
from pathlib import Path
import sys

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
os.environ.setdefault("BOBBIN_GIS_PYTHON", sys.executable if "python" in Path(sys.executable).name.lower() else "python")
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import tasks  # noqa: E402
sys.path.insert(0, str(ROOT / "tests"))
from blender_fixture_building import assign, building  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
WORLD = Path(ARGS[0]).resolve()


def ok(m):
    print("PASS:", m, flush=True)


def main():
    assert not WORLD.exists(), f"{WORLD} exists: give a new folder"
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
    bpy.context.scene.bobbin_world.world_dir = str(WORLD)
    assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
    bpy.context.scene.bobbin_world.wait_for_ack = False
    obj, n_walls, front, side = building()
    obj.location = (0, 30, 0)
    assign(obj, front, "residential", "uv")
    assign(obj, side, "commercial", "world")
    mats = [m.name for m in obj.data.materials]
    assert mats == ["Fixture facade", "BobbinWindow residential uv", "BobbinWindow commercial world"], mats
    used = sorted({p.material_index for p in obj.data.polygons})
    assert used == [0, 1, 2], used
    ok(f"operator assigned two Window materials ({len(front)} UV panes, {len(side)} world-grid bands); "
       f"{n_walls} wall faces keep the facade")
    # Reusing: a second assignment never duplicates the material.
    assign(obj, front[:1], "residential", "uv")
    assert sum(m.name.startswith("BobbinWindow residential uv") for m in bpy.data.materials) == 1
    ok("re-assigning reuses the existing Window material (no duplicate)")

    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    assert bpy.ops.bobbin.identify() == {"FINISHED"}
    assert bpy.ops.bobbin.publish(scope="ALL", mode="SCENE") == {"FINISHED"}
    task = tasks.current()
    tasks.run_until_idle(900)
    from blender_addon.services import publish as pub
    code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
    assert code == 0, f"publish failed: {pub.last.get('message')} | {list(task.log)[-5:]}"
    head = (WORLD / "store" / "active").read_text().strip()
    rev = json.loads((WORLD / "store" / "revisions" / head).read_bytes())
    windows = {k: m for k, m in rev["materials"].items() if "window" in m}
    names = sorted(m["name"].replace("_", " ") for m in windows.values())   # names are sanitised on publish
    assert names == ["BobbinWindow commercial world", "BobbinWindow residential uv"], names
    for m in windows.values():
        w = m["window"]
        assert m["alpha"] == "opaque" and set(w) == {"type", "room_depth_m", "room_width_m", "room_height_m",
                                                     "lit_fraction", "seed", "mapping"}, m
    by = {m["name"].replace("_", " "): m["window"] for m in windows.values()}
    assert by["BobbinWindow residential uv"]["type"] == "residential" and by["BobbinWindow residential uv"]["mapping"] == "uv"
    assert by["BobbinWindow commercial world"]["type"] == "commercial" and by["BobbinWindow commercial world"]["mapping"] == "world"
    others = [m for m in rev["materials"].values() if "window" not in m]
    assert others and all("window" not in m for m in others)
    ok(f"published {head[:12]}: 2 window records validated, {len(others)} other material(s) without one")
    (WORLD / "window_fixture.json").write_text(json.dumps({"revision": head, "building_location_blender": [0, 30, 0],
                                                           "runtime_centre": [0, 6, -30]}, indent=1))
    ok("Window material test")


try:
    main()
finally:
    blender_addon.unregister()
