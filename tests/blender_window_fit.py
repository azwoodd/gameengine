"""Applying the Window material to window faces puts exactly one interior in each window, with no UV work:

  - a small square window, a bigger window split into two faces by a mullion, and a window made of two loose
    triangles (as imported meshes often are) each get one upright 0..1 square, u to the right seen from outside;
  - wall faces keep their own UVs; "World grid" leaves every UV alone; Object Mode fits only the glazing slot.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_window_fit.py
"""
import math
import os
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
import blender_addon  # noqa: E402
blender_addon.register()

HEADING = math.radians(23)
JUNK = (0.25, 0.75)


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


def facade(name):
    """A wall in the local XZ plane facing -Y, with its windows 2 cm proud of it. Returns {window: face indices}."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    def face(points):
        f = bm.faces.new([bm.verts.new(p) for p in points])
        for loop in f.loops:
            loop[uv].uv = JUNK
        return f

    def rect(x0, x1, z0, z1, y=-0.02):
        return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]

    wall = face(rect(0, 12, 0, 6, 0.0))
    small = face(rect(1, 2, 1, 2))
    bm.verts.ensure_lookup_table()
    # one 3 x 2 m window split by a mullion: two faces sharing an edge
    left = face(rect(3, 4.5, 1, 3))
    corners = list(left.verts)
    right = bm.faces.new([corners[1], bm.verts.new((6, -0.02, 1)), bm.verts.new((6, -0.02, 3)), corners[2]])
    for loop in right.loops:
        loop[uv].uv = JUNK
    # two triangles with their own vertices (no shared edge), together a 2 x 1.5 m window
    a = face([(8, -0.02, 1), (10, -0.02, 1), (10, -0.02, 2.5)])
    b = face([(8, -0.02, 1), (10, -0.02, 2.5), (8, -0.02, 2.5)])
    bm.faces.index_update()
    groups = {"small": [small.index], "mullioned": [left.index, right.index], "triangles": [a.index, b.index]}
    mesh = bpy.data.meshes.new(name)
    wall_index = wall.index
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new(name + " brick")
    mat.use_nodes = True
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.matrix_world = Matrix.Translation((20, -5, 1)) @ Matrix.Rotation(HEADING, 4, "Z")
    bpy.context.view_layer.update()
    return obj, wall_index, groups


def corners_of(obj, faces):
    """[(world position, uv)] of every loop of the faces."""
    layer = obj.data.uv_layers.active
    out = []
    for k in faces:
        for li in obj.data.polygons[k].loop_indices:
            v = obj.data.vertices[obj.data.loops[li].vertex_index].co
            out.append((obj.matrix_world @ v, tuple(layer.uv[li].vector)))
    return out


def one_interior(obj, faces, label):
    items = corners_of(obj, faces)
    us, vs = [uv[0] for _, uv in items], [uv[1] for _, uv in items]
    check(abs(min(us)) < 1e-4 and abs(max(us) - 1) < 1e-4 and abs(min(vs)) < 1e-4 and abs(max(vs) - 1) < 1e-4,
          f"{label}: one 0..1 square across the whole window")
    right = obj.matrix_world.to_3x3() @ Vector((1, 0, 0))      # seen from outside (-Y), right is local +X
    lo, hi = min(p.dot(right) for p, _ in items), max(p.dot(right) for p, _ in items)
    z0, z1 = min(p.z for p, _ in items), max(p.z for p, _ in items)
    check(all(abs(uv[0] - (p.dot(right) - lo) / (hi - lo)) < 1e-3 and abs(uv[1] - (p.z - z0) / (z1 - z0)) < 1e-3
              for p, uv in items), f"{label}: upright, not mirrored")


def uvs(obj):
    return [tuple(d.vector) for d in obj.data.uv_layers.active.uv]


def select_faces(obj, faces):
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select = f.index in faces
    bmesh.update_edit_mesh(obj.data)


# Edit Mode, with the operator's own defaults: pick the window faces, press the button.
obj, wall, groups = facade("Fit wall")
select_faces(obj, [k for faces in groups.values() for k in faces])
check(bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT") == {"FINISHED"}, "assigned with the default settings")
bpy.ops.object.mode_set(mode="OBJECT")
material = obj.data.materials[obj.data.polygons[groups["small"][0]].material_index]
check(material.bobbin.window and material.bobbin.window_mapping == "uv", "default is one interior per window")
check(material.bobbin.window_picture and any(n.type == "TEX_IMAGE" and n.image and n.image.packed_file
      for n in material.node_tree.nodes), "default shows a built-in picture, packed into the .blend")
for name, faces in groups.items():
    one_interior(obj, faces, name)
check(all(Vector(uv) == Vector(JUNK) for _, uv in corners_of(obj, [wall])) and obj.data.polygons[wall].material_index == 0,
      "wall keeps its own material and UVs")

# World grid is for continuous glazing: UVs are not touched.
obj, wall, groups = facade("Grid wall")
before = uvs(obj)
select_faces(obj, groups["small"])
check(bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT", mapping="world") == {"FINISHED"}, "world grid assigned")
bpy.ops.object.mode_set(mode="OBJECT")
check(uvs(obj) == before, "world grid leaves every UV alone")

# Object Mode: the active slot (the glazing) is fitted; faces of other slots are left alone.
obj, wall, groups = facade("Object wall")
glass = bpy.data.materials.new("Object glass")
glass.use_nodes = True
obj.data.materials.append(glass)
window_faces = [k for faces in groups.values() for k in faces]
for k in window_faces:
    obj.data.polygons[k].material_index = 1
obj.active_material_index = 1
for o in bpy.context.selected_objects:
    o.select_set(False)
obj.select_set(True)
bpy.context.view_layer.objects.active = obj
check(bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT") == {"FINISHED"}, "assigned in Object Mode")
for name, faces in groups.items():
    one_interior(obj, faces, f"object mode {name}")
check(all(Vector(uv) == Vector(JUNK) for _, uv in corners_of(obj, [wall])), "object mode: wall UVs untouched")

blender_addon.unregister()
print("PASS: window fit")
