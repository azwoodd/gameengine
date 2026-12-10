"""The packaged WorldBuilder ZIP, installed in a throwaway profile (set BLENDER_USER_RESOURCES to a new folder, then
`blender --command extension install-file -r user_default -e ZIP`): it enables, and the window button works on a new
plane using the built-in rooms shipped inside the package."""
import math
import os

import addon_utils
import bpy

assert os.environ.get("BLENDER_USER_RESOURCES"), "run only against a throwaway profile"
module = addon_utils.enable("bl_ext.user_default.bobbin_mill_worldbuilder", default_set=True, handle_error=None)
assert module is not None, "the extension did not enable"
print("PASS: the packaged extension enables")
bpy.ops.mesh.primitive_plane_add(size=1, rotation=(math.radians(90), 0, 0))
plane = bpy.context.object
assert bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT") == {"FINISHED"}
material = plane.data.materials[plane.data.polygons[0].material_index]
assert material.bobbin.window and material.bobbin.surface == "window" and len(plane.data.vertices) == 4
image = next(n.image for n in material.node_tree.nodes if n.type == "TEX_IMAGE")
assert tuple(image.size) == (512, 512), tuple(image.size)
print("PASS: a new plane takes a built-in room from the package")
