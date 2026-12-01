# SPDX-License-Identifier: GPL-3.0-or-later
"""Import OSM (V1.2): an .osm export (openstreetmap.org > Export) becomes editable building blocks (footprint
extruded to the tagged height, on the selected terrain if any) and road centreline curves (width from the
OSM tags) in the world's authoring frame - the starting point for modelling a real block by hand.
OSM data: (c) OpenStreetMap contributors, ODbL 1.0 - provenance is recorded in source/osm_provenance.json."""
import hashlib
import json
import math
from pathlib import Path

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from mathutils import Vector

from .. import properties
from ..services import buildings as BLD
from ..services import osm as O
from ..services import roads as R
from ..services import scene as scenesvc
from ..services import world as worldinfo
from ..services.common import new_uuid, read_json, write_json
from ..services.identity import ASSET, PLACEMENT

ROAD_WIDTH = "bobbin_road_width"


class BOBBIN_OT_import_osm(bpy.types.Operator):
    """Import buildings and roads from an OpenStreetMap .osm export into this world (needs the world project
    for its origin). With a terrain mesh selected, buildings and roads are placed on it"""
    bl_idname = "bobbin.import_osm"
    bl_label = "Import OSM"
    bl_options = {"REGISTER", "UNDO"}
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.osm", options={"HIDDEN"})
    footways: BoolProperty(name="Include footpaths", default=False)
    detail: EnumProperty(name="Buildings", default="BLOCKS", items=[
        ("FOOTPRINT", "Footprints (reference)", "Outline curves on the ground to model over - never published"),
        ("BLOCKS", "Plain blocks", "Plain walls and roofs at the tagged height (model the details yourself)"),
        ("DETAILED", "Storeys and windows", "Window bays with recessed glass per storey, a door, roofs from the tags")])
    clip: BoolProperty(name="Clip to area", default=True,
                       description="Skip buildings outside the selected terrain (or the project area) and cut roads "
                                   "at its edge (V1.2 placed them off the terrain, floating or buried)")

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
        area = None
        if self.clip:
            if terrain is not None:
                ws = [terrain.matrix_world @ Vector(c) for c in terrain.bound_box]
                area = (min(v.x for v in ws), min(v.y for v in ws), max(v.x for v in ws), max(v.y for v in ws))
            elif geo.get("acquire_chunks"):
                cm = info.get("chunk_m", 250)
                ch = geo["acquire_chunks"]
                area = (min(c[0] for c in ch) * cm, min(c[1] for c in ch) * cm,
                        (max(c[0] for c in ch) + 1) * cm, (max(c[1] for c in ch) + 1) * cm)
        missed = [0]

        def ground(x, y):
            if terrain is None:
                return 0.0
            hit, loc, *_ = context.scene.ray_cast(depsgraph, Vector((x, y, 10000.0)), Vector((0, 0, -1)))
            if not hit:
                missed[0] += 1
            return loc.z if hit else 0.0

        def ground_hit(x, y):
            if terrain is None:
                return 0.0, True
            hit, loc, *_ = context.scene.ray_cast(depsgraph, Vector((x, y, 10000.0)), Vector((0, 0, -1)))
            return (loc.z, True) if hit else (0.0, False)
        skipped_b, clipped_r, no_ground = 0, 0, 0
        if area is not None:
            kept = [b for b in result["buildings"] if O.inside_box(b["points"], area)]
            skipped_b = len(result["buildings"]) - len(kept)
            result["buildings"] = kept
            roads = []
            for r in result["roads"]:
                pieces = O.clip_polyline(r["points"], area)
                if len(pieces) != 1 or pieces[0] != r["points"]:
                    clipped_r += 1
                for k, piece in enumerate(pieces):
                    roads.append(dict(r, points=piece, id=r["id"] if len(pieces) == 1 else f"{r['id']}.{k + 1}"))
            result["roads"] = roads

        engine = properties.engine_dir()
        roof = scenesvc.ensure_library_material("slate", engine)
        stem = path.stem
        bcol = bpy.data.collections.new(f"OSM buildings {stem}")
        rcol = bpy.data.collections.new(f"OSM roads {stem}")
        context.scene.collection.children.link(bcol)
        context.scene.collection.children.link(rcol)
        bcol[scenesvc.COLLECTION_ID] = new_uuid()
        glass = scenesvc.ensure_library_material("glass", engine)
        door = scenesvc.ensure_library_material("wood", engine)
        lit = scenesvc.ensure_library_material("window_lit", engine)
        flat_roof = scenesvc.ensure_library_material("concrete", engine)
        ref = None
        if self.detail == "FOOTPRINT":
            ref = bpy.data.collections.new(f"OSM footprints {stem} (reference)")
            context.scene.collection.children.link(ref)
        for b in result["buildings"]:
            cx = sum(p[0] for p in b["points"]) / len(b["points"])
            cy = sum(p[1] for p in b["points"]) / len(b["points"])
            # Foundation: lowest ground under the corners and the centroid (the walls reach down to it); a building
            # with no terrain under it is reported, not floated at height 0.
            samples = [ground_hit(x, y) for x, y in b["points"] + [(cx, cy)]]
            if terrain is not None and not all(hit for _, hit in samples):
                no_ground += 1
                if self.clip:
                    continue
            base = min(z for z, hit in samples if hit) if any(hit for _, hit in samples) else 0.0
            if self.detail == "FOOTPRINT":
                cd = bpy.data.curves.new(f"osm footprint {b['id']}", "CURVE")
                cd.dimensions = "3D"
                sp = cd.splines.new("POLY")
                sp.points.add(len(b["points"]) - 1)
                for p, (x, y) in zip(sp.points, b["points"]):
                    p.co = (x - cx, y - cy, ground(x, y) - base, 1.0)
                sp.use_cyclic_u = True
                obj = bpy.data.objects.new(b["name"] or f"osm footprint {b['id']}", cd)
                obj.location = (cx, cy, base)
                obj["osm_id"] = f"way/{b['id']}"
                obj["osm_height_m"] = b["height"]
                obj["osm_levels"] = b.get("levels") or 0
                obj["foundation_m"] = round(max(z for z, _ in samples) - base, 3)
                ref.objects.link(obj)
                continue
            style, shopfront = BLD.style_for(b.get("kind"), b.get("shop", False), b.get("levels"))
            try:
                shell = BLD.building([(x - cx, y - cy) for x, y in b["points"]], b["height"], b.get("levels"),
                                     b.get("roof", "flat"), b.get("roof_height"), windows=self.detail == "DETAILED",
                                     style=style, shopfront=shopfront, lit_fraction=0.35,
                                     seed=int(hashlib.sha256(str(b["id"]).encode()).hexdigest()[:8], 16))
            except ValueError:
                continue
            seed = int(hashlib.sha256(str(b["id"]).encode()).hexdigest()[:8], 16)
            wall = scenesvc.ensure_library_material(BLD.wall_material(b.get("kind"), b.get("material"), seed), engine)
            bm = bmesh.new()
            vs = [bm.verts.new(v) for v in shell["verts"]]
            uvl = bm.loops.layers.uv.verify()
            for f, m, uv in zip(shell["faces"], shell["materials"], shell["uvs"]):
                try:
                    face = bm.faces.new([vs[i] for i in f])
                except ValueError:
                    continue
                face.material_index = m
                for loop, c in zip(face.loops, uv):
                    loop[uvl].uv = c
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])  # concave roofs, tangents
            mesh = bpy.data.meshes.new(f"osm building {b['id']}")
            bm.to_mesh(mesh)
            bm.free()
            mesh.materials.append(wall)
            mesh.materials.append(flat_roof if shell["roof"] == "flat" else roof)
            mesh.materials.append(glass)
            mesh.materials.append(door)
            mesh.materials.append(lit)
            mesh.bobbin.collision = "mesh"
            mesh[ASSET] = new_uuid()
            obj = bpy.data.objects.new(b["name"] or f"osm building {b['id']}", mesh)
            obj.location = (cx, cy, base)
            obj[PLACEMENT] = new_uuid()
            obj["osm_id"] = f"way/{b['id']}"
            obj["osm_roof"] = shell["roof"]
            obj["osm_style"] = style + (" + shopfront" if shopfront else "")
            obj["foundation_m"] = round(max(z for z, _ in samples) - base, 3)  # slope across the footprint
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
            obj["osm_oneway"] = bool(r.get("oneway", False))
            rcol.objects.link(obj)
        prov_path = Path(world) / "source" / "osm_provenance.json"
        prov = read_json(prov_path, {"imports": []}) or {"imports": []}
        prov["imports"].append(O.provenance(path.name, result))
        prov_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(prov_path, prov)
        for w in result["warnings"][:5]:
            self.report({"WARNING"}, w)
        if skipped_b or clipped_r or no_ground:
            self.report({"WARNING"}, f"Area: {skipped_b} building(s) outside skipped, {clipped_r} road(s) cut at the edge, "
                                     f"{no_ground} building(s) without terrain under every corner "
                                     + ("skipped" if self.clip else "placed at the lowest ground found"))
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
        from . import roads as road_ops
        # V1.3: one network rebuild (planned and validated as a whole) instead of building each road twice; split
        # OSM ways become joints, not junctions.
        overrides = {}
        for c in curves:
            prm = json.loads(c.get(road_ops.PARAMS, "{}")) if c.get(road_ops.PARAMS) else {}
            if not prm:
                prm = {"width": float(c.get(ROAD_WIDTH, 7.3)),
                       "pavement": 0.0 if c.get("osm_highway") in ("footway", "path", "cycleway") else 2.0}
            overrides[c.name] = prm
        report = road_ops.rebuild_network(context, properties.engine_dir(), overrides=overrides, allow_regression=True)
        road_ops.report_network(self, report)
        if not report["committed"]:
            return {"CANCELLED"}
        built = len([c for c in curves if c.name not in report["refused"]])
        self.report({"INFO"}, f"Built {built} road(s), {report['junctions']} junction(s), {report['joints']} joint(s); "
                              f"{len([c for c in curves if c.name in report['refused']])} refused (Repair Alignment)")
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


