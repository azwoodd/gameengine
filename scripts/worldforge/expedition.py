"""Desktop start screen. play_survival.cmd keeps this and the child engine in one guard job."""
import datetime
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from PIL import Image, ImageTk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth
import globe
import survey_map as survey
from atlas_art import Artwork, CX, CY, R, SIZE, HOME, PRESETS, position

GAME = Path(__file__).resolve().parents[2]/"build/windows-runtime/engine/FreeWorld.exe"
WORLDS = earth.ROOT/"worlds"
VIEW_FILE = earth.ROOT/"caches"/"atlas-view.json"


def saved_worlds():
    records = {}
    for path in WORLDS.glob("expedition-*/world.json"):
        try:
            doc = json.loads(path.read_bytes())
            pin = earth.location(*doc["pin"])
            if doc.get("expedition") != 1 or earth.destination(WORLDS,*pin) != path.parent:
                continue
            saves = path.parent/"saves"
            files = [*saves.glob("camp-v*.sqlite"), *saves.glob("world.wfsave")]
            latest = max(p.stat().st_mtime for p in files or [path])
            records[pin] = latest
        except (ValueError, TypeError, KeyError, OSError):
            continue
    return {pin:datetime.date.fromtimestamp(t).strftime("%d %b %Y")
            for pin,t in sorted(records.items(),key=lambda pair:-pair[1])}


def restore():
    try:
        obj=json.loads(VIEW_FILE.read_bytes())
        zoom=float(obj['zoom'])
        if 1<=zoom<=survey.MAX_ZOOM:
            return earth.location(*obj["pin"]),earth.location(*obj["centre"]),zoom
    except (ValueError, TypeError, KeyError, OSError):
        pass
    return HOME,HOME,survey.LOCAL


def local_zoom(pin):
    y,x=map(math.floor,pin)
    if (y,x)==(54,-4) or y<90 and (earth.CACHE/earth.tile_name(y,x)/"source.json").is_file():
        return survey.LOCAL
    return 26.


def lookup(text,places):
    if re.match(r"^[-+.\d]",text):
        fields=re.split(r"\s*[,;]\s*|(?<=[NSns])\s+",text,maxsplit=1)
        if len(fields)==1:
            fields=text.split()
        if len(fields)==2:
            try:
                return [globe.entry(*fields)]
            except ValueError:
                pass
        return []
    key=globe.fold(text)
    results=[p for p,(name,region) in PRESETS.items() if key and key in globe.fold(name+' '+region)]
    results.extend(places.search(text,limit=6))
    if not results and key:
        results.extend(p for p in places.places if key in (globe.fold(p.region),globe.fold(p.country)))
        results.sort(key=lambda p:-p.population)
    return results[:6]


def draw_map(art,centre,zoom,fast,pin,name):
    page,covered=survey.render(centre,zoom,fast,pin)
    return art.chart(page,centre,zoom,pin,name,covered),covered,survey.describe(pin)


