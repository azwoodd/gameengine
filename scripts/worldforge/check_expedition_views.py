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
    if mode=="timber":
        assert trip["stock_cm3"]>0 and trip["hotbar"]==[trip["stock_cm3"]]+[0]*9 and trip["slot"]==0
    elif mode=="bundles":
        assert trip["bundles"]>0 and trip["hotbar"]==[trip["stock_cm3"],trip["bundles"]]+[0]*8 and trip["slot"]==1
    else:
        assert trip["hotbar"]==[0]*10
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
