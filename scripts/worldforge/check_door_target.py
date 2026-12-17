"""Target selection at the starter cabin. Disposable copy only."""
import sys,tempfile
from pathlib import Path
import check_niagara as n
out=Path(sys.argv[1])
out.mkdir()
n.trial.GAME=n.trial.GAME.with_name("FreeWorld.exe")
before=n.digest()
with tempfile.TemporaryDirectory(dir=n.trial.TESTS,prefix="door-target-") as tmp:
    w=Path(tmp)
    n.copy_world(w,False)
    b=n.cabin(n.visit(w,out,"landing",[("ready",.4)]))
    x,y,z=[v/1000 for v in b[2:5]]
    stand=(f"ground {x+.86} {z+1.42}",1.5)
    wall=(f"sight {x+.98} {y+1.56} {z+1.5}",.85)
    door=(f"sight {x} {y+1.14} {z+1.65}",.85)
    s=n.visit(w,out,"beside",[("ready",.3),("admin refill",.5),("slot torch",.5),("light torch",.6),stand,("view",.5),wall,("ready",.3),("key f",1.2),("ready",.3)],True)
    print("WALL",b[8],n.cabin(s)[8],s["fixtures"],s["mount_aim"],s["camp_hint"],s["message"],flush=True)
    assert n.cabin(s)[8]==b[8] and any(f[1]==137 and f[4]==4 for f in s["fixtures"])
    t=n.visit(w,out,"click",[("slot 0",.45),stand,("view",.5),door,("hold",.16),("release",1.3),("ready",.4)],True)
    assert n.cabin(t)[8]!=b[8]
    u=n.visit(w,out,"return",[("ready",.3)])
    assert n.cabin(u)[8]==n.cabin(t)[8] and u["fixtures"]==s["fixtures"]
assert before==n.digest()
print("PASS F mounted beside door, empty hand click toggled door, both persisted")
