"""North-up orthographic survey. Reads only verified installed tiles, never starts a download."""
from functools import lru_cache
import io
import math
import json
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy import ndimage as ndi
import expedition_ground as earth
import globe

WIDTH, HEIGHT = 1440, 810
CX, CY, R = 700, 408, 309
VIEW = CX, CY, R
HOME = earth.location(*earth.ANCHOR)
LOCAL = 3200.
MAX_ZOOM = 16384.
WORLD_COVER = 'c5be63c29f08db25ce8d44e313c6ed1292dc642fd27badc7bd813b7c88fe973f'


def centre_on(point, x, y, zoom, fallback):
    """Solve globe.project for the centre keeping point at x,y, including wraparound."""
    east, north = (x-CX)/(R*zoom), (CY-y)/(R*zoom)
    lat, lon = map(math.radians,point)
    depth = 1-east*east-north*north
    out = math.cos(lat)**2-east*east
    if depth < 0 or out < 0:
        return fallback
    z = math.copysign(math.sqrt(out), math.cos(lon-math.radians(fallback[1])))
    b = math.degrees(math.atan2(math.sin(lat),z)-math.atan2(north,math.sqrt(depth)))
    if abs(b)>90:
        return fallback
    return b,globe.wrap(math.degrees(lon-math.atan2(east,z)))


@lru_cache(maxsize=12)
def sources(y,x):
    return earth.sources(y,x,False)[:2]


@lru_cache(maxsize=1)
def cover():
    return earth.checked(earth.LOCAL/'3/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif',WORLD_COVER)


@lru_cache(maxsize=4)
def habitat(pair):
    folder=earth.PILOT if pair==HOME else earth.destination(earth.ROOT/'worlds',*pair)
    meta=earth.NATURE if pair==HOME else json.loads((folder/'world.json').read_bytes())['nature']
    pin=json.loads(earth.checked(folder/'nature/manifest.json',meta).read_bytes())
    path=earth.checked(folder/'nature/habitat.rgba',pin['sha256']['habitat.rgba'])
    return np.fromfile(path,'u1').reshape(1025,1025,4)


def read_window(path, lat, lon, nearest=False):
    import rasterio
    from rasterio.windows import Window
    with rasterio.open(path) as src:
        tr=src.transform
        col=(lon-tr.c)/tr.a-.5
        row=(lat-tr.f)/tr.e-.5
        left=max(0,int(col.min())-1)
        top=max(0,int(row.min())-1)
        w=min(src.width-left,int(col.max())+3-left)
        h=min(src.height-top,int(row.max())+3-top)
        if min(w,h)<=0:
            raise ValueError("outside survey")
        # Bound the temporary array even for a whole degree.
        oh,ow=min(1280,h),min(1600,w)
        a=src.read(1,window=Window(left,top,w,h),out_shape=(oh,ow))
        return ndi.map_coordinates(a,[(row-top+.5)*oh/h-.5,(col-left+.5)*ow/w-.5],
                                   order=0 if nearest else 1,mode='nearest')


def sample(lat,lon,pair):
    """Height, water mask, woodland and coverage. Prefer actual habitat at a prepared pin."""
    alt=np.zeros(lat.shape,'f4')
    water=np.zeros_like(alt)
    trees=np.zeros_like(alt)
    valid=np.zeros(lat.shape,bool)
    codes=np.floor(lat).astype('i4')*360+np.floor(lon).astype('i4')+180
    for code in np.unique(codes):
        y,x=divmod(int(code),360)
        x-=180
        if y>=90 or y< -90 or ((y,x)!=(54,-4) and not (earth.CACHE/earth.tile_name(y,x)/'source.json').is_file()):
            continue
        try:
            dem,mask=sources(y,x)
            take=codes==code
            a,b=lat[take],lon[take]
            alt[take]=read_window(dem,a,b)
            water[take]=read_window(mask,a,b,True)>0
            valid[take]=(alt[take]>=-500)&(alt[take]<=9000)
            if (y,x)==(54,-4):
                trees[take]=read_window(cover(),a,b,True)==10
            else:
                trees[take]=.36*np.clip((68-np.abs(a)-np.maximum(alt[take],0)*.012)*.2,0,1)
        except (OSError,ValueError,KeyError):
            continue
    for pin in dict.fromkeys([HOME,pair]):
        if not pin:
            continue
        x=((lon-pin[1]+180)%360-180)*math.cos(math.radians(pin[0]))*111320
        z=(pin[0]-lat)*111320
        take=(abs(x)<2048)&(abs(z)<2048)
        if not np.any(take):
            continue
        try:
            h=habitat(pin)
        except (OSError,ValueError,KeyError):
            continue
        row,col=(512+z[take]/4).astype(int),(512+x[take]/4).astype(int)
        trees[take]=h[row,col,0]/255
        water[take]=h[row,col,3]>=91
    return alt,water,trees,valid


