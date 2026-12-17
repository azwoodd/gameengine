"""Offline, under guard.py: pictures of Aaron's winch under the Niagara cabin's work deck, lowered, mid-wind and
wound up, from the ground behind the crank and from the side. A copy of the world only; the owner's saves are
compared before and after."""
from pathlib import Path
import json
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="winch-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        b = niagara.cabin(niagara.visit(w, out, "landing", [("ready", .4)]))
        x, y, z = (v / 1000 for v in b[2:5])
        drum = (x + .27, y + 1.83, z - 4.87)          # the axle, from the ladder foot the Niagara check uses
        crank = f"ground {x-.50} {z-5.39}"
        looks = {"behind": (x - 1.7, z - 6.6), "side": (x + 2.4, z - 5.6)}
        for name, (gx, gz) in looks.items():
            state = niagara.visit(w, out, f"winch-{name}", [(f"ground {gx} {gz}", 1.4), ("view", .45),
                                  (f"sight {drum[0]} {drum[1]} {drum[2]}", .65), ("ready", .25)], True)
            assert state["ladder"] == 0, state["ladder"]
        # Mid-wind: the crank turned, the picture taken about a second later, part of the ladder on the drum. The
        # ladder is saved with the world's places (16 December), so the next visit finds it wound right up; the crank
        # lets it down again, and that is kept too.
        gx, gz = looks["behind"]
        mid = niagara.visit(w, out, "winch-mid", [(crank, 1.4), ("key f", .15), (f"ground {gx} {gz}", .2),
                            ("view", .15), (f"sight {drum[0]} {drum[1]} {drum[2]}", .2)], True)
        assert 0 < mid["ladder"] < 1, mid["ladder"]
        up = niagara.visit(w, out, "winch-up", [(f"ground {gx} {gz}", 1.4),
                           ("view", .45), (f"sight {drum[0]} {drum[1]} {drum[2]}", .65), ("ready", .25)], True)
        assert up["ladder"] == 1, up["ladder"]
        down = niagara.visit(w, out, "winch-down", [(crank, 1.4), ("key f", 2.6), ("ready", .25)])
        assert down["ladder"] == 0, down["ladder"]
        kept = niagara.visit(w, out, "winch-down-kept", [("ready", .4)])
        assert kept["ladder"] == 0, kept["ladder"]
    assert before == niagara.digest()
    print("PASS winch: lowered, mid-wind, still wound up after a reload, let down and kept down; original saves unchanged")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
