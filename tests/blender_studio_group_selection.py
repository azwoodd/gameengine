"""Read a Studio group packet; verify all-or-nothing selection in a factory scene. Never save/publish."""
import sys
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import blender_addon
blender_addon.register()
from blender_addon.services.studio_sync import read_selections
from blender_addon.services.identity import ASSET,PLACEMENT
world=Path(sys.argv[sys.argv.index('--')+1]).resolve()
assert (world/'BOBBINMILL_TEST_COPY').exists()
packets=read_selections(world)
assert len(packets)==2
head=(world/'store/active').read_bytes()
for o in list(bpy.data.objects):bpy.data.objects.remove(o,do_unlink=True)
targets=[]
for p in packets:
    bpy.ops.mesh.primitive_cube_add()
    o=bpy.context.object;o[PLACEMENT]=p['placement'];o.data[ASSET]=p['asset'];targets.append(o)
bpy.context.scene.bobbin_world.world_dir=str(world)
assert bpy.ops.bobbin.select_studio_entity()=={'FINISHED'}
assert set(bpy.context.selected_objects)==set(targets)
targets[1].select_set(False);targets[1].hide_select=True
before=set(bpy.context.selected_objects)
assert bpy.ops.bobbin.select_studio_entity()=={'CANCELLED'}
assert set(bpy.context.selected_objects)==before
targets[1].hide_select=False
targets[1].data[ASSET]='00000000-0000-0000-0000-000000000001'
assert bpy.ops.bobbin.select_studio_entity()=={'CANCELLED'}
assert set(bpy.context.selected_objects)==before
assert (world/'store/active').read_bytes()==head
print('PASS: real Studio group packet selects both; locked/wrong-asset member refuses without partial selection; revision unchanged')
