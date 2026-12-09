# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit isolated editing and non-publishing return preview for Studio selections."""
import subprocess
from pathlib import Path
import bpy
from bpy.props import StringProperty
from mathutils import Matrix
from ..properties import world_dir
from ..services.identity import ASSET, PLACEMENT, local_editable, valid_id
from ..services.common import new_uuid
from ..services.scene import fingerprint, scale_problem, SOURCE_GLB, IMPORT_FP, MATERIAL_ID
from ..services.studio_sync import read_selection
from ..services import studio_sessions as S

def source_object(context, packet):
    matches = [o for o in context.view_layer.objects if o.get(PLACEMENT) == packet["placement"]]
    if len(matches) != 1:
        raise ValueError("Load the unique original entity before using an isolated session")
    obj = matches[0]
    if not local_editable(obj) or obj.data.get(ASSET) != packet["asset"] or obj.bobbin.role != "NONE":
        raise ValueError("Original asset is not an editable published mesh")
    if obj.parent or obj.constraints or obj.modifiers or obj.data.shape_keys or any(s.link == "OBJECT" for s in obj.material_slots):
        raise ValueError("First session version supports static meshes without parents, modifiers, shape keys or object material overrides")
    if not obj.data.vertices or scale_problem(obj):
        raise ValueError("Original geometry is empty or has an unsupported scale")
    return obj

def _stem(name):
    base, dot, tail = name.rpartition(".")
    return base if dot and len(tail) == 3 and tail.isdigit() else name

def same_material(incoming, original):
    """True when a material appended back from the session file is a copy of the original slot's material."""
    if incoming is original:
        return True
    if incoming is None or original is None:
        return False
    a, b = incoming.get(MATERIAL_ID), original.get(MATERIAL_ID)
    if a is not None or b is not None:
        return a == b
    return _stem(incoming.name) == _stem(original.name)

def match_materials(new_mesh, old_mesh):
    """Raise unless every slot of new_mesh holds the original slot's material (or a session copy of it)."""
    if len(new_mesh.materials) != len(old_mesh.materials):
        raise ValueError(f"Material slot count changed in the isolated session ({len(old_mesh.materials)} -> "
                         f"{len(new_mesh.materials)}); sessions edit geometry only")
    for i, (n, o) in enumerate(zip(new_mesh.materials, old_mesh.materials)):
        if not same_material(n, o):
            raise ValueError(f"Material slot {i + 1} changed in the isolated session "
                             f"({n.name if n else 'empty'} instead of {o.name if o else 'empty'}); "
                             "sessions edit geometry only - change materials on the original")

def make_guide(collection, corners):
    lo = [min(p[k] for p in corners) for k in range(3)]
    hi = [max(p[k] for p in corners) for k in range(3)]
    verts = [(hi[0] if i&1 else lo[0], hi[1] if i&2 else lo[1], hi[2] if i&4 else lo[2]) for i in range(8)]
    edges = [(i, i^bit) for i in range(8) for bit in (1,2,4) if not i&bit]
    mesh = bpy.data.meshes.new("BM_STUDIO_ENVELOPE")
    mesh.from_pydata(verts, edges, [])
    guide = bpy.data.objects.new("BM_GREEN_ENVELOPE_REFERENCE", mesh)
    collection.objects.link(guide)
    guide.display_type = "WIRE"
    guide.show_in_front = True
    guide.color = (0.05, 1.0, 0.15, 1.0)
    guide.hide_render = True
    guide.hide_select = True
    guide["studio_reference"] = True
    guide.bobbin.role = "REFERENCE"
    return guide, mesh

