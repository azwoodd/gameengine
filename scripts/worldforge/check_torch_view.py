"""Offline, under guard.py: a lit torch held in first and third person by day and at night near the Niagara landing,
pictured, to judge the flame and its glow against the view (spec P0-04: no screen-filling glow). A copy of the world
only; the owner's saves are compared before and after."""
from pathlib import Path
import sys
import tempfile

import check_niagara as niagara
trial = niagara.trial


def check(out):
    out.mkdir()
    trial.GAME = trial.GAME.with_name("FreeWorld.exe")
    before = niagara.digest()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="torchview-") as tmp:
        w = Path(tmp)
        niagara.copy_world(w, False)
        state = niagara.visit(w, out, "landing", [("ready", .4)])
        x, y, z = (v / 1000 for v in niagara.cabin(state)[2:5])
        for hour in (12, 22):
            for person in ("first", "third"):
                steps = [("admin refill", .35), ("slot torch", .45), ("light torch", .4),
                         (f"ground {x - 6} {z + 8 - 1.3}", 1.4)]
                if person == "first":
                    steps.append(("view", .45))
                steps += [(f"sight {x} {y + 1.4} {z}", 1.0), ("ready", .3)]
                seen = niagara.visit(w, out, f"torch-{person}-{hour}", steps, True, hour)
                print(person, hour, "lit", seen["torch_lit"], "first", seen["first_person"], flush=True)
                assert seen["torch_lit"], seen.get("message")
    assert before == niagara.digest()
    print("PASS torch view: lit torch pictured first and third person, day and night")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
