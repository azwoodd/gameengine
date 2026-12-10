# SPDX-License-Identifier: GPL-3.0-or-later
"""Material browser (V1.3, brief §10.2): thumbnails, search and categories over the starter library, the
project's materials and the user's own texture libraries; assignment to slots or selected faces; PBR folder
import; variations; replacement; merging duplicates; texture diagnostics (services/material_browser.py)."""
from pathlib import Path

import os

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Matrix

from .. import properties
from ..services import material_browser as MB
from ..services import materials as matlib
from ..services import scene as scenesvc
from ..services import window_fit

PBR_SOURCE = "bobbin_pbr_source"     # on a material imported from a texture library: "<folder>|<set name>"
REPORT_TEXT = "WorldBuilder Texture Report"
_previews = None
_user_sets = {"dirs": None, "sets": []}
_items_cache = []


def _preview_icon(key, path):
    global _previews
    if _previews is None:
        from bpy.utils import previews
        _previews = previews.new()
    if not path or not Path(path).is_file():
        return 0
    if key not in _previews:
        try:
            _previews.load(key, str(path), "IMAGE")
        except (KeyError, RuntimeError):
            return 0
    return _previews[key].icon_id


def library_dirs():
    raw = getattr(properties.prefs(), "texture_libraries", "") or ""
    return [d for d in (properties._abs(p) for p in raw.split(";")) if d]


def user_sets(rescan=False):
    dirs = library_dirs()
    if rescan or _user_sets["dirs"] != dirs:
        sets = []
        for d in dirs:
            sets += MB.scan_folder(d)
        _user_sets.update(dirs=dirs, sets=sets)
    return _user_sets["sets"]


def _project_materials():
    return [m for m in bpy.data.materials if m.library is None and not m.is_grease_pencil
            and not m.name.startswith("Dots Stroke")]


def browser_entries(context):
    """[(id, label, description, thumbnail path or material)] for the browser's current source/filter."""
    b = context.window_manager.bobbin_browser
    engine = properties.engine_dir()
    if b.source == "LIBRARY":
        library = matlib.library(engine)
        items = MB.library_items(library)
        for i in items:
            i["id"] = "lib:" + i["name"]
            i["thumb"] = str(Path(engine) / i["thumbnail"]) if i.get("thumbnail") else None
    elif b.source == "PROJECT":
        names = set(matlib.library_names(engine))
        items = []
        for m in _project_materials():
            lib = scenesvc.library_name_of(m, names)
            items.append({"id": "mat:" + m.name, "name": m.name, "source": "project",
                          "category": MB.category_of(lib) if lib else "CUSTOM",
                          "provider": "library " + lib if lib else ("terrain" if m.get(scenesvc.TERRAIN) else "custom"),
                          "use": f"{m.users} user(s)", "mat": m})
    else:
        items = [{"id": f"usr:{k}", "name": s["name"], "source": "texture library", "category": "CUSTOM",
                  "provider": Path(s["folder"]).name, "use": s["folder"], "thumb": s["files"].get("base")}
                 for k, s in enumerate(user_sets())]
    return MB.filter_items(items, b.search, b.category)


def _choice_items(self, context):
    global _items_cache
    out = []
    for k, i in enumerate(browser_entries(context)):
        icon = 0
        if i.get("mat") is not None:
            try:
                i["mat"].preview_ensure()
                icon = i["mat"].preview.icon_id
            except (AttributeError, RuntimeError):
                icon = 0
        else:
            icon = _preview_icon(i["id"], i.get("thumb"))
        desc = f"{i['name']} - {i.get('provider', '')}. {i.get('use', '')}"[:200]
        out.append((i["id"], i["name"], desc, icon, k))
    _items_cache = out or [("NONE", "(nothing matches)", "", 0, 0)]
    return _items_cache


class BobbinBrowser(bpy.types.PropertyGroup):
    source: EnumProperty(name="Source", default="LIBRARY", items=[
        ("LIBRARY", "Starter library", "Bobbin Mill's measured CC0 materials"),
        ("PROJECT", "This project", "Materials in this .blend (shared between objects)"),
        ("USER", "My textures", "PBR sets found in the texture library folders set in the add-on preferences")])
    category: EnumProperty(name="Category", items=list(MB.CATEGORIES), default="ALL")
    search: StringProperty(name="Search", default="", options={"TEXTEDIT_UPDATE"},
                           description="Words that must all appear in the name, provider or description")
    choice: EnumProperty(name="Material", items=_choice_items)


def resolve_choice(context, choice=None):
    """The Blender material for the browser's choice (library and texture-library sets are created once and
    reused: one shared definition per material)."""
    choice = choice or context.window_manager.bobbin_browser.choice
    engine = properties.engine_dir()
    if choice.startswith("lib:"):
        return scenesvc.ensure_library_material(choice[4:], engine)
    if choice.startswith("mat:"):
        return bpy.data.materials.get(choice[4:])
    if choice.startswith("usr:"):
        sets = user_sets()
        k = int(choice[4:])
        return import_pbr_set(sets[k]) if 0 <= k < len(sets) else None
    return None


