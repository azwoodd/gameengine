"""Offline, under guard.py. Copy only, never launch the owner's world."""
from pathlib import Path
import hashlib
import json
import shutil
import sys
import tempfile

import check_survival as trial

SOURCE = Path("D:/WorldForge/worlds/expedition-+43.0948230_-079.0369430")
CABIN = 0x8e414703


def digest():
    return {str(p.relative_to(SOURCE)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (SOURCE / "saves").rglob("*") if p.is_file()}


def copy_world(world, old):
    for name in ("world.json", "ground.i32"):
        shutil.copyfile(SOURCE/name, world/name)
    for name in ("terrain", "nature", "joinery", "config", "saves"):
        if name == "saves" and not old:
            continue
        if (SOURCE/name).is_dir():
            shutil.copytree(SOURCE/name, world/name)


def cabin(state):
    found = [c for c in state["camps"] if c[0] == CABIN]
    assert len(found) == 1, state["camps"]
    b = found[0]
    assert b[1] == 2 and b[6] == 3 and b[5] == 0, b
    return b


def visit(world, out, name, actions, render=False, hour=12):
    t = 8 if render else 360
    steps = []
    for action, delay in actions:
        steps.append(dict(t0=t, t1=t+.11, action="camp "+action))
        t += delay
    return trial.play(world, out, name, steps, t+1, render, hour, virtual=15)


def check(out, mode):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="niagara-") as tmp:
        w = Path(tmp)
        copy_world(w, mode == "old")
        state = visit(w, out, "landing", [("ready", .4)])
        b = cabin(state)
        x, y, z = (v / 1000 for v in b[2:5])
        print("CABIN", x, y, z, flush=True)
        if mode == "old":
            again = visit(w, out, "old-return", [("ready", .4)])
            assert cabin(again) == b and again["restored"]
        elif mode == "roof":
            # Rain seen from inside the open cabin and from under the porch: none falls under the roof.
            visit(w, out, "open", [(f"ground {x} {z+1.4}", 1.5), ("key f", 1.2), ("ready", .4)])
            for name, (fx, fz, lx, lz) in (("rain-inside", (0, -.9, 0, 6)), ("rain-porch", (.9, 2.3, -1, 8))):
                seen = visit(w, out, name, [("rain", .3), (f"ground {x+fx} {z+fz-1.3}", 1.4), ("view", .45),
                                            (f"sight {x+lx} {y+1.25} {z+lz}", 1.2)], True)
                print(name, "drops left out under cover:", seen["rain_under_cover"], flush=True)
                assert seen["rain_under_cover"] > 0, name
            # Up the ladder onto the work deck, then walk at the roof: its slope stops you at the eaves.
            t, steps = 360, []
            for action, delay in [("ground %g %g" % (x-.50, z-5.39), 1.4), ("key f", 2.4), ("ready", .3),
                                  ("key f", 2.4), ("ready", .3), ("ground %g %g" % (x+.375, z-5.39), 1.4),
                                  ("key f", 4.3), ("ready", .3)]:
                steps.append(dict(t0=t, t1=t+.11, action="camp "+action))
                t += delay
            steps.append(dict(t0=t, t1=t+4, target=[x+.9, z+.5]))
            steps.append(dict(t0=t+4.2, t1=t+4.31, action="camp ready"))
            top = trial.play(w, out, "roof-walk", steps, t+5, False, 12, virtual=15)
            report = json.loads((out/"roof-walk.json").read_bytes())
            samples = [s["detail"] for s in report["script_results"] if s["check"]=="camp ready"]
            deck = samples[2]
            print("ROOF deck", deck["feet_y"]-y, "end", top["feet_y"]-y, flush=True)
            assert abs(deck["feet_y"]-y-2.25) < .15, deck
            # Stopped by the shingles' rear edge, still standing on the deck rather than inside the roof.
            assert top["feet_y"]-y < 2.45, top
        elif mode == "torch":
            state = visit(w, out, "torch", [("ready", .3), ("admin refill", .35),
                ("make torch", 4.8), ("slot torch", .45), ("view", .4), ("light torch", 1.3)], True, 21)
            assert state["first_person"]
        else:
            assert not b[8]
            for side in (("porch", "rear") if mode == "fresh" else ()):
                dx, dz = (3.35, 6.8) if side == "porch" else (-4.3, -4.6)
                view = visit(w, out, side, [(f"ground {x+dx} {z+dz-1.3}", 1.4),
                              ("view", .45), (f"sight {x} {y+1.61} {z+.4}", .65), ("ready", .25)], True)
                assert cabin(view) == b
            # Wind up, deploy, climb, step onto the platform, then come down.
            # Position only on the ground. All vertical travel is a real F action.
            steps = [(f"ground {x-.50} {z-5.39}", 1.4), ("key f", 2.4), ("ready", .3),
                     ("key f", 2.4), ("ready", .3), (f"ground {x+.375} {z-5.39}", 1.4),
                     ("key f", 4.3), ("ready", .3), ("key f", 4.3), ("ready", .3)]
            end = visit(w, out, "ladder", steps)
            report = json.loads((out/"ladder.json").read_bytes())
            samples = [s["detail"] for s in report["script_results"] if s["check"]=="camp ready"]
            assert len(samples)==4 and samples[0]["ladder"]==1 and samples[1]["ladder"]==0
            assert abs(samples[2]["feet_y"]-y-2.25)<.15 and abs(end["feet_y"]-y)<.4
            if mode == "fresh":
                mid = visit(w, out, "climb", [(f"ground {x+.375} {z-5.39}", 1.4),
                    (f"sight {x+.375} {y+1.63} {z-3.1}", .5), ("key f", .89)], True)
                assert mid["climbing"]==1
            opened = visit(w, out, "open", [(f"ground {x} {z+1.4}", 1.5), ("key f", 1.2), ("ready", .4)])
            assert cabin(opened)[8], opened["camp_hint"]
            if mode == "fresh":
                room = visit(w, out, "inside", [(f"ground {x} {z-2.1}", 1.4),
                    ("view", .45), (f"sight {x+.5} {y+1.38} {z+1.7}", .5)], True)
                assert cabin(room)==cabin(opened)
            again = visit(w, out, "return", [("ready", .4)])
            assert cabin(again) == cabin(opened) and again["restored"]
            closed = visit(w, out, "close", [(f"ground {x} {z+1.4}", 1.5), ("key f", 1.2)])
            assert cabin(closed) == b
    assert before == digest()
    print("PASS", mode, "Niagara cabin, repeat visit, original saves unchanged")


if __name__ == "__main__":
    check(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "fresh")
