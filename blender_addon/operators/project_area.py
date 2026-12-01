# SPDX-License-Identifier: GPL-3.0-or-later
"""Choosing a geographic project's area (V1.4 brief §9): location from coordinates, an OS grid reference or
(optionally) an online place search; the area around it; live estimates (chunks, area, vertices, disk, memory,
time); what the local cache already covers; an optional map page to draw the area; then New Geographic Project.

Nothing here needs the network except two explicit buttons: Search Online (OpenStreetMap Nominatim, one request
per click, results © OpenStreetMap contributors) and Open Map (the page loads OpenStreetMap tiles in the browser).
"""
import importlib.util
import json
import os
from pathlib import Path
import urllib.parse
import urllib.request

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from .. import properties
from ..services import geocoords as GC
from ..services import geo_project as G
from ..services import map_page

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "BobbinMill-WorldBuilder/1.4 (geographic project area search)"


class BobbinProjectArea(bpy.types.PropertyGroup):
    location: StringProperty(name="Location", default="SJ 8325 9762",
                             description="Latitude, longitude (53.4757, -2.2549), easting northing (383250 397625) "
                                         "or an OS grid reference (SJ 8325 9762)")
    width_m: FloatProperty(name="Width (m)", default=500.0, min=50.0, max=5000.0)
    height_m: FloatProperty(name="Height (m)", default=250.0, min=50.0, max=5000.0)
    min_e: FloatProperty(name="Min E", default=383000.0, precision=0)
    min_n: FloatProperty(name="Min N", default=397500.0, precision=0)
    max_e: FloatProperty(name="Max E", default=383500.0, precision=0)
    max_n: FloatProperty(name="Max N", default=397750.0, precision=0)
    chunk_m: IntProperty(name="Chunk (m)", default=250, min=50, max=2000)
    mode: EnumProperty(name="Estimate for", default="full", items=[
        ("full", "Full procedural", ""), ("blockout", "Blockout", ""), ("reference", "Reference", ""),
        ("terrain", "Terrain only", "")])
    search_results: StringProperty(default="[]", options={"SKIP_SAVE"})
    found: StringProperty(default="", options={"SKIP_SAVE"})


def area(context):
    return context.window_manager.bobbin_project_area


def _geocache():
    engine = properties.engine_dir()
    path = Path(engine or ".") / "geo_worker" / "geocache.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("wb_geocache_probe", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_AVAILABILITY = {}


def availability(a):
    """Lines describing what the local cache already holds for the area (no network). Cached per area: the check
    verifies extract digests, too slow for every panel redraw."""
    key = (round(a.min_e), round(a.min_n), round(a.max_e), round(a.max_n), properties.engine_dir(),
           getattr(properties.prefs(), "cache_dir", ""))
    if key not in _AVAILABILITY:
        if len(_AVAILABILITY) > 64:
            _AVAILABILITY.clear()
        _AVAILABILITY[key] = _availability(a)
    return _AVAILABILITY[key]


def _availability(a):
    gc = _geocache()
    if gc is None:
        return ["cache: engine geo_worker not found (set the engine location)"]
    cache = Path(properties.prefs().cache_dir or "") if getattr(properties.prefs(), "cache_dir", "") else gc.CACHE
    box = GC.acquisition_box(a.min_e, a.min_n, a.max_e, a.max_n, a.chunk_m)   # what Acquire would request
    lines = []
    index_path = Path(cache) / "ea" / "index.json"
    if index_path.is_file():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
            problems = gc.raster_covers(index, box)
            lines.append("EA LiDAR: cached for this area" if not problems else
                         "EA LiDAR: partly or not cached - Acquire downloads the missing tiles")
        except (OSError, ValueError):
            lines.append("EA LiDAR: cache index unreadable")
    else:
        lines.append("EA LiDAR: nothing cached yet - Acquire downloads it")
    # Helmert here vs pyproj in the worker: a few metres apart, so shrink the box slightly (~5 m) before
    # asking whether a cached extract covers it
    bbox = GC.wgs84_bbox(box)
    bbox = [bbox[0] + 7e-5, bbox[1] + 5e-5, bbox[2] - 7e-5, bbox[3] - 5e-5]
    root = Path(cache) / "overture" / G.OVERTURE_RELEASE
    if root.is_dir():
        have = [d.name for d in sorted(root.iterdir()) if d.is_dir() and gc.find_extract(d, bbox)]
        lines.append(f"Overture {G.OVERTURE_RELEASE}: {len(have)} dataset extract(s) cover the area"
                     if have else f"Overture {G.OVERTURE_RELEASE}: not cached for this area - Acquire downloads it")
    else:
        lines.append("Overture: nothing cached yet - Acquire downloads it")
    return lines


