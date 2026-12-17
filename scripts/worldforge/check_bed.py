"""Offline, under guard.py: the bedroll laid out in a pitched tent near the Niagara landing, pictured through its open
end; F inside lies the player down in it and sleeps through to the next day. Then the creative switch in the pause
menu: on, kept through a reload with every meter full, and off again. A copy of the world only; the owner's saves are
compared before and after."""
from pathlib import Path
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial

TENT = 1


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="bed-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = niagara.visit(w, out, "landing", [("ready", .4)])
        tents = [c for c in state["camps"] if c[1] == TENT and c[6] == 3 and c[5] == 0]
        assert tents, state["camps"]
        _, _, x, y, z = tents[0][:5]
        x, y, z = x / 1000, y / 1000, z / 1000
        print("TENT", x, y, z, flush=True)
        # Through the open +z end, from a step outside, looking down the bed to the pillow.
        seen = niagara.visit(w, out, "bedroll", [(f"ground {x + .15} {z + 3.4 - 1.3}", 1.4), ("view", .45),
                             (f"sight {x} {y + .05} {z - .2}", 1.2), ("ready", .3)], True)
        print("SEEN hint", seen.get("camp_hint"), flush=True)
        asleep = niagara.visit(w, out, "sleep", [(f"ground {x} {z - 1.3}", 1.4), ("ready", .4), ("key f", .5), ("ready", .3)])
        print("SLEEP job", asleep.get("job"), "posture", asleep.get("posture"), "day", asleep["day"], asleep.get("message"), flush=True)
        assert asleep.get("posture", 0) > 1.2 or asleep.get("job") == "Rest" or asleep["day"] > state["day"], asleep.get("camp_hint")
        woke = niagara.visit(w, out, "woke", [("ready", 4)])
        print("WOKE day", woke["day"], "clock", woke["clock_s"], woke.get("message"), flush=True)
        assert woke["day"] > state["day"], (state["day"], woke["day"])
        # The cot in the landing cabin (turn 0): pictured from the doorway, then F by it sleeps the night through.
        cx, cy, cz = (v / 1000 for v in niagara.cabin(state)[2:5])
        cot = (cx + .98, cz - .42)
        niagara.visit(w, out, "open-door", [(f"ground {cx} {cz + 1.4}", 1.5), ("key f", 1.2), ("ready", .4)])
        niagara.visit(w, out, "cot", [(f"ground {cx - .55} {cz + 1.1 - 1.3}", 1.4), ("view", .45),
                      (f"sight {cot[0]} {cy + .45} {cot[1]}", 1.2), ("ready", .3)], True)
        cabin_sleep = niagara.visit(w, out, "cot-sleep", [(f"ground {cot[0] - .75} {cot[1] - 1.3}", 1.4), ("ready", .4),
                                    ("key f", .5), ("ready", .3)])
        print("COT hint", cabin_sleep.get("camp_hint"), "job", cabin_sleep.get("job"), cabin_sleep.get("message"), flush=True)
        woke2 = niagara.visit(w, out, "cot-woke", [("ready", 4)])
        print("COT WOKE day", woke2["day"], woke2.get("message"), flush=True)
        assert woke2["day"] > woke["day"], (woke["day"], woke2["day"])
        on = niagara.visit(w, out, "creative-on", [("admin creative", .4), ("ready", .3)])
        assert on["creative"] and on["auto_refill"], (on.get("creative"), on.get("admin_message"))
        kept = niagara.visit(w, out, "creative-kept", [("ready", 2)], True)
        print("CREATIVE kept", kept["creative"], "health", kept["health"], "hunger", kept["hunger"], flush=True)
        assert kept["creative"] and kept["health"] >= 99900 and kept["hunger"] >= 99900, (kept["health"], kept["hunger"])
        off = niagara.visit(w, out, "creative-off", [("admin creative", .4), ("ready", .3)])
        assert not off["creative"] and not off["auto_refill"], off.get("admin_message")
    assert before == niagara.digest()
    print("PASS bed: bedroll pictured in a tent, F slept in it to the next day; the cabin cot pictured and slept in; creative on, kept, off")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
