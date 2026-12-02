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
from ..services import road_network as N
from ..services import road_presets as RP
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
ORIGINAL = "bobbin_road_original"  # on the curve: the surveyed points before Repair Alignment (JSON)
MATERIAL = {"road": "asphalt", "pavement_left": "pavement", "pavement_right": "pavement", "reservation": "grass",
            "tactile": "sandstone"}     # buff blister paving stand-in: replace with your tactile paving material


def _paint_material(name="road marking paint", colour=(0.85, 0.85, 0.82, 1.0)):
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        if hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = colour
        bsdf.inputs["Roughness"].default_value = 0.55
        mat.diffuse_color = colour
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
    if part in ("patch", "corners"):
        # V1.3: orient by height, not by winding (non-manifold patches could come out with tops facing down).
        faces = list(bm.faces)
        up = R.orient_slab_faces([[tuple(v.co) for v in f.verts] for f in faces])
        for f, want_up in zip(faces, up):
            if want_up is None:
                continue
            f.normal_update()
            if (f.normal.z > 0) != want_up:
                f.normal_flip()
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
                    "tree": (("trunk", "street tree trunk", "convex"), ("crown", "street tree crown", "none")),
                    "beacon": (("post", "belisha beacon post", "convex"), ("globe", "belisha beacon globe", "none"))}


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
    elif name == "belisha beacon post":              # V1.4 zebra crossings
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.05, radius2=0.05, depth=2.9,
                              matrix=Matrix.Translation((0, 0, 1.45)))
        mats = ["metal"]
    elif name == "belisha beacon globe":
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=0.17, matrix=Matrix.Translation((0, 0, 3.05)))
        mats = ["lamp_glow"]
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


def build_furniture(curve, pts, params, exclusions, collection, engine, trees=True, lamps=True):
    """(Re)place lamp posts and street trees along a road. Objects keep their IDs by index; one the user moved
    by hand is kept where it is. Returns the number of pieces placed."""
    items = R.street_furniture(pts, params, exclusions, trees=trees, lamps=lamps)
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


# ---- V1.3 network rebuild (ADR-023): plan everything, validate, then commit ------------------------------
def road_curves(context, overrides=None):
    """Curves that are roads: built before (cross-section stored) or given in overrides {curve: params}."""
    overrides = overrides or {}
    return [o for o in bpy.data.objects if o.type == "CURVE" and (o.get(PARAMS) is not None or o.name in overrides)]


def network_inputs(context, overrides=None):
    """({curve: (resampled points, params)}, {curve: [problems]}) - a road with an unusable alignment is left out
    and reported (Repair Alignment fixes it) instead of being built folded."""
    overrides = overrides or {}
    roads, refused = {}, {}
    for c in road_curves(context, overrides):
        params = overrides.get(c.name) or json.loads(c.get(PARAMS, "{}"))
        try:
            pts = R.road_points(centreline(c), params)
        except ValueError as error:
            refused[c.name] = [str(error)]
            continue
        bad = R.problems(pts, dict(R.DEFAULTS, **params)) + R.section_problems(params, N.arclengths(pts)[-1])
        if bad:
            refused[c.name] = bad
            continue
        roads[c.name] = (pts, params)
    return roads, refused


def _append(dst, verts, faces, uvs):
    base = len(dst[0])
    dst[0].extend(verts)
    dst[1].extend(tuple(i + base for i in f) for f in faces)
    dst[2].extend(uvs)


def plan_geometry(roads, markings=True, engine=None):
    """Everything the rebuild would create, computed without touching Blender: (plan, {road: {part: (verts,
    faces, uvs)}}, {junction key: (junction, layout)}, problems). Problems block the commit."""
    plan = N.plan(roads)
    mitre = N.joint_normals(plan, roads)
    parts_by_road, problems = {}, list(plan["problems"])
    for name, (pts, prm) in roads.items():
        p = dict(R.DEFAULTS, **prm)
        sl = N.arclengths(pts)
        prof = R.profile(p)
        res = float(p.get("reservation", 0.0) or 0.0)
        if res > 0:  # V1.3 dual carriageway: a raised, kerbed central reservation on the crown
            prof = dict(prof, reservation=[(res / 2, p["kerb"]), (-res / 2, p["kerb"])])
        parts = {k: ([], [], []) for k in prof}
        parts["markings"] = ([], [], [])
        parts["yellow_lines"] = ([], [], [])
        lines, _ = RP.load_table(engine)
        for s0, s1 in plan["spans"][name]:
            seg = N.slice_points(pts, sl, s0, s1)
            if len(seg) < 2:
                continue
            normals = {}
            seam = R.seam_normals(pts)                   # V1.4: a closed ring's pieces meet at its seam
            if s0 < 1e-6 and (name, "start") in mitre:
                normals[0] = mitre[(name, "start")]
            elif s0 < 1e-6 and seam:
                normals[0] = seam["start"]
            if s1 > sl[-1] - 1e-6 and (name, "end") in mitre:
                normals[len(seg) - 1] = mitre[(name, "end")]
            elif s1 > sl[-1] - 1e-6 and seam:
                normals[len(seg) - 1] = seam["end"]
            if s0 > 1e-6 and 0 not in normals:          # cut out of a longer road: the road's own direction there
                normals[0] = N.smooth_normal(pts, sl, s0)
            if s1 < sl[-1] - 1e-6 and len(seg) - 1 not in normals:
                normals[len(seg) - 1] = N.smooth_normal(pts, sl, s1)
            env = R.envelope(p)
            if R.kerb_drops(p):                     # V1.4: vertex rows where dropped kerbs start and end
                seg = R.insert_stations(seg, R.feature_stations(p), s0)
            for part, section in prof.items():
                if part != "road" and env["pavement"] <= 0:
                    continue
                if part in ("pavement_left", "pavement_right") and env[part] <= 0:
                    continue
                # V1.4: the cross-section in force at each station (width transitions); reservation constant
                rows = R.section_rows(seg, p, part, s_offset=s0) if part in ("road", "pavement_left",
                                                                            "pavement_right") else None
                _append(parts[part], *R.build_strip(seg, section, p["thickness"], normals=normals, rows=rows))
            if R.kerb_drops(p):
                parts.setdefault("tactile", ([], [], []))
                _append(parts["tactile"], *R.tactile_strips(seg, p, s0))
            if markings:
                marks = RP.markings(seg, p, lines, s_offset=s0,
                                    section=(lambda st, pp=p: R.section_at(pp, st)) if p.get("sections") else None)
                for colour, part in (("white", "markings"), ("yellow", "yellow_lines")):
                    mv, mf = marks[colour]
                    _append(parts[part], mv, mf, [tuple((0.0, 0.0) for _ in f) for f in mf])
        parts_by_road[name] = parts
    layouts = {}
    for j in plan["junctions"]:
        if len(j["arms"]) < 2:
            continue
        try:
            layout = R.junction_layout(j, j["arms"])
        except (ValueError, ZeroDivisionError) as error:
            layout, why = None, str(error)
        else:
            why = "no layout"
        if layout is None:
            problems.append(f"junction {j['key']}: could not be laid out ({why})")
            continue
        layouts[j["key"]] = (j, layout)
    return plan, parts_by_road, layouts, problems