# ---- PBR import ----------------------------------------------------------------------------------------------
def _gltf_output_group():
    """The node group Blender's glTF importer/exporter uses for occlusion ('glTF Material Output', input
    'Occlusion'); material_graph reads AO from it."""
    group = bpy.data.node_groups.get("glTF Material Output")
    if group is None:
        group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        if hasattr(group, "interface"):
            group.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        else:
            group.inputs.new("NodeSocketFloat", "Occlusion")
    return group


CHANNEL_OUTPUT = {"R": "Red", "G": "Green", "B": "Blue"}


def _spec(value):
    """A map spec: a path, or {"path", "channel" (L/R/G/B/A), "invert", "scale"} from the import dialog."""
    if value is None or isinstance(value, (str, os.PathLike)):
        return {"path": value, "channel": "L", "invert": False, "scale": 1.0}
    return {"path": value.get("path"), "channel": value.get("channel", "L"), "invert": bool(value.get("invert")),
            "scale": float(value.get("scale", 1.0))}


TWO_CHANNEL_GROUP = "Bobbin Two-Channel Normal"


def two_channel_normal_group(layout, flip_green):
    """Node group rebuilding a full normal from a two-channel map (V1.4): X from Red (layout "rg", BC5) or Alpha
    (layout "ag", DXT5nm), Y from Green (inverted for DirectX), Z = sqrt(1 - x^2 - y^2). Inputs: the image's Color
    and Alpha; output: an OpenGL normal colour for a Normal Map node. The group records its layout so the
    material analyser publishes the same reconstruction (normal_options.layout)."""
    name = f"{TWO_CHANNEL_GROUP} ({layout.upper()}{', DirectX' if flip_green else ''})"
    tree = bpy.data.node_groups.get(name)
    if tree is not None:
        return tree
    tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
    tree["bobbin_normal_layout"] = layout
    tree["bobbin_flip_green"] = bool(flip_green)
    tree.interface.new_socket("Color", in_out="INPUT", socket_type="NodeSocketColor")
    tree.interface.new_socket("Alpha", in_out="INPUT", socket_type="NodeSocketFloat")
    tree.interface.new_socket("Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    n, l = tree.nodes, tree.links
    gi, go = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    sep = n.new("ShaderNodeSeparateColor")
    l.new(gi.outputs["Color"], sep.inputs["Color"])
    x01 = gi.outputs["Alpha"] if layout == "ag" else sep.outputs["Red"]
    y01 = sep.outputs["Green"]
    if flip_green:
        inv = n.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        l.new(y01, inv.inputs[1])
        y01 = inv.outputs[0]

    def math(op, a, b=None, c=None):
        m = n.new("ShaderNodeMath")
        m.operation = op
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = float(v)
            else:
                l.new(v, m.inputs[i])
        return m.outputs[0]
    x = math("MULTIPLY_ADD", x01, 2.0, -1.0)
    y = math("MULTIPLY_ADD", y01, 2.0, -1.0)
    q = math("SUBTRACT", math("SUBTRACT", 1.0, math("MULTIPLY", x, x)), math("MULTIPLY", y, y))
    z = math("SQRT", math("MAXIMUM", q, 0.0))
    z01 = math("MULTIPLY_ADD", z, 0.5, 0.5)
    comb = n.new("ShaderNodeCombineColor")
    l.new(x01, comb.inputs[0])
    l.new(y01, comb.inputs[1])
    l.new(z01, comb.inputs[2])
    l.new(comb.outputs["Color"], go.inputs["Color"])
    return tree


def build_pbr_nodes(mat, files, flip_green=False, alpha_from_base=False, normal_layout="rgb"):
    """Principled BSDF graph for a texture set {role: path or map spec} that the material analyser reads back
    exactly (and that the engine compiles to the same values): base (sRGB, its Alpha output to the BSDF Alpha when
    `alpha_from_base`), normal (Non-Color) through a Normal Map node - DirectX maps (`flip_green`) through
    Separate Color -> 1 - G -> Combine Color, ARM/ORM split R -> occlusion, G -> roughness, B -> metallic, or
    separate AO/roughness/metallic maps, each from a chosen channel, optionally inverted (1 - x) and scaled; a gloss
    map is roughness = 1 - gloss. Factors 1 (glTF). Source files are referenced in place, never converted."""
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    nodes, links = tree.nodes, tree.links
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (200, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    files = dict(files)
    if files.get("gloss") and not files.get("roughness"):
        g = _spec(files.pop("gloss"))
        g["invert"] = not g["invert"]
        files["roughness"] = g
    files.pop("gloss", None)

    def image(role, colorspace, y):
        path = _spec(files.get(role))["path"]
        if not path:
            return None
        node = nodes.new("ShaderNodeTexImage")
        node.location = (-900, y)
        node.image = bpy.data.images.load(str(path), check_existing=True)
        try:
            node.image.colorspace_settings.name = colorspace
        except TypeError:
            pass
        node.label = role
        return node

    def scalar(role, y):
        """Output socket for a scalar map: image -> channel -> (1 - x) -> (x * scale)."""
        node = image(role, "Non-Color", y)
        if node is None:
            return None
        spec = _spec(files.get(role))
        ch = spec["channel"]
        if ch == "A":
            sock = node.outputs["Alpha"]
        elif ch in CHANNEL_OUTPUT:
            sep = nodes.new("ShaderNodeSeparateColor")
            sep.location = (-650, y)
            links.new(node.outputs["Color"], sep.inputs["Color"])
            sock = sep.outputs[CHANNEL_OUTPUT[ch]]
        else:
            sock = node.outputs["Color"]
        if spec["invert"]:
            inv = nodes.new("ShaderNodeMath")
            inv.operation = "SUBTRACT"
            inv.label = f"invert {role}"
            inv.location = (-450, y)
            inv.inputs[0].default_value = 1.0
            links.new(sock, inv.inputs[1])
            sock = inv.outputs[0]
        if abs(spec["scale"] - 1.0) > 1e-6 and role != "ao":
            mul = nodes.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            mul.label = f"{role} multiplier"
            mul.location = (-250, y)
            links.new(sock, mul.inputs[0])
            mul.inputs[1].default_value = spec["scale"]
            sock = mul.outputs[0]
        return sock

    occlusion = None
    base = image("base", "sRGB", 300)
    if base is not None:
        links.new(base.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha_from_base:
            links.new(base.outputs["Alpha"], bsdf.inputs["Alpha"])
    orm = image("orm", "Non-Color", 0)
    if orm is not None:
        sep = nodes.new("ShaderNodeSeparateColor")
        sep.location = (-650, 0)
        links.new(orm.outputs["Color"], sep.inputs["Color"])
        links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        occlusion = sep.outputs["Red"]
    else:
        bsdf.inputs["Metallic"].default_value = 0.0 if not files.get("metallic") else 1.0
        bsdf.inputs["Roughness"].default_value = 0.8
        for role, socket, y in (("roughness", "Roughness", -100), ("metallic", "Metallic", -250)):
            sock = scalar(role, y)
            if sock is not None:
                links.new(sock, bsdf.inputs[socket])
        occlusion = scalar("ao", -400)
    if occlusion is not None:
        group = nodes.new("ShaderNodeGroup")
        group.node_tree = _gltf_output_group()
        group.location = (200, -450)
        links.new(occlusion, group.inputs["Occlusion"])
    normal = image("normal", "Non-Color", -600)
    if normal is not None:
        nm = nodes.new("ShaderNodeNormalMap")
        nm.location = (-200, -600)
        colour = normal.outputs["Color"]
        if normal_layout in ("rg", "ag"):  # two-channel normal (BC5 / DXT5nm): Z rebuilt in a recognised group
            grp = nodes.new("ShaderNodeGroup")
            grp.node_tree = two_channel_normal_group(normal_layout, flip_green)
            grp.location = (-450, -600)
            links.new(normal.outputs["Color"], grp.inputs["Color"])
            links.new(normal.outputs["Alpha"], grp.inputs["Alpha"])
            colour = grp.outputs["Color"]
        elif flip_green:                   # DirectX (green down) -> OpenGL: R, 1 - G, B
            sep = nodes.new("ShaderNodeSeparateColor")
            sep.location = (-650, -600)
            links.new(colour, sep.inputs["Color"])
            inv = nodes.new("ShaderNodeMath")
            inv.operation = "SUBTRACT"
            inv.label = "DirectX green flip"
            inv.location = (-450, -650)
            inv.inputs[0].default_value = 1.0
            links.new(sep.outputs["Green"], inv.inputs[1])
            comb = nodes.new("ShaderNodeCombineColor")
            comb.location = (-350, -600)
            links.new(sep.outputs["Red"], comb.inputs[0])
            links.new(inv.outputs[0], comb.inputs[1])
            links.new(sep.outputs["Blue"], comb.inputs[2])
            colour = comb.outputs["Color"]
        links.new(colour, nm.inputs["Color"])
        links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])


def import_pbr_set(s):
    """One material per texture-library set, reused on later imports (shared definition)."""
    key = f"{s['folder']}|{s['name']}"
    for m in bpy.data.materials:
        if m.get(PBR_SOURCE) == key and m.library is None:
            return m
    if s["problems"]:
        raise ValueError(f"{s['name']}: " + "; ".join(s["problems"]))
    mat = bpy.data.materials.new(s["name"])
    mat[PBR_SOURCE] = key
    mat.bobbin.library = ""
    build_pbr_nodes(mat, s["files"], flip_green=s.get("flip_green", False))
    return mat


class BOBBIN_OT_browser_rescan(bpy.types.Operator):
    """Scan the texture library folders again (add-on preferences: Texture libraries)"""
    bl_idname = "bobbin.browser_rescan"
    bl_label = "Rescan Texture Libraries"

    def execute(self, context):
        sets = user_sets(rescan=True)
        bad = sum(1 for s in sets if s["problems"])
        self.report({"INFO"}, f"{len(sets)} PBR set(s) in {len(library_dirs())} folder(s)"
                    + (f"; {bad} with problems (see the tooltip / Check Textures)" if bad else ""))
        return {"FINISHED"}


class BOBBIN_OT_browser_assign(bpy.types.Operator):
    """Assign the material chosen in the browser: to the selected faces (Edit Mode), the active slot, or a new
    slot of every selected mesh"""
    bl_idname = "bobbin.browser_assign"
    bl_label = "Assign"
    bl_options = {"REGISTER", "UNDO"}
    mode: EnumProperty(name="Assign to", default="AUTO", items=[
        ("AUTO", "Auto", "Selected faces in Edit Mode, otherwise the active slot"),
        ("SLOT", "Active slot", "Replace the material in the active slot"),
        ("FACES", "Selected faces", "Faces selected in Edit Mode (the material gets its own slot)"),
        ("NEW_SLOT", "New slot", "Add a slot (the faces keep their material)")])

    def execute(self, context):
        try:
            mat = resolve_choice(context)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if mat is None:
            self.report({"ERROR"}, "Choose a material in the browser")
            return {"CANCELLED"}
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"ERROR"}, "Select mesh objects")
            return {"CANCELLED"}
        mode = self.mode
        was_edit = context.object is not None and context.object.mode == "EDIT"
        if mode == "AUTO":
            mode = "FACES" if was_edit else "SLOT"
        if was_edit:
            bpy.ops.object.mode_set(mode="OBJECT")
        faces, seen = 0, set()
        for obj in objs:
            mesh = obj.data
            if mesh in seen:
                continue
            seen.add(mesh)
            if mode == "SLOT" and mesh.materials:
                mesh.materials[min(obj.active_material_index, len(mesh.materials) - 1)] = mat
                continue
            index = next((k for k, m in enumerate(mesh.materials) if m == mat), None)
            if index is None:
                mesh.materials.append(mat)
                index = len(mesh.materials) - 1
            if mode == "FACES":
                for p in mesh.polygons:
                    if p.select:
                        p.material_index = index
                        faces += 1
            elif mode == "SLOT":   # no slots yet: the new slot is the only material
                for p in mesh.polygons:
                    p.material_index = index
        if was_edit:
            bpy.ops.object.mode_set(mode="EDIT")
        what = f"{faces} selected face(s)" if mode == "FACES" else f"{len(seen)} mesh(es) ({mode.lower().replace('_', ' ')})"
        self.report({"INFO"}, f"Assigned {mat.name} to {what}")
        return {"FINISHED"}


