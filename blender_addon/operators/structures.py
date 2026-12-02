# SPDX-License-Identifier: GPL-3.0-or-later
"""Structures built from alignments (V1.4 brief §20-§21): masonry viaducts under railway/road alignments, and
canal / retaining walls along bank curves. Geometry: services/viaduct.py and services/walls.py (pure)."""
import json
import math
import uuid

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from .. import properties
from ..services import viaduct as V
from ..services.identity import ASSET, PLACEMENT
from .railway import PART, RAIL_ID, curve_points, published_placements

VIADUCT = "bobbin_viaduct"            # JSON parameters on the alignment
STRUCT_ID = "bobbin_structure_id"
NS = uuid.UUID("0c7f4b1e-9d2a-4a8e-b6c1-737472756374")


def stable(*parts):
    return str(uuid.uuid5(NS, "|".join(str(p) for p in parts)))


def _material(name):
    from ..services import scene as scenesvc
    return scenesvc.ensure_library_material(name, properties.engine_dir())


def generated_collections():
    return {c.name for c in bpy.data.collections if c.get(RAIL_ID) or c.get(STRUCT_ID)}


def ground_sampler(exclude_collections, below):
    """f(x, y, z_from) -> ground z under a point from every other mesh in the scene (terrain, roads), or 0.0."""
    verts, polys = [], []
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or o.bobbin.role == "REFERENCE":
            continue
        if any(c.name in exclude_collections for c in o.users_collection):
            continue
        mw = o.matrix_world
        base = len(verts)
        verts += [mw @ v.co for v in o.data.vertices]
        polys += [[base + i for i in p.vertices] for p in o.data.polygons]
    tree = BVHTree.FromPolygons(verts, polys) if polys else None

    def ground(x, y, z_from):
        if tree is None:
            return 0.0
        hit = tree.ray_cast(Vector((x, y, z_from - below)), Vector((0, 0, -1)), 500.0)
        return hit[0].z if hit[0] is not None else 0.0
    return ground


def _write(coll, existing, key, sid, name, mesh_out, materials, collision="mesh", outward=False):
    obj = existing.pop(key, None)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(mesh_out.verts, [], mesh_out.faces)
    slots = []
    for s in mesh_out.slots:
        if s not in slots:
            slots.append(s)
    for s in slots:
        mesh.materials.append(materials[s])
    uv = mesh.uv_layers.new(name="UVMap")
    for poly, corner_uvs, s in zip(mesh.polygons, mesh_out.uvs, mesh_out.slots):
        poly.material_index = slots.index(s)
        for li, c in zip(poly.loop_indices, corner_uvs):
            uv.data[li].uv = c
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    if outward:                                     # closed parts: consistent outward winding whatever the order
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    mesh[ASSET] = stable(sid, key, "asset", len(mesh.vertices), round(sum(v.co.x + v.co.y + v.co.z for v in mesh.vertices[:50]), 3))
    mesh.bobbin.collision = collision
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        obj[PLACEMENT] = stable(sid, key, "placement")
        obj[PART] = f"{sid}|{key}"
        coll.objects.link(obj)
    else:
        old = obj.data
        obj.data = mesh
        if old.users == 0:
            bpy.data.meshes.remove(old)
    return obj


def _retire(context, leftovers):
    published = published_placements(context)
    stones = context.scene.bobbin_world.deletions
    for obj in leftovers.values():
        pid = obj.get(PLACEMENT)
        if pid in published and not any(s.target == pid for s in stones):
            s = stones.add()
            s.target, s.kind, s.label = pid, "placement", obj.name
        mesh = obj.data
        bpy.data.objects.remove(obj)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def _structure_collection(context, sid, name):
    for c in bpy.data.collections:
        if c.get(STRUCT_ID) == sid:
            return c
    c = bpy.data.collections.new(name)
    c[STRUCT_ID] = sid
    context.scene.collection.children.link(c)
    return c


