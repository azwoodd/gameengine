"""Deterministic tailoring and extra layers for the 17-joint game export."""
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

vertex = np.dtype([("v", "<f4", 12), ("j", "<u2", 4), ("w", "<f4", 4)])
styles = ("short01", "short02", "short03", "short04", "ponytail01")
clothes = ("day", "formal", "double", "shoes")


def components():
    return [sex + part + ".skm" for sex in "mf" for part in (*styles, *clothes)] + ["fskirt.skm", "meyes_hd.skm", "feyes_hd.skm"]


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def read(path):
    source = path.read_bytes()
    nv, ni, ns, nj = struct.unpack_from("<4I", source, 8)
    start = 32 * (1 + nj + ns)
    if source[:4] != b"SKM1" or nj != 17 or len(source) != start + nv * vertex.itemsize + ni * 4:
        raise ValueError(path)
    points = np.frombuffer(source, vertex, nv, start).copy()
    indices = np.frombuffer(source, "<u4", ni, start + points.nbytes).reshape(-1, 3)
    return source[:start], points, indices


def shape(name, p):
    x, y, z = p.T
    a = np.abs(x)
    sign = np.sign(x)
    def smooth(t):
        t = np.clip(t, 0., 1.)
        return t*t*(3-2*t)
    def band(t, mid, width):
        return np.exp(-((t-mid)/width)**2)
    if name.endswith("skirt"):
        theta = np.arctan2(x, z+.04)
        fall = smooth((1.06-y)/.75)
        gathers = .012*np.sin(19*theta+2*y)+.008*np.cos(11*theta-y)+.004*np.sin(27*theta+1)
        return p+np.stack([np.sin(theta)*gathers, .006*np.cos(11*theta),
                           np.cos(theta)*gathers], axis=1)*fall[:,None]
    if name.endswith("shoes"):
        toe = smooth((-z-.108)/.083)
        sole = smooth((.016-y)/.022)
        return np.stack([x+sign*(a-.1)*(.11*toe+.04*sole), y-.006*toe*smooth((y+.002)/.03),
                         z+.010*toe**3],axis=1)
    if name.endswith("short02"):
        # Narrow the crown and stagger the hairline. Keep the part off centre.
        front = smooth((-z-.107)/.05)*smooth((1.89-y)/.082)
        edge = .005*np.sin(96*x+.5)+.003*np.sin(218*x+.4)
        lift = front*(.014+edge+.006*band(x,-.041,.024))
        return p+np.stack([-.045*x*band(y,1.885,.063),lift,front*.008],axis=1)
    if name.endswith("short03"):
        # Lift the swept fringe clear of the eye, retaining the side part.
        lift = smooth((-z-.102)/.055)*smooth((1.873-y)/.10)
        return p+np.stack([.009*lift,.041*lift,.012*lift],axis=1)
    # Flatten the shoulder cap near its outer seam and draw in the upper
    # sleeve. This leaves the neckline and the wrist seam in place.
    cap = smooth((a-.128)/.093)*smooth((1.635-y)/.065)*smooth((y-1.395)/.123)
    sleeve = smooth((a-.174)/.047)*band(y, 1.398, .17)
    tuck = smooth((y-1.04)/.14)*smooth((1.40-y)/.155)*smooth((.204-a)/.066)
    dx = .007*cap - .012*sleeve - .006*tuck
    dy = .016*cap - .009*band(a,.153,.042)*band(y,1.59,.049)
    dz = -.11*z*sleeve + .014*sleeve
    # Pressed trouser crease and small breaks over the boot, in bind space.
    leg = smooth((.82-y)/.20)
    ridge = band(a,.102,.017)*leg
    dz += .010*np.tanh((z-.005)*35)*ridge
    dx += (a-.10)*leg*(-.09*band(y,.52,.135)+.075*band(y,.19,.084))
    dx += .0045*band(y,.175,.068)*np.sin(82*y+18*z)
    return p+np.stack([sign*dx,dy,dz],axis=1)


