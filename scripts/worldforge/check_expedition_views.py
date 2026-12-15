"""Capture expedition reference frames. Run behind guard.py, one renderer at a time."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth

GAME = Path(__file__).resolve().parents[2]/"build/windows-runtime/engine/BobbinMill.exe"
TESTS = earth.ROOT/"tests"
# Duration, initial local hour, scripted key transitions. The shore uses the existing M2 view.
ROUTES = {
    "landing": (5, 8, []),
    "snow": (10, 8, [(3.3,"camp kit"), (3.6,"camp snow"), (3.8,"camp tools"),
                      (4.2,"camp slot rake"), (4.4,"camp stow"), (4.8,"camp hold"),
                      (5.1,"camp release"), (5.4,"camp slot 0")]),
    "rain": (6, 16, [(3.3,"camp rain")]),
    "crown": (12, 8, [(2.6,"camp kit"), (3,"camp slot 1"), (3.3,"camp approach"), (4,"camp hold"), (7.8,"camp release"), (10,"camp down")]),
    "face": (6, 8, [(3.3,"camp kit"), (3.6,"camp slot 1"), (3.8,"yaw 165")]),
    "eyes": (5.8, 8, [(3.3,"camp kit"), (3.6,"camp slot 1"), (3.9,"camp view")]),
    "tools": (5.8, 8, [(3.3,"camp kit"), (3.6,"camp slot 1"), (4,"camp tools"), (4.3,"camp wheel hands")]),
    "trail": (5.6, 8, [(3.3,"camp map")]),
    "woodcut": (6.8, 8, [(3.3,"camp kit"), (3.6,"camp slot 1"), (3.9,"camp view"),
                           (4.1,"camp approach"), (4.9,"camp hold")]),
    "frame": (15, 8, [(3.3,"camp kit"), (3.6,"camp slot 1"), (4,"camp approach"),
                       (5,"camp hold"), (8.8,"camp release"), (11,"camp slot 3"),
                       (12,"camp build"), (12.4,"camp rotate"), (12.8,"camp craft")]),
    "wheel": (6, 8, [(3.3,"camp capture hold"), (3.6,"camp wheel hold"), (4,"camp wheel hands")]),
    "pack": (6, 7, [(3.6,"camp inventory")]),
    "swing": (5.5, 8, [(3.3,"camp approach"), (4.1,"camp hold")]),
    "shore": (13, 6.25, [(4,"travel -1.15 -60.01"), (5,"yaw -315"), (10,"yaw -315"),
                         (11,"wf expect_player_on_ground 0.3"), (11.4,"wf expect_consistent")]),
    "alps": (6, 8, [(4,"yaw -130")]),
    "walk": (6, 8, [(3.8,"yaw 20")]),
    "timber": (32, 8, [(3.3,"camp approach"), (4,"camp hold"), (27.8,"camp release"),
                        (30.6,"camp gather"), (31,"camp slot 1")]),
    "rope": (13, 8, [(3.3,"camp kit"), (3.6,"camp slot 1"), (4,"camp approach"), (4.5,"camp hold"), (8.3,"camp release"),
                        (10.6,"camp slot 9"), (11,"camp hold"), (11.4,"camp release")]),
}


def capture(out, mode, backend):
    pin = (46.5982,7.9075) if mode=="alps" else earth.ANCHOR
    template = earth.prepare(TESTS,*pin,online=False)
    duration, hour, actions = ROUTES[mode]
    name = f"{mode}-{backend}"
    route = out/(name+"-route.json")
    data = [dict(t0=t,t1=t+.12,action=a) for t,a in [(3,"camp ready"),*actions]]
    if mode=="walk":
        data.append(dict(t0=4,t1=6,move_y=1))
    if mode=="snow":
        data.append(dict(t0=5.9,t1=7.5,move_y=1))
    route.write_text(json.dumps({"steps":data}),encoding="utf8")
    with tempfile.TemporaryDirectory(dir=TESTS,prefix="expedition-frame-") as temp:
        work = Path(temp)
        for file in ("world.json","ground.i32"):
            if (template/file).exists():
                shutil.copyfile(template/file,work/file)
        for folder in ("nature","joinery","terrain"):
            if (template/folder).exists():
                shutil.copytree(template/folder,work/folder)
        subprocess.run([GAME,"--worldforge",work,"--backend",backend,"--width","1600","--height","900",
                        "--time",str(hour),"--duration",str(duration),"--screenshot-at",str(duration-.75),
                        "--screenshot",out/(name+".png"),"--script",route,"--log",out/(name+".log"),
                        "--report",out/name],check=True)
    report = json.loads((out/(name+".json")).read_bytes())
    trip = report["worldforge"]["expedition"]
    assert not report["script_failed"] and not trip["save_failed"] and not trip["pending"]
    assert (out/(name+".png")).stat().st_size > 0
    assert hour*3600 < trip["clock_s"] <= hour*3600+duration*30+2
    if mode in ("face","eyes","tools","woodcut","frame"):
        assert trip["field"] and trip["kit"] and 0<trip["animals"]<=18
        assert trip["first_person"]==(mode in ("eyes","woodcut"))
        if mode=="frame":
            assert trip["hotbar"]==[1]*9+[0] and trip["pieces"]==1 and not trip["members"] and not trip["huts"] and "branches" in trip["message"],trip
        else:
            assert trip["hotbar"]==[1]*9+[0] and trip["tool"]=="Wood axe"
        if mode=="tools":
            assert trip["wheel"] and not trip["swings"]
        if mode=="woodcut":
            assert trip["swings"]>=3
    elif mode=="snow":
        assert trip["kit"] and trip["hotbar"]==[1]*9+[0]
        assert trip["snow"] and trip["tracks"]>=3 and trip["tool"]==""
    elif mode=="timber":
        assert trip["pieces"]==1 and not trip["stock_cm3"] and trip["hotbar"]==[0]*10 and trip["slot"]==9
        assert trip["swings"]==48
    elif mode=="crown":
        assert trip["hotbar"]==[1]*9+[0] and trip["tool"]=="Wood axe" and trip["swings"]==8
        assert trip["down"]==1 and not trip["falling"]
    elif mode=="rope":
        assert trip["rope"] and trip["hotbar"]==[1]*9+[0] and trip["slot"]==8
    else:
        assert trip["hotbar"]==[0]*10
    if mode=="rain":
        assert trip["forecast"]==3 and not trip["snow"]
    if mode=="trail":
        assert trip["map"]
    if mode=="wheel":
        assert trip["wheel"] and trip["swings"]==0
    if mode=="swing":
        assert trip["swings"]>0
    print("PASS", name, report["final"]["state"], trip, flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",required=True,type=Path,help="Fresh folder for reports and PNGs")
    parser.add_argument("--backend",choices=("d3d11","d3d12"),default="d3d11")
    parser.add_argument("views",nargs="+",choices=ROUTES)
    args = parser.parse_args()
    args.out.mkdir()
    for view in args.views:
        capture(args.out,view,args.backend)
