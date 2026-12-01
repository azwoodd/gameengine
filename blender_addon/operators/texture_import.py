# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture folder import dialog (V1.4 Phase T): browse an existing texture folder - DDS, PNG, JPEG, legacy game-style
names - with thumbnails, check or change each file's role, channel, inversion, multiplier and normal convention,
and create materials that publish without renaming or converting the source files.

The rows live on the window manager (bobbin_tex_import) and are drawn by the "Texture Import" panel; the pure logic
is services/texture_import.py. Choices are remembered per folder in the user's Blender config folder."""
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)

from ..services import texture_import as TI
from ..services import texture_naming as TN
from . import material_browser as browser

ROLE_ITEMS = [(r, TN.ROLE_LABELS[r], ("Used by the runtime material" if r in TN.SUPPORTED_ROLES and r != "opacity"
                                      else "Shown and kept, not used by the runtime material"))
              for r in TN.ROLES]
CHANNEL_ITEMS = [("L", "Image", "The whole image (greyscale: its value)"), ("R", "R", "Red channel"),
                 ("G", "G", "Green channel"), ("B", "B", "Blue channel"), ("A", "A", "Alpha channel")]
CONVENTION_ITEMS = [("OPENGL", "OpenGL (+Y)", "Green points up: Blender, glTF and Bobbin Mill"),
                    ("DIRECTX", "DirectX (-Y)", "Green points down: flipped on import (R, 1 - G, B)")]
PROFILE_ITEMS = [("auto", "Auto", "Standard PBR words first, then legacy suffixes"),
                 ("standard", "Standard", "Poly Haven / ambientCG / Quixel role words"),
                 ("legacy", "Legacy", "Game-style names: no suffix or _d = base colour, _n = normal; _s and other "
                                      "ambiguous suffixes are left for you to assign"),
                 ("custom", "Custom", "Your suffix rules first, then the legacy suffixes")]


def mappings_path():
    return Path(bpy.utils.user_resource("CONFIG", path="bobbin_worldbuilder", create=True)) / "texture_mappings.json"


def _changed(self, context):
    context.window_manager.bobbin_tex_import.dirty = True


class BobbinTexRow(bpy.types.PropertyGroup):
    path: StringProperty()
    set_name: StringProperty(name="Set", description="Files with the same set name become one material",
                             update=_changed)
    role: EnumProperty(name="Role", items=ROLE_ITEMS, default="unassigned", update=_changed)
    include: BoolProperty(name="Include", default=True, update=_changed)
    channel: EnumProperty(name="Channel", items=CHANNEL_ITEMS, default="L", update=_changed,
                          description="Which channel holds this map (packed textures: e.g. gloss in alpha)")
    invert: BoolProperty(name="Invert", default=False, update=_changed, description="Use 1 - value")
    scale: FloatProperty(name="Multiplier", default=1.0, min=0.0, max=4.0, update=_changed)
    convention: EnumProperty(name="Normal convention", items=CONVENTION_ITEMS, default="OPENGL", update=_changed)
    layout: EnumProperty(name="Normal channels", default="rgb", update=_changed, items=[
        ("rgb", "RGB", "A full normal map (X, Y, Z in red, green, blue)"),
        ("rg", "RG (BC5)", "Two-channel normal: X in red, Y in green; Z is rebuilt"),
        ("ag", "AG (DXT5nm)", "Two-channel normal: X in alpha, Y in green; Z is rebuilt")])
    fmt: StringProperty()
    width: IntProperty()
    height: IntProperty()
    mips: IntProperty()
    alpha: StringProperty()
    channels: IntProperty()
    note: StringProperty()
    problem: StringProperty()


