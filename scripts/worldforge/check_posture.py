"""Stills of crouching and crawling from fixed low cameras (Aaron, 16 December: "crouching is fine generally but the
feet clip into the floor", "arms mess up when crawling (laying)").

usage: check_posture.py OUT
  crouch-side, crouch-front    crouched and still, side on and from the front at boot height: the soles should rest on
                               the ground, not sink into it
  crouch-walk-1..2             walking crouched, two moments of the step
  prone-side, prone-front      lying on the forearms, still
  crawl-1..3                   crawling forwards, three moments
The Holme world of check_pose_views: the player stands at the landing (about x 0, z 0) facing -Z."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image
import check_survival as trial

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
game = trial.GAME.with_name("FreeWorld.exe")
env = os.environ.copy(); env.pop("AYSE_PLAYER_MOTION", None)
width, height, fps = 800, 600, 20


def capture(name, steps, stills, camera, hour=12):
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="posture-") as tmp:
        world = Path(tmp)
        trial.inputs("holme", world)
        route = out/(name+"-route.json")
        route.write_text(json.dumps({"steps": steps}))
        args = [game, "--worldforge", world, "--backend", "d3d11", "--msaa", "2", "--width", str(width), "--height", str(height),
                "--virtual-fps", str(fps), "--duration", str(max(stills.values())+.45), "--script", route, "--time", str(hour),
                "--screenshot-at", "5", "--film", out/name, "--film-fov", "40", "--report", out/name, "--log", out/(name+".log"),
                "--camera", *map(str, camera)]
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
        e = report["worldforge"]["expedition"]
        print(name, "ok", {k: e.get(k) for k in ("posture", "feet_y")}, flush=True)
        return e


def act(t, op): return dict(t0=t, t1=t+.1, action="camp "+op)


# He stands at about (0, 178.41, 0). The tool rack is to his east, so the cameras look from the west and behind-left,
# a little above the grass. Yaw 0 looks along -Z and -90 along +X.
side = (-2.3, 179.0, -0.4, -90, -13)    # 2.3 m west, looking east across him
front = (-1.7, 179.1, 1.8, -43, -15)    # behind-left, looking at his heels
hold = dict(t0=4.2, t1=12, crouch=True)
crouch = capture("crouch", [act(4, "ready"), hold], {"crouch-side": 6.0}, side)
assert crouch["posture"] > .9
capture("crouch-f", [act(4, "ready"), hold], {"crouch-front": 6.0}, front)
capture("crouch-walk", [act(4, "ready"), hold, dict(t0=6.5, t1=9, move_y=.6, crouch=True)],
        {"crouch-walk-1": 7.6, "crouch-walk-2": 7.85}, side)
lie = dict(t0=4.2, t1=12, prone=True)
prone = capture("prone", [act(4, "ready"), lie], {"prone-side": 6.5}, side)
assert prone["posture"] > 1.9
capture("prone-f", [act(4, "ready"), lie], {"prone-front": 6.5}, front)
capture("crawl", [act(4, "ready"), lie, dict(t0=6.5, t1=9.5, move_y=1.0, prone=True)],
        {"crawl-1": 8.0, "crawl-2": 8.25, "crawl-3": 8.5}, side)
print("PASS posture stills written")
