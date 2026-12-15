"""Rig the owner's standing animals by measuring each one. The sources are only read. Output: one skinned mesh,
one texture and one set of pivots per species, all in metres, facing -Z, on the field rig's twelve joints."""
import hashlib, io, json, struct, sys
from pathlib import Path

import numpy as np
from PIL import Image

SOURCE=Path('D:/Downloads/animals')
# name: source file, height of the back in metres, gait
SPECIES={
    'roe':('roe-deer',.70,'walk'),'axis':('axis-deer',.90,'walk'),'sika':('sika-deer',.95,'walk'),
    'whitetail':('white-tailed-deer-buck',.97,'walk'),'mule':('mule-deer-buck',1.02,'walk'),
    'moose':('moose',1.90,'walk'),'boar':('wild-boar',.82,'walk'),
    'graywolf':('gray-wolf',.78,'walk'),'whitewolf':('white-wolf',.82,'walk'),'eurowolf':('wolf',.76,'walk'),
    'redwolf':('red-wolf',.68,'walk'),'grayfox':('gray-fox',.37,'walk'),'kitfox':('kit-fox',.29,'walk'),
    'earfox':('bat-eared-fox',.34,'walk'),'maned':('maned-wolf',.85,'walk'),'bobcat':('bobcat',.50,'walk'),
    'blackbear':('black-bear',.88,'walk'),'grizzly':('grizzly-bear',1.12,'walk'),
    'badger':('european-badger',.30,'walk'),'honeybadger':('honey-badger',.28,'walk'),'raccoon':('raccoon',.30,'walk'),
    'skunk':('striped-skunk',.19,'walk'),'otter':('river-otter',.24,'walk'),'hedgehog':('european-hedgehog',.14,'walk'),
    'porcupine':('north-american-porcupine',.33,'walk'),
    'hare':('european-brown-hare',.30,'hop'),'mountainhare':('mountain-hare',.28,'hop'),
    'snowshoe':('snowshoe-hare',.27,'hop'),'cottontail':('cottontail-rabbit',.20,'hop'),
}


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-8)

def fade(a,b,v):
    t=np.clip((v-a)/(b-a),0,1)
    return t*t*(3-2*t)

