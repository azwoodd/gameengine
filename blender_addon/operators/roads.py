# SPDX-License-Identifier: GPL-3.0-or-later
"""Road tools (V1.2): Road From Curve (editable carriageway + kerbed pavements from a curve centreline) and
Conform Terrain To Roads (grade the selected terrain to the roads with embankments). Generated meshes are
ordinary placements; a generated mesh the user edited is never overwritten on regeneration."""
import json
import math

import bmesh
import bpy
from bpy.props import FloatProperty
from mathutils import Matrix, Vector

from .. import properties
from ..services import roads as R
from ..services import scene as scenesvc
from ..services.common import new_uuid
from ..services.identity import ASSET, PLACEMENT

SOURCE = "bobbin_road_source"   # generated object -> curve name
PART = "bobbin_road_part"       # road / pavement_left / pavement_right
FP = "bobbin_road_fp"           # mesh fingerprint when generated (edit detection)
PARAMS = "bobbin_road_params"   # on the curve: the cross-section it was built with (for junctions)
JUNCTION = "bobbin_junction"    # generated junction patch -> key
JUNCTION_PART = "bobbin_junction_part"  # other generated junction pieces -> [key, "corners" | "give_way"]
MATERIAL = {"road": "asphalt", "pavement_left": "pavement", "pavement_right": "pavement"}


def _paint_material():
    mat = bpy.data.materials.get("road marking paint")
    if mat is None:
        mat = bpy.data.materials.new("road marking paint")
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (0.85, 0.85, 0.82, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.55
        mat.diffuse_color = (0.85, 0.85, 0.82, 1.0)
    return mat


def centreline(obj):
    """World-space centreline points of the curve's first spline (Bezier or poly)."""
    from mathutils.geometry import interpolate_bezier
    if obj.type != "CURVE" or not obj.data.splines:
        raise ValueError(f"{obj.name}: select a curve (Add > Curve) drawn along the road centre")
    sp = obj.data.splines[0]
    mw = obj.matrix_world
    pts = []
    if sp.type == "BEZIER":
        bps = list(sp.bezier_points)
        segs = list(zip(bps, bps[1:])) + ([(bps[-1], bps[0])] if sp.use_cyclic_u else [])
        for a, b in segs:
            seg = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, 16)
            pts += [mw @ p for p in (seg if not pts else seg[1:])]
    else:
        pts = [mw @ Vector(p.co[:3]) for p in sp.points]
    if len(pts) < 2:
        raise ValueError(f"{obj.name}: the curve needs at least 2 points")
    return [tuple(p) for p in pts]


def road_network(context, extra=None):
    """{curve name: (resampled points, params)} for every curve with generated roads (+ `extra` (curve, params))."""
    net = {}
    names = {o[SOURCE] for o in bpy.data.objects if o.get(SOURCE)}
    for name in names:
        c = bpy.data.objects.get(name)
        if c is None or c.type != "CURVE":
            continue
        params = json.loads(c.get(PARAMS, "{}"))
        try:
            net[name] = (R.road_points(centreline(c), params), params)
        except ValueError:
            continue
    if extra is not None:
        c, params = extra
        net[c.name] = (R.road_points(centreline(c), params), params)
    return net


def junction_exclusions(net, name):
    return [(j["x"], j["y"], j["radius"]) for j in R.junctions(net) if name in j["roads"]]


def _junction_object(existing, key, part, name, verts, faces, uvs, centre, collection, material, collision):
    """Create or update one generated junction mesh (part: patch / corners / give_way). A mesh edited by hand
    is kept. Returns the object or None when kept / empty."""
    obj = existing.get((key, part))
    if obj is not None and obj.get(FP) != scenesvc.fingerprint(obj.data):
        return None
    if not verts:
        if obj is not None:
            bpy.data.objects.remove(obj)
        return None
    bm = bmesh.new()
    vs = [bm.verts.new(Vector(v) - centre) for v in verts]
    uvl = bm.loops.layers.uv.verify()
    for k, f in enumerate(faces):
        try:
            face = bm.faces.new([vs[i] for i in f])
        except ValueError:
            continue
        for n, loop in enumerate(face.loops):
            loop[uvl].uv = uvs[k][n] if uvs is not None else ((loop.vert.co.x + centre.x) / 4, (loop.vert.co.y + centre.y) / 4)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if part == "give_way":
        for f in bm.faces:  # flat paint: face up
            if f.normal.z < 0:
                f.normal_flip()
    if obj is None:
        mesh = bpy.data.meshes.new(name)
        mesh[ASSET] = new_uuid()
        obj = bpy.data.objects.new(name, mesh)
        obj[PLACEMENT] = new_uuid()
        if part == "patch":
            obj[JUNCTION] = key
        else:
            obj[JUNCTION_PART] = json.dumps([key, part])
        collection.objects.link(obj)
        mesh.materials.append(material)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.bobbin.collision = collision
    obj.data.bobbin.cast_shadow = part != "give_way"
    obj.location = centre
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)
    obj[FP] = scenesvc.fingerprint(obj.data)
    return obj