def _write_road_part(curve, name, verts, faces, uvs, collection, engine, existing, kept):
    obj = existing.get(name)
    if not verts:
        if obj is not None and obj.get(FP) == scenesvc.fingerprint(obj.data):
            bpy.data.objects.remove(obj)
        return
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
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    centre = Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2))
    for v in bm.verts:
        v.co -= centre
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
        if name == "markings":
            mesh.materials.append(_paint_material())
        elif name == "yellow_lines":
            mesh.materials.append(_paint_material("road marking yellow", (0.85, 0.62, 0.05, 1.0)))
        else:
            surface = json.loads(curve.get(PARAMS, "{}")).get("surface") if name == "road" else None
            mesh.materials.append(scenesvc.ensure_library_material(surface or MATERIAL[name], engine))
    mesh = obj.data
    bm.to_mesh(mesh)
    bm.free()
    paint = name in ("markings", "yellow_lines")
    mesh.bobbin.collision = "none" if paint else "mesh"
    mesh.bobbin.cast_shadow = not paint
    obj.location = centre
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)
    obj[FP] = scenesvc.fingerprint(mesh)


def rebuild_network(context, engine, overrides=None, markings=None, furniture=None, allow_regression=False):
    """Plan, validate and only then replace the generated roads and junctions of the whole network (brief §5.4:
    a failed junction never removes a working road). Returns a dict report; report["committed"] False means
    nothing in the scene was changed."""
    overrides = overrides or {}
    roads, refused = network_inputs(context, overrides)
    report = {"committed": False, "refused": refused, "problems": [], "warnings": [], "kept": [], "roads": len(roads),
              "junctions": 0, "joints": 0}
    regressions = [n for n in refused if _road_objects(n) and n not in overrides]
    if regressions and not allow_regression:
        report["problems"].append("these roads were built before and are now invalid; nothing was changed: "
                                  + ", ".join(sorted(regressions)) + " (Repair Alignment, or move the curve back)")
        return report
    try:
        plan, parts_by_road, layouts, problems = plan_geometry(roads, engine=engine)
    except (ValueError, ZeroDivisionError) as error:
        report["problems"].append(f"network planning failed: {error}")
        return report
    report["warnings"] += plan["warnings"]
    if problems:
        report["problems"] += problems
        return report
    # ---- commit (validated) ----
    for name, prm in overrides.items():
        c = bpy.data.objects.get(name)
        if c is not None and name in roads:
            c[PARAMS] = json.dumps(prm)
    for name, parts in parts_by_road.items():
        curve = bpy.data.objects[name]
        prm = json.loads(curve.get(PARAMS, "{}"))
        want_marks = markings if markings is not None else bool(json.loads(curve.get("bobbin_road_options", "{}")).get("markings", True))
        want_furn = furniture if furniture is not None else bool(json.loads(curve.get("bobbin_road_options", "{}")).get("furniture", True))
        curve["bobbin_road_options"] = json.dumps({"markings": want_marks, "furniture": want_furn})
        existing = {o.get(PART): o for o in _road_objects(name)}
        collection = curve.users_collection[0] if curve.users_collection else context.collection
        for part, (verts, faces, uvs) in parts.items():
            if part in ("markings", "yellow_lines") and not want_marks:
                verts, faces, uvs = [], [], []
            _write_road_part(curve, part, verts, faces, uvs, collection, engine, existing, report["kept"])
        pts = roads[name][0]
        excl = [(j["x"], j["y"], j["radius"]) for j in plan["junctions"] if name in j["roads"]]
        p = dict(R.DEFAULTS, **prm)
        # furniture off: no lamps or trees, but a zebra crossing keeps its Belisha beacons (part of the crossing)
        build_furniture(curve, pts, p, excl, collection, engine, trees=want_furn, lamps=want_furn)
    report["junctions"] = _commit_junctions(context, engine, layouts, roads)
    report["joints"] = len(plan["joints"])
    report["committed"] = True
    report["plan"] = plan
    return report


def _commit_junctions(context, engine, layouts, roads):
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
    for key, (j, layout) in layouts.items():
        first = bpy.data.objects.get(j["roads"][0])
        collection = first.users_collection[0] if first and first.users_collection else context.collection
        centre = Vector((j["x"], j["y"], j["z"]))
        pv, pf = layout["patch"]
        cv, cf, cu = layout["corners"]
        gv, gq = layout["give_way"]
        _junction_object(existing, key, "patch", f"junction {key}", pv, pf, None, centre, collection,
                         scenesvc.ensure_library_material("asphalt", engine), "mesh")
        _junction_object(existing, key, "corners", f"junction {key} pavements", cv, cf, cu, centre, collection,
                         scenesvc.ensure_library_material("pavement", engine), "mesh")
        _junction_object(existing, key, "give_way", f"junction {key} give way", gv, gq,
                         [tuple((0.0, 0.0) for _ in q) for q in gq], centre, collection, _paint_material(), "none")
        made += 1
    built_roads = set(roads)
    for (key, part), obj in existing.items():
        if key in layouts:
            continue
        # A junction that no longer exists (e.g. V1.2's false junction at an OSM way split): remove its unedited
        # pieces - but only when all of its roads were part of this rebuild (never touch an untouched area).
        roads_of = set(key.split("@")[0].split("+"))
        if roads_of <= built_roads | {r for r in roads_of if bpy.data.objects.get(r) is None} and \
                obj.get(FP) == scenesvc.fingerprint(obj.data):
            bpy.data.objects.remove(obj)
    return made


