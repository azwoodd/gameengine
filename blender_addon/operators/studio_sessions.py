# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit isolated editing and non-publishing return preview for Studio selections."""
import subprocess
from pathlib import Path
import bpy
from bpy.props import BoolProperty, StringProperty
from mathutils import Matrix
from ..properties import world_dir
from ..services.identity import ASSET, PLACEMENT, local_editable, valid_id
from ..services.common import new_uuid
from ..services.scene import fingerprint, scale_problem, SOURCE_GLB, IMPORT_FP, MATERIAL_ID
from ..services.studio_sync import read_selections
from ..services import studio_sessions as S
from ..services import studio_guides as G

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

def _identity(m):
    return m.get(MATERIAL_ID) or (("library", m.bobbin.library) if m.bobbin.library else None)


def counterpart(incoming, existing):
    """The pre-existing material a session copy came from: same material ID / library material, else same name
    stem when neither carries an identity."""
    ident = _identity(incoming)
    for m in existing:
        if ident is not None and _identity(m) == ident:
            return m
    if ident is None:
        stem = _stem(incoming.name)
        for m in existing:
            if _identity(m) is None and _stem(m.name) == stem:
                return m
    return None


def resolve_edited_materials(mesh, existing, seen=None):
    """V1.5 explicit material-editing session. For each slot of the returned mesh:
    unchanged copy of an existing material -> the existing datablock (no duplicate);
    edited copy -> kept as a NEW material "<name> (edited)" with its identity removed, so the shared original
    and every other asset using it are untouched (publish gives it a new ID);
    a material new in the session -> kept; an identity that clashes with an existing material is removed.
    `seen` carries decisions between the parts of one group session. Returns (report lines, unused copies)."""
    existing = list(existing)
    report, copies = [], set()
    seen = {} if seen is None else seen
    for i, m in enumerate(list(mesh.materials)):
        if m is None or m in existing:
            continue
        if m in seen:
            mesh.materials[i] = seen[m]
            continue
        orig = counterpart(m, existing)
        if orig is None:    # made in the session but identical to an existing one (e.g. assigning a Window material)
            orig = next((e for e in existing if e.name == _stem(m.name)
                         and S.material_signature(e) == S.material_signature(m)), None)
        if orig is not None and S.material_signature(m) == S.material_signature(orig):
            seen[m] = orig
            copies.add(m)
            mesh.materials[i] = orig
            continue
        if orig is not None:
            m.name = _stem(orig.name) + " (edited)"
            m["bobbin_edited_from"] = orig.name
            report.append(f"{orig.name} edited -> new material {m.name} (shared original unchanged)")
        else:
            report.append(f"new material {m.name}")
        if MATERIAL_ID in m:
            del m[MATERIAL_ID]
        if m.bobbin.library:
            m.bobbin.library = ""        # an edited library material publishes as a custom material
        for key in ("bobbin_derived_id",):
            if key in m:
                del m[key]
        seen[m] = m
    return report, copies


def identity_clashes(mesh):
    """Materials of mesh whose ID is also carried by a different material in the file (would publish twice)."""
    out = []
    for m in {m for m in mesh.materials if m is not None}:
        ident = m.get(MATERIAL_ID)
        if ident and any(o is not m and o.get(MATERIAL_ID) == ident for o in bpy.data.materials):
            out.append(m.name)
    return sorted(out)


def check_materials(edited, old_mesh, material_mode):
    if material_mode == "edit":
        # Explicit material session: materials were resolved on import (unchanged copies -> originals, edits -> new
        # materials). Refuse anything that would publish one identity twice.
        clash = identity_clashes(edited)
        if clash:
            raise ValueError("Material identity shared with another material: " + ", ".join(clash))
    else:
        # V1.5: the preview already uses the original materials (see import); refuse a later reassignment.
        match_materials(edited, old_mesh)


def replacement_mesh(edited, old_mesh, material_mode):
    """The new asset for one placement: a copy of the edited mesh with the old mesh's publish settings and a new
    asset ID (mandatory even for a single current user: unloaded instances may still refer to the old asset)."""
    new_mesh = edited.copy()
    if material_mode != "edit":
        for i, material in enumerate(old_mesh.materials):
            new_mesh.materials[i] = material
    new_mesh[ASSET] = new_uuid()
    for key in (SOURCE_GLB, IMPORT_FP, "bobbin_derived_id", "bobbin_id_anchor:asset"):
        if key in new_mesh:
            del new_mesh[key]
    for field in ("collision", "lod_enabled", "lod_ratios", "lod_max_error", "cast_shadow", "streaming"):
        setattr(new_mesh.bobbin, field, getattr(old_mesh.bobbin, field))
    return new_mesh


def launch_session(path):
    bootstrap = Path(__file__).resolve().parents[1] / "services" / "studio_session_bootstrap.py"
    subprocess.Popen([bpy.app.binary_path, "--factory-startup", "--disable-autoexec",
                      "--python", str(bootstrap), "--", str(path)], shell=False)


