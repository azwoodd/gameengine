# SPDX-License-Identifier: GPL-3.0-or-later
"""Paint Terrain Layers (V1.3 ADR-024, brief §11): a layered material (grass, soil, gravel, rock) for the selected
terrain tiles, with weights from slope, height and roadside distance written to one splat image per tile
(services/terrain_layers.py). The engine blends the starter-library textures of the layers, each tiled in world
metres; neighbouring tiles share identical weights and texture coordinates along their edges."""
import hashlib
import json
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from .. import properties
from ..services import materials as matlib
from ..services import scene as S
from ..services import terrain_layers as TL

NATURAL = {"grass", "soil", "gravel", "rock", "stone", None}


def _world_triangles(obj):
    mesh = obj.data
    mesh.calc_loop_triangles()
    mw = obj.matrix_world
    co = [tuple(mw @ v.co) for v in mesh.vertices]
    return [tuple(co[i] for i in t.vertices) for t in mesh.loop_triangles]


def _road_triangles(exclude):
    """Road surfaces: generated carriageways/pavements/junctions, plus faces of any other mesh that use the
    asphalt library material (roads loaded from geographic chunks)."""
    from .roads import _road_top_triangles
    out = list(_road_top_triangles())
    for o in bpy.data.objects:
        if o.type != "MESH" or o in exclude:
            continue
        slots = [i for i, m in enumerate(o.data.materials) if m is not None and m.bobbin.library == "asphalt"]
        if not slots:
            continue
        mesh = o.data
        mesh.calc_loop_triangles()
        mw = o.matrix_world
        co = [tuple(mw @ v.co) for v in mesh.vertices]
        out += [tuple(co[i] for i in t.vertices) for t in mesh.loop_triangles if t.material_index in slots]
    return out


def build_terrain_nodes(mat, layers, splat_path, size, engine_dir):
    """Blender preview: splat (same half-texel remap as the engine) weighting the layers' base colours, each
    tiled in world metres. Lighting and normal detail differ from the engine; layer placement is the same."""
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    nodes, links = tree.nodes, tree.links
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (600, 0)
    bsdf.inputs["Roughness"].default_value = 0.95
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = S.SPLAT_UV
    uv.location = (-1200, 400)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-1000, 400)
    (su, sv), (ou, ov) = TL.preview_mapping(size)
    mapping.inputs["Scale"].default_value = (su, sv, 1.0)
    mapping.inputs["Location"].default_value = (ou, ov, 0.0)
    links.new(uv.outputs["UV"], mapping.inputs["Vector"])
    splat = nodes.new("ShaderNodeTexImage")
    splat.location = (-800, 400)
    splat.image = bpy.data.images.load(str(splat_path), check_existing=True)
    splat.image.reload()
    try:
        splat.image.colorspace_settings.name = "Non-Color"
    except TypeError:
        pass
    splat.extension = "EXTEND"
    splat.label = "splat (R soil, G gravel, B rock)"
    links.new(mapping.outputs["Vector"], splat.inputs["Vector"])
    sep = nodes.new("ShaderNodeSeparateColor")
    sep.location = (-550, 400)
    links.new(splat.outputs["Color"], sep.inputs["Color"])
    # w0 = 1 - R - G - B (clamped): grass takes the remainder
    total = nodes.new("ShaderNodeMath")
    total.operation = "ADD"
    total.location = (-350, 550)
    links.new(sep.outputs["Red"], total.inputs[0])
    links.new(sep.outputs["Green"], total.inputs[1])
    total2 = nodes.new("ShaderNodeMath")
    total2.operation = "ADD"
    total2.location = (-200, 550)
    links.new(total.outputs["Value"], total2.inputs[0])
    links.new(sep.outputs["Blue"], total2.inputs[1])
    w0 = nodes.new("ShaderNodeMath")
    w0.operation = "SUBTRACT"
    w0.use_clamp = True
    w0.location = (-50, 550)
    w0.inputs[0].default_value = 1.0
    links.new(total2.outputs["Value"], w0.inputs[1])
    weights = [w0.outputs["Value"], sep.outputs["Red"], sep.outputs["Green"], sep.outputs["Blue"]]
    pos = nodes.new("ShaderNodeNewGeometry")
    pos.location = (-1200, -200)
    library = matlib.library(engine_dir)
    acc = None
    for k, name in enumerate(layers):
        entry = library.get(name, {})
        tile = float(entry.get("tile_m") or 2.0)
        scale = nodes.new("ShaderNodeVectorMath")
        scale.operation = "SCALE"
        scale.location = (-1000, -200 * k)
        scale.inputs["Scale"].default_value = 1.0 / tile
        links.new(pos.outputs["Position"], scale.inputs[0])
        tex = nodes.new("ShaderNodeTexImage")
        tex.location = (-800, -200 * k)
        tex.label = f"{name} base"
        rel = (entry.get("files") or {}).get("base")
        colour = (entry.get("constants") or {}).get("base_color") or matlib.FALLBACK_COLOURS.get(name, [0.5] * 4)
        if rel and (Path(engine_dir) / rel).is_file():
            tex.image = bpy.data.images.load(str(Path(engine_dir) / rel), check_existing=True)
            links.new(scale.outputs["Vector"], tex.inputs["Vector"])
            colour_out = tex.outputs["Color"]
        else:
            nodes.remove(tex)
            rgb = nodes.new("ShaderNodeRGB")
            rgb.location = (-800, -200 * k)
            rgb.outputs[0].default_value = list(colour[:3]) + [1.0]
            colour_out = rgb.outputs[0]
        term = nodes.new("ShaderNodeVectorMath")
        term.operation = "SCALE"
        term.location = (-200, -200 * k)
        links.new(colour_out, term.inputs[0])
        links.new(weights[k], term.inputs["Scale"])
        if acc is None:
            acc = term.outputs["Vector"]
        else:
            add = nodes.new("ShaderNodeVectorMath")
            add.operation = "ADD"
            add.location = (100, -200 * k)
            links.new(acc, add.inputs[0])
            links.new(term.outputs["Vector"], add.inputs[1])
            acc = add.outputs["Vector"]
    links.new(acc, bsdf.inputs["Base Color"])
    mat.diffuse_color = matlib.FALLBACK_COLOURS["grass"]
    mat[S.LIBRARY_PREVIEW] = 1