class BobbinTexImport(bpy.types.PropertyGroup):
    directory: StringProperty(name="Folder", subtype="DIR_PATH")
    profile: EnumProperty(name="Naming", items=PROFILE_ITEMS, default="auto")
    rules: StringProperty(name="Custom rules", default="",
                          description="Suffix rules checked first, e.g. _s=specular; _h=height; _g=gloss")
    recursive: BoolProperty(name="Subfolders", default=False)
    rows: CollectionProperty(type=BobbinTexRow)
    active: IntProperty()
    truncated: BoolProperty()
    dirty: BoolProperty()
    replace: BoolProperty(name="Rebuild existing", default=False,
                          description="Rebuild materials already imported from these sets with the current choices "
                                      "(otherwise they are reused unchanged)")


def rows_as_dicts(state):
    return [{"path": r.path, "name": Path(r.path).name, "set": r.set_name, "role": r.role, "include": r.include,
             "channel": r.channel, "invert": r.invert, "scale": r.scale, "convention": r.convention,
             "layout": r.layout, "channels": r.channels, "alpha": r.alpha, "problem": r.problem, "note": r.note} for r in state.rows]


def fill(state, rows, truncated):
    state.rows.clear()
    for d in rows:
        r = state.rows.add()
        r.path, r.set_name, r.fmt, r.width, r.height = d["path"], d["set"], d["format"], d["width"], d["height"]
        r.mips, r.alpha, r.channels, r.note, r.problem = d["mips"], d["alpha"], d["channels"], d["note"], d["problem"]
        r.role, r.include, r.channel, r.invert = d["role"], d["include"], d["channel"], d["invert"]
        r.scale, r.convention = d["scale"], d["convention"]
        r.layout = d.get("layout", "rgb")
    state.active = 0
    state.truncated = truncated
    state.dirty = False