def crossings(alignment, others):
    """[{"name", "station", "half_width", "surface_z", "required_m"}] where other curves cross the alignment."""
    s_line = V._lengths(alignment)
    out = []
    for obj, pts, half, required in others:
        for i in range(len(alignment) - 1):
            a, b = alignment[i], alignment[i + 1]
            for j in range(len(pts) - 1):
                c, d = pts[j], pts[j + 1]
                den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
                if abs(den) < 1e-12:
                    continue
                t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
                u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
                if 0 <= t <= 1 and 0 <= u <= 1:
                    station = s_line[i] + t * math.dist(a[:2], b[:2])
                    if any(c2["name"] == obj.name and abs(c2["station"] - station) < 0.05 for c2 in out):
                        continue                    # crossing exactly at a vertex: counted once
                    # crossing angle widens the footprint along the alignment
                    ta = Vector((b[0] - a[0], b[1] - a[1])).normalized()
                    tc = Vector((d[0] - c[0], d[1] - c[1])).normalized()
                    sin = max(abs(ta.x * tc.y - ta.y * tc.x), 0.2)
                    out.append({"name": obj.name, "station": station,
                                "half_width": half / sin, "surface_z": c[2] + (d[2] - c[2]) * u,
                                "required_m": required})
    return out


def _other_curves(context, alignment_obj, clearance):
    """Selected curves other than the alignment: roads (their carriageway + pavements), railways, plain curves."""
    out = []
    for o in context.selected_objects:
        if o is alignment_obj or o.type != "CURVE":
            continue
        half = 3.0
        if o.get("bobbin_road_params"):
            rp = json.loads(o["bobbin_road_params"]) if isinstance(o["bobbin_road_params"], str) else dict(o["bobbin_road_params"])
            half = rp.get("width", 6.0) / 2 + rp.get("pavement", 0.0) + 0.5
        elif o.get("bobbin_railway"):
            rp = json.loads(o["bobbin_railway"])
            half = (rp.get("tracks", 1) - 1) * rp.get("track_centres", 3.4) / 2 + 2.0
        out.append((o, curve_points(o), half, clearance))
    return out


class BOBBIN_OT_viaduct(bpy.types.Operator):
    """Build a masonry viaduct under the active alignment (railway or road centreline at deck level). Select the
    roads, railways or paths it crosses as well: piers keep out of them and their clearance is checked. Bricks keep
    their size whatever the span (world-metre UVs). Re-run to rebuild with new settings (IDs are kept)"""
    bl_idname = "bobbin.viaduct"
    bl_label = "Viaduct From Alignment"
    bl_options = {"REGISTER", "UNDO"}
    span: FloatProperty(name="Span (m)", default=9.144, min=2.0, max=30.0,
                        description="Default 30 ft (MSJ&AR historical average) - not a universal dimension")
    pier_width: FloatProperty(name="Pier width (m)", default=2.0, min=0.6, max=6.0)
    deck_width: FloatProperty(name="Deck width (m)", default=8.534, min=3.0, max=30.0)
    arch: EnumProperty(name="Arch", items=[("semicircular", "Semicircular", ""), ("segmental", "Segmental", "")])
    rise: FloatProperty(name="Rise (segmental, m)", default=3.0, min=0.5, max=15.0)
    crown_depth: FloatProperty(name="Crown depth (m)", default=1.2, min=0.4, max=4.0,
                               description="Deck level to the top of the arch soffit (fill + arch ring)")
    parapet_height: FloatProperty(name="Parapet (m)", default=1.1, min=0.0, max=2.0)
    clearance: FloatProperty(name="Required clearance (m)", default=5.0, min=0.0, max=20.0,
                             description="Height needed above the crossed roads/paths (configurable; not a verified standard)")
    piers: StringProperty(name="Pier stations", default="",
                          description="Optional: explicit pier centre stations in metres, e.g. 14, 30, 46.5")
    exclusions: StringProperty(name="Extra exclusions", default="",
                               description="Optional: station ranges with no piers, e.g. 20-28; 60-64")

    def invoke(self, context, event):
        a = context.active_object
        if a is not None and a.get(VIADUCT):
            for k, v in json.loads(a[VIADUCT]).items():
                if hasattr(self, k) and k not in ("piers", "exclusions"):
                    setattr(self, k, v)
            prev = json.loads(a[VIADUCT])
            self.piers = ", ".join(f"{s:g}" for s in prev.get("piers_override", []))
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        a = context.active_object
        if a is None or a.type != "CURVE":
            self.report({"ERROR"}, "Make the alignment curve (deck level) the active object")
            return {"CANCELLED"}
        params = {"span": self.span, "pier_width": self.pier_width, "deck_width": self.deck_width, "arch": self.arch,
                  "rise": self.rise if self.arch == "segmental" else None, "crown_depth": self.crown_depth,
                  "parapet_height": self.parapet_height}
        try:
            overrides = [float(t) for t in self.piers.replace(";", ",").split(",") if t.strip()]
            extra = []
            for part in self.exclusions.split(";"):
                if "-" in part:
                    x0, x1 = (float(t) for t in part.split("-", 1))
                    extra.append((min(x0, x1), max(x0, x1)))
        except ValueError:
            self.report({"ERROR"}, "Pier stations: numbers separated by commas; exclusions: ranges like 20-28; 60-64")
            return {"CANCELLED"}
        try:
            report = build_viaduct(context, a, params, overrides, extra, self.clearance)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        for p in report["problems"]:
            self.report({"WARNING"}, p)
        self.report({"INFO"}, f"viaduct: {report['spans']} spans, {len(report['piers'])} piers "
                              f"(heights {report['pier_heights'][0]:.1f}-{report['pier_heights'][1]:.1f} m), "
                              f"{len(report['crossings'])} crossing(s)")
        return {"FINISHED"}


