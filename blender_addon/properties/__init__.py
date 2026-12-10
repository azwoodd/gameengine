# SPDX-License-Identifier: GPL-3.0-or-later
"""Add-on preferences (machine-wide paths) and per-datablock WorldBuilder settings."""
import os
from pathlib import Path
import shutil

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)

ADDON_PACKAGE = __package__.rpartition(".")[0]

SURFACE_ITEMS = [(s, s.replace("_", " ").title(), "") for s in
                 ("default", "asphalt", "concrete", "cobble", "grass", "soil", "wood", "metal", "brick", "glass",
                  "stone", "water_edge")]


def _abs(value):
    value = (value or "").strip()
    if not value:
        return ""
    return str(Path(bpy.path.abspath(value)).resolve()) if value.startswith("//") else str(Path(value).expanduser())


class BobbinPreferences(bpy.types.AddonPreferences):
    bl_idname = ADDON_PACKAGE

    engine_dir: StringProperty(
        name="Engine location", subtype="DIR_PATH",
        description="Folder containing tools/assetc/revision.py, geo_worker/ and the runtime (bin/ or build/)")
    gis_python: StringProperty(
        name="GIS Python", subtype="FILE_PATH",
        description="External Python with numpy + shapely for geo_worker (not Blender's Python)")
    tools_dir: StringProperty(
        name="Native tools (optional)", subtype="DIR_PATH",
        description="Override for bobbin_meshtool/bobbin_texc; default BOBBIN_TOOLS_DIR, engine/build/tools, engine/tools/bin")
    infra_library: StringProperty(
        name="Infrastructure library", subtype="DIR_PATH", default="",
        description="Folder of your infrastructure kit (.blend files + infrastructure_library.json); empty = the "
                    "folder of the current .blend")
    cache_dir: StringProperty(
        name="Compile cache (optional)", subtype="DIR_PATH",
        description="assetc compile cache; default BOBBIN_ASSET_CACHE or <engine>/build/assetc-cache")
    ack_timeout: FloatProperty(name="Runtime ack timeout (s)", default=30.0, min=1.0, max=3600.0)
    offline: BoolProperty(name="Generate offline", default=True,
                          description="Pass --offline to geo_worker (use only the verified local cache)")
    runtime_args: StringProperty(name="Runtime arguments", default="",
                                 description="Extra command-line arguments for Launch Engine, e.g. --headless")
    traffic: IntProperty(name="Traffic cars", default=10, min=0, max=64,
                         description="Ambient AI cars driving the roads built with Road From Curve (0 = none)")
    pedestrians: IntProperty(name="Pedestrians", default=12, min=0, max=128,
                             description="Ambient people walking the pavements of the roads (0 = none)")
    texture_libraries: StringProperty(
        name="Texture libraries", default="",
        description="Folders of your own PBR texture sets for the Material Browser (separate several with ;)")

    def draw(self, context):
        layout = self.layout
        for name in ("engine_dir", "gis_python", "tools_dir", "cache_dir", "ack_timeout", "offline", "runtime_args", "traffic",
                     "pedestrians", "texture_libraries", "infra_library"):
            layout.prop(self, name)
        layout.operator("bobbin.check_project", icon="CHECKMARK")


class _EnvPreferences:
    """Used when the module is registered outside Blender's add-on system (tests/blender_smoke.py)."""
    tools_dir = cache_dir = runtime_args = texture_libraries = infra_library = ""
    traffic = 0
    pedestrians = 0
    ack_timeout = 30.0
    offline = True

    @property
    def engine_dir(self):
        return os.environ.get("BOBBIN_ENGINE_DIR", "")

    @property
    def gis_python(self):
        return os.environ.get("BOBBIN_GIS_PYTHON", "")


def prefs():
    addon = bpy.context.preferences.addons.get(ADDON_PACKAGE)
    return addon.preferences if addon is not None and addon.preferences is not None else _EnvPreferences()


def engine_dir():
    return _abs(prefs().engine_dir)


def gis_python():
    value = (prefs().gis_python or "").strip()
    if value and not os.sep in value and not (os.altsep and os.altsep in value):
        return shutil.which(value) or value
    return _abs(value)


