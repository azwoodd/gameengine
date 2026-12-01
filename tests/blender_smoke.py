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
    geom = json.loads((root/"fixtures/golden/geometry.json").read_text(encoding="utf-8"))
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
        source = json.loads((root/"fixtures/golden/source.json").read_text(encoding="utf-8"))
        source["assets"][0]["glb"] = glb.name
        manifest = Path(tmp)/"source.json"
        manifest.write_text(json.dumps(source), encoding="utf-8", newline="\n")
        meshes, placements = compile_fixture(manifest)
        assert len(meshes) == 1 and len(placements) == 2
        probe = root/"build/windows/bobbin.exe"
        if probe.exists():
            compiled = Path(tmp)/"export.mesh"
            compiled.write_bytes(envelope(next(iter(meshes.values()))))
            report = json.loads(subprocess.check_output([str(probe),str(compiled)],timeout=5))
            assert report == {"vertices":len(points),"indices":12}
            print("PASS actual Blender GLB -> assetc -> native OWPK reader", report)
        obj.name = "renamed placement"
        mesh.name = "renamed asset"
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        assert mesh["bobbin_asset_id"] == shared
        def select_only(o):
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
        original_placement = obj["bobbin_placement_id"]
        # V1.4 assigns IDs to copies automatically; this block exercises the manual recovery tools, which remain
        # for data the automatic handlers never saw, so run it with the handlers off.
        from blender_addon.services import auto_identity
        auto_identity.unregister()
        duplicate = obj.copy()
        bpy.context.collection.objects.link(duplicate)
        select_only(duplicate)
        assert "copied object" in blender_addon.identity_error([duplicate])
        assert bpy.ops.bobbin.copied_placement() == {"FINISHED"}
        assert duplicate["bobbin_placement_id"] != original_placement
        assert duplicate.data == mesh
        copied = mesh.copy()
        duplicate.data = copied
        assert copied["bobbin_asset_id"] == shared
        assert "distinct meshes" in blender_addon.identity_error([duplicate])
        assert bpy.ops.bobbin.make_unique() == {"FINISHED"}
        assert duplicate.data == copied and copied["bobbin_asset_id"] != shared
        assert bpy.ops.bobbin.identify() == {"FINISHED"}
        select_only(obj)
        assert bpy.ops.bobbin.make_unique() == {"FINISHED"}
        assert obj["bobbin_placement_id"] == original_placement
        assert other.data == mesh and other.data["bobbin_asset_id"] == shared
        assert obj.data != mesh and obj.data["bobbin_asset_id"] != shared
        obj.data.vertices[0].co.x += 0.125
        obj.data.update()
        variant = obj.data["bobbin_asset_id"]
        assert bpy.ops.bobbin.identify() == {"FINISHED"} and obj.data["bobbin_asset_id"] == variant
        auto_identity.register()
        assert bpy.ops.export_scene.gltf(filepath=str(glb),use_selection=True,export_yup=True) == {"FINISHED"}
        updated, _ = compile_fixture(manifest)
        assert updated != meshes
        ids = {o.name:(o["bobbin_placement_id"],o.data["bobbin_asset_id"]) for o in (obj,other,duplicate)}
        fixture_path = Path(tmp)/"identity.blend"
        assert bpy.ops.wm.save_as_mainfile(filepath=str(fixture_path)) == {"FINISHED"}
        assert bpy.ops.wm.open_mainfile(filepath=str(fixture_path)) == {"FINISHED"}
        for name,(placement,asset) in ids.items():
            saved = bpy.data.objects[name]
            assert saved["bobbin_placement_id"] == placement and saved.data["bobbin_asset_id"] == asset
        library = Path(tmp)/"linked.blend"
        linked_source = bpy.data.meshes.new("linked source")
        linked_source["bobbin_asset_id"] = shared
        bpy.data.libraries.write(str(library),{linked_source})
        bpy.data.meshes.remove(linked_source)
        with bpy.data.libraries.load(str(library),link=True) as (src,dst):
            dst.meshes = ["linked source"]
        linked_obj = bpy.data.objects.new("linked-reference",dst.meshes[0])
        bpy.context.collection.objects.link(linked_obj)
        assert "linked" in blender_addon.identity_error([linked_obj])
        assert linked_obj.data["bobbin_asset_id"] == shared
        print("PASS A04.1 copied placement, conflicting independent mesh, Make Unique, rename, edit, save/reopen and linked data")
    finally:
        blender_addon.unregister()
    blender_addon.register()
    blender_addon.unregister()
    print("PASS Blender ID lifecycle, shared mesh and actual GLB export/ingestion",bpy.app.version_string)
