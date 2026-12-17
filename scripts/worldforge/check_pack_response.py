"""Exercise visible predator and prey decisions at the Holme Wood test pin under guard."""
import sys,json,tempfile
from pathlib import Path
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix='pack-response-') as d:
    world=Path(d)
    trial.inputs('holme',world)
    route=[dict(t0=t,t1=t+.08,action='camp '+op) for t,op in [
        (2,'ready'),(3,'seek 4'),(3.7,'ready'),(4.3,'ready'),(6,'ground 58 52'),
        (6.45,'ready'),(6.9,'ready'),(7.4,'ready'),(8,'ready')]]
    trial.play(world,out,'encounter',route,8.3,True,12)
    history=json.loads((out/'encounter.json').read_bytes())['script_results']
    moods=set()
    for step in history:
        state=step['detail']
        if 'wildlife' not in state: continue
        active=[(a[1],a[5]) for a in state['wildlife'] if a[5] in ('flee','pursue','stalk')]
        moods.update(active)
        print(step.get('t'),state['builder_xz'],active,flush=True)
    assert (0,'flee') in moods and (2,'pursue') in moods,moods