def world_dir(context=None):
    scene = (context or bpy.context).scene
    return _abs(scene.bobbin_world.world_dir) if scene is not None else ""


class BobbinTombstone(bpy.types.PropertyGroup):
    target: StringProperty(name="ID")
    kind: StringProperty(name="Kind", default="placement", description="placement or feature:<list>")
    label: StringProperty(name="Name")


class BobbinWorldSettings(bpy.types.PropertyGroup):
    world_dir: StringProperty(name="World project", subtype="DIR_PATH",
                              description="Folder containing world.json, source/ and store/")
    chunk_i: IntProperty(name="I", description="Chunk column (east)")
    chunk_j: IntProperty(name="J", description="Chunk row (north)")
    publish_collection: PointerProperty(name="Collection", type=bpy.types.Collection,
                                        description="Collection published by Publish Collection")
    publish_mode: EnumProperty(name="Mode", default="AUTO", items=[
        ("AUTO", "Auto", "Delta of the changes when WorldBuilder knows the active revision, else full snapshot"),
        ("DELTA", "Delta", "Transaction packet with only the changes against the active revision"),
        ("FULL", "Full snapshot", "Version-2 source manifest: base manifest plus the whole scene")])
    wait_for_ack: BoolProperty(name="Wait for runtime ack", default=True)
    deletions: CollectionProperty(type=BobbinTombstone)
    show_all_revisions: BoolProperty(name="Show revisions off the active chain", default=False)
    # V1.4 chunk manager (brief §10-§12)
    chunk_selection: StringProperty(name="Selected chunks", default="",
                                    description="Chunks selected in the chunk manager: 'i,j;i,j'")
    generation_mode: EnumProperty(name="Mode", default="full", items=[
        ("full", "Full procedural", "Detailed procedural buildings, roads, bridges, trees (V1.3 output)"),
        ("blockout", "Volumetric blockout", "Simple building volumes and road ribbons, plus reference lines"),
        ("reference", "Reference layout", "Terrain plus reference lines: road/rail centrelines, footprints, water "
                                          "edges, bridges and tunnels"),
        ("terrain", "Terrain only", "Measured bare-earth terrain (and water surfaces)")])
    range_i0: IntProperty(name="I from", default=0)
    range_j0: IntProperty(name="J from", default=0)
    range_i1: IntProperty(name="I to", default=0)
    range_j1: IntProperty(name="J to", default=0)
    overview_step: FloatProperty(name="Overview grid (m)", default=10.0, min=2.0, max=50.0)


