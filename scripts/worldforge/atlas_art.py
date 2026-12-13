"""Offline expedition atlas. Display coordinates are in the 1440 x 810 design space."""
from functools import lru_cache
import io
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageTk

import expedition_ground as earth
import globe

ART = Path(__file__).with_name("art")
PAPER, GOLD, DIM = "#ffeccc", "#ffc166", "#c6b59c"
CX, CY, R = 720, 369, 294
VIEW = (CX, CY, R)
HOME = earth.location(*earth.ANCHOR)
PRESETS = {HOME: ("Holme Wood", "Loweswater, England", 11),
           (54.6, -3.4): ("Lake District", "Cumbria, England", 8),
           (46.5982, 7.9075): ("Bernese Alps", "Switzerland", 9)}


@lru_cache(maxsize=64)
def font(size, family="segoeui"):
    return ImageFont.truetype(family+".ttf", size)


def lettering(d, x, y, text, size=16, colour=PAPER, family="segoeui", anchor="lm", width=None):
    f = font(size, family)
    if width:
        limit = len(text)
        while limit and f.getlength(text) > width:
            limit -= 1
            text = text[:limit]+"…"
    d.text((x+1, y+2), text, font=f, anchor=anchor, fill="#090807")
    d.text((x, y), text, font=f, anchor=anchor, fill=colour)


def corners(l, t, r, b, n):
    return [(l+n,t), (r-n,t), (r,t+n), (r,b-n), (r-n,b), (l+n,b), (l,b-n), (l,t+n), (l+n,t)]


def frame(d, box, hot=False, panel=False):
    l,t,r,b = box
    n = 13 if panel else 7
    d.polygon(corners(l-1,t-1,r+1,b+2,n), (6,4,3,210 if not panel else 194))
    d.line(corners(l,t,r,b,n), "#ffb048" if hot else "#997654", 2)
    d.line(corners(l+4,t+4,r-4,b-4,n-2), "#ffdc92" if hot else "#514334")
    if not panel:
        d.polygon(corners(l+3,t+3,r-3,b-3,n-2), (153,73,13,181) if hot else (75,59,43,115))
    d.line((l+n,t,r-n,t), "#ffebad" if hot else "#dac299")
    if hot:
        for j in range(1,6):
            d.line((l+n,b+j,r-n,b+j), (255,127,22,90//j))
        x = (l+r)//2
        d.line((x-29,b,x+29,b), "#ffe898", 2)
        d.polygon([(x,b-5),(x+4,b),(x,b+4),(x-4,b)],"#fff6c6")


def pin(d, x, y):
    for r, alpha in ((36,19),(26,38),(19,65)):
        d.ellipse((x-r,y-r,x+r,y+r), (255,136,12,alpha))
    d.ellipse((x-23,y-23,x+23,y+23), outline="#ffca64", width=1)
    for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)):
        d.line((x+dx*17,y+dy*17,x+dx*32,y+dy*32),"#ffe39c",2)
    d.ellipse((x-13,y-4,x+13,y+4), outline="#ffbd4b", width=2)
    d.polygon([(x,y+1),(x-10,y-15),(x+10,y-15)],"#ffb339")
    d.ellipse((x-11,y-29,x+11,y-7),"#ffac22","#fffcd8",2)
    d.ellipse((x-5,y-23,x+5,y-13),"#773605","#fffac3",2)


@lru_cache(maxsize=4)
def preview(pair):
    """North-up habitat from the approved pilot or the selected camp. Never bake on preview."""
    base = earth.PILOT if pair == HOME else earth.destination(earth.ROOT/"worlds", *pair)
    try:
        doc = json.loads((base/"world.json").read_bytes())
        if pair != HOME and doc["pin"] != list(pair):
            return None
        manifest = earth.checked(base/"nature"/"manifest.json", earth.NATURE if pair == HOME else doc["nature"])
        digest = json.loads(manifest.read_bytes())["sha256"]["habitat.rgba"]
        path = earth.checked(base/"nature"/"habitat.rgba", digest)
        if path.stat().st_size != 1025*1025*4:
            return None
        data = np.fromfile(path, dtype="u1").reshape(1025,1025,4)
        wood, rock, shore, lake = (data[336:688,160:864].astype("f4")/255).transpose(2,0,1)
        col = np.array([155,145,86])-wood[...,None]*[113,76,55]
        for layer, tint in ((rock,[121,109,93]), (shore,[188,166,110]), (lake,[30,83,109])):
            col += layer[...,None]*(tint-col)
        dz,dx = np.gradient(wood-rock*.4+shore*.45)
        col *= (1+np.clip((dx+dz)*2,-.35,.4))[...,None]
        return Image.fromarray(col.clip(0,255).astype("u1")).resize((352,176), Image.Resampling.LANCZOS)
    except (ValueError, KeyError, TypeError, OSError):
        return None