def build_junction_patches(context, engine):
    """(Re)build every junction of the road network: an asphalt patch out to curved kerb returns, kerbed
    corner pavements and give-way lines on the minor roads. Hand-edited pieces are kept."""
    net = road_network(context)
    js = R.junctions(net)
    existing = {}
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        if o.get(JUNCTION):
            existing[(o[JUNCTION], "patch")] = o
        elif o.get(JUNCTION_PART):
            try:
                key, part = json.loads(o[JUNCTION_PART])
            except (ValueError, TypeError):
                continue
            existing[(key, part)] = o
    made = 0
    seen = set()
    for j in js:
        key = "+".join(sorted(j["roads"])) + f"@{round(j['x'])},{round(j['y'])}"
        layout = R.junction_layout(j, R.junction_arms(j, net, js))
        if layout is None:
            continue
        seen.add(key)
        first = bpy.data.objects.get(sorted(j["roads"])[0])
        collection = first.users_collection[0] if first and first.users_collection else context.collection
        centre = Vector((j["x"], j["y"], j["z"]))
        pv, pf = layout["patch"]
        cv, cf, cu = layout["corners"]
        gv, gq = layout["give_way"]
        if _junction_object(existing, key, "patch", f"junction {key}", pv, pf, None, centre, collection,
                            scenesvc.ensure_library_material("asphalt", engine), "mesh") is not None:
            made += 1
        _junction_object(existing, key, "corners", f"junction {key} pavements", cv, cf, cu, centre, collection,
                         scenesvc.ensure_library_material("pavement", engine), "mesh")
        _junction_object(existing, key, "give_way", f"junction {key} give way", gv, gq,
                         [tuple((0.0, 0.0) for _ in q) for q in gq], centre, collection, _paint_material(), "none")
    for (key, part), obj in existing.items():  # junctions that no longer exist (unedited pieces only)
        if key not in seen and obj.get(FP) == scenesvc.fingerprint(obj.data):
            bpy.data.objects.remove(obj)
    return made


FURNITURE = "bobbin_road_furniture"  # generated street furniture -> [curve name, index, piece]
FURNITURE_PIECES = {"lamp": (("post", "street lamp post", "convex"), ("head", "street lamp head", "none")),
                    "tree": (("trunk", "street tree trunk", "convex"), ("crown", "street tree crown", "none"))}


def _furniture_mesh(name, engine):
    """Shared mesh per furniture piece (one asset, many placements). Origin at ground level."""
    mesh = bpy.data.meshes.get(name)
    if mesh is not None and mesh.get(ASSET):
        return mesh
    bm = bmesh.new()
    if name == "street lamp post":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.09, radius2=0.06, depth=6.0,
                              matrix=Matrix.Translation((0, 0, 3.0)))
        mats = ["metal"]
    elif name == "street lamp head":
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0.6, 5.95)) @ Matrix.Diagonal((0.08, 1.2, 0.08, 1)))
        lantern = set(bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 1.15, 5.85))
                                            @ Matrix.Diagonal((0.28, 0.55, 0.14, 1)))["verts"])
        for f in bm.faces:  # the lantern glows at night (emissive library material, V1.2)
            if all(v in lantern for v in f.verts):
                f.material_index = 1
        mats = ["metal", "lamp_glow"]
    elif name == "street tree trunk":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=0.18, radius2=0.12, depth=3.2,
                              matrix=Matrix.Translation((0, 0, 1.6)))
        mats = ["wood"]
    else:  # crown
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=2.2,
                                   matrix=Matrix.Translation((0, 0, 4.6)) @ Matrix.Diagonal((1.0, 1.0, 1.15, 1)))
        mats = ["foliage"]
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:
        for loop in f.loops:
            co = loop.vert.co
            loop[uv].uv = ((co.x + co.y) / 2.0, co.z / 2.0)
    # n-gon cone caps break tangent generation on GLB export: triangulate them
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    if mesh is None:
        mesh = bpy.data.meshes.new(name)
    # Material slots first: clearing slots after to_mesh() would reset the faces' material indices.
    mesh.materials.clear()
    for m in mats:
        mesh.materials.append(scenesvc.ensure_library_material(m, engine))
    bm.to_mesh(mesh)
    bm.free()
    mesh[ASSET] = new_uuid()
    return mesh