class BobbinObjectSettings(bpy.types.PropertyGroup):
    role: EnumProperty(name="Role", default="NONE", items=[
        ("NONE", "Placement / none", "Mesh placement or non-world object"),
        ("ROOM", "Room volume", "Interior room bounds (box)"),
        ("PORTAL", "Portal", "Interior portal opening (planar polygon)"),
        ("HINGE", "Door hinge", "Hinge position of a door"),
        ("SPAWN", "Spawn", "Player spawn (yaw from the object's +Y axis)"),
        ("WATER", "Water body", "Flat mesh sheet: its outline and height are the water surface; swimmable"),
        ("WATER_EXIT", "Water exit", "Empty on a bank where a swimmer climbs out (child of the water body)"),
        ("VEHICLE", "Vehicle spawn", "Drivable vehicle (definition file; heading from the object's +Y axis)"),
        ("VEHICLE_BODY", "Vehicle body", "Visual body mesh of the parent vehicle (its bounds give the collision box)"),
        ("VEHICLE_WHEEL", "Vehicle wheel", "Wheel mesh of the parent vehicle: origin at the wheel centre, axle along X"),
        ("VEHICLE_SEAT", "Vehicle driver seat", "Driver's hip point (the seated pelvis goes here)"),
        ("VEHICLE_EXIT", "Vehicle exit", "Where the driver stands after getting out (on the ground beside a door)"),
        ("VEHICLE_COM", "Vehicle centre of mass", "Centre of mass of the parent vehicle"),
        ("REFERENCE", "Reference (not published)",
         "V1.4: overview meshes and reference lines - shown for authoring, never published")])
    animation_source: PointerProperty(name="Animation source", type=bpy.types.Object,
                                      poll=lambda self, obj: obj.type == "ARMATURE",
                                      description="Standard rig whose actions this character plays (retargeted to this "
                                                  "character's proportions); empty = this armature's own actions")
    vehicle_drive: EnumProperty(name="Drive", default="FWD", items=[
        ("FWD", "Front-wheel drive", ""), ("RWD", "Rear-wheel drive", ""), ("AWD", "All-wheel drive", "")])
    water_depth: FloatProperty(name="Depth", default=1.8, min=0.05, max=1000.0, unit="LENGTH",
                               description="Depth below the surface (the swimmable volume's bottom)")
    vehicle_definition: StringProperty(name="Definition", default="hatchback",
                                       description="Vehicle definition JSON: a name in the engine's data/vehicles, "
                                                   "a path relative to the world's source/ folder, or any file "
                                                   "(copied into source/vehicles/ on publish)")
    interior_shell: PointerProperty(name="Shell", type=bpy.types.Object,
                                    description="Mesh placement whose local frame holds this room/portal")
    room_a: PointerProperty(name="Room A", type=bpy.types.Object)
    room_b: PointerProperty(name="Room B", type=bpy.types.Object)
    a_outside: BoolProperty(name="A is outside", default=False)
    b_outside: BoolProperty(name="B is outside", default=False)
    see: BoolProperty(name="See through", default=True)
    walk: BoolProperty(name="Walk through", default=True)
    is_door: BoolProperty(name="Door", default=False)
    hinge: PointerProperty(name="Hinge", type=bpy.types.Object)
    door_portal: PointerProperty(name="Portal", type=bpy.types.Object)
    open_deg: FloatProperty(name="Open angle", default=90.0, min=-180.0, max=180.0)
    door_open: BoolProperty(name="Starts open", default=False)


class BobbinAssetSettings(bpy.types.PropertyGroup):
    collision: EnumProperty(name="Collision", default="mesh", items=[
        ("mesh", "Mesh", "Triangle mesh collision"), ("convex", "Convex", "Convex hull"),
        ("box", "Box", "Bounding box"), ("none", "None", "No collision")])
    lod_enabled: BoolProperty(name="LODs", default=False)
    lod_ratios: StringProperty(name="Ratios", default="0.5, 0.25",
                               description="Comma-separated target index fractions, strictly decreasing in (0, 1), at most 7")
    lod_max_error: FloatProperty(name="Max error", default=0.02, min=0.0, max=1.0, precision=4,
                                 description="Simplification bound relative to the mesh extent")
    cast_shadow: BoolProperty(name="Cast shadow", default=True)
    streaming: EnumProperty(name="Streaming", default="cell", items=[
        ("cell", "Cell", "Streams with its owner cell"), ("always", "Always", "Always resident")])


WINDOW_TYPE_ITEMS = [  # V1.5 native Window material interiors (engine shader types)
    ("residential", "Residential mix", "Living rooms, bedrooms and kitchens, by window"),
    ("living", "Living room", ""), ("bedroom", "Bedroom", ""), ("kitchen", "Kitchen", ""),
    ("office", "Office", ""), ("shop", "Shop", "Lit by day as well"), ("cafe", "Cafe", "Lit by day as well"),
    ("commercial", "Commercial mix", "Offices, shops and cafes, by window")]


