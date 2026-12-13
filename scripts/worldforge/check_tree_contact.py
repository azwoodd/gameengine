"""An offline Holme Wood contact, using only scratch saves and real trees."""
import argparse
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_survival as trial


def exercise(out):
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="contact-") as tmp:
        root = Path(tmp)
        trial.inputs("holme", root)
        steps = [(360,"ready"), (360.2,"kit"), (360.6,"slot 1"), (361,"line up trees"), (362,"hold"), (365.8,"release"),
                 (369,"gather"), (370,"ready"), (371,"line up holder"), (372,"hold"),
                 (375.8,"release"), (379,"check crossings")]
        route = [dict(t0=t,t1=t+.1,action="camp "+a) for t,a in steps]
        after = trial.play(root, out, "contact", route, 380)
        log = (out/"contact.log").read_text(encoding="utf8", errors="replace")
        events = re.findall(r"tree trajectory (\d+) deflections \d+ holder (\d+)", log)
        assert len(events)==2 and events[0][1]==events[1][0] and int(events[0][1]), events
        held = next(line for line in log.splitlines() if "camp line up holder PASS" in line)
        assert '"down":0' in held and '"falling":1' in held and '"stock_cm3":0' in held
        assert after["down"]==2 and not after["stock_cm3"] and not after["cleared"]
        back = trial.play(root, out, "contact-return", [dict(t0=1,t1=1.1,action="camp check crossings")], 2)
        assert back["tree_hash"]==after["tree_hash"]
        print("PASS lodged against an actual neighbour, no early stock, released after holder fell")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    exercise(p.parse_args().out)
