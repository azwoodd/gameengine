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
                      (4.2,"camp slot 7"), (4.4,"camp stow"), (4.8,"camp hold"),
                      (5.1,"camp release"), (5.4,"camp slot 0")]),
    "rain": (6, 16, [(3.3,"camp rain")]),
    "crown": (12, 8, [(3.3,"camp approach"), (4,"camp hold"), (7.8,"camp release"), (10,"camp down")]),
    "face": (6, 8, [(3.3,"camp kit"), (3.6,"camp slot 3"), (3.8,"yaw 165")]),
    "eyes": (5.8, 8, [(3.3,"camp kit"), (3.6,"camp slot 3"), (3.9,"camp view")]),
    "tools": (5.8, 8, [(3.3,"camp kit"), (3.6,"camp slot 3"), (4,"camp tools"), (4.3,"camp wheel hands")]),
    "trail": (5.6, 8, [(3.3,"camp map")]),
    "woodcut": (6.8, 8, [(3.3,"camp kit"), (3.6,"camp slot 3"), (3.9,"camp view"),
                           (4.1,"camp approach"), (4.9,"camp hold")]),
    "frame": (18, 8, [(3.3,"camp kit"), (3.6,"camp slot 3"), (4,"camp approach"),
                       (5,"camp hold"), (8.8,"camp release"), (10.6,"camp gather"),
                       (11,"camp tools"), (11.3,"camp slot 2"), (11.5,"camp stow"),
                       (11.8,"camp hold"), (12,"camp release"), (12.4,"teleport 0 178.46 0"),
                       (12.6,"yaw 0"), (12.9,"camp tools"), (13.3,"camp slot 3"), (13.5,"camp stow"),
                       (14.1,"camp hold"), (14.35,"camp release"), (14.75,"camp rotate"),
                       (15.3,"camp hold"), (15.55,"camp release"), (16,"camp slot 0")]),
    "wheel": (6, 8, [(3.3,"camp capture hold"), (3.6,"camp wheel hold"), (4,"camp wheel hands")]),
    "pack": (6, 7, [(3.6,"camp inventory")]),
    "swing": (5.5, 8, [(3.3,"camp approach"), (4.1,"camp hold")]),
    "shore": (13, 6.25, [(4,"travel -1.15 -60.01"), (5,"yaw -315"), (10,"yaw -315"),
                         (11,"wf expect_player_on_ground 0.3"), (11.4,"wf expect_consistent")]),
    "alps": (6, 8, [(4,"yaw -130")]),
    "walk": (6, 8, [(3.8,"yaw 20")]),
    "timber": (12, 8, [(3.3,"camp approach"), (4,"camp hold"), (7.8,"camp release"),
                        (9.6,"camp gather"), (10.2,"camp slot 1")]),
    "bundles": (13, 8, [(3.3,"camp approach"), (4,"camp hold"), (7.8,"camp release"),
                         (9.6,"camp gather"), (10,"camp craft"), (10.5,"camp slot 2"),
                         (11,"camp inventory")]),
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
        assert trip["field"] and trip["kit"] and trip["animals"]==2
        assert trip["first_person"]==(mode in ("eyes","woodcut"))
        if mode=="frame":
            assert trip["hotbar"]==[28663,12,1]+[0]*7,trip
        else:
            assert trip["hotbar"]==[0,0,1]+[0]*7 and trip["tool"]=="Wood axe"
        if mode=="tools":
            assert trip["wheel"] and not trip["swings"]
        if mode=="woodcut":
            assert trip["swings"]>=3
    elif mode=="snow":
        assert trip["kit"] and trip["hotbar"]==[0,0,1]+[0]*7
        assert trip["snow"] and trip["tracks"]>=3 and trip["tool"]==""
    elif mode=="timber":
        assert trip["stock_cm3"]>0 and trip["hotbar"]==[trip["stock_cm3"]]+[0]*9 and trip["slot"]==0
    elif mode=="bundles":
        assert trip["bundles"]>0 and trip["hotbar"]==[trip["stock_cm3"],trip["bundles"]]+[0]*8 and trip["slot"]==1
    else:
        assert trip["hotbar"]==[0]*10
    if mode=="rain":
        assert trip["forecast"]==3 and not trip["snow"]
    if mode=="crown":
        assert trip["down"]==1 and not trip["falling"]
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
