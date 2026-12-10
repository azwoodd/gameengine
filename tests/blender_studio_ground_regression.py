"""Factory scene only: separate roof/window parts must never become foundation ground."""
import sys
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blender_addon
blender_addon.register()
from blender_addon.services import studio_guides as G
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

def box(name, position, scale):
    bpy.ops.mesh.primitive_cube_add(size=2, location=position)
    o=bpy.context.object
    o.name=name
    o.scale=scale
    return o

ground=box('Terrain test tile',(0,0,-1),(30,30,1))
building=box('Edited walls',(0,0,4),(3,3,4))
roof=box('Separate roof',(0,0,9),(5,5,1))
obstacle=box('Neighbour balcony',(6,0,5),(2,4,1))
bpy.context.view_layer.update()
c=bpy.data.collections.new('Test guides');bpy.context.scene.collection.children.link(c)
guide,mesh=G.ground(c,bpy.context,building)
assert guide and len(mesh.polygons)>10
assert all(abs((building.matrix_world@v.co).z)<1e-5 for v in mesh.vertices), 'Building parts contaminated ground'
assert guide.hide_select and guide.hide_render and guide.bobbin.role=='REFERENCE'
ground.hide_set(True)
assert G.ground(c,bpy.context,building)==(None,None), 'No recognised ground must produce no foundation'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.shading.wireframe_color_type='OBJECT'
            assert area.spaces.active.shading.wireframe_color_type=='OBJECT'
print('PASS: separate roof/balcony excluded, missing ground omitted, protected guide, object wire colours supported')
