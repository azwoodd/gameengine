"""Desktop start screen. play_survival.cmd keeps this and the child engine in one guard job."""
import datetime
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth

GAME = Path(__file__).resolve().parents[2]/"build/windows-runtime/engine/BobbinMill.exe"
WORLDS = earth.ROOT/"worlds"

import globe
from atlas_art import Artwork, CX, CY, R, GOLD, PAPER, HOME


class Atlas:
    def __init__(self):
        self.win = w = tk.Tk()
        w.title("Bobbin Mill   /   Expeditions")
        w.resizable(False, False)
        scale = self.scale = min(1, (w.winfo_screenwidth()-20)/1440, (w.winfo_screenheight()-92)/810)
        c = self.canvas = tk.Canvas(w, width=round(1440*scale), height=round(810*scale),
                                    bg="#131211", highlightthickness=0)
        c.pack()
        self.art = Artwork(scale)
        self.places = globe.load_places()
        self.art.labels = sorted(self.places.places,key=lambda p:-p.population)
        self.background = c.create_image(0,0,anchor="nw")
        self.disc = c.create_image(round(CX*scale),round(CY*scale))
        self.centre = (35.,-19.)
        self.zoom = 1
        self.drag = None
        self.place = self.pair = self.world = None
        self.result = queue.Queue()
        self.busy = self.setting = False
        self.notice = ""
        self.hits = []
        self.entries = []
        self.coords = [tk.StringVar(),tk.StringVar()]
        self.search = tk.StringVar()
        for var,x,y,width in ((self.search,91,211,281),(self.coords[0],54,354,148),(self.coords[1],228,354,148)):
            entry = tk.Entry(w, font=("Segoe UI",-round(17*scale)), relief="flat", bg="#211b16", fg=PAPER,
                             insertbackground=GOLD, textvariable=var, justify="left" if var is self.search else "center",
                             selectbackground="#996532", highlightthickness=0)
            c.create_window(round(x*scale), round(y*scale), width=round(width*scale), height=round(32*scale),
                            window=entry, anchor="nw", tags="query" if var is self.search else "coordinates")
            self.entries.append(entry)
            if var is self.search:
                entry.bind("<Return>", lambda _: self.select(self.hits[0]) if self.hits else None)
                entry.bind("<Escape>", lambda _: self.search.set(""))
                var.trace_add("write",self.find)
            else:
                entry.bind("<FocusIn>", lambda _: self.search.set("") if self.search.get() else None)
                entry.bind("<Return>", lambda _: self.refresh())
                var.trace_add("write",self.refresh)
        self.recent = []
        for path in sorted(WORLDS.glob("expedition-*/world.json"), key=lambda p:p.stat().st_mtime, reverse=True):
            try:
                self.recent.append(earth.location(*json.loads(path.read_bytes())["pin"]))
            except (ValueError, TypeError, KeyError, OSError):
                continue
        c.bind("<Button-1>", self.press)
        c.bind("<B1-Motion>", self.rotate)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Motion>", self.cursor)
        c.bind("<MouseWheel>", self.scroll)
        self.choose(*(self.recent or [HOME])[0])
        w.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if not self.busy:
            self.win.destroy()

    def redraw(self):
        self.bg, self.buttons = self.art.panels(self.pair,self.place,self.recent,self.hits,
                                                 self.search.get().strip(),self.notice,self.busy)
        self.canvas.itemconfigure(self.background,image=self.bg)
        self.canvas.itemconfigure("coordinates",state="hidden" if len(self.hits)>1 else "normal")

    def planet(self, dragging=False):
        self.planet_image = self.art.planet(self.centre,self.pair,dragging,self.zoom)
        self.canvas.itemconfigure(self.disc,image=self.planet_image)

    def target(self, e):
        x,y = e.x/self.scale, e.y/self.scale
        for (l,t,r,b),action in reversed(self.buttons):
            if l<=x<=r and t<=y<=b:
                return action
        if (x-CX)**2+(y-CY)**2 <= R*R:
            return "disc"
        return None

    def cursor(self,e):
        hit = self.target(e)
        self.canvas.configure(cursor="watch" if self.busy else "crosshair" if hit=="disc" else "hand2" if hit else "")

    def press(self,e):
        if self.busy:
            return
        self.canvas.focus_set()
        target = self.target(e)
        if target=="close":
            self.close()
        elif isinstance(target, globe.Place):
            self.select(target)
        elif self.search.get().strip():
            self.search.set("")
        elif target=="launch":
            self.start()
        elif target=="recent":
            self.recent.append(self.recent.pop(0))
            self.choose(*self.recent[0])
        elif target=="disc":
            self.drag = (e.x,e.y,*self.centre)
            self.moved = False
        elif target:
            self.choose(*target)

    def scroll(self,e):
        if self.busy or self.drag or self.target(e)!="disc" or not e.delta:
            return
        levels=(1,1.5,2,3,4,6,8)
        level=levels.index(self.zoom)+(1 if e.delta>0 else -1)
        if not 0<=level<len(levels):
            return
        x,y=e.x/self.scale,e.y/self.scale
        anchor=globe.inverse(x,y,*self.centre,CX,CY,R*self.zoom)
        self.zoom=levels[level]
        # Solve the orthographic projection for a new centre holding the cursor fixed.
        # Near a pole zooming out may have no north-up solution. Keep the old centre.
        if anchor:
            lat,lon=anchor
            east,north=(x-CX)/(R*self.zoom),(CY-y)/(R*self.zoom)
            rad=math.radians(lat)
            d=math.cos(rad)**2-east**2
            if d>=0:
                out=math.copysign(math.sqrt(d),math.cos(math.radians(lon-self.centre[1])))
                depth=math.sqrt(max(0,1-east*east-north*north))
                b=math.degrees(math.atan2(math.sin(rad),out)-math.atan2(north,depth))
                if abs(b)<=90:
                    self.centre=(b,globe.wrap(lon-math.degrees(math.atan2(east,out))))
        self.planet()

    def rotate(self,e):
        if not self.drag or self.busy:
            return
        x,y,lat,lon = self.drag
        dx,dy = (e.x-x)/self.scale,(e.y-y)/self.scale
        if not self.moved and dx*dx+dy*dy<9:
            return
        self.moved = True
        self.centre = (max(-90,min(90,lat+dy*.24/self.zoom)),globe.wrap(lon-dx*.24/self.zoom))
        self.planet(True)

    def release(self,e):
        if self.drag and not self.busy:
            self.rotate(e)
            self.drag = None
            if self.moved:
                self.planet()
            elif self.target(e)=="disc" and (pair := globe.inverse(e.x/self.scale,e.y/self.scale,*self.centre,CX,CY,R*self.zoom)):
                self.choose(*pair, centre=False)

    def find(self,*_):
        if not self.setting:
            self.hits = self.places.search(self.search.get(),limit=6)
            self.redraw()

    def select(self,place):
        self.choose(place.lat,place.lon,place=place)

    def choose(self, lat, lon, centre=True, place=None):
        if self.busy:
            return
        self.setting = True
        self.hits = []
        self.search.set("")
        for v,n in zip(self.coords,earth.location(lat,lon)):
            v.set(f"{n:.7f}")
        self.setting = False
        self.refresh(centre=centre,place=place)

    def point(self):
        return globe.entry(*(v.get() for v in self.coords))

    def refresh(self,*_,centre=True,place=None):
        if self.setting or self.busy:
            return
        self.notice = ""
        self.place = place
        try:
            self.pair = self.point()
            if centre:
                lat,lon = self.pair
                self.centre = (lat,lon) if self.zoom>1 else (lat*.68,globe.wrap(lon-16))
        except ValueError as ex:
            self.pair = None
            self.notice = str(ex)
        self.redraw()
        self.planet()

    def start(self):
        if self.busy:
            return
        try:
            point = self.point()
        except ValueError:
            return
        self.busy = True
        for b in self.entries:
            b.configure(state="disabled")
        self.notice = "Checking the terrain and preparing your landing…"
        self.redraw()
        def load():
            try:
                self.result.put(earth.prepare(WORLDS, *point, online=True))
            except Exception as e:
                self.result.put(e)
        threading.Thread(target=load, daemon=True).start()
        self.win.after(75, self.poll)

    def poll(self):
        if self.result.empty():
            self.win.after(75, self.poll)
            return
        result = self.result.get()
        if isinstance(result, Exception):
            self.busy = False
            for b in self.entries:
                b.configure(state="normal")
            print(result, flush=True)
            self.notice = (str(result) if isinstance(result, ValueError) else
                           "Terrain unavailable here. Check the connection or try another land pin.")[:102]
            self.redraw()
        else:
            self.world = result
            self.win.destroy()


def play():
    import gc

    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "GDAL_NUM_THREADS"):
        os.environ[key] = "1"
    os.environ.update(PROJ_NETWORK="OFF", GDAL_CACHEMAX="64")
    if not GAME.is_file():
        raise SystemExit("Build BobbinMill first")
    while True:
        app = Atlas()
        app.win.mainloop()
        if not app.world:
            break
        world = app.world
        # Release previous atlas images and Tk variables on the main thread.
        del app
        gc.collect()
        log = world/"logs"/datetime.datetime.now().strftime("trip-%Y%m%d-%H%M%S-%f")
        log.parent.mkdir(exist_ok=True)
        print("Click in the game to capture the mouse. I opens your pack. Esc, Tab or P pauses. Press G while paused to return to the globe.", flush=True)
        print(earth.NOTICE, earth.DISCLAIMER, flush=True)
        outcome = subprocess.call([GAME, "--worldforge", world, "--backend", "d3d11",
                              "--width", "1600", "--height", "900", "--log", log.with_suffix(".log"),
                              "--report", log])
        if outcome != 42:
            raise SystemExit(outcome)


if __name__ == "__main__":
    play()
