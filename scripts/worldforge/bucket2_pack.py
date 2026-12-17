"""Guarded conversion of Aaron's medium and large buckets (16 December) into static game props.

Each is stood on its base, centred on its body and scaled so the body is a real bucket's width. The
handle stands upright; its top is the grip. The source files stay untouched in assets/incoming."""
import sys, subprocess, hashlib, json
from pathlib import Path
import numpy as np
if "--" in sys.argv:
    import bpy
    src, out = Path(sys.argv[-2]), Path(sys.argv[-1])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(src), use_anim=False, use_image_search=False)
    rows = []
    for obj in list(bpy.context.scene.objects):
        if obj.type != "MESH": continue
        bpy.context.view_layer.objects.active = obj
        m = obj.data
        m.transform(obj.matrix_world)
        m.calc_loop_triangles()
        print(obj.name, len(m.loop_triangles), bool(m.uv_layers.active), flush=True)
        if not m.uv_layers.active: continue
        if len(m.loop_triangles) > 12000:
            mod = obj.modifiers.new("Game", "DECIMATE"); mod.ratio = 12000/len(m.loop_triangles)
            bpy.ops.object.modifier_apply(modifier=mod.name)
            m = obj.data; m.calc_loop_triangles()
        for tri in m.loop_triangles:
            for i in tri.loops:
                v = m.vertices[m.loops[i].vertex_index]; x, y, z = v.co
                a, b, c = m.corner_normals[i].vector; u, w = m.uv_layers.active.data[i].uv
                rows.append([x, z, -y, a, c, -b, u, 1-w])
    np.save(out, np.array(rows, np.float32))
else:
    from prop_pack import write_skm, write_rgba
    inc = Path("D:/WorldForge/assets/incoming/buckets-medium-large-2026-12-16")
    root = Path("D:/WorldForge/assets/buckets-v2")
    root.mkdir()
    work = Path("D:/WorldForge/logs/opus-1412a")/sys.argv[1]; work.mkdir(parents=True, exist_ok=True)
    meta = {}
    for name, fbx, color, body in (("medium", inc/"mediumbucket/source/Bucket.fbx", inc/"mediumbucket/textures/Bucket_Bake1_PBR_Diffuse.png", .27),
                                   ("large", inc/"lragebucket/source/wooden_bucket.fbx", inc/"lragebucket/textures/wooden_bucket_albedo.png", .34)):
        npy = work/(name+".npy")
        subprocess.run(["C:/Program Files/Blender Foundation/Blender 5.3/blender.exe", "-b", "--factory-startup", "-t", "1",
                        "--python-exit-code", "1", "--python", __file__, "--", str(fbx), str(npy)], check=True)
        mesh = np.load(npy).reshape(-1, 3, 8)
        p = mesh[:, :, :3].copy().reshape(-1, 3)
        lo, hi = p.min(0), p.max(0)
        print(name, "raw bounds", lo, hi, flush=True)
        y0 = lo[1]; h = hi[1]-lo[1]
        band = p[(p[:, 1] > y0+.15*h) & (p[:, 1] < y0+.45*h)]          # the lower body, below the handle
        cx, cz = (band[:, 0].min()+band[:, 0].max())/2, (band[:, 2].min()+band[:, 2].max())/2
        width = max(band[:, 0].max()-band[:, 0].min(), band[:, 2].max()-band[:, 2].min())
        s = body/width
        p = (p-[cx, y0, cz])*s
        top = p[:, 1].max()
        near = p[np.hypot(p[:, 0], p[:, 2]) < .03]                      # the handle's middle, over the centre
        grip = float(near[:, 1].max()) if len(near) else float(top)
        rim = p[np.hypot(p[:, 0], p[:, 2]) > .4*body]
        rim_y = float(np.percentile(rim[:, 1], 98))
        print(name, "scaled bounds", p.min(0).round(3), p.max(0).round(3), "grip", round(grip, 3), "rim", round(rim_y, 3), "tris", len(mesh), flush=True)
        write_skm(root/(name+".skm"), p.reshape(-1, 3, 3), mesh[:, :, 3:6], mesh[:, :, 6:])
        write_rgba(color, root/(name+".rgba"), 1024)
        meta[name] = {"body_m": body, "height_m": round(float(top), 4), "grip_m": round(grip, 4), "rim_m": round(rim_y, 4), "triangles": len(mesh)}
    (root/"buckets.json").write_text(json.dumps(meta, indent=1))
    (root/"index.json").write_text(json.dumps({q.name: hashlib.sha256(q.read_bytes()).hexdigest() for q in sorted(root.iterdir()) if q.name != "index.json"}))
    print(json.dumps(meta))
