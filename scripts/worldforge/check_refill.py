"""Exercise the launcher binary with real menu keys, jobs and a disposable camp journal."""
import json
import os
from pathlib import Path
import sys
import tempfile

import check_survival as trial
from expedition import GAME


def check(out, previous=None):
    out.mkdir()
    trial.GAME = GAME
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="refill-") as tmp:
        world = Path(tmp)
        trial.inputs("holme", world)

        def visit(name, actions, start=360.):
            steps = []
            t = start
            for action, delay in actions:
                steps.append(dict(t0=t, t1=t+.11, action="camp "+action))
                t = round(t+delay, 2)
            result = trial.play(world, out, name, steps, t+1, False, 12)
            records = json.loads((out/(name+".json")).read_bytes())["script_results"]
            return result, [r["detail"] for r in records]

        # A normal visit with no grants must still load into the new session.
        if previous:
            trial.GAME = previous
        normal, _ = visit("normal", [("ready", .5)], 363.)
        trial.GAME = GAME
        assert not normal.get("auto_refill", False) and not normal["pack"]
        cord = [("key q", .32), ("ingredient 102", .32), ("ingredient 102", .32),
                ("key enter", 4.8), ("ready", .4)]
        tent = [("slot 0", .5), ("ground -2 4", 1.25), ("key k", .32),
                ("scroll 1", .32), ("key right", .32), ("hold", .23),
                ("release", 2.), ("key f", 2.), ("ready", .4)]
        first, states = visit("stock", [
            ("ready", .3), ("admin refill", .4), ("admin refill", .4)
        ] + cord + [("admin refill", .4), ("admin auto", .4)] + cord +
            [("admin auto", .4)] + tent, 360.)
        assert states[0]["restored"] and not states[0]["pack"]
        full = states[1]["pack"]
        # 45 from the frozen tag 87 preset, 8 from the 16 December catalogue (torch, block, fertiliser, five dyed cloths)
        assert len(full) == 54 and full == states[2]["pack"], len(full)
        assert full["Iron nail"] == 1000 and full["Rope"] == 40 and full["Tent peg"] == 200
        assert full["Wood axe"] == full["Hammer"] == full["Hand saw"] == 1
        assert full["Clean water"] == 32 and full["Bark vessel"] >= 12
        assert states[7]["pack"] == dict(full, **{"Plant fibre": 298, "Cord": 504})
        assert states[8]["pack"] == dict(full, Cord=504)
        assert states[14]["auto_refill"] and states[14]["pack"] == dict(full, Cord=508)
        assert not first["auto_refill"] and first["camps"][0][5:7] == [1, 2]
        assert first["pack"] != states[14]["pack"]
        second, back = visit("finish", [
            ("ready", .35), ("admin auto", .4), ("ground -2 4", 1.3),
            ("key f", 2.4), ("ready", .4), ("ground 4 -3", 1.5), ("admin timber", .5)
        ], 360.)
        assert back[0]["restored"] and back[0]["pack"] == first["pack"]
        assert back[0]["camps"] == first["camps"] and second["camps"][0][6] == 3
        # Surplus crafted cord still pays for the last stage above the 500-unit floor.
        assert second["pack"] == dict(full, Cord=502) and second["auto_refill"]
        assert second["pieces"] == 20 and {row[2] for row in second["wood"]} == {1200, 2400, 3000}
        reopened, _ = visit("reopen", [("ready", .4)])
        assert reopened["restored"] and not reopened["auto_refill"]
        for key in ("pack", "wood", "poses_mm", "camps"):
            assert reopened[key] == second[key], key
        print("PASS repeated refill, normal and automatic costs, tent, sawn stock and restart")


if __name__ == "__main__":
    check(Path(sys.argv[1]), os.environ.get("FREE_WORLD_PREVIOUS_EXE"))