class BOBBIN_OT_import_pbr_folder(bpy.types.Operator):
    """Create materials from a folder of PBR texture sets (Poly Haven, ambientCG, Quixel-style names: base/albedo,
    normal (OpenGL), ARM/ORM or AO/roughness/metallic). Each set becomes one shared material; sets already
    imported are reused"""
    bl_idname = "bobbin.import_pbr_folder"
    bl_label = "Import PBR Folder"
    bl_options = {"REGISTER", "UNDO"}
    directory: StringProperty(subtype="DIR_PATH")
    tile_size: FloatProperty(name="Texture size (m)", default=0.0, min=0.0, max=1000.0,
                             description="Metres one repeat covers (for Fit Real-World UVs); 0 = set later")
    max_size: IntProperty(name="Max texture size", default=1024, min=64, max=4096)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        sets = MB.scan_folder(self.directory)
        if not sets:
            self.report({"ERROR"}, f"No PBR sets found in {self.directory} (file names need a role word: "
                                   "diff/albedo/color, normal/nor_gl, arm/orm, rough, metal, ao)")
            return {"CANCELLED"}
        made, refused = [], []
        for s in sets:
            try:
                mat = import_pbr_set(s)
            except ValueError as error:
                refused.append(str(error))
                continue
            if self.tile_size > 0:
                mat.bobbin.tile_size = self.tile_size
            mat.bobbin.max_size = self.max_size
            made.append(mat.name)
        for line in refused:
            self.report({"WARNING"}, line)
        self.report({"INFO"}, f"{len(made)} material(s): {', '.join(made[:8])}" + ("..." if len(made) > 8 else ""))
        return {"FINISHED"} if made else {"CANCELLED"}