def _new_feature(context, name, role, location, yaw):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "SINGLE_ARROW"
    obj.bobbin.role = role
    obj[scenesvc.FEATURE_ID] = new_uuid()
    obj.location = location
    obj.rotation_euler = (0.0, 0.0, yaw)  # +Y arrow = heading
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
    detail: EnumProperty(name="Buildings", default="DETAILED", items=[
        ("DETAILED", "Storeys and windows", "Window bays with recessed glass per storey, a door, roofs from the tags"),
        ("BLOCKS", "Plain blocks", "Plain walls and roofs")])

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
        if bpy.ops.bobbin.import_osm(filepath=str(path), footways=self.footways, detail=self.detail) != {"FINISHED"}:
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
        # spawn on the pavement nearest the centre, facing along the road; a car parked by the kerb ahead
        net = road_ops.road_network(context)
        best = None
        for name, (pts, prm) in net.items():
            d, _, _ = R.nearest_on_polyline(pts, 0.0, 0.0)
            if best is None or d < best[0]:
                best = (d, name, pts, dict(R.DEFAULTS, **prm))
        spawn = next((o for o in context.scene.objects if o.bobbin.role == "SPAWN"), None)
        has_car = any(o.bobbin.role == "VEHICLE" for o in context.scene.objects)
        if best is not None:
            _, _, pts, prm = best
            fr = R.frames(pts)
            k = min(range(len(pts)), key=lambda i: math.hypot(pts[i][0], pts[i][1]))
            (px, py, pz), (tx, ty), (nx, ny) = fr[k]
            yaw = math.atan2(-tx, ty)
            if spawn is None:
                off = prm["width"] / 2 + prm["pavement"] / 2 if prm["pavement"] > 0 else 0.0
                lift = (prm["kerb"] - prm["crossfall"] * prm["width"] / 2
                        + prm["pavement_fall"] * prm["pavement"] / 2) if off else 0.0
                spawn = _new_feature(context, "spawn", "SPAWN", (px + nx * off, py + ny * off, pz + lift + 0.1), yaw)
            if not has_car and prm["width"] >= 5.0:
                ahead = min(len(pts) - 1, k + max(1, int(round(8.0 / prm["step"]))))  # ~8 m along the road
                (qx, qy, qz), (ux, uy), (mx, my) = fr[ahead]
                lane = prm["width"] / 2 - 1.1   # parked by the kerb on the left (UK)
                car = _new_feature(context, "vehicle hatchback", "VEHICLE",
                                   (qx + mx * lane, qy + my * lane, qz - prm["crossfall"] * lane + 0.05), math.atan2(-ux, uy))
                car.empty_display_type = "ARROWS"
                car.empty_display_size = 2.0
                car.bobbin.vehicle_definition = "hatchback"
        if spawn is None:
            _new_feature(context, "spawn", "SPAWN", (0.0, 0.0, 1.0), 0.0)
        _select_only(context, [terrain])
        self.report({"INFO"}, f"Real-world block ready: {built} road(s) built, terrain conformed, spawn and a parked car placed. "
                              "Model over the building blocks as you like, then Publish & Play")
        return {"FINISHED"}


classes = (BOBBIN_OT_import_osm, BOBBIN_OT_roads_from_selected, BOBBIN_OT_osm_block)
