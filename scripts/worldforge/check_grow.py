"""Offline, under guard.py: ash fertiliser made from a stocked pack the way a player makes it, a birch cutting planted
with the hoe near the Niagara landing, then fed with LMB: it grows on three of its ten days, and that holds through a
reload. A copy of the world only; the owner's saves are compared before and after."""
from pathlib import Path
import math
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="grow-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = niagara.visit(w, out, "landing", [("ready", .4)])
        x, y, z = (v / 1000 for v in niagara.cabin(state)[2:5])
        trunks = state["ropes"]["trunks"]
        # Open ground near the landing: 5 m from every tree in view and from the cabin, off the landing itself.
        spots = [(r * math.cos(a * math.pi / 8), r * math.sin(a * math.pi / 8)) for r in (4, 5, 6, 7) for a in range(16)]
        px, pz = next((sx, sz) for sx, sz in spots if all(math.hypot(sx - t[0], sz - t[1]) > 5 for t in trunks)
                      and math.hypot(sx - x, sz - z) > 5)
        print("SPOT", px, pz, flush=True)
        # The refill brings 40 handfuls (16 December catalogue); the recipe makes four more.
        sown = niagara.visit(w, out, "plant", [("ready", .3), ("admin refill", .35), ("make fertiliser", 5.5),
                             (f"ground {px} {pz - 1.3}", 1.4), ("slot hoe", .45), ("plant", 3.5), ("ready", .3)])
        print("PLANTED", sown["saplings"], "fertiliser", sown["pack"].get("Ash fertiliser"), sown.get("message"), flush=True)
        assert sown["saplings"] and sown["pack"].get("Ash fertiliser") == 44, (sown.get("saplings"), sown.get("message"))
        fed = niagara.visit(w, out, "feed", [(f"ground {px} {pz - 1.3}", 1.4), ("slot fertiliser", .45), ("hold", .12),
                            ("release", 2.5), ("ready", .3)], True)
        print("FED", fed["saplings"], "fertiliser", fed["pack"].get("Ash fertiliser"), fed.get("message"), flush=True)
        assert fed["saplings"][-1] - sown["saplings"][-1] > .28 and fed["pack"].get("Ash fertiliser") == 43, fed.get("message")
        again = niagara.visit(w, out, "reload", [("ready", .5)])
        assert again["saplings"][-1] >= fed["saplings"][-1] and again["restored"]
    assert before == niagara.digest()
    print("PASS grow: fertiliser made, a cutting planted and fed, three days on, kept through a reload")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
