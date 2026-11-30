# SPDX-License-Identifier: GPL-3.0-or-later
"""Bobbin Mill development test world (V1.2): a controlled, Blender-authored benchmark scene.

Built from original geometry by "Create Dev Test World" so it can be edited, re-published and compared across
versions (docs/v1.2/DEV_TEST_WORLD.md). Authoring frame: +X east, +Y north, +Z up, metres. Everything is
ordinary WorldBuilder content (mesh placements with library materials, a water body, a spawn and a vehicle),
so it exercises the normal publish path; nothing here is special-cased by the compiler or the runtime.
"""
import math

import bmesh
import bpy
from mathutils import Vector

from .common import new_uuid
from .identity import ASSET, PLACEMENT

COLLECTION_ID = "bobbin_collection_id"
FEATURE_ID = "bobbin_feature_id"

# Layout constants (also used by tests and docs/v1.2/DEV_TEST_WORLD.md).
HALF = 100.0                    # terrain spans -100..100 m in X and Y
GRID = 2.0                      # terrain vertex spacing
ROAD_Z = 0.02                   # road surfaces sit 2 cm above graded terrain
MAIN_ROAD_HALF = 4.0            # main road: y in [-4, 4], x in [-100, 100]
PAVEMENT = (4.0, 6.0)           # pavement band |y| in [4, 6], top at KERB_H
KERB_H = 0.15
RAMP_X = (36.0, 44.0)           # ramp road corridor
RAMP_Y = (6.0, 66.0)            # rises at RAMP_GRADE from the main road to the plateau
RAMP_GRADE = 0.08
PLATEAU = (20.0, 80.0, 66.0, 98.0)  # x0, x1, y0, y1
PLATEAU_Z = (RAMP_Y[1] - RAMP_Y[0]) * RAMP_GRADE   # 4.8 m
EMBANKMENT = 0.5                # earthwork side slope (1:2)
POND_INNER = (-62.0, -38.0, -48.0, -32.0)          # flat bed rectangle
POND_BED = -2.0
POND_SLOPES = (0.8, 0.25, 0.8, 0.8)                # rise per metre: west, east (beach), south, north
WATER_Z = -0.3
SOUTH_ROAD_X = (-3.0, 3.0)      # north-south road from the main road to the south edge
RAVINE_Y = (-89.0, -81.0)       # ravine bed band, 4 m deep, 1:1 sides
RAVINE_DEPTH = 4.0
BRIDGE_Y = (-94.0, -76.0)
PAD = (30.0, 90.0, -60.0, -20.0)  # vehicle handling pad
BUILDING = (-30.0, -18.0, 14.0, 24.0)  # x0, x1, y0, y1; one storey + flat roof with parapet
STOREY_H = 3.2
WALL_T = 0.3
SPAWN = (-6.0, -5.0, KERB_H)
VEHICLE = (6.0, -2.0, ROAD_Z)
VEHICLE_2 = (36.0, -50.0, ROAD_Z)   # parked on the handling pad, facing north


# ---- terrain height: the roads and platforms shape the ground, not the other way round ----------------------
def _outside(v, lo, hi):
    return max(0.0, lo - v, v - hi)


def ramp_z(y):
    return min(PLATEAU_Z, max(0.0, (y - RAMP_Y[0]) * RAMP_GRADE))


def pond_bed(x, y):
    x0, x1, y0, y1 = POND_INNER
    w, e, s, n = POND_SLOPES
    rise = max(max(0.0, x0 - x) * w, max(0.0, x - x1) * e, max(0.0, y0 - y) * s, max(0.0, y - y1) * n)
    return POND_BED + rise


def ravine_bed(y):
    return -RAVINE_DEPTH + _outside(y, *RAVINE_Y) * 1.0


