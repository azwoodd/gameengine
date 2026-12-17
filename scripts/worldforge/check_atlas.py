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
        def opening(launch):
            w=worlds[run.call_count]
            child,log=launch(w)
            return SimpleNamespace(world=w,game=child,log=log,win=SimpleNamespace(mainloop=lambda:None))
        with patch.object(app,"Atlas",side_effect=opening), patch.object(app.subprocess,"Popen") as run:
            run.return_value.wait.side_effect=[42,0]
            try:
                app.play()
            except SystemExit as exit_status:
                assert exit_status.code == 0
            assert [call.args[0][2] for call in run.call_args_list] == worlds
            for world,code in zip(worlds,(42,0)):
                trip=next((world/"logs").glob("trip-*.log"))
                assert f"exit {code} (" in trip.read_text()
    print("PASS expedition return code reopens the atlas once and launches the selected second pin")


def check_survey():
    for centre in (HOME,(0.,179.99),(0.,-179.99),(89.999,56.),(-89.999,-45.),(46.5982,7.9075),
                   (5.966928,19.2485405),(36.7878672,7.4324407),(68.7617849,-39.0416678)):
        for zoom in (1,8,512,3200,16384):
            lat,lon,_=app.survey.projection(centre,zoom,20)
            for x,y in ((700,400),(840,300),(600,560)):
                point=app.globe.inverse(x,y,*centre,*VIEW[:2],VIEW[2]*zoom)
                assert abs(lat[y//20,x//20]-point[0])<1e-8
                assert abs(app.globe.wrap(lon[y//20,x//20]-point[1]))<1e-8
                projected=app.globe.project(*point,*centre,*VIEW[:2],VIEW[2]*zoom)
                assert math.dist(projected,(x,y))<.002
    for pin in (HOME,(46.5982,7.9075),(5.966928,19.2485405)):
        image,fields=app.survey.describe(pin)
        assert image and fields[3]!="Unsurveyed"
        print("Survey",pin,fields,flush=True)
    print("PASS local and global projection against click coordinates across poles and date line",flush=True)


def check():
    import time
    import threading
    real=app.earth.prepare
    with tempfile.TemporaryDirectory(dir=app.earth.ROOT/"tests") as tmp, \
         patch.object(app,'VIEW_FILE',Path(tmp)/"view.json"), patch.object(app.earth,'ROOT',Path(tmp)), \
         patch.object(app,'WORLDS',Path(tmp)/"worlds"), \
         patch.object(app.earth.urllib.request,"build_opener",side_effect=AssertionError("unexpected network")) as net:
        app.WORLDS.mkdir()
        (Path(tmp)/'caches').mkdir()
        check_survey()
        pin=(46.5982,7.9075)
        records=[]
        for point in (pin,(5.966928,19.2485405)):
            records.append(real(app.WORLDS,*point,online=False))
        started=time.monotonic()
        atlas=app.Atlas()
        w=atlas.win

        def until(done):
            end=time.monotonic()+105
            while not done():
                w.update()
                if time.monotonic()>end:
                    raise AssertionError("Timed out waiting for atlas")
                time.sleep(.01)

        def ready():
            until(lambda: atlas.ready and atlas.animation is None)
            assert not atlas.notice,atlas.notice

        def shot(name):
            w.update()
            if len(sys.argv)>1:
                ImageGrab.grab(window=w.winfo_id()).save(Path(sys.argv[1])/f"{name}.png")

        def event(x,y,delta=120):
            return SimpleNamespace(x=round(x*atlas.scale)+atlas.offset[0],y=round(y*atlas.scale)+atlas.offset[1],delta=delta)

        def click(x,y):
            e=event(x,y)
            atlas.press(e)
            atlas.release(e)

        def move():
            old,selected=atlas.centre,atlas.pair
            atlas.press(event(734,423))
            atlas.release(event(800,460))
            assert old!=atlas.centre and atlas.pair==selected
        ready()
        print(f"Local map ready in {time.monotonic()-started:.2f} s",flush=True)
        shot("atlas")
        assert atlas.pair==HOME and atlas.covered and atlas.info[0] is not None
        move()
        click(1357,70)
        ready()
        assert atlas.centre==HOME
        click(1054,46)
        assert atlas.zoom==1600
        click(1257,46)
        assert atlas.zoom==3200
        click(1089+136*9/14,46)
        ready()
        assert 450<atlas.zoom<580 and atlas.pair==HOME
        shot("regional")
        click(160,283)
        ready()
        assert atlas.zoom==1 and atlas.pair==HOME
        shot("globe")
        move()
        old=atlas.pair
        click(370,401)
        assert atlas.pair==old
        atlas.double(event(700,408))
        assert atlas.zoom==2
        click(160,384)
        shot("suggestions")
        click(130,286)
        ready()
        assert atlas.pair==HOME and atlas.covered and atlas.zoom==3200
        click(171,334)
        shot("saved")
        i=list(atlas.recent).index(pin)
        click(153,283+i*49)
        ready()
        assert atlas.saved and atlas.pair==pin and atlas.info[0] is not None
        shot("continue")
        click(161,222)
        atlas.search.set("springfield illinois")
        shot("places")
        hit=atlas.hits[0]
        assert hit.name=="Springfield" and hit.region=="Illinois"
        click(123,281)
        ready()
        assert atlas.pair==(hit.lat,hit.lon)
        assert atlas.info[0] is None
        atlas.zoom=1
        atlas.centre=(20,-60)
        atlas.planet()
        ready()
        spot=app.globe.project(hit.lat,hit.lon,*atlas.centre,*VIEW)
        click(*spot)
        selected=atlas.pair
        dist=math.dist(app.globe.project(*selected,*atlas.centre,*VIEW),spot)*atlas.scale
        assert dist<=1
        cursor=event(*spot)
        for _ in range(6):
            atlas.scroll(cursor)
            p=app.globe.project(*selected,*atlas.centre,*VIEW[:2],VIEW[2]*atlas.zoom)
            assert math.dist(p,atlas.xy(cursor))<.01
        assert math.isclose(atlas.zoom,8) and atlas.pair==selected
        ready()
        shot("continental")
        click(*p)
        assert math.dist(selected,atlas.pair)<1e-8
        cursor.delta=-120
        for _ in range(6):
            atlas.scroll(cursor)
        assert math.isclose(atlas.zoom,1)
        click(172,223)
        atlas.search.set(f"{selected[0]:.7f}° N, {-selected[1]:.7f}° W")
        assert app.earth.destination(app.WORLDS,*selected)==app.earth.destination(app.WORLDS,*atlas.hits[0])
        atlas.search.set("12, 181")
        atlas.start()
        assert not atlas.hits and not atlas.busy
        atlas.back()
        assert atlas.section=="main"
        atlas.choose(*HOME)
        ready()
        w.geometry("1024x640")
        w.update()
        shot("compact")
        click(100,394)
        assert atlas.section=="Suggested Locations"
        atlas.back()
        with patch.object(app.earth,'prepare',side_effect=ValueError("No local data at this pin")):
            atlas.start()
            until(lambda: not atlas.busy)
            assert "No local data" in atlas.notice and atlas.pair==HOME
            shot("failure")
            atlas.back()
        w.geometry("1440x810")
        w.update()
        gate=threading.Event()
        stages=[]
        def offline(parent,*point,online,progress):
            assert online
            def report(stage):
                stages.append(stage)
                progress(stage)
                if "Loweswater" in stage:
                    gate.wait(10)
            return real(parent,*point,online=False,progress=report)
        with patch.object(app.earth,'prepare',side_effect=offline) as prepare:
            click(1235,750)
            atlas.start()
            until(lambda: "Loweswater" in atlas.message)
            shot("loading")
            gate.set()
            until(lambda: atlas.world)
            assert atlas.world==app.earth.destination(app.WORLDS,*HOME)
            prepare.assert_called_once()
            assert "Recording the expedition" in stages
            def visit(world):
                return app.launch_game(world,["--duration","4","--time","8","--screenshot-at","3.5",
                                              "--screenshot",Path(sys.argv[1])/"arrival.png"])
            native=len(sys.argv)>1
            atlas=app.Atlas(launch=visit if native else None)
            w=atlas.win
            ready()
            assert atlas.saved and atlas.pair==HOME and atlas.zoom==3200
            click(172,336)
            click(151,282+49*list(atlas.recent).index(pin))
            ready()
            before=(records[0]/"world.json").read_bytes()
            click(1235,750)
            if native:
                until(lambda: atlas.game or not atlas.busy)
                assert atlas.game,atlas.notice
                shot("native")
            until(lambda: atlas.world or not atlas.busy)
            if native:
                assert atlas.world,atlas.notice
                assert atlas.game.wait(timeout=60)==0
                log=atlas.log.read_text(encoding="utf8")
                assert log.index("renderer ready")<log.index("waiting for landing")<log.index("landing ready")
                assert (Path(sys.argv[1])/"arrival.png").is_file()
                print("PASS native atlas load, collision-ready first frame, Alps arrival",flush=True)
                (Path(sys.argv[1])/"arrival.log").write_text(log,encoding="utf8")
            assert atlas.world==records[0] and (atlas.world/"world.json").read_bytes()==before
            assert "Restoring the expedition" in stages
            print("PASS saved, suggested, pan, wheel, slider, compass, loading, retry, return, existing folder",flush=True)
        atlas=app.Atlas()
        w=atlas.win
        ready()
        assert atlas.pair==pin and atlas.centre==pin
        atlas.back()
        net.assert_not_called()
        print(f"PASS Springfield click {dist:.4f} px, outside ignored, invalid coordinates, offline, restore, back",flush=True)


if __name__ == "__main__":
    check()
    check_return()