class BOBBIN_UL_tex_rows(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        name = Path(item.path).name
        thumb = browser._preview_icon("tex:" + item.path, item.path)     # made on first draw only (visible rows)
        row = layout.row(align=True)
        row.prop(item, "include", text="")
        if thumb:
            row.label(text="", icon_value=thumb)
        row.label(text=name, icon="ERROR" if item.problem else "NONE")
        sub = row.row()
        sub.scale_x = 0.55
        sub.label(text=item.fmt.replace("DDS ", ""))
        sub = row.row()
        sub.scale_x = 0.9
        sub.prop(item, "role", text="")

    def filter_items(self, context, data, propname):
        rows = getattr(data, propname)
        flt = [self.bitflag_filter_item] * len(rows)
        if self.filter_name:
            needle = self.filter_name.lower()
            flt = [self.bitflag_filter_item if needle in Path(r.path).name.lower() or needle in r.set_name.lower()
                   else 0 for r in rows]
        return flt, []


class BOBBIN_OT_texture_import_scan(bpy.types.Operator):
    """Choose a texture folder (DDS, PNG, JPEG; legacy game-style names supported) and list its files with their
    suggested roles. Nothing is renamed, converted or written next to your textures"""
    bl_idname = "bobbin.texture_import_scan"
    bl_label = "Open Texture Folder"
    directory: StringProperty(subtype="DIR_PATH")
    rescan: BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        if self.rescan and context.window_manager.bobbin_tex_import.directory:
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        state = context.window_manager.bobbin_tex_import
        folder = state.directory if self.rescan else (self.directory or state.directory)
        if not folder or not Path(bpy.path.abspath(folder)).is_dir():
            self.report({"ERROR"}, f"Not a folder: {folder!r}")
            return {"CANCELLED"}
        folder = str(Path(bpy.path.abspath(folder)).resolve())
        state.directory = folder
        rows, truncated = TI.entries_for(folder, state.profile, TI.parse_rules(state.rules), state.recursive)
        remembered = TI.apply_mappings(rows, TI.load_mappings(mappings_path()), folder)
        fill(state, rows, truncated)
        sets = {r["set"] for r in rows}
        self.report({"INFO"}, f"{len(rows)} texture file(s) in {len(sets)} set(s)"
                    + (f"; {remembered} remembered choice(s) restored" if remembered else "")
                    + (f"; listing stopped at {TI.LIMIT} files" if truncated else ""))
        return {"FINISHED"}


class BOBBIN_OT_texture_import_create(bpy.types.Operator):
    """Create one material per included set from the listed files and their roles. Sets with problems are
    skipped and reported; your choices are remembered for this folder"""
    bl_idname = "bobbin.texture_import_create"
    bl_label = "Create Materials"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        state = context.window_manager.bobbin_tex_import
        rows = rows_as_dicts(state)
        if not rows:
            self.report({"ERROR"}, "Open a texture folder first")
            return {"CANCELLED"}
        made, skipped = create_materials(TI.material_specs(rows), replace=state.replace)
        TI.save_mappings(mappings_path(), rows, state.directory)
        state.dirty = False
        for line in skipped:
            self.report({"WARNING"}, line)
        self.report({"INFO"}, f"{len(made)} material(s): {', '.join(made[:8])}" + ("..." if len(made) > 8 else "")
                    + (f"; {len(skipped)} set(s) skipped" if skipped else ""))
        return {"FINISHED"} if made else {"CANCELLED"}


def create_materials(specs, replace=False):
    """(created or reused material names, skipped messages)."""
    made, skipped = [], []
    for spec in specs:
        if spec["problems"]:
            skipped.append(f"{spec['name']}: " + "; ".join(spec["problems"]))
            continue
        key = f"{spec['folder']}|{spec['name']}"
        mat = next((m for m in bpy.data.materials if m.get(browser.PBR_SOURCE) == key and m.library is None), None)
        if mat is not None and not replace:
            made.append(mat.name)
            continue
        if mat is None:
            mat = bpy.data.materials.new(spec["name"])
            mat[browser.PBR_SOURCE] = key
            mat.bobbin.library = ""
        browser.build_pbr_nodes(mat, spec["files"], flip_green=spec["flip_green"],
                                alpha_from_base=spec["alpha_from_base"],
                                normal_layout=spec.get("normal_layout", "rgb"))
        if spec["alpha_from_base"] and mat.bobbin.alpha == "opaque":
            mat.bobbin.alpha = "mask"            # cut-outs (signs, foliage); change to Blend in the material panel
        mat["bobbin_import_notes"] = "\n".join(spec["notes"])[:4000]
        made.append(mat.name)
    return made, skipped


class BOBBIN_OT_texture_import_select(bpy.types.Operator):
    """Include or exclude every listed file"""
    bl_idname = "bobbin.texture_import_select"
    bl_label = "Include All"
    include: BoolProperty(default=True)

    def execute(self, context):
        for r in context.window_manager.bobbin_tex_import.rows:
            r.include = self.include
        return {"FINISHED"}


class BOBBIN_OT_texture_view_channel(bpy.types.Operator):
    """Show the selected texture in an Image Editor, one channel at a time (R, G, B, A or colour), to see what a
    packed map holds before assigning its role"""
    bl_idname = "bobbin.texture_view_channel"
    bl_label = "View Channel"
    channel: EnumProperty(items=[("COLOR", "RGB", ""), ("RED", "R", ""), ("GREEN", "G", ""), ("BLUE", "B", ""),
                                 ("ALPHA", "A", "")], default="COLOR")

    @classmethod
    def poll(cls, context):
        state = context.window_manager.bobbin_tex_import
        return 0 <= state.active < len(state.rows)

    def execute(self, context):
        state = context.window_manager.bobbin_tex_import
        row = state.rows[state.active]
        image = bpy.data.images.load(row.path, check_existing=True)
        image.colorspace_settings.name = TN.suggested_colorspace(row.role)
        spaces = [a.spaces.active for w in context.window_manager.windows for a in w.screen.areas
                  if a.type == "IMAGE_EDITOR"]
        if not spaces:
            self.report({"WARNING"}, f"Loaded {image.name}: open an Image Editor to view its channels")
            return {"FINISHED"}
        for space in spaces[:1]:
            space.image = image
            space.display_channels = self.channel if self.channel != "COLOR" else "COLOR_ALPHA"
        self.report({"INFO"}, f"{image.name}: {self.channel.lower()} channel")
        return {"FINISHED"}


class BOBBIN_PT_texture_import(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "WorldBuilder"
    bl_label = "Texture Import"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        state = context.window_manager.bobbin_tex_import
        row = layout.row(align=True)
        row.operator("bobbin.texture_import_scan", icon="FILE_FOLDER")
        if state.directory:
            op = row.operator("bobbin.texture_import_scan", text="", icon="FILE_REFRESH")
            op.rescan = True
        row = layout.row(align=True)
        row.prop(state, "profile", text="Naming")
        row.prop(state, "recursive")
        if state.profile == "custom":
            layout.prop(state, "rules")
        if not state.directory:
            layout.label(text="Open a folder of textures (DDS, PNG, JPEG)", icon="INFO")
            return
        layout.label(text=state.directory[-90:], icon="FILE_FOLDER")
        if state.truncated:
            layout.label(text=f"Only the first {TI.LIMIT} files are listed: open a subfolder", icon="ERROR")
        layout.template_list("BOBBIN_UL_tex_rows", "", state, "rows", state, "active", rows=8)
        row = layout.row(align=True)
        row.operator("bobbin.texture_import_select", text="Include all").include = True
        row.operator("bobbin.texture_import_select", text="Exclude all").include = False
        if 0 <= state.active < len(state.rows):
            r = state.rows[state.active]
            box = layout.box()
            box.label(text=Path(r.path).name, icon="IMAGE_DATA")
            facts = [r.fmt]
            if r.width:
                facts.append(f"{r.width}x{r.height}")
                facts.append(f"{r.mips} mip(s)")
            if r.alpha:
                facts.append(f"alpha {r.alpha}")
            facts.append(TN.suggested_colorspace(r.role))
            box.label(text=" | ".join(facts))
            if r.problem:
                box.label(text=r.problem[:110], icon="ERROR")
            if r.note:
                box.label(text=r.note[:110], icon="INFO")
            box.prop(r, "set_name")
            box.prop(r, "role")
            if r.role in TI.SCALAR_ROLES:
                row = box.row(align=True)
                row.prop(r, "channel", expand=True)
                row = box.row(align=True)
                row.prop(r, "invert")
                row.prop(r, "scale")
            if r.role == "normal":
                box.prop(r, "convention", expand=True)
                box.prop(r, "layout", expand=True)
            row = box.row(align=True)
            row.label(text="View:")
            for ch, label in (("COLOR", "RGB"), ("RED", "R"), ("GREEN", "G"), ("BLUE", "B"), ("ALPHA", "A")):
                row.operator("bobbin.texture_view_channel", text=label).channel = ch
        specs = TI.material_specs(rows_as_dicts(state))
        bad = [s for s in specs if s["problems"]]
        layout.label(text=f"{len(specs)} material(s) from included files" + (f", {len(bad)} with problems" if bad
                                                                               else ""))
        for s in bad[:4]:
            layout.label(text=f"{s['name']}: {s['problems'][0]}"[:110], icon="ERROR")
        layout.prop(state, "replace")
        layout.operator("bobbin.texture_import_create", icon="MATERIAL")


classes = (BobbinTexRow, BobbinTexImport, BOBBIN_UL_tex_rows, BOBBIN_OT_texture_import_scan,
           BOBBIN_OT_texture_import_create, BOBBIN_OT_texture_import_select, BOBBIN_OT_texture_view_channel)
panel_classes = (BOBBIN_PT_texture_import,)


def register_props():
    bpy.types.WindowManager.bobbin_tex_import = PointerProperty(type=BobbinTexImport)


def unregister_props():
    if hasattr(bpy.types.WindowManager, "bobbin_tex_import"):
        del bpy.types.WindowManager.bobbin_tex_import
