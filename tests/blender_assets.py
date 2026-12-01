"""V1.3 external asset pipeline test (Blender 5.3 / 4.5). Run in a fresh, isolated profile:

    BLENDER_USER_CONFIG=/tmp/wa/config BLENDER_USER_SCRIPTS=/tmp/wa/scripts BLENDER_USER_EXTENSIONS=/tmp/wa/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_assets.py -- \
        --zip dist/WorldBuilder_V1.4.zip

Reproduces, with a synthetic and licence-free GLB written here, the problems the user hit importing a Sketchfab
building (docs/v1.3/DEFECTS.md A01-A06):
  * textures embedded in the GLB (Blender's glTF importer packs them)          -> A01 packed images
  * metallicFactor / roughnessFactor / baseColorFactor with textures            -> A02/A05 importer factor nodes
  * four UV sets, the materials sample TEXCOORD_1                               -> A03 multiple UV maps
  * a triangle whose UVs are degenerate (exporter tangents)                     -> A04 tangents
  * a separate metallicRoughness image without occlusion (R channel undefined) -> A06 channels
  * normalTexture.scale 0.6                                                     -> normal strength
It imports the GLB with Blender's own glTF importer, publishes through WorldBuilder with the real compiler
(build/tools must hold bobbin_texc v2 and bobbin_meshtool) and checks the published source manifest, the
exported GLB and the compiled revision.
"""
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time
import zlib

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
WORLD_ID = "7a2b3c4d-5e6f-4a1b-9c2d-3e4f5a6b7c8d"
T0 = time.time()


def log(message):
    print(f"[{time.time() - T0:7.1f}s] {message}", flush=True)


def ok(message):
    log("PASS " + message)


def op(_op, **kwargs):
    group, fn = _op.split(".")
    result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    assert result == {"FINISHED"}, f"bpy.ops.{_op}({kwargs}) returned {result}"
    return result


# ---- synthetic GLB -------------------------------------------------------------------------------------
def png(width, height, pixel):
    """RGBA8 PNG; pixel(x, y) -> (r, g, b, a) 0..255."""
    raw = b"".join(b"\x00" + bytes(c for x in range(width) for c in pixel(x, y)) for y in range(height))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def grid(nx, ny, size):
    """Wall in the glTF XY plane facing +Z (glTF is Y-up): positions, normals, 4 UV sets, indices."""
    pos, nrm, uvs, idx = [], [], [[], [], [], []], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            u, v = i / nx, j / ny
            pos.append((u * size, v * size, 0.0))
            nrm.append((0.0, 0.0, 1.0))
            uvs[0].append((0.5, 0.5))                    # TEXCOORD_0: a lightmap-like set the material does not use
            uvs[1].append((u * 2.0, 1.0 - v * 2.0))       # TEXCOORD_1: the material's UVs (tiles twice)
            uvs[2].append((v, u))
            uvs[3].append((u * 0.1, v * 0.1))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            idx += [a, a + 1, a + nx + 2, a, a + nx + 2, a + nx + 1]
    # One degenerate UV triangle (all three corners share a UV) - exporters write zero tangents there.
    for k in idx[:3]:
        uvs[1][k] = (0.25, 0.25)
    return pos, nrm, uvs, idx