def build_viaduct(context, align_obj, params, overrides=None, extra_exclusions=(), clearance=5.0):
    sid = align_obj.get(STRUCT_ID) or str(uuid.uuid4())
    align_obj[STRUCT_ID] = sid
    line = curve_points(align_obj)
    if len(line) < 2:
        raise ValueError("the alignment has no length")
    s_line = V._lengths(line)
    length = s_line[-1]
    cross = crossings(line, _other_curves(context, align_obj, clearance))
    exclusions = [(c["station"] - c["half_width"], c["station"] + c["half_width"]) for c in cross] + list(extra_exclusions)
    p = dict(V.DEFAULTS, **params)
    piers, problems = V.plan_piers(length, p, overrides or None, exclusions)
    coll = _structure_collection(context, sid, f"viaduct {align_obj.name}")
    existing = {o[PART].split("|", 1)[1]: o for o in coll.objects if str(o.get(PART, "")).startswith(sid + "|")}
    ground_at = ground_sampler(generated_collections() | {coll.name}, p["crown_depth"] + 0.5)

    def ground(s, x):
        q = V.to_world(line, s_line, s, x, 0.0)
        return ground_at(q[0], q[1], q[2])
    mats = {"brick": _material("brick"), "brick_arch": _material("brick"), "stone_trim": _material("sandstone")}
    openings = V.spans(length, piers, p)
    infos = []
    centres = [None] + piers + [None]
    for k, op in enumerate(openings):
        left = centres[k] if centres[k] is not None else None
        right = centres[k + 1] if centres[k + 1] is not None else None
        m, info = V.span_mesh(line, s_line, op, left, right, ground, p)
        _write(coll, existing, f"span/{k}", sid, f"{align_obj.name} span {k + 1}", m, mats)
        infos.append(info)
    for key, s_from, s_to, end in (("abutment/start", 0.0, openings[0][0], 0.0),
                                   ("abutment/end", openings[-1][1], length, length)):
        m = V.abutment_mesh(line, s_line, s_from, s_to, end, ground, p)
        _write(coll, existing, key, sid, f"{align_obj.name} {key.replace('/', ' ')}", m, mats)
    _retire(context, existing)
    problems += V.clearance(infos, cross)
    problems += [f"span {k + 1}: {i['note']}" for k, i in enumerate(infos) if i.get("note")]
    heights = [pi["height_m"] for i in infos for pi in i["piers"]]
    align_obj[VIADUCT] = json.dumps(dict(params, piers_override=list(overrides or []),
                                         exclusions=[list(e) for e in extra_exclusions], clearance=clearance))
    if BRIDGE in align_obj:                         # it was a steel / concrete bridge before
        del align_obj[BRIDGE]
    return {"spans": len(openings), "piers": piers, "pier_heights": (min(heights), max(heights)),
            "crossings": cross, "problems": problems, "infos": infos}


# ---- steel and concrete bridges (V1.4 brief §20) --------------------------------------------------------------
BRIDGE = "bobbin_bridge"                # JSON parameters on the alignment