def _principled(mat):
    from ..services import material_graph as mgraph
    bsdf, _ = mgraph.find_bsdf(mat.node_tree) if mat.node_tree else (None, None)
    return bsdf


def apply_variation(mat, tint, roughness_scale):
    """Multiply the base colour by `tint` and roughness by `roughness_scale` with factor nodes the material
    analyser understands (Mix Multiply / Math Multiply)."""
    bsdf = _principled(mat)
    if bsdf is None:
        raise ValueError(f"{mat.name}: no Principled BSDF to vary")
    tree = mat.node_tree
    sock = bsdf.inputs["Base Color"]
    if any(abs(c - 1.0) > 1e-6 for c in tint):
        if sock.is_linked:
            src = sock.links[0].from_node
            if src.type == "MIX" and getattr(src, "blend_type", "") == "MULTIPLY":
                colour = [s for s in src.inputs if s.type == "RGBA" and not s.is_linked][0]
                colour.default_value = [colour.default_value[k] * tint[k] for k in range(3)] + [1.0]
            else:
                mix = tree.nodes.new("ShaderNodeMix")
                mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
                mix.inputs["Factor"].default_value = 1.0
                mix.location = (bsdf.location.x - 200, bsdf.location.y + 250)
                a, b = [s for s in mix.inputs if s.type == "RGBA"][:2]
                tree.links.new(sock.links[0].from_socket, a)
                b.default_value = list(tint) + [1.0]
                tree.links.new([o for o in mix.outputs if o.type == "RGBA"][0], sock)
        else:
            sock.default_value = [sock.default_value[k] * tint[k] for k in range(3)] + [sock.default_value[3]]
    if abs(roughness_scale - 1.0) > 1e-6:
        r = bsdf.inputs["Roughness"]
        if r.is_linked:
            src = r.links[0].from_node
            if src.type == "MATH" and src.operation == "MULTIPLY" and not src.inputs[1].is_linked:
                src.inputs[1].default_value = min(src.inputs[1].default_value * roughness_scale, 1.0)
            else:
                m = tree.nodes.new("ShaderNodeMath")
                m.operation = "MULTIPLY"
                m.use_clamp = True
                m.location = (bsdf.location.x - 200, bsdf.location.y - 150)
                tree.links.new(r.links[0].from_socket, m.inputs[0])
                m.inputs[1].default_value = roughness_scale
                tree.links.new(m.outputs["Value"], r)
        else:
            r.default_value = min(max(r.default_value * roughness_scale, 0.0), 1.0)


