# SPDX-License-Identifier: GPL-3.0-or-later
"""Atlas / trim-sheet regions (V1.4 Phase T.5): define rectangles of a material's texture (stored on the material,
shared by all of its maps) and map selected faces into one, with padding, rotation and mirroring. The region maths
is services/atlas.py; this module is the Blender side (Edit Mode UVs through bmesh)."""
import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from ..services import atlas as A


def active_material(context):
    obj = context.object
    return obj.active_material if obj is not None and obj.type == "MESH" else None


def regions(mat):
    return A.load(mat.get(A.KEY, "[]")) if mat is not None else []


def save(mat, regs):
    problems, _ = A.validate(regs)
    if problems:
        raise ValueError("; ".join(problems))
    mat[A.KEY] = A.dump(regs)


def texture_size(mat):
    """Pixel size of the material's base colour image (else its largest image); (1024, 1024) when none."""
    best, base = None, None
    if mat is not None and mat.node_tree is not None:
        for node in mat.node_tree.nodes:
            img = getattr(node, "image", None) if node.type == "TEX_IMAGE" else None
            if img is None or not img.size[0]:
                continue
            if any(l.to_socket.name == "Base Color" for o in node.outputs for l in o.links):
                base = img
            if best is None or img.size[0] * img.size[1] > best.size[0] * best.size[1]:
                best = img
    img = base or best
    return (int(img.size[0]), int(img.size[1])) if img is not None else (1024, 1024)


def _region_items(self, context):
    regs = regions(active_material(context))
    _region_items.cache = [(r["name"], r["name"], f"u {r['u0']:.3f}-{r['u1']:.3f}, v {r['v0']:.3f}-{r['v1']:.3f}"
                            + (" (tiles along U)" if r.get("tile_u") else "") + (" (tiles along V)" if r.get("tile_v")
                                                                                 else ""))
                           for r in regs] or [("", "(no regions)", "")]
    return _region_items.cache


class BobbinAtlas(bpy.types.PropertyGroup):
    region: EnumProperty(name="Region", items=_region_items)
    name: StringProperty(name="Name", default="region")
    x: IntProperty(name="X", min=0, default=0, description="Left edge in pixels")
    y: IntProperty(name="Y", min=0, default=0, description="Top edge in pixels (from the top of the image)")
    w: IntProperty(name="Width", min=1, default=256)
    h: IntProperty(name="Height", min=1, default=256)
    cols: IntProperty(name="Columns", min=1, max=64, default=4)
    rows: IntProperty(name="Rows", min=1, max=64, default=4)
    strips: StringProperty(name="Strip heights (px)", default="64, 128, 64",
                           description="Trim-sheet strips from the top, full width, tiling along U")
    padding: IntProperty(name="Padding (px)", min=0, max=256, default=4,
                         description="Inset on each side so mip levels do not bleed neighbouring regions in "
                                     "(4 px keeps 3 mip levels clean)")
    rotation: EnumProperty(name="Rotation", default="0", items=[("0", "0", ""), ("90", "90", ""), ("180", "180", ""),
                                                                 ("270", "270", "")])
    mirror_u: BoolProperty(name="Mirror U")
    mirror_v: BoolProperty(name="Mirror V")
    keep_aspect: BoolProperty(name="Keep proportions", default=True,
                              description="Fit the selection without stretching (centred in the region)")


class _MaterialOp:
    @classmethod
    def poll(cls, context):
        return active_material(context) is not None

    def store(self, mat, new, replace_prefix=None):
        regs = [r for r in regions(mat) if not (replace_prefix and r["name"].startswith(replace_prefix))]
        names = {r["name"] for r in new}
        regs = [r for r in regs if r["name"] not in names] + new
        try:
            save(mat, regs)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{mat.name}: {len(regs)} region(s)")
        return {"FINISHED"}


class BOBBIN_OT_atlas_add_region(_MaterialOp, bpy.types.Operator):
    """Add (or replace) a named region from a pixel rectangle of the material's texture (x, y from the top-left)"""
    bl_idname = "bobbin.atlas_add_region"
    bl_label = "Add Region"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.window_manager.bobbin_atlas
        mat = active_material(context)
        w, h = texture_size(mat)
        try:
            r = A.pixel_region(s.name.strip(), s.x, s.y, s.w, s.h, w, h)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return self.store(mat, [r])


class BOBBIN_OT_atlas_add_grid(_MaterialOp, bpy.types.Operator):
    """Replace the material's grid regions with columns x rows equal cells (cell_<row>_<col>, row 0 at the top)"""
    bl_idname = "bobbin.atlas_add_grid"
    bl_label = "Add Grid"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.window_manager.bobbin_atlas
        return self.store(active_material(context), A.grid_regions(s.cols, s.rows), replace_prefix="cell_")


class BOBBIN_OT_atlas_add_strips(_MaterialOp, bpy.types.Operator):
    """Replace the material's trim strips with full-width strips of the given pixel heights (top to bottom); faces
    mapped to a strip keep their length along U, so the trim repeats along kerbs, copings and mouldings"""
    bl_idname = "bobbin.atlas_add_strips"
    bl_label = "Add Trim Strips"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.window_manager.bobbin_atlas
        mat = active_material(context)
        try:
            heights = [int(t) for t in s.strips.replace(";", ",").split(",") if t.strip()]
            strips = A.strip_regions(heights, texture_size(mat)[1])
        except ValueError as error:
            self.report({"ERROR"}, f"Strip heights: {error}")
            return {"CANCELLED"}
        return self.store(mat, strips, replace_prefix="trim_")