class BOBBIN_OT_open_studio_session(bpy.types.Operator):
    bl_idname = "bobbin.open_studio_session"
    bl_label = "Open isolated Studio edit session"
    bl_description = "Open one selected static source mesh in a separate Blender; does not change or publish the world"

    def execute(self, context):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "Switch to Object Mode")
            return {"CANCELLED"}
        root = world_dir(context)
        if not root:
            self.report({"WARNING"}, "Choose the world project first")
            return {"CANCELLED"}
        collection = None
        meshes = []
        try:
            packet = read_selection(root)
            obj = source_object(context, packet)
            path = S.create_directory(root)
            S.write_descriptor(path, packet, obj.matrix_world, fingerprint(obj.data, obj))
            collection = bpy.data.collections.new("BM_STUDIO_EDIT")
            if collection.name != "BM_STUDIO_EDIT" or bpy.data.objects.get(S.EDITABLE_NAME):
                raise ValueError("Reserved edit session names already exist in this scene")
            mesh = obj.data.copy()
            meshes.append(mesh)
            # Do not duplicate authoritative asset identities into the original Blender session.
            if ASSET in mesh:
                del mesh[ASSET]
            editable = bpy.data.objects.new(S.EDITABLE_NAME, mesh)
            collection.objects.link(editable)
            editable.matrix_basis = Matrix.Identity(4)
            guide, guide_mesh = make_guide(collection, obj.bound_box)
            meshes.append(guide_mesh)
            bpy.data.libraries.write(str(path / "source.blend"), {collection}, path_remap="ABSOLUTE", fake_user=True)
            bootstrap = Path(__file__).resolve().parents[1] / "services" / "studio_session_bootstrap.py"
            subprocess.Popen([bpy.app.binary_path, "--factory-startup", "--disable-autoexec",
                              "--python", str(bootstrap), "--", str(path)], shell=False)
            self.report({"INFO"}, "Isolated session launched: " + str(path))
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        finally:
            if collection is not None:
                for o in list(collection.objects):
                    bpy.data.objects.remove(o, do_unlink=True)
                bpy.data.collections.remove(collection)
            for mesh in meshes:
                if mesh.users == 0:
                    bpy.data.meshes.remove(mesh)

class BOBBIN_OT_import_studio_preview(bpy.types.Operator):
    bl_idname = "bobbin.import_studio_preview"
    bl_label = "Import Studio edit as preview"
    bl_description = "Bring edited mesh back at its original transform as a non-publishing Reference"
    bl_options = {"REGISTER", "UNDO"}
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.blend", options={"HIDDEN"})

    def invoke(self, context, event):
        root = world_dir(context)
        if root:
            self.filepath = str(S.session_parent(root)) + "/"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        root = world_dir(context)
        if context.mode != "OBJECT" or not root:
            self.report({"WARNING"}, "Choose a world and switch to Object Mode")
            return {"CANCELLED"}
        imported = None
        try:
            doc = S.load_descriptor(root, self.filepath)
            original = source_object(context, doc["selection"])
            old = Matrix(doc["source_matrix"])
            if any(abs(old[i][j] - original.matrix_world[i][j]) > 1e-5 for i in range(4) for j in range(4)):
                raise ValueError("Original placement transform changed during editing")
            if fingerprint(original.data, original) != doc["source_fingerprint"]:
                raise ValueError("Original geometry changed during editing")
            with bpy.data.libraries.load(self.filepath, link=False) as (available, incoming):
                if S.EDITABLE_NAME not in available.objects:
                    raise ValueError("Keep the editable object named BM_EDITABLE")
                incoming.objects = [S.EDITABLE_NAME]
            imported = incoming.objects[0]
            if imported is None or imported.type != "MESH" or not imported.data.vertices or imported.parent or imported.constraints or imported.modifiers or imported.data.shape_keys:
                raise ValueError("Apply modifiers and keep one static editable mesh before saving")
            if any(abs(imported.matrix_basis[i][j] - Matrix.Identity(4)[i][j]) > 1e-5 for i in range(4) for j in range(4)):
                raise ValueError("Apply object transforms in the isolated file (Ctrl+A) before importing")
            # V1.5: appending brings session copies of the materials ("brick.001") that still carry the original
            # identity; WorldBuilder's auto-identity would give them new IDs on the next update and a publish would
            # then add duplicate materials. Use the original datablocks now and drop the unused copies.
            match_materials(imported.data, original.data)
            copies = {m for m in imported.data.materials if m is not None} - set(original.data.materials)
            for i, material in enumerate(original.data.materials):
                imported.data.materials[i] = material
            for material in copies:
                if material.users == 0:
                    bpy.data.materials.remove(material)
            # Imported preview deliberately does not claim the original placement or asset identity.
            if PLACEMENT in imported:
                del imported[PLACEMENT]
            if ASSET in imported.data:
                del imported.data[ASSET]
            imported.name = "Studio preview - " + original.name
            imported.bobbin.role = "REFERENCE"
            imported["studio_session"] = doc["session"]
            imported["studio_original"] = doc["selection"]["placement"]
            imported.matrix_world = old @ imported.matrix_basis
            context.collection.objects.link(imported)
            imported.hide_render = True
            imported.show_in_front = True
            for o in context.selected_objects:
                o.select_set(False)
            imported.select_set(True)
            context.view_layer.objects.active = imported
            self.report({"INFO"}, "Preview imported (not publishable). Review and explicitly apply if correct.")
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            if imported is not None:
                bpy.data.objects.remove(imported, do_unlink=True)
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