def build_bridge(context, align_obj, family, params, overrides=None, extra_exclusions=(), clearance=5.0):
    """Steel plate-girder, steel lattice or concrete bridge under the alignment (deck level). Stable part keys
    (bridge/span/k, bridge/pier/k, bridge/abutment/...) so rebuilds keep IDs; switching from a viaduct (or another
    family) on the same alignment retires the old parts."""
    from ..services import bridges as B
    sid = align_obj.get(STRUCT_ID) or str(uuid.uuid4())
    align_obj[STRUCT_ID] = sid
    line = curve_points(align_obj)
    if len(line) < 2:
        raise ValueError("the alignment has no length")
    s_line = V._lengths(line)
    length = s_line[-1]
    p = B.params_for(family, params)
    if length < 2 * p["abutment"] + 4.0:
        raise ValueError(f"the alignment is {length:.1f} m long: too short for two {p['abutment']:g} m abutments")
    cross = crossings(line, _other_curves(context, align_obj, clearance))
    exclusions = [(c["station"] - c["half_width"], c["station"] + c["half_width"]) for c in cross] + list(extra_exclusions)
    piers, openings, problems = B.plan(length, p, overrides or None, exclusions)
    coll = _structure_collection(context, sid, f"{family.replace('_', ' ')} bridge {align_obj.name}")
    existing = {o[PART].split("|", 1)[1]: o for o in coll.objects if str(o.get(PART, "")).startswith(sid + "|")}
    ground_at = ground_sampler(generated_collections() | {coll.name}, B.structure_depth(p) + 0.5)

    def ground(s, x):
        q = V.to_world(line, s_line, s, x, 0.0)
        return ground_at(q[0], q[1], q[2])
    mats = {"steel": _material("metal"), "concrete": _material("concrete"), "brick": _material("brick"),
            "stone_trim": _material("sandstone"), "joint": _material("metal")}
    infos, heights = [], []
    for k, (s0, s1) in enumerate(openings):
        m, info = B.span_mesh(line, s_line, s0, s1, p)
        _write(coll, existing, f"bridge/span/{k}", sid, f"{align_obj.name} span {k + 1}", m, mats, outward=True)
        infos.append(info)
    for k, s in enumerate(piers):
        m, info = B.supports_mesh(line, s_line, s, ground, p)
        _write(coll, existing, f"bridge/pier/{k}", sid, f"{align_obj.name} pier {k + 1}", m, mats, outward=True)
        heights.append(info["height_m"])
        if info["height_m"] < p["min_pier"]:
            problems.append(f"pier {k + 1} at {s:.1f} m is only {info['height_m']:.2f} m tall: the deck is too low "
                            "for this family's structure depth here")
    for key, s_from, s_to in (("bridge/abutment/start", 0.0, p["abutment"]),
                              ("bridge/abutment/end", length - p["abutment"], length)):
        m = B.abutment(line, s_line, s_from, s_to, ground, p)
        _write(coll, existing, key, sid, f"{align_obj.name} {key.split('/')[-1]} abutment", m, mats, outward=True)
    _retire(context, existing)
    problems += B.clearance(infos, cross, line, s_line)
    align_obj[BRIDGE] = json.dumps(dict(params, family=family, piers_override=list(overrides or []),
                                        exclusions=[list(e) for e in extra_exclusions], clearance=clearance))
    if VIADUCT in align_obj:
        del align_obj[VIADUCT]
    return {"family": family, "spans": len(openings), "piers": piers, "heights": heights, "crossings": cross,
            "problems": problems, "infos": infos, "soffit_m": B.structure_depth(p)}


