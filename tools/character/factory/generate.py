"""Background-only Blender adapter for ASYE development assets."""
import sys, json
from pathlib import Path
import bpy
import numpy as np

root = Path("D:/WorldForge/Factory")
tools = root / "Tools"
sys.path[:0] = [str(tools / "bobbinmill_character_factory"), str(tools / "opensew-2-main")]
import core, worker, clothing_design
clothing_design.register()
worker.enable(bpy, ["bl_ext.user_default.mpfb"])
from bl_ext.user_default.mpfb.services.humanservice import HumanService as H
from bl_ext.user_default.mpfb.services.targetservice import TargetService as T
from bl_ext.user_default.mpfb.services.exportservice import ExportService as E


def base(job):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    macro = T.get_default_macro_info_dict()
    macro.update(job.get("macro", {}), gender=float(job["body"] == "male"))
    body = H.create_human(macro_detail_dict=macro)
    T.bake_targets(body)
    rig = H.add_builtin_rig(body, "game_engine")
    bpy.context.view_layer.update()
    return body, rig


def skeleton(rig):
    return {b.name: dict(parent=b.parent.name if b.parent else None,
                         bind=[list(row) for row in rig.matrix_world @ b.matrix_local])
            for b in rig.data.bones}


def fit(job, out):
    body, rig = base(job)
    E.bake_modifiers_remove_helpers(body)
    bpy.context.view_layer.update()
    points = np.array([body.matrix_world @ v.co for v in body.data.vertices], dtype="<f4")
    height = float(np.ptp(points[:, 2]))
    if not np.isfinite(points).all() or not 1.15 < height < 2.4 or len(rig.data.bones)<17:
        raise ValueError((height, len(rig.data.bones)))
    np.savez_compressed(out/"fit.npz", points=points)
    core.write_json(out/"metadata.json", dict(job=job, height=height, skeleton=skeleton(rig)))
    core.write_json(out/"validation.json", dict(passed=True, scope="fit reference"))


def process(job):
    out = root/"Staging"/job["body"]/job["category"]/job["id"]
    if out.exists() and job["category"]!="tailored":
        import uuid
        quarantine=root/"Quarantine"/(job["id"]+"-"+uuid.uuid4().hex)
        quarantine.parent.mkdir(exist_ok=True)
        out.rename(quarantine)
    out.mkdir(parents=True,exist_ok=True)
    print("Generating", job, flush=True)
    handlers[job["category"]](job, out)
    core.seal(out, job)
    core.publish(root, out, job)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    bpy.data.orphans_purge(do_recursive=True)


def sew(job, out):
    from clothing_design import avatar, build, library, sim
    body, rig = base(job)
    E.bake_modifiers_remove_helpers(body)
    for mod in list(body.modifiers):
        if mod.type in {"MASK","SUBSURF"}:
            body.modifiers.remove(mod)
    ctx = bpy.context
    ctx.view_layer.update()
    cd = ctx.scene.cd
    cd.avatar = body
    # MPFB helper groups otherwise outweigh bones in OpenSew's torso sampler.
    for group in list(body.vertex_groups):
        if group.name not in rig.data.bones:
            body.vertex_groups.remove(group)
    avatar.EXCLUDE_TORSO += ("lowerarm",)
    for side in ("l","r"):
        for key,first,last in [("arm","upperarm","lowerarm"),("farm","lowerarm","hand"),
                               ("thigh","thigh","calf"),("calf","calf","foot")]:
            name=key+"_"+side
            start,end=first+"_"+side,last+"_"+side
            avatar.LIMB_CHAINS[name]=([start],[end])
            avatar.LIMB_GROUPS[name]=(start,)
    avatar.BONE_TABLE["chest"]=["spine_03"]
    avatar.BONE_TABLE["waist"]=["spine_02"]
    body["cd_figure"]="MAN" if job["body"]=="male" else "WOMAN"
    cd.resolution=.026
    cd.settle_frames=20
    cd.facing="-Y"

    cd.auto_close = True
    avatar.measure(ctx,body,force=True)
    preset = job["preset"]
    label, draft = library.PRESETS[preset]

    def pattern(m, fit):
        params = {}
        if preset=="SKIRT":
            params.update(length=avatar.z_of(m,"waist")-avatar.z_of(m,"ankle")-.055, flare=1.85)
        if preset=="DRESS":
            params.update(length_to="ankle", sleeve_len=.52, flare=1.6)
        panels, seams = draft(m,fit,**params)
        core.write_json(out/"pattern.json", json.loads(json.dumps(dict(panels=panels,seams=seams), default=list)))
        return panels,seams

    library.PRESETS[preset] = (label,pattern)
    try:
        bpy.ops.cd.add_garment(preset=preset,fit=job["ease"])
    finally:
        library.PRESETS[preset] = (label,draft)
    cloth = build.garment_object(ctx,create=False)
    if not cloth or "FINISHED" not in bpy.ops.cd.sew():
        raise ValueError("Sew failed")
    sim.freeze_garment(ctx,cloth)
    xyz=np.array([cloth.matrix_world @ v.co for v in cloth.data.vertices])
    low,high=xyz.min(0),xyz.max(0)
    print("Drape bounds",low,high,flush=True)
    if (not np.isfinite(xyz).all() or low[2]<-.02 or high[2]>1.8 or
        high[2]<.85 or np.abs(xyz[:,:2]).max()>.74 or low[0]>-.08 or high[0]<.08):
        raise ValueError("Garment slipped or diverged")
    world=cloth.matrix_world.copy()
    cloth.parent=rig
    cloth.matrix_world=world
    ok,msg = sim.bind_to_armature(ctx,cloth,body)
    if not ok:
        raise ValueError(msg)
    ctx.view_layer.update()
    tree = avatar.body_bvh(ctx)
    inside = 0
    for v in cloth.data.vertices:
        point = cloth.matrix_world @ v.co
        hit,normal,*_ = tree.find_nearest(point)
        inside += (point-hit).dot(normal)<-.004
    ratio=inside/max(1,len(cloth.data.vertices))
    if not len(cloth.data.polygons) or ratio>=.02:
        raise ValueError(f"Cloth penetration {ratio:.2%}")
    info=worker.export(bpy,out,[rig,cloth])
    if not info["skins"] or info["meshes"]!=1:
        raise ValueError(info)
    core.write_json(out/"metadata.json",dict(job=job,glb=info,penetration=ratio))
    core.write_json(out/"validation.json",dict(passed=True,scope="draft, neutral fit only"))