def report_network(op, report, curve_name=None):
    for name, bad in sorted(report["refused"].items())[:15]:
        op.report({"WARNING"}, f"{name}: not built - {'; '.join(bad)}. Use Repair Alignment on it")
    for w in report["warnings"][:10]:
        op.report({"WARNING"}, w)
    for p in report["problems"][:10]:
        op.report({"ERROR"}, p)
    for name in report["kept"]:
        op.report({"WARNING"}, f"{name} was edited by hand and was kept; the regenerated part was added beside it")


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
    preset: bpy.props.EnumProperty(
        name="Street type", default="CUSTOM",
        items=[("CUSTOM", "Custom", "Use the widths below")] +
              [(k, v["label"], "UK starting point (editable): " + ", ".join(f"{x} {v[x]}" for x in ("width", "pavement") if x in v))
               for k, v in RP.PRESETS.items()])
    left_kerb: bpy.props.EnumProperty(name="Left kerb", default="none",
                                      items=[(k, k.replace("_", " ").capitalize(), "") for k in RP.SIDE_MARKINGS])
    right_kerb: bpy.props.EnumProperty(name="Right kerb", default="none",
                                       items=[(k, k.replace("_", " ").capitalize(), "") for k in RP.SIDE_MARKINGS])
    update_neighbours: bpy.props.BoolProperty(name="Update crossing roads", default=True, options={"SKIP_SAVE"},
                                              description="Rebuild roads that cross this one so both leave the junction open")

    def execute(self, context):
        curve = context.active_object
        if curve is None or curve.type != "CURVE":
            self.report({"ERROR"}, "Select a curve (Add > Curve) drawn along the road centre")
            return {"CANCELLED"}
        engine = properties.engine_dir()
        params = {"width": self.width, "crossfall": self.crossfall / 100, "kerb": self.kerb, "pavement": self.pavement,
                  "step": self.step}
        if self.preset != "CUSTOM":
            params = dict(params, **RP.preset_params(self.preset))
        old = json.loads(curve.get(PARAMS, "{}"))
        if old.get("ranges"):
            params["ranges"] = old["ranges"]  # local marking ranges survive a rebuild with new settings
        for key in ("sections", "crossings", "dropped"):   # V1.4: features along the road survive a rebuild
            if old.get(key):
                params[key] = old[key]
        params["left_kerb"], params["right_kerb"] = self.left_kerb, self.right_kerb
        try:
            pts = R.road_points(centreline(curve), params)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        bad = R.problems(pts, dict(R.DEFAULTS, **params))
        if bad:
            for p in bad:
                self.report({"ERROR"}, f"{curve.name}: {p} - use Repair Alignment (keeps it within a set distance of "
                                       "the drawn/surveyed line)")
            return {"CANCELLED"}
        curve["bobbin_road_options"] = json.dumps({"markings": bool(self.markings), "furniture": bool(self.furniture)})
        # V1.3: the whole network is planned and validated first; nothing changes unless it all succeeds.
        report = rebuild_network(context, engine, overrides={curve.name: params})
        report_network(self, report, curve.name)
        if not report["committed"]:
            return {"CANCELLED"}
        a = R.analyse(pts)
        for w in R.warnings(pts, dict(R.DEFAULTS, **params)):
            self.report({"WARNING"}, f"{curve.name}: {w}")
        self.report({"INFO"}, f"{curve.name}: road {len(pts)} sections, max gradient {a['max_gradient'] * 100:.1f} %, "
                              f"tightest bend {a['min_radius']:.0f} m; network {report['roads']} road(s), "
                              f"{report['junctions']} junction(s), {report['joints']} joint(s). Conform Terrain To Roads next")
        return {"FINISHED"}


class BOBBIN_OT_add_marking_range(bpy.types.Operator):
    """Give a stretch of the active road its own kerb-side marking (e.g. double yellow lines from 0 to 15 m on the
    left); ranges override the side's default, the last one wins, and they follow the road when it is rebuilt"""
    bl_idname = "bobbin.add_marking_range"
    bl_label = "Add Marking Range"
    bl_options = {"REGISTER", "UNDO"}
    start: FloatProperty(name="From (m along the road)", default=0.0, min=0.0)
    end: FloatProperty(name="To (m)", default=15.0, min=0.0)
    side: bpy.props.EnumProperty(name="Side", items=[("left", "Left", ""), ("right", "Right", ""), ("both", "Both", "")])
    kind: bpy.props.EnumProperty(name="Marking", items=[(k, k.replace("_", " ").capitalize(), "") for k in RP.SIDE_MARKINGS])
    clear: bpy.props.BoolProperty(name="Remove all ranges instead", default=False)

    def execute(self, context):
        curve = context.active_object
        if curve is None or curve.type != "CURVE" or curve.get(PARAMS) is None:
            self.report({"ERROR"}, "Select a road curve built with Road From Curve")
            return {"CANCELLED"}
        params = json.loads(curve[PARAMS])
        if self.clear:
            params["ranges"] = []
        else:
            if self.end <= self.start:
                self.report({"ERROR"}, "To must be greater than From")
                return {"CANCELLED"}
            params.setdefault("ranges", []).append({"from": round(self.start, 3), "to": round(self.end, 3),
                                                    "side": self.side, "kind": self.kind})
        report = rebuild_network(context, properties.engine_dir(), overrides={curve.name: params})
        report_network(self, report)
        if not report["committed"]:
            return {"CANCELLED"}
        self.report({"INFO"}, f"{curve.name}: {len(params.get('ranges', []))} marking range(s)")
        return {"FINISHED"}


