"""Round-trip physical buckets through normal player actions and the save journal."""
from check_homestead import visit, trial, tempfile, Path, sys

out=Path(sys.argv[1])
out.mkdir()
trial.GAME=trial.GAME.with_name("FreeWorld.exe")
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="pail-") as tmp:
    w=Path(tmp)
    trial.inputs("holme",w)
    base=["ready","admin refill","slot 0",("ground -2 4",1.2)]
    made=visit(w,out,"made",base+[("make bucket",9.),("make large bucket",11.),"ready"])
    print("MADE",made["buckets"],made["message"],flush=True)
    assert len(made["buckets"])==2 and sorted(q[6] for q in made["buckets"])==[0,1]
    scoop=visit(w,out,"scoop",["ready","slot 0",("ground -2 4",1.2),("key e",.65),"ready",
                      ("seek 120",2.),"ready",("hold",.55)],True)
    assert any(q[2] and q[1]>0 for q in scoop["buckets"])
    filled=visit(w,out,"filled",["ready","slot 0",
                      ("seek 120",2.),"ready",("hold",12.),"release","ready"])
    print("FILLED",filled["buckets"],filled["message"],flush=True)
    full,=[q for q in filled["buckets"] if q[2]]
    cap=80 if full[6] else 48
    assert full[1]==cap, (full, cap)
    assert filled["source_draw_ml"]==cap*250
    dest=next(q for q in filled["buckets"] if q[0]!=full[0])
    transfer=visit(w,out,"decant",["ready","slot 0",
                   (f"ground {dest[3]/1000} {dest[5]/1000-.45}",1.2),("ease",.6),"ease off","ready"])
    received=next(q for q in transfer["buckets"] if q[0]==dest[0])[1]
    assert 0<received<cap and sum(q[1] for q in transfer["buckets"])==cap
    assert transfer["surface_ml"]==0
    print("TRANSFER",received*250,"ml",flush=True)
    left=visit(w,out,"pour",["ready","slot 0",("ground -4 4",1.),("ease",.5)],True)
    a=next(q for q in left["buckets"] if q[0]==full[0])
    assert 0<a[1]<cap and a[2]
    assert left["surface_ml"]+left["absorbed_ml"]==(cap-received-a[1])*250
    print("WATER",left["surface_ml"],left["wet_cells"],flush=True)
    assert left["wet_cells"]>1
    # Scoop on reopening, before runoff carries the water beyond the dip point.
    # Keep the normal 360 s soak in "down".
    back=visit(w,out,"recover",[("slot 0",.2),("ground -4 4",.4),
                               ("hold",.3),"release","ready"],True,start=.65)
    assert abs(back["builder_xz"][0]+4)<.1,back["builder_xz"]
    regained=next(q for q in back["buckets"] if q[0]==a[0])
    assert regained[1]>a[1],back["message"]
    assert back["surface_ml"]+back["absorbed_ml"]==(cap-received-regained[1])*250
    a=regained
    print("RECOVER",a[1],back["surface_ml"],back["absorbed_ml"],flush=True)
    put=visit(w,out,"down",["ready","slot 0",("ground -4 4",1.),("key e",.8),"ready"])
    q=next(q for q in put["buckets"] if q[0]==a[0])
    assert q[1]==a[1] and not q[2] and q[3:]!=a[3:]
    seen=visit(w,out,"look",["ready",("ground -4 4",1.),"view",("sight -4 "+str(q[4]/1000+.13)+" 4.45",.7),"ready"],True)
    assert seen["buckets"]==put["buckets"]
    for state in (put,seen):
        assert state["surface_ml"]+state["absorbed_ml"]==(cap-received-a[1])*250
        assert state["absorbed_ml"]>back["absorbed_ml"]
    print("SOAK",seen["surface_ml"],seen["absorbed_ml"],flush=True)
    # Aaron, 16 December: a rope tied to the handle drags it along. Slot 9 holds the rope.
    towed=visit(w,out,"tow",["ready","slot 9",("ground -4 4",1.),("key e",.6),("ground -6.6 4.2",.9),("ready",.4),
                              ("key e",.6),"ready"],True)
    print("TOWED",towed["buckets"],towed["message"],flush=True)
    t=next(p for p in towed["buckets"] if p[0]==q[0])
    assert t[3:6]!=q[3:6] and t[1]<=q[1] and not t[2], (t, q)
    q=t
    again=visit(w,out,"again",["ready","slot 0",("ground "+str(q[3]/1000)+" "+str(q[5]/1000-.45),1.),("key e",.6),"ready",("ready",1.)],True)
    assert any(p[:3]==[q[0],q[1],1] for p in again["buckets"])
    assert again["source_draw_ml"]==cap*250
    print("PASS medium and large buckets, scoop to full, tip some, set down, reload and retrieve",q)
