"""Desktop start screen. play_survival.cmd keeps this and the child engine in one guard job."""
import datetime
import json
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
# Hand-drawn equirectangular locator only. All elevation and land checks use the raster at the pin.
LAND = [
    "-168 65 -158 71 -143 70 -130 72 -118 68 -97 73 -83 66 -92 60 -82 52 -78 60 -65 61 -53 49 -66 46 -73 40 -81 32 -80 25 -84 29 -95 29 -96 20 -90 22 -83 15 -78 9 -82 8 -90 13 -105 21 -110 30 -114 23 -124 42 -125 50 -131 55 -143 60 -153 58 -163 54 -157 60 -166 60",
    "-80 9 -73 12 -62 10 -50 2 -46 -1 -35 -6 -40 -20 -49 -28 -58 -35 -65 -49 -65 -55 -75 -52 -74 -40 -70 -27 -75 -15 -81 -6",
    "-73 77 -60 82 -22 83 -12 76 -22 70 -43 59 -53 64 -57 75",
    "-17 15 -10 30 1 36 11 37 14 32 28 31 33 29 43 12 51 12 47 4 41 -1 39 -11 35 -19 32 -28 26 -34 17 -35 12 -20 13 -10 9 2 -3 5 -12 7",
    "-9 36 -9 44 -2 44 -5 49 7 54 12 55 5 59 12 66 27 71 41 66 38 63 64 69 74 73 78 67 89 74 105 77 116 72 143 72 165 69 180 68 180 63 164 61 159 52 155 51 158 61 141 57 142 47 134 43 130 34 125 38 121 31 116 23 108 21 109 13 105 9 100 14 103 2 99 6 97 16 91 23 88 22 80 9 76 10 71 21 67 24 58 26 54 28 56 22 44 13 34 29 32 31 36 36 29 36 24 40 23 36 16 44 17 38 13 40 9 44 2 42 -1 37",
    "113 -22 121 -18 129 -14 133 -12 137 -16 142 -11 146 -19 153 -26 150 -36 144 -39 136 -35 131 -32 116 -35",
    "95 5 108 -6 115 -8 104 -6", "109 1 118 7 117 -3 111 -4", "130 -3 140 -3 151 -10 142 -9",
    "47 -13 50 -16 46 -26 43 -23", "130 31 140 41 145 44 142 37", "-8 58 -4 58 1 51 -5 50 -3 54",
    "-10 55 -6 55 -6 52 -10 51", "-25 66 -14 66 -19 63", "166 -46 178 -36 175 -43",
    "-180 -73 -135 -75 -95 -72 -63 -62 -69 -73 -50 -78 -8 -71 25 -70 60 -66 108 -66 153 -70 180 -78 180 -90 -180 -90"
]
INK, SEA, GOLD, PAPER, MUTED = "#101f23", "#152f35", "#fac281", "#f5f1df", "#98b6af"


