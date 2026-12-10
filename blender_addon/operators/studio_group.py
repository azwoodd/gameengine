# SPDX-License-Identifier: GPL-3.0-or-later
"""Multipart isolated sessions: the parts of one building edited together in one straightened modelling frame.

Each part stays its own object (mesh baked into the shared frame, identity transform), tagged with the placement it
came from. Only parts that actually changed come back, each as a new asset on its own placement; unchanged parts and
other users of a shared mesh keep the original asset. Every member is checked before anything is imported or applied.
Used by the operators in studio_sessions.py; nothing here publishes."""
import json
from types import SimpleNamespace

import bpy
from mathutils import Matrix

from ..services.identity import ASSET, PLACEMENT
from ..services.scene import fingerprint
from ..services import studio_sessions as S
from ..services import studio_guides as G
from .studio_sessions import check_materials, match_materials, replacement_mesh, resolve_edited_materials, source_object

CHANGED = "studio_group"    # on a preview: the placement IDs of every changed part of its session


def _signature(mesh):
    return fingerprint(mesh, names=False)


def _same(a, b, tolerance=1e-5):
    return all(abs(a[i][j] - b[i][j]) <= tolerance for i in range(4) for j in range(4))


def _originals(context, members):
    """{placement: object} for every member, each still exactly as the session saw it."""
    out = {}
    for m in members:
        obj = source_object(context, m)
        if not _same(Matrix(m["source_matrix"]), obj.matrix_world):
            raise ValueError(f"{obj.name}: moved since the session opened; reopen the edit session")
        if fingerprint(obj.data, obj) != m["source_fingerprint"]:
            raise ValueError(f"{obj.name}: geometry changed since the session opened; reopen the edit session")
        out[m["placement"]] = obj
    return out


def _check_part(part):
    if (part.type != "MESH" or not part.data.vertices or part.parent or part.constraints or part.modifiers
            or part.data.shape_keys or any(s.link == "OBJECT" for s in part.material_slots)):
        raise ValueError(f"{part.name}: apply modifiers and keep each part a static mesh without parents")
    if part.matrix_basis.determinant() <= 0:
        raise ValueError(f"{part.name}: mirrored or flattened transform; apply it in the session (Ctrl+A) first")


def export_session(context, root, packets, material_mode, include_surroundings):
    """Write studio_sessions/<uuid>/ (descriptor + source.blend) for several parts. Returns the folder."""
    objects = [source_object(context, p) for p in packets]
    hidden = [o.name for o in objects if not o.visible_get() or o.hide_select]
    if hidden:
        raise ValueError("Hidden or locked part(s): " + ", ".join(hidden[:4]))
    frame = G.frame_for([o.matrix_world @ v.co for o in objects for v in o.data.vertices])
    path = S.create_directory(root)
    collection, meshes = None, []
    try:
        collection = bpy.data.collections.new("BM_STUDIO_EDIT")
        if collection.name != "BM_STUDIO_EDIT":
            raise ValueError("Reserved edit session names already exist in this scene")
        members, points = [], []
        for number, obj in enumerate(objects, 1):
            mesh = obj.data.copy()
            meshes.append(mesh)
            if ASSET in mesh:       # never duplicate an authoritative identity
                del mesh[ASSET]
            mesh.transform(frame @ obj.matrix_world)
            mesh.update()
            part = bpy.data.objects.new(f"PART {number:02d} {obj.name}", mesh)
            part[S.MEMBER] = obj[PLACEMENT]
            collection.objects.link(part)
            points.extend(v.co.copy() for v in mesh.vertices)
            members.append({"placement": obj[PLACEMENT], "asset": obj.data[ASSET], "object": part.name,
                            "source_matrix": obj.matrix_world, "source_fingerprint": fingerprint(obj.data, obj),
                            "session_signature": _signature(mesh)})
        # One set of guides for the whole building: the guide builders see it as a single object in the frame.
        combined = bpy.data.meshes.new("BM_GROUP_PROXY")
        meshes.append(combined)
        combined.from_pydata(points, [], [])
        lo = [min(p[k] for p in points) for k in range(3)]
        hi = [max(p[k] for p in points) for k in range(3)]
        proxy = SimpleNamespace(
            data=combined, matrix_world=frame.inverted(),
            bound_box=[tuple((hi if i >> k & 1 else lo)[k] for k in range(3)) for i in range(8)])
        _, guide_meshes = G.make_guides(collection, context, proxy, include_surroundings, exclude=set(objects))
        meshes.extend(guide_meshes)
        S.write_group_descriptor(path, packets[0]["world"], packets[0]["revision"], members, material_mode, frame)
        bpy.data.libraries.write(str(path / "source.blend"), {collection}, path_remap="ABSOLUTE", fake_user=True)
        return path
    finally:
        if collection is not None:
            for o in list(collection.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.collections.remove(collection)
        for mesh in meshes:
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)


def _discard(before, keep=()):
    """Remove what an import appended and did not keep."""
    for obj in set(bpy.data.objects) - before["objects"]:
        if obj not in keep:
            bpy.data.objects.remove(obj, do_unlink=True)
    for kind in ("meshes", "materials"):
        blocks = getattr(bpy.data, kind)
        for block in set(blocks) - before[kind]:
            if block.users - int(block.use_fake_user) == 0:
                blocks.remove(block)