class BOBBIN_OT_road_section(bpy.types.Operator):
    """Change the active road's cross-section from a station onwards (wider or narrower carriageway, different
    pavement on either side, a lane gained or lost, a different kerb height): the road tapers smoothly over the
    taper length - one continuous surface, kerbs moved rather than stretched, materials at their world scale"""
    bl_idname = "bobbin.road_section"
    bl_label = "Cross-Section Change"
    bl_options = {"REGISTER", "UNDO"}
    station: FloatProperty(name="From (m along the road)", default=20.0, min=0.0)
    taper: FloatProperty(name="Taper length (m)", default=R.TAPER_DEFAULT, min=0.0, max=200.0,
                         description="Distance over which the change is made (a configurable default, not a standard)")
    width: FloatProperty(name="Carriageway width", default=7.3, min=R.MIN_WIDTH, max=40.0, unit="LENGTH")
    pavement_left: FloatProperty(name="Left pavement", default=2.0, min=0.0, max=10.0, unit="LENGTH")
    pavement_right: FloatProperty(name="Right pavement", default=2.0, min=0.0, max=10.0, unit="LENGTH")
    kerb: FloatProperty(name="Kerb height", default=0.125, min=0.0, max=0.4, unit="LENGTH")
    lanes: bpy.props.IntProperty(name="Lanes", default=2, min=0, max=8)
    action: bpy.props.EnumProperty(name="Action", default="ADD", items=[
        ("ADD", "Add change", "Add a cross-section change at this station"),
        ("REMOVE", "Remove nearest", "Remove the change nearest to this station"),
        ("CLEAR", "Remove all", "Remove every cross-section change on this road")])

    @staticmethod
    def _road(context):
        c = context.active_object
        return c if c is not None and c.type == "CURVE" and c.get(PARAMS) is not None else None

    def invoke(self, context, event):
        curve = self._road(context)
        if curve is not None:                       # start from the cross-section in force at the station
            q = R.section_at(json.loads(curve[PARAMS]), self.station)
            self.width, self.kerb = q["width"], q["kerb"]
            self.pavement_left, self.pavement_right = q["pavement_left"], q["pavement_right"]
            self.lanes = int(q.get("lanes", 2))
        return context.window_manager.invoke_props_dialog(self, width=380)

    def execute(self, context):
        curve = self._road(context)
        if curve is None:
            self.report({"ERROR"}, "Select a road curve built with Road From Curve")
            return {"CANCELLED"}
        params = json.loads(curve[PARAMS])
        secs = R.sections(params)
        if self.action == "CLEAR":
            secs = []
        elif self.action == "REMOVE":
            if not secs:
                self.report({"ERROR"}, f"{curve.name} has no cross-section changes")
                return {"CANCELLED"}
            secs.remove(min(secs, key=lambda x: abs(float(x["s"]) - self.station)))
        else:
            secs = [x for x in secs if abs(float(x["s"]) - self.station) > 1e-3]
            secs.append({"s": round(self.station, 3), "taper": round(self.taper, 3), "width": round(self.width, 3),
                         "pavement_left": round(self.pavement_left, 3), "pavement_right": round(self.pavement_right, 3),
                         "kerb": round(self.kerb, 3), "lanes": int(self.lanes)})
        params["sections"] = sorted(secs, key=lambda x: float(x["s"]))
        if not params["sections"]:
            del params["sections"]
        report = rebuild_network(context, properties.engine_dir(), overrides={curve.name: params})
        report_network(self, report, curve.name)
        if not report["committed"]:
            return {"CANCELLED"}
        self.report({"INFO"}, f"{curve.name}: {len(params.get('sections', []))} cross-section change(s)")
        return {"FINISHED"}


class BOBBIN_OT_road_crossing(bpy.types.Operator):
    """Add a zebra crossing to the active road: black-and-white stripes, give-way lines, zig-zags along the kerbs
    (and the centre of a two-way road), Belisha beacons on both pavements and dropped kerbs with tactile paving on
    both sides. Marking dimensions come from the provisional UK table (data/road_markings_uk.json)"""
    bl_idname = "bobbin.road_crossing"
    bl_label = "Pedestrian Crossing"
    bl_options = {"REGISTER", "UNDO"}
    at: FloatProperty(name="At (m along the road)", default=30.0, min=0.0)
    width: FloatProperty(name="Crossing width (m)", default=R.CROSSING_WIDTH, min=2.4, max=10.0,
                         description="Along the road (a configurable default in the provisional TSM range)")
    action: bpy.props.EnumProperty(name="Action", default="ADD", items=[
        ("ADD", "Add crossing", ""), ("REMOVE", "Remove nearest", ""), ("CLEAR", "Remove all", "")])

    def execute(self, context):
        curve = BOBBIN_OT_road_section._road(context)
        if curve is None:
            self.report({"ERROR"}, "Select a road curve built with Road From Curve")
            return {"CANCELLED"}
        params = json.loads(curve[PARAMS])
        items = list(params.get("crossings") or [])
        if self.action == "CLEAR":
            items = []
        elif self.action == "REMOVE":
            if not items:
                self.report({"ERROR"}, f"{curve.name} has no crossings")
                return {"CANCELLED"}
            items.remove(min(items, key=lambda c: abs(float(c["at"]) - self.at)))
        else:
            env = R.envelope(params)
            if env["pavement"] <= 0:
                self.report({"ERROR"}, f"{curve.name} has no pavements: a zebra crossing needs a footway each side")
                return {"CANCELLED"}
            try:
                length = N.arclengths(R.road_points(centreline(curve), params))[-1]
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
            lines, _ = RP.load_table(properties.engine_dir())
            z0, z1 = RP.crossing_zone({"at": self.at, "width": self.width}, lines)
            if z0 < 0 or z1 > length:
                self.report({"ERROR"}, f"the crossing and its zig-zags need {z1 - z0:.0f} m of road "
                                       f"({z0:.0f}-{z1:.0f} m); the road is {length:.0f} m long")
                return {"CANCELLED"}
            for c in items:
                a, b = RP.crossing_zone(c, lines)
                if a < z1 and z0 < b:
                    self.report({"ERROR"}, f"overlaps the crossing at {float(c['at']):.0f} m")
                    return {"CANCELLED"}
            items.append({"at": round(self.at, 3), "width": round(self.width, 3), "kind": "zebra"})
        params["crossings"] = sorted(items, key=lambda c: float(c["at"]))
        if not params["crossings"]:
            del params["crossings"]
        report = rebuild_network(context, properties.engine_dir(), overrides={curve.name: params})
        report_network(self, report, curve.name)
        if not report["committed"]:
            return {"CANCELLED"}
        self.report({"INFO"}, f"{curve.name}: {len(params.get('crossings', []))} crossing(s)")
        return {"FINISHED"}