def tailor(path, dest):
    header, pts, tris = read(path)
    v = pts["v"]
    p = v[:,:3].astype(float)
    # Keep authored split normals at lapels and hems using the derivative
    # of the actual cut. Joint IDs, weights and UVs are unchanged.
    eps = .00005
    jac = np.stack([(shape(path.stem,p+e)-shape(path.stem,p-e))/(2*eps)
                    for e in np.eye(3)*eps], axis=2)
    v[:,:3] = shape(path.stem,p)
    v[:,3:6] = unit(np.einsum("nji,nj->ni",np.linalg.inv(jac),v[:,3:6]))
    v[:,6:9] = unit(np.einsum("nij,nj->ni",jac,v[:,6:9]))
    if not np.isfinite(v).all() or np.max(np.linalg.norm(v[:,:3]-p,axis=1))>.05:
        raise ValueError(path)
    dest.write_bytes(header+pts.tobytes()+tris.tobytes())


def hair_image(path):
    if path.suffix==".rgba":
        image = Image.frombytes("RGBA",(512,512),path.read_bytes()[:512*512*4]).resize((1024,1024))
    else:
        with Image.open(path) as source:
            image = source.convert("RGBA").resize((1024,1024),Image.Resampling.LANCZOS)
    # The original colour maps include painted highlights running across
    # entire sheets. Reduce the broad band but keep high-frequency fibres.
    detail = np.array(image.convert("L"),dtype=np.float32)
    base = np.array(image.convert("L").filter(ImageFilter.GaussianBlur(13)),dtype=np.float32)
    pigment = np.clip(55+.47*(base-70)+1.06*(detail-base),18,129)
    rgba = np.array(image)
    rgba[:,:,:3] = pigment[:,:,None]*[1.19,.92,.73]
    return Image.fromarray(rgba)


def lock_image():
    rng = np.random.default_rng(1920)
    x,y = np.meshgrid(np.arange(512),np.arange(512)/511.)
    u = x%64
    fibre = np.zeros_like(y)
    opacity = np.zeros_like(y)
    for _ in range(29):
        t = rng.uniform(-29,29,(1,8)).repeat(64,axis=1)
        bend = rng.uniform(-4,4,(1,8)).repeat(64,axis=1)
        dist = u-(32+t*(1-.6*y)+bend*np.sin(np.pi*y))
        line = np.exp(-dist*dist/1.9) * np.clip((rng.uniform(.60,1.02,(1,8)).repeat(64,axis=1)-y)*22,0,1)
        fibre += line*rng.uniform(29,86)
        opacity += line
    value = fibre / np.maximum(.001,opacity)
    return Image.fromarray(np.stack([value*1.15,value*.91,value*.75,
                                      np.clip(opacity*235,0,255)],axis=2).astype("uint8"))