def write_fixture(path):
    blob = bytearray()
    views, accessors = [], []

    def add_view(data, target=None):
        while len(blob) % 4:
            blob.append(0)
        view = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            view["target"] = target
        blob.extend(data)
        views.append(view)
        return len(views) - 1

    def add_accessor(values, kind, comp=5126, target=34962):
        flat = [c for v in values for c in (v if isinstance(v, tuple) else (v,))]
        fmt = "<%d%s" % (len(flat), "f" if comp == 5126 else "I")
        view = add_view(struct.pack(fmt, *flat), target)
        acc = {"bufferView": view, "componentType": comp, "count": len(values), "type": kind}
        if kind == "VEC3" and comp == 5126:
            acc["min"] = [min(v[k] for v in values) for k in range(3)]
            acc["max"] = [max(v[k] for v in values) for k in range(3)]
        accessors.append(acc)
        return len(accessors) - 1

    pos, nrm, uvs, idx = grid(4, 4, 3.0)
    attributes = {"POSITION": add_accessor(pos, "VEC3"), "NORMAL": add_accessor(nrm, "VEC3")}
    for k in range(4):
        attributes[f"TEXCOORD_{k}"] = add_accessor(uvs[k], "VEC2")
    indices = add_accessor(idx, "SCALAR", 5125, 34963)
    images = []
    brick = png(32, 32, lambda x, y: (150 + (x * 3) % 60, 70, 50, 255) if (y // 8 + (x // 16) * (y // 8 % 2)) % 4 else (200, 200, 190, 255))
    mr = png(16, 16, lambda x, y: (0, 204, 0, 255))   # R undefined (0), G roughness 0.8, B metallic 0
    normal = png(16, 16, lambda x, y: (128 + (20 if x % 4 == 0 else 0), 128, 255, 255))
    for name, data in (("brick_base", brick), ("brick_mr", mr), ("brick_normal", normal)):
        images.append({"name": name, "mimeType": "image/png", "bufferView": add_view(data)})
    doc = {
        "asset": {"version": "2.0", "generator": "bobbin-mill tests/blender_assets.py"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "Building", "children": [1]}, {"name": "Brickwall_mesh", "mesh": 0}],
        "meshes": [{"name": "Brickwall", "primitives": [{"attributes": attributes, "indices": indices, "material": 0}]}],
        "materials": [{"name": "Brickwall", "pbrMetallicRoughness": {
            "baseColorFactor": [0.9, 0.8, 0.7, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.8,
            "baseColorTexture": {"index": 0, "texCoord": 1},
            "metallicRoughnessTexture": {"index": 1, "texCoord": 1}},
            "normalTexture": {"index": 2, "texCoord": 1, "scale": 0.6}}],
        "textures": [{"source": 0, "sampler": 0}, {"source": 1, "sampler": 0}, {"source": 2, "sampler": 0}],
        "samplers": [{"wrapS": 10497, "wrapT": 10497}],
        "images": images, "accessors": accessors, "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    blob += b"\x00" * (-len(blob) % 4)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob)) +
                     struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))
    return uvs[1]


def write_hierarchy_fixture(path):
    """Sketchfab-style hierarchy: root node scaled 0.01 and rotated (geometry in centimetres), a wall mesh used by
    a mirrored node (scale -1, 1, 1) and an unmirrored one, and a 10 cm leaf. Single material, no textures."""
    blob = bytearray()
    views, accessors = [], []

    def acc(values, kind, comp=5126, target=34962):
        while len(blob) % 4:
            blob.append(0)
        flat = [c for v in values for c in (v if isinstance(v, tuple) else (v,))]
        data = struct.pack("<%d%s" % (len(flat), "f" if comp == 5126 else "I"), *flat)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob.extend(data)
        a = {"bufferView": len(views) - 1, "componentType": comp, "count": len(values), "type": kind}
        if kind == "VEC3" and comp == 5126:
            a["min"] = [min(v[k] for v in values) for k in range(3)]
            a["max"] = [max(v[k] for v in values) for k in range(3)]
        accessors.append(a)
        return len(accessors) - 1

    meshes = []
    for name, size in (("Wall", 300.0), ("plant_leaf", 10.0)):
        pos, nrm, uvs, idx = grid(2, 2, size)
        # A slanted wall (x grows with depth) so mirroring in X is visible in the face normal.
        pos = [(x, y, x * 0.5) for x, y, _ in pos]
        n = (-0.4472136, 0.0, 0.8944272)
        meshes.append({"name": name, "primitives": [{"attributes": {
            "POSITION": acc(pos, "VEC3"), "NORMAL": acc([n] * len(pos), "VEC3"), "TEXCOORD_0": acc(uvs[1], "VEC2")},
            "indices": acc(idx, "SCALAR", 5125, 34963), "material": 0}]})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"name": "Sketchfab_model", "children": [1], "rotation": [-0.7071068, 0, 0, 0.7071068]},
                     {"name": "root_cm", "scale": [0.01, 0.01, 0.01], "children": [2, 3, 4]},
                     {"name": "Wall_left", "mesh": 0, "scale": [-1, 1, 1], "translation": [-400, 0, 0]},
                     {"name": "Wall_right", "mesh": 0, "translation": [400, 0, 0]},
                     {"name": "plant_leaf", "mesh": 1, "translation": [0, 0, 100]}],
           "meshes": meshes, "materials": [{"name": "Plaster", "pbrMetallicRoughness": {
               "baseColorFactor": [0.8, 0.78, 0.7, 1], "metallicFactor": 0, "roughnessFactor": 0.9}}],
           "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    blob += b"\x00" * (-len(blob) % 4)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob)) +
                     struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))


