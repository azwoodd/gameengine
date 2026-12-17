"""Offline, under guard.py (aiming needs drawn frames, so the visits that aim are rendered): a torch made and lit
the way a player does it, held to a tree near the Niagara landing, and LMB sets the tree alight. Pictured burning
from a few metres off after a reload, then left until it has burned out and stands charred. Then the ground is set
alight. A copy of the world only; the owner's saves are compared before and after."""
from pathlib import Path
import math
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial

TREE, GROUND = 1, 0


def visit(world, out, name, actions, render=False, hour=12):
    # As check_niagara's, but the sky is set clear before anything else: each visit moves the clock on to the hour
    # asked for, and rain in that moment would put the fire out before the first step (as it should).
    t = 8 if render else 360
    steps = [dict(t0=.5, t1=.61, action="camp sunny")]
    for action, delay in actions:
        steps.append(dict(t0=t, t1=t+.11, action="camp "+action))
        t += delay
    return trial.play(world, out, name, steps, t+1, render, hour, virtual=15)


def blazes(state, on=None):
    return [b for b in state.get("blazes", []) if on is None or b[1] == on]


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="fire-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = visit(w, out, "landing", [("ready", .4)])
        x, y, z = (v / 1000 for v in niagara.cabin(state)[2:5])
        trunks = [t for t in state["ropes"]["trunks"] if .1 < t[2] < .4 and math.hypot(t[0] - x, t[1] - z) > 9]
        assert trunks, state["ropes"]["trunks"]
        tx, tz, tr = trunks[0]
        print("TREE", tx, tz, tr, flush=True)
        stand = (tx + tr + 1.0, tz - 1.3)  # `ground` puts the feet 1.3 m on in z, as in check_niagara
        gy = visit(w, out, "stand", [(f"ground {stand[0]} {stand[1]}", 1.4), ("ready", .3)])["feet_y"]
        lit = visit(w, out, "light", [
            ("ready", .3), ("sunny", .3), ("admin refill", .35), ("make torch", 4.8),
            (f"ground {stand[0]} {stand[1]}", 1.4), ("view", .45), ("slot torch", .45), ("light torch", .6),
            (f"sight {tx} {gy + 1.25} {tz}", .7), ("hold", .12), ("release", 2.5), ("ready", .3)], True)
        trees = blazes(lit, TREE)
        assert lit["torch_lit"] and trees, (lit.get("torch_lit"), lit.get("blazes"), lit.get("hint"))
        print("CAUGHT", trees, flush=True)
        seen = visit(w, out, "tree-burning", [("sunny", .3), (f"ground {tx + tr + 6.5} {tz - 2.2}", 1.4), ("view", .45),
                             (f"sight {tx} {gy + 3.5} {tz}", 22), ("ready", .3)], True)
        assert seen["restored"] and blazes(seen, TREE), seen.get("blazes")
        hottest = max(b[3] for b in blazes(seen, TREE))
        print("BURNING", len(blazes(seen)), "fires, hottest tree", hottest, flush=True)
        assert hottest > .8, blazes(seen, TREE)
        later = visit(w, out, "burn-out", [("sunny", .3), ("ready", 260)])
        print("AFTER", len(blazes(later)), "fires,", len(later["charred"]), "charred", flush=True)
        assert later["charred"], later.get("blazes")
        black = visit(w, out, "charred", [("sunny", .3), (f"ground {tx + tr + 4.5} {tz - 2.2}", 1.4), ("view", .45),
                              (f"sight {tx} {gy + 3} {tz}", .9), ("ready", .3)], True)
        assert set(black["charred"]) >= set(later["charred"])
        fx, fz, fy = tx + tr + 4.5, tz - .9, black["feet_y"]  # where the charred still was taken from
        ground = visit(w, out, "ground", [
            ("sunny", .3), (f"ground {fx} {tz - 2.2}", 1.4), ("view", .45), ("slot torch", .45), ("light torch", .6),
            (f"sight {fx} {fy} {fz - 2.0}", .7), ("hold", .12), ("release", 6), ("ready", .3)], True)
        print("GROUND", blazes(ground, GROUND)[:3], flush=True)
        assert blazes(ground, GROUND), ground.get("blazes")
    assert before == niagara.digest()
    print("PASS fire: a lit torch set a tree burning; it burned on through a reload and stood charred; the ground caught")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
