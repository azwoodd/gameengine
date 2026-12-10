# SPDX-License-Identifier: GPL-3.0-or-later
"""Executed by a separate Blender launched explicitly by the user. No project code is loaded: only this WorldBuilder
add-on's own session tools."""
import importlib
import importlib.util
import json
import sys
from pathlib import Path
import bpy
from mathutils import Vector


def session_tools():
    """services.studio_session_ui from the add-on this file belongs to, whatever its folder is called."""
    package_name = globals().get("__package__")     # unset when Blender runs this file with --python
    if package_name:
        return importlib.import_module(".studio_session_ui", package_name)
    root = Path(__file__).resolve().parents[1]
    name = "bobbin_session_addon"
    spec = importlib.util.spec_from_file_location(name, root / "__init__.py", submodule_search_locations=[str(root)])
    package = importlib.util.module_from_spec(spec)
    sys.modules[name] = package
    spec.loader.exec_module(package)
    return importlib.import_module(name + ".services.studio_session_ui")


def show_session_tab():
    """Bring the Studio session panel forward once the sidebar has been drawn."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            for region in area.regions:
                if area.type == "VIEW_3D" and region.type == "UI":
                    try:
                        region.active_panel_category = "Bobbin Mill"
                    except (AttributeError, TypeError, ValueError):
                        pass


def main():
    session = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    source = session / "source.blend"
    target = session / "edit.blend"
    if target.exists():
        raise RuntimeError("Refusing to overwrite an existing edit session")
    # --factory-startup is passed by caller; remove default objects.
    for obj in list(bpy.context.scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    descriptor = json.loads((session / "session.json").read_text(encoding="utf-8"))
    session_tools().register(descriptor.get("material_mode", "locked"))
    with bpy.data.libraries.load(str(source), link=False) as (available, incoming):
        if "BM_STUDIO_EDIT" not in available.collections:
            raise RuntimeError("Studio edit collection missing")
        incoming.collections = ["BM_STUDIO_EDIT"]
    collection = incoming.collections[0]
    bpy.context.scene.collection.children.link(collection)
    editable = sorted((o for o in collection.objects if o.get("studio_member")), key=lambda o: o.name)
    if not editable and collection.objects.get("BM_EDITABLE") is not None:
        editable = [collection.objects["BM_EDITABLE"]]
    if not editable:
        raise RuntimeError("Editable object missing")
    for other in collection.objects:
        other.select_set(False)
    for obj in editable:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = editable[0]
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(c) for obj in editable for c in obj.bound_box]
    lo = [min(c[k] for c in corners) for k in range(3)]
    hi = [max(c[k] for c in corners) for k in range(3)]
    # Ensure the green reference guide is visible in solid-mode object colour, and frame the whole selection.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.shading.color_type = "MATERIAL"
                space.shading.wireframe_color_type = "OBJECT"
                space.show_region_ui = True
                margin = 2.4 if len(editable) > 1 else 1.6
                space.region_3d.view_distance = max(4.0, max(h - l for h, l in zip(hi, lo)) * margin)
                space.region_3d.view_location = Vector([(h + l) / 2 for h, l in zip(hi, lo)])
    bpy.context.preferences.view.show_splash = False        # land on the building (factory preferences never save)
    if not bpy.app.background:
        bpy.app.timers.register(show_session_tab, first_interval=0.5)
    bpy.ops.wm.save_as_mainfile(filepath=str(target))


if __name__ == "__main__":
    main()