class BOBBIN_OT_apply_studio_preview(bpy.types.Operator):
    bl_idname = "bobbin.apply_studio_preview"
    bl_label = "Apply selected Studio preview to original"
    bl_description = "Replace only the original placement mesh, make its asset unique, and keep the old mesh; does not publish"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        preview = context.active_object
        root = world_dir(context)
        if context.mode != "OBJECT" or not root or preview is None or preview.type != "MESH" or preview.bobbin.role != "REFERENCE":
            self.report({"WARNING"}, "Select the imported Studio preview in Object Mode")
            return {"CANCELLED"}
        new_mesh = None
        original = None
        old_mesh = None
        try:
            sid = preview.get("studio_session")
            if not valid_id(sid):
                raise ValueError("No valid Studio edit session on this object")
            doc = S.load_descriptor(root, S.session_parent(root) / sid / "edit.blend")
            if preview.get("studio_original") != doc["selection"]["placement"]:
                raise ValueError("Preview does not match this edit session")
            original = source_object(context, doc["selection"])
            old = Matrix(doc["source_matrix"])
            if any(abs(old[i][j] - obj.matrix_world[i][j]) > 1e-5
                   for obj in (original, preview) for i in range(4) for j in range(4)):
                raise ValueError("Original or preview transform changed; reopen the edit session")
            if fingerprint(original.data, original) != doc["source_fingerprint"]:
                raise ValueError("Original geometry changed during editing")
            if original.children or original.bobbin.is_door or any(o.bobbin.interior_shell == original for o in context.scene.objects):
                raise ValueError("Door, parented or interior-shell assets require the existing authoring workflow")
            if preview.parent or preview.constraints or preview.modifiers or preview.data.shape_keys or not preview.data.vertices:
                raise ValueError("Apply modifiers and keep one nonempty static mesh")
            if any(slot.link == "OBJECT" for slot in preview.material_slots):
                raise ValueError("Object-linked material overrides are unsupported")
            old_mesh = original.data
            new_mesh = preview.data.copy()
            # V1.5: the preview already uses the original materials (see import); refuse a later reassignment.
            match_materials(new_mesh, old_mesh)
            for i, material in enumerate(old_mesh.materials):
                new_mesh.materials[i] = material
            # A new asset ID is mandatory even for a single current user: unloaded instances
            # may still refer to the old asset in the published revision.
            new_mesh[ASSET] = new_uuid()
            for key in (SOURCE_GLB, IMPORT_FP, "bobbin_derived_id", "bobbin_id_anchor:asset"):
                if key in new_mesh:
                    del new_mesh[key]
            for field in ("collision", "lod_enabled", "lod_ratios", "lod_max_error", "cast_shadow", "streaming"):
                setattr(new_mesh.bobbin, field, getattr(old_mesh.bobbin, field))
            # Retain old mesh for manual recovery and preserve original placement object/ID/collections.
            old_mesh.use_fake_user = True
            original.data = new_mesh
            for other in context.selected_objects:
                other.select_set(False)
            original.select_set(True)
            context.view_layer.objects.active = original
            self.report({"INFO"}, "Unique asset applied; original placement ID preserved. Review, then Publish Selected (Delta).")
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            if original is not None and old_mesh is not None and original.data == new_mesh:
                original.data = old_mesh
            if new_mesh is not None and new_mesh.users == 0:
                bpy.data.meshes.remove(new_mesh)
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

classes = (BOBBIN_OT_open_studio_session, BOBBIN_OT_import_studio_preview, BOBBIN_OT_apply_studio_preview)