class BOBBIN_OT_area_find(bpy.types.Operator):
    """Centre the area on the location (coordinates or OS grid reference; works offline)"""
    bl_idname = "bobbin.area_find"
    bl_label = "Centre Area Here"

    def execute(self, context):
        a = area(context)
        hit = GC.parse_location(a.location)
        if hit is None:
            self.report({"ERROR"}, "Enter latitude, longitude / easting northing / an OS grid reference, or use "
                                   "Search Online for a place name")
            return {"CANCELLED"}
        e, n, how = hit
        set_around(a, e, n)
        lat, lon = GC.bng_to_latlon(e, n)
        a.found = f"{how}: E {e:.0f} N {n:.0f} ({lat:.5f}, {lon:.5f}, {GC.grid_ref(e, n, 8)})"
        return {"FINISHED"}


def set_around(a, e, n):
    a.min_e, a.max_e = e - a.width_m / 2, e + a.width_m / 2
    a.min_n, a.max_n = n - a.height_m / 2, n + a.height_m / 2


class BOBBIN_OT_area_search(bpy.types.Operator):
    """Search OpenStreetMap Nominatim for the place name (one online request; results © OpenStreetMap
    contributors). Optional - coordinates and grid references work offline"""
    bl_idname = "bobbin.area_search"
    bl_label = "Search Online"

    def execute(self, context):
        a = area(context)
        query = (a.location or "").strip()
        if not query:
            self.report({"ERROR"}, "Type a place name in Location")
            return {"CANCELLED"}
        url = NOMINATIM + "?" + urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 5,
                                                        "countrycodes": "gb"})
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                results = GC.parse_nominatim(resp.read().decode("utf-8"))
        except (OSError, ValueError) as error:
            self.report({"ERROR"}, f"Online search failed ({error}); enter coordinates or a grid reference instead")
            return {"CANCELLED"}
        if not results:
            self.report({"WARNING"}, f"No place found for {query!r}")
            return {"CANCELLED"}
        a.search_results = json.dumps(results)
        label, lat, lon = results[0]
        e, n = GC.latlon_to_bng(lat, lon)
        set_around(a, e, n)
        a.found = f"{label} (OpenStreetMap)"
        self.report({"INFO"}, f"{label[:80]} - {len(results)} result(s)")
        return {"FINISHED"}


class BOBBIN_OT_area_open_map(bpy.types.Operator):
    """Open a map page in your browser showing the area and its chunk grid; click two corners there to draw a new
    area, copy the bounds and use Paste Area. The page loads OpenStreetMap tiles (internet needed)"""
    bl_idname = "bobbin.area_open_map"
    bl_label = "Open Map"

    def execute(self, context):
        a = area(context)
        folder = Path(bpy.utils.user_resource("CONFIG", path="bobbin_worldbuilder", create=True))
        path = folder / "area_picker.html"
        path.write_text(map_page.page((a.min_e, a.min_n, a.max_e, a.max_n), a.chunk_m), encoding="utf-8",
                        newline="\n")
        bpy.ops.wm.url_open(url=path.resolve().as_uri())
        self.report({"INFO"}, f"Map page opened ({path})")
        return {"FINISHED"}


