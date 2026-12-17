"""Stills of held-item poses from fixed cameras, for the reports in HANDOFF_GPT_CHARACTER_MOTION §0 (15 December).

usage: check_pose_views.py OUT
  bow-aaron   the bow held at rest, from above front-left (the angle of Aaron's screenshot, where one arm looked missing)
  bow-front   the same pose from the front, bow-right from the right
  hammer-side a hammer held while walking sideways, follow camera: the body should face where it walks, not the camera
  torch-*     a crafted torch, lit: from the front at noon, and side on at dusk standing, walking and running. The flame
              and light are the engine's (the model is unlit) and should trail back while moving
  run-side-*  the Shift run (4.0 m/s) side on, four moments of the stride: Aaron wanted more power in the legs
  ride-*      riding with the follow camera behind: straight, a left turn, a right turn, at a walk and a canter; the rider
              must stay centred on the saddle (Aaron: the seat drifted and seemed to change sides in turns)
Disposable Holme worlds; the player stands at the landing (about x 0, z 0, facing -Z towards the noon camera)."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image
import check_survival as trial

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
game = trial.GAME.with_name("FreeWorld.exe")
env = os.environ.copy(); env.pop("AYSE_PLAYER_MOTION", None)
width, height, fps = 800, 600, 20


def capture(name, steps, stills, camera, hour=12):
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="pose-") as tmp:
        world = Path(tmp)
        trial.inputs("holme", world)
        route = out/(name+"-route.json")
        route.write_text(json.dumps({"steps": steps}))
        args = [game, "--worldforge", world, "--backend", "d3d11", "--msaa", "2", "--width", str(width), "--height", str(height),
                "--virtual-fps", str(fps), "--duration", str(max(stills.values())+.45), "--script", route, "--time", str(hour),
                "--screenshot-at", "5", "--film", out/name, "--film-fov", "56", "--report", out/name, "--log", out/(name+".log"),
                *(["--camera", *map(str, camera)] if camera else [])]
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
        print(name, "ok", {k: report["worldforge"]["expedition"].get(k) for k in ("tool", "first_person")}, flush=True)


def act(t, op): return dict(t0=t, t1=t+.1, action="camp "+op)


bow = [act(4, "ready"), act(4.25, "admin refill"), act(4.55, "slot 7")]
for name, camera in (("bow-aaron", (-2.10, 180.9, -0.99, -117.3, -33.7)),
                     ("bow-front", (-0.42, 179.97, -1.32, -162.35, -5.5)),
                     ("bow-right", (1.95, 179.6, -0.6, 105, -8))):
    capture(name, bow, {name: 6.2}, camera)
side = (6.0, 179.45, -2.0, 90, -4)   # 6 m off to the east, looking west across the line he walks forward (-Z) along
hammer = [act(4, "ready"), act(4.25, "admin refill"), act(4.55, "slot 3"), dict(t0=5.2, t1=7.2, move_x=1.0)]
capture("hammer-side", hammer, {"hammer-side-start": 5.15, "hammer-side": 6.4}, None)
torch = [act(4, "ready"), act(4.25, "admin refill"), act(4.5, "make torch"), act(9.2, "slot torch"), act(9.6, "light torch")]
capture("torch-noon", torch, {"torch-noon-front": 10.6}, (-0.42, 179.97, -1.32, -162.35, -5.5))
capture("torch-dusk", torch+[dict(t0=11, t1=12.4, move_y=1.0), dict(t0=12.4, t1=13.4, move_y=1.0, sprint=True)],
        {"torch-dusk-stand": 10.6, "torch-dusk-walk": 11.9, "torch-dusk-run": 12.9}, side, 20.6)
run = [act(4, "ready"), dict(t0=5.4, t1=7.4, move_y=1.0, sprint=True)]
capture("run-side", run, {"run-side-1": 6.0, "run-side-2": 6.13, "run-side-3": 6.26, "run-side-4": 6.39}, side)
ride = [act(4, "ready"), act(4.3, "slot 0"), act(4.7, "horse"), act(4.95, "key f"), act(5.55, "key f"), act(6, "ready"),
        dict(t0=6.5, t1=9, move_y=1.0), dict(t0=9, t1=11, move_y=1.0, move_x=-1.0),
        dict(t0=11, t1=13, move_y=1.0, move_x=1.0, sprint=True), dict(t0=13, t1=15, move_y=1.0, move_x=-1.0, sprint=True)]
capture("ride", ride, {"ride-straight": 8.6, "ride-left": 10.5, "ride-right-canter": 12.5, "ride-left-canter": 14.5}, None)
print("PASS pose stills written")