def build_furniture(curve, pts, params, exclusions, collection, engine, trees=True):
    """(Re)place lamp posts and street trees along a road. Objects keep their IDs by index; one the user moved
    by hand is kept where it is. Returns the number of pieces placed."""
    items = R.street_furniture(pts, params, exclusions, trees=trees)
    # Keep clear of buildings (imported or modelled): plan bounding boxes of meshes that are not ground, roads
    # or furniture, grown by 0.8 m.
    boxes = []
    for o in bpy.data.objects:
        if o.type != "MESH" or o.get(FURNITURE) or o.get(SOURCE) or o.get(JUNCTION) or o.get(JUNCTION_PART):
            continue
        if o.get("osm_id") or (o.dimensions.z > 2.5 and max(o.dimensions.x, o.dimensions.y) < 60):  # not terrain
            ws = [o.matrix_world @ Vector(c) for c in o.bound_box]
            boxes.append((min(v.x for v in ws) - 0.8, min(v.y for v in ws) - 0.8, max(v.x for v in ws) + 0.8,
                          max(v.y for v in ws) + 0.8, min(v.z for v in ws)))
    items = [it for it in items if not any(b[0] <= it[1] <= b[2] and b[1] <= it[2] <= b[3] and b[4] < it[3] + 3.0
                                           for b in boxes)]
    existing = {}
    for o in bpy.data.objects:
        tag = o.get(FURNITURE)
        if tag:
            try:
                cname, index, piece = json.loads(tag)
            except (ValueError, TypeError):
                continue
            if cname == curve.name:
                existing[(index, piece)] = o
    placed = 0
    used = set()
    for index, (kind, x, y, z, yaw) in enumerate(items):
        for piece, mesh_name, collision in FURNITURE_PIECES[kind]:
            key = (index, f"{kind}:{piece}")
            used.add(key)
            obj = existing.get(key)
            if obj is not None and obj.get(FP) != _transform_sig(obj):
                continue  # moved by hand: keep
            mesh = _furniture_mesh(mesh_name, engine)
            mesh.bobbin.collision = collision
            mesh.bobbin.cast_shadow = True
            if obj is None or obj.data is not mesh:
                if obj is not None:
                    bpy.data.objects.remove(obj)
                obj = bpy.data.objects.new(f"{curve.name} {kind} {index} {piece}", mesh)
                obj[PLACEMENT] = new_uuid()
                obj[FURNITURE] = json.dumps([curve.name, index, f"{kind}:{piece}"])
                collection.objects.link(obj)
            obj.location = (x, y, z)
            obj.rotation_euler = (0.0, 0.0, yaw)
            obj.scale = (1, 1, 1)
            obj[FP] = _transform_sig(obj)
            placed += 1
    for key, obj in existing.items():
        if key not in used and obj.get(FP) == _transform_sig(obj):
            bpy.data.objects.remove(obj)
    return placed


def _transform_sig(obj):
    return json.dumps([round(v, 4) for v in (*obj.location, *obj.rotation_euler, *obj.scale)])


def _road_objects(curve_name):
    return [o for o in bpy.data.objects if o.get(SOURCE) == curve_name and o.type == "MESH"]