class BOBBIN_OT_material_variation(bpy.types.Operator):
    """Duplicate the active material as an independent custom variation (tint, roughness, texture size); the
    original and its other users are unchanged"""
    bl_idname = "bobbin.material_variation"
    bl_label = "Duplicate as Variation"
    bl_options = {"REGISTER", "UNDO"}
    tint: FloatVectorProperty(name="Tint", subtype="COLOR", size=3, default=(1.0, 1.0, 1.0), min=0.0, max=1.0)
    roughness_scale: FloatProperty(name="Roughness x", default=1.0, min=0.0, max=4.0)
    tile_scale: FloatProperty(name="Texture size x", default=1.0, min=0.05, max=20.0,
                              description="Scales the material's real-world texture size (Fit Real-World UVs)")
    assign: bpy.props.BoolProperty(name="Use it on the active slot", default=True)

    def execute(self, context):
        obj = context.object
        mat = obj.active_material if obj else None
        if mat is None:
            self.report({"ERROR"}, "The active object has no active material")
            return {"CANCELLED"}
        engine = properties.engine_dir()
        library = matlib.library(engine)
        lib = scenesvc.library_name_of(mat, set(library))
        new = mat.copy()
        new.name = MB.variation_name(mat.name, {m.name for m in bpy.data.materials})
        for key in (scenesvc.MATERIAL_ID, scenesvc.LIBRARY_PREVIEW, scenesvc.TERRAIN, PBR_SOURCE):
            if key in new:
                del new[key]
        new.bobbin.library = ""
        base_tile = mat.bobbin.tile_size or (float(library.get(lib, {}).get("tile_m") or 0) if lib else 0.0) or 1.0
        new.bobbin.tile_size = round(base_tile * self.tile_scale, 4)
        if lib:
            new.bobbin.surface = library.get(lib, {}).get("surface", "default") \
                if library.get(lib, {}).get("surface") in matlib.SURFACES else "default"
            if not scenesvc._has_image_nodes(new):
                scenesvc.build_library_nodes(new, lib, engine)
                new.bobbin.library = ""
                if scenesvc.LIBRARY_PREVIEW in new:
                    del new[scenesvc.LIBRARY_PREVIEW]
        try:
            apply_variation(new, tuple(self.tint), self.roughness_scale)
        except ValueError as error:
            bpy.data.materials.remove(new)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        problems = scenesvc.validate_material(new, set(library))
        if problems:
            self.report({"WARNING"}, "; ".join(problems)[:300])
        if self.assign:
            obj.material_slots[obj.active_material_index].material = new
        self.report({"INFO"}, f"Created {new.name} from {mat.name}")
        return {"FINISHED"}


class BOBBIN_OT_replace_material(bpy.types.Operator):
    """Replace the active material everywhere in this file with the material chosen in the browser"""
    bl_idname = "bobbin.replace_material"
    bl_label = "Replace Everywhere"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        old = context.object.active_material if context.object else None
        try:
            new = resolve_choice(context)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if old is None or new is None or old == new:
            self.report({"ERROR"}, "Make the material to replace active, and choose a different one in the browser")
            return {"CANCELLED"}
        count = 0
        for mesh in bpy.data.meshes:
            for k, m in enumerate(mesh.materials):
                if m == old:
                    mesh.materials[k] = new
                    count += 1
        for obj in bpy.data.objects:   # object-linked slots
            for slot in obj.material_slots:
                if slot.link == "OBJECT" and slot.material == old:
                    slot.material = new
                    count += 1
        self.report({"INFO"}, f"Replaced {old.name} with {new.name} in {count} slot(s)")
        return {"FINISHED"}


