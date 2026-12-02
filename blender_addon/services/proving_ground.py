# SPDX-License-Identifier: GPL-3.0-or-later
"""Infrastructure proving ground (V1.4 brief §26): a small controlled world for developing and approving modular
infrastructure - not another city.

Bays on a 70 m grid, each with its test content, a label, a 1.75 m person and a 4.2 m car for scale (reference
objects, never published) and five fixed comparison cameras: close-up, eye height (1.7 m), vehicle camera
(1.3 m, behind), elevated overview, distant LOD (150 m). Every camera has the matching engine arguments
(--camera X Y Z YAW PITCH in runtime axes) so Blender and engine views can be compared.

Road bays are built with the road system (Road From Curve; V1.4 Cross-Section Change for the transitions);
railway, turnout, viaduct and canal bays with the V1.4 Phase D tools (Railway From Curve, Add Turnout, Viaduct
From Alignment, Canal Wall From Curve - the canal bays on their own finer terrain tiles, which the tool cuts and
grades). Bridge bays are built with Bridge From Alignment (steel lattice, concrete over a road, steel plate girder over a
canal with walls on both banks). The kerb bay carries HB2 profile placeholders that the user replaces with
registered assets (Replace Selected). Bays whose system does not exist yet are labelled
PENDING - never faked.
"""
import json
import math

import bpy
from mathutils import Matrix, Vector

from .identity import ASSET, PLACEMENT
from .common import new_uuid

COLLECTION = "Proving Ground"
REF_COLLECTION = "Proving Ground reference"
CAM_COLLECTION = "Proving Ground cameras"
BAY = 70.0
GROUND = (-35.0, -35.0, 6 * BAY - 35.0, 4 * BAY - 35.0)
TIME_OF_DAY = 14.0

# (key, title, column, row, kind, status)
BAYS = [
    ("road_narrow", "Narrow road 4.8 m", 0, 0, "road", "built"),
    ("road_wide", "Wider road 7.3 m", 1, 0, "road", "built"),
    ("road_transition", "Width transition 4.8 -> 7.3 m", 2, 0, "road", "built"),
    ("road_camber", "Road camber 4 %", 3, 0, "road", "built"),
    ("road_curved", "Curved road", 4, 0, "road", "built"),
    ("junction_t", "Unequal-width T-junction", 5, 0, "road", "built"),
    ("junction_cross", "Crossroads", 0, 1, "road", "built"),
    ("roundabout", "Roundabout", 1, 1, "road", "built"),
    ("dropped_kerb", "Dropped kerbs", 2, 1, "road", "built"),
    ("crossing", "Zebra crossing", 3, 1, "road", "built"),
    ("kerb_transition", "Pavement and kerb transitions", 4, 1, "road", "built"),
    ("rail_straight", "Straight railway", 5, 1, "rail", "built"),
    ("rail_curved", "Curved railway (R 300 m)", 0, 2, "rail", "built"),
    ("rail_double", "Double-track railway", 1, 2, "rail", "built"),
    ("turnout", "Turnout", 2, 2, "rail", "built"),
    ("crossover", "Crossover", 3, 2, "rail", "built"),
    ("viaduct_brick", "Brick viaduct", 4, 2, "structure", "built"),
    ("bridge_steel", "Steel lattice bridge", 5, 2, "structure", "built"),
    ("bridge_over_road", "Concrete bridge over road", 0, 3, "structure", "built"),
    ("bridge_over_canal", "Steel girder bridge over canal", 1, 3, "structure", "built"),
    ("canal_wall", "Canal retaining wall", 2, 3, "canal", "built"),
    ("towpath", "Towpath", 3, 3, "canal", "built"),
    ("terrain_grading", "Terrain grading (cut and fill)", 4, 3, "terrain", "built"),
]
CAMERAS = (("closeup", 4.0, 1.2, -12.0), ("eye", 9.0, 1.7, -3.0), ("vehicle", 12.0, 1.3, -4.0),
           ("overview", 35.0, 25.0, -35.0), ("distant", 150.0, 30.0, -10.0))


def bay_origin(col, row):
    return Vector((col * BAY, row * BAY, 0.0))


def runtime_camera(location, direction):
    """Engine --camera arguments for a Blender camera at `location` looking along `direction` (Blender axes):
    runtime position (x, z, -y); yaw 0 looks north, +90 west; pitch up."""
    d = direction.normalized()
    yaw = math.degrees(math.atan2(-d.x, d.y))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, d.z))))
    return [round(location.x, 3), round(location.z, 3), round(-location.y, 3), round(yaw, 2), round(pitch, 2)]


