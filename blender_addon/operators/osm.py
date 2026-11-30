# SPDX-License-Identifier: GPL-3.0-or-later
"""Import OSM (V1.2): an .osm export (openstreetmap.org > Export) becomes editable building blocks (footprint
extruded to the tagged height, on the selected terrain if any) and road centreline curves (width from the
OSM tags) in the world's authoring frame - the starting point for modelling a real block by hand.
OSM data: (c) OpenStreetMap contributors, ODbL 1.0 - provenance is recorded in source/osm_provenance.json."""
import json
from pathlib import Path

import bmesh
import bpy
from bpy.props import BoolProperty, StringProperty
from mathutils import Vector

from .. import properties
from ..services import osm as O
from ..services import scene as scenesvc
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


classes = (BOBBIN_OT_import_osm, BOBBIN_OT_roads_from_selected)
