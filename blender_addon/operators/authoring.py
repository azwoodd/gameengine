# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-first authoring (V1.2): new world project, water bodies, water exits, vehicle spawns and the
development test world. Every control here is backed by the publish path (services/scene.gather) and the
runtime (water swimming and vehicle physics), see docs/v1.2/WORLDBUILDER_V1.2.md."""
from pathlib import Path

import bpy
import bmesh
from bpy.props import FloatProperty, StringProperty

from .. import properties
from ..services import authoring
from ..services import scene as scenesvc
from ..services import testworld
from ..services import world as worldinfo
from ..services.common import new_uuid


def _link(context, obj, parent=None):
    collection = context.collection
    if parent is not None and parent.users_collection:
        collection = parent.users_collection[0]
    collection.objects.link(obj)
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


class BOBBIN_OT_new_world(bpy.types.Operator):
    """Create a new, empty Blender-authored world project (world.json, source/, store/) in an empty folder
    and make it this scene's world project"""
    bl_idname = "bobbin.new_world"
    bl_label = "New World Project"
    bl_options = {"REGISTER"}
    directory: StringProperty(subtype="DIR_PATH")
    origin_e: FloatProperty(name="Origin easting", default=0.0,
                            description="British National Grid easting of the world origin (0 for a fictional world)")
    origin_n: FloatProperty(name="Origin northing", default=0.0)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        folder = bpy.path.abspath(self.directory) if self.directory else ""
        if not folder:
            self.report({"ERROR"}, "Choose an empty folder for the new world")
            return {"CANCELLED"}
        try:
            doc = authoring.create_world_project(folder, self.origin_e, self.origin_n)
        except (ValueError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        context.scene.bobbin_world.world_dir = folder
        worldinfo.clear_cache()
        self.report({"INFO"}, f"Created world {doc['id'][:8]} in {folder}; add content, then Publish All")
        return {"FINISHED"}


class BOBBIN_OT_make_water(bpy.types.Operator):
    """Make the selected flat mesh a water body (its outline and height are the water surface), or add a
    10 x 10 m water sheet at the 3D cursor when no mesh is selected"""
    bl_idname = "bobbin.make_water"
    bl_label = "Water Body"
    bl_options = {"REGISTER", "UNDO"}
    depth: FloatProperty(name="Depth", default=1.8, min=0.05, max=1000.0, unit="LENGTH")

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or not obj.select_get():
            mesh = bpy.data.meshes.new("water")
            bm = bmesh.new()
            vs = [bm.verts.new(p) for p in ((-5, -5, 0), (5, -5, 0), (5, 5, 0), (-5, 5, 0))]
            bm.faces.new(vs)
            bm.to_mesh(mesh)
            bm.free()
            obj = bpy.data.objects.new("water", mesh)
            obj.location = context.scene.cursor.location
            _link(context, obj)
        if scenesvc.PLACEMENT in obj:
            del obj[scenesvc.PLACEMENT]  # a water body is a feature, not a rendered placement
        obj.bobbin.role = "WATER"
        obj.bobbin.water_depth = self.depth
        obj[scenesvc.FEATURE_ID] = obj.get(scenesvc.FEATURE_ID) or new_uuid()
        obj.display_type = "WIRE"
        context.view_layer.update()
        try:
            scenesvc.water_feature(obj)
        except ValueError as error:
            self.report({"WARNING"}, f"{obj.name}: {error}")
            return {"FINISHED"}
        self.report({"INFO"}, f"{obj.name} is a water body ({self.depth:.2f} m deep)")
        return {"FINISHED"}


class BOBBIN_OT_add_water_exit(bpy.types.Operator):
    """Add a swim exit at the 3D cursor for the active water body (place it on the bank, at ground height)"""
    bl_idname = "bobbin.add_water_exit"
    bl_label = "Water Exit"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.bobbin.role in {"WATER", "WATER_EXIT"}

    def execute(self, context):
        water = context.active_object
        if water.bobbin.role == "WATER_EXIT":
            water = water.parent
        if water is None or water.bobbin.role != "WATER":
            self.report({"ERROR"}, "Select a water body")
            return {"CANCELLED"}
        ex = bpy.data.objects.new("water exit", None)
        ex.empty_display_type = "SINGLE_ARROW"
        ex.bobbin.role = "WATER_EXIT"
        ex.parent = water
        ex.matrix_parent_inverse = water.matrix_world.inverted()
        ex.location = context.scene.cursor.location
        _link(context, ex, water)
        return {"FINISHED"}


class BOBBIN_OT_add_vehicle(bpy.types.Operator):
    """Add a drivable vehicle at the 3D cursor (heading = the empty's +Y axis; definition from
    data/vehicles or a JSON file)"""
    bl_idname = "bobbin.add_vehicle"
    bl_label = "Vehicle Spawn"
    bl_options = {"REGISTER", "UNDO"}
    definition: StringProperty(name="Definition", default="hatchback")

    def execute(self, context):
        car = bpy.data.objects.new(f"vehicle {Path(self.definition).stem}", None)
        car.empty_display_type = "ARROWS"
        car.empty_display_size = 2.0
        car.location = context.scene.cursor.location
        car.bobbin.role = "VEHICLE"
        car.bobbin.vehicle_definition = self.definition
        car[scenesvc.FEATURE_ID] = new_uuid()
        _link(context, car)
        return {"FINISHED"}


class BOBBIN_OT_create_test_world(bpy.types.Operator):
    """Build the Bobbin Mill development test world (terrain, roads, kerbs, ramp, bridge, pond, building,
    staircase, handling pad, spawn, vehicle) in a new world collection, ready to publish"""
    bl_idname = "bobbin.create_test_world"
    bl_label = "Create Dev Test World"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        engine = properties.engine_dir()
        if not engine or not (Path(engine) / "assets" / "starter_materials.json").is_file():
            self.report({"ERROR"}, "Set the engine location (it provides the starter material library)")
            return {"CANCELLED"}
        try:
            summary = testworld.build(context, engine, scenesvc.ensure_library_material)
        except (ValueError, KeyError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        context.scene.bobbin_world.publish_collection = bpy.data.collections[summary["collection"]]
        self.report({"INFO"}, f"Dev test world: {summary['placements']} placements in '{summary['collection']}'; "
                              "Publish All to send it to the engine")
        return {"FINISHED"}


classes = (BOBBIN_OT_new_world, BOBBIN_OT_make_water, BOBBIN_OT_add_water_exit, BOBBIN_OT_add_vehicle,
           BOBBIN_OT_create_test_world)


# ---- vehicle templates (ADR-015) ---------------------------------------------------------------------------
TEMPLATE_PART = "bobbin_template_part"   # set on generated placeholder parts (safe to replace)


def _constant_material(name, colour, metallic, roughness):
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        mat.diffuse_color = (*colour, 1.0)
    return mat


def _add_box(bm, lo, hi, mat_index):
    vs = [bm.verts.new((x, y, z)) for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])]
    for f in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)):
        face = bm.faces.new([vs[i] for i in f])
        face.material_index = mat_index


