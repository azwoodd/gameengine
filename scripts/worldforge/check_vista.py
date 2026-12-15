"""The land beyond the loaded ground, by day, at night and from the side. The survey worker fills it while a first
visit waits. usage: check_vista.py OUT PIN [name ...]"""
from pathlib import Path
import json, sys, tempfile, time
import check_survival as trial
import survey_stream

out=Path(sys.argv[1])
out.mkdir()
pin=sys.argv[2]
only=sys.argv[3:]
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="vista-") as tmp:
    world=Path(tmp)
    trial.inputs(pin,world)
    (world/"cache"/"survey-v1").mkdir(parents=True,exist_ok=True)
    stop,worker=survey_stream.start(world,False)
    try:
        began=time.monotonic()
        state=trial.play(world,out,"first",[dict(t0=2,t1=2.1,action="camp ready")],45,True,12,virtual=0)
        pages=sorted(p.name for p in (world/"terrain"/"vista-v1").glob("*.bin"))
        log=world/"cache"/"survey-v1"/"survey.log"
        print("PAGES",len(pages),"in",round(time.monotonic()-began),"s",log.read_text()[-600:] if log.exists() else "")
        assert len(pages)>=8,pages
        for name,hour,degrees in (("noon",12,0),("east",12,90),("south",15,180),("west",17,270),("night",23,0),("night-east",23.5,90),("dusk",20,270)):
            if only and name not in only: continue
            # Up above the trees, then along the horizon.
            steps=[dict(t0=3,t1=3.1,action="camp ready"),dict(t0=3.3,t1=3.4,action="camp look 0"),
                   dict(t0=3.6,t1=3.7,action=f"yaw {degrees}"),dict(t0=3.8,t1=3.9,action="camp view"),
                   dict(t0=4.2,t1=4.3,action="camp flight on"),dict(t0=4.5,t1=10.5,jump=True)]
            state=trial.play(world,out,name,steps,12,True,hour,virtual=0)
            assert state["noclip"],"it never took off"
            rows=(out/(name+".csv")).read_text().splitlines()
            head=rows[0].split(",")
            last=[dict(zip(head,r.split(","))) for r in rows[-120:]]
            mid=lambda k: sorted(float(r[k]) for r in last)[len(last)//2]
            print("VIEW",name,"gpu",mid("gpu_ms"),"cpu",mid("cpu_ms"),"interval",mid("interval_ms"),"triangles",mid("triangles"),"draws",mid("draws"),"private MiB",round(mid("private")/2**20))
    finally:
        stop.set(); worker.join(20)
print("PASS")