class BOBBIN_OT_road_dropped_kerb(bpy.types.Operator):
    """Drop the kerb along part of the active road (a vehicle crossover to a driveway, or a pedestrian dropped
    kerb): the kerb lowers to 25 mm over 1 m transition kerbs and the pavement ramps up to its normal level"""
    bl_idname = "bobbin.road_dropped_kerb"
    bl_label = "Dropped Kerb"
    bl_options = {"REGISTER", "UNDO"}
    side: bpy.props.EnumProperty(name="Side", items=[("left", "Left", ""), ("right", "Right", ""), ("both", "Both", "")])
    start: FloatProperty(name="From (m along the road)", default=20.0, min=0.0)
    end: FloatProperty(name="To (m)", default=24.0, min=0.0)
    tactile: bpy.props.BoolProperty(name="Tactile paving", default=False,
                                    description="Blister paving on the ramp (pedestrian crossing points)")
    action: bpy.props.EnumProperty(name="Action", default="ADD", items=[
        ("ADD", "Add", ""), ("REMOVE", "Remove nearest", ""), ("CLEAR", "Remove all", "")])

    def execute(self, context):
        curve = BOBBIN_OT_road_section._road(context)
        if curve is None:
            self.report({"ERROR"}, "Select a road curve built with Road From Curve")
            return {"CANCELLED"}
        params = json.loads(curve[PARAMS])
        items = list(params.get("dropped") or [])
        if self.action == "CLEAR":
            items = []
        elif self.action == "REMOVE":
            if not items:
                self.report({"ERROR"}, f"{curve.name} has no dropped kerbs")
                return {"CANCELLED"}
            mid = (self.start + self.end) / 2
            items.remove(min(items, key=lambda d: abs((float(d["from"]) + float(d["to"])) / 2 - mid)))
        else:
            if self.end - self.start < 0.5:
                self.report({"ERROR"}, "a dropped kerb needs To at least 0.5 m after From")
                return {"CANCELLED"}
            for side in (("left", "right") if self.side == "both" else (self.side,)):
                items.append({"side": side, "from": round(self.start, 3), "to": round(self.end, 3),
                              "tactile": bool(self.tactile)})
        params["dropped"] = items
        if not items:
            del params["dropped"]
        report = rebuild_network(context, properties.engine_dir(), overrides={curve.name: params})
        report_network(self, report, curve.name)
        if not report["committed"]:
            return {"CANCELLED"}
        self.report({"INFO"}, f"{curve.name}: {len(items)} dropped kerb range(s)")
        return {"FINISHED"}


ISLAND_OF = "bobbin_roundabout_island"


