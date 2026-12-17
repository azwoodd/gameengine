"""Offline, under guard.py (aiming needs drawn frames, so the visits that aim are rendered): a pulley block and a lit torch fixed by hand to a tree near the Niagara landing with
F, the way a player does it. The torch burns on there, still fixed and alight after a reload, pictured at night;
then F takes it down again. A copy of the world only; the owner's saves are compared before and after."""
from pathlib import Path
import math
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial


def fixtures(state):
    return {f[0]: f for f in state.get("fixtures", [])}


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="fixtures-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = niagara.visit(w, out, "landing", [("ready", .4)])
        x, y, z = (v / 1000 for v in niagara.cabin(state)[2:5])
        trunks = [t for t in state["ropes"]["trunks"] if .1 < t[2] < .4 and math.hypot(t[0] - x, t[1] - z) > 7]
        assert trunks, state["ropes"]["trunks"]
        tx, tz, tr = trunks[0]
        print("TREE", tx, tz, tr, flush=True)
        stand = (tx + tr + 1.0, tz - 1.3)  # `ground` puts the feet 1.3 m on in z, as in check_niagara
        gy = niagara.visit(w, out, "stand", [(f"ground {stand[0]} {stand[1]}", 1.4), ("ready", .3)])["feet_y"]
        made = niagara.visit(w, out, "fix", [
            ("ready", .3), ("admin refill", .35), ("make torch", 4.8), ("make block", 7.6),
            (f"ground {stand[0]} {stand[1]}", 1.4), ("view", .45), ("slot block", .45), (f"sight {tx} {gy + 2.0} {tz}", .6), ("key f", .5),
            ("slot torch", .45), ("light torch", .6), (f"sight {tx} {gy + 1.25} {tz}", .6), ("key f", .5), ("ready", .3)], True)
        fixed = fixtures(made)
        kinds = sorted((f[1], f[2]) for f in fixed.values())
        assert kinds == [(137, True), (138, False)], made.get("fixtures")
        print("FIXED", made["fixtures"], flush=True)
        night = niagara.visit(w, out, "fixed-night", [(f"ground {tx + tr + 2.6} {tz - .1}", 1.4), ("view", .45),
                              (f"sight {tx} {gy + 1.6} {tz}", .65), ("ready", .25)], True, 22)
        assert fixtures(night) == fixed and night["restored"], night.get("fixtures")
        torch = [i for i, f in fixed.items() if f[2]]
        assert torch, fixed
        down = niagara.visit(w, out, "take-down", [(f"ground {stand[0]} {stand[1]}", 1.4), ("view", .45),
                             (f"sight {tx + tr + .17} {gy + 1.6} {tz}", .6), ("key f", .5), ("ready", .3)], True)
        assert torch[0] not in fixtures(down), down.get("fixtures")
    assert before == niagara.digest()
    print("PASS fixtures: block and lit torch fixed to a tree with F, kept through a reload, torch taken down")


def wall(out):
    """Aaron, 16 December: a lit torch fixed to the starter cabin's wall with F, outside and then inside, both
    still alight after a reload and pictured at night."""
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="fixtures-wall-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = niagara.visit(w, out, "landing", [("ready", .4)])
        x, y, z = (v / 1000 for v in niagara.cabin(state)[2:5])
        made = niagara.visit(w, out, "wall-outside", [
            ("ready", .3), ("admin refill", .35), ("slot torch", .45), ("light torch", .6),
            (f"ground {x + 2.5} {z - .4 - 1.3}", 1.4), ("view", .45)] +
            # The east wall has a window at about z-0.4: aim at solid logs beside it, then under it.
            [a for dz, dy in ((-1.25, 1.6), (.5, 1.6), (-.4, 1.05)) for a in
             (("light torch", .5), (f"sight {x + 1.4} {y + dy} {z + dz}", .7), ("ready", .25), ("key f", .5), ("ready", .3))], True)
        print("OUTSIDE hint", made.get("hint"), "fixtures", made.get("fixtures"), "aim", made.get("mount_aim"), flush=True)
        walls = [f for f in made["fixtures"] if f[1] == 137 and f[4] == 4]
        assert walls and all(f[2] for f in walls), made.get("fixtures")
        outside = len(walls)
        inside = niagara.visit(w, out, "wall-inside", [
            (f"ground {x} {z + 1.4}", 1.5), ("key f", 1.2), ("slot torch", .45), ("light torch", .6),
            (f"ground {x + .25} {z - .8 - 1.3}", 1.4), ("view", .45)] +
            [a for dz in (-1.25, .5) for a in
             (("light torch", .5), (f"sight {x + 1.6} {y + 1.6} {z + dz}", .7), ("ready", .25), ("key f", .5), ("ready", .3))], True)
        print("INSIDE hint", inside.get("hint"), "fixtures", inside.get("fixtures"), flush=True)
        assert fixtures(made).items() <= fixtures(inside).items(), "Indoor F changed an exterior fixture"
        walls = [f for f in inside["fixtures"] if f[1] == 137 and f[4] == 4]
        assert len(walls) > outside and all(f[2] for f in walls), inside.get("fixtures")
        night = niagara.visit(w, out, "wall-night", [(f"ground {x + 4.2} {z + .6 - 1.3}", 1.4), ("view", .45),
                              (f"sight {x + 1.5} {y + 1.4} {z - .4}", .65), ("ready", .25)], True, 22)
        assert fixtures(night) == fixtures(inside) and night["restored"], night.get("fixtures")
        room = niagara.visit(w, out, "wall-night-inside", [(f"ground {x - .6} {z - .2 - 1.3}", 1.4), ("view", .45),
                             (f"sight {x + 1.5} {y + 1.4} {z - .8}", .65), ("ready", .25)], True, 22)
        assert fixtures(room) == fixtures(inside), room.get("fixtures")
    assert before == niagara.digest()
    print("PASS fixtures wall: lit torches fixed to the cabin wall outside and in with F, kept through reloads")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] == "wall":
        wall(Path(sys.argv[1]))
    else:
        check(Path(sys.argv[1]))
