"""Run under guard.py on the Windows desktop. Exercises the actual Tk launcher offline."""
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from PIL import ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition as app
from atlas_art import VIEW, HOME


def check_return():
    # Exercise status 42, a fresh atlas window, another pin and ordinary exit.
    with tempfile.TemporaryDirectory(dir=app.earth.ROOT/"tests") as temp:
        worlds=[Path(temp)/k for k in ("first","second")]
        for world in worlds:
            world.mkdir()
        choices=[SimpleNamespace(world=w,win=SimpleNamespace(mainloop=lambda:None)) for w in worlds]
        with patch.object(app,"Atlas",side_effect=choices), patch.object(app.subprocess,"call",side_effect=[42,0]) as run:
            try:
                app.play()
            except SystemExit as exit_status:
                assert exit_status.code == 0
            assert [call.args[0][2] for call in run.call_args_list] == worlds
    print("PASS expedition return code reopens the atlas once and launches the selected second pin")


def check():
    with patch.object(app.earth,"prepare",side_effect=AssertionError("unexpected preparation")) as prepare, \
         patch.object(app.earth.urllib.request,"build_opener",side_effect=AssertionError("unexpected network")) as net:
        atlas = app.Atlas()
        w = atlas.win
        def shot(name):
            w.update()
            if len(sys.argv)>1:
                ImageGrab.grab(window=w.winfo_id()).save(Path(sys.argv[1])/f"{name}.png")
        try:
            atlas.choose(*HOME)
            shot("atlas")
            atlas.search.set("springfield illinois")
            shot("places")
            hit = atlas.hits[0]
            assert hit.name=="Springfield" and hit.region=="Illinois"
            atlas.entries[0].event_generate("<Return>")
            w.update()
            if atlas.place is None:  # Event delivery can require keyboard focus.
                atlas.press(SimpleNamespace(x=100*atlas.scale,y=280*atlas.scale))
            assert atlas.pair == (hit.lat,hit.lon)
            atlas.centre = (20,-60)
            atlas.planet()
            spot = app.globe.project(hit.lat,hit.lon,*atlas.centre,*VIEW)
            def click(x,y):
                e = SimpleNamespace(x=round(x*atlas.scale),y=round(y*atlas.scale))
                atlas.press(e)
                atlas.release(e)
            click(*spot)
            pin = atlas.pair
            dist = math.dist(app.globe.project(*pin,*atlas.centre,*VIEW),spot)*atlas.scale
            assert dist <= 1
            click(410,400)
            assert atlas.pair == pin
            # Zoom must keep both the cursor's geographic point and the camp ID.
            cursor=SimpleNamespace(x=round(spot[0]*atlas.scale),y=round(spot[1]*atlas.scale),delta=120)
            for _ in range(6):
                atlas.scroll(cursor)
                p=app.globe.project(*pin,*atlas.centre,*VIEW[:2],VIEW[2]*atlas.zoom)
                assert math.dist(p,(cursor.x/atlas.scale,cursor.y/atlas.scale))<.01
            assert atlas.zoom==8 and atlas.pair==pin
            shot("zoom")
            click(*p)
            assert math.dist(pin,atlas.pair)<1e-8
            cursor.delta=-120
            for _ in range(6):
                atlas.scroll(cursor)
            assert atlas.zoom==1
            atlas.coords[0].set(f"{pin[0]:.7f}° N")
            atlas.coords[1].set(f"{-pin[1]:.7f}° W")
            assert app.earth.destination(app.WORLDS,*pin)==app.earth.destination(app.WORLDS,*atlas.point())
            e = SimpleNamespace(x=720*atlas.scale,y=369*atlas.scale)
            old = atlas.centre
            atlas.press(e)
            atlas.release(SimpleNamespace(x=e.x+100,y=e.y+50))
            assert old!=atlas.centre and atlas.pair==pin
            atlas.coords[1].set("181")
            atlas.start()
            assert atlas.pair is None and not atlas.busy
            prepare.assert_not_called()
            net.assert_not_called()
            print(f"PASS Springfield hit to click {dist:.4f} px, outside ignored, folder match, drag, invalid input, offline")
        finally:
            w.destroy()


if __name__ == "__main__":
    check()
    check_return()
