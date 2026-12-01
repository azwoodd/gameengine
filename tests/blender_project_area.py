"""V1.4 brief §9: choosing a geographic project's area in WorldBuilder (offline parts). Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wa/config BLENDER_USER_SCRIPTS=/tmp/wa/scripts BLENDER_USER_EXTENSIONS=/tmp/wa/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_project_area.py -- \
        --zip dist/WorldBuilder_V1.4.zip

Location from latitude/longitude and an OS grid reference, the area around it, estimates, cache availability for
the Castlefield area (data/cache), bounds pasted from the map page, the panel's drawing code, and the map page file.
The online search and the browser are not exercised (no network calls in tests).
"""
import os
from pathlib import Path
import sys
import time

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


class Layout:
    """Stand-in for a UILayout: records labels, accepts every other call."""

    def __init__(self, sink):
        self.sink = sink

    def label(self, text="", **kw):
        self.sink.append(text)

    def __getattr__(self, name):
        def call(*args, **kw):
            return Layout(self.sink)
        return call

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    bpy.context.preferences.addons[MODULE].preferences.engine_dir = str(ROOT)
    a = bpy.context.window_manager.bobbin_project_area
    pa = addon.operators.project_area

    a.location, a.width_m, a.height_m = "53.4757, -2.2549", 500, 250
    assert bpy.ops.bobbin.area_find() == {"FINISHED"}
    assert abs((a.min_e + a.max_e) / 2 - 383270) < 300 and abs(a.max_e - a.min_e - 500) < 1e-3, (a.min_e, a.max_e)
    assert "WGS84" in a.found and "SJ" in a.found, a.found
    ok(f"latitude/longitude -> area {a.min_e:.0f}..{a.max_e:.0f} E: {a.found}")

    a.location = "SJ 8325 9762"
    bpy.ops.bobbin.area_find()
    assert (a.min_e, a.min_n) == (383250 - 250, 397620 - 125), (a.min_e, a.min_n)
    ok("OS grid reference -> area centred on SJ 8325 9762")

    a.min_e, a.min_n, a.max_e, a.max_n = 383000, 397500, 383500, 397750      # the Castlefield acquisition area
    lines = pa.availability(a)
    if (ROOT / "data/cache/ea/index.json").is_file():
        assert any("EA LiDAR: cached" in l for l in lines), lines
        assert any("Overture" in l and "cover" in l for l in lines), lines
    ok(f"cache availability: {lines}")

    sink = []
    pa.draw_area(Layout(sink), bpy.context)
    assert any("2 chunk(s)" in l for l in sink) and any("MiB" in l for l in sink), sink
    ok(f"panel draws: {sink[:2]}")

    bpy.context.window_manager.clipboard = "383000 397500 384500 399000"
    if bpy.context.window_manager.clipboard:
        assert bpy.ops.bobbin.area_paste() == {"FINISHED"}
        assert (a.min_e, a.min_n, a.max_e, a.max_n) == (383000, 397500, 384500, 399000)
        sink = []
        pa.draw_area(Layout(sink), bpy.context)
        assert any("36 chunk(s)" in l for l in sink), sink
        ok("bounds pasted from the map page: 36 chunks (the 1.5 km Castlefield_Full area)")
    else:
        ok("clipboard not available in background mode: Paste Area not exercised")

    a.max_e = 391000          # 8 km: refused with the reason
    sink = []
    pa.draw_area(Layout(sink), bpy.context)
    assert any("larger than 5 km" in l for l in sink), sink
    ok("an area over 5 km a side is refused in the panel with the reason")

    html = addon.services.map_page.page((383000, 397500, 384500, 399000))
    assert "leaflet@1.9.4" in html and "latlonToBng" in html
    ok(f"project area test complete on Blender {bpy.app.version_string}")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