class BOBBIN_OT_bridge(bpy.types.Operator):
    """Build a steel railway bridge (plate girders or a lattice truss, on masonry piers and abutments) or a concrete
    road bridge (box-girder deck, barriers, expansion joints, columns with crossheads) under the active alignment
    (railway or road centreline at deck level). Select the roads, railways or paths it crosses too: supports keep
    out of them and their clearance under the deck is checked. Re-run to rebuild (IDs kept)"""
    bl_idname = "bobbin.bridge"
    bl_label = "Bridge From Alignment"
    bl_options = {"REGISTER", "UNDO"}
    family: EnumProperty(name="Type", items=[
        ("steel_plate", "Steel plate girder", "Victorian railway deck girder bridge on masonry piers"),
        ("steel_lattice", "Steel lattice truss", "Through truss either side of the track; long spans"),
        ("concrete", "Concrete road bridge", "Modern box-girder deck with barriers, columns and crossheads")])
    span: FloatProperty(name="Span (m)", default=0.0, min=0.0, max=80.0,
                        description="0 = the family's default (a configurable modelling value, not a standard)")
    deck_width: FloatProperty(name="Deck width (m)", default=0.0, min=0.0, max=40.0, description="0 = family default")
    pier_width: FloatProperty(name="Support width (m)", default=0.0, min=0.0, max=8.0, description="0 = family default")
    clearance: FloatProperty(name="Required clearance (m)", default=5.0, min=0.0, max=20.0,
                             description="Height needed above the crossed roads/paths (configurable; not a verified "
                                         "standard)")
    piers: StringProperty(name="Support stations", default="",
                          description="Optional: explicit support centre stations in metres, e.g. 24, 50")
    exclusions: StringProperty(name="Extra exclusions", default="",
                               description="Optional: station ranges with no supports, e.g. 20-28; 60-64")

    def invoke(self, context, event):
        a = context.active_object
        if a is not None and a.get(BRIDGE):
            prev = json.loads(a[BRIDGE])
            for k in ("family", "span", "deck_width", "pier_width", "clearance"):
                if k in prev and prev[k] is not None:
                    setattr(self, k, prev[k])
            self.piers = ", ".join(f"{s:g}" for s in prev.get("piers_override", []))
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        a = context.active_object
        if a is None or a.type != "CURVE":
            self.report({"ERROR"}, "Make the alignment curve (deck level) the active object")
            return {"CANCELLED"}
        params = {k: (getattr(self, k) or None) for k in ("span", "deck_width", "pier_width")}
        try:
            overrides = [float(t) for t in self.piers.replace(";", ",").split(",") if t.strip()]
            extra = []
            for part in self.exclusions.split(";"):
                if "-" in part:
                    x0, x1 = (float(t) for t in part.split("-", 1))
                    extra.append((min(x0, x1), max(x0, x1)))
        except ValueError:
            self.report({"ERROR"}, "Support stations: numbers separated by commas; exclusions: ranges like 20-28; 60-64")
            return {"CANCELLED"}
        try:
            report = build_bridge(context, a, self.family, params, overrides, extra, self.clearance)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        for p in report["problems"]:
            self.report({"WARNING"}, p)
        hs = report["heights"]
        self.report({"INFO"}, f"{self.family.replace('_', ' ')} bridge: {report['spans']} span(s), "
                              f"{len(report['piers'])} support(s)" + (f" ({min(hs):.1f}-{max(hs):.1f} m tall)" if hs else "")
                    + f", {len(report['crossings'])} crossing(s)")
        return {"FINISHED"}


# ---- canal and retaining walls --------------------------------------------------------------------------
CANAL = "bobbin_canal_wall"
SURVEYED = "bobbin_surveyed_z"
GRADED_WALLS = "bobbin_graded_walls"
WATER_OF = "bobbin_canal_water_of"


def cut_terrain_along(bm, line):
    """Cut a bmesh terrain exactly along a plan polyline: each face that the segment itself crosses is bisected by
    the segment's vertical plane, so no triangle crosses the line. Vertices within 1 mm of the plane count as on it
    (the zone tolerance, walls.EDGE_TOL), so cutting the same line again adds nothing - also where another wall's
    zone line runs within millimetres of this one (walls on both banks meeting at the centreline)."""
    eps = 1e-3
    for a, b in zip(line, line[1:]):
        d = Vector((b[0] - a[0], b[1] - a[1], 0.0))
        L = d.length
        if L < 1e-6:
            continue
        d /= L
        n = Vector((d.y, -d.x, 0.0))
        geom = []
        for f in bm.faces:
            vs = f.verts
            sd = [(v.co.x - a[0]) * n.x + (v.co.y - a[1]) * n.y for v in vs]
            if max(sd) <= eps or min(sd) >= -eps:
                continue                            # entirely on one side (or touching the line at a vertex)
            # where the line enters and leaves the face: strict edge crossings and vertices already on the line
            ts = []
            for i in range(len(vs)):
                s0, s1 = sd[i], sd[i - 1]
                p0, p1 = vs[i].co, vs[i - 1].co
                if abs(s0) <= eps:
                    ts.append((p0.x - a[0]) * d.x + (p0.y - a[1]) * d.y)
                elif (s0 > eps and s1 < -eps) or (s0 < -eps and s1 > eps):
                    k = s0 / (s0 - s1)
                    ts.append((p0.x + (p1.x - p0.x) * k - a[0]) * d.x + (p0.y + (p1.y - p0.y) * k - a[1]) * d.y)
            if ts and max(min(ts), 0.0) < min(max(ts), L) - eps:
                geom.append(f)                      # the segment runs through the face's interior
        if not geom:
            continue
        edges = {e for f in geom for e in f.edges}
        verts = {v for f in geom for v in f.verts}
        bmesh.ops.bisect_plane(bm, geom=list(verts) + list(edges) + geom, plane_co=Vector((a[0], a[1], 0.0)),
                               plane_no=n, dist=eps, use_snap_center=False, clear_outer=False, clear_inner=False)


