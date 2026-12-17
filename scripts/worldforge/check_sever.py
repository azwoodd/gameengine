"""Built timber cut with axe and saw: a notch that stays, an end that drops, a post cut from under its load. Disposable world, ordinary keys."""
from pathlib import Path
import json, math, sys, tempfile
import check_survival as trial

SEVER,HEW=82,83
out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="sever-") as tmp:
    world=Path(tmp)
    trial.inputs("holme",world)
    def visit(name,keys,end,render=False):
        long=end>60 and not render
        wait=360 if long else 0
        steps=[dict(t0=t+wait,t1=t+wait+.12,action="camp "+op) for t,op in keys]
        state=trial.play(world,out,name,steps,end+wait,render,12,virtual=None if long else 0)
        return state,[dict(s["detail"],check=s["check"]) for s in json.loads((out/(name+".json")).read_bytes())["script_results"]]
    actions=[(4,"ready"),(4.2,"key f"),(4.6,"slot 1"),(5,"approach"),(6,"hold"),(9.8,"release"),(13,"down")]
    clock=13.2
    def do(action,wait=.3):
        global clock
        actions.append((clock,action))
        clock=round(clock+wait,2)
    def cut(seconds):
        do("hold",seconds)
        do("release",1.)
    do("slot 1",.6); cut(4.2); do("ready"); do("view"); do("slot 2",.6); do("wood 12000 end",.8); do("cut 2000",.4); cut(7.)
    do("wood 2000",.8); do("key r"); do("ready"); cut(7.5); do("ready"); do("slot 0",.6)
    for x in (-1,.75):
        do("wood 2000",1.); do("key e",1.6); do(f"ground {x} 4",1.25); do("key b",.55); do("ready")
        do("hold",.3); do("release",5.); do("ready")
    stock,_=visit("stock",actions,clock+.5)
    members=lambda s:{p[0]:p for p in s["poses_mm"] if p[1]==-1}
    posts=sorted(members(stock).values(),key=lambda p:p[8])
    assert len(posts)==2
    right=posts[1]
    spot=lambda p,along,up=0,side=0:"{:.3f} {:.3f} {:.3f}".format(*[p[8+i]/1000+(p[11+i]-p[8+i])/1000*along/(math.dist(p[8:11],p[11:14])/1000)+(side,up,.011)[i] for i in range(3)])
    top=max(right[9],right[12])/1000
    face=f"{right[8]/1000:.3f} {top-.45:.3f} {right[10]/1000:.3f}"
    set_,_=visit("set",[(3,"ready"),(3.2,"slot 0"),(3.4,"view"),(3.6,"wood 2000"),(4.6,"key e"),(6.4,"ground -0.1 3.7"),(7.2,"key b"),(7.8,"key j"),
                        (8.1,"sight "+face),(8.6,"ready"),(8.9,"hold"),(9.1,"release"),(14.2,"ready")],15)
    assert set_["members"]==3,set_["placement"]
    board=next(p for k,p in members(set_).items() if k not in members(stock))
    size=math.dist(board[8:11],board[11:14])/1000
    near=size/2
    keys=[(3,"ready"),(3.2,"slot 3"),(3.4,"view"),(4,"ground 0.4 3.5")]
    t=5.2
    for up,side in ((.03,-.02),(-.03,.025)):
        keys+=[(t,"sight "+spot(board,near,up,side)),(t+.5,"hold"),(t+3.1,"release"),(t+3.4,"ready")]
        t+=3.8
    nailed,_=visit("nailed",keys,t+.6)
    assert len(nailed["spikes"])==2 and nailed["secured"]

    # One blow of the axe leaves a notch. It is there again next time.
    free=.35 if board[8]>board[11] else size-.35   # the end away from the left post
    ground=lambda p,along,back:"{:.3f} {:.3f}".format(p[8]/1000+(p[11]-p[8])/1000*along/size,p[10]/1000+back)
    stand=ground(board,free,1.)
    hewn,seen=visit("notch",[(3,"ready"),(3.2,"slot 1"),(3.4,"view"),(4,"ground "+stand),(5,"sight "+spot(board,free)),(5.5,"ready"),(5.7,"key r"),(6,"ready"),
                             (6.2,"hold"),(6.5,"release"),(8.4,"ready")],9,True)
    print("NOTCH",hewn["cuts"],seen[-2]["timber"],seen[-1]["timber"],flush=True)
    assert len(hewn["cuts"])==1 and hewn["cuts"][0][:2]==[board[0],HEW] and hewn["members"]==3
    # Sawn off further in: the end drops, the rest stays up.
    inner=.62 if board[8]>board[11] else size-.62
    sawn,seen=visit("sawn",[(3,"ready"),(3.2,"slot 2"),(3.4,"view"),(4,"ground "+ground(board,inner,.9)),(5,"sight "+spot(board,inner)),(5.6,"ready"),(6,"hold"),(12,"release"),(14,"ready")],14.6,True)
    print("SAWN",sawn["members"],sawn["cuts"],seen[2]["cuts"],flush=True)
    assert seen[0]["cuts"]==hewn["cuts"] and sawn["members"]==3 and sawn["pieces"]==nailed["pieces"]+1
    rest=next(p for k,p in members(sawn).items() if k not in members(stock))
    assert rest[0]!=board[0] and len(sawn["spikes"])==2
    # The post goes, and what it carried comes down.
    trunk=f"{right[8]/1000:.3f} {min(right[9],right[12])/1000+1.0:.3f} {right[10]/1000:.3f}"
    fell,seen=visit("felled",[(3,"ready"),(3.2,"slot 1"),(3.4,"view"),(4,f"ground {right[8]/1000+.1:.3f} {right[10]/1000+.95:.3f}"),(5,"sight "+trunk),(5.6,"ready"),(5.8,"key r"),(6.2,"ready"),
                               (6.4,"hold"),(13,"release"),(15,"ready")],15.6,True)
    print("FELLED",fell["members"],[s["timber"] for s in seen if s["check"].endswith("ready")],fell["message"],flush=True)
    assert fell["members"]==2 and rest[0] not in members(fell) and right[0] not in members(fell)
    stump=next(p for k,p in members(fell).items() if k!=posts[0][0])
    again,_=visit("again",[(3,"ready")],4)
    assert members(again)==members(fell) and again["restored"]
    print("PASS notch kept, end sawn off, post cut from under its board, stump",stump[8:])
