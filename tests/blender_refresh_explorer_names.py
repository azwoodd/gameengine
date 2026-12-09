"""Refresh names on the explicitly marked Castlefield test copy; never save or publish its blend."""
import hashlib
import json
from pathlib import Path
import sys
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
world = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
assert (world / "BOBBINMILL_TEST_COPY").is_file()
blend = world / "Castlefield_V14_LAG_Review.blend"
with blend.open("rb") as f:
    before = hashlib.file_digest(f, "sha256").hexdigest()
head = (world / "store/active").read_bytes()
import blender_addon
blender_addon.register()
bpy.ops.wm.open_mainfile(filepath=str(blend))
bpy.context.scene.bobbin_world.world_dir = str(world)
from blender_addon.services import explorer_names
counts = explorer_names.update(bpy.context.scene, world)
with blend.open("rb") as f:
    assert hashlib.file_digest(f, "sha256").hexdigest() == before
assert (world / "store/active").read_bytes() == head
print(json.dumps({"names": counts, "blend_sha256_unchanged": before, "active_unchanged": head.decode().strip()}))