def grade_terrain(obj, walls, new=None):
    """Cut `obj` along the zone edges of the wall `new` (line, params) - far side of the water, water face, back
    face, towpath, blend, both ends - then grade every vertex against all `walls` [(line, params)] from its surveyed
    height (kept in the SURVEYED attribute, so re-grading never compounds; walls.combine is order-independent).
    Returns the protrusion count over all walls."""
    from ..services import walls as W
    mw, inv = obj.matrix_world, obj.matrix_world.inverted()
    mesh = obj.data
    if SURVEYED not in mesh.attributes:
        attr = mesh.attributes.new(SURVEYED, "FLOAT", "POINT")
        for i, v in enumerate(mesh.vertices):
            attr.data[i].value = (mw @ v.co).z
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.transform(mw)
    if new is not None:
        line, p = new[0], dict(W.DEFAULTS, **new[1])
        into = -W.side_sign(p)
        back = p["thickness"] + (p["coping_width"] - p["thickness"]) / 2
        far = back + p["towpath"] + p["blend"]
        near = p["canal_half_width"] + p["blend"]
        for dist in (-near, -p["canal_half_width"], 0.0, p["thickness"], back + p["towpath"], far):
            cut_terrain_along(bm, W.offset_line(line, into * dist) if dist else line)
        for k, j, sign in ((0, 1, 1.0), (-1, -2, -1.0)):   # across both ends of the wall, over every zone
            a, b = Vector(line[k][:2]), Vector(line[j][:2])
            fwd = ((b - a) * sign).normalized()       # the curve's direction of travel at this end
            nr = Vector((fwd.y, -fwd.x)) * into       # same right-hand normal convention as offset_line
            cut_terrain_along(bm, [(*(a - nr * near), 0.0), (*(a + nr * far), 0.0)])
        ngons = [f for f in bm.faces if len(f.verts) > 4]   # cut faces: triangulated for tangents / exporters
        if ngons:
            bmesh.ops.triangulate(bm, faces=ngons)
    boxes = [W.reach(line, params) for line, params in walls]
    layer = bm.verts.layers.float.get(SURVEYED)
    for v in bm.verts:
        surveyed = v[layer] if layer is not None else v.co.z
        x, y = v.co.x, v.co.y
        results = [W.grade(x, y, surveyed, line, params) for (line, params), (x0, y0, x1, y1) in zip(walls, boxes)
                   if x0 <= x <= x1 and y0 <= y <= y1]
        v.co.z = W.combine(results, surveyed)
    bm.transform(inv)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    mesh.calc_loop_triangles()
    tris = [tuple(tuple(mw @ mesh.vertices[i].co) for i in lt.vertices) for lt in mesh.loop_triangles]
    return sum(len(W.protrusions(tris, line, params)) for line, params in walls)


def graded_walls(context, terrain, sid=None, line=None, params=None):
    """The walls recorded on a terrain object (GRADED_WALLS: {structure id: {line, params}}), with this wall's
    entry updated and entries whose canal wall no longer exists in the scene dropped (their grading is undone by
    the next regrade)."""
    rec = json.loads(terrain.get(GRADED_WALLS, "{}"))
    live = {o.get(STRUCT_ID) for o in context.scene.objects if o.get(CANAL)}
    if sid is not None:
        live.add(sid)
        rec[sid] = {"line": [list(q) for q in line], "params": params}
    rec = {k: v for k, v in sorted(rec.items()) if k in live}
    terrain[GRADED_WALLS] = json.dumps(rec)
    return [([tuple(q) for q in v["line"]], v["params"]) for v in rec.values()]


def water_body(context, coll, name, key, ring, level, depth):
    """A WATER feature (flat polygon `ring` at `level`, `depth` deep) keyed by `key` (WATER_OF): rebuilt in place
    (same object, same feature ID) wherever it lives."""
    from ..services import scene as scenesvc
    obj = next((o for o in bpy.data.objects if o.get(WATER_OF) == key), None)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(x, y, level) for x, y in ring], [], [list(range(len(ring)))])
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        obj[WATER_OF] = key
        coll.objects.link(obj)
    else:
        old, obj.data = obj.data, mesh
        obj.name = name
        if old.users == 0:
            bpy.data.meshes.remove(old)
    obj.matrix_world = Matrix.Identity(4)
    obj.bobbin.role = "WATER"
    obj.bobbin.water_depth = depth
    obj[scenesvc.FEATURE_ID] = obj.get(scenesvc.FEATURE_ID) or str(uuid.uuid4())
    obj.display_type = "WIRE"
    context.view_layer.update()
    scenesvc.water_feature(obj)                     # raises ValueError with the reason (e.g. too many corners)
    return obj


