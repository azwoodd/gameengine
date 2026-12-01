# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender material node graph -> Bobbin Mill material (V1.3, ADR-022). Pure Python: no bpy import, so the
analyser runs on duck-typed node objects in unit tests and on real bpy nodes inside Blender.

Reads the Principled BSDF the way the glTF 2.0 metallic-roughness model defines it, which is also what Blender's
own glTF importer builds:

  base colour  = factor (Base Color default / RGB node / Mix-Multiply colour)  x  image colour (optional)
  metallic     = factor (socket default / Math-Multiply value)                  x  image channel (optional)
  roughness    = factor                                                          x  image channel (optional)
  normal       = tangent-space Normal Map node (Strength) fed by an image
  occlusion    = the glTF importer's "glTF Material Output"/"glTF Settings" group input "Occlusion" (R channel)
  alpha        = BSDF Alpha (constant or the base image's Alpha output)

Every texture records its image, channel, UV map name (None = the mesh's active render UV map) and an optional
Mapping-node transform (KHR_texture_transform). Anything outside this subset is reported explicitly: `problems`
block publishing, `notes` describe an approximation that was made. Nothing is silently substituted.

V1.2 read the factors from the *viewport display* properties (Material.metallic/roughness, defaults 0 and 0.4)
whenever a texture was linked, so imported textured metal became dielectric and every textured roughness map
was scaled by 0.4 (shinier, lighter-looking surfaces: V1.3 defect A05). Here a texture linked directly means
factor 1, as in glTF.
"""
import math

CHANNEL_INDEX = {"R": 0, "G": 1, "B": 2, "A": 3}
_CHANNEL_NAMES = {"Red": "R", "Green": "G", "Blue": "B", "R": "R", "G": "G", "B": "B", "Alpha": "A"}
# glTF importer group node (Blender 3.x-5.x) carrying occlusion; names differ between importer versions.
_GLTF_GROUP_NAMES = ("glTF Material Output", "glTF Settings", "glTF Material Settings")


class TexRef:
    """One sampled image: image (the bpy Image), channel ('RGB', 'R', 'G', 'B', 'A', 'L' = luminance of colour),
    uv_map (name or None), transform (dict location/rotation/scale for a POINT Mapping node, or None)."""

    def __init__(self, image, channel="RGB", uv_map=None, transform=None, node=None):
        self.image, self.channel, self.uv_map, self.transform, self.node = image, channel, uv_map, transform, node
        self.invert = False        # V1.4: scalar used as 1 - value (a gloss map driving roughness)
        self.flip_green = False    # V1.4: normal map in the DirectX convention (green inverted before Normal Map)
        self.normal_layout = None  # V1.4: "rg" / "ag" two-channel normal (Z rebuilt), from the import node group

    def key(self):
        return (_ptr(self.image), self.uv_map, repr(self.transform))

    def __repr__(self):
        name = getattr(self.image, "name", None)
        return f"TexRef({name!r}, {self.channel}, uv={self.uv_map!r}, transform={self.transform!r})"


class Analysis:
    def __init__(self):
        self.base_color = [1.0, 1.0, 1.0, 1.0]
        self.metallic = 0.0
        self.roughness = 0.5
        self.normal_strength = 1.0
        self.emissive = 0.0
        self.alpha_from_texture = False
        self.alpha_value = 1.0
        self.textures = {}   # role -> TexRef: base, normal, metallic, roughness, occlusion
        self.problems = []
        self.notes = []

    def uv_maps(self):
        """Set of UV map names the textures sample (None = the active render UV map)."""
        return {t.uv_map for t in self.textures.values()}

    def transforms(self):
        return {repr(t.transform): t.transform for t in self.textures.values()}


def _linked(socket):
    links = getattr(socket, "links", None) or []
    return socket.is_linked and links


def _ptr(struct):
    """Identity of a Blender struct: bpy creates a new Python wrapper per access for nodes (so `is` and id() can
    differ for the same node); the C pointer does not. Plain objects (tests) fall back to id()."""
    fn = getattr(struct, "as_pointer", None)
    return fn() if fn else id(struct)


def _from(socket):
    link = socket.links[0]
    node = link.from_node
    out = link.from_socket
    # Follow reroutes.
    guard = 0
    while node.type == "REROUTE" and guard < 64:
        guard += 1
        if not _linked(node.inputs[0]):
            return node, out
        link = node.inputs[0].links[0]
        node, out = link.from_node, link.from_socket
    return node, out


def _value(v):
    try:
        return [float(x) for x in v]
    except TypeError:
        return float(v)


def _input(node, *names):
    for name in names:
        try:
            return node.inputs[name]
        except (KeyError, IndexError, TypeError):
            continue
    return None


def _mapping(node, what, problems):
    """Mapping node -> (transform dict or None, uv map name or None, ok)."""
    vtype = getattr(node, "vector_type", "POINT")
    if vtype not in ("POINT", "TEXTURE"):
        problems.append(f"{what}: Mapping node type {vtype} is not supported (use Point)")
        return None, None, False
    values = {}
    for name in ("Location", "Rotation", "Scale"):
        socket = _input(node, name)
        if socket is None:
            values[name.lower()] = [0.0, 0.0, 0.0] if name != "Scale" else [1.0, 1.0, 1.0]
            continue
        if socket.is_linked:
            problems.append(f"{what}: Mapping node {name} must be a constant")
            return None, None, False
        values[name.lower()] = list(_value(socket.default_value))
    rot = values["rotation"]
    if abs(rot[0]) > 1e-6 or abs(rot[1]) > 1e-6:
        problems.append(f"{what}: Mapping node rotates about X/Y; only Z rotation maps to texture space")
        return None, None, False
    transform = {"type": vtype, "location": values["location"][:2], "rotation": rot[2], "scale": values["scale"][:2]}
    if transform == {"type": vtype, "location": [0.0, 0.0], "rotation": 0.0, "scale": [1.0, 1.0]}:
        transform = None
    vec = _input(node, "Vector")
    uv_map = None
    if vec is not None and _linked(vec):
        src, out = _from(vec)
        uv_map, ok = _uv_source(src, out, what, problems)
        if not ok:
            return None, None, False
    return transform, uv_map, True


def _uv_source(node, out, what, problems):
    """(uv map name or None for the active one, ok)."""
    if node.type == "UVMAP":
        name = getattr(node, "uv_map", "") or None
        return name, True
    if node.type == "TEX_COORD" and getattr(out, "name", "") == "UV":
        return None, True
    if node.type == "ATTRIBUTE" and getattr(node, "attribute_type", "GEOMETRY") == "GEOMETRY":
        return getattr(node, "attribute_name", "") or None, True
    problems.append(f"{what}: texture coordinates from a {node.type} node are not supported (use a UV map)")
    return None, False


def _image_ref(node, out, channel, what, problems):
    image = getattr(node, "image", None)
    if image is None:
        problems.append(f"{what}: Image Texture node has no image")
        return None
    proj = getattr(node, "projection", "FLAT")
    if proj != "FLAT":
        problems.append(f"{what}: image projection {proj} is not supported (use Flat with UVs)")
        return None
    uv_map, transform = None, None
    vec = _input(node, "Vector")
    if vec is not None and _linked(vec):
        src, src_out = _from(vec)
        if src.type == "MAPPING":
            transform, uv_map, ok = _mapping(src, what, problems)
            if not ok:
                return None
        else:
            uv_map, ok = _uv_source(src, src_out, what, problems)
            if not ok:
                return None
    if getattr(out, "name", "Color") == "Alpha":
        channel = "A"
    return TexRef(image, channel, uv_map, transform, node)


def _directx_normal(socket, what, problems):
    """V1.4: Combine Color(R, 1 - G, B) of one Separate Color fed by an image -> TexRef(flip_green=True): a DirectX
    normal map converted for Blender's Normal Map node. None when the socket is anything else."""
    node, _ = _from(socket)
    if node.type not in ("COMBINE_COLOR", "COMBRGB", "COMBINE_RGB"):
        return None
    ins = list(node.inputs)[:3]
    if len(ins) < 3 or not all(_linked(i) for i in ins):
        return None
    r_node, r_out = _from(ins[0])
    g_node, _ = _from(ins[1])
    b_node, b_out = _from(ins[2])
    if g_node.type != "MATH" or getattr(g_node, "operation", "") != "SUBTRACT" or _linked(g_node.inputs[0]) or \
            abs(float(_value(g_node.inputs[0].default_value)) - 1.0) > 1e-6 or not _linked(g_node.inputs[1]):
        return None
    sep, g_out = _from(g_node.inputs[1])
    if not (_ptr(r_node) == _ptr(sep) == _ptr(b_node)) or sep.type not in ("SEPARATE_COLOR", "SEPRGB", "SEPARATE_RGB"):
        return None
    if (_CHANNEL_NAMES.get(getattr(r_out, "name", "")), _CHANNEL_NAMES.get(getattr(g_out, "name", "")),
            _CHANNEL_NAMES.get(getattr(b_out, "name", ""))) != ("R", "G", "B") or not _linked(sep.inputs[0]):
        return None
    img, img_out = _from(sep.inputs[0])
    if img.type != "TEX_IMAGE":
        return None
    ref = _image_ref(img, img_out, "RGB", what, problems)
    if ref is not None:
        ref.flip_green = True
    return ref


def _two_channel_normal(socket, what, problems):
    """V1.4: the WorldBuilder two-channel normal group (operators/material_browser.two_channel_normal_group) fed by
    one image's Color (and Alpha) -> TexRef with normal_layout and flip_green. None when the socket is anything
    else."""
    node, _ = _from(socket)
    tree = getattr(node, "node_tree", None) if node.type == "GROUP" else None
    if tree is None or tree.get("bobbin_normal_layout") not in ("rg", "ag"):
        return None
    layout = tree["bobbin_normal_layout"]
    col = node.inputs.get("Color")
    if col is None or not _linked(col):
        problems.append(f"{what}: the two-channel normal group has no image")
        return None
    img, img_out = _from(col)
    if img.type != "TEX_IMAGE":
        problems.append(f"{what}: the two-channel normal group must be fed directly by an Image Texture")
        return None
    if layout == "ag":
        al = node.inputs.get("Alpha")
        src = _from(al)[0] if al is not None and _linked(al) else None
        if src is None or _ptr(src) != _ptr(img):
            problems.append(f"{what}: an AG (DXT5nm) normal needs the same image's Alpha in the group's Alpha input")
            return None
    ref = _image_ref(img, img_out, "RGB", what, problems)
    if ref is not None:
        ref.normal_layout = layout
        ref.flip_green = bool(tree.get("bobbin_flip_green", False))
    return ref


def scalar_source(socket, what, problems, notes):
    """(factor, TexRef or None) for a float input."""
    if not _linked(socket):
        return float(_value(socket.default_value)), None
    node, out = _from(socket)
    if node.type == "VALUE":
        return float(_value(node.outputs[0].default_value)), None
    if node.type == "MATH" and getattr(node, "operation", "") == "MULTIPLY":
        a, b = node.inputs[0], node.inputs[1]
        if _linked(a) and _linked(b):
            problems.append(f"{what}: Multiply node needs one constant input")
            return 1.0, None
        lin, const = (a, b) if _linked(a) else (b, a)
        if not _linked(lin):
            return float(_value(a.default_value)) * float(_value(b.default_value)), None
        factor, tex = scalar_source(lin, what, problems, notes)
        if getattr(node, "use_clamp", False):
            notes.append(f"{what}: Multiply clamp ignored (values stay within 0..1)")
        return factor * float(_value(const.default_value)), tex
    if node.type == "MATH" and getattr(node, "operation", "") == "SUBTRACT":
        # V1.4: 1 - map (gloss -> roughness, or any inverted channel), compiled with texc --<role>-invert
        a, b = node.inputs[0], node.inputs[1]
        if _linked(a) or not _linked(b) or abs(float(_value(a.default_value)) - 1.0) > 1e-6:
            problems.append(f"{what}: Subtract is supported only as 1 - map (an inverted channel, e.g. gloss)")
            return 1.0, None
        factor, tex = scalar_source(b, what, problems, notes)
        if tex is None:
            return 1.0 - factor, None
        if abs(factor - 1.0) > 1e-6:
            problems.append(f"{what}: 1 - (factor x map) cannot be represented; put the Multiply after the Subtract")
            return 1.0, None
        tex.invert = not tex.invert
        return 1.0, tex
    if node.type in ("SEPARATE_COLOR", "SEPRGB", "SEPARATE_RGB"):
        mode = getattr(node, "mode", "RGB")
        if mode != "RGB":
            problems.append(f"{what}: Separate Color in {mode} mode is not supported (use RGB)")
            return 1.0, None
        channel = _CHANNEL_NAMES.get(getattr(out, "name", ""), None)
        if channel is None:
            problems.append(f"{what}: unknown Separate Color output {getattr(out, 'name', '')!r}")
            return 1.0, None
        src = node.inputs[0]
        if not _linked(src):
            col = _value(src.default_value)
            return float(col[CHANNEL_INDEX[channel]]), None
        img, img_out = _from(src)
        if img.type != "TEX_IMAGE":
            problems.append(f"{what}: Separate Color must be fed by an Image Texture node (found {img.type})")
            return 1.0, None
        ref = _image_ref(img, img_out, channel, what, problems)
        return 1.0, ref
    if node.type == "TEX_IMAGE":
        name = getattr(out, "name", "Color")
        ref = _image_ref(node, out, "A" if name == "Alpha" else "L", what, problems)
        if ref is not None and ref.channel == "L":
            notes.append(f"{what}: colour output used as a value; the red channel of {getattr(ref.image, 'name', '?')} "
                         "is used (correct for greyscale maps)")
            ref.channel = "R"
        return 1.0, ref
    problems.append(f"{what}: a {node.type} node is not supported here (supported: Image Texture, Separate Color, "
                    "Math Multiply, Value)")
    return 1.0, None


def color_source(socket, what, problems, notes):
    """(rgba factor, TexRef or None) for a colour input."""
    if not _linked(socket):
        return _rgba(_value(socket.default_value)), None
    node, out = _from(socket)
    if node.type == "RGB":
        return _rgba(_value(node.outputs[0].default_value)), None
    if node.type in ("MIX", "MIX_RGB") and getattr(node, "blend_type", "MIX") == "MULTIPLY" and \
            getattr(node, "data_type", "RGBA") == "RGBA":
        if node.type == "MIX":
            fac = _input(node, "Factor")
            a, b = _input(node, "A"), _input(node, "B")
            # ShaderNodeMix has float/vector/colour variants of A/B; the colour ones are the RGBA sockets.
            colour_inputs = [s for s in node.inputs if getattr(s, "type", "RGBA") == "RGBA"]
            if len(colour_inputs) >= 2:
                a, b = colour_inputs[0], colour_inputs[1]
        else:
            fac, a, b = node.inputs[0], node.inputs[1], node.inputs[2]
        if fac is None or _linked(fac) or abs(float(_value(fac.default_value)) - 1.0) > 1e-6:
            problems.append(f"{what}: Multiply mix must have factor 1")
            return [1.0] * 4, None
        if _linked(a) and _linked(b):
            problems.append(f"{what}: Multiply mix needs one constant colour")
            return [1.0] * 4, None
        lin, const = (a, b) if _linked(a) else (b, a)
        k = _rgba(_value(const.default_value))
        if not _linked(lin):
            c = _rgba(_value(lin.default_value))
            return [c[i] * k[i] for i in range(3)] + [c[3]], None
        factor, ref = color_source(lin, what, problems, notes)
        return [factor[i] * k[i] for i in range(3)] + [factor[3]], ref
    if node.type == "TEX_IMAGE":
        if getattr(out, "name", "Color") == "Alpha":
            problems.append(f"{what}: an image Alpha output cannot drive a colour")
            return [1.0] * 4, None
        return [1.0] * 4, _image_ref(node, out, "RGB", what, problems)
    if node.type == "VERTEX_COLOR" or node.type == "ATTRIBUTE":
        problems.append(f"{what}: vertex colours are not supported by the runtime material; bake them into a "
                        "texture")
        return [1.0] * 4, None
    problems.append(f"{what}: a {node.type} node is not supported here (supported: Image Texture, RGB, Mix Multiply)")
    return [1.0] * 4, None


def _rgba(v):
    v = list(v) if isinstance(v, (list, tuple)) else [v, v, v]
    if len(v) == 3:
        v = v + [1.0]
    return [float(x) for x in v[:4]]


def _occlusion(tree, problems, notes, what):
    for node in getattr(tree, "nodes", []):
        if node.type != "GROUP":
            continue
        group = getattr(node, "node_tree", None)
        gname = getattr(group, "name", "") if group is not None else ""
        if not any(gname.startswith(n) for n in _GLTF_GROUP_NAMES):
            continue
        socket = _input(node, "Occlusion")
        if socket is None or not _linked(socket):
            return None
        _, ref = scalar_source(socket, f"{what} Occlusion", problems, notes)
        return ref
    return None


def find_bsdf(tree):
    """The Principled BSDF feeding the active material output, or (None, reason)."""
    nodes = list(getattr(tree, "nodes", []))
    output = next((n for n in nodes if n.type == "OUTPUT_MATERIAL" and getattr(n, "is_active_output", False)), None) \
        or next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
    if output is None:
        return None, "no Material Output node"
    surface = _input(output, "Surface")
    if surface is None or not _linked(surface):
        return None, "Material Output has no Surface link"
    node, _ = _from(surface)
    if node.type == "BSDF_PRINCIPLED":
        return node, None
    return None, f"surface is a {node.type} node, not a Principled BSDF"


def analyse(mat):
    """Analysis of a bpy Material (or a duck-typed stand-in with .name, .node_tree, .use_nodes, .blend_method)."""
    a = Analysis()
    what = f"material {mat.name}"
    tree = mat.node_tree if getattr(mat, "use_nodes", True) else None
    if tree is None:
        a.base_color = _rgba(_value(getattr(mat, "diffuse_color", (0.8, 0.8, 0.8, 1.0))))
        a.metallic = float(getattr(mat, "metallic", 0.0))
        a.roughness = float(getattr(mat, "roughness", 0.5))
        a.notes.append(f"{what}: no node tree; viewport display values used")
        return a
    bsdf, reason = find_bsdf(tree)
    if bsdf is None:
        a.problems.append(f"{what}: {reason} (assign a library material or use a Principled BSDF)")
        return a
    a.base_color, ref = color_source(_input(bsdf, "Base Color"), f"{what} Base Color", a.problems, a.notes)
    if ref is not None:
        a.textures["base"] = ref
    for role, socket_name in (("metallic", "Metallic"), ("roughness", "Roughness")):
        value, ref = scalar_source(_input(bsdf, socket_name), f"{what} {socket_name}", a.problems, a.notes)
        setattr(a, role, min(max(value, 0.0), 1.0))
        if ref is not None:
            a.textures[role] = ref
    alpha = _input(bsdf, "Alpha")
    if alpha is not None:
        value, ref = scalar_source(alpha, f"{what} Alpha", a.problems, a.notes)
        a.alpha_value = value
        if ref is not None:
            base = a.textures.get("base")
            if base is None or ref.image is not base.image or ref.channel != "A":
                a.problems.append(f"{what} Alpha: alpha must come from the Base Color image's Alpha output")
            else:
                a.alpha_from_texture = True
        a.base_color[3] = min(max(value, 0.0), 1.0) * a.base_color[3]
    normal = _input(bsdf, "Normal")
    if normal is not None and _linked(normal):
        node, _ = _from(normal)
        if node.type == "NORMAL_MAP":
            if getattr(node, "space", "TANGENT") != "TANGENT":
                a.problems.append(f"{what} Normal: Normal Map space {node.space} is not supported (use Tangent Space)")
            else:
                strength = _input(node, "Strength")
                if strength is not None and _linked(strength):
                    a.problems.append(f"{what} Normal: Normal Map Strength must be a constant")
                elif strength is not None:
                    a.normal_strength = float(_value(strength.default_value))
                colour = _input(node, "Color")
                if colour is None or not _linked(colour):
                    a.notes.append(f"{what} Normal: Normal Map node has no image; ignored")
                else:
                    ref = _two_channel_normal(colour, f"{what} Normal", a.problems)
                    if ref is None:
                        ref = _directx_normal(colour, f"{what} Normal", a.problems)
                    if ref is None:
                        _, ref = color_source(colour, f"{what} Normal", a.problems, a.notes)
                    if ref is not None:
                        node_uv = getattr(node, "uv_map", "") or None
                        if node_uv and ref.uv_map and node_uv != ref.uv_map:
                            a.problems.append(f"{what} Normal: Normal Map tangent UV {node_uv!r} differs from the "
                                              f"image's UV map {ref.uv_map!r}")
                        a.textures["normal"] = ref
        elif node.type == "BUMP":
            a.notes.append(f"{what} Normal: Bump node not reproduced (bake it to a normal map)")
        else:
            a.problems.append(f"{what} Normal: a {node.type} node is not supported (use a Normal Map node)")
    occ = _occlusion(tree, a.problems, a.notes, what)
    if occ is not None:
        a.textures["occlusion"] = occ
    strength = _input(bsdf, "Emission Strength")
    colour = _input(bsdf, "Emission Color", "Emission")
    if strength is not None and colour is not None:
        s = 0.0 if _linked(strength) else float(_value(strength.default_value))
        if _linked(colour):
            node, _ = _from(colour)
            base = a.textures.get("base")
            if node.type == "TEX_IMAGE" and base is not None and getattr(node, "image", None) is base.image and s > 0:
                a.emissive = min(s, 20.0)
            elif s > 0:
                a.notes.append(f"{what}: emission texture differs from the base colour; emission not reproduced")
        elif s > 0:
            c = _rgba(_value(colour.default_value))
            if max(c[:3]) > 1e-4:
                a.notes.append(f"{what}: constant emission colour not reproduced (the runtime glows in the base colour)")
    if abs(a.normal_strength - 1.0) > 1e-4 and "normal" in a.textures:
        a.notes.append(f"{what}: normal strength {a.normal_strength:g} is baked into the compiled normal map")
    return a


# ---- what the runtime can represent ---------------------------------------------------------------------
def texture_plan(a, active_uv=None):
    """Map an Analysis onto the runtime material layout.

    Returns (plan, problems). plan = {"base": TexRef|None, "normal": TexRef|None, "orm": TexRef|None,
    "channels": {"ao": TexRef|None, "roughness": TexRef|None, "metallic": TexRef|None}, "uv_map": name|None,
    "transform": dict|None, "texture_transforms": {role: 2x3 matrix}}.

    The runtime samples every texture of a material from one UV set (TEXCOORD_0). V1.4:
      * an implicit UV reference (the mesh's active render map) and an explicit reference to that same map are the
        same layer (V1.3 refused the imported "Floor" material for this); `active_uv` names the active map when
        known, otherwise the single explicit name is assumed and checked per mesh when exporting;
      * when every texture has the same transform it is baked into the UVs (V1.3 behaviour, caches unchanged);
      * when transforms differ, each runtime texture (base, normal, ORM) gets its own transform, applied by the
        shader (`uv_transforms` in the material record, glTF UV space). Channels packed into one ORM texture must
        share a transform; genuinely different UV layers must be baked (reported, never silently dropped).
    """
    problems = []
    refs = dict(a.textures)
    explicit = {r.uv_map for r in refs.values() if r.uv_map}
    canon = {}
    for role, r in refs.items():
        canon[role] = r.uv_map or active_uv or (next(iter(explicit)) if len(explicit) == 1 else None)
    uv_maps = set(canon.values())
    if len(uv_maps) > 1:
        names = ", ".join(sorted(str(u) if u else "(active)" for u in uv_maps))
        problems.append(f"textures use different UV maps ({names}); the runtime samples one UV map per material - "
                        "bake them to one UV map (Bake Material)")
    transforms = {repr(r.transform) for r in refs.values()}
    plan = {"base": refs.get("base"), "normal": refs.get("normal"), "orm": None,
            "channels": {"ao": refs.get("occlusion"), "roughness": refs.get("roughness"), "metallic": refs.get("metallic")},
            "uv_map": next(iter(uv_maps)) if len(uv_maps) == 1 else None,
            "transform": next((r.transform for r in refs.values()), None) if len(transforms) == 1 else None,
            "texture_transforms": {}}
    if len(transforms) > 1:
        chans = [r for r in plan["channels"].values() if r is not None]
        if len({repr(r.transform) for r in chans}) > 1:
            problems.append("the AO/roughness/metallic maps use different texture transforms; they are packed into "
                            "one ORM texture, which has one transform - bake them (Bake Material)")
        for role, r in (("base", plan["base"]), ("normal", plan["normal"]), ("orm", chans[0] if chans else None)):
            if r is not None and r.transform:
                plan["texture_transforms"][role] = gltf_matrix(r.transform)
                if role == "normal" and abs(r.transform.get("rotation", 0.0)) > 1e-6:
                    a.notes.append("normal map texture rotation: the tangent frame is not rotated with it "
                                   "(small shading error on rotated normal maps)")
    ch = plan["channels"]
    # A single image holding AO in R, roughness in G and metallic in B is the runtime's own ORM layout: use it as
    # is. Otherwise each channel is extracted from its own image channel (texc channel selection).
    plan["channel_ops"] = {role: {"invert": True} for role, r in ch.items() if r is not None and r.invert}
    nref = plan["normal"]
    plan["normal_options"] = {"flip_green": True} if nref is not None and nref.flip_green else {}
    if nref is not None and getattr(nref, "normal_layout", None):
        plan["normal_options"]["layout"] = nref.normal_layout
    images = {_ptr(r.image) for r in ch.values() if r is not None}
    if len(images) == 1 and all(r is not None for r in ch.values()) and not plan["channel_ops"] and \
            (ch["ao"].channel, ch["roughness"].channel, ch["metallic"].channel) == ("R", "G", "B"):
        plan["orm"] = ch["roughness"]
        plan["channels"] = {"ao": None, "roughness": None, "metallic": None}
    for role, ref in plan["channels"].items():
        if ref is not None and ref.channel not in ("R", "G", "B", "A"):
            problems.append(f"{role}: channel {ref.channel} cannot be extracted")
    return plan, problems


def gltf_matrix(transform):
    """2x3 affine [[a, b, c], [d, e, f]] in glTF/runtime UV space (v down: v_gltf = 1 - v_blender) that samples
    what the Blender Mapping node `transform` samples: u' = a u + b v + c, v' = d u + e v + f."""
    def flip(p):
        return (p[0], 1.0 - p[1])
    pts = [flip(q) for q in mapping_apply([flip(p) for p in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))], transform)]
    (x0, y0), (x1, y1), (x2, y2) = pts
    return [[round(x1 - x0, 9), round(x2 - x0, 9), round(x0, 9)], [round(y1 - y0, 9), round(y2 - y0, 9), round(y0, 9)]]


def mapping_apply(uv, transform):
    """Blender Mapping node (POINT: out = R * (S * v) + L; TEXTURE: the inverse) on Blender UV coordinates.
    uv: sequence of (u, v) pairs. Returns a list of (u, v)."""
    if not transform:
        return [tuple(p) for p in uv]
    lx, ly = transform["location"]
    sx, sy = transform["scale"]
    r = transform["rotation"]
    c, s = math.cos(r), math.sin(r)
    out = []
    if transform.get("type", "POINT") == "POINT":
        for u, v in uv:
            x, y = u * sx, v * sy
            out.append((c * x - s * y + lx, s * x + c * y + ly))
    else:  # TEXTURE: inverse of POINT
        for u, v in uv:
            x, y = u - lx, v - ly
            x, y = c * x + s * y, -s * x + c * y
            out.append((x / sx if sx else 0.0, y / sy if sy else 0.0))
    return out
