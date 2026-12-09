"""Real Blender names export, preservation and successful-publish callback checks; disposable world only."""
import json
from pathlib import Path
import sys
import uuid
from unittest.mock import patch
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import blender_addon
blender_addon.register()
from blender_addon.services import explorer_names, tasks
from blender_addon.services.common import chunk_collection_id
from blender_addon.services.identity import ASSET, PLACEMENT

world = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
assert not world.exists(), "Use a new disposable world"
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)  # factory-startup test scene only
assert bpy.ops.bobbin.new_world(directory=str(world), origin_e=383000, origin_n=397500) == {"FINISHED"}
scene = bpy.context.scene
scene.bobbin_world.world_dir = str(world)
scene.bobbin_world.wait_for_ack = False
assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
assert bpy.ops.bobbin.publish(scope="ALL", mode="SCENE") == {"FINISHED"}
task = tasks.current()
tasks.run_until_idle(120)
assert task.state == "done"
path = world / "source/worldbuilder/names.json"
assert path.exists(), "Publish callback wrote names"
before = (world / "store/active").read_bytes()
objects = [o for o in scene.objects if o.type == "MESH" and o.get(PLACEMENT)]
obj = objects[0]
pid, aid = obj[PLACEMENT], obj.data[ASSET]
obj.name = "Müller’s Mill - east entrance"
obj.data.name = "Shared brick facade"
doc = json.loads(path.read_bytes())
unloaded = str(uuid.uuid4())
doc["placements"][unloaded] = {"name": "Unloaded district", "collection": "Retained"}
path.write_text(json.dumps(doc), encoding="utf-8")
assert bpy.ops.bobbin.refresh_explorer_names() == {"FINISHED"}
doc = json.loads(path.read_bytes())
assert doc["placements"][pid]["name"] == obj.name
assert doc["assets"][aid]["name"] == obj.data.name
assert unloaded in doc["placements"]
assert (world / "store/active").read_bytes() == before
assert obj[PLACEMENT] == pid and obj.data[ASSET] == aid
print("PASS: publish callback, Unicode labels, shared mesh names, unloaded labels, unchanged revision/IDs")

original = path.read_bytes()
copy = obj.copy()
scene.collection.objects.link(copy)
try:
    explorer_names.update(scene, world)
    raise AssertionError("Duplicate placement accepted")
except ValueError:
    assert path.read_bytes() == original
bpy.data.objects.remove(copy, do_unlink=True)
ref = obj.copy()
ref[PLACEMENT] = str(uuid.uuid4())
ref.bobbin.role = "REFERENCE"
scene.collection.objects.link(ref)
explorer_names.update(scene, world)
assert ref[PLACEMENT] not in json.loads(path.read_bytes())["placements"]
foreign = bpy.data.collections.new("Foreign world chunk")
scene.collection.children.link(foreign)
foreign["bobbin_chunk"] = [0, 0]
foreign["bobbin_collection_id"] = chunk_collection_id(str(uuid.uuid4()), 0, 0)
ref.bobbin.role = "NONE"
foreign.objects.link(ref)
explorer_names.update(scene, world)
assert ref[PLACEMENT] not in json.loads(path.read_bytes())["placements"]
bpy.data.objects.remove(ref, do_unlink=True)
print("PASS: duplicate identities refuse atomically; references and foreign-world meshes excluded")

# An auxiliary metadata failure must not undo a successful real publish.
obj.location.x += .125
with patch.object(explorer_names, "update", side_effect=OSError("injected metadata failure")) as failed_names:
    assert bpy.ops.bobbin.publish(scope="ALL", mode="SCENE") == {"FINISHED"}
    task = tasks.current()
    tasks.run_until_idle(120)
    assert task.state == "done", task.message
    assert failed_names.called, "Test must exercise the actual post-publish callback"
    assert (world / "store/active").read_bytes() != before, "A new revision must have been published"
print("PASS: names export failure is nonfatal to publishing")
(world / "names_fixture.json").write_text(json.dumps({"placement": pid, "asset": aid}), encoding="utf-8")