def canal_water(context, coll, bank, sid, line, params):
    """WATER feature over the canal: from the wall's water face out to the half-width, at the water level, with
    the authored depth."""
    from ..services import walls as W
    return water_body(context, coll, f"{bank.name} water", sid, W.water_outline(line, params),
                      params["water_level"], params["depth"])


def waters_of(sid):
    """Water bodies belonging to wall `sid`: its own (key = sid) and shared ones (key = "sidA|sidB")."""
    return [o for o in bpy.data.objects if sid in str(o.get(WATER_OF, "")).split("|")]


def _remove_water(context, obj):
    """Remove a canal water body. If it is in the published revision, a feature tombstone is queued so the next
    delta removes it from the game too (otherwise a replaced body would stay published under its successor)."""
    from ..services import scene as scenesvc
    from ..services import world as worldinfo
    fid = obj.get(scenesvc.FEATURE_ID)
    if fid:
        root = properties.world_dir(context)
        active = worldinfo.active(root) if root else "none"
        index = worldinfo.read_index(root, active) if active != "none" else None
        published = {f["id"] for f in ((index or {}).get("features") or {}).get("water", [])}
        stones = context.scene.bobbin_world.deletions
        if fid in published and not any(st.target == fid for st in stones):
            st = stones.add()
            st.target, st.kind, st.label = fid, "feature:water", obj.name
    bpy.data.objects.remove(obj)


def _drop_water(context, obj, sid, keep=None):
    """Remove wall `sid`'s water body `obj`; a wall that shared it (other than `keep`, the new partner) gets its own
    water body back."""
    others = [k for k in str(obj[WATER_OF]).split("|") if k != sid]
    _remove_water(context, obj)
    for k in others:
        if k == keep:
            continue
        ob = next((x for x in context.scene.objects if x.get(STRUCT_ID) == k and x.get(CANAL)), None)
        if ob is None:
            continue
        opar = json.loads(ob[CANAL])
        if opar.get("water_surface", True):
            canal_water(context, _structure_collection(context, k, f"canal wall {ob.name}"), ob, k,
                        curve_points(ob), opar)


def canal_waters(context, coll, bank, sid, line, params):
    """The wall's water: one body shared with a facing wall on the other bank (walls.facing: no seam at the
    centreline), else its own. A pair that no longer holds (the other wall deleted or moved) is split back into
    individual bodies. Returns (water object, partner bank or None)."""
    from ..services import walls as W
    partner = None
    for other in context.scene.objects:
        osid = other.get(STRUCT_ID)
        if other.type != "CURVE" or not other.get(CANAL) or osid == sid:
            continue
        op = json.loads(other[CANAL])
        if op.get("water_surface", True) and W.facing(line, params, curve_points(other), op):
            partner = (other, osid, op)
            break
    key = "|".join(sorted([sid, partner[1]])) if partner else sid
    for o in waters_of(sid):
        if o.get(WATER_OF) != key:
            _drop_water(context, o, sid, keep=partner[1] if partner else None)
    if partner is None:
        return canal_water(context, coll, bank, sid, line, params), None
    other, osid, op = partner
    for o in [o for o in bpy.data.objects if o.get(WATER_OF) == osid]:
        _remove_water(context, o)                   # the partner's own body is replaced by the shared one
    ring = W.pair_outline(line, curve_points(other))
    obj = water_body(context, coll, f"{bank.name} + {other.name} water", key, ring, params["water_level"],
                     max(params["depth"], op["depth"]))
    return obj, other