class BOBBIN_OT_road_from_curve(bpy.types.Operator):
    """Build an editable road (crowned carriageway, kerbs, pavements) along the active curve. Run again after
    moving the curve: unedited road meshes update in place (same IDs); hand-edited ones are kept"""
    bl_idname = "bobbin.road_from_curve"
    bl_label = "Road From Curve"
    bl_options = {"REGISTER", "UNDO"}
    width: FloatProperty(name="Carriageway width", default=R.DEFAULTS["width"], min=2.5, max=40.0, unit="LENGTH")
    crossfall: FloatProperty(name="Crossfall", default=R.DEFAULTS["crossfall"] * 100, min=0.0, max=8.0,
                             description="Camber from the crown to each edge, percent")
    kerb: FloatProperty(name="Kerb height", default=R.DEFAULTS["kerb"], min=0.0, max=0.4, unit="LENGTH")
    pavement: FloatProperty(name="Pavement width", default=R.DEFAULTS["pavement"], min=0.0, max=10.0, unit="LENGTH")
    step: FloatProperty(name="Segment length", default=R.DEFAULTS["step"], min=0.25, max=20.0, unit="LENGTH")
    markings: bpy.props.BoolProperty(name="Road markings", default=True,
                                     description="Dashed centre line and edge lines (no collision)")
    furniture: bpy.props.BoolProperty(name="Street lamps and trees", default=True,
                                      description="Lamp posts behind the kerbs and trees in the verges (shared meshes)")
    update_neighbours: bpy.props.BoolProperty(name="Update crossing roads", default=True, options={"SKIP_SAVE"},
                                              description="Rebuild roads that cross this one so both leave the junction open")

    def execute(self, context):
        curve = context.active_object
        engine = properties.engine_dir()
        params = {"width": self.width, "crossfall": self.crossfall / 100, "kerb": self.kerb, "pavement": self.pavement,
                  "step": self.step}
        try:
            net = road_network(context, extra=(curve, params))
            excl = junction_exclusions(net, curve.name)
            parts, pts = R.road_geometry(centreline(curve), params, exclusions=excl)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        stored_params = dict(params)
        params = dict(R.DEFAULTS, **params)
        bad = R.problems(pts, params)
        if bad:
            for p in bad:
                self.report({"ERROR"}, f"{curve.name}: {p}")
            return {"CANCELLED"}
        existing = {o.get(PART): o for o in _road_objects(curve.name)}
        kept = []
        collection = curve.users_collection[0] if curve.users_collection else context.collection
        if self.markings:
            mv, mf = R.markings(pts, params, exclusions=excl)
            parts = dict(parts)
            parts["markings"] = (mv, mf, [tuple((0.0, 0.0) for _ in f) for f in mf])
        elif "markings" in existing and existing["markings"].get(FP) == scenesvc.fingerprint(existing["markings"].data):
            bpy.data.objects.remove(existing.pop("markings"))
        for name, (verts, faces, uvs) in parts.items():
            if name != "road" and self.pavement <= 0:
                continue
            bm = bmesh.new()
            vs = [bm.verts.new(v) for v in verts]
            uvl = bm.loops.layers.uv.verify()
            for f, uv in zip(faces, uvs):
                try:
                    face = bm.faces.new([vs[i] for i in f])
                except ValueError:
                    continue
                for loop, c in zip(face.loops, uv):
                    loop[uvl].uv = c
            # n-gon end caps break tangent generation on export: triangulate them
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            centre = Vector(pts[len(pts) // 2])
            for v in bm.verts:
                v.co -= centre
            obj = existing.get(name)
            if obj is not None and obj.get(FP) != scenesvc.fingerprint(obj.data):
                kept.append(obj.name)  # edited by hand: keep it, build the new geometry beside it
                obj = None
            if obj is None:
                mesh = bpy.data.meshes.new(f"{curve.name} {name}")
                mesh[ASSET] = new_uuid()
                obj = bpy.data.objects.new(f"{curve.name} {name}", mesh)
                obj[PLACEMENT] = new_uuid()
                obj[SOURCE] = curve.name
                obj[PART] = name
                collection.objects.link(obj)
                mesh.materials.append(_paint_material() if name == "markings" else scenesvc.ensure_library_material(MATERIAL[name], engine))
            mesh = obj.data
            bm.to_mesh(mesh)
            bm.free()
            mesh.bobbin.collision = "none" if name == "markings" else "mesh"
            mesh.bobbin.cast_shadow = name != "markings"
            obj.location = centre
            obj.rotation_euler = (0, 0, 0)
            obj.scale = (1, 1, 1)
            obj[FP] = scenesvc.fingerprint(mesh)
        curve[PARAMS] = json.dumps(stored_params)
        furniture = 0
        # Off: an empty layout removes the unedited pieces (hand-moved ones are kept).
        furniture = build_furniture(curve, pts, params if self.furniture else dict(params, pavement=0.0), excl,
                                    collection, engine)
        # Neighbouring roads must leave room for this road's junctions too: rebuild those that cross it
        # (unedited parts only), then the junction patches.
        if self.update_neighbours:
            for other in sorted({n for j in R.junctions(road_network(context)) if curve.name in j["roads"] for n in j["roads"]} - {curve.name}):
                oc = bpy.data.objects.get(other)
                if oc is not None:
                    op = json.loads(oc.get(PARAMS, "{}"))
                    sel = context.view_layer.objects.active
                    context.view_layer.objects.active = oc
                    try:
                        bpy.ops.bobbin.road_from_curve(update_neighbours=False, **{k: (v * 100 if k == "crossfall" else v) for k, v in op.items()})
                    except (RuntimeError, TypeError):
                        pass
                    context.view_layer.objects.active = sel
        junction_count = build_junction_patches(context, engine)
        a = R.analyse(pts)
        for w in R.warnings(pts, params):
            self.report({"WARNING"}, f"{curve.name}: {w}")
        for name in kept:
            self.report({"WARNING"}, f"{name} was edited by hand and was kept; the regenerated part was added beside it")
        self.report({"INFO"}, f"{curve.name}: road {len(pts)} sections, max gradient {a['max_gradient'] * 100:.1f} %, "
                              f"tightest bend {a['min_radius']:.0f} m, {len(excl)} junction(s) "
                              f"({junction_count} patch(es) in the network). Conform Terrain To Roads next")
        return {"FINISHED"}


class BOBBIN_OT_conform_terrain(bpy.types.Operator):
    """Grade the active terrain mesh to every road built from a curve (cut/fill under the road and pavements,
    embankments blending back to the original ground). Undo with Ctrl+Z"""
    bl_idname = "bobbin.conform_terrain"
    bl_label = "Conform Terrain To Roads"
    bl_options = {"REGISTER", "UNDO"}
    embankment: FloatProperty(name="Embankment slope", default=0.5, min=0.1, max=2.0,
                              description="Rise per metre of the cut/fill slopes beside the road (0.5 = 1:2)")
    refine: bpy.props.BoolProperty(name="Refine near roads", default=True,
                                   description="Subdivide coarse terrain faces on and beside the roads first, so the "
                                               "ground follows the kerbs and crown without poking through")
    spacing: FloatProperty(name="Refined spacing", default=1.0, min=0.25, max=10.0, unit="LENGTH",
                           description="Target terrain edge length near the roads")
    MAX_FACES = 2_000_000

    def _refine(self, terrain, roads, js):
        """Subdivide terrain faces near the roads to about `spacing`. Returns the number of faces refined."""
        mw = terrain.matrix_world
        bm = bmesh.new()
        bm.from_mesh(terrain.data)
        bm.faces.ensure_lookup_table()
        info = []
        for f in bm.faces:
            c = mw @ f.calc_center_median()
            size = max(((mw @ e.verts[0].co) - (mw @ e.verts[1].co)).length for e in f.edges)
            info.append((c.x, c.y, size))
        near = R.faces_near_roads(info, roads, js)
        chosen = [f for f, n, (_, _, size) in zip(bm.faces, near, info) if n and size > self.spacing * 1.5]
        if not chosen:
            bm.free()
            return 0
        lengths = sorted(((mw @ e.verts[0].co) - (mw @ e.verts[1].co)).length for f in chosen for e in f.edges)
        cuts = min(15, max(1, math.ceil(lengths[len(lengths) // 2] / self.spacing) - 1))
        if len(bm.faces) + len(chosen) * ((cuts + 1) ** 2 - 1) > self.MAX_FACES:
            bm.free()
            raise ValueError(f"refining would exceed {self.MAX_FACES:,} terrain faces; raise the refined spacing "
                             "or split the terrain")
        edges = list({e for f in chosen for e in f.edges})
        bmesh.ops.subdivide_edges(bm, edges=edges, cuts=cuts, use_grid_fill=True)
        # faces beside the refined area gain extra edge vertices: triangulate those n-gons (tangent export)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        bm.to_mesh(terrain.data)
        bm.free()
        return len(chosen)

    def execute(self, context):
        terrain = context.active_object
        if terrain is None or terrain.type != "MESH" or terrain.get(SOURCE):
            self.report({"ERROR"}, "Select the terrain mesh (not a road)")
            return {"CANCELLED"}
        net = road_network(context)  # each road with its own cross-section and rounded corners
        roads = [net[name] for name in sorted(net)]
        js = R.junctions(net)
        surfaces = []
        for j in js:
            layout = R.junction_layout(j, R.junction_arms(j, net, js))
            if layout is not None:
                surfaces += layout["surface"]
        if not roads:
            self.report({"ERROR"}, "No roads: build one with Road From Curve first")
            return {"CANCELLED"}
        refined = 0
        if self.refine:
            try:
                refined = self._refine(terrain, roads, js)
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
        mw = terrain.matrix_world
        inv = mw.inverted()
        world = [tuple(mw @ v.co) for v in terrain.data.vertices]
        new_z, worst = R.conform(world, roads, embankment=self.embankment, surfaces=surfaces)
        for v, (x, y, _), z in zip(terrain.data.vertices, world, new_z):
            v.co = inv @ Vector((x, y, z))
        terrain.data.update()
        self.report({"INFO"}, f"{terrain.name}: graded to {len(roads)} road(s) and {len(js)} junction(s); largest change "
                              f"{worst:.2f} m" + (f"; {refined} face(s) refined near the roads" if refined else ""))
        return {"FINISHED"}


classes = (BOBBIN_OT_road_from_curve, BOBBIN_OT_conform_terrain)