def import_preview(context, doc, filepath):
    """Non-publishing previews of the changed parts, at their original transforms. Returns the report text."""
    originals = _originals(context, doc["members"])
    if any(o.get("studio_session") == doc["session"] for o in context.scene.objects):
        raise ValueError("This session's preview is already in the scene; apply it or delete it first")
    known_materials = list(bpy.data.materials)
    before = {k: set(getattr(bpy.data, k)) for k in ("objects", "meshes", "materials")}
    previews = []
    try:
        with bpy.data.libraries.load(str(filepath), link=False) as (available, incoming):
            incoming.objects = list(available.objects)
        loaded = [o for o in incoming.objects if o is not None]
        parts = {}
        for obj in loaded:
            pid = obj.get(S.MEMBER)
            if pid is None or obj.get("studio_reference"):
                continue
            if pid in parts:
                raise ValueError(f"Two objects are the same part ({parts[pid].name}, {obj.name}): join or delete the copy")
            parts[pid] = obj
        missing = [m["object"] for m in doc["members"] if m["placement"] not in parts]
        if missing:
            raise ValueError("Missing from the session file: " + ", ".join(missing[:4])
                             + ". Keep every part; join new geometry into one of them")
        ignored = [o for o in loaded if o not in parts.values() and not o.get("studio_reference")]
        seen, notes, changed = {}, [], []
        for m in doc["members"]:
            part, original = parts[m["placement"]], originals[m["placement"]]
            _check_part(part)
            mesh = part.data
            reshaped = (not _same(part.matrix_basis, Matrix.Identity(4))
                        or _signature(mesh) != m["session_signature"])
            if doc["material_mode"] == "edit":
                notes += resolve_edited_materials(mesh, known_materials, seen)[0]      # _discard drops spare copies
            else:
                match_materials(mesh, original.data)
                for i, material in enumerate(original.data.materials):
                    mesh.materials[i] = material
            if reshaped or list(mesh.materials) != list(original.data.materials):
                changed.append((m, part, original))
        if not changed:
            raise ValueError("Nothing changed in this session")
        ids = json.dumps(sorted(m["placement"] for m, _, _ in changed))
        frame = Matrix(doc["frame"])
        for m, part, original in changed:
            old = Matrix(m["source_matrix"])
            part.data.transform((frame @ old).inverted() @ part.matrix_basis)   # modelling -> the part's own space
            part.data.update()
            del part[S.MEMBER]
            if ASSET in part.data:
                del part.data[ASSET]
            part.name = "Studio preview - " + original.name
            context.collection.objects.link(part)
            part.matrix_world = old
            part.bobbin.role = "REFERENCE"
            part["studio_session"] = doc["session"]
            part["studio_original"] = m["placement"]
            part[CHANGED] = ids
            part["studio_material_mode"] = doc["material_mode"]
            part.hide_render = True
            part.show_in_front = True
            previews.append(part)
    except Exception:
        _discard(before)
        raise
    _discard(before, keep=previews)
    for obj in context.selected_objects:
        obj.select_set(False)
    for obj in previews:
        obj.select_set(True)
    context.view_layer.objects.active = previews[0]
    text = (f"{len(previews)} changed part(s) previewed, {len(doc['members']) - len(previews)} unchanged "
            "(not publishable until applied)")
    if ignored:
        text += f"; {len(ignored)} extra object(s) ignored - join new geometry into a part"
    if notes:
        text += ". Materials: " + "; ".join(notes)
    return text


def apply_preview(context, preview, doc):
    """Give every changed part its new mesh, or change nothing. Returns the report text."""
    previews = [o for o in context.scene.objects
                if o.get("studio_session") == doc["session"] and o.type == "MESH" and o.bobbin.role == "REFERENCE"]
    expected = json.loads(preview.get(CHANGED, "[]"))
    if not expected or sorted(str(o.get("studio_original")) for o in previews) != expected:
        raise ValueError("The group preview is incomplete or duplicated; delete it and import the session again")
    members = {m["placement"]: m for m in doc["members"]}
    originals = _originals(context, doc["members"])
    plan = []
    for shown in previews:
        m = members.get(shown["studio_original"])
        if m is None:
            raise ValueError("Preview does not match this edit session")
        original = originals[m["placement"]]
        if not _same(Matrix(m["source_matrix"]), shown.matrix_world):
            raise ValueError(f"{shown.name} was moved; import the session again")
        if original.children or original.bobbin.is_door or any(
                o.bobbin.interior_shell == original for o in context.scene.objects):
            raise ValueError(f"{original.name}: door, parented or interior-shell assets require the existing "
                             "authoring workflow")
        _check_part(shown)
        check_materials(shown.data, original.data, doc["material_mode"])
        plan.append((original, shown))
    done = []
    try:
        for original, shown in plan:
            old = original.data
            new = replacement_mesh(shown.data, old, doc["material_mode"])
            old.use_fake_user = True        # retained for manual recovery
            original.data = new
            done.append((original, old, new))
    except Exception:
        for original, old, new in done:
            original.data = old
            bpy.data.meshes.remove(new)
        raise
    for obj in context.selected_objects:
        obj.select_set(False)
    for original, _, _ in done:
        original.select_set(True)
    context.view_layer.objects.active = done[0][0]
    return (f"{len(done)} part(s) updated with new assets; placement IDs preserved. "
            "Review, then Publish Selected (Delta).")