def locks(path, dest):
    header, pts, tris = read(path)
    rng = np.random.default_rng(413)
    p = pts["v"][tris,:3].astype(float)
    normals = unit(pts["v"][tris,3:6].mean(axis=1))
    area = np.linalg.norm(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]),axis=1)
    # Root each tapered card on an outward-facing triangle of the selected
    # haircut. Use the same head weights as the underlying export.
    centre = p.mean(axis=1)
    outward = unit(centre-[0,1.776,-.045])
    area *= ((normals*outward).sum(axis=1)>.45) & (centre[:,1]>1.692)
    edge = (centre[:,2]<-.115) & (centre[:,1]<1.85)
    area[edge] *= 3.5
    count = 910
    which = rng.choice(len(tris),count,p=area/area.sum())
    root = (p[which]*rng.dirichlet([1,1,1],count)[:,:,None]).sum(axis=1)
    n = normals[which]
    top = np.clip((root[:,1]-1.803)/.085,0,1)
    flow = np.stack([-.25+.96*top,-1+.86*top,.48-.40*top],axis=1)
    flow += rng.normal(0,.14,(count,3))
    forward = unit(flow-n*(flow*n).sum(axis=1,keepdims=True))
    across = unit(np.cross(forward,n))
    # Shorter at the temples. Avoid dropping broad strips across the brow.
    length = rng.uniform(.009,.024,(count,1))
    length[(root[:,2]<-.092) & (root[:,1]<1.865)] *= .73
    width = rng.uniform(.0007,.0024,(count,1))
    height = rng.uniform(.0017,.0054,(count,1))
    rng_uv = rng.integers(0,8,count)
    cards = np.zeros((count,5,2),dtype=vertex)
    cards["j"][:,:,:,0] = 4
    cards["w"][:,:,:,0] = 1
    for row,t in enumerate(np.linspace(0,1,5)):
        mid = root+forward*(t*length)+n*(height*np.sin(2.2*t)-.001-.002*t*t)
        for k,side in enumerate((-1,1)):
            v = cards["v"][:,row,k]
            v[:,:3] = mid+side*across*width*(1-.47*t)
            v[:,3:6] = unit(n+.14*side*across)
            v[:,6:9] = across
            v[:,9] = -1
            v[:,10] = (rng_uv+.50+.48*side)/8
            v[:,11] = .005+.99*t
    indices = np.arange(count*10,dtype="<u4").reshape(-1,10)[:,:8:2].reshape(-1,1)
    indices = (indices+np.array([0,1,2,2,1,3],dtype="<u4")).astype("<u4")
    head = bytearray(header[:32*19])
    struct.pack_into("<3I",head,8,cards.size,indices.size,1)
    struct.pack_into("<2I",head,32*18,0,indices.size)
    dest.write_bytes(head+cards.tobytes()+indices.tobytes())



def portrait(path):
    # Use the clean male freckles atlas for the everyday portrait. Retain
    # pore-scale relief at low strength. Do not transfer the Aksel wound.
    with Image.open(path) as source:
        im=source.convert("RGB")
    if path.name.endswith("_NRM.png"):
        surface=Image.blend(Image.new("RGB",im.size,(128,128,255)),im,.31)
        return surface.resize((1024,1024),Image.Resampling.LANCZOS).convert("RGBA")
    if path.name.endswith("_SPEC.png"):
        surface=Image.blend(Image.new("RGB",im.size,(94,94,94)),im,.30)
        return surface.resize((1024,1024),Image.Resampling.LANCZOS).convert("RGBA")
    rgb=np.array(im.resize((2048,2048),Image.Resampling.LANCZOS),dtype=float)
    return Image.fromarray(np.clip(rgb*[.92,.92,.925],0,255).astype("uint8")).convert("RGBA")


def eyes(path, dest):
    # The MPFB HD eyes have a second transparent corneal shell packed
    # onto a black circle in the corner of the colour atlas. The game has
    # an opaque eye pass with its own corneal highlight. Keep the iris layer.
    original, pts, tris = read(path)
    header=bytearray(original)
    shell = (pts["v"][:,10:]>.87).all(axis=1)
    if not .4 < shell[tris].all(axis=1).mean() < .6:
        raise ValueError("Unexpected eye atlas")
    keep = ~shell[tris].all(axis=1)
    if shell[tris[keep]].any() or not keep.any():
        raise ValueError("Cornea and iris UV islands overlap")
    indices = tris[keep]
    struct.pack_into("<I",header,12,indices.size)
    struct.pack_into("<I",header,32*18+4,indices.size)
    dest.write_bytes(header+pts.tobytes()+indices.tobytes())


def sleeve(path):
    with Image.open(path) as image:
        grey = image.convert("RGB").convert("L").resize((1024,1024),Image.Resampling.LANCZOS)
    a = np.asarray(grey,dtype=float)
    a = np.clip(104+(a-a.mean())*.72,42,156)
    return Image.fromarray(np.stack([a*.83,a*.95,a*1.07,a*0+255],axis=2).astype("uint8"))