def material_signature(mat, names):
    """Same definition = same signature: the library name, or the texture files, channels, UV maps and factors."""
    if mat.get(scenesvc.TERRAIN):
        return ("terrain", mat[scenesvc.TERRAIN])
    lib = scenesvc.library_name_of(mat, names)
    if lib:
        return ("lib", lib)
    if not mat.node_tree:
        return None
    analysis, _plan, problems = scenesvc.custom_material_plan(mat)
    if problems:
        return None
    tex = tuple(sorted((role, bpy.path.abspath(getattr(t.image, "filepath", "")) or getattr(t.image, "name", ""),
                        t.channel, t.uv_map, repr(t.transform)) for role, t in analysis.textures.items()))
    s = mat.bobbin
    return ("pbr", tex, tuple(round(c, 4) for c in analysis.base_color), round(analysis.metallic, 4),
            round(analysis.roughness, 4), round(analysis.normal_strength, 4), round(analysis.emissive, 4),
            s.alpha, round(s.alpha_cutoff, 4), s.surface, s.max_size, round(s.tile_size, 4))


class BOBBIN_OT_merge_duplicate_materials(bpy.types.Operator):
    """Merge materials that are the same definition under different names (Brick, Brick.001 ...): their users
    switch to one shared material and the copies are removed"""
    bl_idname = "bobbin.merge_duplicate_materials"
    bl_label = "Merge Duplicate Materials"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        names = set(matlib.library_names(properties.engine_dir()))
        mats = {m.name: m for m in _project_materials()}
        groups = MB.duplicate_groups([(n, material_signature(m, names), m.users) for n, m in mats.items()])
        merged = 0
        for keep, dups in groups:
            for name in dups:
                mats[name].user_remap(mats[keep])
                bpy.data.materials.remove(mats[name])
                merged += 1
        self.report({"INFO"}, f"Merged {merged} duplicate material(s) into {len(groups)} shared material(s)"
                    if merged else "No duplicate materials")
        return {"FINISHED"}


def texture_report(context):
    """(problems, notes) for every material used by a mesh in the scene."""
    engine = properties.engine_dir()
    library = matlib.library(engine)
    names = set(library) or set(matlib.library_names(engine))
    used = {}
    for obj in context.scene.objects:
        if obj.type == "MESH":
            for m in obj.data.materials:
                if m is not None:
                    used[m.name] = m
    problems, notes = [], []
    for name, mat in sorted(used.items()):
        terrain = scenesvc.terrain_settings(mat)
        lib = scenesvc.library_name_of(mat, names)
        if terrain:
            world = properties.world_dir(context)
            if terrain.get("splat") and world and not (Path(world) / "source" / terrain["splat"]).is_file():
                problems.append(f"{name}: splat image {terrain['splat']} missing (run Paint Terrain Layers)")
            for layer in terrain["layers"]:
                files = {r: str(Path(engine) / f) for r, f in (library.get(layer, {}).get("files") or {}).items() if f}
                p, _ = MB.texture_problems(files, label=f"{name} layer {layer}")
                problems += [x + " (scripts/fetch_materials.py restores starter textures)" for x in p]
            continue
        if lib:
            entry = library.get(lib, {})
            files = {r: str(Path(engine) / f) for r, f in (entry.get("files") or {}).items() if f}
            p, n = MB.texture_problems(files, entry.get("runtime_max_size") or 1024, label=name)
            problems += [x + " (scripts/fetch_materials.py restores starter textures)" for x in p]
            continue
        problems += scenesvc.validate_material(mat, names)
        try:
            _a, plan, _p = scenesvc.custom_material_plan(mat)
        except Exception as error:  # noqa: BLE001 - reported, not raised
            problems.append(f"{name}: {error}")
            continue
        files = {}
        refs = [(r, plan[r]) for r in ("base", "normal", "orm")] + list(plan["channels"].items())
        for role, ref in refs:
            if ref is None or ref.image is None:
                continue
            if ref.image.packed_file is not None:
                notes.append(f"{name}: {role} image {ref.image.name} is packed in the .blend (extracted on publish)")
                continue
            files[role] = bpy.path.abspath(ref.image.filepath)
        p, n = MB.texture_problems(files, mat.bobbin.max_size, label=name)
        problems += p
        notes += n
        if not mat.bobbin.tile_size and mat.get(PBR_SOURCE):
            notes.append(f"{name}: Texture size (m) not set - Fit Real-World UVs will assume 1 m")
    return list(dict.fromkeys(problems)), list(dict.fromkeys(notes))


