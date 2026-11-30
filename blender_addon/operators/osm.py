# SPDX-License-Identifier: GPL-3.0-or-later
"""Import OSM (V1.2): an .osm export (openstreetmap.org > Export) becomes editable building blocks (footprint
extruded to the tagged height, on the selected terrain if any) and road centreline curves (width from the
OSM tags) in the world's authoring frame - the starting point for modelling a real block by hand.
OSM data: (c) OpenStreetMap contributors, ODbL 1.0 - provenance is recorded in source/osm_provenance.json."""
import json
import math
from pathlib import Path

import bmesh
import bpy
from bpy.props import BoolProperty, StringProperty
from mathutils import Vector

from .. import properties
from ..services import osm as O
from ..services import roads as R
from ..services import scene as scenesvc
from ..services import world as worldinfo
from ..services.common import new_uuid, read_json, write_json
from ..services.identity import ASSET, PLACEMENT

ROAD_WIDTH = "bobbin_road_width"


def _uv_box(bm, scale=2.0):
    uv = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        axis = max(range(3), key=lambda k: abs(n[k]))
        a, b = [(1, 2), (0, 2), (0, 1)][axis]
        for loop in face.loops:
            loop[uv].uv = (loop.vert.co[a] / scale, loop.vert.co[b] / scale)


