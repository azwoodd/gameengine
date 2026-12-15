"""Inspect a non-baked stream in a fresh offline world under guard."""
from pathlib import Path
import sys
import tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="stream-") as tmp:
    world=Path(tmp)
    trial.inputs(sys.argv[2],world)
    for name,hour in (("noon",12),("evening",20.9),("banks",12)):
        route=[dict(t0=t,t1=t+.12,action=action) for t,action in
               [(3,"camp ready"),(3.2,"camp stream"),(4,"camp view"),(6,f"time {hour}"),(8,"camp ready")]]
        if name=="banks":
            # 'ready' requires grounded feet. Validate the airborne view through the report.
            route.pop()
            route.extend([dict(t0=4.3,t1=4.4,action="camp flight on"),dict(t0=4.6,t1=5.9,jump=True)])
            route.sort(key=lambda row:row["t0"])
        state=trial.play(world,out,name,route,9,True,hour)
        assert state["streams"]>0
        if name=="banks":
            assert state["noclip"] and state["first_person"]