def coverage(path, glb, suit, dest):
    # compile_people retains the source vertex order, even under the clothes.
    # Restore the original face list, then apply this pattern's coverage mask.
    import json
    original, pts, visible = read(path)
    header=bytearray(original)
    blob=glb.read_bytes()
    n=struct.unpack_from("<I",blob,12)[0]
    g=json.loads(blob[20:20+n])
    part=g["meshes"][0]["primitives"][0]
    if g["accessors"][part["attributes"]["POSITION"]]["count"]!=len(pts):
        raise ValueError("Body topology changed")
    a=g["accessors"][part["indices"]]
    view=g["bufferViews"][a["bufferView"]]
    offset=28+n+view.get("byteOffset",0)+a.get("byteOffset",0)
    tris=np.frombuffer(blob,{5121:"u1",5123:"<u2",5125:"<u4"}[a["componentType"]],a["count"],offset)
    tris=tris.astype("<u4").reshape(-1,3)
    if not set(map(tuple,visible)).issubset(set(map(tuple,tris))):
        raise ValueError("Body index buffer no longer matches the original")
    p=pts["v"][:,:3]
    x,y,z=p.T.copy()
    ax=np.abs(x)
    # The shirt is open, the other collars are progressively higher.
    floor=(1.385,1.493,1.462)[suit]
    half=(.098,.077,.085)[suit]
    reach=(1.033,1.061,1.046)[suit]
    neck=(y>1.513)&(ax<.128)
    bib=(y>floor)&(ax<half)&(z<-.025)
    sleeve=(ax>.135)&(y<reach)&(y>.946)&np.isin(pts["j"][:,0],[6,7,9,10])
    # Tuck outer shoulder and wrist rings inside the garment while keeping
    # original skin weights. The head, fingertips and palm fit are untouched.
    lateral=np.clip((ax-.068)/.05,0,1)*np.clip((1.638-y)/.066,0,1)*neck
    p[:,1]-=.042*lateral
    p[:,2]*=1-.12*lateral-.058*np.clip((1.524-y)/.090,0,1)*bib
    shrink=np.clip((y-.979)/.041,0,1)*sleeve*.28
    p[:,0]+=(.215*np.sign(x)-x)*shrink
    p[:,2]*=1-shrink
    allowed=(neck|bib|sleeve)
    allowed[visible.reshape(-1)]=True
    faces=tris[allowed[tris].all(axis=1)]
    if len(faces)<=len(visible):
        raise ValueError("Empty coverage extension")
    struct.pack_into("<I",header,12,faces.size)
    struct.pack_into("<I",header,32*18+4,faces.size)
    dest.write_bytes(header+pts.tobytes()+faces.tobytes())


def cloth_base(path):
    # Preserve the seam and fold shading. Reduce printed contrast so the
    # newly selected cloth is visible, including at low mip levels.
    im=Image.frombytes("RGBA",(1024,1024),path.read_bytes()[:1024**2*4])
    luma=np.array(im.convert("L"),dtype=float)
    if path.stem=="fskirt":
        luma=125+.10*(luma-95)
    elif path.stem=="fday":
        luma=144+.18*(luma-95)
    else:
        luma=np.clip(luma*1.32,24,144)
    rgb=np.clip(luma[:,:,None]*[1.,.96,.9],0,255).astype("uint8")
    return Image.fromarray(rgb).convert("RGBA")


def wood_image(path):
    # Wood094 from the existing CC0 timber library. The game material rotates
    # the grain, so the tangent normal axes turn with the sampled UVs.
    with Image.open(path) as source:
        im=source.convert("RGB").resize((1024,1024),Image.Resampling.LANCZOS)
    a=np.array(im,dtype=float)
    if path.stem=="normal":
        a=np.stack([128-.61*(a[:,:,1]-128),128-.61*(a[:,:,0]-128),a[:,:,2]],axis=2)
    elif path.stem=="roughness":
        a=np.stack([np.full_like(a[:,:,0],255),78+.59*a[:,:,0],np.zeros_like(a[:,:,0])],axis=2)
    else:
        a=(a-a.mean(axis=(0,1)))*1.52+a.mean(axis=(0,1))
    return Image.fromarray(np.clip(a,0,255).astype("uint8")).convert("RGBA")
