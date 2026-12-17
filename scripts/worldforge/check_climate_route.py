"""Two surveyed alpine elevations on the same clock and weather front."""
import contextlib,io,json,sys,tempfile
from pathlib import Path
import numpy as np
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="climb-") as tmp:
    world=Path(tmp)
    trial.inputs("alps",world)
    m=np.fromfile(world/"ground.i32",dtype="<i4").reshape(513,513)*.001
    z,x=np.mgrid[-256:257,-256:257]*8
    dry=np.fromfile(world/"nature"/"habitat.rgba",dtype="u1").reshape(1025,1025,4)[::2,::2,3]<10
    safe=dry & (np.hypot(x,z)<1560) & (np.hypot(*np.gradient(m,8))<.19)
    low=np.unravel_index(np.argmin(np.where(safe,m,np.inf)),m.shape)
    high=np.unravel_index(np.argmax(np.where(safe,m,-np.inf)),m.shape)
    def at(idx):
        return f"ground {x[idx]} {z[idx]-1.3}"
    cmds=[(3,"ready"),(3.4,at(low)),(8,"ready"),(8.5,at(high)),(13,"ready")]
    route=[dict(t0=t,t1=t+.09,action="camp "+cmd) for t,cmd in cmds]
    with contextlib.redirect_stdout(io.StringIO()):
        trial.play(world,out,"climb",route,14,True,12)
    states=[r["detail"] for r in json.loads((out/"climb.json").read_bytes())["script_results"]]
    a,b=states[2],states[4]
    for s,idx in ((a,low),(b,high)):
        print(s["builder_xz"],"survey",round(m[idx]),"climate",s["climate_height_m"],"temp",s["temperature"]/10)
        assert abs(s["climate_height_m"]-m[idx])<5
    ascent=b["climate_height_m"]-a["climate_height_m"]
    cooling=(a["temperature"]-b["temperature"])/10
    assert ascent>250 and abs(cooling-ascent*.0065)<1
    print("PASS elevation-dependent weather")