def visual_normals(obj):
    """World-space front-face normals as glTF and Blender render them: a node with a negative determinant has
    clockwise front faces, so the visible normal is the inverse-transpose of the local winding normal with no
    sign change. After baking the mirror into the mesh (and reversing the winding) the plain winding normal under
    the now rigid transform must equal it."""
    n3 = obj.matrix_world.to_3x3().inverted().transposed()
    return [(n3 @ p.normal).normalized() for p in obj.data.polygons]


def prepare_hierarchy(addon, tmp):
    """§12.6/§13: prepare a whole imported hierarchy from its root."""
    glb = tmp / "hierarchy.glb"
    write_hierarchy_fixture(glb)
    before_objs = set(bpy.data.objects)
    op("import_scene.gltf", filepath=str(glb))
    created = [o for o in bpy.data.objects if o not in before_objs]
    root = next(o for o in created if o.parent is None)
    walls = sorted((o for o in created if o.type == "MESH" and o.name.startswith("Wall")), key=lambda o: o.name)
    leaf = next(o for o in created if o.type == "MESH" and o.name.startswith("plant_leaf"))
    assert len(walls) == 2 and walls[0].data == walls[1].data, [(o.name, o.data.name) for o in walls]
    expected = {o.name: visual_normals(o) for o in walls}
    world_pos = {o.name: o.matrix_world.translation.copy() for o in created}
    names = set(addon.services.materials.library_names(str(ROOT)))
    problems = [addon.services.scene.scale_problem(o) for o in walls]
    assert any(problems), "the mirrored wall must be refused as a placement before preparation"
    for o in bpy.context.view_layer.objects:
        o.select_set(o == root)
    bpy.context.view_layer.objects.active = root
    op("bobbin.prepare_imported", inspect_only=True)
    inspect_report = sys.modules[MODULE].operators.prepare.BOBBIN_OT_prepare_imported.last
    assert any("mirrored" in c for c in inspect_report.changes), inspect_report.text()
    assert walls[0].data.users == 2, "inspect must not change anything"
    op("bobbin.prepare_imported")
    report = sys.modules[MODULE].operators.prepare.BOBBIN_OT_prepare_imported.last
    for o in walls + [leaf]:
        assert addon.services.scene.scale_problem(o) is None, addon.services.scene.scale_problem(o)
        assert (o.matrix_world.translation - world_pos[o.name]).length < 1e-4, o.name
        assert "bobbin_placement_id" in o and "bobbin_asset_id" in o.data
    for o in walls:
        for a, b in zip(expected[o.name], visual_normals(o)):
            assert a.dot(b) > 0.999, (o.name, tuple(a), tuple(b))
    assert walls[0].data != walls[1].data, "the mirrored copy needs its own mesh"
    assert leaf.data.bobbin.collision == "none" and walls[0].data.bobbin.collision == "mesh"
    dims = [round(v, 2) for v in walls[1].dimensions]
    assert max(dims) > 2.5, dims   # 300 cm wall -> 3 m
    ok(f"prepare hierarchy: mirrored + non-uniform scale baked with outward normals, shared mesh split, IDs, "
       f"collision mesh/none (leaf), wall {dims} m; {len(report.changes)} change(s)")
    return walls + [leaf]


def glb_doc(path):
    data = Path(path).read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + n])
    blob_at = 20 + n + 8
    return doc, data[blob_at:]


def accessor_values(doc, blob, index):
    a = doc["accessors"][index]
    v = doc["bufferViews"][a["bufferView"]]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride", 4 * width)
    return [struct.unpack_from("<%df" % width, blob, start + k * stride) for k in range(a["count"])]


# ---- WorldBuilder ------------------------------------------------------------------------------------
def install():
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), repo.directory
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    return sys.modules[MODULE]


