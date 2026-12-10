# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender scene <-> world source records. Runs on the main thread only (bpy is not thread-safe).

Frames: Blender's scene is the authoring frame (+X east, +Y north, +Z up, metres, origin = world origin_e/n,
z = height - H0). glTF meshes are Y-up; Blender's importer/exporter converts mesh data, and placements carry
the object transform (docs/ASSET_CONTRACT_V1.md)."""
from array import array
import hashlib
import json
import math
from pathlib import Path
import re
import struct

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import interiors as interior_records
from . import material_graph as mgraph
from . import materials as matlib
from .common import FEATURE_LISTS, chunk_collection_id, new_uuid, normalised_quat, read_json, round_vec, sha256_file, valid_uuid
from .identity import ASSET, PLACEMENT, identity_error, local_editable, owners
from .manifest import Snapshot

FEATURE_ID = "bobbin_feature_id"      # rooms, portals, spawns
INTERIOR_ID = "bobbin_interior_id"    # on a shell placement object
DOOR_ID = "bobbin_door_id"            # door feature id, on the door placement object
COLLECTION_ID = "bobbin_collection_id"
MATERIAL_ID = "bobbin_material_id"    # custom (non-library) material UUID
SOURCE_GLB = "bobbin_source_glb"      # imported chunk asset: GLB path relative to source/
IMPORT_FP = "bobbin_import_fp"        # geometry fingerprint at import
SUFFIX = re.compile(r"\.\d{3,}$")
EXPORT_SETTINGS = dict(export_format="GLB", use_selection=True, export_apply=True, export_yup=True,
                       export_normals=True, export_tangents=True, export_texcoords=True, export_materials="EXPORT",
                       export_image_format="NONE", export_animations=False, export_skins=False, export_morph=False,
                       export_cameras=False, export_lights=False, export_extras=False, export_vertex_color="NONE",
                       export_attributes=False)


# ---- small helpers --------------------------------------------------------------------------------------
def world_objects(scene):
    return [o for o in scene.objects]


def is_placement_candidate(obj):
    # Meshes deformed by an armature are character assets (Publish Character), never static world placements.
    return (obj.type == "MESH" and obj.bobbin.role == "NONE"
            and not any(m.type == "ARMATURE" for m in obj.modifiers))


def bobbin_collections(obj):
    return [c for c in obj.users_collection if isinstance(c.get(COLLECTION_ID), str)]


def decompose(obj):
    loc, rot, scale = obj.matrix_world.decompose()
    return loc, rot, scale


def scale_problem(obj):
    _, _, s = decompose(obj)
    if min(s) <= 0:
        return f"{obj.name}: negative or zero scale is not supported for placements (apply the mirror to the mesh)"
    if max(abs(s.x - s.y), abs(s.x - s.z)) > 1e-4 * max(abs(s.x), 1e-9):
        return (f"{obj.name}: non-uniform scale {tuple(round(v, 4) for v in s)} is not supported for placements; "
                "apply the scale to the mesh (Ctrl+A) or make it uniform")
    return None


def placement_record(obj):
    loc, rot, scale = decompose(obj)
    return {"id": obj[PLACEMENT], "asset": obj.data[ASSET], "position_m": round_vec(loc),
            "rotation_xyzw": normalised_quat((rot.x, rot.y, rot.z, rot.w)), "scale": round(float(scale.x), 6)}


def fingerprint(mesh, rep=None, names=True):
    """Hash of everything that goes into the exported GLB: geometry, UVs, normals, material slot names and the
    representative object's modifier stack."""
    h = hashlib.sha256()

    def put(seq, attr, kind, width):
        data = array(kind, [0]) * (len(seq) * width) if kind in "iI" else array(kind, [0.0]) * (len(seq) * width)
        if len(seq):
            seq.foreach_get(attr, data)
        h.update(attr.encode())
        h.update(data.tobytes())

    put(mesh.vertices, "co", "f", 3)
    put(mesh.loops, "vertex_index", "i", 1)
    put(mesh.polygons, "loop_start", "i", 1)
    put(mesh.polygons, "material_index", "i", 1)
    put(mesh.polygons, "use_smooth", "i", 1)
    for uv in mesh.uv_layers:
        put(uv.data, "uv", "f", 2)
    normals = getattr(mesh, "corner_normals", None)
    if normals is not None:
        put(normals, "vector", "f", 3)
    if names:       # False: geometry only, for comparing meshes appended from another file (names gain suffixes)
        h.update(repr([m.name if m else "" for m in mesh.materials]).encode())
    if rep is not None:
        for mod in rep.modifiers:
            values = [mod.type, mod.name, mod.show_render]
            for prop in mod.bl_rna.properties:
                if prop.identifier in {"rna_type", "name", "show_expanded", "is_active", "show_in_editmode",
                                       "show_on_cage", "show_viewport", "persistent_uid"}:
                    continue
                value = getattr(mod, prop.identifier, None)
                if prop.type == "POINTER":
                    value = getattr(value, "name", None)
                elif prop.type == "COLLECTION":
                    continue
                elif hasattr(value, "__len__") and not isinstance(value, str):
                    value = tuple(value)
                values.append((prop.identifier, value))
            h.update(repr(values).encode())
    return h.hexdigest()


def glb_json(path):
    data = Path(path).read_bytes()
    if data[:4] != b"glTF" or len(data) < 20:
        raise ValueError(f"{path}: not a GLB file")
    length, kind = struct.unpack_from("<II", data, 12)
    if kind != 0x4E4F534A:
        raise ValueError(f"{path}: first GLB chunk is not JSON")
    return json.loads(data[20:20 + length])


def check_exported_glb(doc):
    problems = []
    if len(doc.get("nodes", [])) != 1 or len(doc.get("meshes", [])) != 1:
        problems.append("export must contain exactly one node and one mesh")
    node = (doc.get("nodes") or [{}])[0]
    if any(k in node for k in ("matrix", "translation", "rotation", "scale", "children")):
        problems.append("exported node is not at the identity transform")
    for prim in (doc.get("meshes") or [{}])[0].get("primitives", []):
        if "material" not in prim:
            problems.append("a primitive has no material (assign a material to every face)")
    if doc.get("extensionsRequired"):
        problems.append(f"exporter requires extensions {doc['extensionsRequired']}")
    return problems


# ---- materials ------------------------------------------------------------------------------------------
TERRAIN = "bobbin_terrain"     # V1.3 ADR-024: layered terrain material settings (JSON, see terrain_settings)
SPLAT_UV = "bobbin_splat"      # the UV map a layered terrain material samples its splat with


def terrain_settings(mat):
    """Layered terrain settings of a material made by Paint Terrain Layers, or None:
    {"layers": [library names], "tile_m": [metres], "splat": path relative to source/, "uv_map": name,
     "size": [w, h]}."""
    raw = mat.get(TERRAIN) if mat is not None else None
    if not raw:
        return None
    try:
        doc = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("layers") else None


def library_name_of(mat, names):
    if mat is None:
        return None
    if mat.bobbin.library:
        return mat.bobbin.library
    base = SUFFIX.sub("", mat.name)
    return base if base in names else None