def _part(name, data, role, parent, location=(0, 0, 0)):
    obj = bpy.data.objects.new(name, data)
    if data is None:
        obj.empty_display_type = "SPHERE" if role != "VEHICLE_EXIT" else "SINGLE_ARROW"
        obj.empty_display_size = 0.15
    obj.bobbin.role = role
    obj[TEMPLATE_PART] = True
    obj.parent = parent
    obj.location = location
    return obj


class BOBBIN_OT_create_vehicle_template(bpy.types.Operator):
    """Add an editable four-wheel vehicle template at the 3D cursor: placeholder body and wheels, driver seat,
    exits and centre of mass, correctly scaled (hatchback). Replace the body/wheels with your own models
    (Set As Vehicle Body/Wheel); the definition is fitted from these parts when you publish"""
    bl_idname = "bobbin.create_vehicle_template"
    bl_label = "Vehicle Template"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        import math
        engine = properties.engine_dir()
        try:
            base = authoring.read_json(Path(engine) / "data" / "vehicles" / "hatchback.json") if engine else None
        except (OSError, ValueError) as error:
            self.report({"ERROR"}, f"cannot read the hatchback base definition: {error}")
            return {"CANCELLED"}
        if not base:
            self.report({"ERROR"}, "Set the engine location (data/vehicles/hatchback.json provides the base dynamics)")
            return {"CANCELLED"}
        # Runtime vehicle frame (x right, y up, z back) -> authoring (x right, y forward, z up): (x, -z, y).
        A = lambda v: (v[0], -v[2], v[1])
        h, o = base["body"]["half_extents"], base["body"]["offset"]
        R = base["tyres"]["radius"]
        W = base["tyres"]["width"]
        attach = authoring.static_suspension_length(base)
        root = bpy.data.objects.new("vehicle template", None)
        root.empty_display_type = "ARROWS"
        root.empty_display_size = 1.5
        root.location = context.scene.cursor.location
        root.bobbin.role = "VEHICLE"
        root.bobbin.vehicle_definition = "hatchback"
        root[scenesvc.FEATURE_ID] = new_uuid()
        objs = [root]
        # Body: lower body with wheel arches, glasshouse, roof, bumpers (authoring frame, metres).
        bottom, top = o[1] - h[1], o[1] + h[1]
        belt = bottom + 0.55 * (top - bottom)
        axles = sorted({round(-w["position"][2], 4) for w in base["wheels"]})
        arch_top = (base["wheels"][0]["position"][1] - attach) + R + 0.05
        gap = R + 0.08
        bm = bmesh.new()
        y = -h[2]
        for ay in axles:
            _add_box(bm, (-h[0], y, bottom), (h[0], ay - gap, belt), 0)
            _add_box(bm, (-h[0], ay - gap, arch_top), (h[0], ay + gap, belt), 0)
            y = ay + gap
        _add_box(bm, (-h[0], y, bottom), (h[0], h[2], belt), 0)
        _add_box(bm, (-0.9 * h[0], -0.85 * h[2], belt), (0.9 * h[0], 0.35 * h[2], top - 0.04), 1)
        _add_box(bm, (-0.88 * h[0], -0.85 * h[2] + 0.03, top - 0.04), (0.88 * h[0], 0.35 * h[2] - 0.03, top), 0)
        _add_box(bm, (-0.98 * h[0], h[2] - 0.08, bottom), (0.98 * h[0], h[2], bottom + 0.16), 2)
        _add_box(bm, (-0.98 * h[0], -h[2], bottom), (0.98 * h[0], -h[2] + 0.08, bottom + 0.16), 2)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        body_mesh = bpy.data.meshes.new("vehicle body (placeholder)")
        bm.to_mesh(body_mesh)
        bm.free()
        for mat in (_constant_material("car paint", (0.55, 0.06, 0.05), 0.5, 0.35),
                    _constant_material("car glass", (0.05, 0.07, 0.09), 0.0, 0.08),
                    _constant_material("car trim", (0.03, 0.03, 0.03), 0.0, 0.6)):
            body_mesh.materials.append(mat)
        objs.append(_part("vehicle body", body_mesh, "VEHICLE_BODY", root))
        # Wheels: one shared cylinder mesh, axle along X, modelled as a left wheel.
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=R, radius2=R, depth=W)
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=mathutils_rotation_y())
        for f in bm.faces:
            f.material_index = 1 if abs(f.normal.x) > 0.9 else 0
        wheel_mesh = bpy.data.meshes.new("vehicle wheel (placeholder)")
        bm.to_mesh(wheel_mesh)
        bm.free()
        wheel_mesh.materials.append(_constant_material("tyre", (0.02, 0.02, 0.02), 0.0, 0.9))
        wheel_mesh.materials.append(_constant_material("wheel hub", (0.6, 0.6, 0.62), 1.0, 0.35))
        for k, w in enumerate(base["wheels"]):
            p = w["position"]
            centre = A((p[0], p[1] - attach, p[2]))
            objs.append(_part(f"vehicle wheel {k}", wheel_mesh, "VEHICLE_WHEEL", root, centre))
        objs.append(_part("driver seat", None, "VEHICLE_SEAT", root, A(base["seat"])))
        for k, e in enumerate(base["exits"][:2]):
            objs.append(_part(f"exit {k}", None, "VEHICLE_EXIT", root, A(e)))
        com = [o[k] + base.get("center_of_mass_offset", [0, 0, 0])[k] for k in range(3)]
        objs.append(_part("centre of mass", None, "VEHICLE_COM", root, A(com)))
        collection = context.collection
        for obj in objs:
            collection.objects.link(obj)
        for sel in context.selected_objects:
            sel.select_set(False)
        root.select_set(True)
        context.view_layer.objects.active = root
        self.report({"INFO"}, "Vehicle template added: replace its body/wheels with Set As Vehicle Body/Wheel, then publish")
        return {"FINISHED"}