def diagnostics(addon, world, tmp):
    """§14: a compile failure names the material, maps it to the Blender object, keeps the previous revision and
    is written to the persistent publish log with the full compiler output."""
    before = (world / "store" / "active").read_text(encoding="utf-8").strip()
    bpy.ops.mesh.primitive_plane_add(size=2, location=(5, 5, 0))
    plane = bpy.context.active_object
    plane.name = "broken texture plane"
    bad = tmp / "broken.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)   # PNG magic, unreadable content
    img = bpy.data.images.load(str(bad))
    mat = bpy.data.materials.new("BrokenMat")
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    plane.data.materials.append(mat)
    for o in bpy.context.view_layer.objects:
        o.select_set(o == plane)
    op("bobbin.identify")
    tasks = addon.services.tasks
    op("bobbin.publish", scope="ALL", mode="DELTA")
    task = tasks.current()
    tasks.run_until_idle(900)
    last = addon.services.publish.last
    assert last["status"] == "failed", last
    assert (world / "store" / "active").read_text(encoding="utf-8").strip() == before, "the previous revision must stay active"
    assert "BrokenMat" in last["message"] and "material" in last["message"], last["message"]
    assert last["objects"] == [plane.name] and last["materials"] == ["BrokenMat"], (last["objects"], last["materials"])
    entry = last["entry"]
    assert entry["subject"]["kind"] == "material" and entry["status"] == "failed" and entry["exit"] == 6, entry
    assert Path(entry["output_file"]).is_file()
    logged = addon.services.publish_log.read(world)
    assert logged[-1]["status"] == "failed" and logged[-1]["objects"] == [plane.name], logged[-1]
    assert logged[-2]["status"] == "published", [e["status"] for e in logged]
    op("bobbin.select_affected")
    assert [o.name for o in bpy.context.selected_objects] == [plane.name]
    op("bobbin.copy_publish_report")
    report = bpy.context.window_manager.clipboard or addon.services.publish_log.report_text(entry)  # no clipboard headless
    assert "BrokenMat" in report and plane.name in report and "stages" in report, report
    ok(f"diagnostics: failure names the material and selects '{plane.name}'; previous revision kept; log has "
       f"{len(logged)} entries; report copied ({len(report.splitlines())} lines)")
    bpy.data.objects.remove(plane)