class Atlas:
    def __init__(self,launch=None):
        self.launch=launch
        self.game=None
        self.win=w=tk.Tk()
        w.title("Free World   /   Expeditions")
        w.minsize(800,450)
        self.scale=min(1,(w.winfo_screenwidth()-20)/1440,(w.winfo_screenheight()-92)/810)
        self.offset=0,0
        c=self.canvas=tk.Canvas(w,width=round(1440*self.scale),height=round(810*self.scale),
                                highlightthickness=0,bg="#130c07")
        c.pack(fill="both",expand=True)
        self.background=c.create_image(0,0,anchor="nw")
        self.places=globe.load_places()
        self.art=Artwork(self.places.places)
        self.recent=saved_worlds()
        self.pair,self.centre,self.zoom=restore()
        self.place=self.world=self.drag=self.hover=None
        self.info=None,None
        self.ready=self.covered=self.busy=self.setting=self.typing=False
        self.section="main"
        self.page=0
        self.hits=[]
        self.notice=""
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix="cartography")
        self.pending=self.render_timer=self.animation=None
        self.result=queue.Queue()
        self.chart=Image.new("RGB",SIZE,"#4c311b")
        self.search=tk.StringVar(w)
        entry=self.entry=tk.Entry(w,relief="flat",bg="#ebc994",fg="#261809",insertbackground="#40260e",
                                  textvariable=self.search,selectbackground="#84552d",highlightthickness=0)
        self.box=c.create_window(0,0,window=entry,anchor="nw",state="hidden")
        self.stage=c.create_text(0,0,fill="#311c0c",state="hidden")
        self.search.trace_add("write",self.find)
        entry.bind("<Return>",lambda _:self.select(self.hits[0]) if self.hits else None)
        entry.bind("<FocusOut>",lambda _:self.focus(False))
        entry.bind("<FocusIn>",lambda _:self.focus(True))
        c.bind("<Configure>",self.resize)
        c.bind("<Button-1>",self.press)
        c.bind("<Double-Button-1>",self.double)
        c.bind("<B1-Motion>",self.rotate)
        c.bind("<ButtonRelease-1>",self.release)
        c.bind("<Motion>",self.cursor)
        c.bind("<MouseWheel>",self.scroll)
        w.bind("<Escape>",lambda _:self.back())
        w.bind("<KeyPress>",self.keyboard,add="+")
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.set_title()
        self.redraw()
        self.planet()
        self.timer=w.after(25,self.poll)

    def set_title(self):
        self.saved=self.recent.get(self.pair)
        if self.place:
            self.name=self.place.name
            self.region=", ".join(dict.fromkeys(filter(None,[self.place.region,self.place.country])))
        elif self.pair in PRESETS:
            self.name,self.region=PRESETS[self.pair]
        else:
            p=min(self.places.places,key=lambda p:(p.lat-self.pair[0])**2+
                  (globe.wrap(p.lon-self.pair[1])*math.cos(math.radians(self.pair[0])))**2)
            km=111.32*math.hypot(p.lat-self.pair[0],globe.wrap(p.lon-self.pair[1])*math.cos(math.radians(self.pair[0])))
            self.name,self.region=("Field camp" if self.saved else "Survey point","Unlabelled location")
            if km<80:
                self.name=p.name if km<.1 else 'Near '+p.name
                self.region=p.country if km<.1 else f"{km:.1f} km from {p.name}, {p.country}"
            if math.dist(self.pair,HOME)<.045:
                self.name,self.region="Loweswater","Lake District, England"

    def close(self):
        if self.busy and not self.world:
            return
        self.stop_motion()
        self.win.after_cancel(self.timer)
        if self.render_timer:
            self.win.after_cancel(self.render_timer)
        self.worker.shutdown(wait=True,cancel_futures=True)
        try:
            VIEW_FILE.parent.mkdir(exist_ok=True)
            tmp=VIEW_FILE.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(dict(pin=self.pair,centre=self.centre,zoom=self.zoom)),encoding="utf8")
            tmp.replace(VIEW_FILE)
        except OSError:
            pass
        self.win.destroy()

    def back(self):
        if self.busy:
            return
        if self.section!="main" or self.typing or self.notice:
            self.menu("main")
        else:
            self.close()

    def rows(self):
        if self.section=="main":
            return [(k,k,"") for k in ("The World","Saved Expeditions","Suggested Locations")]
        if self.section=="search":
            if not self.hits:
                return [(None,"No matching location","Try a name or 54.5775, -3.3512")]
            return [(p,p.name,", ".join(filter(None,[p.region,p.country]))) if isinstance(p,globe.Place)
                    else (p,*PRESETS.get(p,("Coordinates",position(p)))) for p in self.hits]
        if self.section=="Suggested Locations":
            return [(k,*v) for k,v in PRESETS.items()]
        pins=list(self.recent)
        rows=[(p,PRESETS.get(p,("Camp · "+self.recent[p],))[0],position(p)) for p in pins[self.page:self.page+5]]
        if len(pins)>5:
            rows.append(("next","More expeditions",f"{self.page+1}–{min(self.page+5,len(pins))} of {len(pins)}"))
        return rows or [(None,"No saved expeditions","Your camps will appear here.")]

    def resize(self,e):
        self.scale=s=min(e.width/1440,e.height/810)
        self.offset=((e.width-round(1440*s))//2,(e.height-round(810*s))//2)
        x,y=self.offset
        c=self.canvas
        c.coords(self.background,x,y)
        c.coords(self.stage,x+720*s,y+594*s)
        c.itemconfigure(self.stage,font=("Georgia",-max(10,round(22*s)),"italic"))
        c.coords(self.box,x+79*s,y+211*s)
        c.itemconfigure(self.box,width=round(223*s),height=round(27*s))
        self.entry.configure(font=("Georgia",-max(10,round(17*s)),"italic"))
        self.show()

    def show(self):
        frame=self.frame
        if self.scale!=1:
            frame=frame.resize(tuple(max(1,round(n*self.scale)) for n in SIZE),Image.Resampling.BILINEAR)
        self.photo=ImageTk.PhotoImage(frame,master=self.win)
        self.canvas.itemconfigure(self.background,image=self.photo)

    def redraw(self):
        if not self.busy:
            self.frame,self.buttons=self.art.panels(self.chart,self)
            self.canvas.itemconfigure(self.box,state="normal" if self.typing or self.search.get() else "hidden")
            self.show()

    def planet(self,fast=False):
        if self.pending:
            self.pending.cancel()
        if self.render_timer:
            self.win.after_cancel(self.render_timer)
            self.render_timer=None
        self.ready=False
        self.pending=self.worker.submit(draw_map,self.art,self.centre,self.zoom,fast,self.pair,self.name)
        if fast:
            self.render_timer=self.win.after(155,self.planet)

    def poll(self):
        if self.pending and self.pending.done():
            task,self.pending=self.pending,None
            try:
                self.chart,self.covered,self.info=task.result()
            except Exception as ex:
                print("Atlas survey:",repr(ex),flush=True)
                self.notice="Local survey unavailable. Try a different location."
            self.ready=not self.render_timer
            self.redraw()
        if self.busy and self.game:
            self.check_landing()
            if self.world:
                self.close()
                return
        if self.busy:
            while not self.result.empty():
                result=self.result.get()
                if isinstance(result,str):
                    self.message=result
                elif isinstance(result,Exception):
                    self.busy=False
                    self.canvas.itemconfigure(self.stage,state="hidden")
                    self.canvas.configure(cursor="")
                    print(result,flush=True)
                    self.notice=(str(result) if isinstance(result,ValueError)
                                 else "Terrain unavailable. Check the connection or try another land pin.")
                    self.redraw()
                elif self.launch:
                    self.departure=result
                    self.message="Opening the expedition"
                    try:
                        self.game,self.log=self.launch(result)
                        self.read_at=0
                    except OSError as ex:
                        print(ex,flush=True)
                        self.result.put(ValueError("Could not start Free World. Check the game installation."))
                else:
                    self.world=result
                    self.close()
                    return
            self.pulse=(self.pulse+1)%48
            self.canvas.itemconfigure(self.stage,text=self.message+"."*(1+self.pulse//16))
        self.timer=self.win.after(25,self.poll)

    def check_landing(self):
        # The child flushes these milestones to its unique trip log. Do not
        # confuse a finished terrain pack with a rendered, playable landing.
        status=self.game.poll()
        try:
            with self.log.open("rb") as stream:
                stream.seek(self.read_at)
                for line in stream:
                    if not line.endswith(b"\n"):
                        break
                    self.read_at+=len(line)
                    if b"atlas: renderer ready" in line:
                        self.message="Loading the landscape"
                    if b"atlas: waiting for landing" in line:
                        self.message="Checking the landing"
                    if b"atlas: landing ready" in line:
                        self.world=self.departure
                        return
        except OSError:
            pass
        if status is not None:
            record_exit(self.log,status)
            self.game=None
            print("Expedition failed",status,self.log,flush=True)
            self.result.put(ValueError("Could not enter this expedition. See the trip log or try another pin."))

    def xy(self,e):
        return ((e.x-self.offset[0])/self.scale,(e.y-self.offset[1])/self.scale)

    def inverse(self,x,y):
        return globe.inverse(x,y,*self.centre,CX,CY,R*self.zoom)

    def target(self,e):
        x,y=self.xy(e)
        for (l,t,r,b),key in reversed(self.buttons):
            if l<=x<=r and t<=y<=b:
                return key
        if (not (0<=x<1440 and 0<=y<745) or x<337 and 186<y<265+49*len(self.rows())
                or 1034<x<1280 and 25<y<68 or (x<425 and y<175)):
            return None
        return "map" if self.inverse(x,y) else None

    def cursor(self,e):
        if self.busy:
            return
        hit=self.target(e)
        self.canvas.configure(cursor="crosshair" if hit=="map" else "hand2" if hit else "")
        if self.hover!=hit:
            self.hover=hit
            self.redraw()

    def press(self,e):
        if self.busy:
            return
        self.stop_motion()
        key=self.target(e)
        x,y=self.xy(e)
        self.drag=None
        if key=="search":
            self.focus(True)
            self.entry.focus_set()
            return
        self.canvas.focus_set()
        if key=="close":
            self.back()
        elif isinstance(key,tuple):
            self.select(key)
        elif key=="launch":
            self.start()
        elif key in ("Saved Expeditions","Suggested Locations"):
            self.menu(key)
        elif key=="next":
            self.page=self.page+5 if self.page+5<len(self.recent) else 0
            self.redraw()
        elif key=="The World":
            self.menu("main")
            self.fly(self.pair,1.)
        elif key in ("north","locate"):
            self.fly(self.pair,self.zoom)
        elif key in ("+","-"):
            self.zoom_to(self.zoom*2**(1 if key=="+" else -1),CX,CY)
        elif key=="scale":
            self.drag="scale"
            self.slider(x)
        elif key=="map":
            self.drag=x,y,self.centre,self.inverse(x,y)
            self.moved=False
            if self.section!="main":
                self.menu("main")

    def double(self,e):
        if not self.busy and self.target(e)=="map":
            self.drag=None
            self.zoom_to(self.zoom*2,*self.xy(e))
        elif not self.busy:
            self.press(e)

    def slider(self,x):
        self.zoom_to(survey.MAX_ZOOM**min(1.,max(0.,(x-1089)/136)),CX,CY)

    def scroll(self,e):
        if not self.busy and not self.drag and self.target(e)=="map" and e.delta:
            self.zoom_to(self.zoom*2**(.5*max(-4,min(4,e.delta/120))),*self.xy(e))

    def zoom_to(self,zoom,x,y):
        self.stop_motion()
        anchor=self.inverse(x,y)
        self.zoom=max(1.,min(survey.MAX_ZOOM,zoom))
        if anchor:
            self.centre=survey.centre_on(anchor,x,y,self.zoom,self.centre)
        self.planet(True)
        self.redraw()

    def stop_motion(self):
        if self.animation:
            self.win.after_cancel(self.animation)
            self.animation=None

    def fly(self,dest,zoom):
        self.stop_motion()
        a,b=self.centre
        move=globe.wrap(dest[1]-b)
        z=self.zoom
        def advance(i):
            k=i/7
            k=k*k*(3-2*k)
            self.zoom=z*(zoom/z)**k if i<7 else zoom
            self.centre=(a+(dest[0]-a)*k,globe.wrap(b+move*k)) if i<7 else dest
            self.planet(i<7)
            self.animation=self.win.after(50,advance,i+1) if i<7 else None
        advance(1)

    def rotate(self,e):
        if not self.drag or self.busy:
            return
        x,y=self.xy(e)
        if self.drag=="scale":
            self.slider(x)
            return
        l,t,centre,anchor=self.drag
        if not self.moved and math.hypot(x-l,y-t)<4:
            return
        self.moved=True
        fallback=(max(-90,min(90,centre[0]+(y-t)*.2/self.zoom)),globe.wrap(centre[1]-(x-l)*.2/self.zoom))
        self.centre=survey.centre_on(anchor,x,y,self.zoom,fallback)
        self.planet(True)

    def release(self,e):
        if self.drag and not self.busy:
            self.rotate(e)
            drag,self.drag=self.drag,None
            if drag=="scale" or self.moved:
                self.planet()
            elif self.target(e)=="map":
                self.choose(*self.inverse(*self.xy(e)),centre=False)

    def keyboard(self,e):
        if self.busy or e.widget is self.entry:
            return
        if e.keysym in ("plus","equal","minus"):
            self.zoom_to(self.zoom*(.5 if e.keysym=="minus" else 2),CX,CY)
        if e.keysym in ("Left","Right","Up","Down"):
            self.stop_motion()
            dx=(int(e.keysym=="Right")-int(e.keysym=="Left"))*100
            dy=(int(e.keysym=="Down")-int(e.keysym=="Up"))*100
            self.centre=self.inverse(CX+dx,CY+dy)
            self.planet(True)
        if e.keysym=="Home":
            self.fly(self.pair,self.zoom)

    def focus(self,typing):
        if not self.busy and self.typing!=typing:
            self.typing=typing
            self.redraw()

    def menu(self,section):
        self.canvas.focus_set()
        self.typing=False
        self.setting=True
        self.search.set("")
        self.setting=False
        self.hits=[]
        self.page=0
        self.section=section
        self.notice=""
        self.redraw()

    def find(self,*_):
        if not self.setting and not self.busy:
            query=self.search.get().strip()
            self.hits=lookup(query,self.places) if query else []
            self.section="search" if query else "main"
            self.redraw()

    def select(self,place):
        if isinstance(place,globe.Place):
            self.choose(place.lat,place.lon,place=place)
        else:
            self.choose(*place)

    def choose(self,lat,lon,centre=True,place=None):
        if self.busy:
            return
        self.stop_motion()
        self.pair=earth.location(lat,lon)
        self.place=place
        self.set_title()
        self.info=None,None
        self.menu("main")
        if centre:
            self.fly(self.pair,local_zoom(self.pair))
        else:
            self.planet()

    def start(self):
        if self.busy:
            return
        if self.search.get().strip():
            if self.hits:
                self.select(self.hits[0])
            else:
                self.notice="Select a valid location before setting out."
                self.redraw()
            return
        self.stop_motion()
        self.busy=True
        self.canvas.focus_set()
        self.canvas.configure(cursor="watch")
        self.canvas.itemconfigure(self.box,state="hidden")
        self.message="Checking the expedition record"
        self.pulse=0
        self.frame=self.art.loading(self.chart,self.name,self.region,self.pair,self.info[0])
        self.show()
        self.canvas.itemconfigure(self.stage,state="normal",text=self.message+"…")
        point,results=self.pair,self.result
        def load():
            try:
                results.put(earth.prepare(WORLDS,*point,online=True,progress=results.put))
            except Exception as e:
                results.put(e)
        threading.Thread(target=load,daemon=True).start()


def record_exit(log,status):
    # A guard termination kills both processes. Its reason lives in the separate launcher log.
    try:
        with log.open("a",encoding="utf-8") as f:
            print(f"Atlas observed game exit {status} (0x{status & 0xffffffff:08X}) at {datetime.datetime.now().isoformat()}",file=f)
    except OSError as exc:
        print("Cannot record game exit",exc,flush=True)


def launch_game(world,extra=()):
    log=world/"logs"/datetime.datetime.now().strftime("trip-%Y%m%d-%H%M%S-%f")
    log.parent.mkdir(exist_ok=True)
    print("Click in the game to capture the mouse. I opens your pack. Esc, Tab or P pauses. Press G while paused to return to the atlas.",flush=True)
    print(earth.NOTICE,earth.DISCLAIMER,flush=True)
    child=subprocess.Popen([GAME,"--worldforge",world,"--atlas-loading","--backend","d3d11",
                            "--width","1600","--height","900","--log",log.with_suffix(".log"),
                            "--report",log,*extra])
    if isinstance(child.pid,int):
        import survey_stream
        stop,worker=survey_stream.start(world,online=not extra)
        def finish():
            child.wait()
            stop.set()
        threading.Thread(target=finish,daemon=True).start()
    return child,log.with_suffix(".log")


def play():
    import gc

    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "GDAL_NUM_THREADS"):
        os.environ[key] = "1"
    os.environ.update(PROJ_NETWORK="OFF", GDAL_CACHEMAX="64")
    if not GAME.is_file():
        raise SystemExit("Build Free World first")
    while True:
        app = Atlas(launch=launch_game)
        app.win.mainloop()
        if not app.world:
            break
        game, trip = app.game, app.log
        # Release previous atlas images and Tk variables on the main thread.
        del app
        gc.collect()
        outcome = game.wait()
        record_exit(trip,outcome)
        if outcome != 42:
            raise SystemExit(outcome)


if __name__ == "__main__":
    play()