def mathutils_rotation_y():
    from mathutils import Matrix
    import math
    return Matrix.Rotation(math.pi / 2, 3, "Y")


def _root_of(obj):
    while obj is not None and obj.bobbin.role != "VEHICLE":
        obj = obj.parent
    return obj


class BOBBIN_OT_set_vehicle_part(bpy.types.Operator):
    """Use the selected mesh(es) as the active vehicle's body or wheels. Select your model, then the vehicle
    (active). Placeholder parts are removed. Body: fitted to the template's length and ground clearance.
    Wheel: one mesh modelled as a LEFT wheel (axle along X, outer face to -X), copied to every wheel position
    (rotated 180 degrees for the right side) and scaled to the template's tyre size"""
    bl_idname = "bobbin.set_vehicle_part"
    bl_label = "Set As Vehicle Part"
    bl_options = {"REGISTER", "UNDO"}
    part: bpy.props.EnumProperty(name="Part", items=[("BODY", "Body", ""), ("WHEEL", "Wheels", "")])
    fit: bpy.props.BoolProperty(name="Fit to template", default=True,
                                description="Scale and position the model to the template's dimensions (adjust afterwards)")

    def execute(self, context):
        import math
        from mathutils import Matrix, Vector
        root = _root_of(context.active_object)
        meshes = [o for o in context.selected_objects if o.type == "MESH" and o is not context.active_object
                  and o.bobbin.role not in scenesvc.VEHICLE_PART_ROLES]
        if root is None or not meshes:
            self.report({"ERROR"}, "Select your mesh, then shift-select the vehicle (template) so it is active")
            return {"CANCELLED"}
        parts = scenesvc.vehicle_parts(root)
        context.view_layer.update()
        if self.part == "BODY":
            if len(meshes) != 1:
                self.report({"ERROR"}, "Select exactly one body mesh (join multi-part models first: Ctrl+J)")
                return {"CANCELLED"}
            old = parts["VEHICLE_BODY"]
            keep = [o for o in old if not o.get(TEMPLATE_PART)]
            if keep:
                self.report({"ERROR"}, f"{root.name} already has a body ({keep[0].name}); remove its role first")
                return {"CANCELLED"}
            ref = None
            if old:
                ref = [old[0].matrix_world @ Vector(c) for c in old[0].bound_box]
            body = meshes[0]
            if self.fit and ref is not None:
                pts = [body.matrix_world @ Vector(c) for c in body.bound_box]
                length = max(p.y for p in pts) - min(p.y for p in pts)
                ref_len = max(p.y for p in ref) - min(p.y for p in ref)
                if length > 1e-6:
                    s = ref_len / length
                    body.matrix_world = Matrix.Scale(s, 4) @ body.matrix_world
                    context.view_layer.update()
                    pts = [body.matrix_world @ Vector(c) for c in body.bound_box]
                shift = Vector(((min(p.x for p in ref) + max(p.x for p in ref)) / 2 - (min(p.x for p in pts) + max(p.x for p in pts)) / 2,
                                (min(p.y for p in ref) + max(p.y for p in ref)) / 2 - (min(p.y for p in pts) + max(p.y for p in pts)) / 2,
                                min(p.z for p in ref) - min(p.z for p in pts)))
                body.matrix_world.translation += shift
            for o in old:
                bpy.data.objects.remove(o)
            mw = body.matrix_world.copy()
            body.parent = root
            body.matrix_world = mw
            body.bobbin.role = "VEHICLE_BODY"
            self.report({"INFO"}, f"{body.name} is the body of {root.name}; check seat/exits/centre of mass, then publish")
            return {"FINISHED"}
        if len(meshes) != 1:
            self.report({"ERROR"}, "Select one wheel mesh (it is copied to every wheel position)")
            return {"CANCELLED"}
        src = meshes[0]
        placeholders = parts["VEHICLE_WHEEL"]
        if not placeholders:
            self.report({"ERROR"}, f"{root.name} has no wheel positions (add the template's placeholder wheels first)")
            return {"CANCELLED"}
        for o in placeholders:
            if not o.get(TEMPLATE_PART):
                self.report({"ERROR"}, f"{o.name} is not a placeholder wheel; remove its role first")
                return {"CANCELLED"}
        positions = [o.matrix_world.translation.copy() for o in placeholders]
        radius = max(scenesvc.wheel_measure(placeholders[0].data)[0], 0.05)
        root_rot = root.matrix_world.to_3x3().normalized()
        # The wheel as the user sees it (object rotation/scale included), expressed in the vehicle's axes.
        orient = (root_rot.inverted() @ src.matrix_world.to_3x3()).to_4x4()
        local = [orient @ Vector(c) for c in src.bound_box]
        mid = sum(local, Vector()) / 8
        ext = [max(p[k] for p in local) - min(p[k] for p in local) for k in range(3)]
        if ext[0] > min(ext[1], ext[2]):
            self.report({"ERROR"}, f"{src.name}: rotate the wheel so its axle runs left-right (X) before using it")
            return {"CANCELLED"}
        scale = radius / (max(ext[1], ext[2]) / 2) if self.fit and max(ext[1], ext[2]) > 1e-6 else 1.0
        for o in placeholders:
            bpy.data.objects.remove(o)
        inv_root = root.matrix_world.inverted()
        collection = root.users_collection[0] if root.users_collection else context.collection
        for k, p in enumerate(positions):
            # The source object becomes the first wheel; the others are linked duplicates (same mesh), so no
            # stray copy is left in the scene to be published as a world placement.
            w = src if k == 0 else bpy.data.objects.new(f"{src.name} {k}", src.data)
            if k:
                collection.objects.link(w)
            flip = Matrix.Rotation(math.pi, 4, "Z") if (inv_root @ p).x > 0 else Matrix.Identity(4)
            w.parent = None
            w.matrix_world = (Matrix.Translation(p) @ root_rot.to_4x4() @ flip @ Matrix.Scale(scale, 4)
                              @ Matrix.Translation(-mid) @ orient)
            mw = w.matrix_world.copy()
            w.parent = root
            w.matrix_world = mw
            w.bobbin.role = "VEHICLE_WHEEL"
        self.report({"INFO"}, f"{len(positions)} wheels from {src.name} at the template positions")
        return {"FINISHED"}


classes = classes + (BOBBIN_OT_create_vehicle_template, BOBBIN_OT_set_vehicle_part)
