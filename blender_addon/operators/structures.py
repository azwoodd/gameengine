# SPDX-License-Identifier: GPL-3.0-or-later
"""Structures built from alignments (V1.4 brief §20-§21): masonry viaducts under railway/road alignments, and
canal / retaining walls along bank curves. Geometry: services/viaduct.py and services/walls.py (pure)."""
import json
import math
import uuid

import bmesh
import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty
from mathutils import Vector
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


def _write(coll, existing, key, sid, name, mesh_out, materials, collision="mesh"):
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
    return {"spans": len(openings), "piers": piers, "pier_heights": (min(heights), max(heights)),
            "crossings": cross, "problems": problems, "infos": infos}


classes = (BOBBIN_OT_viaduct,)
