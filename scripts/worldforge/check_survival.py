"""Guarded, offline live Field smoke test. Only test terrain and disposable saves."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth

GAME = Path(__file__).resolve().parents[2] / "build/windows-runtime/engine/BobbinMill.exe"
TESTS = earth.ROOT / "tests"
PINS = {"holme": earth.ANCHOR, "africa": (5.9669, 19.2485), "alps": (46.5982, 7.9075)}


def inputs(pin, work):
    # The cached templates provide immutable art and ground, never a saves directory.
    base = earth.destination(TESTS, *earth.location(*PINS[pin]))
    if not base.exists():
        base = earth.prepare(TESTS, *PINS[pin], online=False)
    for name in ("world.json", "ground.i32"):
        if (base/name).is_file():
            shutil.copyfile(base/name, work/name)
    for name in ("terrain", "nature", "joinery"):
        if (base/name).is_dir():
            shutil.copytree(base/name, work/name)


def day(view,pin):
    # Only actor positioning is scripted. Orders go through the same scancodes,
    # menu rows, live target checks, item costs and job durations as a player.
    steps = []
    # Allow asynchronous terrain workers to populate the full census circle in virtual time.
    t = 360.0 if view in ("day","book","rack") else 22.0 if view in ("morning","fire") else 9.0

    def do(action, wait=.2):
        nonlocal t
        steps.append(dict(t0=t, t1=t+.1, action="camp "+action))
        t += wait

    def key(name, wait=.2):
        do("key "+name, wait)

    def gather(i, seconds):
        # Start each first-day search at the landing. Chaining nearest
        # resources can lead an unarmed actor directly through a wolf pack.
        if view in ("day","morning","fire") and pin=="holme":
            do("seek 0",.5)
        do("seek "+str(i), 1.25)
        key("e", seconds)

    def make(parts, seconds):
        key("q")
        for item in parts:
            do("ingredient "+str(item), .2)
        key("enter", seconds)

    do("ready")
    if view in ("day", "morning", "fire"):
        if view=="day":
            do("survey")
        for _ in range(6):
            gather(100, 2.3)
        for _ in range(2):
            gather(102, 4.8)
        overnight=pin=="holme" and view in ("day","morning")
        for _ in range(5 if overnight else 3):
            gather(101, 2.8)
        for _ in range(2):
            gather(105, 3.4)
        gather(104, 8)
        gather(103, 4.4)
        make([100], 3)     # sharp flakes
        make([102,102], 4.5)   # cord
        make([102], 2)     # tinder
        if overnight:
            make([102], 2)  # spare tinder for the cold hours before dawn
        make([101,101,111], 5.5)   # fire drill
        make([105,105,111], 5.5)   # vessel
        gather(120, 3.5)
        do("seek 0", 1.8)
        key("h", 5.6)
        do("seek 1", 1.2)
        key("e", 6.6)
        key("l", 2)
        make([120], 1)
        make([104], 17)
        key("e", 1)
        key("e", 1)
        key("u", 3)
        key("y", 2)
        if view == "fire":
            do("view")
        else:
            key("z", 3)
            if overnight:
                key("l", 2)
                key("e", 6.6)  # rekindle the fire after the long rest
            key("z", 3)
            do("ready")
    elif view == "rack":
        key("f", 1)
        key("g")
        key("e")   # return the axe, then take it back
        key("g")
        key("e")
        for i in range(1,10):
            do("slot "+str(i))
        do("slot 0")
    elif view == "book":
        # Check the suggested page tracks the next recipe. No preloaded stock.
        for item, gather_time, work_time in ((100,2.5,3), (102,4.8,4.5), (101,2.8,5.5)):
            gather(item, gather_time)
            key("q")
            key("b")
            key("c", work_time)
    elif view == "pickups":
        do("look 103", 2)
        do("view")
    elif view == "crafting":
        gather(100, 2.5)
        gather(102, 4.8)
        gather(101, 2.8)
        gather(105, 3.4)
        gather(104, 8)
        make([100], 3)
        make([102,102], 4.5)
        key("q")
        do("ingredient 101")
        do("ingredient 101")
        do("ingredient 111")
        key("b")
    return steps, t+2


def play(work, out, name, steps, duration, render=False, hour=8, expect=0, resume=False, virtual=None):
    route = out/(name+"-route.json")
    route.write_text(json.dumps({"steps":steps}), encoding="utf8")
    args = [GAME, "--worldforge", work, "--virtual-fps", "15" if not render or name.endswith(("morning","fire","crafting")) else "0", "--duration", str(duration),
            "--time", str(hour), "--script", route, "--log", out/(name+".log"), "--report", out/name]
    if virtual is not None: args[args.index("--virtual-fps")+1]=str(virtual)
    if resume: args.append("--atlas-loading")
    if render:
        args += ["--backend","d3d11","--width","1600","--height","900",
                 "--screenshot",out/(name+".png"),"--screenshot-at",str(duration-.45)]
    else:
        args.append("--headless")
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != expect:
        raise RuntimeError((name,proc.returncode,proc.stdout.decode(errors="replace")[-1500:]))
    if expect:
        return
    result = json.loads((out/(name+".json")).read_bytes())
    state = result["worldforge"]["expedition"]
    print(name, state, flush=True)
    assert not result["script_failed"] and not state["fault"] and not state["save_failed"]
    return state


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("pin", choices=PINS)
    parser.add_argument("view", choices=["day","morning","fire","pickups","crafting","landing","book","rack"])
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TESTS,prefix="first-day-") as root:
        work=Path(root)
        inputs(args.pin,work)
        steps,duration=day(args.view,args.pin)
        result=play(work,args.out,args.pin+"-"+args.view,steps,duration,args.view not in ("day","book","rack"),
                    21 if args.view=="fire" else 11 if args.view=="morning" else 8)
        if args.view in ("day","morning"):
            assert result["goals"]==63 and result["day"]>=2 and result["health"]>0
        if args.view=="rack":
            route=json.loads((args.out/(args.pin+"-rack.json")).read_bytes())["script_results"]
            visits=[s["detail"]["hotbar"] for s in route if s["check"]=="camp key g"]
            assert visits==[[1]*9+[0],[0]+[1]*8+[0]],visits
            assert result["kit"] and result["hotbar"]==[1]*9+[0]
            assert result["selection_count"]==10 and result["slot"]==9 and not result["tool"]
        if args.view=="book":
            assert result["goals"]==3 and result["pack"]["Fire drill"]==1
        if args.view=="fire":
            assert result["fires"] and result["goals"]&4