def terrain_z(x, y):
    """Graded ground: flat datum, the plateau and ramp with 1:2 embankments, the pond basin, the ravine.
    Under road corridors the ground is the road surface minus ROAD_Z (no terrain poking through roads)."""
    z = 0.0
    px0, px1, py0, py1 = PLATEAU
    d_plateau = math.hypot(_outside(x, px0, px1), _outside(y, py0, py1))
    z = max(z, PLATEAU_Z - d_plateau * EMBANKMENT)
    if y <= RAMP_Y[1] + 1e-9:
        z = max(z, ramp_z(y) - _outside(x, *RAMP_X) * EMBANKMENT)
    z = min(z, pond_bed(x, y))
    z = min(z, ravine_bed(y))  # the ravine crosses the whole map; the south road bridges it
    return z


def water_outline():
    """Rectangle where the pond bed is below the water surface (corners, counter-clockwise)."""
    x0, x1, y0, y1 = POND_INNER
    w, e, s, n = POND_SLOPES
    d = WATER_Z - POND_BED
    return [(x0 - d / w, y0 - d / s), (x1 + d / e, y0 - d / s), (x1 + d / e, y1 + d / n), (x0 - d / w, y1 + d / n)]


# ---- mesh helpers ------------------------------------------------------------------------------------------
def _uv_box(bm, scale):
    """World-aligned box-projected UVs (1 texture repeat per `scale` metres)."""
    uv = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        axis = max(range(3), key=lambda k: abs(n[k]))
        a, b = [(1, 2), (0, 2), (0, 1)][axis]
        for loop in face.loops:
            co = loop.vert.co
            loop[uv].uv = (co[a] / scale, co[b] / scale)


def _object(collection, name, bm, location, material, collision="mesh", uv_scale=2.0, origin_world=True):
    if origin_world:  # vertices given in world space: move them to be relative to `location`
        for v in bm.verts:
            v.co -= Vector(location)
    bm.normal_update()
    _uv_box(bm, uv_scale)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    mesh.bobbin.collision = collision
    mesh[ASSET] = new_uuid()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj[PLACEMENT] = new_uuid()
    collection.objects.link(obj)
    return obj


def _box_bm(x0, x1, y0, y1, z0, z1):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z)) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    for f in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)):
        bm.faces.new([vs[i] for i in f])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def box(collection, name, x0, x1, y0, y1, z0, z1, material, collision="box", uv_scale=2.0):
    centre = (0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1))
    return _object(collection, name, _box_bm(x0, x1, y0, y1, z0, z1), centre, material, collision, uv_scale)


def strip(collection, name, x0, x1, y0, y1, z_of, step, material, thickness=0.3, along="y", uv_scale=4.0):
    """Road-like slab whose top follows z_of(t) along X or Y, subdivided every `step` metres."""
    bm = bmesh.new()
    t0, t1 = (y0, y1) if along == "y" else (x0, x1)
    n = max(1, int(math.ceil((t1 - t0) / step)))
    ts = [t0 + (t1 - t0) * k / n for k in range(n + 1)]
    rows = []
    for t in ts:
        z = z_of(t)
        if along == "y":
            pts = [(x0, t, z), (x1, t, z), (x1, t, z - thickness), (x0, t, z - thickness)]
        else:
            pts = [(t, y1, z), (t, y0, z), (t, y0, z - thickness), (t, y1, z - thickness)]
        rows.append([bm.verts.new(p) for p in pts])
    for a, b in zip(rows, rows[1:]):
        for k in range(4):
            bm.faces.new([a[k], a[(k + 1) % 4], b[(k + 1) % 4], b[k]])
    bm.faces.new(list(reversed(rows[0])))
    bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    c = (0.5 * (x0 + x1), 0.5 * (y0 + y1), z_of(0.5 * (t0 + t1)))
    return _object(collection, name, bm, c, material, "mesh", uv_scale)


def terrain(collection, name, material, x0=-HALF, x1=HALF, y0=-HALF, y1=HALF, step=GRID):
    bm = bmesh.new()
    nx, ny = int(round((x1 - x0) / step)), int(round((y1 - y0) / step))
    grid = [[bm.verts.new((x0 + i * step, y0 + j * step, terrain_z(x0 + i * step, y0 + j * step))) for i in range(nx + 1)]
            for j in range(ny + 1)]
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    return _object(collection, name, bm, (0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.0), material, "mesh", 4.0)


