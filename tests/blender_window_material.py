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

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
WORLD = Path(ARGS[0]).resolve()


def ok(m):
    print("PASS:", m, flush=True)


def quad(bm, uv, pts, uvs=((0, 0), (1, 0), (1, 1), (0, 1))):
    f = bm.faces.new([bm.verts.new(p) for p in pts])
    for loop, t in zip(f.loops, uvs):
        loop[uv].uv = t
    return f


def building():
    """14 x 10 x 12 m block at the origin. Windows 2 cm proud of the walls: front (south, -Y) 4 bays x 3 storeys,
    each pane its own 0..1 UV square; east side (+X) one long glazed band per storey (any UVs, world grid)."""
    me = bpy.data.meshes.new("Window fixture")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    x0, x1, y0, y1, h = -7.0, 7.0, -5.0, 5.0, 12.0
    walls = []
    walls.append(quad(bm, uv, [(x0, y0, 0), (x1, y0, 0), (x1, y0, h), (x0, y0, h)]))       # south
    walls.append(quad(bm, uv, [(x1, y0, 0), (x1, y1, 0), (x1, y1, h), (x1, y0, h)]))       # east
    walls.append(quad(bm, uv, [(x1, y1, 0), (x0, y1, 0), (x0, y1, h), (x1, y1, h)]))       # north
    walls.append(quad(bm, uv, [(x0, y1, 0), (x0, y0, 0), (x0, y0, h), (x0, y1, h)]))       # west
    walls.append(quad(bm, uv, [(x0, y0, h), (x1, y0, h), (x1, y1, h), (x0, y1, h)]))       # roof
    front, side = [], []
    for storey in range(3):
        z = 1.0 + storey * 3.6
        for bay in range(4):
            x = x0 + 1.0 + bay * 3.15
            front.append(quad(bm, uv, [(x, y0 - .02, z), (x + 2.4, y0 - .02, z), (x + 2.4, y0 - .02, z + 2.0),
                                       (x, y0 - .02, z + 2.0)]))
        side.append(quad(bm, uv, [(x1 + .02, y0 + .8, z), (x1 + .02, y1 - .8, z), (x1 + .02, y1 - .8, z + 2.2),
                                  (x1 + .02, y0 + .8, z + 2.2)], uvs=((0, 0), (3, 0), (3, 1), (0, 1))))
    bm.faces.index_update()
    front_ix, side_ix, n_walls = [f.index for f in front], [f.index for f in side], len(walls)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Window fixture building", me)
    bpy.context.scene.collection.objects.link(obj)
    facade = bpy.data.materials.new("Fixture facade")
    facade.use_nodes = True
    next(n for n in facade.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = \
        (0.55, 0.42, 0.35, 1)
    me.materials.append(facade)
    return obj, n_walls, front_ix, side_ix


def assign(obj, faces, interior, mapping):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select = f.index in faces
    bmesh.update_edit_mesh(obj.data)
    r = bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT", interior=interior, mapping=mapping)
    bpy.ops.object.mode_set(mode="OBJECT")
    assert r == {"FINISHED"}, r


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