@lru_cache(maxsize=1)
def marble():
    return np.array(Image.open(io.BytesIO(globe.texture())).convert("RGB"))


def climate(point,elev=0):
    # Mirror Expedition::climateZone, using the same three by three land sample.
    if point==HOME:
        return 'Temperate forest'
    lat,lon=point
    u,v=globe.texture_uv(lat,lon)
    rgb=marble()[np.clip(int(v*1024)+np.arange(-1,2),0,1023)[:,None],
                 (int(u*2048)+np.arange(-1,2))%2048].reshape(-1,3).astype(int)
    r,g,b=rgb.T
    land=rgb[(b<=r+20)|(b<=g+10)]
    light,sand=70,15
    if len(land):
        r,g,b=np.sort(land,axis=0)[len(land)//2]
        light,sand=(r+g+b)//3,r-b
    a=abs(lat)
    if (light>150 and abs(sand)<35) or (a>74 and light>120): return "Ice"
    if a>68 or elev>max(0,min(4000,5200-a*75))+250: return "Tundra"
    if light>92 and sand>48 and a<48: return "Desert"
    if light>80 and sand>30: return "Grassland" if a>=24 else "Savanna"
    if a<24: return "Tropical forest" if light<50 else "Savanna"
    if a>=50 and (a>=56 or lon>35 or lon< -60): return "Boreal forest"
    return "Temperate forest" if light<75 else "Grassland"


def plate(h,w,t):
    """A north-facing engraved profile of the sampled ground, with water and canopy."""
    rng=np.random.default_rng(700)
    yy,xx=np.mgrid[:132,:322]
    data=np.full((132,322),190.,'f4')+yy*.28
    span=max(65,float(np.ptp(h)))
    for j in range(162):
        y=np.clip((np.arange(322)-161)*(.82-.003*j)+161,0,321).astype(int)
        line=h[j,y]
        top=51+(line[161]-line)*86/span+j*.56
        trees=t[j,y]*rng.uniform(1,6,len(y))
        ridge=top-trees
        shade=148-j*.53+np.clip(np.gradient(line)*5,-45,45)-trees*9
        shade=np.where(w[j,y]>.5,158+rng.normal(0,9)+rng.normal(0,7,322),shade)
        data=np.where(yy>=ridge,shade,data)
    data+=rng.normal(0,7,data.shape)-((xx-160)**2/1200+(yy-66)**2/400)
    return ImageOps.colorize(Image.fromarray(np.clip(data,0,255).astype('u1')),'#160e08','#ffe6bb')


@lru_cache(maxsize=10)
def describe(point):
    lat,lon=point
    rows,cols=np.mgrid[-161:162,-161:161]
    ns=lat-rows*7./111320
    ew=lon+cols*7./max(100.,111320*math.cos(math.radians(lat)))
    h,w,t,ok=sample(ns,ew,point)
    zone=climate(point,int(h[161,161]))
    rough='Unsurveyed'
    fresh='Unsurveyed'
    image=None
    if ok.all():
        variation=np.percentile(h,95)-np.percentile(h,5)
        rough='Mountains' if variation>350 else 'Steep hills' if variation>170 else 'Rolling ground' if variation>35 else 'Low relief'
        fresh='Water mapped' if np.any(w>.5) else 'Unconfirmed'
        image=plate(h,w,t)
    latitude=abs(lat)
    temp='Polar' if zone in ('Ice','Tundra') else 'Hot & dry' if zone=='Desert' else 'Tropical' if latitude<24 else 'Cool' if latitude>50 else 'Temperate'
    grade='Extreme' if zone in ('Ice','Desert') else 'Hard' if latitude>60 or h[161,161]>1400 else 'Gentle' if point==HOME else 'On arrival'
    return image,[zone,fresh,'Unsurveyed',rough,temp,grade]


def projection(centre,zoom,step):
    # Float64 avoids a 0.5 m quantisation error at high latitudes.
    y,x=np.mgrid[:HEIGHT:step,:WIDTH:step]
    e,n=(x-CX)/(R*zoom),(CY-y)/(R*zoom)
    rr=1-e*e-n*n
    depth=np.sqrt(np.maximum(0,rr))
    b=math.radians(centre[0])
    up=math.cos(b)*n+math.sin(b)*depth
    out=math.cos(b)*depth-math.sin(b)*n
    lat=np.degrees(np.arctan2(up,np.hypot(e,out)))
    lon=(np.degrees(np.arctan2(e,out))+centre[1]+180)%360-180
    return lat,lon,depth


def engraved(h,water,trees,step,zoom):
    m=6371000/(R*zoom)*step
    h=ndi.gaussian_filter(h,max(.6,10/m))
    dy,dx=np.gradient(h,m)
    sunlight=np.clip((dx+dy)*.57,-.34,.19)
    spacing=max(10,5*2**round(math.log2(max(2,m*.6))))
    gap=np.abs((h+spacing*.5)%spacing-spacing*.5)/(m*np.hypot(dy,dx)+.001)
    line=np.clip(1.12-gap,0,1)
    y,x=np.indices(h.shape,dtype='f4')
    hatch=(np.sin((x*.82+y*.72)*step+h*.11)>0.38)*np.clip(np.hypot(dx,dy)*1.8,0,1)
    cover=ndi.gaussian_filter(trees,1.)
    shore=ndi.gaussian_filter(water,max(.85,min(3,10/m)))
    grain=np.random.default_rng(15).normal(0,1,h.shape).astype('f4')
    tint=np.clip(cover*1.12+cover*grain*.25,0,1)
    rgb=np.array([207,174,117],'f4')-tint[:,:,None]*np.array([113,80,75],'f4')
    shade=1+sunlight-.33*line-.17*hatch+.045*grain
    rgb*=shade[:,:,None]
    sea=np.array([89,119,120],'f4')+(grain*6+np.sin(y*1.3+np.sin(x*.26)*.5)*7)[:,:,None]
    k=np.clip(shore*3-.95,0,1)
    rgb+=(sea-rgb)*k[:,:,None]
    rgb*=1-(.52*np.exp(-abs(shore-.47)*9))[:,:,None]
    out=Image.fromarray(rgb.clip(0,255).astype('u1'))
    if step==1 and zoom>=700:
        d=ImageDraw.Draw(out,'RGBA')
        rng=np.random.default_rng(64)
        xx,yy=rng.integers([3,5],[WIDTH-3,HEIGHT-3],size=(34000,2)).T
        use=(cover[yy,xx]>.4)&(shore[yy,xx]<.3)
        for i,j in zip(xx[use].tolist(),yy[use].tolist()):
            d.line([(i-2,j),(i,j-4),(i+2,j)],(42,43,19,154))
            d.line((i,j-3,i,j+1),(46,39,16,158))
    return out


def render(centre,zoom,fast,pair):
    step=5 if fast else 1
    # Sample the overview more coarsely in the absence of high-resolution tiles.
    lat,lon,z=projection(centre,zoom,step)
    m=marble()
    red,green,blue=m[np.minimum(1023,((90-lat)*1024/180).astype(int)),((lon+180)*2048/360).astype(int)%2048].astype('f4').transpose(2,0,1)
    water=(blue>red+10)&(blue>green+7)
    land=np.clip(135+red*.36-green*.11,118,226)
    ocean=np.clip(blue*.22+88,80,134)
    rgb=np.stack([np.where(water,ocean*.72,land+25),np.where(water,ocean*1.05,land+6),
                  np.where(water,ocean*1.10,land-52)],axis=-1)
    if zoom<240:
        grid=15 if zoom<4 else 5 if zoom<14 else 1 if zoom<60 else .25
        strokes=np.minimum(abs((lon+grid*.5)%grid-grid*.5),abs((lat+grid*.5)%grid-grid*.5))
        rgb*=(.78+.28*z-.13*(strokes<.075/zoom*step))[:,:,None]
    else:
        grid=2**(-round(math.log2(zoom/34)))
        strokes=np.minimum(abs((lon+grid*.5)%grid-grid*.5),abs((lat+grid*.5)%grid-grid*.5))
        rgb[:]=[190,166,124]
        rgb[strokes<.077/zoom*step]=[156,130,94]
    rgb[z<=0]=[45,29,19]
    out=Image.fromarray(rgb.clip(0,255).astype('u1'))
    covered=False
    if zoom>=180:
        h,w,t,v=sample(lat,lon,pair)
        if v.any():
            detail=engraved(h,w,t,step,zoom)
            fade=np.clip((zoom-180)/110,0,1)
            out.paste(detail,mask=Image.fromarray((v*255*fade).astype('u1')))
            covered=bool(v[v.shape[0]//2,v.shape[1]//2])
    if step!=1:
        out=out.resize((WIDTH,HEIGHT),Image.Resampling.BILINEAR)
    return out,covered