def _selected_uvs(context):
    """[(object, bmesh, uv layer, [loops])] of the selected faces in Edit Mode."""
    out = []
    for obj in context.objects_in_mode_unique_data or []:
        if obj.type != "MESH":
            continue
        bm = bmesh.from_edit_mesh(obj.data)
        uv = bm.loops.layers.uv.active
        if uv is None:
            continue
        loops = [l for f in bm.faces if f.select for l in f.loops]
        if loops:
            out.append((obj, bm, uv, loops))
    return out


class BOBBIN_OT_atlas_region_from_uvs(_MaterialOp, bpy.types.Operator):
    """Add a region covering the selected faces' current UVs: place a face over the area in the UV Editor, then
    use this to name it"""
    bl_idname = "bobbin.atlas_region_from_uvs"
    bl_label = "Region from UV Selection"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and active_material(context) is not None

    def execute(self, context):
        pts = [tuple(l[uv].uv) for _, _, uv, loops in _selected_uvs(context) for l in loops]
        try:
            r = A.region_from_uvs(context.window_manager.bobbin_atlas.name.strip(), pts)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return self.store(active_material(context), [r])


class BOBBIN_OT_atlas_remove_region(_MaterialOp, bpy.types.Operator):
    """Remove the chosen region from the material (faces keep their UVs)"""
    bl_idname = "bobbin.atlas_remove_region"
    bl_label = "Remove Region"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mat = active_material(context)
        name = context.window_manager.bobbin_atlas.region
        regs = [r for r in regions(mat) if r["name"] != name]
        save(mat, regs)
        self.report({"INFO"}, f"Removed {name}")
        return {"FINISHED"}


class BOBBIN_OT_atlas_assign(_MaterialOp, bpy.types.Operator):
    """Map the selected faces into the chosen region of the active material (Edit Mode): their UVs are fitted into
    the region with the padding, rotation and mirroring set below, and the faces get the active material. Every map
    of the material (base, normal, ORM) shares the region"""
    bl_idname = "bobbin.atlas_assign"
    bl_label = "Assign Region to Faces"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and active_material(context) is not None

    def execute(self, context):
        s = context.window_manager.bobbin_atlas
        mat = active_material(context)
        region = next((r for r in regions(mat) if r["name"] == s.region), None)
        if region is None:
            self.report({"ERROR"}, f"{mat.name} has no region {s.region!r}: add one first")
            return {"CANCELLED"}
        groups = _selected_uvs(context)
        if not groups:
            self.report({"ERROR"}, "Select faces (with a UV map) in Edit Mode")
            return {"CANCELLED"}
        pts = [tuple(l[uv].uv) for _, _, uv, loops in groups for l in loops]
        try:
            new = A.remap(pts, region, s.padding, texture_size(mat), int(s.rotation), s.mirror_u, s.mirror_v,
                          s.keep_aspect)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        i = 0
        faces = 0
        for obj, bm, uv, loops in groups:
            slot = next((k for k, m in enumerate(obj.data.materials) if m == mat), None)
            if slot is None:
                obj.data.materials.append(mat)
                slot = len(obj.data.materials) - 1
            for l in loops:
                l[uv].uv = new[i]
                l.face.material_index = slot
                i += 1
            faces += len({l.face.index for l in loops})
            bmesh.update_edit_mesh(obj.data)
        self.report({"INFO"}, f"{faces} face(s) mapped to {mat.name} / {region['name']}")
        return {"FINISHED"}


class BOBBIN_PT_atlas(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "WorldBuilder"
    bl_label = "Atlas Regions"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        s = context.window_manager.bobbin_atlas
        mat = active_material(context)
        if mat is None:
            layout.label(text="Select a mesh with a material", icon="INFO")
            return
        w, h = texture_size(mat)
        regs = regions(mat)
        layout.label(text=f"{mat.name}: {len(regs)} region(s), texture {w}x{h}", icon="MATERIAL")
        row = layout.row(align=True)
        row.prop(s, "region", text="")
        row.operator("bobbin.atlas_remove_region", text="", icon="X")
        col = layout.column(align=True)
        col.prop(s, "padding")
        row = col.row(align=True)
        row.prop(s, "rotation", expand=True)
        row = col.row(align=True)
        row.prop(s, "mirror_u", toggle=True)
        row.prop(s, "mirror_v", toggle=True)
        col.prop(s, "keep_aspect")
        layout.operator("bobbin.atlas_assign", icon="UV")
        box = layout.box()
        box.label(text="Define regions")
        box.prop(s, "name")
        row = box.row(align=True)
        row.prop(s, "x")
        row.prop(s, "y")
        row = box.row(align=True)
        row.prop(s, "w")
        row.prop(s, "h")
        row = box.row(align=True)
        row.operator("bobbin.atlas_add_region", icon="ADD")
        row.operator("bobbin.atlas_region_from_uvs", icon="UV_FACESEL")
        row = box.row(align=True)
        row.prop(s, "cols")
        row.prop(s, "rows")
        box.operator("bobbin.atlas_add_grid", icon="MESH_GRID")
        box.prop(s, "strips")
        box.operator("bobbin.atlas_add_strips", icon="ALIGN_JUSTIFY")


classes = (BobbinAtlas, BOBBIN_OT_atlas_add_region, BOBBIN_OT_atlas_add_grid, BOBBIN_OT_atlas_add_strips,
           BOBBIN_OT_atlas_region_from_uvs, BOBBIN_OT_atlas_remove_region, BOBBIN_OT_atlas_assign)
panel_classes = (BOBBIN_PT_atlas,)


def register_props():
    bpy.types.WindowManager.bobbin_atlas = PointerProperty(type=BobbinAtlas)


def unregister_props():
    if hasattr(bpy.types.WindowManager, "bobbin_atlas"):
        del bpy.types.WindowManager.bobbin_atlas