def _image_source(image, role, problems, mat):
    """Where the pixels of `image` come from: ("file", path) for a PNG/JPEG/DDS on disk, ("packed", bytes, ext) for a
    packed PNG/JPEG/DDS, ("convert", image) for any other format Blender can read (converted to PNG when publishing),
    or None with a problem. V1.2 rejected packed images (V1.3 defect A01: imported GLBs pack their textures)."""
    name = getattr(image, "name", "?")
    if image is None:
        problems.append(f"material {mat.name}: {role} has no image")
        return None
    if image.source == "TILED":
        problems.append(f"material {mat.name}: {role} image {name} is a UDIM tile set (not supported; bake to one image)")
        return None
    if image.source not in ("FILE",) and image.packed_file is None:
        problems.append(f"material {mat.name}: {role} image {name} is a {image.source.lower()} image; save it to a file")
        return None
    if image.packed_file is not None:
        data = bytes(image.packed_file.data)
        for magic, ext in matlib.IMAGE_MAGIC.items():
            if data.startswith(magic):
                return ("packed", data, ext)
        return ("convert", image)
    path = Path(bpy.path.abspath(image.filepath, library=image.library)).resolve() if image.filepath else None
    if path is None or not path.is_file():
        problems.append(f"material {mat.name}: {role} image file {image.filepath!r} does not exist")
        return None
    kind = matlib.image_kind(path)
    if kind is None:
        return ("convert", image)
    if kind == ".dds":                  # V1.4 Phase T: compiled from the DDS itself (never converted or renamed)
        from . import texture_naming
        info = texture_naming.dds_info(path)
        if not info or not info["supported"]:
            problems.append(f"material {mat.name}: {role} image {path.name}: "
                            f"{info['problem'] if info else 'damaged DDS header'}")
            return None
    return ("file", path)


def _convert_to_png(image, dest):
    """Write `image`'s pixels to dest as PNG through Blender's own image IO (TIFF, TGA, BMP, WebP, EXR, DDS...).
    A copy is saved so the user's image keeps its path, format and packing."""
    copy = image.copy()
    try:
        copy.file_format = "PNG"
        copy.filepath_raw = str(dest)
        copy.save(filepath=str(dest))
    finally:
        bpy.data.images.remove(copy)
    if not Path(dest).is_file() or matlib.image_kind(dest) != ".png":
        raise OSError(f"could not convert image {image.name} to PNG")