class BOBBIN_OT_check_textures(bpy.types.Operator):
    """Check every material used in the scene: texture files present and readable (PNG/JPEG headers), formats,
    sizes against the Max texture size, starter textures restored, terrain splats - before publishing"""
    bl_idname = "bobbin.check_textures"
    bl_label = "Check Textures"
    last = []

    def execute(self, context):
        problems, notes = texture_report(context)
        BOBBIN_OT_check_textures.last = [("ERROR", p) for p in problems] + [("INFO", n) for n in notes]
        text = bpy.data.texts.get(REPORT_TEXT) or bpy.data.texts.new(REPORT_TEXT)
        text.clear()
        text.write("\n".join(f"{lvl}: {msg}" for lvl, msg in BOBBIN_OT_check_textures.last) or "No problems.\n")
        if problems:
            self.report({"WARNING"}, f"{len(problems)} texture problem(s), {len(notes)} note(s): see the "
                                     f"'{REPORT_TEXT}' text")
        else:
            self.report({"INFO"}, f"Textures OK ({len(notes)} note(s))")
        return {"FINISHED"}


WINDOW_GLASS_TINT = (0.66, 0.72, 0.72, 1.0)   # transmission of tinted glazing (Base Color of a Window material)


def window_material(name, interior, mapping):
    """The Window material for an interior type: reused when it exists (never duplicated per object)."""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = WINDOW_GLASS_TINT
            bsdf.inputs["Roughness"].default_value = 0.05
        mat.diffuse_color = WINDOW_GLASS_TINT
        mat.bobbin.window = True
        mat.bobbin.window_type = interior
        mat.bobbin.window_mapping = mapping
    mat.bobbin.surface = "window"
    return mat


ROOMS = ("living", "bedroom", "kitchen", "office", "shop", "cafe")
ROOM_ART = Path(__file__).resolve().parents[1] / "textures" / "window"