def real_world_uvs(addon):
    """§10.3: a brick wall 1.5 m x 1 m gets half a 3 m texture repeat across, courses upright; the old UVs are
    kept as a backup map and the fitted one stays the active render map."""
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, -20, 0.5), rotation=(1.5707963, 0, 0))
    wall = bpy.context.active_object
    wall.scale = (1.5, 1.0, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    wall.data.materials.append(addon.services.scene.ensure_library_material("brick", str(ROOT)))
    for o in bpy.context.view_layer.objects:
        o.select_set(o == wall)
    bpy.context.view_layer.objects.active = wall
    before = [tuple(d.uv) for d in wall.data.uv_layers[0].data]
    op("bobbin.fit_uvs", mode="BOX")
    layer = next(l for l in wall.data.uv_layers if l.active_render)
    us = [d.uv[0] for d in layer.data]
    vs = [d.uv[1] for d in layer.data]
    assert abs((max(us) - min(us)) - 0.5) < 1e-4 and abs((max(vs) - min(vs)) - 1 / 3) < 1e-4, (us, vs)
    poly = wall.data.polygons[0]
    top = max(poly.loop_indices, key=lambda li: wall.data.vertices[wall.data.loops[li].vertex_index].co.z)
    bottom = min(poly.loop_indices, key=lambda li: wall.data.vertices[wall.data.loops[li].vertex_index].co.z)
    assert layer.data[top].uv[1] > layer.data[bottom].uv[1], "v must grow upwards"
    backup = wall.data.uv_layers.get("UVMap (before WorldBuilder fit)")
    assert backup is not None and [tuple(d.uv) for d in backup.data] == before
    op("bobbin.fit_uvs", mode="BOX", rotation=90.0)
    assert len(wall.data.uv_layers) == 2   # one backup only
    ok("real-world UVs: brick (3 m) on a 1.5 x 1 m wall = 0.5 x 0.33 repeats, upright; backup kept once")
    bpy.data.objects.remove(wall)


def library_previews(addon):
    """§10.1: library materials show their real textures; V1.2 flat-colour materials upgrade in place."""
    scenesvc = addon.services.scene
    mat = scenesvc.ensure_library_material("brick", str(ROOT))
    images = sorted(Path(n.image.filepath).name for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
    assert images == ["brick_wall_001_arm_2k.jpg", "brick_wall_001_diffuse_2k.jpg", "brick_wall_001_nor_gl_2k.png"], images
    spaces = {Path(n.image.filepath).name: n.image.colorspace_settings.name for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"}
    assert spaces["brick_wall_001_diffuse_2k.jpg"] == "sRGB" and spaces["brick_wall_001_nor_gl_2k.png"] == "Non-Color", spaces
    assert scenesvc.validate_material(mat, set(addon.services.materials.library_names(str(ROOT)))) == []
    old = bpy.data.materials.new("concrete")      # a V1.2 library material: flat colour, no nodes
    old.bobbin.library = "concrete"
    if hasattr(old, "use_nodes"):
        old.use_nodes = False
    op("bobbin.refresh_library_previews")
    assert old.name == "concrete" and old.bobbin.library == "concrete"
    assert any(n.type == "TEX_IMAGE" for n in old.node_tree.nodes), [n.type for n in old.node_tree.nodes]
    edited = scenesvc.ensure_library_material("slate", str(ROOT))
    extra = edited.node_tree.nodes.new("ShaderNodeValue")    # hand-edited preview: kept by the refresh
    op("bobbin.refresh_library_previews")
    assert extra.name in edited.node_tree.nodes
    ok("library materials: brick shows base (sRGB) / normal + ARM (Non-Color); a V1.2 flat-colour material "
       "upgraded in place; a hand-edited one kept")


def main():
    assert ZIP.is_file(), f"build the extension first ({ZIP} missing)"
    addon = install()
    tmp = Path(tempfile.mkdtemp(prefix="wb-assets-"))
    try:
        world = tmp / "asset world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
            "chunk_m": 250, "cell_m": 125, "buffer_m": 25}, indent=1), encoding="utf-8", newline="\n")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir = str(ROOT)
        prefs.gis_python = shutil.which("python3") or sys.executable
        prefs.ack_timeout = 1.0
        bpy.context.scene.bobbin_world.world_dir = str(world)
        addon.services.world.clear_cache()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)

        glb = tmp / "sketchfab_like.glb"
        material_uvs = write_fixture(glb)
        op("import_scene.gltf", filepath=str(glb))
        mesh_obj = next(o for o in bpy.data.objects if o.type == "MESH")
        mat = mesh_obj.data.materials[0]
        packed = [i for i in bpy.data.images if i.packed_file is not None]
        assert len(packed) == 3, [(i.name, i.packed_file) for i in bpy.data.images]
        assert len(mesh_obj.data.uv_layers) == 4, [l.name for l in mesh_obj.data.uv_layers]
        node_types = sorted({n.type for n in mat.node_tree.nodes})
        ok(f"Blender glTF importer: {len(packed)} packed images, 4 UV maps, material nodes {node_types}")

        scenesvc = addon.services.scene
        analysis, plan, problems = scenesvc.custom_material_plan(mat)
        assert problems == [], problems
        assert abs(analysis.metallic - 0.0) < 1e-6 and abs(analysis.roughness - 0.8) < 1e-6, (analysis.metallic, analysis.roughness)
        assert all(abs(a - b) < 1e-6 for a, b in zip(analysis.base_color, (0.9, 0.8, 0.7, 1.0))), analysis.base_color
        assert abs(analysis.normal_strength - 0.6) < 1e-6, analysis.normal_strength
        uv_name = plan["uv_map"]
        assert uv_name == mesh_obj.data.uv_layers[1].name, (uv_name, [l.name for l in mesh_obj.data.uv_layers])
        assert plan["orm"] is None and plan["channels"]["roughness"].channel == "G" and plan["channels"]["metallic"].channel == "B"
        assert plan["channels"]["ao"] is None
        ok(f"material analysis: factors metallic 0 / roughness 0.8 / base (0.9,0.8,0.7), normal strength 0.6, "
           f"UV map {uv_name!r}, roughness G + metallic B (no AO from the undefined R channel)")

        # Hierarchy: the importer parents the mesh to an Empty; publishing works on the mesh objects.
        for o in bpy.context.view_layer.objects:
            o.select_set(o == mesh_obj)
        bpy.context.view_layer.objects.active = mesh_obj
        op("bobbin.identify")
        op("bobbin.validate_materials")
        ok("validate materials passes on the imported GLB (V1.2: packed images + factor nodes rejected)")

        tasks = addon.services.tasks
        op("bobbin.publish", scope="ALL", mode="FULL")
        task = tasks.current()
        tasks.run_until_idle(900)
        last = addon.services.publish.last
        code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
        assert code == 0, f"publish failed: {last['message']} | {list(task.log)[-6:]}"
        active = (world / "store" / "active").read_text(encoding="utf-8").strip()
        ok(f"publish -> revision {active[:12]}")

        manifest = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        record = next(m for m in manifest["materials"] if m["name"] == "Brickwall")
        assert record["metallic"] == 0.0 and abs(record["roughness"] - 0.8) < 1e-6, record
        assert record["channels"] == {"roughness": 1, "metallic": 2}, record
        assert abs(record["normal_strength"] - 0.6) < 1e-6, record
        tex = record["textures"]
        assert tex["base"] and tex["normal"] and tex["roughness"] and tex["metallic"] and not tex["orm"], tex
        for role in ("base", "normal", "roughness"):
            assert (world / "source" / tex[role]).is_file(), tex[role]
        ok(f"source material record: channels {record['channels']}, normal_strength {record['normal_strength']}, "
           "packed textures extracted into the world")

        asset = next(a for a in manifest["assets"] if a["id"] == mesh_obj.data["bobbin_asset_id"])
        doc, blob = glb_doc(world / "source" / asset["glb"])
        attrs = doc["meshes"][0]["primitives"][0]["attributes"]
        assert sorted(attrs) == ["NORMAL", "POSITION", "TANGENT", "TEXCOORD_0"], sorted(attrs)
        exported = accessor_values(doc, blob, attrs["TEXCOORD_0"])
        want = {(round(u, 4), round(v, 4)) for u, v in material_uvs}
        got = {(round(u, 4), round(v, 4)) for u, v in exported}
        assert got <= want and len(got) == len(want), (sorted(got)[:5], sorted(want)[:5])
        ok(f"exported GLB: {sorted(attrs)}; TEXCOORD_0 holds the material's UV map (glTF TEXCOORD_1 of the source)")
        tangents = accessor_values(doc, blob, attrs["TANGENT"])
        zero = sum(1 for t in tangents if math.sqrt(t[0] ** 2 + t[1] ** 2 + t[2] ** 2) < 1e-6)
        log(f"exporter tangents: {zero} zero-length of {len(tangents)} (the compiler regenerates those)")

        rev = json.loads((world / "store" / "revisions" / active).read_bytes())
        mats = rev["materials"]
        mats = list(mats.values()) if isinstance(mats, dict) else mats
        compiled = next(m for m in mats if m["name"] == "Brickwall")
        assert compiled["metallic"] == 0.0 and abs(compiled["roughness"] - 0.8) < 1e-6, compiled
        assert compiled["textures"]["base"] and compiled["textures"]["normal"] and compiled["textures"]["orm"], compiled
        ok(f"compiled revision: Brickwall metallic {compiled['metallic']}, roughness {compiled['roughness']}, "
           "base/normal/orm textures")
        diagnostics(addon, world, tmp)
        prepared = prepare_hierarchy(addon, tmp)
        op("bobbin.publish", scope="ALL", mode="DELTA")
        task = addon.services.tasks.current()
        addon.services.tasks.run_until_idle(900)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last
        rev = json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text(encoding="utf-8").strip()).read_bytes())
        ids = {o["bobbin_placement_id"] for o in prepared}
        assert ids <= {p["id"] for p in rev["placements"]}, "prepared parts must be published"
        ok("prepared hierarchy published (3 placements)")
        library_previews(addon)
        real_world_uvs(addon)
        ok(f"V1.3 asset pipeline test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
