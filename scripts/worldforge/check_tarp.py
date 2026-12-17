"""Offline, under guard.py: cloth dyed red in a vessel from a stocked pack, held, and pitched as a tarp near the
Niagara landing with K, R to the fifth plan and LMB, the way a player does. Pictured from the front and the side, rain
is seen not to fall under it, and it is still there, still red, after a reload. A copy of the world only; the owner's
saves are compared before and after."""
from pathlib import Path
import math
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial

TARP, RED = 5, 152


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="tarp-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = niagara.visit(w, out, "landing", [("ready", .4)])
        x, y, z = (v / 1000 for v in niagara.cabin(state)[2:5])
        trunks = state["ropes"]["trunks"]
        clear = lambda px, pz, r: all(math.hypot(px - t[0], pz - t[1]) > r for t in trunks) and math.hypot(px - x, pz - z) > 7
        # Stand at a clear spot and face along `a`: the site is marked 2.65 m ahead, 3 m across, so keep 4.5 m clear.
        spots = [((sx, sz), (sx + 2.65 * math.cos(a), sz + 2.65 * math.sin(a)))
                 for r in (5, 6, 7, 8, 9, 10, 12, 14) for k in range(16) for a in [k * math.pi / 8]
                 for sx, sz in [(r * math.cos(a), r * math.sin(a))]
                 if clear(sx, sz, 2.5) and clear(sx + 2.65 * math.cos(a), sz + 2.65 * math.sin(a), 4.5)]
        made = niagara.visit(w, out, "dye", [("ready", .3), ("admin refill", .35), ("craft 24", 11.5), ("ready", .3)])
        # The refill now brings ten of each dyed cloth (16 December catalogue); the vessel bath makes the eleventh.
        assert made["pack"].get("Berry-red cloth") == 11, (made.get("message"), made["pack"].get("Berry-red cloth"))
        # Boulders are not in the report: try clear spots until one is accepted, as a player would move along.
        for n, (stand, site) in enumerate(spots[:8]):
            pitched = niagara.visit(w, out, f"pitch{n}", [
                (f"ground {stand[0]} {stand[1] - 1.3}", 1.4), (f"sight {site[0]} {y + .5} {site[1]}", .6), ("slot item 152", .45),
                ("key k", .4), ("key r", .3), ("key r", .3), ("key r", .3), ("key r", .3), ("ready", .3), ("hold", .12),
                ("release", 3.5), ("ready", .3)])
            tarps = [c for c in pitched["camps"] if c[1] == TARP]
            print("STAND", stand, "SITE", site, "->", pitched.get("camp_block") or "pitched", flush=True)
            if tarps:
                break
            niagara.visit(w, out, f"leave{n}", [("key k", .4), ("ready", .3)])
        print("TARPS", tarps, pitched.get("message"), pitched.get("camp_hint"), flush=True)
        assert len(tarps) == 1 and tarps[0][10] == RED and tarps[0][6] == 1, (pitched.get("camp_block"), pitched.get("message"))
        tx, ty, tz, turn = tarps[0][2] / 1000, tarps[0][3] / 1000, tarps[0][4] / 1000, tarps[0][5] * math.pi / 12
        # The open front faces the tarp's -Z, turned by `turn` about the vertical.
        for name, (vx, vz) in (("front", (tx + 4.2 * math.sin(-turn) * -1, tz - 4.2 * math.cos(turn))),
                               ("side", (tx + 4.6 * math.cos(turn), tz - 4.6 * math.sin(turn)))):
            niagara.visit(w, out, name, [(f"ground {vx} {vz - 1.3}", 1.4), ("view", .45), (f"sight {tx} {ty + .9} {tz}", 1.2)], True)
        wet = niagara.visit(w, out, "rain-under", [("rain", .3), (f"ground {tx} {tz + .2 - 1.3}", 1.4), ("view", .45),
                            (f"sight {tx} {ty + 1} {tz - 6}", 1.2)], True)
        print("RAIN under cover", wet["rain_under_cover"], flush=True)
        assert wet["rain_under_cover"] > 0
        again = niagara.visit(w, out, "reload", [("ready", .5)])
        kept = [c for c in again["camps"] if c[1] == TARP]
        assert len(kept) == 1 and kept[0][10] == RED and again["restored"], kept
    assert before == niagara.digest()
    print("PASS tarp: red cloth dyed, pitched with K, R and LMB, pictured, dry under it in rain, kept through a reload")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
