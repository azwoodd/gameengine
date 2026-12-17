"""Expedition table. Static paper, brass and leather layers are reused across map frames."""
from functools import lru_cache
from pathlib import Path
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
import globe
from survey_map import CX, CY, R, VIEW, WIDTH, HEIGHT, HOME, MAX_ZOOM

SIZE = WIDTH, HEIGHT
INK, CREAM, GOLD, UMBER = "#291807", "#ffe8bd", "#dea962", "#76512c"
SERIF, ITALIC, BOLD, TITLE = "georgia", "georgiai", "georgiab", "timesbd"
PRESETS = {HOME: ("Holme Wood", "Loweswater, England"),
           (54.6, -3.4): ("Lake District", "Cumbria, England"),
           (46.5982, 7.9075): ("Bernese Alps", "Switzerland"),
           (5.966928, 19.2485405): ("Central Africa", "Central African Republic"),
           (68.7617849, -39.0416678): ("Greenland", "Inland ice")}

# Label positions on the installed Copernicus water mask. These are water,
# not validated landing sites.
SURVEY_NAMES = (
    (54.58504, -3.35704, "Loweswater", 1760, 10000),
    (54.55546, -3.29587, "Crummock Water", 430, 4400),
    (54.52411, -3.38148, "Ennerdale Water", 360, 4200),
    (54.65698, -3.22408, "Bassenthwaite Lake", 400, 3100),
    (54.58820, -3.17017, "Derwent Water", 430, 3500),
    (54.53492, -3.28882, "Buttermere", 590, 3500),
)


@lru_cache(maxsize=112)
def font(size, family):
    return ImageFont.truetype(family+".ttf", size)


def label(d,x,y,s,size=16,colour=INK,face=SERIF,anchor='lm',width=None,stroke=None):
    f=font(size,face)
    if width and f.getlength(s)>width:
        while s and f.getlength(s+'…')>width:
            s=s[:-1]
        s+='…'
    d.text((x,y),s,fill=colour,font=f,anchor=anchor,stroke_width=int(bool(stroke)),stroke_fill=stroke)


def edge(box,cut):
    x,y,r,b=box
    return [(x+cut,y),(r-cut,y),(r,y+cut),(r,b-cut),(r-cut,b),(x+cut,b),(x,b-cut),(x,y+cut)]


def circle(d,x,y,r,outline=None,w=1,fill=None):
    d.ellipse((x-r,y-r,x+r,y+r),fill,outline,w)


