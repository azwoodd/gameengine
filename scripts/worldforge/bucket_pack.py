"""Guarded conversion of the supplied wooden bucket into a static game prop."""
import sys, subprocess, hashlib, json, zipfile
from pathlib import Path
import numpy as np
if "--" in sys.argv:
    import bpy
    work=Path(sys.argv[-1])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(work/"bucket.fbx"),use_anim=False,use_image_search=False)
    result=[]
    for obj in list(bpy.context.scene.objects):
        if obj.type!="MESH": continue
        bpy.context.view_layer.objects.active=obj
        m=obj.data
        m.transform(obj.matrix_world)
        m.calc_loop_triangles()
        print(obj.name,len(m.loop_triangles),bool(m.uv_layers.active))
        if not m.uv_layers.active: continue
        if len(m.loop_triangles)>11000:
            mod=obj.modifiers.new("Game","DECIMATE")
            mod.ratio=11000/len(m.loop_triangles)
            bpy.ops.object.modifier_apply(modifier=mod.name)
            m=obj.data
            m.calc_loop_triangles()
        rows=[]
        for tri in m.loop_triangles:
            for i in tri.loops:
                v=m.vertices[m.loops[i].vertex_index]
                x,y,z=v.co
                a,b,c=m.corner_normals[i].vector
                u,w=m.uv_layers.active.data[i].uv
                rows.append([x,z,-y,a,c,-b,u,1-w])
        result.extend(rows)
    np.save(work/"mesh.npy",np.array(result,np.float32))
else:
    from prop_pack import write_skm,write_rgba
    work=Path(sys.argv[1])
    work.mkdir()
    with zipfile.ZipFile("D:/Downloads/wooden-bucket.zip") as z:
        (work/"bucket.fbx").write_bytes(z.read("source/WoodenBucket.fbx"))
        (work/"color.png").write_bytes(z.read("textures/Bucket_color.png"))
    subprocess.run(["C:/Program Files/Blender Foundation/Blender 5.3/blender.exe","-b","--factory-startup","-t","1","--python-exit-code","1","--python",__file__,"--",str(work)],check=True)
    mesh=np.load(work/"mesh.npy").reshape(-1,3,8)
    p=mesh[:,:,:3].copy()
    a,b=p.min((0,1)),p.max((0,1))
    p-=[(a[0]+b[0])/2,a[1],(a[2]+b[2])/2]
    p*=.28/max((b-a)[0],(b-a)[2])
    print("Bounds",p.min((0,1)),p.max((0,1)),len(p))
    print("Profile",np.percentile(p[:,:,1],[0,10,25,50,75,90,95,99,100]))
    root=Path("D:/WorldForge/assets/bucket-v1")
    root.mkdir()
    write_skm(root/"bucket.skm",p,mesh[:,:,3:6],mesh[:,:,6:])
    write_rgba(work/"color.png",root/"bucket.rgba",1024)
    (root/"index.json").write_text(json.dumps({q.name:hashlib.sha256(q.read_bytes()).hexdigest() for q in root.iterdir()}))