class BobbinMaterialSettings(bpy.types.PropertyGroup):
    library: StringProperty(name="Library material",
                            description="Starter library material name; empty = custom PBR texture set")
    surface: EnumProperty(name="Surface", items=SURFACE_ITEMS, default="default")
    alpha: EnumProperty(name="Alpha", default="opaque", items=[
        ("opaque", "Opaque", ""), ("mask", "Mask", ""), ("blend", "Blend", "")])
    alpha_cutoff: FloatProperty(name="Alpha cutoff", default=0.5, min=0.0, max=1.0)
    max_size: IntProperty(name="Max texture size", default=1024, min=4, max=4096)
    tile_size: FloatProperty(name="Texture size (m)", default=0.0, min=0.0, max=1000.0, precision=3,
                             description="Metres one repeat of this material's texture covers, for Fit Real-World UVs "
                                         "(0 = the library's measured size, else 1 m)")
    # V1.4 Phase T.7: procedural world-space surface variation (runtime shader; deterministic, seamless across chunks)
    var_macro: FloatProperty(name="Macro variation", default=0.0, min=0.0, max=1.0,
                             description="Broad patches of colour and roughness (repairs, binder and aggregate "
                                         "differences); 0 = off")
    var_wear: FloatProperty(name="Wear", default=0.0, min=0.0, max=1.0,
                            description="Polished, lighter worn patches")
    var_damp: FloatProperty(name="Dampness", default=0.0, min=0.0, max=1.0,
                            description="Darker, glossy damp patches where water lies")
    var_detail: FloatProperty(name="Detail normal", default=0.0, min=0.0, max=1.0,
                              description="Fine procedural bumps (about 6 cm) on top of the normal map")
    var_scale: FloatProperty(name="Patch size (m)", default=12.0, min=0.5, max=500.0,
                             description="Typical size of the macro patches in metres")
    var_seed: IntProperty(name="Seed", default=0, min=0, max=65535,
                          description="Different seeds give different (but repeatable) patterns")
    # V1.5 native Window material: interior mapping in the engine (rooms seen behind flat window faces)
    window: BoolProperty(name="Window (interior mapping)", default=False,
                         description="In the engine this material shows rooms behind the glass (ray-box interior "
                                     "mapping), with glass tint and sky reflection; Base Color is the glass tint")
    window_type: EnumProperty(name="Interior", default="residential", items=WINDOW_TYPE_ITEMS)
    window_depth: FloatProperty(name="Room depth (m)", default=4.5, min=1.0, max=20.0)
    window_width: FloatProperty(name="Room width (m)", default=3.6, min=1.0, max=20.0,
                                description="With UV mapping: the size one 0..1 UV square stands for")
    window_height: FloatProperty(name="Room height (m)", default=2.8, min=2.0, max=8.0)
    window_lit: FloatProperty(name="Lit at night", default=0.55, min=0.0, max=1.0,
                              description="Fraction of rooms with their lights on at night")
    window_seed: IntProperty(name="Room seed", default=0, min=0, max=65535)
    window_mapping: EnumProperty(name="Rooms from", default="uv", items=[
        ("uv", "UV squares", "Each 0..1 UV square of a window face is one room (map each pane to 0..1)"),
        ("world", "World grid", "Rooms tile the facade every room width/height (any UVs)")])
    window_picture: BoolProperty(name="Picture inside", default=False,
                                 description="Show the Base Color image on a half-sphere behind the glass instead of "
                                             "rooms drawn by the engine")
    window_projection: EnumProperty(name="Picture is", default="dome", items=[
        ("dome", "Fisheye art", "Made from the template in the add-on's textures/window folder"),
        ("flat", "Ordinary picture", "A normal photo or drawing")])
    window_columns: IntProperty(name="Pictures across", default=1, min=1, max=8)
    window_rows: IntProperty(name="Pictures down", default=1, min=1, max=8)
    window_curve: FloatProperty(name="Dome depth", default=0.6, min=0.1, max=1.5,
                                description="How far back the half-sphere goes, relative to half the window")


classes = (BobbinPreferences, BobbinTombstone, BobbinWorldSettings, BobbinObjectSettings, BobbinAssetSettings,
           BobbinMaterialSettings)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.bobbin_world = PointerProperty(type=BobbinWorldSettings)
    bpy.types.Object.bobbin = PointerProperty(type=BobbinObjectSettings)
    bpy.types.Mesh.bobbin = PointerProperty(type=BobbinAssetSettings)
    bpy.types.Material.bobbin = PointerProperty(type=BobbinMaterialSettings)


def unregister():
    for owner, name in ((bpy.types.Material, "bobbin"), (bpy.types.Mesh, "bobbin"), (bpy.types.Object, "bobbin"),
                        (bpy.types.Scene, "bobbin_world")):
        if hasattr(owner, name):
            delattr(owner, name)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