class Atlas:
    def __init__(self):
        self.win = w = tk.Tk()
        w.title("Bobbin Mill   /   Expeditions")
        w.resizable(False, False)
        w.geometry("1100x660")
        c = self.canvas = tk.Canvas(w, width=1100, height=660, bg=INK, highlightthickness=0)
        c.pack()
        self.result = queue.Queue()
        self.world = None
        self.busy = False
        def text(x, y, s, size=10, color=PAPER, family="Segoe UI", **kw):
            return c.create_text(x, y, text=s, font=(family, -size), fill=color, anchor="nw", **kw)
        text(40, 28, "B O B B I N    M I L L     /     W O R L D F O R G E", 12, GOLD, "Segoe UI Semibold")
        text(38, 52, "Choose your landing", 40, PAPER, "Georgia")
        text(41, 110, "Click the atlas or enter coordinates. Each landing keeps its own camp.", 15, MUTED)
        c.create_rectangle(40, 161, 760, 521, fill=SEA, outline="#476466")
        for coords in LAND:
            points = list(map(float, coords.split()))
            xy = [400+2*v if not i%2 else 341-2*v for i, v in enumerate(points)]
            c.create_polygon(*xy, fill="#477066", outline="#88a991", width=1)
        for i in range(-150, 151, 30):
            x = 400+2*i
            c.create_line(x, 161, x, 521, fill="#345454", dash=(2, 4))
            text(x-9, 529, f"{i}°", 11, MUTED)
        for i in range(-60, 61, 30):
            c.create_line(40, 341-i*2, 760, 341-i*2, fill="#40605c", dash=(4, 3))
        for x, y, title in ((172, 364, "PACIFIC"), (311, 318, "ATLANTIC"), (523, 376, "INDIAN")):
            text(x, y, " ".join(title), 11, "#7f9d9d", "Georgia")
        text(40, 564, "QUICK LANDINGS", 11, GOLD, "Segoe UI Semibold")
        c.create_line(792, 39, 792, 620, fill="#30474a")
        text(825, 47, "01    /    MAP PIN", 12, GOLD, "Segoe UI Semibold")
        self.title = text(823, 79, "", 24, PAPER, "Georgia")
        self.coords = []
        self.entries = []
        for i, label in enumerate(("LATITUDE", "LONGITUDE")):
            x = 825+124*i
            text(x, 139, label, 11, MUTED)
            var = tk.StringVar()
            self.coords.append(var)
            entry = tk.Entry(w, font=("Consolas", -14), width=12, relief="flat", bg="#223b3f", fg=PAPER,
                             insertbackground=GOLD, textvariable=var, justify="center")
            c.create_window(x, 163, width=113, height=36, window=entry, anchor="nw")
            self.entries.append(entry)
            entry.bind("<Return>", lambda _: self.start())
            var.trace_add("write", self.refresh)
        text(825, 226, "02    /    TERRAIN", 12, GOLD, "Segoe UI Semibold")
        self.region = text(825, 257, "", 15, PAPER, width=234)
        text(825, 310, "Real elevation • 1:1 scale\nGenerated vegetation\nLocal exploration area", 14, MUTED)
        text(825, 397, "First visits may download up to four\nCopernicus tiles (65 MB each).\nWater and unsafe slopes are refused.", 12, MUTED)
        self.notice = text(825, 466, "", 13, GOLD, width=236)
        self.buttons = []
        def button(x, y, width, label, fn, primary=False):
            b = tk.Button(w, text=label, font=("Segoe UI Semibold", -14), bg=GOLD if primary else "#223b3f",
                          fg=INK if primary else PAPER, relief="flat", activebackground=PAPER, bd=0, command=fn,
                          cursor="hand2")
            c.create_window(x, y, width=width, height=48 if primary else 38, window=b, anchor="nw")
            self.buttons.append(b)
            return b
        for i, (title, pair) in enumerate([("Holme Wood", earth.ANCHOR), ("Lake District", (54.6, -3.4)),
                                          ("Bernese Alps", (46.5982, 7.9075))]):
            button(40+160*i, 588, 148, title, lambda p=pair: self.choose(*p))
        self.recent = []
        for path in sorted(WORLDS.glob("expedition-*/world.json"), key=lambda p:p.stat().st_mtime, reverse=True):
            try:
                self.recent.append(earth.location(*json.loads(path.read_bytes())["pin"]))
            except (ValueError, TypeError, KeyError, OSError):
                continue
        if self.recent:
            button(536, 588, 224, "Previous landings   ›", self.cycle)
        self.launch = button(825, 560, 237, "Begin expedition   →", self.start, True)
        c.bind("<Button-1>", lambda e: self.choose((341-e.y)/2, (e.x-400)/2)
               if 40 <= e.x <= 760 and 161 <= e.y <= 521 else None)
        self.choose(*(self.recent or [earth.ANCHOR])[0])
        w.protocol("WM_DELETE_WINDOW", lambda: None if self.busy else w.destroy())

    def cycle(self):
        self.recent.append(self.recent.pop(0))
        self.choose(*self.recent[0])

    def choose(self, lat, lon):
        if not self.busy:
            for v, n in zip(self.coords, earth.location(lat, lon)):
                v.set(f"{n:.7f}")

    def point(self):
        return earth.location(*(float(v.get()) for v in self.coords))

    def refresh(self, *_):
        c = self.canvas
        c.delete("pin")
        try:
            pair = self.point()
        except ValueError:
            c.itemconfigure(self.notice, text="Enter valid decimal coordinates.")
            return
        lat, lon = pair
        x, y = 400+2*lon, 341-2*lat
        for r in (12, 5):
            c.create_oval(x-r,y-r,x+r,y+r,outline=GOLD,width=2,fill=GOLD if r == 5 else "",tags="pin")
        home = pair == earth.location(*earth.ANCHOR)
        visited = earth.destination(WORLDS, *pair).is_dir()
        c.itemconfigure(self.title, text="Holme Wood" if home else "Saved landing" if visited else "New landing")
        c.itemconfigure(self.region, text="Loweswater\nCanopy-corrected ground" if home else
                        "Copernicus GLO-30\nSurface including tree cover")
        c.itemconfigure(self.notice, text="")
        self.launch.configure(text="Return to camp   →" if visited else "Begin expedition   →")

    def start(self):
        if self.busy:
            return
        try:
            point = self.point()
        except ValueError:
            return
        self.busy = True
        for b in self.buttons+self.entries:
            b.configure(state="disabled")
        self.canvas.itemconfigure(self.notice, text="Checking the terrain and preparing your landing…")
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
            for b in self.buttons+self.entries:
                b.configure(state="normal")
            print(result, flush=True)
            self.canvas.itemconfigure(self.notice, text=(str(result) if isinstance(result, ValueError) else
                    "Terrain unavailable here. Check the connection or try another land pin.")[:102])
        else:
            self.world = result
            self.win.destroy()


if __name__ == "__main__":
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "GDAL_NUM_THREADS"):
        os.environ[key] = "1"
    os.environ.update(PROJ_NETWORK="OFF", GDAL_CACHEMAX="64")
    if not GAME.is_file():
        raise SystemExit("Build BobbinMill first")
    app = Atlas()
    app.win.mainloop()
    if app.world:
        log = app.world/"logs"/datetime.datetime.now().strftime("trip-%Y%m%d-%H%M%S")
        log.parent.mkdir(exist_ok=True)
        print("Click in the game to capture the mouse. I opens your pack. Tab releases the cursor.", flush=True)
        print(earth.NOTICE, earth.DISCLAIMER, flush=True)
        raise SystemExit(subprocess.call([GAME, "--worldforge", app.world, "--backend", "d3d11",
                              "--width", "1600", "--height", "900", "--log", log.with_suffix(".log"),
                              "--report", log]))
