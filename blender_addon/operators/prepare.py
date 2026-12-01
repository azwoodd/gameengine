# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare Imported Asset and hierarchy collision tools (V1.3, brief §12.6, §13).

Works on everything under the selected objects (select the imported root Empty, or several meshes). The imported
file on disk is never modified; the Blender objects are prepared in place (Ctrl+Z undoes it)."""
import uuid

import bpy
from bpy.props import BoolProperty, EnumProperty
from mathutils import Matrix

from .. import properties
from ..services import materials as matlib
from ..services import prepare as P
from ..services import scene as scenesvc
from ..services.identity import ASSET, PLACEMENT

COLLISION_COLOURS = {"mesh": (0.2, 0.8, 0.3, 1.0), "convex": (0.95, 0.8, 0.2, 1.0), "box": (0.25, 0.5, 1.0, 1.0),
                     "none": (0.45, 0.45, 0.45, 1.0)}


def hierarchy(context):
    """Selected objects and all their descendants, parents before children."""
    seen, out = set(), []
    roots = list(context.selected_objects) or ([context.active_object] if context.active_object else [])
    for root in roots:
        for o in [root, *root.children_recursive]:
            if o.name not in seen:
                seen.add(o.name)
                out.append(o)
    out.sort(key=lambda o: len(list(_ancestors(o))))
    return out


def _ancestors(o):
    while o.parent is not None:
        o = o.parent
        yield o


def world_meshes(objs):
    return [o for o in objs if scenesvc.is_placement_candidate(o)]


def mesh_stats(obj):
    mesh = obj.data
    sizes = [len(p.vertices) for p in mesh.polygons]
    dims = obj.dimensions
    return P.triangle_count(sizes), (dims.x, dims.y, dims.z)


NORMAL_CHECK_FACES = 300000   # meshes above this are not checked face by face (Python cost); reported as skipped


def normal_check(mesh):
    """(winding report or None when skipped, fraction of custom normals opposing their face)."""
    if len(mesh.polygons) > NORMAL_CHECK_FACES:
        return None, 0.0
    coords = [tuple(v.co) for v in mesh.vertices]
    polys = [list(p.vertices) for p in mesh.polygons]
    report = P.winding_report(coords, polys)
    flipped = 0.0
    if mesh.has_custom_normals and len(mesh.loops):
        corner = getattr(mesh, "corner_normals", None)        # Blender 4.1+
        if corner is not None:
            bad = 0
            for poly in mesh.polygons:
                n = poly.normal
                for li in poly.loop_indices:
                    if corner[li].vector.dot(n) < 0.0:
                        bad += 1
            flipped = bad / len(mesh.loops)
    return report, flipped


def normal_findings(o):
    report, flipped = normal_check(o.data)
    if report is None:
        return [], [f"{o.name}: {len(o.data.polygons)} faces - normal/winding check skipped (above "
                    f"{NORMAL_CHECK_FACES}); check Face Orientation in the viewport overlays"]
    return P.normal_findings(o.name, report, flipped, o.data.has_custom_normals)


def fix_normals(mesh):
    """Recalculate face normals consistently and outwards (bmesh), keeping everything else."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def inspect(context, report=None):
    report = report or P.Report()
    objs = hierarchy(context)
    meshes = world_meshes(objs)
    report.meshes = len(meshes)
    names = set(matlib.library_names(properties.engine_dir()))
    for o in objs:
        _, _, s = o.matrix_world.decompose()
        if P.needs_scale_bake(s):
            kind = "mirrored" if P.mirrored(s) else "non-uniform" if min(s) > 0 else "zero"
            report.changes.append(f"{o.name}: {kind} scale {tuple(round(v, 4) for v in s)} -> baked into the mesh"
                                  if o.type == "MESH" else f"{o.name}: {kind} scale on a {o.type.lower()} -> normalised")
    seen, checked = set(), set()
    for o in meshes:
        if PLACEMENT not in o or ASSET not in o.data:
            report.changes.append(f"{o.name}: missing IDs -> assigned")
        for m in o.data.materials:
            if m is None or m.name in seen:
                continue
            seen.add(m.name)
            for problem in scenesvc.validate_material(m, names):
                report.problems.append(problem)
            if not scenesvc.library_name_of(m, names):
                analysis, _, _ = scenesvc.custom_material_plan(m)
                report.warnings += analysis.notes
        if not o.data.materials:
            report.problems.append(f"mesh {o.data.name}: no material slots")
        if o.data.name not in checked:              # V1.4: normals and winding, once per mesh datablock
            checked.add(o.data.name)
            fixable, warnings = normal_findings(o)
            report.changes += fixable
            report.warnings += warnings
    points = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices[:: max(1, len(o.data.vertices) // 64)]]
    advice = P.scale_advice(P.extent([tuple(p) for p in points]))
    if advice:
        report.warnings.append(advice)
    return report


def _bake_scale(objs, report):
    """Give every object in `objs` a rigid world transform (scale 1), baking scale and mirroring into mesh data.
    Parents are processed first (objs is sorted by depth) so children's world matrices stay representable."""
    worlds = {o.name: o.matrix_world.copy() for o in objs}
    users = {}
    for o in objs:
        if o.type == "MESH":
            users.setdefault(o.data.name, []).append(o)
    for o in objs:
        loc, rot, s = worlds[o.name].decompose()
        if not P.needs_scale_bake(s) and o.parent is None:
            continue
        rigid = Matrix.Translation(loc) @ rot.to_matrix().to_4x4()
        if o.type == "MESH" and P.needs_scale_bake(s):
            if o.data.users > 1:  # baking changes the shared mesh: give this object its own copy (new asset)
                o.data = o.data.copy()
                if ASSET in o.data:
                    del o.data[ASSET]
                report.changes.append(f"{o.name}: shared mesh copied before baking its scale (new asset)")
            o.data.transform(Matrix.Diagonal((s.x, s.y, s.z, 1.0)))
            if P.mirrored(s):
                o.data.flip_normals()  # mirroring reverses the winding; keep faces pointing outwards
            o.data.update()
            o.matrix_world = rigid
        elif o.type == "MESH":
            o.matrix_world = Matrix.Translation(loc) @ rot.to_matrix().to_4x4() @ Matrix.Diagonal((s.x, s.y, s.z, 1.0))
        else:
            if P.needs_scale_bake(s) and o.type == "EMPTY":
                o.empty_display_size *= max(abs(s.x), abs(s.y), abs(s.z))
            o.matrix_world = rigid if P.needs_scale_bake(s) else worlds[o.name]


class BOBBIN_OT_prepare_imported(bpy.types.Operator):
    """Prepare an imported model (select its root or its meshes): bake mirrored/non-uniform scale into the meshes
    with correct normals, fix flipped or inside-out faces, report degenerate faces and flipped custom normals,
    assign IDs, check every material (packed textures, glTF factors, UV maps), choose
    collision for each part and LODs for dense meshes. Inspect reports without changing anything"""
    bl_idname = "bobbin.prepare_imported"
    bl_label = "Prepare Imported Asset"
    bl_options = {"REGISTER", "UNDO"}
    inspect_only: BoolProperty(name="Inspect only", default=False, description="Report what would change")
    set_collision: BoolProperty(name="Choose collision", default=True,
                                description="Triangle mesh for structure, none for small or decorative parts")
    enable_lods: BoolProperty(name="LODs for dense meshes", default=True)
    fix_normals: BoolProperty(name="Fix normals", default=True,
                              description="Recalculate faces wound inconsistently and inside-out closed meshes "
                                          "outwards (custom normals and open meshes are only reported)")

    def execute(self, context):
        objs = hierarchy(context)
        if not world_meshes(objs):
            self.report({"ERROR"}, "Select an imported model (its root object or meshes)")
            return {"CANCELLED"}
        report = inspect(context)
        if not self.inspect_only:
            report = P.Report()
            report.meshes = len(world_meshes(objs))
            _bake_scale(objs, report)
            fixed = set()
            for o in world_meshes(objs):
                if self.fix_normals and o.data.name not in fixed:   # V1.4: consistent, outward winding
                    fixed.add(o.data.name)
                    fixable, _ = normal_findings(o)
                    if fixable:
                        fix_normals(o.data)
                        report.changes += fixable
                        still, _ = normal_findings(o)
                        report.warnings += [f"after recalculation: {m}" for m in still]
                if PLACEMENT not in o:
                    o[PLACEMENT] = str(uuid.uuid4())
                if ASSET not in o.data:
                    o.data[ASSET] = str(uuid.uuid4())
                tris, dims = mesh_stats(o)
                if self.set_collision:
                    mode, why = P.classify_collision(o.name, dims, tris, o.data.bobbin.collision)
                    if o.data.bobbin.collision != mode:
                        report.changes.append(f"{o.name}: collision {o.data.bobbin.collision} -> {mode} ({why})")
                        o.data.bobbin.collision = mode
                if self.enable_lods:
                    on, ratios = P.lod_choice(tris)
                    if on and not o.data.bobbin.lod_enabled:
                        o.data.bobbin.lod_enabled = True
                        o.data.bobbin.lod_ratios = ratios
                        report.changes.append(f"{o.name}: LODs {ratios} ({tris} triangles)")
            names = set(matlib.library_names(properties.engine_dir()))
            for m in {m for o in world_meshes(objs) for m in o.data.materials if m is not None}:
                if scenesvc.library_name_of(m, names):
                    continue
                analysis, _, problems = scenesvc.custom_material_plan(m)
                hint = getattr(m, "surface_render_method", None) or getattr(m, "blend_method", "OPAQUE")
                mode = P.alpha_mode(hint, analysis.alpha_from_texture, analysis.alpha_value)
                if m.bobbin.alpha != mode:
                    report.changes.append(f"material {m.name}: alpha {m.bobbin.alpha} -> {mode}")
                    m.bobbin.alpha = mode
                report.warnings += analysis.notes
                report.problems += problems
            after = inspect(context)
            report.warnings += [w for w in after.warnings if w not in report.warnings]
        BOBBIN_OT_prepare_imported.last = report
        for p in report.problems[:20]:
            self.report({"ERROR"}, p)
        for w in report.warnings[:10]:
            self.report({"WARNING"}, w)
        verb = "would change" if self.inspect_only else "changed"
        self.report({"WARNING"} if report.problems else {"INFO"},
                    f"{report.meshes} mesh(es): {len(report.changes)} {verb}, {len(report.warnings)} warning(s), "
                    f"{len(report.problems)} problem(s) to fix before publishing")
        return {"FINISHED"}


BOBBIN_OT_prepare_imported.last = None


class BOBBIN_OT_set_collision(bpy.types.Operator):
    """Set the collision of every mesh under the selection (select the imported root Empty to change all of its
    parts at once)"""
    bl_idname = "bobbin.set_collision"
    bl_label = "Set Collision"
    bl_options = {"REGISTER", "UNDO"}
    mode: EnumProperty(name="Collision", items=[
        ("AUTO", "Auto", "Triangle mesh for structure, none for small or decorative parts"),
        ("mesh", "Mesh", "Triangle mesh (keeps doorways and interiors)"), ("convex", "Convex", "Convex hull"),
        ("box", "Box", "Bounding box"), ("none", "None", "No collision")])

    def execute(self, context):
        meshes = world_meshes(hierarchy(context))
        if not meshes:
            self.report({"ERROR"}, "Select meshes or the root of an imported model")
            return {"CANCELLED"}
        counts = {}
        closing = 0
        for o in meshes:
            mode = self.mode
            if mode == "AUTO":
                tris, dims = mesh_stats(o)
                mode, _ = P.classify_collision(o.name, dims, tris)
            if mode in ("box", "convex") and len(o.data.polygons) > 200:
                closing += 1
            o.data.bobbin.collision = mode
            counts[mode] = counts.get(mode, 0) + 1
        msg = ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
        if closing:
            self.report({"WARNING"}, f"{msg}; {closing} detailed mesh(es) now box/convex: doorways and interiors "
                                     "inside them are closed for collision")
        else:
            self.report({"INFO"}, f"Collision set: {msg}")
        return {"FINISHED"}


class BOBBIN_OT_show_collision(bpy.types.Operator):
    """Colour each mesh under the selection by its collision (green mesh, yellow convex, blue box, grey none) and
    switch the viewport to object colours; run again with Off to restore the material colours"""
    bl_idname = "bobbin.show_collision"
    bl_label = "Show Collision"
    off: BoolProperty(name="Off", default=False)

    def execute(self, context):
        meshes = world_meshes(hierarchy(context)) or world_meshes(list(context.scene.objects))
        for o in meshes:
            o.color = COLLISION_COLOURS.get(o.data.bobbin.collision, (1, 1, 1, 1))
        area = next((a for a in context.screen.areas if a.type == "VIEW_3D"), None) if context.screen else None
        if area is not None:
            shading = area.spaces.active.shading
            shading.color_type = "MATERIAL" if self.off else "OBJECT"
        self.report({"INFO"}, "Collision colours: green mesh, yellow convex, blue box, grey none")
        return {"FINISHED"}


classes = (BOBBIN_OT_prepare_imported, BOBBIN_OT_set_collision, BOBBIN_OT_show_collision)
