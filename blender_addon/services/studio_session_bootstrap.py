# SPDX-License-Identifier: GPL-3.0-or-later
"""Executed by a separate Blender launched explicitly by the user. No project code is loaded."""
import sys
from pathlib import Path
import bpy

def main():
    session = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    source = session / "source.blend"
    target = session / "edit.blend"
    if target.exists():
        raise RuntimeError("Refusing to overwrite an existing edit session")
    # --factory-startup is passed by caller; remove default objects.
    for obj in list(bpy.context.scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    with bpy.data.libraries.load(str(source), link=False) as (available, incoming):
        if "BM_STUDIO_EDIT" not in available.collections:
            raise RuntimeError("Studio edit collection missing")
        incoming.collections = ["BM_STUDIO_EDIT"]
    collection = incoming.collections[0]
    bpy.context.scene.collection.children.link(collection)
    obj = collection.objects.get("BM_EDITABLE")
    if obj is None:
        raise RuntimeError("Editable object missing")
    for other in collection.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    # Ensure the green reference guide is visible in solid-mode object colour.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.shading.color_type = "MATERIAL"
                area.spaces.active.shading.wireframe_color_type = "OBJECT"
                area.spaces.active.region_3d.view_distance = max(4.0, max(obj.dimensions) * 1.6)
                from mathutils import Vector
                area.spaces.active.region_3d.view_location = sum((obj.matrix_world @ Vector(c) for c in obj.bound_box), Vector()) / 8
    bpy.ops.wm.save_as_mainfile(filepath=str(target))

if __name__ == "__main__":
    main()