class BOBBIN_OT_open_studio_session(bpy.types.Operator):
    bl_idname = "bobbin.open_studio_session"
    bl_label = "Open isolated Studio edit session"
    bl_description = ("Open Studio's selection (one static mesh, or all the parts of a building) in a separate "
                      "straightened Blender; does not change or publish the world")
    allow_materials: BoolProperty(
        name="Allow material editing", default=False,
        description="Explicit opt-in: materials changed in the session come back as new materials for this asset "
                    "only (shared originals are never modified); otherwise the session edits geometry only")
    include_surroundings: BoolProperty(
        name="Surrounding references", default=True,
        description="Also copy nearby published meshes into the session as protected wire references")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        try:
            count = len(read_selections(world_dir(context)))
            text = f"Studio selection: {count} object(s)"
        except (OSError, ValueError, TypeError) as exc:
            text = str(exc)[:90]
        self.layout.label(text=text)
        self.layout.prop(self, "allow_materials")
        self.layout.prop(self, "include_surroundings")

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
        mode = "edit" if self.allow_materials else "locked"
        label = "Isolated session (materials editable)" if self.allow_materials else "Isolated session"
        try:
            packets = read_selections(root)
            if len(packets) > 1:
                from . import studio_group
                path = studio_group.export_session(context, root, packets, mode, self.include_surroundings)
                launch_session(path)
                self.report({"INFO"}, f"{label} launched for {len(packets)} parts: {path}")
                return {"FINISHED"}
            packet = packets[0]
            obj = source_object(context, packet)
            path = S.create_directory(root)
            edit_frame = G.modelling_frame(obj)
            S.write_descriptor(path, packet, obj.matrix_world, fingerprint(obj.data, obj), mode,
                               edit_frame=edit_frame)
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
            _guides, guide_meshes = G.make_guides(collection, context, obj, self.include_surroundings)
            meshes.extend(guide_meshes)
            for session_mesh in meshes:
                session_mesh.transform(edit_frame)
                session_mesh.update()
            bpy.data.libraries.write(str(path / "source.blend"), {collection}, path_remap="ABSOLUTE", fake_user=True)
            launch_session(path)
            self.report({"INFO"}, f"{label} launched: {path}")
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
            parent = S.session_parent(root)
            saved = sorted(parent.glob("*/edit.blend"), key=lambda p: p.stat().st_mtime)
            self.filepath = str(saved[-1]) if saved else str(parent) + "/"     # newest session preselected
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
            if doc["version"] == S.GROUP_VERSION:
                from . import studio_group
                self.report({"INFO"}, studio_group.import_preview(context, doc, self.filepath))
                return {"FINISHED"}
            original = source_object(context, doc["selection"])
            old = Matrix(doc["source_matrix"])
            if any(abs(old[i][j] - original.matrix_world[i][j]) > 1e-5 for i in range(4) for j in range(4)):
                raise ValueError("Original placement transform changed during editing")
            if fingerprint(original.data, original) != doc["source_fingerprint"]:
                raise ValueError("Original geometry changed during editing")
            existing = set(bpy.data.materials)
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
            notes = []
            if doc["material_mode"] == "edit":
                notes, copies = resolve_edited_materials(imported.data, existing)
            else:
                match_materials(imported.data, original.data)
                copies = {m for m in imported.data.materials if m is not None} - set(original.data.materials)
                for i, material in enumerate(original.data.materials):
                    imported.data.materials[i] = material
            for material in copies:
                if material.users == 0:
                    bpy.data.materials.remove(material)
            imported["studio_material_mode"] = doc["material_mode"]
            if "edit_frame" in doc:
                imported.data.transform(Matrix(doc["edit_frame"]).inverted())
                imported.data.update()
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
            self.report({"INFO"}, "Preview imported (not publishable). Review and explicitly apply if correct."
                        + (" Materials: " + "; ".join(notes) if notes else ""))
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
            if doc["version"] == S.GROUP_VERSION:
                from . import studio_group
                self.report({"INFO"}, studio_group.apply_preview(context, preview, doc))
                return {"FINISHED"}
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
            check_materials(preview.data, old_mesh, doc["material_mode"])
            new_mesh = replacement_mesh(preview.data, old_mesh, doc["material_mode"])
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

class BOBBIN_OT_source_status(bpy.types.Operator):
    bl_idname = "bobbin.source_status"
    bl_label = "Source vs published"
    bl_description = ("Compare the selected meshes (or the whole scene) with the world's active revision: published "
                      "and unchanged, changed or moved since publishing, not published, reference (never published) "
                      "or loaded from another world")

    def execute(self, context):
        from ..services import source_status
        objects = list(context.selected_objects) or list(context.scene.objects)
        try:
            head, counts, _ = source_status.status(context, objects)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        summary = ", ".join(f"{n} {k}" for k, n in counts.items() if n)
        self.report({"WARNING"} if counts.get("other world") else {"INFO"},
                    f"Revision {head[:12]}: {summary or 'no meshes'}")
        return {"FINISHED"}


class BOBBIN_OT_refresh_explorer_names(bpy.types.Operator):
    bl_idname = "bobbin.refresh_explorer_names"
    bl_label = "Refresh Explorer Names"
    bl_description = "Refresh readable names for the Asset Explorer without saving the blend or publishing"

    def execute(self, context):
        from ..services import explorer_names
        root = world_dir(context)
        if not root:
            self.report({"WARNING"}, "Choose the world project first")
            return {"CANCELLED"}
        try:
            counts = explorer_names.update(context.scene, root)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Explorer names refreshed: {counts['placements']} placements, {counts['assets']} models. Reload Explorer.")
        return {"FINISHED"}


classes = (BOBBIN_OT_open_studio_session, BOBBIN_OT_import_studio_preview, BOBBIN_OT_apply_studio_preview,
           BOBBIN_OT_source_status, BOBBIN_OT_refresh_explorer_names)
