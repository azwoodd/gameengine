"""Build in a disposable Holme Wood camp using normal input, then visit again."""
from pathlib import Path
import sys
import tempfile

import check_survival as trial


def check(out, render):
    out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="ridge-") as tmp:
        world=Path(tmp)
        trial.inputs("holme",world)
        route=[]
        t=360.
        def do(key, wait=.32):
            nonlocal t
            route.append(dict(t0=t,t1=t+.11,action="camp "+key))
            t=round(t+wait,2)
        def gather(item,n,wait):
            for _ in range(n):
                do("seek "+str(item),1.3)
                do("key e",wait)
        def make(items,seconds):
            do("key q")
            for item in items:
                do("ingredient "+str(item))
            do("key enter",seconds)
        def view(name,actions):
            route=[dict(t0=t,t1=t+.12,action="camp "+key) for t,key in actions]
            return trial.play(world,out,name,route,actions[-1][0]+1.65,render,12)
        do("ready")
        do("key f",.7)
        do("slot 0")
        gather(101,4,3.)
        gather(102,3,5.)
        make([102]*6+[111]*2,6.5)
        make([101]*2,3.)
        do("ground -2 4",1.25)
        do("key k")
        do("scroll 1")
        do("key right")
        do("hold",.23)
        do("release",2.)
        do("key f",2)
        do("ready")
        first=trial.play(world,out,"drape",route,t+.2)
        assert first["camps"][0][5:7]==[1,2]
        second=view("tent",[(3,"ready"),(3.2,"ground -2 4"),(4.4,"key f"),(6.6,"ready")])
        assert second["camps"][0][6]==3
        assert second["camps"][0][:6]==first["camps"][0][:6]
        again=view("return",[(3,"ready"),(3.2,"ground -2 4"),(4.3,"ready")])
        assert again["camps"]==second["camps"] and again["pack"]==second["pack"]


if __name__=="__main__":
    check(Path(sys.argv[1]),"--render" in sys.argv)