class BOBBIN_OT_import_osm(bpy.types.Operator):
    """Import buildings and roads from an OpenStreetMap .osm export into this world (needs the world project
    for its origin). With a terrain mesh selected, buildings and roads are placed on it"""
    bl_idname = "bobbin.import_osm"
    bl_label = "Import OSM"
    bl_options = {"REGISTER", "UNDO"}
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.osm", options={"HIDDEN"})
    footways: BoolProperty(name="Include footpaths", default=False)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        world = properties.world_dir(context)
        if not world or not (Path(world) / "world.json").is_file():
            self.report({"ERROR"}, "Set the world project first (its origin places the OSM data)")
            return {"CANCELLED"}
        info = read_json(Path(world) / "world.json")
        geo = read_json(Path(world) / "geo.json", {}) or {}
        shift = geo.get("vector_alignment_offset_m") or [0.0, 0.0]  # Castlefield-style fitted shift, if any
        path = Path(bpy.path.abspath(self.filepath))
        try:
            data = path.read_bytes()
            result = O.parse(data, info["origin_e"] - shift[0], info["origin_n"] - shift[1], self.footways)
        except (OSError, ValueError, KeyError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        terrain = context.active_object if context.active_object and context.active_object.type == "MESH" else None
        depsgraph = context.evaluated_depsgraph_get()

        def ground(x, y):
            if terrain is None:
                return 0.0
            hit, loc, *_ = context.scene.ray_cast(depsgraph, Vector((x, y, 10000.0)), Vector((0, 0, -1)))
            return loc.z if hit else 0.0

        engine = properties.engine_dir()
        walls = scenesvc.ensure_library_material("brick", engine)
        roof = scenesvc.ensure_library_material("slate", engine)
        stem = path.stem
        bcol = bpy.data.collections.new(f"OSM buildings {stem}")
        rcol = bpy.data.collections.new(f"OSM roads {stem}")
        context.scene.collection.children.link(bcol)
        context.scene.collection.children.link(rcol)
        bcol[scenesvc.COLLECTION_ID] = new_uuid()
        for b in result["buildings"]:
            base = min(ground(x, y) for x, y in b["points"])
            cx = sum(p[0] for p in b["points"]) / len(b["points"])
            cy = sum(p[1] for p in b["points"]) / len(b["points"])
            bm = bmesh.new()
            vs = [bm.verts.new((x - cx, y - cy, 0.0)) for x, y in b["points"]]
            try:
                face = bm.faces.new(vs)
            except ValueError:
                bm.free()
                continue
            face.normal_update()
            if face.normal.z > 0:
                face.normal_flip()  # bottom faces down
            ext = bmesh.ops.extrude_face_region(bm, geom=[face])
            top = [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]
            bmesh.ops.translate(bm, vec=(0, 0, b["height"]), verts=top)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            for f in bm.faces:
                f.material_index = 1 if abs(f.normal.z) > 0.9 else 0
            _uv_box(bm)
            mesh = bpy.data.meshes.new(f"osm building {b['id']}")
            bm.to_mesh(mesh)
            bm.free()
            mesh.materials.append(walls)
            mesh.materials.append(roof)
            mesh.bobbin.collision = "mesh"
            mesh[ASSET] = new_uuid()
            obj = bpy.data.objects.new(b["name"] or f"osm building {b['id']}", mesh)
            obj.location = (cx, cy, base)
            obj[PLACEMENT] = new_uuid()
            obj["osm_id"] = f"way/{b['id']}"
            bcol.objects.link(obj)
        for r in result["roads"]:
            cd = bpy.data.curves.new(f"osm road {r['id']}", "CURVE")
            cd.dimensions = "3D"
            sp = cd.splines.new("POLY")
            sp.points.add(len(r["points"]) - 1)
            for p, (x, y) in zip(sp.points, r["points"]):
                p.co = (x, y, ground(x, y), 1.0)
            obj = bpy.data.objects.new(r["name"] or f"osm road {r['id']}", cd)
            obj[ROAD_WIDTH] = r["width"]
            obj["osm_id"] = f"way/{r['id']}"
            obj["osm_highway"] = r["highway"]
            rcol.objects.link(obj)
        prov_path = Path(world) / "source" / "osm_provenance.json"
        prov = read_json(prov_path, {"imports": []}) or {"imports": []}
        prov["imports"].append(O.provenance(path.name, result))
        prov_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(prov_path, prov)
        for w in result["warnings"][:5]:
            self.report({"WARNING"}, w)
        self.report({"INFO"}, f"OSM: {len(result['buildings'])} buildings, {len(result['roads'])} road centrelines "
                              f"(c) OpenStreetMap contributors (ODbL). Select road curves > Roads From Selected Curves")
        return {"FINISHED"}


class BOBBIN_OT_roads_from_selected(bpy.types.Operator):
    """Build roads for every selected curve (width from the OSM tags when imported), then conform the terrain"""
    bl_idname = "bobbin.roads_from_selected"
    bl_label = "Roads From Selected Curves"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        curves = [o for o in context.selected_objects if o.type == "CURVE"]
        if not curves:
            self.report({"ERROR"}, "Select road curves (e.g. the 'OSM roads' collection)")
            return {"CANCELLED"}
        built, failed = 0, []
        ok = []
        # Two passes: build every road, then rebuild them all once the network is complete so every road
        # leaves room for every junction (linear, unlike rebuilding neighbours after each road).
        for rebuild in (False, True):
            for c in (ok if rebuild else curves):
                for o in context.selected_objects:
                    o.select_set(False)
                c.select_set(True)
                context.view_layer.objects.active = c
                try:
                    r = bpy.ops.bobbin.road_from_curve(width=float(c.get(ROAD_WIDTH, 7.3)), update_neighbours=False,
                                                       pavement=0.0 if c.get("osm_highway") in ("footway", "path", "cycleway") else 2.0)
                except RuntimeError as error:
                    if not rebuild:
                        failed.append(f"{c.name}: {str(error).splitlines()[0][:120]}")
                    continue
                if not rebuild and r == {"FINISHED"}:
                    ok.append(c)
                    built += 1
        for f in failed[:10]:
            self.report({"WARNING"}, f)
        self.report({"INFO"}, f"Built {built} road(s); {len(failed)} refused (see warnings)")
        return {"FINISHED"} if built else {"CANCELLED"}


def _make_terrain(context, bounds, engine, margin=40.0, spacing=4.0, max_cells=300):
    """Flat grass terrain covering the OSM bounds (+ margin), as an ordinary placement."""
    x0, y0, x1, y1 = bounds[0] - margin, bounds[1] - margin, bounds[2] + margin, bounds[3] + margin
    step = max(spacing, (x1 - x0) / max_cells, (y1 - y0) / max_cells)
    nx, ny = max(2, int(math.ceil((x1 - x0) / step)) + 1), max(2, int(math.ceil((y1 - y0) / step)) + 1)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    bm = bmesh.new()
    grid = [[bm.verts.new((x0 + i * step - cx, y0 + j * step - cy, 0.0)) for i in range(nx)] for j in range(ny)]
    for j in range(ny - 1):
        for i in range(nx - 1):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:
        for loop in f.loops:
            loop[uv].uv = ((loop.vert.co.x + cx) / 4, (loop.vert.co.y + cy) / 4)
    mesh = bpy.data.meshes.new("terrain")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(scenesvc.ensure_library_material("grass", engine))
    mesh.bobbin.collision = "mesh"
    mesh[ASSET] = new_uuid()
    obj = bpy.data.objects.new("terrain", mesh)
    obj.location = (cx, cy, 0.0)
    obj[PLACEMENT] = new_uuid()
    context.scene.collection.objects.link(obj)
    return obj


def _select_only(context, objects):
    for o in context.selected_objects:
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    context.view_layer.objects.active = objects[0] if objects else None


class BOBBIN_OT_osm_block(bpy.types.Operator):
    """One step from an OpenStreetMap export to a playable block: sets the world origin from the data (new
    worlds), makes a terrain (unless one is selected), imports buildings and roads, builds every road with its
    junctions, conforms the terrain and adds a spawn on a pavement. Then Publish & Play"""
    bl_idname = "bobbin.osm_block"
    bl_label = "Real-World Block From OSM"
    bl_options = {"REGISTER", "UNDO"}
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.osm", options={"HIDDEN"})
    footways: BoolProperty(name="Include footpaths", default=False)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        from . import roads as road_ops
        world = properties.world_dir(context)
        if not world or not (Path(world) / "world.json").is_file():
            self.report({"ERROR"}, "Create the world first: Author > New World Project (an empty folder)")
            return {"CANCELLED"}
        path = Path(bpy.path.abspath(self.filepath))
        try:
            data = path.read_bytes()
            centre = O.centre_bng(data)
        except (OSError, ValueError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        doc_path = Path(world) / "world.json"
        doc = read_json(doc_path)
        published = (Path(world) / "store" / "active").is_file()
        if (doc.get("origin_e", 0.0), doc.get("origin_n", 0.0)) == (0.0, 0.0):
            if published:
                self.report({"ERROR"}, "This world is fictional (origin 0, 0) and already published: make a New World "
                                       "Project for real-world data")
                return {"CANCELLED"}
            doc["origin_e"], doc["origin_n"] = centre
            write_json(doc_path, doc)
            worldinfo.clear_cache()
            self.report({"INFO"}, f"World origin set to National Grid {centre[0]:.0f} E, {centre[1]:.0f} N (the block's centre)")
        engine = properties.engine_dir()
        active = context.active_object
        terrain = active if active is not None and active.type == "MESH" and not active.get("osm_id") \
            and not active.get(road_ops.SOURCE) else None
        if terrain is None:
            try:
                result = O.parse(data, doc["origin_e"], doc["origin_n"], self.footways)
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
            terrain = _make_terrain(context, result["bounds"], engine)
        before = {o.name for o in bpy.data.objects}
        _select_only(context, [terrain])
        if bpy.ops.bobbin.import_osm(filepath=str(path), footways=self.footways) != {"FINISHED"}:
            return {"CANCELLED"}
        curves = [o for o in bpy.data.objects if o.name not in before and o.type == "CURVE" and o.get("osm_id")]
        built = 0
        if curves:
            _select_only(context, curves)
            try:
                bpy.ops.bobbin.roads_from_selected()
            except RuntimeError as error:
                self.report({"WARNING"}, str(error).splitlines()[0][:200])
            built = len({o.get(road_ops.SOURCE) for o in bpy.data.objects if o.get(road_ops.SOURCE) in {c.name for c in curves}})
            _select_only(context, [terrain])
            try:
                bpy.ops.bobbin.conform_terrain()
            except RuntimeError as error:
                self.report({"WARNING"}, str(error).splitlines()[0][:200])
        spawn = next((o for o in context.scene.objects if o.bobbin.role == "SPAWN"), None)
        if spawn is None:
            net = road_ops.road_network(context)
            best = None
            for name, (pts, prm) in net.items():
                d, z, _ = R.nearest_on_polyline(pts, 0.0, 0.0)
                if best is None or d < best[0]:
                    best = (d, name, pts, dict(R.DEFAULTS, **prm))
            spawn = bpy.data.objects.new("spawn", None)
            spawn.empty_display_type = "SINGLE_ARROW"
            spawn.bobbin.role = "SPAWN"
            spawn[scenesvc.FEATURE_ID] = new_uuid()
            if best is not None:
                _, _, pts, prm = best
                k = min(range(len(pts)), key=lambda i: math.hypot(pts[i][0], pts[i][1]))
                (px, py, pz), (tx, ty), (nx, ny) = R.frames(pts)[k]
                off = prm["width"] / 2 + prm["pavement"] / 2 if prm["pavement"] > 0 else 0.0
                lift = (prm["kerb"] - prm["crossfall"] * prm["width"] / 2 + prm["pavement_fall"] * prm["pavement"] / 2) if off else 0.0
                spawn.location = (px + nx * off, py + ny * off, pz + lift + 0.1)
                spawn.rotation_euler = (0.0, 0.0, math.atan2(-tx, ty))
            else:
                spawn.location = (0.0, 0.0, 1.0)
            context.scene.collection.objects.link(spawn)
        _select_only(context, [terrain])
        self.report({"INFO"}, f"Real-world block ready: {built} road(s) built, terrain conformed, spawn placed. "
                              "Model over the building blocks as you like, then Publish & Play")
        return {"FINISHED"}


classes = (BOBBIN_OT_import_osm, BOBBIN_OT_roads_from_selected, BOBBIN_OT_osm_block)