def human(job,out):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    worker.human(bpy,job,out)
    rig, = [o for o in bpy.context.scene.objects if o.type=="ARMATURE"]
    meta = core.read_json(out/"metadata.json")
    core.write_json(out/"skeleton.json",skeleton(rig))
    core.write_json(out/"morphs.json",meta["face_keys"])
    core.write_json(out/"licence.json",dict(source="MakeHuman system assets CC0",archive=core.digest(tools/"system.zip")))

def appearance(job,out):
    body,rig=base(job)
    data=root/"profile/extensions/.user/user_default/mpfb/data"
    components={}
    for path in job["components"]:
        slot=path.split("/")[0]
        obj=H.add_mhclo_asset(str(data/path),body,asset_type=slot.capitalize(),
                              material_type="GAMEENGINE",subdiv_levels=0)
        name=Path(path).stem
        bpy.ops.object.select_all(action="DESELECT")
        for part in (rig,obj):
            part.hide_set(False)
            part.select_set(True)
        bpy.context.view_layer.objects.active=rig
        target=out/(name+".glb")
        bpy.ops.export_scene.gltf(filepath=str(target),export_format="GLB",use_selection=True,
                                   export_skins=True,export_animations=False)
        info=worker.glb_info(target)
        if info["meshes"]!=1 or not info["skins"] or not info["images"]:
            raise ValueError((name,info))
        components[name]=dict(slot=slot,source=path,glb=info)
        bpy.data.objects.remove(obj,do_unlink=True)
    core.write_json(out/"metadata.json",dict(components=components,licence="MakeHuman system assets CC0"))
    core.write_json(out/"validation.json",dict(passed=True,scope="skinned and textured components"))

def textures(job,out):
    import shutil
    data=root/"profile/extensions/.user/user_default/mpfb/data"
    for digest,path in job["images"].items():
        target=out/Path(path).name
        shutil.copyfile(data/path,target)
        if core.digest(target)!=digest:
            raise ValueError("Image mismatch")
    core.write_json(out/"metadata.json",dict(job=job,licence="MakeHuman system assets CC0"))
    core.write_json(out/"validation.json",dict(passed=True,scope="image hashes"))

def details(job,out):
    data=root/"profile/extensions/.user/user_default/mpfb/data"
    parts={"eyes_hd":(data/"eyes/high-poly/high-poly.mhclo","Eyes"),
           "lashes":(data/"eyelashes/eyelashes01/eyelashes01.mhclo","Eyelashes")}
    if job["body"]=="male":
        for name,item in [("scruff","wdg_scruffy_beard"),("beard","grinsegold_beard_sigmund_wip"),
                          ("moustache","rehmanpolanski_moustache_viking")]:
            parts[name]=(tools/"Detail/clothes"/item/(item+".mhclo"),"Clothes")
    if "items" in job:
        parts={}
        for name,item in job["items"].items():
            folder=tools/"Detail" if item.startswith("toigo") else data
            parts[name]=(folder/"clothes"/item/(item+".mhclo"),"Clothes")
    info={}
    for name,(path,kind) in parts.items():
        saved=out/(name+".glb")
        if saved.exists():
            try:
                summary=worker.glb_info(saved)
                if summary["skins"] and summary["images"]:
                    info[name]=dict(glb=summary,source=path.name,licence="CC0")
                    continue
            except Exception:
                pass
        body,rig=base(job)
        obj=H.add_mhclo_asset(str(path),body,asset_type=kind,material_type="GAMEENGINE",subdiv_levels=0)
        bpy.ops.object.select_all(action="DESELECT")
        for part in (rig,obj):
            part.hide_set(False)
            part.select_set(True)
        bpy.context.view_layer.objects.active=rig
        target=out/(name+".glb")
        bpy.ops.export_scene.gltf(filepath=str(target),export_format="GLB",use_selection=True,
                                   export_skins=True,export_animations=False)
        info[name]=dict(glb=worker.glb_info(target),source=path.name,licence="CC0")
        if not info[name]["glb"]["skins"] or not info[name]["glb"]["images"]:
            raise ValueError(info[name])
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete()
        bpy.data.orphans_purge(do_recursive=True)
    core.write_json(out/"metadata.json",info)
    core.write_json(out/"validation.json",dict(passed=True,scope="portrait components"))

handlers = {"tailored": details, "details": details, "textures": textures, "appearance": appearance, "reference": human, "drafts": sew, "fit_bodies": fit}
for job in core.read_json(root/"pending.json"):
    if (root/"stop").exists():
        break
    if not core.verify(core.destination(root,job),job):
        process(job)

