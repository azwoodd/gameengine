"""Window pictures end to end in WorldBuilder: a facade with small square windows, a wide shopfront, one window with a
grid picture (straight lines must stay straight) and one with the user's own file, published with the records the
engine needs.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_window_picture.py <new world folder>

The world is kept so Studio can render it (tests/studio/window_picture.json).
Wall: 12 m wide, 7 m high, facing -Y, its face 26 m north of the origin.
"""
import json
import os
from pathlib import Path
import shutil
import sys

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import tasks  # noqa: E402

WORLD = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
FACE_Y = 26.0
SMALL = [(x, 4.2, 1.4, 1.4) for x in (-4.9, -2.3, 0.9, 3.5)]      # (left, bottom, width, height)
SHOP = (-5.2, 0.5, 3.6, 2.4)
OWN = (4.2, 1.0, 1.2, 1.2)
GRID = (-0.5, 0.7, 1.8, 1.8)
DOOR = (2.6, 1.0, 1.2, 1.2)


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


assert not WORLD.exists(), f"{WORLD} exists: give a new folder"
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
bpy.context.scene.bobbin_world.world_dir = str(WORLD)
assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
bpy.context.scene.bobbin_world.wait_for_ack = False

bm = bmesh.new()


def quad(points):
    return bm.faces.new([bm.verts.new(p) for p in points])


x0, x1, y0, y1, h = -6.0, 6.0, FACE_Y, FACE_Y + 6.0, 7.0
quad([(x0, y0, 0), (x1, y0, 0), (x1, y0, h), (x0, y0, h)])
quad([(x1, y0, 0), (x1, y1, 0), (x1, y1, h), (x1, y0, h)])
quad([(x1, y1, 0), (x0, y1, 0), (x0, y1, h), (x1, y1, h)])
quad([(x0, y1, 0), (x0, y0, 0), (x0, y0, h), (x0, y1, h)])
quad([(x0, y0, h), (x1, y0, h), (x1, y1, h), (x0, y1, h)])
faces = {}
for key, (left, bottom, w, hh) in [(f"small{i}", r) for i, r in enumerate(SMALL)] + [
        ("shop", SHOP), ("grid", GRID), ("door", DOOR), ("own", OWN)]:
    y = FACE_Y - 0.02
    faces[key] = quad([(left, y, bottom), (left + w, y, bottom), (left + w, y, bottom + hh), (left, y, bottom + hh)])
bm.faces.index_update()
index = {k: f.index for k, f in faces.items()}
mesh = bpy.data.meshes.new("Picture window building")
bm.to_mesh(mesh)
bm.free()
facade = bpy.data.materials.new("Picture facade")
facade.use_nodes = True
next(n for n in facade.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = \
    (0.30, 0.11, 0.07, 1)
mesh.materials.append(facade)
obj = bpy.data.objects.new("Picture window building", mesh)
bpy.context.scene.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)


def assign(keys, **options):
    bpy.ops.object.mode_set(mode="EDIT")
    edit = bmesh.from_edit_mesh(obj.data)
    edit.faces.ensure_lookup_table()
    wanted = {index[k] for k in keys}
    for f in edit.faces:
        f.select = f.index in wanted
    bmesh.update_edit_mesh(obj.data)
    assert bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT", **options) == {"FINISHED"}
    bpy.ops.object.mode_set(mode="OBJECT")


def material_of(key):
    return obj.data.materials[obj.data.polygons[index[key]].material_index]


assign([f"small{i}" for i in range(4)] + ["door"])
assign(["shop"], room="shop")
# a grid picture to see that straight lines stay straight
lines = bpy.data.images.new("grid", 256, 256)
pixels = []
for y in range(256):
    for x in range(256):
        pixels += (0.1, 0.1, 0.1, 1.0) if x % 32 < 3 or y % 32 < 3 else (0.85, 0.82, 0.7, 1.0)
lines.pixels = pixels
lines.filepath_raw, lines.file_format = str(WORLD / "grid.png"), "PNG"
lines.save()
bpy.data.images.remove(lines)
assign(["grid"], picture=str(WORLD / "grid.png"))
# the user's own picture, named like a built-in room
mine = WORLD / "living.png"
shutil.copyfile(ROOT / "blender_addon" / "textures" / "window" / "cafe.png", mine)
assign(["own"], picture=str(mine))
check(material_of("own").name == "BobbinWindow own living", "an own picture never takes over a built-in room's material")
rooms = {material_of(f"small{i}").name for i in range(4)} | {material_of("door").name}
check(len(rooms) == 5, f"'Mixed' gives five windows picked together five different rooms ({sorted(rooms)})")
check(material_of("shop").name == "BobbinWindow shop" and material_of("grid").name == "BobbinWindow own grid",
      "a chosen room and an own picture get their own materials")
assert bpy.ops.bobbin.identify() == {"FINISHED"}
assert bpy.ops.bobbin.publish(scope="ALL", mode="SCENE") == {"FINISHED"}
task = tasks.current()
tasks.run_until_idle(900)
from blender_addon.services import publish as pub  # noqa: E402
code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
assert code == 0, f"publish failed: {pub.last.get('message')} | {list(task.log)[-5:]}"
head = (WORLD / "store" / "active").read_text().strip()
revision = json.loads((WORLD / "store" / "revisions" / head).read_bytes())
windows = {m["name"].replace("_", " "): m for m in revision["materials"].values() if "window" in m}
check(set(windows) == rooms | {"BobbinWindow shop", "BobbinWindow own grid", "BobbinWindow own living"},
      "every window material published")
for name, record in windows.items():
    check(record["window"]["picture"] == {"columns": 1, "rows": 1, "depth": 0.6}
          and record["window"]["mapping"] == "uv" and record["textures"]["base"] and record["alpha"] == "opaque",
          f"{name}: picture record with its texture")
bpy.ops.wm.save_as_mainfile(filepath=str(WORLD / "original.blend"))
blender_addon.unregister()
print("PASS: window picture", head)
