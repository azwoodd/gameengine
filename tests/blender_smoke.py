"""Run only in a fresh --background --factory-startup Blender process."""
import json
import sys
import tempfile
import subprocess
from pathlib import Path
import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from tools.assetc.assetc import compile_fixture, envelope, read_mesh
import blender_addon

with tempfile.TemporaryDirectory() as tmp:
    bpy.ops.object.select_all(action="DESELECT")
    geom = json.loads((root/"fixtures/golden/geometry.json").read_text())
    mesh = bpy.data.meshes.new("wedge")
    faces = [geom["indices"][i:i+3] for i in range(0,12,3)]
    mesh.from_pydata([(x,-z,y) for x,y,z in geom["points"]],[],faces)
    mesh.update()
    obj = bpy.data.objects.new("wedge A",mesh)
    other = bpy.data.objects.new("wedge B",mesh)
    for o in (obj,other):
        bpy.context.collection.objects.link(o)
        o.select_set(True)
    blender_addon.register()
    try:
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert obj["bobbin_placement_id"] != other["bobbin_placement_id"]
        shared = mesh["bobbin_asset_id"]
        assert bpy.ops.bobbin.identify() == {"FINISHED"} and shared == mesh["bobbin_asset_id"]
        other.select_set(False)
        bpy.context.view_layer.objects.active = obj
        glb = Path(tmp)/"actual.glb"
        assert bpy.ops.export_scene.gltf(filepath=str(glb),use_selection=True,export_yup=True) == {"FINISHED"}
        points, indices = read_mesh(glb)
        assert set(points) == {tuple(p) for p in geom["points"]} and len(indices)==12
        source = json.loads((root/"fixtures/golden/source.json").read_text())
        source["assets"][0]["glb"] = glb.name
        manifest = Path(tmp)/"source.json"
        manifest.write_text(json.dumps(source))
        meshes, placements = compile_fixture(manifest)
        assert len(meshes) == 1 and len(placements) == 2
        probe = root/"build/windows/bobbin.exe"
        if probe.exists():
            compiled = Path(tmp)/"export.mesh"
            compiled.write_bytes(envelope(next(iter(meshes.values()))))
            report = json.loads(subprocess.check_output([str(probe),str(compiled)],timeout=5))
            assert report == {"vertices":len(points),"indices":12}
            print("PASS actual Blender GLB -> assetc -> native OWPK reader", report)
    finally:
        blender_addon.unregister()
    print("PASS Blender ID lifecycle, shared mesh and actual GLB export/ingestion",bpy.app.version_string)
