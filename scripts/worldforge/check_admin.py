"""Drive the pause menu's key handlers on a disposable expedition."""
import json, tempfile, sys
from pathlib import Path
import check_survival as trial
out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="admin-") as tmp:
    world=Path(tmp)
    trial.inputs('holme',world)
    route=[dict(t0=t+360,t1=t+360.08,action='camp '+op) for t,op in
           [(3,'ready'),(4,'flight on'),(6,'flight off'),(7,'ready'),(7.4,'admin heal')]]
    route.append(dict(t0=364.3,t1=365.6,move_y=1,jump=True))
    result=trial.play(world,out,"admin",route,368.5,False,12)
    states=[r["detail"] for r in json.loads((out/'admin.json').read_bytes())['script_results']]
    assert states[2]['feet_m']>states[0]['feet_m']+5
    assert result['builder_xz'][1]<-4 and not result['noclip']
    assert result['health']==100000
    print('PASS admin fly, land and heal')