class BOBBIN_OT_canal_wall(bpy.types.Operator):
    """Build a canal (or retaining) wall along the active curve - drawn along the bank at coping-underside level -
    with a coping and towpath; selected terrain meshes are cut exactly along the wall and graded: the water side
    to the authored bed, the bank flush under the towpath, blended back to the surveyed terrain"""
    bl_idname = "bobbin.canal_wall"
    bl_label = "Canal Wall From Curve"
    bl_options = {"REGISTER", "UNDO"}
    water_side: EnumProperty(name="Water side", items=[("left", "Left of the curve", ""), ("right", "Right of the curve", "")])
    water_level: FloatProperty(name="Water level (z)", default=0.0)
    depth: FloatProperty(name="Bed below water (m)", default=1.5, min=0.3, max=6.0,
                         description="LiDAR cannot see the canal bed: estimated or authored (artistic default)")
    thickness: FloatProperty(name="Wall thickness (m)", default=0.45, min=0.2, max=1.5)
    batter: FloatProperty(name="Batter", default=0.1, min=0.0, max=0.3)
    towpath: FloatProperty(name="Towpath width (m)", default=2.0, min=0.0, max=6.0)
    blend: FloatProperty(name="Blend (m)", default=3.0, min=0.5, max=20.0)
    canal_half_width: FloatProperty(
        name="Water width from wall (m)", default=8.0, min=1.0, max=60.0,
        description="How far the water zone reaches from the wall: the far bank, or the centreline when the far "
                    "bank has its own wall (beyond it the terrain blends back up over the blend distance)")
    water_surface: BoolProperty(name="Water surface", default=True,
                                description="Add (or update) a water body over the graded water zone")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        from ..services import walls as W
        bank = context.active_object
        if bank is None or bank.type != "CURVE":
            self.report({"ERROR"}, "Make the bank curve (coping-underside level) the active object")
            return {"CANCELLED"}
        params = {"water_side": self.water_side, "water_level": self.water_level, "depth": self.depth,
                  "thickness": self.thickness, "batter": self.batter, "towpath": self.towpath, "blend": self.blend,
                  "canal_half_width": self.canal_half_width}
        line = curve_points(bank)
        if len(line) < 2:
            self.report({"ERROR"}, "the curve has no length")
            return {"CANCELLED"}
        sid = bank.get(STRUCT_ID) or str(uuid.uuid4())
        bank[STRUCT_ID] = sid
        coll = _structure_collection(context, sid, f"canal wall {bank.name}")
        existing = {o[PART].split("|", 1)[1]: o for o in coll.objects if str(o.get(PART, "")).startswith(sid + "|")}
        verts, faces, uvs, slots = W.wall_mesh(line, params)
        out = V.MeshOut()
        out.verts, out.faces, out.uvs, out.slots = verts, faces, uvs, slots
        mats = {"brick": _material("brick"), "stone": _material("sandstone"), "setts": _material("cobble")}
        _write(coll, existing, "wall", sid, f"{bank.name} wall", out, mats)
        if self.towpath > 0:
            a, b = W.towpath_line(line, params)
            tp = V.MeshOut()
            s = V._lengths(a)
            flip = W.side_sign(params) > 0
            for i in range(len(a) - 1):
                q = [a[i], a[i + 1], b[i + 1], b[i]]
                uv = [(0, s[i]), (0, s[i + 1]), (self.towpath, s[i + 1]), (self.towpath, s[i])]
                tp.quad(q[::-1] if not flip else q, uv[::-1] if not flip else uv, "setts")
            _write(coll, existing, "towpath", sid, f"{bank.name} towpath", tp, mats)
        _retire(context, existing)
        terrain = [o for o in context.selected_objects if o.type == "MESH" and o is not bank
                   and not any(c.get(STRUCT_ID) or c.get(RAIL_ID) for c in o.users_collection)]
        bad = 0
        for t in terrain:
            bad += grade_terrain(t, graded_walls(context, t, sid, line, params), (line, params))
        params["water_surface"] = bool(self.water_surface)
        bank[CANAL] = json.dumps(params)
        shared = None
        if self.water_surface:
            try:
                _, shared = canal_waters(context, coll, bank, sid, line, params)
            except ValueError as error:
                self.report({"WARNING"}, f"water surface not added: {error}")
        else:
            for o in waters_of(sid):
                _drop_water(context, o, sid)
        if shared is not None:
            self.report({"INFO"}, f"one water body with {shared.name} (facing wall on the other bank)")
        if terrain and bad:
            self.report({"WARNING"}, f"{bad} terrain triangle(s) still cross the wall or the water zone")
        self.report({"INFO"}, f"canal wall {V._lengths(line)[-1]:.0f} m; {len(terrain)} terrain mesh(es) cut and "
                              f"graded, {bad} protrusion(s)" if terrain else
                    "canal wall built (select terrain meshes too to cut and grade them)")
        return {"FINISHED"}


classes = (BOBBIN_OT_viaduct, BOBBIN_OT_bridge, BOBBIN_OT_canal_wall)