def _coll(scene, name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    holder = parent or scene.collection
    if c.name not in holder.children:
        holder.children.link(c)
    return c


def _reference(obj, coll):
    obj.bobbin.role = "REFERENCE"
    obj.hide_select = True
    coll.objects.link(obj)
    return obj


def _box(name, size, location, coll, material=None, reference=True):
    sx, sy, sz = size
    v = [(x, y, z) for z in (0.0, sz) for y in (-sy / 2, sy / 2) for x in (-sx / 2, sx / 2)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(v, [], f)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    if material:
        mesh.materials.append(material)
    if reference:
        return _reference(obj, coll)
    coll.objects.link(obj)
    return obj


def _curve(name, points, coll, cyclic=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, co in zip(sp.points, points):
        p.co = (*co, 1.0)
    sp.use_cyclic_u = cyclic
    obj = bpy.data.objects.new(name, cu)
    coll.objects.link(obj)
    return obj


def _label(text, location, coll, size=2.0):
    cu = bpy.data.curves.new("label", "FONT")
    cu.body = text
    cu.size = size
    obj = bpy.data.objects.new(f"LABEL {text[:30]}", cu)
    obj.location = location
    return _reference(obj, coll)


def _ground_uvs(mesh, metres=4.0):
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        co = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (co.x / metres, co.y / metres)


def _identify(obj):
    obj[PLACEMENT] = new_uuid()
    if obj.type == "MESH" and ASSET not in obj.data:
        obj.data[ASSET] = new_uuid()


def _road(context, coll, name, points, **params):
    """A real V1.3 road from a curve (Road From Curve), built in `coll`."""
    obj = _curve(name, points, coll)
    for o in context.view_layer.objects:
        o.select_set(o == obj)
    context.view_layer.objects.active = obj
    r = bpy.ops.bobbin.road_from_curve(furniture=False, **params)
    if r != {"FINISHED"}:
        raise RuntimeError(f"road {name}: {r}")
    return obj


def _run(context, active, selected, op, **kw):
    """Run a WorldBuilder operator with `active` active and `selected` selected; raise with the result if it fails."""
    for o in context.view_layer.objects:
        o.select_set(o in selected or o == active)
    context.view_layer.objects.active = active
    r = op(**kw)
    if r != {"FINISHED"}:
        raise RuntimeError(f"{active.name}: {r}")


def _along(line, s0, s1, step):
    """[(point, direction)] every `step` metres from s0 to s1 along a polyline."""
    pts = [Vector(p) for p in line]
    out, acc, k, s = [], 0.0, 0, s0
    while s <= s1:
        while k < len(pts) - 2 and acc + (pts[k + 1] - pts[k]).length < s:
            acc += (pts[k + 1] - pts[k]).length
            k += 1
        seg = pts[k + 1] - pts[k]
        t = min(1.0, max(0.0, (s - acc) / (seg.length or 1.0)))
        out.append((pts[k] + seg * t, seg.normalized()))
        s += step
    return out


def _collect_new(before):
    return [o for o in bpy.data.objects if o.name not in before]


def _tile(coll, key, o, grass, step=2.0):
    """A finer terrain tile covering one bay (for tools that cut and grade terrain)."""
    n = int(BAY / step)
    x0, y0 = o.x - BAY / 2, o.y - BAY / 2
    mesh = bpy.data.meshes.new(f"proving ground terrain {key}")
    mesh.from_pydata([(x0 + i * step, y0 + j * step, 0.0) for j in range(n + 1) for i in range(n + 1)], [],
                     [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i)
                      for j in range(n) for i in range(n)])
    mesh.materials.append(grass)
    _ground_uvs(mesh)
    obj = bpy.data.objects.new(f"proving ground terrain {key}", mesh)
    obj.location.z = -0.05
    coll.objects.link(obj)
    _identify(obj)
    return obj


def _template_placeholder(context, coll, profile, location, rotation_z=0.0, length=None):
    from ..operators import infrastructure as infra
    root = infra.build_template(context, profile, length=length)
    tcoll = root.users_collection[0]
    keep = [root] + [c for c in root.children if c.name.startswith("CONN_")]
    for o in list(tcoll.all_objects):
        if o not in keep:
            data = o.data
            bpy.data.objects.remove(o)
            if data is not None and getattr(data, "users", 1) == 0:
                (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.curves).remove(data)
    for o in keep:
        tcoll.objects.unlink(o)
        coll.objects.link(o)
    bpy.data.collections.remove(tcoll)
    root.matrix_world = Matrix.Translation(location) @ Matrix.Rotation(rotation_z, 4, "Z")
    root["bobbin_proving_placeholder"] = profile["id"]
    _identify(root)
    return root


def _repeat(coll, src, start, direction, step, count):
    d = Vector(direction).normalized()
    yaw = math.atan2(-d.x, d.y)
    out = []
    for k in range(count):
        o = src.copy()
        o.matrix_world = Matrix.Translation(Vector(start) + d * (k * step)) @ Matrix.Rotation(yaw, 4, "Z")
        o[PLACEMENT] = new_uuid()
        coll.objects.link(o)
        out.append(o)
    return out


def build(context, engine_dir, ensure_material):
    """Build the proving ground into new collections. Returns a summary dict (also stored as the
    'proving_ground.json' text datablock)."""
    from ..operators import infrastructure as infra
    if bpy.data.collections.get(COLLECTION) is not None:
        raise ValueError("a Proving Ground already exists in this file")
    scene = context.scene
    coll = _coll(scene, COLLECTION)
    ref = _coll(scene, REF_COLLECTION)
    cams = _coll(scene, CAM_COLLECTION)
    profiles = infra.profiles()
    grass = ensure_material("grass", engine_dir)
    fine = {(col, row) for key, _, col, row, kind, _ in BAYS
            if kind == "canal" or key in ("bridge_over_canal", "terrain_grading")}
    gv, gf = [], []
    for row in range(4):
        for col in range(6):
            if (col, row) in fine:
                continue                            # these bays get their own finer tile (_tile)
            cx, cy = col * BAY, row * BAY
            k = len(gv)
            gv += [(cx - BAY / 2, cy - BAY / 2, 0), (cx + BAY / 2, cy - BAY / 2, 0), (cx + BAY / 2, cy + BAY / 2, 0),
                   (cx - BAY / 2, cy + BAY / 2, 0)]
            gf.append((k, k + 1, k + 2, k + 3))
    ground = bpy.data.meshes.new("proving ground terrain")
    ground.from_pydata(gv, [], gf)
    ground.materials.append(grass)
    _ground_uvs(ground)
    gobj = bpy.data.objects.new("proving ground terrain", ground)
    gobj.location.z = -0.05
    coll.objects.link(gobj)
    _identify(gobj)
    sun = bpy.data.objects.new("Proving sun", bpy.data.lights.new("Proving sun", "SUN"))
    sun.rotation_euler = (math.radians(45), 0, math.radians(30))
    _reference(sun, ref)
    person = profiles.get("scale.humanoid")
    bays = []
    for key, title, col, row, kind, status in BAYS:
        o = bay_origin(col, row)
        _label(f"{title}\n[{status.upper()}]", o + Vector((-30, 28, 0.1)), ref, 2.2)
        _box(f"scale person {key}", (0.45, 0.25, 1.75), o + Vector((-6, -6, 0)), ref)
        _box(f"scale car {key}", (1.8, 4.2, 1.5), o + Vector((-10, -6, 0)), ref)
        content = []
        if key == "road_narrow":
            content.append(_road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="narrow_urban"))
        elif key == "road_wide":
            content.append(_road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="main"))
        elif key == "road_camber":
            content.append(_road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="residential",
                                 crossfall=4.0))
        elif key == "road_curved":
            pts = [(o.x - 20 + 40 * math.sin(a) * 0.6, o.y - 20 + 40 * (1 - math.cos(a)) * 0.6, 0)
                   for a in [k * math.pi / 2 / 16 for k in range(17)]]
            content.append(_road(context, coll, f"PG {key}", pts, preset="residential"))
        elif key == "junction_t":
            content.append(_road(context, coll, f"PG {key} main", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="main"))
            content.append(_road(context, coll, f"PG {key} side", [(o.x, o.y + 0.5, 0), (o.x, o.y + 25, 0)], preset="narrow_urban"))
        elif key == "junction_cross":
            content.append(_road(context, coll, f"PG {key} ew", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="residential"))
            content.append(_road(context, coll, f"PG {key} ns", [(o.x, o.y - 25, 0), (o.x, o.y + 25, 0)], preset="residential"))
        elif key == "roundabout":                     # V1.4 Roundabout: approaches from the west and the south
            west = _road(context, coll, f"PG {key} west", [(o.x - 34, o.y, 0), (o.x, o.y, 0)], preset="residential")
            south = _road(context, coll, f"PG {key} south", [(o.x, o.y - 34, 0), (o.x, o.y, 0)], preset="residential")
            context.scene.cursor.location = (o.x, o.y, 0.0)
            before = {x.name for x in bpy.data.objects}
            _run(context, west, [west, south], bpy.ops.bobbin.roundabout, diameter=32.0, width=7.5)
            content += [west, south] + _collect_new(before)
        elif key == "dropped_kerb":                   # vehicle crossovers (left) and a pedestrian dropped kerb (both)
            rd = _road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="residential")
            _run(context, rd, [rd], bpy.ops.bobbin.road_dropped_kerb, side="left", start=12.0, end=16.0)
            _run(context, rd, [rd], bpy.ops.bobbin.road_dropped_kerb, side="both", start=32.0, end=35.0, tactile=True)
            content.append(rd)
        elif key == "crossing":                       # zebra crossing in the middle of a main road
            rd = _road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="main")
            _run(context, rd, [rd], bpy.ops.bobbin.road_crossing, at=25.0, width=3.2)
            content.append(rd)
        elif key == "road_transition":                # V1.4 Cross-Section Change: 4.8 m widening to 7.3 m
            rd = _road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="narrow_urban")
            _run(context, rd, [rd], bpy.ops.bobbin.road_section, station=15.0, taper=15.0, width=7.3,
                 pavement_left=2.0, pavement_right=2.0, kerb=0.125, lanes=2)
            content.append(rd)
        elif key == "kerb_transition":                # pavement widening on one side; HB2 kerb placeholders on the
            rd = _road(context, coll, f"PG {key}", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="residential")
            _run(context, rd, [rd], bpy.ops.bobbin.road_section, station=10.0, taper=12.0, width=6.5,
                 pavement_left=3.5, pavement_right=2.0, kerb=0.125, lanes=2)
            from . import roads as RS                 # tapering kerb line (placed at their own size, never scaled)
            params = json.loads(rd["bobbin_road_params"])
            line = RS.edge_line(RS.road_points([tuple(p.co[:3]) for p in rd.data.splines[0].points], params),
                                params, -1)
            kerb = _template_placeholder(context, coll, profiles["kerb.hb2"], Vector(line[0]), -math.pi / 2)
            content += [rd, kerb]
            for a, d in _along(line, 3.0, 30.0, profiles["kerb.hb2"].get("spacing_m") or 0.915):
                c = kerb.copy()
                c.matrix_world = Matrix.Translation(a) @ Matrix.Rotation(math.atan2(-d.x, d.y), 4, "Z")
                c[PLACEMENT] = new_uuid()
                coll.objects.link(c)
                content.append(c)
        elif key == "crossover":                      # V1.4 Add Crossover between two parallel tracks
            before = {x.name for x in bpy.data.objects}
            tr = []
            for x in (-1.7, 1.7):
                c = _curve(f"PG {key} {x:+.1f}", [(o.x + x, o.y - 30, 0.0), (o.x + x, o.y + 30, 0.0)], coll)
                _run(context, c, [c], bpy.ops.bobbin.railway_from_curve, tracks=1, rail_profile="railway.rail_60e2")
                tr.append(c)
            _run(context, tr[0], tr, bpy.ops.bobbin.railway_crossover, at=1.0)
            content += _collect_new(before)
        elif kind == "rail" and status == "built":    # V1.4 Railway From Curve (and Add Turnout)
            tracks = 2 if key == "rail_double" else 1
            if key == "rail_curved":
                R = 300.0
                pts = [(o.x - 25 + R * math.sin(a), o.y + R * (1 - math.cos(a)), 0.0)
                       for a in [k * (50.0 / R) / 20 for k in range(21)]]
            else:
                pts = [(o.x - 25, o.y, 0.0), (o.x + 25, o.y, 0.0)]
            align = _curve(f"PG {key} alignment", pts, coll)
            before = {x.name for x in bpy.data.objects}
            _run(context, align, [align], bpy.ops.bobbin.railway_from_curve, tracks=tracks,
                 rail_profile="railway.rail_60e2")
            if key == "turnout":
                _run(context, align, [align], bpy.ops.bobbin.railway_turnout, at=5.0, hand="left", branch=12.0)
            content += [align] + _collect_new(before)
        elif key == "viaduct_brick":                  # V1.4 Viaduct From Alignment over three 9.144 m spans
            align = _curve(f"PG {key} alignment", [(o.x - 18, o.y, 9.0), (o.x + 18, o.y, 9.0)], coll)
            before = {x.name for x in bpy.data.objects}
            _run(context, align, [align], bpy.ops.bobbin.viaduct, span=9.144, pier_width=2.0, deck_width=8.534,
                 arch="semicircular")
            content += [align] + _collect_new(before)
        elif key == "bridge_steel":                   # V1.4 Bridge From Alignment: steel lattice truss
            align = _curve(f"PG {key} alignment", [(o.x - 25, o.y, 6.0), (o.x + 25, o.y, 6.0)], coll)
            before = {x.name for x in bpy.data.objects}
            _run(context, align, [align], bpy.ops.bobbin.bridge, family="steel_lattice")
            content += [align] + _collect_new(before)
        elif key == "bridge_over_road":               # concrete road bridge over a main road
            rd = _road(context, coll, f"PG {key} road", [(o.x - 25, o.y, 0), (o.x + 25, o.y, 0)], preset="main")
            align = _curve(f"PG {key} alignment", [(o.x, o.y - 30, 7.0), (o.x, o.y + 30, 7.0)], coll)
            before = {x.name for x in bpy.data.objects}
            _run(context, align, [align, rd], bpy.ops.bobbin.bridge, family="concrete")
            content += [rd, align] + _collect_new(before)
        elif key == "bridge_over_canal":              # canal walls on both banks + a steel plate girder bridge
            tile = _tile(coll, key, o, grass)
            before = {x.name for x in bpy.data.objects}
            for x, side in ((6.0, "left"), (-6.0, "right")):
                bank = _curve(f"PG {key} bank {side}", [(o.x + x, o.y - 30 + 2 * k, 0.0) for k in range(31)], coll)
                _run(context, bank, [bank, tile], bpy.ops.bobbin.canal_wall, water_side=side, water_level=-0.6,
                     depth=1.5, towpath=2.0, blend=3.0, canal_half_width=6.0)
            align = _curve(f"PG {key} alignment", [(o.x - 25, o.y, 5.0), (o.x + 25, o.y, 5.0)], coll)
            _run(context, align, [align], bpy.ops.bobbin.bridge, family="steel_plate", exclusions="16-34")
            content += [tile] + _collect_new(before)
        elif kind == "canal":                         # V1.4 Canal Wall From Curve on the bay's own terrain tile
            tile = _tile(coll, key, o, grass)
            bank = _curve(f"PG {key} bank", [(o.x, o.y - 20 + 2 * k, 0.0) for k in range(21)], coll)
            before = {x.name for x in bpy.data.objects}
            _run(context, bank, [bank, tile], bpy.ops.bobbin.canal_wall, water_side="left", water_level=-0.6,
                 depth=1.5, towpath=3.0 if key == "towpath" else 2.0, blend=3.0, canal_half_width=8.0)
            content += [tile, bank] + _collect_new(before)
        elif key == "terrain_grading":                # a road across a side slope, terrain conformed (cut and fill)
            tile = _tile(coll, key, o, grass, step=1.0)
            for v in tile.data.vertices:                # 1 in 8 cross slope with a little roll, flat at the tile edges
                edge = min(BAY / 2 - abs(v.co.x - o.x), BAY / 2 - abs(v.co.y - o.y))
                w = min(1.0, max(0.0, edge / 12.0))
                w = w * w * (3 - 2 * w)
                v.co.z = w * (0.125 * (v.co.y - o.y) + 0.3 * math.sin((v.co.x - o.x) / 6.0))
            rd = _road(context, coll, f"PG {key}", [(o.x - 30, o.y, 0.0), (o.x + 30, o.y, 0.0)], preset="residential")
            _run(context, tile, [tile], bpy.ops.bobbin.conform_terrain)
            content += [tile, rd]
        cam_entries = []
        target = o + Vector((0, 0, 1.0))
        for name, dist, height, _ in CAMERAS:
            loc = o + Vector((dist * 0.6, -dist * 0.8, height))
            if name == "vehicle":
                loc = o + Vector((-dist, -1.5, height))
            if name == "closeup":
                loc = o + Vector((2.5, -3.0, height))
            direction = target - loc
            cam = bpy.data.objects.new(f"CAM {key} {name}", bpy.data.cameras.new(f"CAM {key} {name}"))
            cam.location = loc
            cam.rotation_mode = "QUATERNION"
            cam.rotation_quaternion = direction.to_track_quat("-Z", "Y")
            cam.data.lens = 35.0 if name != "distant" else 85.0
            _reference(cam, cams)
            cam_entries.append({"name": name, "blender": [round(v, 3) for v in loc],
                                "engine_camera": runtime_camera(loc, direction)})
        bays.append({"key": key, "title": title, "kind": kind, "status": status, "origin": [o.x, o.y],
                     "objects": [c.name for c in content], "cameras": cam_entries})
    summary = {"version": 1, "time_of_day": TIME_OF_DAY, "bay_m": BAY, "bays": bays,
               "statuses": {"built": "built with the WorldBuilder construction tools (roads, railways, viaducts, canal walls)",
                            "placeholder": "profile placeholders: replace with registered assets (Replace Selected)",
                            "pending": "the construction system is not implemented yet; empty bay"},
               "approval": "Automated checks validate dimensions, connections and materials only. Artistic "
                           "approval is the user's: nothing here is marked production-ready."}
    text = bpy.data.texts.get("proving_ground.json") or bpy.data.texts.new("proving_ground.json")
    text.clear()
    text.write(json.dumps(summary, indent=1))
    return summary


