"""Shared Blender fixture: a 14 x 10 x 12 m building with UV-mapped front windows and world-grid side bands, and
the Window material assignment helper (used by blender_window_material.py and blender_building_workflow.py).
Needs the WorldBuilder add-on registered."""
import bmesh
import bpy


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
    r = bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT", style="drawn", interior=interior, mapping=mapping)
    bpy.ops.object.mode_set(mode="OBJECT")
    assert r == {"FINISHED"}, r
