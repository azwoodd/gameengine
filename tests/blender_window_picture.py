"""Window pictures end to end in WorldBuilder: a facade with small square windows, a wide shopfront, one window with a
grid picture (straight lines must stay straight) and one with the user's own file, published with the records the
engine needs.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_window_picture.py <new world folder>

The world is kept so Studio can render it (tests/studio/window_picture.json).
Wall: 12 m wide, 7 m high, facing -Y, its face 26 m north of the origin.
"""
import json
import math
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
def pane(name, left, bottom, width, height, material):
    """The user's own see-through geometry, 5 cm in front of a window."""
    y = FACE_Y - 0.07
    data = bpy.data.meshes.new(name)
    data.from_pydata([(left, y, bottom), (left + width, y, bottom), (left + width, y, bottom + height),
                      (left, y, bottom + height)], [], [(0, 1, 2, 3)])
    data.materials.append(material)
    placed = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(placed)


from blender_addon.services import scene as scenesvc  # noqa: E402
# over the left half only, so one shot shows the window with and without glass
pane("Library glass pane", SHOP[0], SHOP[1], SHOP[2] / 2, SHOP[3], scenesvc.ensure_library_material("glass", str(ROOT)))
clear = bpy.data.materials.new("Clear glass")
clear.use_nodes = True
shader = next(n for n in clear.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
shader.inputs["Base Color"].default_value = (0.55, 0.65, 0.7, 1)
shader.inputs["Alpha"].default_value = 0.12
shader.inputs["Roughness"].default_value = 0.05
clear.surface_render_method = "BLENDED"
clear.bobbin.surface = "glass"
pane("Clear glass pane", GRID[0], GRID[1], GRID[2] / 2, GRID[3], clear)


def notes_for(material):
    found = []
    scenesvc.material_record(material, set(), str(ROOT), str(WORLD / "source"), found)
    return found


check(any("publishes SOLID" in note for note in notes_for(clear)),
      "a see-through material left on Alpha: Opaque is called out when publishing")
clear.bobbin.alpha = "blend"                          # the Alpha setting in WorldBuilder's material panel
check(not any("publishes SOLID" in note for note in notes_for(clear)), "and not once it is set to Blend")

# The intended workflow: Add > Mesh > Plane, stand it up, put it in the opening, assign. No UV or mesh work. Three
# planes stood up three different ways: facing out, facing into the building, and turned on its side.
PLANES = {"out": (-4.0, (90, 0, 0)), "in": (0.0, (-90, 0, 0)), "turned": (4.0, (90, 90, 0))}
PLANE_Z, PLANE_M = 6.4, 0.9
planes = {}
for key, (x, degrees) in PLANES.items():
    bpy.ops.mesh.primitive_plane_add(size=1, location=(x, FACE_Y - 0.03, PLANE_Z))
    planes[key] = bpy.context.object
    planes[key].name = f"Window plane {key}"
    planes[key].rotation_euler = [math.radians(a) for a in degrees]
    planes[key].scale = (PLANE_M, PLANE_M, 1)
bpy.context.view_layer.update()


def select(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


select(list(planes.values()))
check(bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT") == {"FINISHED"}, "new planes with no material take a window")
names = [o.data.materials[o.data.polygons[0].material_index].name for o in planes.values()]
check(len(set(names)) == 3, f"planes picked together get different rooms ({names})")
check(all(len(o.data.vertices) == 4 and len(o.data.polygons) == 1 and not o.modifiers for o in planes.values()),
      "in Blender each stays a flat plane")


def span(o):
    corners = [o.matrix_world @ v.co for v in o.data.vertices]
    return sorted(round(max(c[i] for c in corners) - min(c[i] for c in corners), 4) for i in range(3))


bpy.context.view_layer.update()
check(all(tuple(round(c, 5) for c in o.scale) == (1, 1, 1) and span(o) == [0.0, PLANE_M, PLANE_M]
          for o in planes.values()), "a stretched plane's scale is applied (publishable), at the same size")

# a marker picture (top blue, bottom green, left red) shows which way up the engine draws it
marker = bpy.data.images.new("marker", 256, 256)
pixels = []
for y in range(256):                                  # Blender rows start at the bottom
    for x in range(256):
        pixels += ((0.05, 0.1, 0.9, 1.0) if y >= 192 else (0.05, 0.8, 0.05, 1.0) if y < 64 else
                   (0.9, 0.05, 0.05, 1.0) if x < 64 else (0.8, 0.8, 0.8, 1.0))
marker.pixels = pixels
marker.filepath_raw, marker.file_format = str(WORLD / "marker.png"), "PNG"
marker.save()
bpy.data.images.remove(marker)
select([planes["out"]])
assert bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT", picture=str(WORLD / "marker.png")) == {"FINISHED"}
chosen = planes["out"].data.materials[planes["out"].data.polygons[0].material_index]
for key in ("in", "turned"):                          # as picked from Blender's material list: no button, no UV fit
    data = planes[key].data
    data.materials.clear()
    data.materials.append(chosen)
    for polygon in data.polygons:
        polygon.material_index = 0
    for loop, corner in zip(data.uv_layers.active.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = corner                              # the UVs a new plane has
obj.select_set(True)
bpy.context.view_layer.objects.active = obj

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
bpy.ops.object.select_all(action="SELECT")          # background Blender has no automatic IDs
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
check(set(windows) == rooms | {"BobbinWindow shop", "BobbinWindow own grid", "BobbinWindow own living",
                            "BobbinWindow own marker"}, "every window material published")
glass = {m["name"].replace("_", " "): m for m in revision["materials"].values()
         if m["name"].replace("_", " ") in ("glass", "Clear glass")}
check(len(glass) == 2 and all(m["surface"] == "glass" and m["alpha"] == "blend" and "window" not in m
                              for m in glass.values()), "glass panes publish as see-through glass, separate from windows")
check(all(m["surface"] == "window" for m in windows.values()),
      f"window materials are their own surface type ({sorted({m['surface'] for m in windows.values()})})")
check("BobbinWindow own marker" in windows, "the plane's window material published")
for name, record in windows.items():
    check(record["window"]["picture"] == {"columns": 1, "rows": 1, "depth": 0.6}
          and record["window"]["mapping"] == "uv" and record["textures"]["base"] and record["alpha"] == "opaque",
          f"{name}: picture record with its texture")
bpy.ops.wm.save_as_mainfile(filepath=str(WORLD / "original.blend"))
blender_addon.unregister()
print("PASS: window picture", head)
