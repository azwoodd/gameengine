"""Small guarded visual checks for the expedition's outfit, lighting and sleeves."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from PIL import Image
import check_survival as trial

out = Path(sys.argv[1])
out.mkdir()
game = trial.GAME.with_name("FreeWorld.exe")
env = os.environ.copy()
env.pop("AYSE_PLAYER_MOTION", None)
width, height, fps = 800, 600, 20


def capture(name, hour, steps, stills, camera=()):
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="visual-") as tmp:
        world = Path(tmp)
        trial.inputs("holme", world)
        route = out/(name+"-route.json")
        route.write_text(json.dumps({"steps": [dict(t0=t, t1=t+.1, action="camp "+op) for t, op in steps]}))
        args = [game, "--worldforge", world, "--backend", "d3d11", "--msaa", "2",
                "--width", str(width), "--height", str(height), "--virtual-fps", str(fps),
                "--duration", str(max(stills.values())+.45), "--script", route, "--time", str(hour),
                "--screenshot-at", "5", "--film", out/name, "--film-fov", "56",
                "--report", out/name, "--log", out/(name+".log")]
        if camera:
            args += ["--camera", *map(str, camera)]
        proc = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if not (out/name/"frames.rgba").is_file():
            raise RuntimeError(proc.stdout.decode(errors="replace")[-420:])
        with (out/name/"frames.rgba").open("rb") as f:
            for key, t in stills.items():
                f.seek(round((t-5)*fps)*width*height*4)
                frame = Image.frombytes("RGBA", (width,height), f.read(width*height*4))
                frame.convert("RGB").save(out/(key+".png"))
        report = json.loads((out/(name+".json")).read_bytes())
        for r in report["script_results"]:
            d = r["detail"]
            print(name, r["check"], r["pass"], d["first_person"], d["tool"], d["job"], flush=True)
        assert not proc.returncode and not report["script_failed"]
        assert not report["worldforge"]["expedition"]["save_failed"]


capture("sleeves", 12, [(4,"ready"), (4.25,"admin refill"), (4.55,"slot 1"),
        (4.85,"view"), (6.12,"slot 2"), (7.15,"admin timber"), (7.7,"wood 3000"),
        (8.8,"hold"), (9.02,"release"), (9.35,"ready"), (10.25,"ready")],
        {"held":5.8, "saw":6.9, "work":9.28, "stroke":9.78, "return":10.3})
for name, hour in (("noon",12), ("night",23)):
    capture(name,hour,[(4.5,"ready")],{name:5.7},(-.42,179.97,-1.32,-162.35,-5.5))