@lru_cache(maxsize=2)
def sphere_grid(r,zoom):
    y,x = np.mgrid[-r:r+1,-r:r+1].astype("f4")/r
    inside = x*x+y*y <= 1
    x, y = x[inside]/zoom, y[inside]/zoom
    z = np.sqrt(np.maximum(0,1-x*x-y*y))
    light = .50+.66*np.maximum(0,-x*.58-y*.50+z*.72)
    rim = (1-z)**3
    haze = rim[:,None]*np.array([59,129,196],"f4")
    return inside, x, -y, z, light[:,None], haze


class Artwork:
    def __init__(self, scale):
        self.scale = scale
        self.labels = ()
        self.globe = np.asarray(Image.open(io.BytesIO(globe.texture())))
        self.dawn = Image.open(ART/"dawn.png").convert("RGB").resize((1440,810),Image.Resampling.LANCZOS)
        self.items = Image.open(ART/"items.png")
        d = ImageDraw.Draw(self.dawn,"RGBA")
        y,x = np.mgrid[-340:341,-340:341]
        glow = Image.new("RGB",(681,681),(89,167,255))
        glow.putalpha(Image.fromarray((178*np.exp(-np.abs(np.hypot(x,y)-R)*.105)).astype("u1")))
        self.dawn.paste(glow,(CX-340,CY-340),glow)
        # Brass compass rose and longitude scale.
        self.icon(self.dawn,8,69,64,78)
        lettering(d,123,51,"Spawn Selection",37,PAPER,"georgiab")
        lettering(d,125,92,"B O B B I N   M I L L     /     W O R L D F O R G E",12,GOLD,"seguisb")
        for i in range(-20,21):
            x = CX+i*12
            y = 37+int((i/20)**2*24)
            d.line((x,y,x,y+(10 if i%5==0 else 5)), "#ba9865" if i%5 else "#ffdeb0")
            if i < 20:
                d.line((x,y+2,x+12,39+int(((i+1)/20)**2*24)),"#947757")
        lettering(d,CX,21,"N",21,GOLD,"georgiab","mm")
        lettering(d,720,777,"Blue Marble   ·   Reto Stockli, NASA/GSFC      /      Places   ·   Natural Earth",13,PAPER,"segoeui","mm")
        frame(d,(24,135,406,659),panel=True)
        frame(d,(1034,135,1416,659),panel=True)
        lettering(d,50,172,"Find a place",24,PAPER,"georgia")
        lettering(d,381,172,"O F F L I N E",12,GOLD,"seguisb","rm")
        frame(d,(46,204,384,249))
        d.ellipse((61,216,76,231),outline=PAPER,width=2)
        d.line((74,229,81,236),PAPER,3)
        lettering(d,50,275,"Search by town, region or country",15,DIM)
        for i, name in enumerate(("LATITUDE", "LONGITUDE")):
            x=46+i*174
            lettering(d,x+5,337,name,13,GOLD,"seguisb")
            frame(d,(x,347,x+164,391))
        lettering(d,215,440,"Q U I C K   L A N D I N G S",13,GOLD,"seguisb","mm")
        for i in (0,1):
            d.line((48+i*262,440,120+i*262,440),"#8f6b45")
        lettering(d,1057,171,"Selected location",24,PAPER,"georgia")
        d.line((1054,199,1396,199),"#866b4c")
        lettering(d,720,693,"Drag to rotate     •     Scroll to zoom     •     Click to pin",17,PAPER,"seguisb","mm")

    def icon(self, image, index, x, y, size):
        u,v = index%4,index//4
        cell = self.items.width/4
        item = self.items.crop(tuple(round(i*cell) for i in (u,v,u+1,v+1)))
        item = item.resize((size,size),Image.Resampling.LANCZOS)
        image.paste(item,(x-size//2,y-size//2),item)

    def photo(self, im):
        if self.scale != 1:
            im = im.resize(tuple(round(v*self.scale) for v in im.size),Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(im)

    def planet(self, centre, pair, dragging=False, zoom=1):
        # Vector version of globe.inverse / texture_uv. Half resolution during drag.
        r = R//2 if dragging else R
        inside, x, y, z, light, haze = sphere_grid(r, zoom)
        b = math.radians(centre[0])
        up = math.cos(b)*y+math.sin(b)*z
        out = math.cos(b)*z-math.sin(b)*y
        lat = np.degrees(np.arctan2(up,np.hypot(x,out)))
        lon = np.degrees(np.arctan2(x,out))+centre[1]
        u = ((lon+180)*(2048/360)).astype("i4")%2048
        v = np.clip((90-lat)*(1024/180),0,1023).astype("i4")
        raw = self.globe[v,u]
        if zoom>1 and not dragging:
            # Blend the four source texels with horizontal wrap at the date line.
            fu=(lon+180)*(2048/360)-.5
            fv=np.clip((90-lat)*(1024/180)-.5,0,1023)
            l,t=np.floor(fu).astype("i4"),np.floor(fv).astype("i4")
            dx,dy=(fu-l.astype("f4"))[:,None],(fv-t.astype("f4"))[:,None]
            def row(j):
                return self.globe[j,l%2048]*(1-dx)+self.globe[j,(l+1)%2048]*dx
            raw=row(t)*(1-dy)+row(np.minimum(t+1,1023))*dy
        ocean = np.maximum(0,raw[:,2].astype("f4")-raw[:,0]-8).clip(0,35)/35
        rgb = raw*light+haze+ocean[:,None]*np.array([0,27,38],"f4")*light
        step=15 if zoom<3 else 5 if zoom<6 else 2
        grid = np.minimum(abs((lon+step/2)%step-step/2),abs((lat+step/2)%step-step/2))
        rgb += np.maximum(0,1-grid*5*zoom)[:,None]*38
        rgba = np.zeros((*inside.shape,4),"u1")
        rgba[inside,:3] = np.clip(rgb,0,255).astype("u1")
        rgba[inside,3] = 255
        im = Image.fromarray(rgba)
        if dragging:
            im = im.resize((2*R+1,2*R+1),Image.Resampling.BILINEAR)
        result = Image.new("RGBA",(2*R+75,2*R+75))
        result.paste(im,(37,37))
        d = ImageDraw.Draw(result)
        d.ellipse((37,37,37+2*R,37+2*R),outline="#9cd8ff",width=2)
        if zoom!=1:
            d.rounded_rectangle((R+6,2*R-11,R+68,2*R+22),radius=9,fill="#12171c",outline="#cf9e61")
            lettering(d,R+37,2*R+4,f"{zoom:g}×",16,GOLD,"seguisb","mm")
        if zoom>=2 and not dragging:
            marked=globe.project(*pair,*centre,CX,CY,R*zoom) if pair else None
            used=[]
            for place in self.labels:
                if abs(place.lat-centre[0])>math.degrees(math.asin(1/zoom)):
                    continue
                pos=globe.project(place.lat,place.lon,*centre,CX,CY,R*zoom)
                if not pos or math.dist(pos,(CX,CY))>R-35:
                    continue
                if marked and abs(pos[0]-marked[0])<110 and abs(pos[1]-marked[1])<55:
                    continue
                if any(abs(pos[0]-x)<122 and abs(pos[1]-y)<46 for x,y in used):
                    continue
                if math.dist((abs(pos[0]-CX)+58,abs(pos[1]-CY)+22),(0,0))>=R:
                    continue
                used.append(pos)
                x,y=pos[0]-CX+R+37,pos[1]-CY+R+37
                d.ellipse((x-3,y-3,x+3,y+3),fill=PAPER,outline="#1f1610")
                lettering(d,x,y-14,place.name,14,PAPER,"seguisb","mm",width=114)
                if len(used)==13:
                    break
        if pair and (spot := globe.project(*pair,*centre,CX,CY,R*zoom)) and math.dist(spot,(CX,CY))<=R+25:
            layer = Image.new("RGB",(74,74))
            # Composite the reticle on the disc without masking the surrounding sky.
            px,py = (round(a-b+R) for a,b in zip(spot,(CX,CY)))
            patch = result.crop((px,py,px+74,py+74))
            layer.paste(patch,mask=patch)
            pin(ImageDraw.Draw(layer,"RGBA"),37,37)
            layer.putalpha(patch.getchannel("A"))
            result.paste(layer,(px,py))
        return self.photo(result)

    def panels(self, pair, place, recent, hits, query, notice, busy):
        im = self.dawn.copy()
        d = ImageDraw.Draw(im,"RGBA")
        buttons = []
        def button(box, action, text="", hot=False, size=17):
            frame(d,box,hot)
            buttons.append((box,action))
            if text:
                l,t,r,b = box
                lettering(d,(l+r)//2,(t+b)//2,text,size,PAPER,"georgia" if hot else "seguisb","mm")
        for i,(point,(name,_,index)) in enumerate(PRESETS.items()):
            x = 45+116*i
            button((x,469,x+108,572),point,hot=pair==point)
            self.icon(im,index,x+54,506,57)
            lettering(d,x+54,550,name,15,PAPER,"seguisb","mm")
        if recent:
            button((46,590,385,638),"recent","Previous landings     ›")
        else:
            lettering(d,215,612,"Each landing keeps its own camp.",15,DIM,"georgiai","mm")
        home = pair == HOME
        visited = bool(pair and (earth.destination(earth.ROOT/"worlds",*pair)/"world.json").is_file())
        title, region, _ = PRESETS.get(pair, (place.name, ", ".join(filter(None,(place.region,place.country))),0)
                                       if place else ("Saved landing" if visited else "Custom pin","Earth",0))
        lettering(d,1057,233,title if pair else "Check coordinates",29,GOLD,"georgia",width=335)
        lettering(d,1058,270,region if pair else "Enter valid decimal degrees",17,PAPER,width=332)
        if pair:
            lat,lon = pair
            coords = f"{abs(lat):.7f}° {'S' if lat<0 else 'N'}     {abs(lon):.7f}° {'W' if lon<0 else 'E'}"
            lettering(d,1058,302,coords,16,DIM,"seguisb")
        # A preflight estimate only. The game replaces it with a count on loaded ground.
        if pair:
            u,v = globe.texture_uv(*pair)
            red,green,blue = map(int,self.globe[min(1023,int(v*1024)),int(u*2048)%2048,:3])
            light=(red+green+blue)/3
            harsh = (light>150 and abs(red-blue)<35) or (light>92 and red-blue>48 and abs(lat)<48)
            grade = "Gentle" if home else "Extreme" if harsh or abs(lat)>68 else "Hard"
            lettering(d,1225,667,f"{grade}   ·   estimate before landing",16,GOLD,"seguisb","mm")
        local = preview(pair) if pair else None
        if local:
            im.paste(local,(1049,329))
            d.rectangle((1049,329,1401,505),outline="#cba375",width=2)
            for x in range(1050,1400,44):
                d.line((x,330,x,504),(255,238,211,32))
            for y in range(330,505,44):
                d.line((1050,y,1400,y),(255,238,211,32))
            pin(d,1225,417)
            lettering(d,1380,351,"N",16,PAPER,"georgiab","mm")
            lettering(d,1061,489,"Habitat   ·   2.8 km across",14,PAPER,"seguisb")
        else:
            self.icon(im,11,1225,386,92)
            lettering(d,1225,457,"Terrain checked on arrival",18,PAPER,"georgia","mm")
            lettering(d,1225,485,"Water and steep slopes are refused",15,DIM,"segoeui","mm")
        for i,(key,value) in enumerate((("Ground","Canopy corrected" if home else "GLO-30 surface"),
                ("Walk radius","800 m" if home else "1,050 m"),("Camp","Existing" if visited else "New"))):
            y = 538+i*43
            d.line((1056,y-21,1394,y-21),"#594836")
            lettering(d,1058,y,key,16,DIM)
            lettering(d,1393,y,value,16,PAPER,"seguisb","rm")
        button((27,704,192,758),"close","‹    Exit")
        button((1063,700,1415,762),"launch","Preparing…" if busy else
               "Return to camp    »" if visited else "Begin expedition    »",bool(pair),25)
        hint = notice or ("First visits may download up to four terrain tiles (65 MB each)." if pair and not home and not visited
                          else "Use decimal degrees or N, S, E and W for precise landings.")
        lettering(d,631,736,hint,16,GOLD if notice else PAPER,"seguisb","mm",813)
        if query:
            bottom = 268+max(1,len(hits))*62
            frame(d,(42,253,388,bottom),panel=True)
            d.rectangle((49,262,381,bottom-6),(21,18,15,254))
            if not hits:
                lettering(d,215,301,"No offline results",18,DIM,"georgia","mm")
            for i,hit in enumerate(hits):
                y = 260+i*62
                button((49,y,381,y+58),hit,hot=i==0)
                lettering(d,62,y+17,hit.name,17,PAPER,"seguisb",width=304)
                lettering(d,62,y+39,", ".join(filter(None,(hit.region,hit.country))),14,DIM,width=304)
        return self.photo(im), buttons