class BOBBIN_OT_area_paste(bpy.types.Operator):
    """Use bounds copied from the map page (E N E N) as the area"""
    bl_idname = "bobbin.area_paste"
    bl_label = "Paste Area"

    def execute(self, context):
        b = map_page.parse_bounds(context.window_manager.clipboard)
        if b is None:
            self.report({"ERROR"}, "The clipboard holds no 'E N E N' bounds (use Copy on the map page)")
            return {"CANCELLED"}
        a = area(context)
        a.min_e, a.min_n, a.max_e, a.max_n = b
        a.width_m, a.height_m = b[2] - b[0], b[3] - b[1]
        return {"FINISHED"}


class BOBBIN_OT_area_create(bpy.types.Operator):
    """Create the geographic project for this area (choose an empty folder next)"""
    bl_idname = "bobbin.area_create"
    bl_label = "Create Project..."

    def execute(self, context):
        a = area(context)
        try:
            G.plan_area(a.min_e, a.min_n, a.max_e, a.max_n, a.chunk_m, 125 if a.chunk_m % 125 == 0 else a.chunk_m)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return bpy.ops.bobbin.new_geo_project("INVOKE_DEFAULT", min_e=a.min_e, min_n=a.min_n, max_e=a.max_e,
                                              max_n=a.max_n, chunk_m=a.chunk_m,
                                              cell_m=125 if a.chunk_m % 125 == 0 else a.chunk_m)


def draw_area(layout, context):
    a = area(context)
    box = layout.box()
    box.label(text="Project area", icon="WORLD")
    row = box.row(align=True)
    row.prop(a, "location", text="")
    row.operator("bobbin.area_find", text="", icon="PIVOT_CURSOR")
    row.operator("bobbin.area_search", text="", icon="VIEWZOOM")
    if a.found:
        box.label(text=a.found[:110], icon="CHECKMARK")
    row = box.row(align=True)
    row.prop(a, "width_m")
    row.prop(a, "height_m")
    col = box.column(align=True)
    row = col.row(align=True)
    row.prop(a, "min_e")
    row.prop(a, "min_n")
    row = col.row(align=True)
    row.prop(a, "max_e")
    row.prop(a, "max_n")
    row = box.row(align=True)
    row.prop(a, "chunk_m")
    row.prop(a, "mode", text="")
    try:
        G.plan_area(a.min_e, a.min_n, a.max_e, a.max_n, a.chunk_m, 125 if a.chunk_m % 125 == 0 else a.chunk_m)
        report = GC.area_report(a.min_e, a.min_n, a.max_e, a.max_n, a.chunk_m, 1.0, a.mode)
        for line in GC.describe(report):
            box.label(text=line[:120])
        sw, ne = report["sw_latlon"], report["ne_latlon"]
        box.label(text=f"SW {sw[0]:.5f}, {sw[1]:.5f}  NE {ne[0]:.5f}, {ne[1]:.5f} (WGS84, ~5 m)")
        for line in availability(a):
            box.label(text=line, icon="DISK_DRIVE")
    except ValueError as error:
        box.label(text=str(error)[:120], icon="ERROR")
    row = box.row(align=True)
    row.operator("bobbin.area_open_map", icon="URL")
    row.operator("bobbin.area_paste", icon="PASTEDOWN")
    box.operator("bobbin.area_create", icon="FILE_NEW")


classes = (BobbinProjectArea, BOBBIN_OT_area_find, BOBBIN_OT_area_search, BOBBIN_OT_area_open_map,
           BOBBIN_OT_area_paste, BOBBIN_OT_area_create)


def register_props():
    bpy.types.WindowManager.bobbin_project_area = PointerProperty(type=BobbinProjectArea)


def unregister_props():
    if hasattr(bpy.types.WindowManager, "bobbin_project_area"):
        del bpy.types.WindowManager.bobbin_project_area