def materialise_image(source, work_dir):
    """Path to a PNG/JPEG file for an _image_source result (extracted/converted files go to work_dir, named by
    content so nothing unrelated is ever overwritten)."""
    kind = source[0]
    if kind == "file":
        return source[1]
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if kind == "packed":
        data, ext = source[1], source[2]
        target = work_dir / (hashlib.sha256(data).hexdigest()[:24] + ext)
        if not target.is_file():
            tmp = target.with_suffix(ext + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        return target
    image = source[1]
    tmp = work_dir / f".convert-{hashlib.sha256(image.name.encode()).hexdigest()[:12]}.png"
    _convert_to_png(image, tmp)
    target = work_dir / (sha256_file(tmp)[:24] + ".png")
    tmp.replace(target)
    return target


def custom_material_plan(mat):
    """(Analysis, texture plan, problems) for a non-library material (services/material_graph.py, ADR-022)."""
    analysis = mgraph.analyse(mat)
    plan, plan_problems = mgraph.texture_plan(analysis)
    problems = list(analysis.problems) + [f"material {mat.name}: {p}" for p in plan_problems]
    refs = [(role, plan[role]) for role in ("base", "normal", "orm")] + list(plan["channels"].items())
    for role, ref in refs:
        if ref is not None:
            _image_source(ref.image, role, problems, mat)
    return analysis, plan, problems


def analyse_custom_material(mat, work_dir=None):
    """(constants, images, problems) - the V1.2 API used by Publish Character. constants are the glTF factors;
    images maps role (base, normal, orm, ao, roughness, metallic) -> PNG/JPEG path, extracting packed or
    converting other images into work_dir (default: Blender's temporary directory) only when there are no
    problems; images["_channels"] gives the channel (0..3) read from each separate ao/roughness/metallic map."""
    analysis, plan, problems = custom_material_plan(mat)
    const = {"base_color": analysis.base_color, "metallic": analysis.metallic, "roughness": analysis.roughness,
             "normal_strength": analysis.normal_strength}
    images = {}
    if problems:
        return const, images, problems
    work = Path(work_dir or bpy.app.tempdir or ".") / "worldbuilder_images"
    for role in ("base", "normal", "orm"):
        if plan[role] is not None:
            images[role] = materialise_image(_image_source(plan[role].image, role, [], mat), work)
    channels = {}
    for role, ref in plan["channels"].items():
        if ref is not None:
            images[role] = materialise_image(_image_source(ref.image, role, [], mat), work)
            channels[role] = mgraph.CHANNEL_INDEX[ref.channel]
    if channels:
        images["_channels"] = channels
    if "normal" in images and abs(analysis.normal_strength - 1.0) > 1e-4:
        images["_normal_strength"] = min(max(analysis.normal_strength, 0.0), 10.0)
    return const, images, problems


def uv_plan(mat, names):
    """(uv map name or None = active render map, transform or None) the material samples. Library materials
    sample the active render UV map without a transform."""
    terrain = terrain_settings(mat)
    if terrain:
        return terrain.get("uv_map") or SPLAT_UV, None
    if mat is None or library_name_of(mat, names):
        return None, None
    _, plan, _ = custom_material_plan(mat)
    return plan["uv_map"], plan["transform"]


def _custom_problems(mat):
    return custom_material_plan(mat)[2]


def validate_material(mat, names):
    """Problems for one material slot material (library mapping or valid PBR set)."""
    if mat is None:
        return ["empty material slot"]
    terrain = terrain_settings(mat)
    if terrain:
        missing = [n for n in terrain["layers"] if n not in names]
        if missing:
            return [f"material {mat.name}: terrain layer(s) {', '.join(missing)} not in the starter library"]
        if len(terrain["layers"]) > 1 and not terrain.get("splat"):
            return [f"material {mat.name}: terrain has no splat image (run Paint Terrain Layers again)"]
        return []
    lib = library_name_of(mat, names)
    if mat.bobbin.library and mat.bobbin.library not in names:
        return [f"material {mat.name}: library material {mat.bobbin.library!r} is not in the starter library"]
    if lib:
        return []
    return _custom_problems(mat)


def mesh_material_problems(mesh, names):
    problems = []
    if not mesh.materials:
        return [f"mesh {mesh.name}: no material slots (assign a library or PBR material)"]
    used = set()
    if len(mesh.polygons):
        indices = array("i", [0]) * len(mesh.polygons)
        mesh.polygons.foreach_get("material_index", indices)
        used = set(indices)
    active = next((l.name for l in mesh.uv_layers if l.active_render), mesh.uv_layers[0].name if mesh.uv_layers else None)
    for k, mat in enumerate(mesh.materials):
        if k not in used and mat is None:
            continue
        for p in validate_material(mat, names):
            problems.append(f"mesh {mesh.name} slot {k}: {p}")
        # V1.4: an implicit UV reference (the active render map) is treated as the material's explicit map; that
        # holds only on meshes whose active render map IS that map.
        if mat is not None and not library_name_of(mat, names) and not terrain_settings(mat) and mat.node_tree:
            try:
                analysis = mgraph.analyse(mat)
            except Exception:  # noqa: BLE001 - analyse problems are reported by validate_material
                continue
            explicit = {r.uv_map for r in analysis.textures.values() if r.uv_map}
            implicit = any(r.uv_map is None for r in analysis.textures.values())
            if implicit and len(explicit) == 1 and active not in explicit:
                problems.append(f"mesh {mesh.name} slot {k}: material {mat.name} samples UV map "
                                f"{next(iter(explicit))!r} and the active map {active!r} - make "
                                f"{next(iter(explicit))!r} the active render map or point every texture at one map")
    return problems


def terrain_record(mat, terrain, engine_dir, source_dir, notes, extra):
    """Source record of a layered terrain material (ADR-024). Its layers are starter-library materials whose
    records are added to `extra` (id -> record) so they are published with it."""
    layer_ids = []
    for name in terrain["layers"]:
        record = matlib.library_record(name, engine_dir, source_dir, notes)
        extra[record["id"]] = record
        layer_ids.append(record["id"])
    splat = None
    if terrain.get("splat"):
        path = Path(source_dir) / terrain["splat"]
        for img in bpy.data.images:  # hand-painted in Texture Paint mode and not saved yet: save it first
            if img.filepath and img.is_dirty and Path(bpy.path.abspath(img.filepath)).resolve() == path.resolve():
                img.save()
        if not path.is_file():
            raise ValueError(f"material {mat.name}: splat image {terrain['splat']} is missing "
                             "(run Paint Terrain Layers again)")
        splat = matlib.stage_texture(path, source_dir)
    mid = mat.get(MATERIAL_ID)
    if not valid_uuid(mid):
        mid = mat[MATERIAL_ID] = new_uuid()
    first = matlib.library(engine_dir).get(terrain["layers"][0], {})
    surface = first.get("surface") if first.get("surface") in matlib.SURFACES else "grass"
    record = matlib.custom_record(mid, mat.name, [1.0, 1.0, 1.0, 1.0], 0.0, 1.0, "opaque", 0.5, surface,
                                  int(terrain.get("max_size", 1024)), {}, source_dir)
    tiles = [float(t) for t in terrain.get("tile_m") or []]
    if len(tiles) != len(layer_ids):
        tiles = [float(matlib.library(engine_dir).get(n, {}).get("tile_m") or 2.0) for n in terrain["layers"]]
    record["terrain"] = {"layers": layer_ids, "tile_m": [round(min(max(t, 0.05), 1000.0), 6) for t in tiles],
                         "splat": splat}
    return mid, record


def material_record(mat, names, engine_dir, source_dir, notes, extra=None):
    """(material id, source record, is_library). Layered terrain materials add their layers' records to
    `extra`."""
    terrain = terrain_settings(mat)
    if terrain:
        mid, record = terrain_record(mat, terrain, engine_dir, source_dir, notes, {} if extra is None else extra)
        return mid, record, False
    lib = library_name_of(mat, names)
    if lib:
        record = matlib.library_record(lib, engine_dir, source_dir, notes)
        variation = matlib.variation_of(mat.bobbin)
        if variation:                     # V1.4 Phase T.7: a derived library record (the shared one is unchanged)
            record = matlib.varied_library_record(record, variation)
        window = matlib.window_of(mat.bobbin)
        if window:                        # V1.5 Window material
            record = matlib.window_library_record(record, window)
        return record["id"], record, True
    analysis, plan, problems = custom_material_plan(mat)
    if problems:
        raise ValueError("; ".join(problems))
    work = Path(source_dir) / "worldbuilder" / "extracted"
    images, channels = {}, {}
    for role in ("base", "normal", "orm"):
        if plan[role] is not None:
            images[role] = materialise_image(_image_source(plan[role].image, role, [], mat), work)
    for role, ref in plan["channels"].items():
        if ref is not None:
            images[role] = materialise_image(_image_source(ref.image, role, [], mat), work)
            if mgraph.CHANNEL_INDEX[ref.channel] != 0:
                channels[role] = mgraph.CHANNEL_INDEX[ref.channel]
    mid = mat.get(MATERIAL_ID)
    if not valid_uuid(mid):
        mid = mat[MATERIAL_ID] = new_uuid()
    settings = mat.bobbin
    record = matlib.custom_record(mid, mat.name, analysis.base_color, analysis.metallic, analysis.roughness,
                                  settings.alpha, settings.alpha_cutoff, settings.surface, settings.max_size,
                                  images, source_dir)
    if channels:
        record["channels"] = channels
    if "normal" in images and abs(analysis.normal_strength - 1.0) > 1e-4:
        record["normal_strength"] = round(min(max(analysis.normal_strength, 0.0), 10.0), 6)
    if analysis.emissive > 0:
        record["emissive"] = round(min(analysis.emissive, 20.0), 6)
    if plan.get("texture_transforms"):   # V1.4: textures with different transforms (e.g. the imported "Floor")
        record["uv_transforms"] = plan["texture_transforms"]
    if plan.get("channel_ops"):          # V1.4: inverted channels (gloss -> roughness)
        record["channel_ops"] = plan["channel_ops"]
    if plan.get("normal_options"):       # V1.4: DirectX normal maps
        record["normal_options"] = plan["normal_options"]
    variation = matlib.variation_of(settings)
    if variation:                        # V1.4 Phase T.7: procedural world-space surface variation
        record["variation"] = variation
    window = matlib.window_of(settings)
    if window:                           # V1.5 native interior-mapped Window material
        if "picture" in window and "base" not in images:
            raise ValueError(f"material {mat.name}: a Window picture needs an image on Base Color")
        record["window"] = window
        record["surface"] = "window"
        record["alpha"] = "opaque"
        notes.append(f"{mat.name}: Window material ({window['type']}, rooms {window['room_width_m']} x "
                     f"{window['room_height_m']} x {window['room_depth_m']} m, {window['mapping']} mapping)")
    elif settings.alpha == "opaque" and analysis.alpha_value < 0.999:
        notes.append(f"{mat.name}: see-through in Blender (alpha {analysis.alpha_value:.2f}) but publishes SOLID; "
                     "set its Alpha to Blend in the WorldBuilder material settings")
    notes.extend(analysis.notes)
    return mid, record, False


LIBRARY_PREVIEW = "bobbin_library_preview"  # version of the shader nodes built for a library material


def build_library_nodes(mat, name, engine_dir):
    """Principled BSDF preview of a starter-library material with the same textures and factors the engine uses
    (V1.3 §10.1: V1.2 showed only a flat viewport colour, so brick size and orientation could not be judged
    before publishing). Base colour sRGB; normal (OpenGL/glTF +Y) and ARM (R AO, G roughness, B metallic) as
    Non-Color data; the library constants multiply the maps exactly like the runtime shader. Lighting differs
    from the engine; texture placement, scale and orientation are the same (both use the mesh's active UV map).
    Returns True when textures were found."""
    record = matlib.library_record(name, engine_dir, None, [], stage=False) if engine_dir else None
    entry = matlib.library(engine_dir).get(name) if engine_dir else None
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (250, 0)
    tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    colour = (record or {}).get("base_color") or matlib.FALLBACK_COLOURS.get(name, [0.8, 0.8, 0.8, 1.0])
    metallic = float((record or {}).get("metallic", 1.0 if name == "metal" else 0.0))
    roughness = float((record or {}).get("roughness", 0.9))
    files = (entry or {}).get("files", {})
    found = False

    def image(role, colorspace, y):
        nonlocal found
        rel = files.get(role)
        if not rel:
            return None
        path = Path(engine_dir) / rel
        if not path.is_file():
            return None
        node = tree.nodes.new("ShaderNodeTexImage")
        node.location = (-500, y)
        node.image = bpy.data.images.load(str(path), check_existing=True)
        try:
            node.image.colorspace_settings.name = colorspace
        except TypeError:
            pass
        node.label = f"{name} {role}"
        found = True
        return node

    base = image("base", "sRGB", 300)
    if base is not None:
        if any(abs(c - 1.0) > 1e-6 for c in colour[:3]):
            mix = tree.nodes.new("ShaderNodeMix")
            mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.location = (-100, 300)
            colour_in = [s for s in mix.inputs if s.type == "RGBA"]
            tree.links.new(base.outputs["Color"], colour_in[0])
            colour_in[1].default_value = list(colour[:3]) + [1.0]
            tree.links.new(mix.outputs["Result"] if "Result" in mix.outputs else mix.outputs[2], bsdf.inputs["Base Color"])
        else:
            tree.links.new(base.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = list(colour[:3]) + [1.0]
    arm = image("arm", "Non-Color", 0)
    if arm is not None:
        sep = tree.nodes.new("ShaderNodeSeparateColor")
        sep.location = (-250, 0)
        tree.links.new(arm.outputs["Color"], sep.inputs["Color"])
        for channel, socket, factor in (("Green", "Roughness", roughness), ("Blue", "Metallic", metallic)):
            if abs(factor - 1.0) > 1e-6:
                m = tree.nodes.new("ShaderNodeMath")
                m.operation = "MULTIPLY"
                m.location = (0, -100 if socket == "Roughness" else -250)
                tree.links.new(sep.outputs[channel], m.inputs[0])
                m.inputs[1].default_value = factor
                tree.links.new(m.outputs["Value"], bsdf.inputs[socket])
            else:
                tree.links.new(sep.outputs[channel], bsdf.inputs[socket])
    else:
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
    normal = image("normal", "Non-Color", -400)
    if normal is not None:
        nm = tree.nodes.new("ShaderNodeNormalMap")
        nm.location = (-100, -400)
        tree.links.new(normal.outputs["Color"], nm.inputs["Color"])
        tree.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    alpha = float(colour[3]) if len(colour) > 3 else 1.0
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 1.0:
        for attr, value in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            if hasattr(mat, attr):
                try:
                    setattr(mat, attr, value)
                except (TypeError, ValueError):
                    pass
    emissive = float((record or {}).get("emissive", 0.0) or 0.0)
    if emissive > 0:
        socket = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
        if socket is not None:
            socket.default_value = list(colour[:3]) + [1.0]
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emissive
    mat.diffuse_color = list(colour[:3]) + [alpha]
    mat[LIBRARY_PREVIEW] = 1
    return found


def ensure_library_material(name, engine_dir=None):
    """One shared Blender material per starter-library name, shown with its real textures (build_library_nodes).
    V1.2 materials (flat colour only) are upgraded in place the first time they are used, keeping their name and
    library identity; a material whose nodes the user has edited since is left alone."""
    for mat in bpy.data.materials:
        if mat.bobbin.library == name and mat.library is None:
            if engine_dir and mat.get(LIBRARY_PREVIEW) is None and not _has_image_nodes(mat):
                build_library_nodes(mat, name, engine_dir)
            return mat
    mat = bpy.data.materials.new(name)
    mat.bobbin.library = name
    mat.diffuse_color = matlib.FALLBACK_COLOURS.get(name, [0.8, 0.8, 0.8, 1.0])
    if engine_dir:
        build_library_nodes(mat, name, engine_dir)
    return mat


def _has_image_nodes(mat):
    tree = getattr(mat, "node_tree", None)
    return bool(tree) and any(n.type == "TEX_IMAGE" for n in tree.nodes)


# ---- asset settings --------------------------------------------------------------------------------------
def lod_record(settings):
    if not settings.lod_enabled:
        return None, None
    try:
        ratios = [float(x) for x in settings.lod_ratios.replace(";", ",").split(",") if x.strip()]
    except ValueError:
        return None, f"LOD ratios {settings.lod_ratios!r} are not numbers"
    if len(ratios) > 7 or any(not 0 < r < 1 for r in ratios) or any(b >= a for a, b in zip(ratios, ratios[1:])):
        return None, f"LOD ratios {ratios} must be at most 7 values, strictly decreasing, each in (0, 1)"
    return {"ratios": ratios, "max_error": round(float(settings.lod_max_error), 6)}, None


def asset_settings_record(mesh):
    s = mesh.bobbin
    lod, problem = lod_record(s)
    record = {"collision": s.collision, "lod": lod, "cast_shadow": bool(s.cast_shadow)}
    if s.streaming != "cell":
        record["streaming"] = s.streaming
    return record, problem


# ---- interiors -------------------------------------------------------------------------------------------
def _ensure_id(obj, key):
    value = obj.get(key)
    if not valid_uuid(value):
        value = obj[key] = new_uuid()
    return value


def room_corners_world(obj):
    if obj.type == "EMPTY":
        s = obj.empty_display_size
        local = [Vector((x * s, y * s, z * s)) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    else:
        local = [Vector(c) for c in obj.bound_box]
    return [obj.matrix_world @ v for v in local]


def portal_points_world(obj):
    if obj.type != "MESH" or not obj.data.polygons:
        return None
    poly = obj.data.polygons[0]
    return [obj.matrix_world @ obj.data.vertices[i].co for i in poly.vertices]


def to_local_runtime(frame_obj, world_point):
    inv = frame_obj.matrix_world.inverted_safe()
    return interior_records.local_runtime(list(inv @ world_point))


def interior_features(scene, scope=None, problems=None):
    """Interiors and doors as manifest features (shell-local / door-local runtime frames)."""
    problems = [] if problems is None else problems
    objects = list(scene.objects)
    scope = set(objects if scope is None else scope)
    rooms = [o for o in objects if o.bobbin.role == "ROOM"]
    portals = [o for o in objects if o.bobbin.role == "PORTAL"]
    door_objs = [o for o in objects if o.type == "MESH" and o.bobbin.is_door]
    shells = []
    for o in rooms + portals:
        shell = o.bobbin.interior_shell
        if shell is None:
            problems.append(f"{o.name}: {o.bobbin.role.lower()} has no interior shell")
        elif shell not in shells:
            shells.append(shell)
    portal_door = {}
    for d in door_objs:
        if d.bobbin.door_portal is not None:
            if d.bobbin.door_portal in portal_door:
                problems.append(f"{d.name}: portal {d.bobbin.door_portal.name} already has door {portal_door[d.bobbin.door_portal].name}")
            portal_door.setdefault(d.bobbin.door_portal, d)
    interiors = []
    for shell in shells:
        members = [o for o in rooms + portals if o.bobbin.interior_shell == shell]
        if not (scope & set(members + [shell])):
            continue
        if not shell.get(PLACEMENT):
            problems.append(f"interior shell {shell.name}: assign placement IDs first")
            continue
        record = {"id": _ensure_id(shell, INTERIOR_ID), "shell": shell[PLACEMENT], "rooms": [], "portals": []}
        for room in sorted((o for o in members if o.bobbin.role == "ROOM"), key=lambda o: o.name):
            corners = [to_local_runtime(shell, c) for c in room_corners_world(room)]
            record["rooms"].append({"id": _ensure_id(room, FEATURE_ID), "bounds": interior_records.bounds_of(corners)})
        for portal in sorted((o for o in members if o.bobbin.role == "PORTAL"), key=lambda o: o.name):
            points = portal_points_world(portal)
            if points is None:
                problems.append(f"portal {portal.name}: must be a mesh with one polygon (quad plane)")
                continue
            ends = []
            for room, outside, label in ((portal.bobbin.room_a, portal.bobbin.a_outside, "A"),
                                         (portal.bobbin.room_b, portal.bobbin.b_outside, "B")):
                if outside:
                    ends.append(interior_records.OUTSIDE)
                elif room is not None and room.bobbin.role == "ROOM":
                    ends.append(_ensure_id(room, FEATURE_ID))
                else:
                    problems.append(f"portal {portal.name}: side {label} needs a room or 'outside'")
                    ends.append(f"missing-{label}")
            door = portal_door.get(portal)
            record["portals"].append({"id": _ensure_id(portal, FEATURE_ID), "a": ends[0], "b": ends[1],
                                      "polygon": [to_local_runtime(shell, p) for p in points],
                                      "see": bool(portal.bobbin.see), "walk": bool(portal.bobbin.walk),
                                      "door": _ensure_id(door, DOOR_ID) if door is not None else None})
        interiors.append(record)
    doors = []
    for d in door_objs:
        if d not in scope:
            continue
        if not d.get(PLACEMENT):
            problems.append(f"door {d.name}: assign placement IDs first")
            continue
        hinge = d.bobbin.hinge
        if hinge is None:
            problems.append(f"door {d.name}: has no hinge empty")
            continue
        portal = d.bobbin.door_portal
        doors.append({"id": _ensure_id(d, DOOR_ID), "placement": d[PLACEMENT],
                      "hinge_local_m": to_local_runtime(d, hinge.matrix_world.translation),
                      "open_deg": round(float(d.bobbin.open_deg), 6), "open": bool(d.bobbin.door_open),
                      "portal": _ensure_id(portal, FEATURE_ID) if portal is not None else None})
    return interiors, doors


NOT_DRIVEABLE = ("footway", "path", "cycleway", "steps", "bridleway", "pedestrian", "track")


def road_feature(obj):
    """Road feature (source.v2 `roads`, authoring frame) for a curve built with Road From Curve: the rounded,
    resampled centre line the road meshes were built along, its class, width and direction - used by the
    engine for traffic lanes."""
    from ..operators.roads import PARAMS, centreline
    from . import roads as R
    params = json.loads(obj.get(PARAMS, "{}"))
    p = dict(R.DEFAULTS, **params)
    pts = R.road_points(centreline(obj), params)
    step = p["step"]
    while len(pts) > 4000:  # schema limit 4096 points per road
        step *= 2
        pts = R.resample(R.fillet(centreline(obj), p["width"] / 2 + p["pavement"] + 1.0), step)
    kind = str(obj.get("osm_highway") or "residential")
    oneway = bool(obj.get("osm_oneway", False)) or bool(params.get("oneway", False))
    if params.get("drive") is False:  # V1.3 presets: cycle routes and pedestrian areas carry no traffic
        kind = {"cycle_route": "cycleway", "pedestrian_area": "pedestrian"}.get(params.get("preset"), "footway")
    return {"id": _ensure_id(obj, FEATURE_ID), "kind": kind[:64], "name": obj.name[:256],
            "lanes": 0 if kind in NOT_DRIVEABLE else (1 if oneway else 2), "oneway": oneway,
            "width_m": round(float(p["width"]), 3), "layer": 0,
            "points_m": [round_vec(q, 3) for q in pts], "source": {"tool": "WorldBuilder Road From Curve"}}


def spawn_record(obj):
    loc, rot, _ = decompose(obj)
    forward = rot @ Vector((0.0, 1.0, 0.0))
    yaw = math.degrees(math.atan2(-forward.x, forward.y))
    return {"id": _ensure_id(obj, FEATURE_ID), "position_m": round_vec(loc), "yaw_deg": round(yaw, 4) + 0.0}


def heading_yaw_deg(obj):
    """Heading from the object's +Y axis: 0 = north, counter-clockwise positive (as spawns)."""
    _, rot, _ = decompose(obj)
    forward = rot @ Vector((0.0, 1.0, 0.0))
    return math.degrees(math.atan2(-forward.x, forward.y))


def water_feature(obj):
    """Source water feature from a WATER-role mesh (world-space flat sheet) and its WATER_EXIT children."""
    from . import authoring
    mesh = obj.data
    mw = obj.matrix_world
    verts = [tuple(mw @ v.co) for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    exits = [tuple(c.matrix_world.translation) for c in sorted(obj.children, key=lambda c: c.name)
             if c.bobbin.role == "WATER_EXIT"]
    record, _ = authoring.water_record(_ensure_id(obj, FEATURE_ID), verts, faces, float(obj.bobbin.water_depth), exits)
    return record


VEHICLE_PART_ROLES = {"VEHICLE_BODY", "VEHICLE_WHEEL", "VEHICLE_SEAT", "VEHICLE_EXIT", "VEHICLE_COM"}


def vehicle_parts(root):
    """Template parts under a VEHICLE root (any depth), by role."""
    parts = {r: [] for r in VEHICLE_PART_ROLES}
    for child in sorted(root.children_recursive, key=lambda c: c.name):
        if child.bobbin.role in parts:
            parts[child.bobbin.role].append(child)
    return parts


def _vehicle_frame(root, obj):
    """Matrix from obj's local space to the root's local (authoring) space."""
    return root.matrix_world.inverted() @ obj.matrix_world


def _runtime(v):
    return [v[0] + 0.0, v[2] + 0.0, -v[1] + 0.0]  # authoring (x right, y forward, z up) -> vehicle frame


def bake_vehicle_mesh(context, root, obj, keep_translation):
    """Evaluated mesh of `obj` (modifiers applied) baked into the vehicle frame: the body keeps its offset from
    the root; a wheel keeps only its rotation/scale, so its mesh is centred on the wheel. The baked mesh gets
    a stable asset ID derived from the source mesh and the transform, so unchanged parts are not re-exported."""
    import uuid
    depsgraph = context.evaluated_depsgraph_get()
    rel = _vehicle_frame(root, obj)
    if not keep_translation:
        rel = rel.to_3x3().to_4x4()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph)
    mesh.transform(rel)
    if rel.determinant() < 0:
        mesh.flip_normals()
    mesh.name = f"__vehicle_{obj.name}"
    source_id = obj.data.get(ASSET) or obj.data.name
    key = f"{source_id}:{[round(x, 5) for row in rel for x in row]}"
    mesh[ASSET] = str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbin-vehicle-part:" + key))
    mesh["bobbin_derived_id"] = True        # identical parts share this ID on purpose (auto_identity.DERIVED)
    mesh.bobbin.collision = "none"
    mesh.bobbin.cast_shadow = obj.data.bobbin.cast_shadow
    return mesh


def wheel_measure(mesh):
    """Radius (max distance from the axle, X) and width (X extent) of a wheel mesh centred on its wheel."""
    if not mesh.vertices:
        return 0.0, 0.0
    xs = [v.co.x for v in mesh.vertices]
    r = max(math.hypot(v.co.y, v.co.z) for v in mesh.vertices)
    return r, max(xs) - min(xs)


def vehicle_feature(obj, source_dir, engine_dir):
    from . import authoring
    rel, _ = authoring.stage_vehicle_definition(obj.bobbin.vehicle_definition, source_dir, engine_dir)
    loc, _, _ = decompose(obj)
    return authoring.vehicle_record(_ensure_id(obj, FEATURE_ID), rel, list(loc), heading_yaw_deg(obj))


# ---- snapshot -------------------------------------------------------------------------------------------
class ExportItem:
    def __init__(self, mesh, rep, fp):
        self.mesh, self.rep, self.fp = mesh, rep, fp


def gather(context, scope, engine_dir, source_dir, state, export_dir):
    """Build a Snapshot from `scope` objects. Exports changed meshes to GLB (main thread). Returns
    (snapshot, problems, info)."""
    scene = context.scene
    from . import auto_identity
    auto_identity.fix_duplicates(bpy)   # V1.4: copies made since the last check get their own IDs first
    names = set(matlib.library_names(engine_dir))
    snap = Snapshot()
    problems, notes = [], []
    placements = [o for o in scope if is_placement_candidate(o)]
    for obj in placements:
        if not local_editable(obj):
            problems.append(f"{obj.name}: linked or overridden data cannot be published; make it local first")
            continue
        if PLACEMENT not in obj or ASSET not in obj.data:
            problems.append(f"{obj.name}: missing IDs; select it and use Assign Missing IDs")
            continue
        error = identity_error([obj])
        if error:
            problems.append(error)
            continue
        problem = scale_problem(obj)
        if problem:
            problems.append(problem)
            continue
        snap.placements[obj[PLACEMENT]] = placement_record(obj)
        snap.present.add(obj[PLACEMENT])
        groups = bobbin_collections(obj)
        if len(groups) > 1:
            problems.append(f"{obj.name}: in several world collections ({', '.join(c.name for c in groups)})")
        for group in groups:
            snap.collections.setdefault(group[COLLECTION_ID], [])
    for group in {c for o in placements for c in bobbin_collections(o)}:
        snap.collections[group[COLLECTION_ID]] = sorted(
            o[PLACEMENT] for o in group.all_objects if o in set(placements) and o.get(PLACEMENT) in snap.present)
    meshes = {}
    for obj in sorted(placements, key=lambda o: o.name):
        if obj.get(PLACEMENT) in snap.present:
            meshes.setdefault(obj.data, []).append(obj)
    exports = []
    material_ids = {}

    def material_id_for(mat):
        if mat in material_ids:
            return material_ids[mat]
        extra = {}
        try:
            mid, record, is_lib = material_record(mat, names, engine_dir, source_dir, notes, extra)
        except (ValueError, KeyError, OSError) as error:
            problems.append(str(error))
            material_ids[mat] = None
            return None
        for lid, lrec in extra.items():  # layered terrain: its layer materials (starter library)
            snap.materials[lid] = lrec
            snap.library_materials.add(lid)
        snap.materials[mid] = record
        if is_lib:
            snap.library_materials.add(mid)
        material_ids[mat] = mid
        return mid

    for mesh, users in meshes.items():
        aid = mesh[ASSET]
        rep = users[0]
        mats = mesh_material_problems(mesh, names)
        if mats:
            problems += mats
            continue
        stacks = {tuple((m.type, m.name) for m in u.modifiers) for u in users}
        if len(stacks) > 1:
            notes.append(f"mesh {mesh.name}: users have different modifier stacks; {rep.name}'s stack is exported")
        settings, problem = asset_settings_record(mesh)
        if problem:
            problems.append(f"mesh {mesh.name}: {problem}")
            continue
        fp = fingerprint(mesh, rep)
        plans = mesh_uv_plans(mesh, names)
        uv_sig = uv_signature(mesh, plans)
        if uv_sig:  # only meshes that need a UV bake get a new fingerprint (V1.2 exports stay cached)
            fp = hashlib.sha256((fp + "|uv:" + uv_sig).encode()).hexdigest()
        record = {"id": aid, "glb": None, "materials": None, **settings}
        source_glb = mesh.get(SOURCE_GLB)
        cached = state.mesh(aid)
        if source_glb and fp == mesh.get(IMPORT_FP) and (Path(source_dir) / source_glb).is_file():
            record["glb"] = source_glb
            ids = [material_id_for(m) for m in mesh.materials]
        elif cached and cached.get("fingerprint") == fp and (Path(source_dir) / cached["glb"]).is_file():
            record["glb"] = cached["glb"]
            by_name = {m.name: m for m in mesh.materials if m is not None}
            ids = [material_id_for(by_name.get(n)) for n in cached.get("gltf_materials", [])]
        else:
            item = ExportItem(mesh, rep, fp)
            item.plans = plans
            exports.append((item, record))
            continue
        if None in ids:
            continue
        record["materials"] = ids
        snap.assets[aid] = record
    exported = 0
    for item, record in exports:
        try:
            rel, gltf_names = export_mesh(context, item, export_dir, source_dir, getattr(item, "plans", None))
        except (RuntimeError, ValueError, OSError) as error:
            problems.append(f"mesh {item.mesh.name}: GLB export failed: {error}")
            continue
        by_name = {m.name: m for m in item.mesh.materials if m is not None}
        ids = [material_id_for(by_name.get(n)) for n in gltf_names]
        if None in ids:
            continue
        state.set_mesh(record["id"], item.fp, rel)
        state.data["meshes"][record["id"]]["gltf_materials"] = gltf_names
        record["glb"], record["materials"] = rel, ids
        snap.assets[record["id"]] = record
        exported += 1
    templates = []
    for obj in scope:
        if obj.bobbin.role == "SPAWN":
            value = spawn_record(obj)
            snap.features["spawns"][value["id"]] = value
        elif obj.bobbin.role == "WATER":
            if obj.type != "MESH":
                problems.append(f"water {obj.name}: a water body must be a mesh sheet")
                continue
            try:
                value = water_feature(obj)
            except ValueError as error:
                problems.append(f"water {obj.name}: {error}")
                continue
            snap.features["water"][value["id"]] = value
        elif obj.type == "CURVE" and obj.get("bobbin_road_params") is not None:
            try:
                value = road_feature(obj)
            except (ValueError, KeyError) as error:
                problems.append(f"road {obj.name}: {error}")
                continue
            snap.features["roads"][value["id"]] = value
        elif obj.bobbin.role == "VEHICLE":
            parts = vehicle_parts(obj)
            if parts["VEHICLE_BODY"] or parts["VEHICLE_WHEEL"]:
                templates.append((obj, parts))  # needs mesh export: handled below
                continue
            try:
                value = vehicle_feature(obj, source_dir, engine_dir)
            except (ValueError, OSError) as error:
                problems.append(f"vehicle {obj.name}: {error}")
                continue
            snap.features["vehicles"][value["id"]] = value
    for root, parts in templates:
        try:
            exported += vehicle_template_feature(context, root, parts, engine_dir, source_dir, state, export_dir,
                                                 material_id_for, snap, problems)
        except (ValueError, OSError, RuntimeError) as error:
            problems.append(f"vehicle {root.name}: {error}")
    ints, doors = interior_features(scene, scope, problems)
    for value in ints:
        snap.features["interiors"][value["id"]] = value
    for value in doors:
        snap.features["doors"][value["id"]] = value
    for stone in scene.bobbin_world.deletions:
        if stone.kind == "placement":
            snap.deletions.append(stone.target)
        elif stone.kind.startswith("feature:"):
            snap.feature_deletions.append((stone.kind[8:], stone.target))
    return snap, problems, {"exported": exported, "notes": notes, "meshes": len(meshes)}


class _NoModifiers:
    modifiers = ()


def vehicle_template_feature(context, root, parts, engine_dir, source_dir, state, export_dir, material_id_for, snap,
                             problems):
    """Publish a vehicle template: bake and export its body/wheel meshes as assets, fit the definition from the
    parts (authoring.fit_vehicle_definition), write it to source/vehicles/<feature id>.json and add the vehicle
    feature. Returns the number of meshes exported."""
    from . import authoring
    definition = root.bobbin.vehicle_definition
    if len(parts["VEHICLE_WHEEL"]) == 2 and definition in ("", "hatchback"):
        definition = "motorbike"  # two wheels with the default car dynamics: use the motorbike's (V1.2)
    _, base = authoring.stage_vehicle_definition(definition, source_dir, engine_dir)
    if len(parts["VEHICLE_BODY"]) != 1:
        raise ValueError(f"a vehicle template needs exactly one body mesh (found {len(parts['VEHICLE_BODY'])})")
    names = set(matlib.library_names(engine_dir))
    exported = 0
    baked = []
    try:
        body_obj = parts["VEHICLE_BODY"][0]
        body = bake_vehicle_mesh(context, root, body_obj, True)
        baked.append(body)
        wheels = []
        for w in parts["VEHICLE_WHEEL"]:
            # Bake with its offset, then recentre on the bounds centre: the wheel centre is measured from the
            # geometry, so an imported wheel does not need its origin set exactly.
            mesh = bake_vehicle_mesh(context, root, w, True)
            baked.append(mesh)
            if not mesh.vertices:
                raise ValueError(f"wheel {w.name}: empty mesh")
            lo = [min(v.co[k] for v in mesh.vertices) for k in range(3)]
            hi = [max(v.co[k] for v in mesh.vertices) for k in range(3)]
            mid = Vector([(lo[k] + hi[k]) / 2 for k in range(3)])
            mesh.transform(Matrix.Translation(-mid))
            if (hi[0] - lo[0]) > min(hi[1] - lo[1], hi[2] - lo[2]):
                raise ValueError(f"wheel {w.name}: the axle must run along the vehicle's X axis (rotate the wheel "
                                 "so it is wider in Y/Z than in X)")
            radius, width = wheel_measure(mesh)
            centre = _runtime(mid)
            # Identical wheels (same source mesh and orientation) share one asset after recentring.
            import uuid
            rot = _vehicle_frame(root, w).to_3x3()
            key = f"{w.data.get(ASSET) or w.data.name}:wheel:{[round(x, 5) for row in rot for x in row]}"
            mesh[ASSET] = str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbin-vehicle-part:" + key))
            mesh["bobbin_derived_id"] = True    # identical wheels share this ID on purpose (auto_identity.DERIVED)
            wheels.append({"centre": centre, "radius": radius, "width": width, "mesh": mesh})
        asset_ids = {}
        for mesh in [body] + [w["mesh"] for w in wheels]:
            if mesh[ASSET] in asset_ids or mesh[ASSET] in snap.assets:
                asset_ids[mesh[ASSET]] = mesh[ASSET]
                continue
            mats = mesh_material_problems(mesh, names)
            if mats:
                raise ValueError("; ".join(mats))
            fp = fingerprint(mesh)
            settings, problem = asset_settings_record(mesh)
            if problem:
                raise ValueError(problem)
            record = {"id": mesh[ASSET], "glb": None, "materials": None, **settings}
            cached = state.mesh(mesh[ASSET])
            if cached and cached.get("fingerprint") == fp and (Path(source_dir) / cached["glb"]).is_file():
                rel, gltf_names = cached["glb"], cached.get("gltf_materials", [])
            else:
                rel, gltf_names = export_mesh(context, ExportItem(mesh, _NoModifiers(), fp), export_dir, source_dir)
                state.set_mesh(mesh[ASSET], fp, rel)
                state.data["meshes"][mesh[ASSET]]["gltf_materials"] = gltf_names
                exported += 1
            by_name = {m.name: m for m in mesh.materials if m is not None}
            ids = [material_id_for(by_name.get(n)) for n in gltf_names]
            if None in ids:
                raise ValueError(f"mesh {mesh.name}: material problem")
            record["glb"], record["materials"] = rel, ids
            snap.assets[record["id"]] = record
            asset_ids[mesh[ASSET]] = mesh[ASSET]
        lo = [min(v.co[k] for v in body.vertices) for k in range(3)]
        hi = [max(v.co[k] for v in body.vertices) for k in range(3)]
        bounds = (_runtime(lo), _runtime(hi))
        bounds = ([min(bounds[0][k], bounds[1][k]) for k in range(3)], [max(bounds[0][k], bounds[1][k]) for k in range(3)])
        point = lambda o: _runtime(_vehicle_frame(root, o).translation)
        doc, fit_problems = authoring.fit_vehicle_definition(
            base, bounds, [{"centre": w["centre"], "radius": w["radius"], "width": w["width"], "asset": w["mesh"][ASSET]}
                           for w in wheels],
            seat=point(parts["VEHICLE_SEAT"][0]) if parts["VEHICLE_SEAT"] else None,
            exits=[point(e) for e in parts["VEHICLE_EXIT"]],
            com=point(parts["VEHICLE_COM"][0]) if parts["VEHICLE_COM"] else None,
            drive=root.bobbin.vehicle_drive, body_asset=body[ASSET], name=base.get("name"))
        if fit_problems:
            raise ValueError("; ".join(fit_problems))
    finally:
        for mesh in baked:
            bpy.data.meshes.remove(mesh)
    fid = _ensure_id(root, FEATURE_ID)
    rel_def = f"{authoring.VEHICLE_DIR}/{fid}.json"
    path = Path(source_dir) / rel_def
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
    loc, _, _ = decompose(root)
    value = authoring.vehicle_record(fid, rel_def, list(loc), heading_yaw_deg(root))
    snap.features["vehicles"][value["id"]] = value
    return exported


def mesh_uv_plans(mesh, names):
    """Per material slot (uv map name or None, transform or None). None everywhere = export the mesh as is."""
    return [uv_plan(m, names) for m in mesh.materials] or [(None, None)]


def uv_signature(mesh, plans):
    """'' when the mesh exports unchanged (one UV map, no transforms) - V1.2 GLBs and caches stay valid -
    otherwise a string describing the UV bake (part of the export fingerprint)."""
    if len(mesh.uv_layers) <= 1 and all(t is None and (u is None or u == (mesh.uv_layers[0].name if mesh.uv_layers else None))
                                        for u, t in plans):
        return ""
    active = next((l.name for l in mesh.uv_layers if l.active_render), mesh.uv_layers[0].name if mesh.uv_layers else "")
    return repr([(u or active, t) for u, t in plans])


def baked_uv_mesh(mesh, plans):
    """A temporary copy of `mesh` whose only UV map holds, for each face, the UV map its material samples, with
    that material's texture transform applied (V1.3 defect A03: GLBs carried every UV map as TEXCOORD_0..3; the
    compiler uses TEXCOORD_0, which is not necessarily the map a material samples). The caller removes it."""
    import numpy as np
    copy = mesh.copy()
    try:
        layers = {l.name: l for l in copy.uv_layers}
        active = next((l.name for l in copy.uv_layers if l.active_render), next(iter(layers), None))
        nloops, npolys = len(copy.loops), len(copy.polygons)
        out = np.zeros(nloops * 2, dtype=np.float32)
        if npolys and layers:
            starts = np.zeros(npolys, dtype=np.int32)
            totals = np.zeros(npolys, dtype=np.int32)
            slots = np.zeros(npolys, dtype=np.int32)
            copy.polygons.foreach_get("loop_start", starts)
            copy.polygons.foreach_get("loop_total", totals)
            copy.polygons.foreach_get("material_index", slots)
            loop_slot = np.repeat(slots, totals)
            loop_order = np.concatenate([np.arange(a, a + t) for a, t in zip(starts, totals)]) if npolys else np.zeros(0, int)
            slot_of_loop = np.zeros(nloops, dtype=np.int32)
            slot_of_loop[loop_order] = loop_slot
            cache = {}
            for k in np.unique(slot_of_loop):
                uv_name, transform = plans[k] if k < len(plans) else (None, None)
                name = uv_name or active
                if name not in layers:
                    raise ValueError(f"material slot {k} samples UV map {name!r}, which the mesh {mesh.name} does not have")
                if name not in cache:
                    data = np.zeros(nloops * 2, dtype=np.float32)
                    layers[name].data.foreach_get("uv", data)
                    cache[name] = data.reshape(-1, 2)
                sel = slot_of_loop == k
                uv = cache[name][sel]
                if transform:
                    uv = np.asarray(mgraph.mapping_apply(uv.tolist(), transform), dtype=np.float32).reshape(-1, 2)
                out.reshape(-1, 2)[sel] = uv
        for name in list(layers):
            copy.uv_layers.remove(copy.uv_layers[name])
        baked = copy.uv_layers.new(name="UVMap")
        if baked is not None and nloops:
            baked.data.foreach_set("uv", out)
        return copy
    except Exception:
        bpy.data.meshes.remove(copy)
        raise


def export_mesh(context, item, export_dir, source_dir, plans=None):
    """Export one mesh at the identity transform (modifiers of its representative applied) to a content-addressed
    GLB under source/worldbuilder/meshes/<asset>/. Returns (path relative to source/, glTF material names)."""
    scene = context.scene
    view_layer = context.view_layer
    aid = item.mesh[ASSET]
    folder = Path(export_dir) / aid
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / ".export.glb"
    selected = [o for o in view_layer.objects if o.select_get()]
    active = view_layer.objects.active
    baked = baked_uv_mesh(item.mesh, plans) if plans and uv_signature(item.mesh, plans) else None
    temp = bpy.data.objects.new("__worldbuilder_export__", baked or item.mesh)
    scene.collection.objects.link(temp)
    try:
        for mod in item.rep.modifiers:
            copy = temp.modifiers.new(mod.name, mod.type)
            for prop in mod.bl_rna.properties:
                if not prop.is_readonly and prop.identifier not in {"name", "type"}:
                    try:
                        setattr(copy, prop.identifier, getattr(mod, prop.identifier))
                    except (AttributeError, TypeError, ValueError):
                        pass
        for o in selected:
            o.select_set(False)
        temp.select_set(True)
        view_layer.objects.active = temp
        result = bpy.ops.export_scene.gltf(filepath=str(tmp), **EXPORT_SETTINGS)
        if result != {"FINISHED"}:
            raise RuntimeError(f"glTF exporter returned {result}")
    finally:
        bpy.data.objects.remove(temp)
        if baked is not None:
            bpy.data.meshes.remove(baked)
        for o in selected:
            try:
                o.select_set(True)
            except ReferenceError:
                pass
        view_layer.objects.active = active
    doc = glb_json(tmp)
    problems = check_exported_glb(doc)
    if problems:
        tmp.unlink()
        raise ValueError("; ".join(problems))
    digest = sha256_file(tmp)
    final = folder / f"{digest[:24]}.glb"
    if final.exists():
        tmp.unlink()
    else:
        tmp.replace(final)
    rel = final.relative_to(Path(source_dir)).as_posix()
    return rel, [m.get("name", "") for m in doc.get("materials", [])]


# ---- chunk loading --------------------------------------------------------------------------------------
def _import_glb(path):
    before = set(bpy.data.objects)
    kwargs = {"filepath": str(path)}
    props = {p.identifier for p in bpy.ops.import_scene.gltf.get_rna_type().properties}
    if "import_scene_as_collection" in props:
        kwargs["import_scene_as_collection"] = False
    if "import_select_created_objects" in props:
        kwargs["import_select_created_objects"] = False
    result = bpy.ops.import_scene.gltf(**kwargs)
    if result != {"FINISHED"}:
        raise RuntimeError(f"glTF import of {path.name} returned {result}")
    created = [o for o in bpy.data.objects if o not in before]
    mesh_objs = [o for o in created if o.type == "MESH"]
    if len(mesh_objs) != 1:
        for o in created:
            bpy.data.objects.remove(o)
        raise RuntimeError(f"{path.name}: expected one mesh, found {len(mesh_objs)}")
    mesh = mesh_objs[0].data
    for o in created:
        bpy.data.objects.remove(o)
    return mesh


def chunk_collection(scene, world_id, i, j):
    cid = chunk_collection_id(world_id, i, j)
    for coll in bpy.data.collections:
        if coll.get(COLLECTION_ID) == cid:
            break
    else:
        coll = bpy.data.collections.new(f"chunk c_{i}_{j}")
        coll[COLLECTION_ID] = cid
        coll["bobbin_chunk"] = [i, j]
    if coll.name not in scene.collection.children and coll not in scene.collection.children_recursive:
        scene.collection.children.link(coll)
    return coll


def load_chunk_steps(task, scene, world_dir, world, i, j, engine_dir, batch=4):
    """Generator for tasks.StepTask: imports a chunk's GLBs (one Blender mesh per asset, shared by all its
    placements), creates placement objects with the manifest transforms in a per-chunk collection, and spawn
    empties. Already-loaded placements and assets are reused, never duplicated."""
    source = Path(world_dir) / "source"
    doc = read_json(source / "chunks" / f"c_{i}_{j}" / "chunk.json")
    if not doc:
        raise RuntimeError(f"chunk c_{i}_{j} has no chunk.json")
    if doc.get("status") != "complete":
        raise RuntimeError(f"chunk c_{i}_{j} is {doc.get('status')!r}, not complete")
    shared = {a["id"]: a for a in (read_json(source / "shared" / "assets.json", {}) or {}).get("assets", [])}
    coll = chunk_collection(scene, world["id"], i, j)
    placed = owners(bpy.data.objects, PLACEMENT)
    meshes = {k: v[0] for k, v in owners(bpy.data.meshes, ASSET).items()}
    records = [r for r in doc.get("records", []) if "placement" in r]
    from . import replacements
    replaced = replacements.load(world_dir)["replaced"]
    by_asset = {}
    for rec in records:
        by_asset.setdefault(rec["asset"]["id"], []).append(rec)
    task.counts = {"assets_imported": 0, "assets_reused": 0, "placements": 0, "skipped": 0, "spawns": 0,
                   "features_not_loaded": 0}
    total = len(by_asset)
    for n, (aid, recs) in enumerate(sorted(by_asset.items())):
        if aid in meshes:
            task.counts["assets_reused"] += 1
        else:
            ref = recs[0]["asset"]
            if "glb" not in ref:
                ref = dict(shared[aid], **{k: v for k, v in ref.items() if k != "shared"})
            mesh = _import_glb(source / ref["glb"])
            mesh.name = f"{recs[0].get('kind', 'asset')}_{aid[:8]}"
            names = ref.get("materials", [])
            for k, lib in enumerate(names[:len(mesh.materials)]):
                old = mesh.materials[k]
                canon = ensure_library_material(lib, engine_dir)
                mesh.materials[k] = canon
                if old is not None and old != canon and old.users == 0:
                    bpy.data.materials.remove(old)
                if canon.name != lib and lib not in bpy.data.materials:
                    canon.name = lib
            mesh[ASSET] = aid
            mesh[SOURCE_GLB] = ref["glb"]
            s = mesh.bobbin
            s.collision = ref.get("collision", "mesh")
            s.cast_shadow = bool(ref.get("cast_shadow", True))
            lod = ref.get("lod")
            s.lod_enabled = lod is not None
            if lod:
                s.lod_ratios = ", ".join(str(r) for r in lod["ratios"])
                s.lod_max_error = lod["max_error"]
            mesh[IMPORT_FP] = fingerprint(mesh, None)
            meshes[aid] = mesh
            task.counts["assets_imported"] += 1
        mesh = meshes[aid]
        for rec in recs:
            p = rec["placement"]
            if p["id"] in placed:
                task.counts["skipped"] += 1
                continue
            obj = bpy.data.objects.new(f"{rec.get('kind', 'placement')} {p['id'][:8]}", mesh)
            x, y, z, w = p["rotation_xyzw"]
            s = float(p["scale"])
            obj.matrix_world = Matrix.LocRotScale(Vector(p["position_m"]), Quaternion((w, x, y, z)), Vector((s, s, s)))
            obj.rotation_mode = "QUATERNION"
            obj[PLACEMENT] = p["id"]
            obj["bobbin_record_id"] = rec["id"]
            obj["bobbin_chunk"] = [i, j]
            if p["id"] in replaced:                 # V1.4: replaced by an authored building - a modelling reference
                obj.bobbin.role = "REFERENCE"
                obj.display_type = "WIRE"
                obj.hide_render = True
                obj["bobbin_replaced_by"] = json.dumps(replaced[p["id"]].get("by", []))
            coll.objects.link(obj)
            placed[p["id"]] = [obj]
            task.counts["placements"] += 1
        if n % batch == batch - 1:
            task.progress = (n + 1) / max(total, 1)
            task.message = f"chunk c_{i}_{j}: {n + 1}/{total} assets"
            yield
    for rec in doc.get("records", []):
        if rec.get("feature_list") == "spawns":
            f = rec["feature"]
            if any(o.get(FEATURE_ID) == f["id"] for o in bpy.data.objects):
                continue
            empty = bpy.data.objects.new(f"spawn {f['id'][:8]}", None)
            empty.empty_display_type = "SINGLE_ARROW"
            empty.location = f["position_m"]
            empty.rotation_euler = (0.0, 0.0, math.radians(f["yaw_deg"]))
            empty.bobbin.role = "SPAWN"
            empty[FEATURE_ID] = f["id"]
            coll.objects.link(empty)
            task.counts["spawns"] += 1
        elif "feature_list" in rec:
            task.counts["features_not_loaded"] += 1
    task.progress = 1.0
    c = task.counts
    task.note(f"chunk c_{i}_{j}: {c['placements']} placements, {c['assets_imported']} assets imported, "
              f"{c['assets_reused']} reused, {c['skipped']} already loaded, {c['spawns']} spawns; "
              f"{c['features_not_loaded']} road/water features stay in the base manifest (not editable in V1)")