class BOBBIN_OT_roundabout(bpy.types.Operator):
    """Build a roundabout at the 3D cursor: a one-way clockwise circulatory carriageway (a closed road, so the road
    network builds it) with an outer footway, an overrun apron and a raised grass central island. Selected road
    curves are trimmed to end at the roundabout and join it as entries with kerb returns and give-way lines"""
    bl_idname = "bobbin.roundabout"
    bl_label = "Roundabout"
    bl_options = {"REGISTER", "UNDO"}
    diameter: FloatProperty(name="Inscribed diameter (m)", default=R.ROUNDABOUT["diameter"], min=20.0, max=120.0,
                            description="Outer kerb to outer kerb (a configurable default, not a design standard)")
    width: FloatProperty(name="Circulatory width (m)", default=R.ROUNDABOUT["width"], min=5.0, max=15.0)
    footway: FloatProperty(name="Outer footway (m)", default=R.ROUNDABOUT["footway"], min=0.0, max=6.0)
    apron: FloatProperty(name="Overrun apron (m)", default=R.ROUNDABOUT["apron"], min=0.0, max=4.0)

    def execute(self, context):
        centre = tuple(context.scene.cursor.location)
        approaches = [o for o in context.selected_objects if o.type == "CURVE" and o.get(PARAMS)
                      and not o.get(ISLAND_OF)]
        rc = self.diameter / 2 - self.width / 2
        trimmed = {}
        for o in approaches:
            sp = o.data.splines[0] if o.data.splines else None
            if sp is None or sp.type != "POLY":
                self.report({"ERROR"}, f"{o.name}: approach roads must be poly curves (Curve > Convert > Poly)")
                return {"CANCELLED"}
            try:
                trimmed[o.name] = R.trim_to_circle(centreline(o), centre, rc + self.width / 2)
            except ValueError as error:
                self.report({"ERROR"}, f"{o.name}: {error}")
                return {"CANCELLED"}
        ends = [pts[-1] if end == "end" else pts[0] for pts, end in trimmed.values()]
        try:
            ring_pts = R.roundabout_ring(centre, self.diameter, self.width, R.ROUNDABOUT["segments"],
                                         start=R.ring_start(centre, ends))
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        cu = bpy.data.curves.new("Roundabout", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        sp.points.add(len(ring_pts) - 1)
        for q, co in zip(sp.points, ring_pts):
            q.co = (*co, 1.0)
        ring = bpy.data.objects.new("Roundabout", cu)
        context.collection.objects.link(ring)
        params = {"width": self.width, "pavement": max(self.footway, self.apron), "pavement_left": self.footway,
                  "pavement_right": self.apron, "kerb": 0.125, "crossfall": 0.02, "oneway": True, "lanes": 1,
                  "centre": "none", "edges": False, "preset": "roundabout", "step": 2.0, "roundabout": True}
        overrides = {ring.name: params}
        old_points = {}
        for name, (pts, _) in trimmed.items():
            o = bpy.data.objects[name]
            old_points[name] = centreline(o)                      # world space, to restore on failure
            _set_curve_points(o, pts)
            overrides[name] = json.loads(o[PARAMS])
        ring["bobbin_road_options"] = json.dumps({"markings": True, "furniture": False})
        report = rebuild_network(context, properties.engine_dir(), overrides=overrides)
        report_network(self, report, ring.name)
        if not report["committed"]:
            for name, pts in old_points.items():                 # nothing changed: put the approaches back
                _set_curve_points(bpy.data.objects[name], pts)
            bpy.data.objects.remove(ring)
            return {"CANCELLED"}
        verts, faces, uvs = R.island_mesh(centre, rc - self.width / 2 - self.apron, centre[2])
        mesh = bpy.data.meshes.new(f"{ring.name} island")
        mesh.from_pydata(verts, [], faces)
        uvl = mesh.uv_layers.new(name="UVMap")
        for poly, corner in zip(mesh.polygons, uvs):
            for li, c in zip(poly.loop_indices, corner):
                uvl.data[li].uv = c
        mesh.materials.append(scenesvc.ensure_library_material("grass", properties.engine_dir()))
        mesh[ASSET] = new_uuid()
        island = bpy.data.objects.new(f"{ring.name} island", mesh)
        island[PLACEMENT] = new_uuid()
        island[ISLAND_OF] = ring.name
        context.collection.objects.link(island)
        entries = sum(1 for j in report.get("plan", {}).get("junctions", []) if ring.name in j["roads"])
        self.report({"INFO"}, f"{ring.name}: {self.diameter:g} m roundabout, {entries} entr{'y' if entries == 1 else 'ies'}"
                              f" ({len(trimmed)} approach road(s) trimmed to it)")
        return {"FINISHED"}


EDGE_OF = "bobbin_road_edge_of"


class BOBBIN_OT_road_edge_curves(bpy.types.Operator):
    """Curves along the active road's kerb lines (and pavement backs) that follow its cross-section changes: repeat
    registered kerb, edging or wall assets along them (Infrastructure > Repeat Along Curve) - the assets are placed
    at their own size, never stretched, wherever the road widens or narrows. Re-running updates the curves"""
    bl_idname = "bobbin.road_edge_curves"
    bl_label = "Road Edge Curves"
    bl_options = {"REGISTER", "UNDO"}
    backs: bpy.props.BoolProperty(name="Pavement backs too", default=False)

    def execute(self, context):
        curve = BOBBIN_OT_road_section._road(context)
        if curve is None:
            self.report({"ERROR"}, "Select a road curve built with Road From Curve")
            return {"CANCELLED"}
        params = json.loads(curve[PARAMS])
        try:
            pts = R.road_points(centreline(curve), params)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        made = []
        for side, label in ((1, "left"), (-1, "right")):
            for at in ("kerb", "back") if self.backs else ("kerb",):
                key = f"{curve.name}|{label}|{at}"
                line = R.edge_line(pts, params, side, at=at)
                obj = next((o for o in bpy.data.objects if o.get(EDGE_OF) == key), None)
                cu = bpy.data.curves.new(f"{curve.name} {at} {label}", "CURVE")
                cu.dimensions = "3D"
                sp = cu.splines.new("POLY")
                sp.points.add(len(line) - 1)
                for p, co in zip(sp.points, line):
                    p.co = (*co, 1.0)
                if obj is None:
                    obj = bpy.data.objects.new(cu.name, cu)
                    obj[EDGE_OF] = key
                    context.scene.collection.objects.link(obj)
                else:
                    old, obj.data = obj.data, cu
                    if old.users == 0:
                        bpy.data.curves.remove(old)
                obj.matrix_world = Matrix.Identity(4)      # edge lines are in world space
                made.append(obj.name)
        self.report({"INFO"}, f"{len(made)} edge curve(s): " + ", ".join(made))
        return {"FINISHED"}


class BOBBIN_OT_rebuild_roads(bpy.types.Operator):
    """Rebuild every road and junction from its curve (after editing curves or repairing alignments). The whole
    network is planned and validated first; if anything fails nothing is changed"""
    bl_idname = "bobbin.rebuild_roads"
    bl_label = "Rebuild Road Network"
    bl_options = {"REGISTER", "UNDO"}
    allow_regression: bpy.props.BoolProperty(
        name="Build without invalid roads", default=False,
        description="Rebuild the others even if a road that was built before is now invalid (its old meshes stay)")

    def execute(self, context):
        report = rebuild_network(context, properties.engine_dir(), allow_regression=self.allow_regression)
        report_network(self, report)
        if not report["committed"]:
            return {"CANCELLED"}
        self.report({"INFO"}, f"Rebuilt {report['roads']} road(s), {report['junctions']} junction(s), "
                              f"{report['joints']} joint(s); {len(report['refused'])} refused")
        return {"FINISHED"}


class BOBBIN_OT_repair_alignment(bpy.types.Operator):
    """Make the selected road curves buildable without hiding the change: bends are rounded to the radius the
    road needs while staying within Max offset of the original line, and heights are smoothed to the Max gradient.
    The original points are kept on the curve (Restore Original Alignment). Reports how far it moved"""
    bl_idname = "bobbin.repair_alignment"
    bl_label = "Repair Alignment"
    bl_options = {"REGISTER", "UNDO"}
    horizontal: bpy.props.BoolProperty(name="Round tight bends", default=True)
    max_offset: FloatProperty(name="Max offset", default=2.0, min=0.1, max=20.0, unit="LENGTH",
                              description="How far the road may move sideways from the original (surveyed) line")
    vertical: bpy.props.BoolProperty(name="Smooth heights", default=True)
    max_grade: FloatProperty(name="Max gradient %", default=10.0, min=1.0, max=20.0)
    smooth_m: FloatProperty(name="Smoothing length", default=15.0, min=1.0, max=100.0, unit="LENGTH")
    max_change: FloatProperty(name="Max height change", default=1.5, min=0.05, max=20.0, unit="LENGTH")
    rebuild: bpy.props.BoolProperty(name="Rebuild roads", default=True)

    def execute(self, context):
        curves = [o for o in context.selected_objects if o.type == "CURVE"]
        if not curves:
            self.report({"ERROR"}, "Select road curves")
            return {"CANCELLED"}
        changed = 0
        for c in curves:
            try:
                pts = centreline(c)
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                continue
            if c.get(ORIGINAL) is None:
                c[ORIGINAL] = json.dumps([[round(v, 4) for v in p] for p in pts])
            params = dict(R.DEFAULTS, **json.loads(c.get(PARAMS, "{}")))
            if ROAD_WIDTH_KEY in c and PARAMS not in c:
                params["width"] = float(c[ROAD_WIDTH_KEY])
            notes = []
            if self.horizontal:
                need = params["width"] / 2 + params["pavement"] + 1.0
                pts, radius, offset = N.smooth_alignment(pts, need, self.max_offset)
                notes.append(f"tightest bend {radius:.1f} m (needs {need:.1f}), moved up to {offset:.2f} m")
            if self.vertical:
                pts, grade, change = N.fit_profile(pts, self.max_grade / 100, self.smooth_m, self.max_change)
                notes.append(f"max gradient {grade * 100:.1f} %, heights changed up to {change:.2f} m")
            try:
                _set_curve_points(c, pts)
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                continue
            changed += 1
            still = R.problems(R.road_points(pts, params), params)
            level = {"WARNING"} if still else {"INFO"}
            self.report(level, f"{c.name}: " + "; ".join(notes) + (f" - still: {'; '.join(still)}" if still else ""))
        if self.rebuild and changed:
            report = rebuild_network(context, properties.engine_dir(),
                                     overrides={c.name: json.loads(c.get(PARAMS)) for c in curves if c.get(PARAMS)} or None)
            report_network(self, report)
        return {"FINISHED"} if changed else {"CANCELLED"}


class BOBBIN_OT_restore_alignment(bpy.types.Operator):
    """Put the selected road curves back on the original (surveyed) points saved by Repair Alignment"""
    bl_idname = "bobbin.restore_alignment"
    bl_label = "Restore Original Alignment"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = 0
        for c in context.selected_objects:
            if c.type == "CURVE" and c.get(ORIGINAL):
                try:
                    _set_curve_points(c, [tuple(p) for p in json.loads(c[ORIGINAL])])
                except ValueError as error:
                    self.report({"ERROR"}, str(error))
                    continue
                del c[ORIGINAL]
                n += 1
        self.report({"INFO"} if n else {"WARNING"}, f"Restored {n} curve(s)" if n else "No repaired curve selected")
        return {"FINISHED"} if n else {"CANCELLED"}


ROAD_WIDTH_KEY = "bobbin_road_width"  # set by Import OSM


def _set_curve_points(curve, pts):
    """Replace the curve's single spline by a poly spline through world-space `pts`."""
    data = curve.data
    if len(data.splines) > 1:
        raise ValueError(f"{curve.name}: the curve has {len(data.splines)} splines; separate them first (one road per curve)")
    inv = curve.matrix_world.inverted()
    data.splines.clear()
    sp = data.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for point, p in zip(sp.points, pts):
        q = inv @ Vector(p)
        point.co = (q.x, q.y, q.z, 1.0)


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

    passes: bpy.props.IntProperty(name="Repair passes", default=3, min=0, max=8,
                                  description="Refine and re-grade wherever terrain triangles still rise above the "
                                              "finished road surfaces")

    def _terrains(self, context):
        generated = (SOURCE, JUNCTION, JUNCTION_PART, FURNITURE)
        objs = [o for o in context.selected_objects if o.type == "MESH" and not any(o.get(k) for k in generated)]
        active = context.active_object
        if not objs and active is not None and active.type == "MESH" and not any(active.get(k) for k in generated):
            objs = [active]
        return objs

    def execute(self, context):
        terrains = self._terrains(context)
        if not terrains:
            self.report({"ERROR"}, "Select the terrain mesh or tiles (not roads)")
            return {"CANCELLED"}
        roads_in, refused = network_inputs(context)
        platforms = site_platforms()
        if not roads_in and not platforms:
            self.report({"ERROR"}, "No roads or building platforms: build a road with Road From Curve first")
            return {"CANCELLED"}
        plan = N.plan(roads_in) if roads_in else {"junctions": []}
        roads = [roads_in[name] for name in sorted(roads_in)]
        js = [{"x": j["x"], "y": j["y"], "radius": j["radius"], "roads": set(j["roads"])} for j in plan["junctions"]]
        surfaces = []
        for j in plan["junctions"]:
            if len(j["arms"]) >= 2:
                layout = R.junction_layout(j, j["arms"])
                if layout is not None:
                    surfaces += layout["surface"]
        road_tris = _road_top_triangles()
        lines = []
        total_left = 0
        for terrain in terrains:
            refined = 0
            if self.refine:
                try:
                    refined = self._refine(terrain, roads, js)
                except ValueError as error:
                    self.report({"ERROR"}, str(error))
                    return {"CANCELLED"}
            worst = 0.0
            left = []
            for attempt in range(self.passes + 1):
                worst = max(worst, _grade(terrain, roads, surfaces, self.embankment, platforms))
                left = R.protrusions(_terrain_triangles(terrain), road_tris)
                if not left or attempt == self.passes:
                    break
                refined += _refine_at(terrain, [(x, y) for x, y, _, _ in left])
            total_left += len(left)
            lines.append(f"{terrain.name}: largest change {worst:.2f} m, {refined} face(s) refined, "
                         + (f"{len(left)} point(s) still above a road (worst {left[0][2] - left[0][3]:.3f} m at "
                            f"{left[0][0]:.1f}, {left[0][1]:.1f})" if left else "no terrain above any road surface"))
        for line in lines:
            self.report({"WARNING"} if total_left else {"INFO"}, line)
        for name, bad in sorted(refused.items())[:5]:
            self.report({"WARNING"}, f"{name}: not graded (road not built: {'; '.join(bad)})")
        self.report({"WARNING"} if total_left else {"INFO"},
                    f"Graded {len(terrains)} terrain object(s) to {len(roads)} road(s), {len(js)} junction(s) and "
                    f"{len(platforms)} building platform(s)"
                    + (f"; {total_left} point(s) still above roads - raise Repair passes or lower Refined spacing"
                       if total_left else "; checked against the road triangles: clear"))
        return {"FINISHED"}


SOURCE_Z = "bobbin_source_z"     # per terrain vertex: surveyed / hand-edited height (world z) before grading
CONFORM_Z = "bobbin_conform_z"   # per terrain vertex: the height the last grading wrote


def _attr(mesh, name):
    a = mesh.attributes.get(name)
    if a is None or a.domain != "POINT" or a.data_type != "FLOAT":
        return None
    out = [0.0] * len(mesh.vertices)
    a.data.foreach_get("value", out)
    return out


def _set_attr(mesh, name, values):
    a = mesh.attributes.get(name)
    if a is None:
        a = mesh.attributes.new(name, "FLOAT", "POINT")
    a.data.foreach_set("value", values)


def site_platforms():
    """Level building platforms (V1.3 sloped sites) of every building in the file, in world coordinates."""
    out = []
    for o in bpy.data.objects:
        raw = o.get("bobbin_platform")
        if not raw:
            continue
        try:
            doc = json.loads(raw)
        except ValueError:
            continue
        mw = o.matrix_world
        ring = [tuple((mw @ Vector((x, y, 0.0)))[:2]) for x, y in doc.get("ring", [])]
        if len(ring) >= 3:
            out.append({"ring": ring, "z": (mw @ Vector((0.0, 0.0, float(doc.get("dz", 0.0))))).z, "name": o.name})
    return out


def _grade(terrain, roads, surfaces, embankment, platforms=()):
    """Grade one terrain object non-destructively (R.conform_base) and store the bookkeeping attributes:
    surveyed heights -> building platforms (level, V1.3) -> roads. Returns the largest height change from the
    surveyed/edited heights."""
    mesh = terrain.data
    mw = terrain.matrix_world
    inv = mw.inverted()
    world = [mw @ v.co for v in mesh.vertices]
    current = [w.z for w in world]
    source = _attr(mesh, SOURCE_Z)
    last = _attr(mesh, CONFORM_Z)
    base, new_source = R.conform_base(current, source or [None] * len(current), last or [None] * len(current))
    if platforms:
        from ..services import sites as SITE
        base = SITE.apply_platforms([(w.x, w.y, b) for w, b in zip(world, base)], platforms)
    new_z, worst = R.conform([(w.x, w.y, b) for w, b in zip(world, base)], roads, embankment=embankment, surfaces=surfaces)
    written = []
    for v, w, z in zip(mesh.vertices, world, new_z):
        v.co = inv @ Vector((w.x, w.y, z))
        written.append((mw @ v.co).z)
    mesh.update()
    _set_attr(mesh, SOURCE_Z, new_source)
    _set_attr(mesh, CONFORM_Z, written)
    return worst


def _terrain_triangles(terrain):
    mesh = terrain.data
    mesh.calc_loop_triangles()
    mw = terrain.matrix_world
    co = [tuple(mw @ v.co) for v in mesh.vertices]
    return [tuple(co[i] for i in t.vertices) for t in mesh.loop_triangles]


def _road_top_triangles():
    """World-space top-surface triangles of the generated carriageways, pavements, junction patches and corner
    pavements (markings and give-way paint excluded; the slabs' sides and bottoms excluded)."""
    out = []
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        part = o.get(PART)
        jpart = o.get(JUNCTION_PART)
        if not (part in ("road", "pavement_left", "pavement_right") or o.get(JUNCTION) or
                (jpart and '"corners"' in jpart)):
            continue
        mesh = o.data
        mesh.calc_loop_triangles()
        mw = o.matrix_world
        n3 = mw.to_3x3()
        co = [tuple(mw @ v.co) for v in mesh.vertices]
        for t in mesh.loop_triangles:
            if abs((n3 @ t.normal).normalized().z) > 0.3:   # tops and undersides; protrusions() keeps the top
                out.append(tuple(co[i] for i in t.vertices))
    return out


def _refine_at(terrain, points, cell=2.0):
    """Subdivide (once) the terrain faces whose plan bounds contain any of `points`. Returns the faces refined."""
    mw = terrain.matrix_world
    hits = {}
    for x, y in points:
        hits.setdefault((int(math.floor(x / cell)), int(math.floor(y / cell))), []).append((x, y))
    bm = bmesh.new()
    bm.from_mesh(terrain.data)
    chosen = []
    for f in bm.faces:
        ws = [mw @ v.co for v in f.verts]
        x0, x1 = min(w.x for w in ws), max(w.x for w in ws)
        y0, y1 = min(w.y for w in ws), max(w.y for w in ws)
        found = False
        for gx in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
            for gy in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                if any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in hits.get((gx, gy), ())):
                    found = True
                    break
            if found:
                break
        if found:
            chosen.append(f)
    if chosen:
        edges = list({e for f in chosen for e in f.edges})
        bmesh.ops.subdivide_edges(bm, edges=edges, cuts=1, use_grid_fill=True)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        bm.to_mesh(terrain.data)
    bm.free()
    return len(chosen)


classes = (BOBBIN_OT_road_from_curve, BOBBIN_OT_rebuild_roads, BOBBIN_OT_add_marking_range, BOBBIN_OT_road_section,
           BOBBIN_OT_road_edge_curves, BOBBIN_OT_road_crossing, BOBBIN_OT_road_dropped_kerb, BOBBIN_OT_roundabout, BOBBIN_OT_repair_alignment, BOBBIN_OT_restore_alignment,
           BOBBIN_OT_conform_terrain)