def noise(w,h,rng):
    data=rng.normal(0,6,(h,w)).astype('f4')
    for size,k in ((3,6),(13,6),(37,8),(93,9)):
        v=rng.normal(0,k,(h//size+2,w//size+2)).astype('f4')
        data+=np.asarray(Image.fromarray(v).resize((w,h),Image.Resampling.BICUBIC))
    return data


def tint(level,black,white):
    return ImageOps.colorize(Image.fromarray(level.clip(0,255).astype('u1')),black,white)


def shadow(dst,src,x,y,blur=8):
    a=src.getchannel('A')
    sh=Image.new("L",(src.width+blur*4,src.height+blur*4))
    sh.paste(a,(blur*2,blur*2))
    dst.paste((10,4,1,230),(x-blur*2+3,y-blur),sh.filter(ImageFilter.GaussianBlur(blur)))
    dst.alpha_composite(src,(x,y))


@lru_cache(maxsize=15)
def parchment(w,h):
    rng=np.random.default_rng(w*1000+h)
    rand=random.Random(w+h)
    y,x=np.indices((h,w),dtype='f4')
    dist=np.minimum.reduce([x,y,w-1-x,h-1-y])
    a=noise(w,h,rng)+211-106*np.exp(-dist/13)-20*np.cos((x+y)*.026)
    paper=tint(a,"#652d08","#ffe9c5").convert("RGBA")
    border=edge((4,4,w-5,h-5),min(14,h//4))
    points=[]
    for (x,y),(u,v) in zip(border,border[1:]+border[:1]):
        n=max(1,int(math.hypot(x-u,y-v)/4))
        for i in range(n):
            k=rand.uniform(-1.7,1.7)
            points.append((x+(u-x)*i/n+k,y+(v-y)*i/n+k))
    alpha=Image.new("L",(w,h))
    ImageDraw.Draw(alpha).polygon(points,255)
    d=ImageDraw.Draw(paper)
    d.line(points+[points[0]],"#61340e",2)
    if h>120:
        for x,y,i,j in [(4,4,1,1),(w-5,h-5,-1,-1),(4,h-5,1,-1),(w-5,4,-1,1)]:
            d.line([(x,y+j*30),(x+i*16,y+j*11),(x+i*24,y)],"#a57447",2)
            d.line([(x+i,y+j*31),(x+i*17,y+j*12),(x+i*25,y)],"#f1cc93")
        d.line((21,10,w-24,10),"#f0cb95")
    paper.putalpha(alpha)
    return paper


def icon(d,x,y,k,c=INK):
    def line(*p,w=2):
        d.line([(x+i,y+j) for i,j in p],c,w,joint='curve')
    def fill(*p):
        d.polygon([(x+i,y+j) for i,j in p],c)
    if k=="Search":
        circle(d,x-3,y-3,7,c,3)
        line((2,2),(10,10),w=3)
    elif k=="The World":
        circle(d,x,y,13,c,2)
        d.ellipse((x-6,y-13,x+6,y+13),None,c,2)
        for j in (-6,0,6):
            line((-11,j),(11,j))
        line((0,-12),(0,12),w=1)
    elif k=="Saved Expeditions":
        fill((-9,-12),(9,-12),(9,13),(0,5),(-9,13))
        d.line((x-5,y-8,x-5,y+3),CREAM)
        d.polygon([(x-5,y-8),(x+4,y-8),(x+2,y-5),(x+4,y-3),(x-5,y-3)],CREAM)
    elif k=="Suggested Locations":
        fill((-15,11),(-3,-10),(9,11),(2,11),(-3,0),(-6,11))
        line((-5,-13),(10,11),(15,11),(4,-10),(-3,-10))
        line((0,-13),(-6,-5))
    elif k=="Biome":
        for j in (-8,-4,0):
            fill((0,j),(-5-j//-4,j+6),(5+j//-4,j+6))
        line((0,5),(0,9))
    elif k=="Water":
        line((0,-8),(-5,2),(-4,6),(0,8),(4,6),(5,2),(0,-8))
    elif k=="Minerals":
        line((-7,7),(5,-6))
        line((-6,-7),(1,-5),(7,3))
        line((6,7),(-5,-4))
    elif k=="Terrain":
        line((-11,6),(-4,-6),(-1,-1),(3,-8),(11,6),(-11,6))
        line((0,-2),(3,-1),(6,-3),w=1)
    elif k=="Climate":
        for i in range(3):
            a=math.pi*i/3
            p,q=round(math.sin(a)*8),round(math.cos(a)*8)
            line((-p,-q),(p,q))
    elif k=="Difficulty":
        for i in range(3):
            d.rectangle((x-7+i*6,y+1-5*i,x-4+i*6,y+7),c)


def mill(d,x,y):
    line=lambda *p: d.line([(x+i,y+j) for i,j in p],CREAM,2)
    line((-5,0),(100,0))
    line((5,-2),(5,-29),(21,-47),(63,-43),(83,-25),(83,0))
    line((21,-47),(36,-30),(83,-25))
    line((36,-30),(36,-2))
    line((67,-39),(66,-69),(73,-69),(74,-33))
    for i in range(3):
        line((65,-70+i*3),(74,-70+i*3))
    for i in range(11):
        circle(d,x+69+i*4,y-74-4*math.sqrt(i)+math.sin(i*.9)*2,1+i*.28,fill=CREAM)
    for i in range(6):
        for j in range(2):
            a=x+11+i*12
            b=y-22+j*12
            d.rectangle((a,b,a+4,b+5),CREAM)
    for j in range(6):
        line((28+j*7,-43+j),(38+j*7,-31+j))
    line((15,0),(15,-12),(24,-12),(24,0))
    circle(d,x+22,y-32,4,CREAM,2)


def brass(d,x,y,r):
    for i,c in enumerate(("#0b0603","#93521e","#f5c67d","#ac6f30","#492911","#1c130b","#100906","#312316")):
        circle(d,x,y,r-i,fill=c)
    for i in range(60):
        a=i*math.pi/30
        u,v=math.cos(a),math.sin(a)
        b=r-(14 if i%5==0 else 10)
        d.line((x+u*b,y+v*b,x+u*(r-7),y+v*(r-7)),"#ac8150")


def compass(d,x,y,r):
    brass(d,x,y,r)
    for i,ch in enumerate("NESW"):
        a=i*math.pi/2
        label(d,x+math.sin(a)*(r-20),y-math.cos(a)*(r-20),ch,16,CREAM,SERIF,'mm')
    for i in range(8):
        a=math.pi*i/4
        u,v=math.sin(a),-math.cos(a)
        b=(r-28)*(1 if i%2==0 else .63)
        for side in (-1,1):
            d.polygon([(x,y),(x+b*u,y+b*v),(x+u*4+side*v*4,y+v*4-side*u*4)],
                      "#ffd992" if side>0 else "#925920")
    circle(d,x,y,3,INK,1,GOLD)


def luggage():
    # A tilted leather journal with linen stitching and a pair of field glasses.
    book=Image.new("RGBA",(440,410))
    y,x=np.indices((410,440))
    marks=noise(440,410,np.random.default_rng(16))+70+25*np.sin(x/67)
    leather=tint(marks,"#160c06","#a86333")
    a=Image.new("L",book.size)
    ImageDraw.Draw(a).rounded_rectangle((0,0,432,400),17,255)
    book.paste(leather,(0,0),a)
    d=ImageDraw.Draw(book)
    for i,c in ((4,INK),(7,UMBER),(10,INK),(22,"#794425"),(25,"#30170b"),(38,"#794425")):
        d.rounded_rectangle((i,i,432-i,400-i),13,None,c,2)
    for i in range(30,407,8):
        d.line((i,15,i+4,15),"#af6f3c")
        d.line((417,i,417,i+4),"#a4632f")
    glass=Image.new("RGBA",(320,280))
    d=ImageDraw.Draw(glass)
    d.rectangle((70,77,260,154),"#20140a",GOLD,3)
    for x in (85,226):
        for y,rr in ((10,37),(43,48),(70,56),(190,67)):
            for i in range(-rr,rr+1):
                b=(.25+.63*math.exp(-((i+rr*.52)/(.24*rr))**2)+.13*math.cos(i*.12)+.13*math.sin(i*.06))
                rgb=(int(112*b),int(88*b),int(64*b))
                metal=(int(247*b),int(174*b),int(83*b))
                d.line((x+i,y,x+i,y+50 if y!=70 else 200),rgb)
                d.line((x+i,y,x+i,y+6),metal)
                if y==70:
                    for j in (9,12,95,98):
                        d.point((x+i,y+j),metal)
        for j in range(120):
            i=round(55*math.sin(32*j))
            v=87+j%79
            d.line((x+i,v,x+i+2,v+1),"#433120")
        for r,c in ((67,"#231208"),(65,"#a26229"),(62,"#e4ac54"),(60,"#603211"),(55,"#190e06"),(49,"#392517"),(46,"#090808")):
            d.ellipse((x-r,216-r*.63,x+r,216+r*.63),c)
        d.arc((x-42,193,x+42,240),155,283,"#58402d",3)
    shadow(book,glass.rotate(-13,resample=Image.Resampling.BICUBIC,expand=True),28,53)
    return book.rotate(39,resample=Image.Resampling.BICUBIC,expand=True)


def button(d,box,title,hot,main=False):
    x,y,r,b=box
    for i,c in ((0,"#120904"),(2,"#d99a49" if main else "#936131"),(3,"#ffdf92" if hot else "#c18a45"),
                (5,"#210e03"),(7,"#b47738"),(8,"#5c2e0e" if main else "#26190d")):
        d.polygon(edge((x+i,y+i,r-i,b-i),12),c)
    for j in range(11,b-y-10):
        k=1.0+(.28 if hot else 0)+.17*math.cos((j-10)*.076)+.04*math.sin(j*6.1)
        d.line((x+17,y+j,r-17,y+j),tuple(int(v*k) for v in ((78,37,12) if main else (37,23,11))))
    mid=(y+b)//2
    tip=r-26 if main else x+31
    sign=1 if main else -1
    d.line((tip-18*sign,mid,tip,mid),CREAM,2)
    d.line([(tip-7*sign,mid-7),(tip,mid),(tip-7*sign,mid+7)],CREAM,2)
    label(d,(x+r)//2-sign*14,mid,title,23 if main else 21,CREAM,SERIF,'mm',r-x-72)


def position(point):
    a,b=point
    return f"{abs(a):.5f}° {'S' if a<0 else 'N'}     {abs(b):.5f}° {'W' if b<0 else 'E'}"


def tables():
    y,x=np.indices((HEIGHT,WIDTH),dtype='f4')
    rng=np.random.default_rng(18)
    texture=noise(WIDTH,HEIGHT,rng)
    leather=tint(texture+50+22*np.sin(x*.058+y*.084),"#0e0804","#5b3116")
    light=np.exp(-((x-138)/345)**2-(y/315)**2)*1.35+np.exp(-((y-818)/83)**2)
    light+=.6*np.exp(-((x-1370)/266)**2-(y/202)**2)
    light+=.61*np.clip(((x-710)/710)**6+((y-410)/440)**8,0,1)
    alpha=Image.fromarray(np.clip(light*234+texture*.32,0,248).astype("u1"))
    leather.putalpha(alpha)
    return leather,Image.fromarray(np.clip(242+texture*.81,135,255).astype('u1')).convert('RGB')



@lru_cache(maxsize=4)
def logo(name, width):
    with Image.open(Path(__file__).with_name("brand")/(name+".png")) as source:
        mark=source.convert("RGBA")
        mark=mark.crop(mark.getbbox())
        return mark.resize((width,round(width*mark.height/mark.width)),Image.Resampling.LANCZOS)


class Artwork:
    def __init__(self,places):
        self.labels=sorted(places,key=lambda p:-p.population)
        self.vignette,self.grain=tables()
        self.chrome=Image.new('RGBA',SIZE)
        shadow(self.chrome,luggage(),-217,358,14)
        d=ImageDraw.Draw(self.chrome)
        for i in range(15):
            circle(d,890+8*i,798-4*i-40*math.sin(i*.23),6,"#2c1907",4)
            circle(d,890+8*i,796-4*i-40*math.sin(i*.23),5,"#bd883b",1)
        circle(d,1018,686,25,INK,10)
        circle(d,1018,686,24,GOLD,2)
        brass(d,1060,765,98)
        circle(d,1060,765,80,UMBER,2,"#d4b580")
        circle(d,1060,765,75,UMBER)
        for i in range(12):
            a=math.pi*i/6
            label(d,1060+math.sin(a)*65,765-math.cos(a)*65,"XII I II III IV V VI VII VIII IX X XI".split()[i],
                  15,INK,TITLE,"mm")
        d.line((1015,744,1060,765,1082,714),INK,3)
        circle(d,1060,765,5,UMBER,2,INK)
        d.rectangle((0,745,1440,810),(20,11,5,203))
        d.line((0,745,1440,745),(234,179,110,90))
        self.chrome.alpha_composite(logo("free-world",230),(77,6))
        label(d,44,151,"Choose Your Expedition",21,CREAM,ITALIC,stroke=INK)
        d.line((282,153,355,153),GOLD,2)
        d.line((38,172,359,172),"#a27740")
        compass(d,1358,68,57)
        d.polygon(edge((1036,27,1278,65),10),"#211408",GOLD,2)
        for x,s in ((1055,"−"),(1259,"+")):
            circle(d,x,46,17,UMBER,1,INK)
            label(d,x,45,s,23,CREAM,SERIF,'mm')
        d.line((1089,46,1225,46),UMBER,4)
        for x,s in ((448,'Drag to Pan'),(613,'Scroll to Zoom'),(809,'Click to Select')):
            d.rounded_rectangle((x,761,x+15,786),8,outline=CREAM,width=1)
            d.line((x,772,x+15,772),CREAM)
            d.line((x+7,761,x+7,770),CREAM)
            d.line((x+8,765,x+8,769),GOLD,3)
            label(d,x+25,775,s,16,CREAM)
        shadow(self.chrome,parchment(374,518),1052,122,10)
        label(d,1090,151,"S E L E C T E D   L O C A T I O N",14,INK,TITLE)
        self.chrome.alpha_composite(parchment(328,140),(1075,225))
        for i,k in enumerate(("Biome","Water","Minerals","Terrain","Climate","Difficulty")):
            y=380+27*i
            icon(d,1098,y,k)
            label(d,1120,y,k,15)
            d.line((1083,y+14,1396,y+14),"#b98f5d")
        d.line((1077,537,1402,537),UMBER)
        d.polygon([(1234,537),(1239,533),(1244,537),(1239,541)],UMBER)
        self.menus={}

    def menu(self,n):
        if n not in self.menus:
            panel=Image.new("RGBA",(385,160+49*n))
            shadow(panel,parchment(326,106+49*n),15,8)
            shadow(panel,parchment(290,49),34,23,4)
            icon(ImageDraw.Draw(panel),61,47,"Search")
            self.menus[n]=panel
        return self.menus[n]

    def chart(self,base,centre,zoom,point,name,detail):
        from PIL import ImageChops
        page=ImageChops.multiply(base,self.grain)
        d=ImageDraw.Draw(page)
        scale=R*zoom
        if zoom<1.32:
            for k,c in ((0,INK),(1,GOLD),(4,UMBER),(7,"#8c632f")):
                circle(d,CX,CY,scale+k,c)
        pin=globe.project(*point,*centre,CX,CY,scale)
        occupied=[]
        if pin:
            occupied.append((pin[0]-40,pin[1]-60,pin[0]+160,pin[1]+38))
        # Place names come from the same indexed records as the search box.
        shown=0
        for p in self.labels:
            if zoom<4 and p.population<4500000 or zoom<10 and p.population<700000:
                break
            q=globe.project(p.lat,p.lon,*centre,CX,CY,scale)
            if not q or not (344<q[0]<971 and 86<q[1]<718):
                continue
            x,y=q
            if x<443 and y<184 or x+font(16,TITLE).getlength(p.name)>1032:
                continue
            rect=x-12,y-19,x+min(128,font(16,TITLE).getlength(p.name)+18),y+19
            if any(rect[0]<r and rect[2]>l and rect[1]<b and rect[3]>t for l,t,r,b in occupied):
                continue
            occupied.append(rect)
            circle(d,x,y,5,INK,2,CREAM)
            label(d,x+9,y,p.name,16,INK,TITLE,width=120,stroke="#e2c598")
            shown+=1
            if shown>=14:
                break
        if detail:
            # Water and upland labels are anchored in the same projection as the landing.
            for lat,lon,text,lo,hi in SURVEY_NAMES:
                if not lo<=zoom<=hi:
                    continue
                q=globe.project(lat,lon,*centre,CX,CY,scale)
                if not q or not (396<q[0]<987 and 88<q[1]<720):
                    continue
                x,y=q
                if any(x+66>l and x-66<r and y+10>t and y-10<b for l,t,r,b in occupied):
                    continue
                occupied.append((x-65,y-16,x+65,y+16))
                label(d,x,y,text,18,"#18180f",ITALIC,"mm",stroke="#d4c198")
        if pin and -30<pin[0]<WIDTH+30 and -30<pin[1]<HEIGHT+30:
            x,y=map(round,pin)
            for c,k in (("#763912",5),("#fff6cb",2)):
                circle(d,x,y,25,c,k)
                circle(d,x,y,8,c,k)
                for u,v in ((1,0),(0,1),(-1,0),(0,-1)):
                    d.line((x+u*16,y+v*16,x+u*36,y+v*36),c,k)
            circle(d,x,y,4,fill="#ffce56")
            w=min(212,round(font(18,ITALIC).getlength(name))+32)
            tx=x+18 if x+w<1024 else x-18-w
            page.paste(parchment(w,38),(tx,y-54),parchment(w,38))
            label(d,tx+w/2,y-35,name,18,INK,ITALIC,'mm',w-18)
        page.paste(self.vignette,(0,0),self.vignette)
        return page

    def panels(self,chart,a):
        page=chart.copy()
        page.paste(self.chrome,(0,0),self.chrome)
        d=ImageDraw.Draw(page)
        rows=a.rows()
        menu=self.menu(len(rows))
        page.paste(menu,(0,178),menu)
        buttons=[]
        def control(box,key):
            buttons.append((box,key))
            if key==a.hover:
                d.polygon(edge(box,6),None,"#9c6025",2)
        control((36,201,323,250),"search")
        if not a.typing and not a.search.get():
            label(d,81,224,"Search location…",17,INK,ITALIC)
        for i,(key,s,sub) in enumerate(rows):
            y=263+i*49
            if i:
                d.line((37,y,316,y),"#b58c56")
            left=89 if a.section=="main" else 45
            if key:
                control((34,y+1,318,y+47),key)
                if a.section=="main":
                    icon(d,61,y+24,key)
                label(d,303,y+22,'›',25,INK,SERIF,'mm')
            label(d,left,y+(16 if sub else 24),s,16 if sub else 19,INK,ITALIC,width=291-left)
            if sub:
                label(d,left,y+35,sub,13,"#563217",width=248)
        x=1089+136*math.log(a.zoom,MAX_ZOOM)
        d.line((1089,46,x,46),CREAM,4)
        d.polygon([(x,37),(x+8,46),(x,55),(x-8,46)],CREAM,GOLD)
        for box,key in (((1037,26,1076,65),'-'),((1078,26,1238,65),'scale'),((1240,26,1278,65),'+'),
                        ((1300,11,1416,124),'north'),((1056,126,1422,632),'locate')):
            control(box,key)
        label(d,1087,185,a.name,36,INK,ITALIC,width=310)
        label(d,1087,212,a.region,17,INK,ITALIC,width=310)
        preview,values=a.info
        if preview:
            page.paste(preview,(1078,229))
        else:
            d.rectangle((1079,230,1399,359),"#a98356")
            compass(d,1239,278,42)
            label(d,1239,340,"Reading survey…" if not values else "Terrain not yet surveyed",17,INK,ITALIC,'mm')
        for i,value in enumerate(values or ['…']*6):
            label(d,1392,380+i*27,value,15,INK,BOLD if i==5 else SERIF,"rm",190)
        lines=("Checking the local survey…","")
        if values:
            lines=(("Local relief from the terrain survey.","Water quality needs checking in camp.")
                   if preview else ("Regional estimates only.","Terrain is checked before you land."))
            if a.saved:
                lines=("Camp recorded on "+a.saved+".","Continue at your last saved position.")
        for i,line in enumerate(lines):
            label(d,1086,557+i*21,line,15,INK,ITALIC,width=308)
        label(d,1238,607,position(a.pair),14,"#5c361a",SERIF,"mm")
        back=(32,725,191,784)
        go=(1080,717,1410,783)
        button(d,back,'Back',a.hover=='close')
        button(d,go,('Continue' if a.saved else 'Begin')+' Expedition',a.hover=='launch',True)
        buttons.extend([(back,'close'),(go,'launch')])
        if a.notice or (a.zoom>=240 and not a.covered and a.ready):
            msg=a.notice or "No local survey here. Zoom out for the regional atlas."
            d.polygon(edge((365,663,1050,711),9),"#231409",GOLD)
            label(d,708,687,msg,17,CREAM,ITALIC,"mm",658)
        return page,buttons

    def loading(self,chart,name,region,point,preview):
        page=chart.convert("RGBA")
        page=Image.alpha_composite(page,Image.new("RGBA",SIZE,(4,11,15,173)))
        shadow(page,parchment(572,453),434,194,15)
        d=ImageDraw.Draw(page)
        mark=logo("free-world",356)
        page.alpha_composite(mark,((SIZE[0]-mark.width)//2,14))
        mark=logo("asye",118)
        page.alpha_composite(mark,((SIZE[0]-mark.width)//2,675))
        for a,b in ((483,634),(806,957)):
            d.line((a,725,b,725),GOLD)
        label(d,720,243,name,47,INK,ITALIC,'mm',490)
        label(d,720,286,region,19,INK,SERIF,'mm',470)
        if preview:
            page.paste(preview.resize((472,194),Image.Resampling.BICUBIC),(484,311))
            d.rectangle((484,311,956,505),outline=UMBER,width=3)
        else:
            compass(d,720,409,85)
        label(d,720,532,position(point),16,UMBER,SERIF,'mm')
        d.line((507,558,933,558),UMBER)
        return page.convert("RGB")
