"""Boards laid on real faces, driven nails, one-nail hinges and braces. Disposable world, ordinary keys."""
from pathlib import Path
import json, math, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="joinery-") as tmp:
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
    print("POSTS",posts)
    def face(i,up):   # a point on the near side of a post, in metres
        p=posts[i]
        return f"{p[8]/1000:.3f} {max(p[9],p[12])/1000-up:.3f} {p[10]/1000:.3f}"
    lift=[(3,"ready"),(3.2,"slot 0"),(3.4,"view"),(3.6,"wood 2000"),(4.6,"key e"),(6.4,"ground -0.1 3.7"),(7.2,"key b"),(7.8,"key j")]
    guide,seen=visit("on-face",lift+[(8.1,"sight "+face(1,.5)),(8.6,"ready"),(8.9,"scroll 2"),(9.3,"ready")],10,True)
    print("FACE",seen[-1]["face"],seen[-1]["placement"],seen[-1]["timber"],seen[-1]["frame_mm"])
    assert guide["preview"] and guide["face"]["lay"] and guide["face"]["turn"]==30
    def carry(state):   # the piece stays on the shoulder between visits
        return [] if state["shoulder"] else [(3.6,"wood 2000"),(4.6,"key e")]
    def begin(state,at="-0.1 3.7"):
        return [(3,"ready"),(3.2,"slot 0"),(3.4,"view")]+carry(state)+[(6.4,"ground "+at),(7.2,"key b"),(7.8,"key j")]
    def point(p,along,up=0,right=0):
        """On the near side of a level or sloping piece, `along` metres from its butt."""
        a,b=p[8:11],p[11:14]
        size=math.dist(a,b)/1000
        q=[a[i]/1000+(b[i]-a[i])/1000*along/size for i in range(3)]
        return f"{q[0]+right:.3f} {q[1]+up:.3f} {q[2]+.011:.3f}"
    def hammer(t,spots):
        keys=[]
        for s in spots:
            keys+=[(t,"sight "+s),(t+.45,"ready"),(t+.5,"hold"),(t+3.1,"release"),(t+3.4,"ready")]
            t+=3.8
        return keys,t
    def piece(state,known):
        return next(p for k,p in members(state).items() if k not in known)

    # A level board on the right post, held by two nails apart from each other.
    known=set(members(guide))
    level,seen=visit("set",begin(guide)+[(8.1,"sight "+face(1,.45)),(8.6,"ready"),(8.9,"hold"),(9.1,"release"),(14.2,"ready")],15)
    assert level["members"]==3 and not level["shoulder"],level["placement"]
    board=piece(level,known)
    middle=math.dist(board[8:11],board[11:14])/2000
    print("BOARD",board)
    keys,t=hammer(5.2,[point(board,middle,.03,-.02),point(board,middle,-.03,.025)])
    nailed,seen=visit("nailed",[(3,"ready"),(3.2,"slot 3"),(3.4,"view"),(4,"ground 0.4 3.5")]+keys,t+.6,True)
    print("NAILS",nailed["spikes"],nailed["secured"],nailed["timber"],[ (s["check"],s["timber"],s["face"]["nail"]) for s in seen if s["check"].endswith("ready")])
    assert len(nailed["spikes"])==2 and all(n[5]==n[6]>=40 for n in nailed["spikes"])
    assert nailed["secured"] and nailed["pack"]["Iron nail"]==level["pack"]["Iron nail"]-2
    back,_=visit("back",[(3,"ready"),(3.4,"view"),(4,"ground 0.4 3.5"),(5,"sight "+point(board,middle)),(5.6,"ready")],6.4,True)
    assert back["restored"] and back["spikes"]==nailed["spikes"] and back["secured"]==nailed["secured"]
    assert members(back)==members(nailed)

    # Off its middle on the left post with one nail: it stays while braced, then hangs from the nail.
    known=set(members(back))
    slide=[(8.7+i*.12,"key pgup") for i in range(10)]
    off,seen=visit("off",begin(back,"-1.1 3.7")+[(8.1,"sight "+face(0,.5))]+slide+[(10.4,"ready"),(10.6,"hold"),(10.8,"release"),(16,"ready")],16.6)
    assert off["members"]==4,(off["placement"],off["timber"])
    arm=piece(off,known)
    at=abs(posts[0][8]-arm[8])/1000
    keys,t=hammer(5.2,[point(arm,at,0,0)])
    hung,seen=visit("one-nail",[(3,"ready"),(3.2,"slot 3"),(3.4,"view"),(4,"ground -0.9 3.5")]+keys,t+.6,True)
    assert len(hung["spikes"])==3 and not hung["swung"],hung["spikes"]
    down,_=visit("turned",[(3,"ready"),(70,"ready")],71)
    assert down["swung"]==1 and down["members"]==4
    print("TURNED",members(hung)[arm[0]][8:],members(down)[arm[0]][8:])
    back,_=visit("hanging",[(3,"ready"),(3.4,"view"),(4,"ground -0.4 4.6"),(5,"sight "+face(0,.7)),(5.6,"ready")],6.4,True)
    assert members(back)==members(down) and back["spikes"]==down["spikes"]

    # Through the boards already on the front it is refused. On the clear back of the posts it goes in.
    known=set(members(back))
    brace=begin(back,"0.1 4.4")+[(8.1,"sight "+face(0,1.05)),(8.6,"key j"),(9.2,"sight "+face(1,.2)),(9.8,"ready")]
    view,seen=visit("brace-view",brace,10.6,True)
    assert view["face"]["from"]==posts[0][0] and view["face"]["lay"] and view["timber"]=="It runs into another piece"
    behind=lambda i,down: f"{posts[i][11]/1000:.3f} {posts[i][12]/1000-down:.3f} {posts[i][13]/1000-.011:.3f}"
    brace=begin(view,"-0.1 0.9")+[(8.1,"sight "+behind(0,1.05)),(8.6,"key j"),(9.2,"sight "+behind(1,.2)),(9.8,"ready")]
    view,seen=visit("brace-behind",brace,10.6,True)
    print("BRACE",view["face"],view["timber"],view["frame_mm"])
    assert view["face"]["from"]==posts[0][0] and view["timber"].startswith("LMB")
    braced,seen=visit("brace",begin(view,"-0.1 0.9")+brace[-4:]+[(10,"hold"),(10.2,"release"),(15.4,"ready")],16)
    assert braced["members"]==5 and not braced["shoulder"],braced["timber"]
    strut=piece(braced,known)
    ends=[]
    for i in (0,1):   # where the strut crosses each post
        u=(posts[i][8]-strut[8])/(strut[11]-strut[8])
        ends.append(f"{posts[i][8]/1000:.3f} {(strut[9]+(strut[12]-strut[9])*u)/1000:.3f} {strut[10]/1000-.011:.3f}")
    keys,t=hammer(5.2,ends)
    done,seen=visit("braced",[(3,"ready"),(3.2,"slot 3"),(3.4,"view"),(4,"ground -0.1 1.1")]+keys,t+.6,True)
    print("STRUT",strut,done["spikes"],done["secured"])
    assert dict((k,sorted(v)) for k,v in done["secured"])[strut[0]]==sorted(p[0] for p in posts)
    after,_=visit("kept",[(3,"ready"),(70,"ready")],71)
    assert members(after)==members(done) and after["spikes"]==done["spikes"]   # two nails, two posts: nothing moves

    # Take it apart again: pull one nail, and every nail and board comes back.
    u=ends[1]
    loose,seen=visit("pulled",[(3,"ready"),(3.2,"slot 3"),(3.4,"view"),(4,"ground -0.1 1.1"),(5.2,"sight "+u),(5.7,"ready"),(5.9,"key c"),(8,"ready")],8.6,True)
    assert len(loose["spikes"])==len(done["spikes"])-1 and loose["pack"]["Iron nail"]==done["pack"]["Iron nail"]+1
    print("PASS boards on faces, driven nails, a hinge, a brace, a pulled nail and their return")
