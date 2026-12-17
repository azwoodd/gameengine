"""Guarded Holme Wood work positioning and release checks with disposable saves."""
from pathlib import Path
import math
import json
import tempfile
import sys
import check_survival as trial

def exercise(out,render):
    out.mkdir()
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix='workstep-') as tmp:
        world=Path(tmp)
        trial.inputs('holme',world)
        def visit(name,keys,duration,screen=False):
            delay=0 if screen else 360
            route=[dict(t0=t+delay,t1=t+delay+.09,action='camp '+op) for t,op in keys]
            result=trial.play(world,out,name,route,duration+delay,screen,12)
            report=json.loads((out/(name+'.json')).read_bytes())
            states=[s['detail'] for s in report['script_results']]
            for step,state in zip(keys,states):
                print(name,step,state['builder_xz'],state['stepping'],state['job'],state['marks'],state['swings'],flush=True)
            return result,states
        # Deliberately start at .87 m from the bark instead of the usual .55 m.
        axe,steps=visit('approach',[(3,'ready'),(3.2,'key f'),(3.5,'slot 1'),(4,'approach far'),
            (5,'hold'),(5.09,'ready'),(5.43,'release'),(6,'ready')],6.4,render)
        travel=math.dist(steps[4]['builder_xz'],axe['builder_xz'])
        assert .11<travel<.4 and axe['swings']==1 and not axe['stepping'],(travel,axe['swings'])
        stock,_=visit('stock',[(3,'ready'),(3.2,'slot 1'),(4,'approach'),(5,'hold'),(8.8,'release'),
            (12,'down'),(13,'hold'),(17.3,'release'),(18,'ready')],19)
        assert stock['down']==1
        saw=[(3,'ready'),(3.2,'view'),(3.5,'slot 2'),(4,'wood 12000'),(5,'cut 7600'),(5.4,'hold')]
        cancel,steps=visit('cancel',saw+[(5.68,'release'),(6.7,'ready')],7)
        assert steps[6]['stepping'] and not cancel['stepping'] and not cancel['marks']
        assert math.dist(steps[5]['builder_xz'],cancel['builder_xz'])<.8
        cut,steps=visit('offset',saw+[(5.75,'ready'),(6.22,'ready'),(6.9,'ready'),(7.75,'release')],8,render)
        assert steps[6]['stepping'] and not cut['stepping']
        assert 1.25<math.dist(steps[5]['builder_xz'],cut['builder_xz'])<1.95
        assert cut['marks']==1
        back,_=visit('resume',[(3,'ready')],4)
        assert back['restored'] and back['marks']==1
        print('PASS approach, release, offset crosscut and persistent mark')

if __name__=='__main__':
    exercise(Path(sys.argv[1]),'--render' in sys.argv)