def wall(collection, name, axis, fixed, lo, hi, z0, z1, openings, material, glass=None):
    """Straight wall WALL_T thick along `axis` ('x' or 'y') at the fixed coordinate, from lo to hi, split
    around rectangular openings [(a, b, zb, zt, glazed)]. Returns the created objects."""
    out = []
    t = WALL_T / 2

    def piece(a, b, za, zb, mat, suffix, thin=False):
        if b - a < 1e-3 or zb - za < 1e-3:
            return
        tt = 0.02 if thin else t
        if axis == "x":
            out.append(box(collection, f"{name} {suffix}", a, b, fixed - tt, fixed + tt, za, zb, mat))
        else:
            out.append(box(collection, f"{name} {suffix}", fixed - tt, fixed + tt, a, b, za, zb, mat))

    cursor = lo
    for k, (a, b, zb, zt, glazed) in enumerate(sorted(openings)):
        piece(cursor, a, z0, z1, material, f"pier {k}")
        piece(a, b, z0, zb, material, f"sill {k}")
        piece(a, b, zt, z1, material, f"lintel {k}")
        if glazed and glass is not None:
            piece(a, b, zb, zt, glass, f"glass {k}", thin=True)
        cursor = b
    piece(cursor, hi, z0, z1, material, "end")
    return out


