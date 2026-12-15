"""Capture a first-person root pickup in an isolated field."""
from pathlib import Path
import sys
import tempfile
import check_survival as trial

out = Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="gather-") as tmp:
    world = Path(tmp)
    trial.inputs("holme", world)
    route = [dict(t0=t, t1=t+.1, action="camp "+op) for t,op in
             [(3,"ready"),(3.3,"view"),(4,"seek 104"),(5.2,"key e"),(6.3,"ready")]]
    state = trial.play(world, out, "reach", route, 6.95, True, 12)
    assert state["first_person"] and state["job"]=="Pick up" and not state["pack"].get("Wild root")