# ---- validation report --------------------------------------------------------------------------------------
def open_connectors(objs, tol=0.005):
    """[(object, connector name)] of connector empties that meet no opposite connector of another object."""
    import re
    ends = []
    for o in objs:
        for c in o.children:
            if c.type == "EMPTY" and c.name.startswith("CONN_"):
                m = c.matrix_world
                ends.append((o, re.sub(r"\.\d{3,}$", "", c.name)[5:], m.translation.copy(),
                             (m.to_3x3() @ Vector((0, 1, 0))).normalized()))
    out = []
    for o, name, p, f in ends:
        if not any(o2 is not o and (p - p2).length <= tol and f.dot(f2) < -0.99 for o2, _, p2, f2 in ends):
            out.append((o, name))
    return out


def validate(context, engine_dir):
    """Dimensional, material, collision and connection findings for the proving ground (and any registered
    infrastructure in the scene). Returns {"errors": [...], "warnings": [...], "summary": {...}}."""
    from ..operators import infrastructure as infra
    from . import infra_contract as IC
    from . import scene as scenesvc
    from . import materials as matlib
    coll = bpy.data.collections.get(COLLECTION)
    objs = list(coll.all_objects) if coll else list(context.scene.objects)
    names = set(matlib.library_names(engine_dir))
    errors, warnings = [], []
    checked = set()
    for o in objs:
        if o.type != "MESH" or o.bobbin.role == "REFERENCE":
            continue
        prob = scenesvc.scale_problem(o)
        if prob:
            errors.append(f"{o.name}: {prob}")
        for m in o.data.materials:
            if m is None or m.name in checked:
                continue
            checked.add(m.name)
            for p in scenesvc.validate_material(m, names):
                warnings.append(f"material {m.name}: {p}")
        if not o.data.materials:
            errors.append(f"{o.name}: no material")
        meta = o.get(infra.ASSET_PROP)
        if meta:
            asset = json.loads(meta)
            prof = infra.profiles().get(asset["profile"])
            if prof:
                p, w = IC.asset_findings(asset, prof, uv_layers=len(o.data.uv_layers))
                errors += [f"{o.name}: {x}" for x in p]
                warnings += [f"{o.name}: {x}" for x in w]
        if o.data.bobbin.collision == "mesh" and len(o.data.polygons) > 50000:
            warnings.append(f"{o.name}: {len(o.data.polygons)} faces of triangle-mesh collision (use a proxy)")
    opened = open_connectors([o for o in objs if o.type == "MESH"])
    by_obj = {}
    for o, n in opened:
        by_obj.setdefault(o.name, []).append(n)
    for name, conns in sorted(by_obj.items()):
        warnings.append(f"{name}: open connector(s) {', '.join(sorted(conns))} (nothing attached)")
    summary = {"objects": len(objs), "errors": len(errors), "warnings": len(warnings), "open_connectors": len(opened)}
    return {"errors": errors, "warnings": warnings, "summary": summary,
            "note": "Automated checks only: visual approval of artwork is the user's decision."}
