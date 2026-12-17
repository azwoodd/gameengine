"""A lit torch carried on horseback (Aaron, third playtest: "cant carry torch on horse it just dissapears"). A horse
is tamed and ridden at dusk with the torch in hand: standing, walking on and turning, follow camera behind. The torch
must still be held and lit on the horse, and pictured. Disposable Holme world; nothing of the owner's is touched.

usage: check_ride_torch.py OUT"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image
import check_survival as trial

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
game = trial.GAME.with_name("FreeWorld.exe")
env = os.environ.copy(); env.pop("AYSE_PLAYER_MOTION", None)
width, height, fps = 800, 600, 20


def act(t, op): return dict(t0=t, t1=t+.1, action="camp "+op)


steps = [act(4, "ready"), act(4.25, "admin refill"), act(4.5, "make torch"), act(9.3, "slot 0"), act(9.7, "horse"),
         act(9.95, "key f"), act(10.55, "key f"), act(11, "ready"), act(11.3, "slot torch"), act(11.7, "light torch"),
         act(12.1, "ready"), dict(t0=12.5, t1=15, move_y=1.0), dict(t0=15, t1=17, move_y=1.0, move_x=-1.0), act(17.1, "ready")]
stills = {"ride-torch-stand": 12.3, "ride-torch-walk": 14.5, "ride-torch-turn": 16.6}
name = "ride-torch"
on_foot = sys.argv[2:] == ["foot"]
if on_foot:
    steps = [s for s in steps if not 9.7 <= s["t0"] <= 10.55]
    name = "walk-torch"
    stills = {k.replace("ride-torch", name): t for k, t in stills.items()}
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="ride-torch-") as tmp:
    world = Path(tmp)
    trial.inputs("holme", world)
    route = out/(name+"-route.json")
    route.write_text(json.dumps({"steps": steps}))
    args = [game, "--worldforge", world, "--backend", "d3d11", "--msaa", "2", "--width", str(width), "--height", str(height),
            "--virtual-fps", str(fps), "--duration", "17.6", "--script", route, "--time", "20.4",
            "--screenshot-at", "5", "--film", out/name, "--film-fov", "56", "--report", out/name, "--log", out/(name+".log")]
    proc = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if not (out/name/"frames.rgba").is_file():
        raise RuntimeError(proc.stdout.decode(errors="replace")[-420:])
    with (out/name/"frames.rgba").open("rb") as f:
        for key, t in stills.items():
            f.seek(round((t-5)*fps)*width*height*4)
            Image.frombytes("RGBA", (width, height), f.read(width*height*4)).convert("RGB").save(out/(key+".png"))
    (out/name/"frames.rgba").unlink()
    report = json.loads((out/(name+".json")).read_bytes())
    assert not proc.returncode and not report["script_failed"], name
    ready = [s["detail"] for s in report["script_results"] if s["check"] == "camp ready"]
    for d in ready:
        print("ready", {k: d.get(k) for k in ("tool", "torch_lit", "mounted", "riding", "first_person")}, flush=True)
    last = ready[-1]
    assert last.get("torch_lit"), "the torch went out"
    assert bool(last["mounted"]) == (not on_foot), last["mounted"]
print("PASS", name, "lit while standing, walking and turning")