def picture_material(name, image, columns, rows, depth, mapping):
    """The Window material showing `image` behind the glass: reused by name, its window settings brought up to date."""
    mat = bpy.data.materials.get(name)
    if mat is None or not mat.bobbin.window_picture:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Roughness"].default_value = 0.05
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.location = (bsdf.location.x - 320, bsdf.location.y)
        mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        mat.bobbin.window = mat.bobbin.window_picture = True
    mat.bobbin.surface = "window"       # its own type: the interior is not glass (glass goes on its own pane)
    next(n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE").image = image
    mat.bobbin.window_columns, mat.bobbin.window_rows = columns, rows
    mat.bobbin.window_curve = depth
    mat.bobbin.window_mapping = mapping
    return mat


def room_image(kind):
    """A built-in interior, packed into the .blend so it does not depend on where the add-on is installed."""
    name = f"BobbinWindow room {kind}.png"
    image = bpy.data.images.get(name)
    if image is None:
        image = bpy.data.images.load(str(ROOM_ART / f"{kind}.png"))
        image.name = name
        image.pack()
    return image


class BOBBIN_OT_assign_window_material(bpy.types.Operator):
    """Put an interior behind window faces (seen in the engine). Edit Mode: the selected faces; Object Mode: the
    faces using the active material slot of each selected mesh. Each window gets one whole interior, with no UV work.
    Publish Selected (Delta) to see it"""
    bl_idname = "bobbin.assign_window_material"
    bl_label = "Assign Window material"
    bl_options = {"REGISTER", "UNDO"}

    style: EnumProperty(name="Inside", default="picture", items=[
        ("picture", "Picture", "A picture on a half-sphere behind the glass, gaining depth as you move"),
        ("drawn", "Drawn rooms", "Rooms the engine draws itself")])
    room: EnumProperty(name="Room", default="mixed", items=[("mixed", "Mixed", "A different built-in room per window")]
                       + [(k, k.title(), f"The built-in {k} on every window") for k in ROOMS])
    picture: StringProperty(name="Own picture", subtype="FILE_PATH",
                            description="A square picture of a room, or a grid of them. Empty = the built-in rooms")
    columns: IntProperty(name="Pictures across", default=1, min=1, max=8)
    rows: IntProperty(name="Pictures down", default=1, min=1, max=8)
    depth: FloatProperty(name="Depth", default=0.6, min=0.1, max=1.5,
                         description="How far back the half-sphere goes, relative to half the window")
    interior: EnumProperty(name="Interior", default="residential",
                           items=properties.WINDOW_TYPE_ITEMS)
    mapping: EnumProperty(name="Rooms from", default="uv",
                          items=[("uv", "One per window", "Each window shows one whole interior"),
                                 ("world", "World grid", "Rooms tile the facade (continuous glazing)")])
    fit: BoolProperty(name="Fit UVs to each window", default=True,
                      description="Turn off to keep UVs you mapped yourself (each 0..1 square is one interior)")

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == "MESH"

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.row().prop(self, "style", expand=True)
        if self.style == "picture":
            layout.prop(self, "picture")
            if self.picture:
                row = layout.row(align=True)
                row.prop(self, "columns")
                row.prop(self, "rows")
            else:
                layout.prop(self, "room")
            layout.prop(self, "depth")
        else:
            layout.prop(self, "interior")
        layout.prop(self, "mapping")
        if self.mapping == "uv":
            layout.prop(self, "fit")

    def _chooser(self):
        """windows -> their materials."""
        if self.style == "drawn":
            mat = window_material(f"BobbinWindow {self.interior} {self.mapping}", self.interior, self.mapping)
            return lambda found: [mat] * len(found)
        suffix = " world" if self.mapping == "world" else ""
        if self.picture:
            path = Path(bpy.path.abspath(self.picture))
            if not path.is_file():
                raise ValueError(f"No picture at {path}")
            # "own": a file called living.png must not take over the built-in living room's material
            mat = picture_material(f"BobbinWindow own {path.stem}{suffix}",
                                   bpy.data.images.load(str(path), check_existing=True),
                                   self.columns, self.rows, self.depth, self.mapping)
            return lambda found: [mat] * len(found)
        kinds = ROOMS if self.room == "mixed" else (self.room,)
        return lambda found: [picture_material(f"BobbinWindow {kind}{suffix}", room_image(kind), 1, 1,
                                               self.depth, self.mapping) for kind in window_fit.mix(found, kinds)]

    @staticmethod
    def _apply_stretch(obj):
        """A flat window plane stretched to fit its opening cannot publish (placements need an even scale), so put the
        scale into the mesh. Nothing visibly changes. Anything else is left alone."""
        s, mesh = obj.scale, obj.data
        flat = any(max(v.co[i] for v in mesh.vertices) - min(v.co[i] for v in mesh.vertices) < 1e-6 for i in range(3))
        if max(s) - min(s) < 1e-5 or not flat or mesh.users != 1 or obj.modifiers or obj.children or mesh.shape_keys:
            return
        mesh.transform(Matrix.Diagonal((*s, 1.0)))
        obj.scale = (1.0, 1.0, 1.0)

    @staticmethod
    def _collect(bm, obj, wanted):
        """(object, UV layer, its windows). The layer is made first: adding one invalidates face references."""
        render = next((l.name for l in obj.data.uv_layers if l.active_render), None)
        layer = (bm.loops.layers.uv.get(render) if render else None) or bm.loops.layers.uv.verify()
        return obj, layer, window_fit.windows([f for f in bm.faces if wanted(f)], obj.matrix_world)

    def _apply(self, parts, choose):
        """Give every window its material and, for one-per-window, its own UV square. Rooms are chosen across all the
        objects together, so a row of separate window planes gets different ones."""
        found = [window for _, _, mine in parts for window in mine]
        if not found:
            return 0
        chosen = iter(choose(found))                       # materials exist before any face points at them
        for obj, layer, mine in parts:
            mesh = obj.data
            for window in mine:
                mat = next(chosen)
                if mat.name not in mesh.materials:
                    mesh.materials.append(mat)
                slot = list(mesh.materials).index(mat)
                for face in window[0]:
                    face.material_index = slot
                if self.mapping == "uv" and self.fit:
                    window_fit.fit(window, layer)
        return len(found)

    def execute(self, context):
        import bmesh
        try:
            choose = self._chooser()
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if context.mode == "EDIT_MESH":
            obj = context.object
            bm = bmesh.from_edit_mesh(obj.data)                # keep this reference: its faces die with it
            count = self._apply([self._collect(bm, obj, lambda f: f.select)], choose)
            if not count:
                self.report({"WARNING"}, "Select the window faces first")
                return {"CANCELLED"}
            bmesh.update_edit_mesh(obj.data)
        else:
            parts, meshes, done = [], [], set()
            for obj in context.selected_objects:
                if obj.type != "MESH" or obj.data.name in done:
                    continue
                done.add(obj.data.name)
                bm = bmesh.new()
                bm.from_mesh(obj.data)
                meshes.append((bm, obj))
                # an object with no material yet (a new plane): the whole of it is the window
                parts.append(self._collect(bm, obj, lambda f, o=obj: not o.material_slots
                                           or f.material_index == o.active_material_index))
            count = self._apply(parts, choose)
            for (bm, obj), (_, _, mine) in zip(meshes, parts):
                whole = sum(len(window[0]) for window in mine) == len(bm.faces)
                if count:
                    bm.to_mesh(obj.data)
                    obj.data.update()
                bm.free()
                if count and whole:
                    self._apply_stretch(obj)
            if not count:
                self.report({"WARNING"}, "No faces use the active material slot of the selected meshes")
                return {"CANCELLED"}
        self.report({"INFO"}, f"{count} window(s) now use a Window material. Publish Selected (Delta)")
        return {"FINISHED"}


classes = (BobbinBrowser, BOBBIN_OT_browser_rescan, BOBBIN_OT_assign_window_material, BOBBIN_OT_browser_assign, BOBBIN_OT_import_pbr_folder,
           BOBBIN_OT_material_variation, BOBBIN_OT_replace_material, BOBBIN_OT_merge_duplicate_materials,
           BOBBIN_OT_check_textures)


def register_props():
    bpy.types.WindowManager.bobbin_browser = PointerProperty(type=BobbinBrowser)


def unregister_props():
    global _previews
    if hasattr(bpy.types.WindowManager, "bobbin_browser"):
        del bpy.types.WindowManager.bobbin_browser
    if _previews is not None:
        from bpy.utils import previews
        previews.remove(_previews)
        _previews = None