def _splat_image(path):
    target = str(Path(path).resolve())
    for img in bpy.data.images:
        if img.filepath and str(Path(bpy.path.abspath(img.filepath)).resolve()) == target:
            return img
    return None


def hand_painted(mat, path):
    """True when the tile's splat differs from what Paint Terrain Layers last generated: painted in Blender's
    Texture Paint mode (saved or not) or edited in another program. Manual overrides are never overwritten
    silently."""
    settings = S.terrain_settings(mat) or {}
    want = settings.get("generated_sha256")
    img = _splat_image(path)
    if img is not None and img.is_dirty:
        return True
    if not want or not Path(path).is_file():
        return False
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() != want


class BOBBIN_OT_paint_terrain_layers(bpy.types.Operator):
    """Give the selected terrain tiles a layered material - grass, soil, gravel and rock from the starter library
    - with weights from slope, height and distance to roads, saved as one splat image per tile in the world's
    source folder. Run it on all neighbouring tiles together so their edges match; run it again after editing
    the terrain or roads. Manual overrides: paint the splat image in Texture Paint mode (UV map bobbin_splat; red =
    soil, green = gravel, blue = rock, black = grass); hand-painted splats are kept by later runs"""
    bl_idname = "bobbin.paint_terrain_layers"
    bl_label = "Paint Terrain Layers"
    bl_options = {"REGISTER", "UNDO"}
    texel_m: FloatProperty(name="Splat texel (m)", default=2.0, min=0.25, max=16.0,
                           description="Spacing of the weight samples; smaller = sharper transitions, larger files")
    rock_min: FloatProperty(name="Rock from slope", default=32.0, min=0.0, max=89.0, description="Degrees")
    rock_max: FloatProperty(name="Rock fully at", default=45.0, min=1.0, max=90.0, description="Degrees")
    soil_min: FloatProperty(name="Soil from slope", default=16.0, min=0.0, max=89.0, description="Degrees")
    soil_max: FloatProperty(name="Soil fully at", default=30.0, min=1.0, max=90.0, description="Degrees")
    gravel_reach: FloatProperty(name="Roadside gravel (m)", default=3.0, min=0.0, max=20.0,
                                description="Gravel verge width beyond road surfaces (0 = none)")
    use_rock_height: BoolProperty(name="Rock above height", default=False)
    rock_height: FloatProperty(name="Rock height (m)", default=100.0, description="World height in the scene")
    overwrite_edits: BoolProperty(name="Overwrite hand-painted splats", default=False,
                                  description="Tiles whose splat image was painted by hand since it was generated are "
                                              "skipped unless this is on")
    faces: EnumProperty(name="Faces", default="NATURAL", items=[
        ("NATURAL", "Natural ground", "Faces with no material or grass/soil/gravel/rock/stone (roads, paving and "
                                      "buildings keep theirs)"),
        ("ALL", "All faces", "Every face of the selected tiles")])

    def execute(self, context):
        tiles = [o for o in context.selected_objects if o.type == "MESH"]
        if not tiles:
            self.report({"ERROR"}, "Select the terrain tile mesh(es)")
            return {"CANCELLED"}
        world = properties.world_dir(context)
        engine = properties.engine_dir()
        if not world:
            self.report({"ERROR"}, "Set the world folder first (the splat images are saved under its source/)")
            return {"CANCELLED"}
        shared = [o.name for o in tiles if o.data.users > 1]
        if shared:
            self.report({"ERROR"}, f"{', '.join(shared[:3])}: mesh data is shared; make it single-user first")
            return {"CANCELLED"}
        if self.rock_max <= self.rock_min or self.soil_max <= self.soil_min:
            self.report({"ERROR"}, "Each 'fully at' slope must be greater than its 'from' slope")
            return {"CANCELLED"}
        if context.object and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        names = set(matlib.library_names(engine))
        missing = [n for n in TL.DEFAULT_LAYERS if n not in names]
        if missing:
            self.report({"ERROR"}, f"starter library lacks {', '.join(missing)} (update the engine folder)")
            return {"CANCELLED"}
        rules = {"rock_slope_deg": (self.rock_min, self.rock_max), "soil_slope_deg": (self.soil_min, self.soil_max),
                 "gravel_road_m": (min(0.5, self.gravel_reach), self.gravel_reach),
                 "rock_above_m": self.rock_height if self.use_rock_height else None, "texel_m": self.texel_m}
        heights = TL.HeightField([t for o in tiles for t in _world_triangles(o)])
        road_tris = _road_triangles(set(tiles)) if self.gravel_reach > 0 else []
        roads = TL.RoadDistance(road_tris, reach=self.gravel_reach) if road_tris else None
        folder = Path(world) / "source" / "worldbuilder" / "terrain"
        folder.mkdir(parents=True, exist_ok=True)
        library = matlib.library(engine)
        lines = []
        for obj in tiles:
            mesh = obj.data
            mw = obj.matrix_world
            world_co = [tuple(mw @ v.co) for v in mesh.vertices]
            bounds = TL.tile_bounds(world_co)
            if bounds[2] - bounds[0] < 0.5 or bounds[3] - bounds[1] < 0.5:
                lines.append(f"{obj.name}: skipped (smaller than 0.5 m in plan)")
                continue
            mat = self._material(obj)
            path = folder / f"{mat[S.MATERIAL_ID]}.png"
            if not self.overwrite_edits and hand_painted(mat, path):
                lines.append(f"{obj.name}: splat was painted by hand - kept (tick 'Overwrite hand-painted splats' "
                             "to regenerate it)")
                continue
            w, h, rows = TL.splat(bounds, heights, roads, rules)
            data = TL.png_rgb(w, h, rows)
            path.write_bytes(data)
            self._splat_uvs(mesh, world_co, bounds)
            settings = {"layers": list(TL.DEFAULT_LAYERS),
                        "tile_m": [float(library[n].get("tile_m") or 2.0) for n in TL.DEFAULT_LAYERS],
                        "splat": path.relative_to(Path(world) / "source").as_posix(), "uv_map": S.SPLAT_UV,
                        "size": [w, h], "bounds": list(bounds), "rules": {k: v for k, v in rules.items()},
                        "generated_sha256": hashlib.sha256(data).hexdigest()}
            mat[S.TERRAIN] = json.dumps(settings)
            build_terrain_nodes(mat, TL.DEFAULT_LAYERS, path, (w, h), engine)
            assigned = self._assign(obj, mat)
            cov = TL.coverage(rows)
            lines.append(f"{obj.name}: {w}x{h} splat, {assigned} face(s); grass {cov[0]:.0%} soil {cov[1]:.0%} "
                         f"gravel {cov[2]:.0%} rock {cov[3]:.0%}")
        for line in lines:
            self.report({"INFO"}, line)
        self.report({"INFO"}, f"Painted terrain layers on {len(tiles)} tile(s); publish to see them in the engine")
        return {"FINISHED"}

    @staticmethod
    def _material(obj):
        name = f"{obj.name} Terrain"
        for slot in obj.material_slots:
            if slot.material is not None and slot.material.get(S.TERRAIN):
                return slot.material
        mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        if not S.valid_uuid(mat.get(S.MATERIAL_ID)):
            mat[S.MATERIAL_ID] = S.new_uuid()
        mat.bobbin.library = ""
        return mat

    @staticmethod
    def _splat_uvs(mesh, world_co, bounds):
        layer = mesh.uv_layers.get(S.SPLAT_UV)
        if layer is None:
            if len(mesh.uv_layers) >= 8:
                raise RuntimeError(f"{mesh.name}: 8 UV maps already; remove one")
            render = next((l for l in mesh.uv_layers if l.active_render), None)
            layer = mesh.uv_layers.new(name=S.SPLAT_UV)
            if render is not None:
                render.active_render = True   # other materials keep sampling their map
        uvs = [0.0] * (2 * len(mesh.loops))
        for k, loop in enumerate(mesh.loops):
            x, y, _ = world_co[loop.vertex_index]
            uvs[2 * k], uvs[2 * k + 1] = TL.uv_for(bounds, x, y)
        layer.data.foreach_set("uv", uvs)

    def _assign(self, obj, mat):
        mesh = obj.data
        index = next((i for i, m in enumerate(mesh.materials) if m == mat), None)
        if index is None:
            mesh.materials.append(mat)
            index = len(mesh.materials) - 1
        natural = set()
        for i, m in enumerate(mesh.materials):
            if m is None or m == mat or (m.bobbin.library or S.SUFFIX.sub("", m.name)) in NATURAL:
                natural.add(i)
        count = 0
        for p in mesh.polygons:
            if self.faces == "ALL" or p.material_index in natural or p.material_index >= len(mesh.materials):
                p.material_index = index
                count += 1
        return count


classes = (BOBBIN_OT_paint_terrain_layers,)