def load(path):
    blob=path.read_bytes()
    size,=struct.unpack_from('<I',blob,12)
    doc=json.loads(blob[20:20+size])
    start=28+size
    def view(i):
        v=doc['bufferViews'][i]
        at=start+v.get('byteOffset',0)
        return blob[at:at+v['byteLength']]
    def read(i):
        a=doc['accessors'][i]
        width=dict(SCALAR=1,VEC2=2,VEC3=3,VEC4=4)[a['type']]
        kind={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        assert 'byteStride' not in doc['bufferViews'][a['bufferView']]
        return np.frombuffer(view(a['bufferView']),kind,width*a['count'],a.get('byteOffset',0)).reshape(-1,width)
    mesh,=doc['meshes']
    prim,=mesh['primitives']
    assert not any(k in n for n in doc['nodes'] for k in ('matrix','rotation','scale','translation'))
    attr=prim['attributes']
    p,n=(read(attr[k]).astype(float)*[-1,1,-1] for k in ('POSITION','NORMAL'))
    tex=doc['textures'][doc['materials'][prim['material']]['pbrMetallicRoughness']['baseColorTexture']['index']]['source']
    image=Image.open(io.BytesIO(view(doc['images'][tex]['bufferView'])))
    return p,unit(n),read(attr['TEXCOORD_0']),read(prim['indices']).reshape(-1,3).astype('<u4'),image,hashlib.sha256(blob).hexdigest()


def measure(p,back_m,hop):
    """Scale to the animal's real back height and find its legs, belly, neck, head and tail."""
    p=p.copy()
    p[:,1]-=p[:,1].min()
    def legs(q,high):
        foot=q[(q[:,1]>.03*high)&(q[:,1]<.16*high)]
        zs=np.percentile(foot[:,2],[10,90])
        for _ in range(20):
            rear=np.abs(foot[:,2]-zs[1])<np.abs(foot[:,2]-zs[0])
            zs=np.array([foot[~rear,2].mean(),foot[rear,2].mean()])
        mid=(foot[~rear,0].mean()+foot[rear,0].mean())/2
        return foot,rear,zs,mid
    # The back is the top of the body between the legs. Antlers, ears and a raised tail do not count.
    high=p[:,1].max()
    for _ in range(3):
        _,_,zs,mid=legs(p,high)
        trunk=p[(p[:,2]>zs[0]+.5*(zs[1]-zs[0]))&(p[:,2]<zs[0]+.8*(zs[1]-zs[0]))]
        high=np.percentile(trunk[:,1],99)
    p[:,0]-=mid
    p/=high   # 1 is the back from here on
    foot,rear,zs,_=legs(p,1)
    p[:,2]-=zs.mean()
    zs=zs-zs.mean()
    gap=zs[1]-zs[0]
    body=p[(p[:,2]>zs[0]+.38*gap)&(p[:,2]<zs[0]+.62*gap)]
    belly=float(np.clip(np.percentile(body[:,1],1.5),.16,.62))
    # Follow each leg from the foot to the belly.
    levels=np.linspace(.06,max(belly,.2),9)
    track=np.zeros((4,9,3))
    for k in range(4):
        side=-1 if k%2==0 else 1
        z=zs[k//2]
        at=None
        for i,y in enumerate(levels):
            band=p[np.abs(p[:,1]-y)<.035]
            band=band[(band[:,0]*side>0)&(np.abs(band[:,2]-(z if at is None else at[2]))<(.30*gap if at is None else .17))]
            if len(band)>5:
                c=(np.percentile(band,5,axis=0)+np.percentile(band,95,axis=0))/2
                at=c if at is None else at+np.clip(c-at,-.06,.06)
            if at is None: at=np.array([side*.1,y,z])
            track[k,i]=[at[0],y,at[2]]
    # Where the body turns narrow or shallow behind the hips the tail begins.
    def section(z):
        q=p[(np.abs(p[:,2]-z)<.03)&(p[:,1]>belly)&(p[:,1]<1.02)]
        return np.ptp(np.percentile(q[:,[0,1]],[4,96],axis=0),axis=0) if len(q)>8 else np.zeros(2)
    full=section(zs[0]+.5*gap)
    tail=float(p[:,2].max())
    for z in np.arange(zs[1]+.04,p[:,2].max(),.02):
        s=section(z)
        if s[0]<.42*full[0] or s[1]<.56*full[1]:
            tail=float(z)
            break
    rump=p[(np.abs(p[:,2]-tail)<.05)&(p[:,1]>belly*.7)]
    tail_y=float(np.median(rump[:,1])) if len(rump) else .8
    # The nose is the farthest point forward. The neck runs to the middle of the head behind it.
    front=p[p[:,1]>belly*.75]
    nose=front[np.argsort(front[:,2])[:60]].mean(0)
    near=front[np.linalg.norm(front-nose,axis=1)<.30]
    head=near.mean(0)
    base=np.array([0,max(.72,min(.86,head[1]+.1)) if not hop else .62,zs[0]-.02])
    head[0]=0
    if base[2]-head[2]<.12: base[2]=head[2]+.12
    raised=((p[:,1]>1.16)&(p[:,2]>zs[0]+.75*gap)).mean()>.02
    return p,dict(raised=raised,belly=belly,zs=zs,gap=gap,track=track,levels=levels,tail=tail,tail_y=tail_y,nose=nose,head=head,base=base)


def weigh(p,m,hop=False):
    x,y,z=p.T
    w=np.zeros((len(p),12))
    way=m['head']-m['base']
    t=((p-m['base'])@way)/(way@way)
    high=max(1.1,m['head'][1]+.12)
    up=fade(high,high+.12,y)*fade(m['zs'][0]+.45,m['zs'][0]+.3,z)     # ears and antlers go with the head
    t=t+up*np.maximum(0,1.2-t)
    level=way[2]**2/(way@way)                                  # how much the neck lies forward rather than up
    fore=np.maximum(fade(.04,.46,t)*fade(m['zs'][0]+.10,m['zs'][0]-.10,z),up)
    chin=fade(.60,.95,t)
    # Legs: the nearest one, up to just above the belly.
    d=np.zeros((len(p),4))
    for k in range(4):
        cx,cz=(np.interp(y,m['levels'],m['track'][k,:,i]) for i in (0,2))
        d[:,k]=np.hypot((x-cx)*1.25,z-cz)
    reach=.30*m['gap'] if m['gap']<1 else .30
    share=1/np.maximum(d,.015)**4
    share/=share.sum(1)[:,None]
    leg=fade(m['belly']+.16,m['belly']-.10,y)*fade(reach*1.5,reach*.85,d.min(1))
    if hop:   # sitting: forelegs from the chest, and the long hind feet. The haunches belong to the body.
        middle=m['zs'].mean()
        ahead=fade(middle-.02,middle-.12,z)
        leg=np.where(z<middle,fade(.50,.30,y)*ahead,fade(.17,.08,y)*fade(middle+.02,middle+.12,z))
        left=fade(.02,-.02,x)
        share=np.stack((ahead*left,ahead*(1-left),(1-ahead)*left,(1-ahead)*(1-left)),axis=1)
    raised=fade(1.04,1.16,y)*fade(m['zs'][0]+.55*m['gap'],m['zs'][0]+.75*m['gap'],z)
    tail=np.maximum(fade(m['tail']-.02,m['tail']+.12,z),raised)
    leg*=1-tail
    fore*=(1-tail)*(1-leg)
    lower=np.where(z<m['zs'].mean(),fade(.20,.12,y),0) if hop else fade(.60*m['belly'],.40*m['belly'],y)
    w[:,1]=fore*(1-chin)
    w[:,2]=fore*chin
    w[:,3]=tail
    for k in range(4):
        w[:,4+2*k]=leg*share[:,k]*(1-lower)
        w[:,5+2*k]=leg*share[:,k]*lower
    w[:,0]=np.maximum(0,1-w[:,1:].sum(1))
    return w/w.sum(1)[:,None],level


def pivots(m,back_m,hop):
    way=m['head']-m['base']
    out=dict(neck=m['base'],head=m['base']+way*.66,tail=np.array([0,m['tail_y'],m['tail']]))
    track=lambda k,y: np.array([np.interp(y,m['levels'],m['track'][k,:,0]),y,np.interp(y,m['levels'],m['track'][k,:,2])])
    out['hip']=[track(k,m['belly']) + [0,.06,0] for k in range(4)]
    out['knee']=[track(k,m['belly']*.5) for k in range(4)]
    if hop:
        out['hip']=[np.array([s*.1,.40,m['zs'][0]+.04]) for s in (-1,1)]+[np.array([s*.16,.09,m['zs'][1]+.16]) for s in (-1,1)]
        out['knee']=[np.array([s*.1,.16,m['zs'][0]]) for s in (-1,1)]+out['hip'][2:]
    if m['raised']: out['tail']=np.array([0,.80,m['zs'][1]+.12])
    # How far the neck and then the head bend to feed: the neck down and forward, the face steeper.
    def turn(v,about,by):
        c,s=np.cos(by),np.sin(by)
        d=v-about
        return about+np.array([d[0],d[1]*c+d[2]*s,-d[1]*s+d[2]*c])
    rise=lambda v: np.arctan2(v[1],-v[2])
    neck,face=rise(way),rise(m['nose']-out['head'])
    for down in np.radians(np.arange(56,0,-2)):
        bow=max(0,neck+down)
        dip=float(np.clip(face+down+.2-bow,-.95,.8))
        if turn(turn(m['nose'],out['head'],dip),m['base'],bow)[1]>.03: break
    if hop: bow,dip=min(bow,.80),.30
    elif m['belly']<.3: bow=min(bow,1.1)
    return {k:(np.array(v)*back_m).round(4).tolist() for k,v in out.items()}|dict(graze=round(float(bow),3),dip=round(dip,3),
        back=back_m,belly=round(m['belly']*back_m,4),length=round(float((m['tail']-m['nose'][2])*back_m),3),hop=int(hop))


def pack(target):
    target.mkdir()
    rigs,sources={},{}
    for name,(file,back,gait) in SPECIES.items():
        p,n,uv,ix,image,digest=load(SOURCE/(file+'.glb'))
        p,m=measure(p,back,gait=='hop')
        w,_=weigh(p,m,gait=='hop')
        rigs[name]=pivots(m,back,gait=='hop')
        sources[file+'.glb']=digest
        p=p*back
        tangent=unit(np.cross(np.eye(3)[np.abs(n).argmin(1)],n))
        ids=np.argsort(-w,axis=1)[:,:4]
        weights=np.take_along_axis(w,ids,axis=1)
        buf=np.empty(len(p),dtype=[('base','<f4',12),('j','<u2',4),('w','<f4',4)])
        buf['base']=np.column_stack((p,n,tangent,np.ones(len(p)),uv))
        buf['j']=ids
        buf['w']=weights/weights.sum(1)[:,None]
        assert np.isfinite(buf['base']).all() and np.isfinite(buf['w']).all() and ix.max()<len(p)
        with (target/(name+'.skm')).open('xb') as f:
            f.write(struct.pack('<4s7I',b'SKM1',1,len(p),ix.size,1,12,0,0))
            for i in range(12): f.write(struct.pack('32s',f'{name}_{i}'.encode()))
            f.write(struct.pack('<II6f',0,ix.size,1,1,1,1,0,.74))
            f.write(buf.tobytes())
            f.write(ix.tobytes())
        size=1024 if back>.6 else 512
        with (target/(name+'.rgba')).open('xb') as f:
            im=image.convert('RGBA').resize((size,size),Image.Resampling.LANCZOS)
            while True:
                f.write(im.tobytes())
                if im.width==1: break
                im=im.resize((im.width//2,)*2,Image.Resampling.BOX)
        rigs[name]['texture']=size
        print(name,rigs[name],flush=True)
    (target/'rig.json').write_text(json.dumps(rigs,separators=(',',':')),encoding='utf8')
    (target/'sources.json').write_text(json.dumps(sources,indent=1),encoding='utf8')
    (target/'index.json').write_text(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(target.iterdir())},separators=(',',':')),encoding='utf8')


if __name__=='__main__':
    pack(Path(sys.argv[1]))