# ---- the scene ---------------------------------------------------------------------------------------------
def build(context, engine_dir, ensure_material, collection_name="Dev Test World"):
    """Create the dev test world in a new world collection. `ensure_material(name, engine_dir)` returns a
    Blender material bound to a starter-library material. Returns a summary dict."""
    scene = context.scene
    if collection_name in bpy.data.collections:
        raise ValueError(f"a collection named '{collection_name}' already exists; delete or rename it first")
    col = bpy.data.collections.new(collection_name)
    col[COLLECTION_ID] = new_uuid()
    scene.collection.children.link(col)
    M = {n: ensure_material(n, engine_dir) for n in ("grass", "asphalt", "pavement", "concrete", "brick", "slate",
                                                     "glass", "wood", "metal", "water_edge", "stone")}

    terrain(col, "terrain", M["grass"])
    # Main road with kerbed pavements (kerb faces are the pavement slab edges).
    strip(col, "main road", -HALF, HALF, -MAIN_ROAD_HALF, MAIN_ROAD_HALF, lambda t: ROAD_Z, 4.0, M["asphalt"], along="x")
    for side, (a, b) in (("south", (-PAVEMENT[1], -PAVEMENT[0])), ("north", (PAVEMENT[0], PAVEMENT[1]))):
        # gap in the north pavement where the ramp road joins, so cars drive straight up
        spans = [(-HALF, HALF)] if side == "south" else [(-HALF, RAMP_X[0]), (RAMP_X[1], HALF)]
        if side == "south":
            spans = [(-HALF, SOUTH_ROAD_X[0]), (SOUTH_ROAD_X[1], HALF)]
        for k, (x0, x1) in enumerate(spans):
            box(col, f"pavement {side} {k}", x0, x1, a, b, -0.1, KERB_H, M["pavement"], "box", 2.0)
    # Ramp road (8 %) up to the plateau, with a car park slab on the plateau.
    strip(col, "ramp road", RAMP_X[0], RAMP_X[1], MAIN_ROAD_HALF, RAMP_Y[1], lambda y: ramp_z(y) + ROAD_Z, 2.0, M["asphalt"])
    strip(col, "plateau car park", 26.0, 74.0, RAMP_Y[1], 92.0, lambda t: PLATEAU_Z + ROAD_Z, 4.0, M["asphalt"], along="x")
    # South road and bridge over the ravine.
    strip(col, "south road north", SOUTH_ROAD_X[0], SOUTH_ROAD_X[1], BRIDGE_Y[1], -MAIN_ROAD_HALF, lambda t: ROAD_Z, 4.0, M["asphalt"])
    strip(col, "south road south", SOUTH_ROAD_X[0], SOUTH_ROAD_X[1], -HALF, BRIDGE_Y[0], lambda t: ROAD_Z, 4.0, M["asphalt"])
    box(col, "bridge deck", SOUTH_ROAD_X[0] - 0.5, SOUTH_ROAD_X[1] + 0.5, BRIDGE_Y[0], BRIDGE_Y[1], -0.6, ROAD_Z, M["concrete"], "box")
    for side, x in (("west", SOUTH_ROAD_X[0] - 0.5), ("east", SOUTH_ROAD_X[1] + 0.5)):
        box(col, f"bridge parapet {side}", x - 0.15, x + 0.15, BRIDGE_Y[0], BRIDGE_Y[1], ROAD_Z, 1.05, M["concrete"], "box")
    for k, y in enumerate((RAVINE_Y[0] + 1.0, RAVINE_Y[1] - 1.0)):
        box(col, f"bridge pier {k}", -1.0, 1.0, y - 0.6, y + 0.6, -RAVINE_DEPTH - 0.2, -0.6, M["concrete"], "box")
    # Vehicle handling pad with slalom markers (no collision: drive through them, not into posts).
    strip(col, "handling pad", PAD[0], PAD[1], PAD[2], PAD[3], lambda t: ROAD_Z, 4.0, M["asphalt"], along="x")
    for k, x in enumerate(range(40, 84, 8)):
        box(col, f"slalom marker {k}", x - 0.2, x + 0.2, -40.2, -39.8, ROAD_Z, 0.7, M["metal"], "none", 1.0)
    # Pond banks: stone edging on the steep north side.
    box(col, "pond edging", POND_INNER[0] - 2.0, POND_INNER[1], POND_INNER[3] + 2.0, POND_INNER[3] + 2.6, -0.3, 0.08, M["stone"], "box")
    # Reference building: brick, one storey, glazed windows, a door opening, interior partition with a
    # doorway, flat roof with a parapet, and an external staircase to the roof.
    bx0, bx1, by0, by1 = BUILDING
    H = STOREY_H
    box(col, "building floor", bx0, bx1, by0, by1, -0.2, 0.15, M["concrete"], "box")
    walls = []
    walls += wall(col, "south wall", "x", by0 + WALL_T / 2, bx0, bx1, 0.15, H,
                  [(bx0 + 2.0, bx0 + 4.0, 1.0, 2.4, True), (bx0 + 5.4, bx0 + 6.6, 0.15, 2.35, False),
                   (bx0 + 8.0, bx0 + 10.0, 1.0, 2.4, True)], M["brick"], M["glass"])
    walls += wall(col, "north wall", "x", by1 - WALL_T / 2, bx0, bx1, 0.15, H,
                  [(bx0 + 2.0, bx0 + 4.0, 1.0, 2.4, True), (bx0 + 8.0, bx0 + 10.0, 1.0, 2.4, True)], M["brick"], M["glass"])
    walls += wall(col, "west wall", "y", bx0 + WALL_T / 2, by0 + WALL_T, by1 - WALL_T, 0.15, H,
                  [(by0 + 4.0, by0 + 6.0, 1.0, 2.4, True)], M["brick"], M["glass"])
    walls += wall(col, "east wall", "y", bx1 - WALL_T / 2, by0 + WALL_T, by1 - WALL_T, 0.15, H, [], M["brick"])
    walls += wall(col, "partition", "y", bx0 + 7.0, by0 + WALL_T, by1 - WALL_T, 0.15, H - 0.2,
                  [(by0 + 4.0, by0 + 5.0, 0.15, 2.2, False)], M["wood"])
    box(col, "roof", bx0 - 0.2, bx1 + 0.2, by0 - 0.2, by1 + 0.2, H, H + 0.25, M["slate"], "box")
    for name, (x0, x1, y0, y1) in (("parapet south", (bx0 - 0.2, bx1 + 0.2, by0 - 0.2, by0 + 0.05)),
                                   ("parapet north", (bx0 - 0.2, bx1 + 0.2, by1 - 0.05, by1 + 0.2)),
                                   ("parapet west", (bx0 - 0.2, bx0 + 0.05, by0 + 0.05, by1 - 0.05))):
        box(col, name, x0, x1, y0, y1, H + 0.25, H + 1.0, M["brick"], "box")
    # East-side staircase to the roof: 0.18 m risers, 0.3 m treads, running north.
    rise, tread = 0.18, 0.3
    steps = int(math.ceil((H + 0.25) / rise))
    for k in range(steps):
        z1 = min(H + 0.25, (k + 1) * rise)
        box(col, f"stair step {k:02d}", bx1 + 0.2, bx1 + 1.4, by0 + k * tread, by0 + (k + 1) * tread, 0.0, z1, M["concrete"], "box")
    box(col, "stair landing", bx1 + 0.2, bx1 + 1.4, by0 + steps * tread, by0 + steps * tread + 1.2, 0.0, H + 0.25, M["concrete"], "box")
    for k, (x, y) in enumerate(((bx0 - 2.0, by0 - 2.5), (bx0 - 0.8, by0 - 2.6), (bx0 - 1.4, by0 - 1.5))):
        box(col, f"crate {k}", x - 0.4, x + 0.4, y - 0.4, y + 0.4, 0.0, 0.8, M["wood"], "box", 1.0)

    # Water body: a flat sheet at the water surface over the pond, with exits on the steep side.
    outline = water_outline()
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, WATER_Z)) for x, y in outline]
    bm.faces.new(vs)
    cx, cy = sum(p[0] for p in outline) / 4, sum(p[1] for p in outline) / 4
    for v in bm.verts:
        v.co -= Vector((cx, cy, WATER_Z))
    mesh = bpy.data.meshes.new("pond water")
    bm.to_mesh(mesh)
    bm.free()
    water = bpy.data.objects.new("pond water", mesh)
    water.location = (cx, cy, WATER_Z)
    water.bobbin.role = "WATER"
    water.bobbin.water_depth = WATER_Z - POND_BED
    water[FEATURE_ID] = new_uuid()
    col.objects.link(water)
    for k, (x, y, z) in enumerate(((-50.0, POND_INNER[3] + 2.9, 0.08), (-56.0, POND_INNER[3] + 2.9, 0.08))):
        ex = bpy.data.objects.new(f"pond exit {k}", None)
        ex.empty_display_type = "SINGLE_ARROW"
        ex.bobbin.role = "WATER_EXIT"
        ex.parent = water  # the water sheet has no rotation or scale: local = world - water origin
        ex.location = (x - cx, y - cy, z - WATER_Z)
        col.objects.link(ex)

    spawn = bpy.data.objects.new("player spawn", None)
    spawn.empty_display_type = "SINGLE_ARROW"
    spawn.location = SPAWN
    spawn.bobbin.role = "SPAWN"
    spawn[FEATURE_ID] = new_uuid()
    col.objects.link(spawn)
    car = bpy.data.objects.new("vehicle hatchback", None)
    car.empty_display_type = "ARROWS"
    car.empty_display_size = 2.0
    car.location = VEHICLE
    car.rotation_euler = (0.0, 0.0, -math.pi / 2)  # +Y axis points east
    car.bobbin.role = "VEHICLE"
    car.bobbin.vehicle_definition = "hatchback"
    car[FEATURE_ID] = new_uuid()
    col.objects.link(car)
    # A second, parked car on the handling pad (worlds hold any number of vehicles).
    car2 = bpy.data.objects.new("vehicle hatchback (pad)", None)
    car2.empty_display_type = "ARROWS"
    car2.empty_display_size = 2.0
    car2.location = VEHICLE_2
    car2.bobbin.role = "VEHICLE"
    car2.bobbin.vehicle_definition = "hatchback"
    car2[FEATURE_ID] = new_uuid()
    col.objects.link(car2)
    context.view_layer.update()
    placements = sum(1 for o in col.objects if o.type == "MESH" and o.bobbin.role == "NONE")
    return {"collection": col.name, "placements": placements, "objects": len(col.objects)}
