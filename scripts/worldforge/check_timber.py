"""Real key sequences against a disposable Holme Wood landing. Run under guard."""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_survival as trial


def exercise(out, view):
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="timber-") as tmp:
        root=Path(tmp)
        trial.inputs("holme",root)
        steps=[(4,"ready"),(4.2,"key f"),(4.6,"slot 1"),(5,"approach"),(6,"hold"),(9.8,"release"),
               (13,"down"),(13.2,"slot 9"),(13.6,"hold"),(14,"release"),(14.2,"ready")]
        def play(name,actions,end,render=False,walk=()):
            delay=0 if render else 360
            route=[dict(t0=t+delay,t1=t+delay+.12,action="camp "+a) for t,a in actions]
            if walk:    # back and to one side, or the trunk would only be pulled against its own stump
                route.append(dict(t0=walk[0]+delay,t1=walk[1]+delay,move_y=-.2,move_x=.7))
            return trial.play(root,out,name,route,end+delay,render)
        def observations(name):
            report=json.loads((out/(name+".json")).read_bytes())
            states=[s["detail"] for s in report["script_results"]]
            assert max(s["in_stump_m"] for s in states)<.03    # no log ever lies in a stump
            return states
        def travel(first,second):
            a,b=first["wood"][0],second["wood"][0]
            return math.dist(a[3:],b[3:])
        def axe_fall(name):
            hits=[json.loads(line.split("camp ",1)[1]) for line in (out/(name+".log")).read_text(encoding="utf8").splitlines()
                  if '"ev":"contact"' in line]
            assert len({hit["site"] for hit in hits})==1 and [hit["v"] for hit in hits]==list(range(1,9)),hits
            print("Axe landed eight contacts on one tree")
        if view=="motion":
            # Capture the first-person contact and return strokes. Each pass
            # continues the same job in a fresh process via the camp journal.
            first=steps[:4]+[(5.5,"view"),(6,"hold"),(7.36,"release")]
            axe=play("axe",first,7.64,True)
            assert axe["swings"]==3 and not axe["falling"]
            fell=play("limb",[(3,"ready"),(3.2,"slot 1"),(4,"approach"),(5,"hold"),(7.3,"release"),
                (11,"down"),(12,"hold"),(16.4,"release")],18)
            assert fell["down"]==1 and fell["strikes"]>0
            for name,offset in (("pull",.30),("push",.64)):
                state=play(name,[(3,"ready"),(3.2,"view"),(3.5,"slot 2"),(4,"wood 12000"),
                    (5,"cut 6000"),(5.4,"hold"),(6.1,"release")],5.4+.45+offset,True)
                assert state["marks"]==1 and state["pieces"]==1
            cut=play("through",[(3,"ready"),(3.2,"view"),(3.5,"slot 2"),(4,"wood 12000"),
                (5,"cut 6000"),(5.4,"hold"),(12.4,"release")],14)
            assert cut["pieces"]==2 and not cut["marks"]
            for name,slot in (("cleave",1),("rip",2)):
                actions=[(3,"ready"),(3.2,"view"),(3.5,f"slot {slot}"),(4,"wood 6000")]
                if slot==2: actions.append((5,"key r"))
                state=play(name,actions+[(5.4,"hold"),(6.48,"release")],6.56,True)
                assert state["pieces"]==2 and state["marks"]==slot
            return
        if view=="preview":
            # Exercise the deferred draw, including the multi-material mesh of a
            # round log. A headless post built from a board misses this path.
            prep=steps[:8]+[(13.2,"slot 1"),(13.8,"hold"),(18,"release"),(18.3,"view"),
                (18.6,"slot 2"),(19,"wood 12000 end"),(20,"cut 500"),(20.4,"hold"),(27.4,"release")]
            cut=play("round",prep,30)
            axe_fall("round")
            assert any(p[2]==500 for p in cut["wood"])
            preview=play("preview",[(3,"ready"),(3.2,"slot 0"),(4,"wood 500"),(5,"key e"),
                (6.2,"key b"),(6.8,"ready"),(7,"key r"),(7.5,"ready"),(8,"key b"),
                (8.5,"ready"),(9,"key b"),(9.5,"key r"),(10,"ready")],11,True)
            states=observations("preview")
            assert preview["preview"] and preview["shoulder"] and not preview["horizontal"]
            assert any(s["preview"] and s["horizontal"] for s in states)
            assert any(not s["preview"] and s["shoulder"] for s in states if s["horizontal"])
            return
        if view=="rope":
            result=play("rope", steps+[(14.5,"view"),(15,"hold")],18,True,(15,18))
            assert result["rope"] and result["first_person"]
            return
        if view=="foliage":
            result=play("crown",steps[:8],14,True)
            assert result["down"]==result["pieces"]==1 and not result["falling"]
            return
        if view=="cuts":    # what the player sees of a cut begun and left, and of a turned split
            limbed=steps[:8]+[(13.2,"slot 1"),(13.8,"hold"),(18,"release"),(18.3,"view")]
            part=limbed+[(18.6,"slot 2"),(19,"wood 12000"),(20,"cut 5800"),(20.4,"hold"),(22.6,"release"),(24,"ready")]
            begun=play("across",part,25,True)
            assert begun["marks"]==1 and begun["pieces"]==1 and 2<=begun["strikes"]-4<8
            turned=play("along",[(3,"ready"),(3.3,"view"),(3.6,"slot 1"),(4,"wood 12000"),(5,"scroll 3"),(6,"ready")],7,True)
            assert turned["pieces"]==1 and turned["marks"]==1   # the begun cut outlives the visit
            return
        if view=="rack":
            play("stand",[(5,"key g")],7,True)
            return
        if view=="map":
            assert play("map",[(5,"map")],7,True)["map"]
            return
        if view=="snow":
            steps=[(3,"ready"),(3.2,"key f"),(4,"snow"),(6,"ready"),(6.2,"slot 7"),
                   (7,"hold"),(7.3,"release"),(8,"ready"),(9,"slot 0")]
            result=play("snow",steps,11,True)
            bare,deep,cleared=(observations("snow")[i] for i in (0,3,7))
            assert not bare["snow_surface"] and deep["snow_surface"]
            assert .08<deep["snow_depth_m"]<.24 and deep["feet_m"]-bare["feet_m"]>.06
            assert cleared["snow_at_tool_m"]==0 and cleared["tracks"]>=1
            assert result["snow_depth_m"]>deep["snow_depth_m"]
            back=play("thaw",[(2,"snow"),(6,"ready"),(6.2,"slot 7"),(7,"hold"),(7.3,"release"),
                              (8,"rain"),(45,"ready"),(220,"ready")],221)
            snowing,melting=observations("thaw")[5:7]
            assert snowing["tracks"] and 0<melting["snow_depth_m"]<snowing["snow_depth_m"]
            assert not back["snow_surface"] and not back["snow_depth_m"] and not back["tracks"]
            return
        if view=="plant":
            steps=[(3,"ready"),(4,"key f"),(5,"seek 101"),(7,"key e"),(11,"seek 0"),
                   (13,"slot 6"),(14,"key c"),(18,"ready"),(19,"key c"),(20,"ready")]
            # Keep the return point clear and the tree visible on the second visit.
            route=[dict(t0=t+360,t1=t+360.12,action="camp "+a) for t,a in steps]
            route.insert(5,dict(t0=372,t1=372.12,action="teleport -1.35 179.3 -1.65"))
            result=trial.play(root,out,"grow",route,381)
            before=next(s for s in observations("grow") if s["tool"]=="Hoe")
            assert len(result["planted"])==1 and result["pack"].get("Stick",0)==before["pack"]["Stick"]-1
            back=trial.play(root,out,"birch",[dict(t0=3,t1=3.12,action="camp ready"),
                dict(t0=3.3,t1=3.42,action="yaw 25"),dict(t0=3.6,t1=3.72,action="camp view")],6,True)
            assert back["planted"]==result["planted"] and back["pack"]==result["pack"]
            return
        if view=="ground":  # a bed, a path and a cleared place, a stroke at a time, and all of it on the next visit
            actions=[(3,"ready"),(3.2,"view"),(3.4,"key f"),(4,"slot 6")]
            clock=4.6
            for x in (-3.2,-2.6,-2.):
                for z in (3.,3.6,4.2):
                    actions+=[(clock,f"ground {x} {z}"),(clock+.3,"hold"),(clock+1.9,"release")]
                    clock=round(clock+2.4,2)
            actions+=[(clock,"ready"),(clock+.4,"slot 7"),(clock+1,"key r"),(clock+1.4,"ground 2.4 1.5"),(clock+1.8,"hold")]
            walk=clock+2.6      # backwards, raking as one goes
            actions+=[(walk+9,"release"),(walk+10,"ready"),(walk+10.4,"key r"),(walk+10.8,"ground .2 4.6"),
                      (walk+11.2,"hold"),(walk+12.6,"release"),(walk+13,"ready")]
            route=[dict(t0=t+360,t1=t+360.12,action="camp "+a) for t,a in actions]
            route.append(dict(t0=walk+360,t1=walk+368.6,move_y=-.16))
            result=trial.play(root,out,"field",route,walk+374)
            states=observations("field")
            print("Worked",json.dumps(result["ground"]),"energy",result["energy"])
            bed,way,bare=states[-12]["ground"],states[-6]["ground"],states[-1]["ground"]
            assert bed["soil_m2"]>2.2 and not bed["path_m2"]        # 1.9 by 1.9 m, with soft edges
            assert way["path_m2"]>2.5 and way["soil_m2"]==bed["soil_m2"]
            assert bare["clear_m2"]>way["clear_m2"]+.8 and bare["path_m2"]==way["path_m2"]
            assert bare["aim"][2]>.9 and not bare["aim"][0] and not bare["aim"][1]
            assert 20_000<result["energy"]
            spots=[(2.4,round(1.2+.3*i,1),1) for i in range(10)]+[(round(-3.2+.3*i,1),3.6,0) for i in range(5)]
            trial.play(root,out,"survey",[dict(t0=364+i,t1=364.12+i,action=f"camp {a}") for i,a in
                enumerate(a for x,z,_ in spots for a in (f"ground {x} {z}","ready"))],366+2*len(spots))
            seen=[s["ground"] for s in observations("survey")][1::2]
            print("Along the path and across the bed",[(g["at"],g["aim"]) for g in seen])
            assert min(g["aim"][kind] for g,(_,_,kind) in zip(seen,spots))>.5     # no break anywhere
            views=dict(bed=("ground -2.6 3.6",),way=("ground 2.4 2.6",),edge=("ground .2 4.2",))
            for name,(at,) in views.items():
                back=trial.play(root,out,name,[dict(t0=3,t1=3.12,action="camp ready"),dict(t0=3.3,t1=3.42,action="camp view"),
                    dict(t0=3.6,t1=3.72,action="camp "+at)],6,True)
                assert back["ground"]["cells"]==result["ground"]["cells"] and back["ground"]["soil_m2"]==result["ground"]["soil_m2"]
                assert back["field_hash"]==result["field_hash"] or back["energy"]!=result["energy"]
            return
        if view in ("work","build","beam","hands","split","lash","camp"):
            actions=steps[:8]   # felled, the tree on the ground
            clock=13.2
            walks=[]
            def do(action,wait=.3):
                nonlocal clock
                actions.append((clock,action))
                clock=round(clock+wait,2)
            def cut(seconds):   # a held button: strokes follow one another until the piece is through
                do("hold",seconds)
                do("release",1.)
            def walk(seconds,y=-.7):
                nonlocal clock
                walks.append((clock,clock+seconds,y))
                clock=round(clock+seconds,2)
            def run(name):
                route=[dict(t0=t+360,t1=t+360.12,action="camp "+a) for t,a in actions]
                route+=[dict(t0=a+360,t1=b+360,move_y=y) for a,b,y in walks]
                return trial.play(root,out,name,route,clock+360.5)
            def sizes(s):
                return sorted(p[2] for p in s["wood"])
            do("slot 1",.6)
            cut(4.2)            # limbs, at most four strokes
            do("ready")
            if view=="split":   # the whole trunk along the grain, then one half again
                cut(5.)
                do("ready")
                cut(5.)
                do("ready")
                result=run("split")
                shapes=lambda s: sorted(p[1] for p in s["wood"])
                assert shapes(result)==[3,4,4],shapes(result)
                assert len(set(sizes(result)))==1 and sizes(result)[0]>6000
            elif view=="hands":
                do("view")
                do("slot 2",.6)
                for mm,rest in ((300,12000),(500,11700),(1000,11200)):   # the three smallest sections, from the butt
                    do("wood %d end"%rest,.8)
                    do("cut %d"%mm,.4)
                    cut(7.)
                    do("ready")
                do("slot 0")
                for mm in (300,500):
                    do("wood %d"%mm,.8)
                    do("key e",1.2)
                    do("ready")
                    walk(2.)
                    do("key e",4.)      # laid down, it may settle for a moment
                do("wood 1000 end",.8)
                do("key e",1.2)
                do("ready")
                walk(4.)            # backwards, pulling the end along
                do("ready")
                do("key e",4.)
                do("ready")
                result=run("hands")
                seen=observations("hands")
                length=lambda s,key: next((p[2] for p in s["wood"] if p[0]==key),0)
                carried=[(length(s,s["shoulder"]),s["pace"]) for s in seen if s["shoulder"] and not s["job"]]
                assert [mm for mm,_ in carried][::2]==[300,500],carried
                assert 1>carried[0][1]>carried[-1][1]>.45,carried     # heavier is slower, neither is refused
                pulled=[s for s in seen if s["hand"]]
                assert len(pulled)==3 and length(pulled[0],pulled[0]["rope"][0])==1000
                assert 85<pulled[0]["load_kg"]<120
                butt=lambda s: next(p[3:] for p in s["wood"] if p[2]==1000)
                moved=math.dist(butt(pulled[0]),butt(result))
                print("Dragged by one end",moved,"m")
                assert moved>.8 and result["energy"]>60000
            elif view=="camp":  # one long day: everything a trunk can become, then the ground, then home and back
                do("key e")             # limbed, but far too heavy
                do("ready",.6)
                do("view")
                do("slot 2",.6)
                rest=12000
                for mm in (300,400,500,1000,2000):
                    do(f"wood {rest} end",.8)
                    do(f"cut {mm}",.4)
                    cut(7.)
                    rest-=mm+4
                do("slot 0")
                do("wood 300",.8)       # in both arms
                do("key e",1.2)
                do("ready")
                walk(3.)
                do("key e",3.)
                for mm in (500,400):
                    do(f"wood {mm}",.8)
                    do("key e",1.3)
                    do("wood 300",.8)
                    do("ready")
                    if mm==500:  # switch from a stack ghost to a structural preview and back
                        do("key b",.5)
                        do("ready")
                        do("key b",.5)
                        do("ready")
                    do("key e",3.)
                    do("ready")
                do("wood 1000 end",.8)  # by one end
                do("key e",1.2)
                do("ready")
                walk(3.)
                do("ready")
                do("key e",3.)
                do("slot 1",.6)         # a short piece along the grain
                do("wood 2000",.8)
                cut(5.)
                do("slot 9",.6)         # and its halves roped together at both ends
                for end in ("end","tip"):
                    do("wood 2000 "+end,.8)
                    do("hold",.2)
                    do("release",1.2)
                    do("aim 2000 "+end,.5)
                    do("key c",2.2)
                    do("ready")
                do("slot 1",.6)
                do("wood 2000",.8)      # not to be cut while it is tied to something
                do("hold",.2)
                do("release",.6)
                do("ready")
                do("slot 9",.6)
                do("wood 2000",.8)      # the rope goes on in the middle
                do("hold",.2)
                do("release",.8)
                do("ready")
                do("hold")
                walk(5.)
                do("release")
                do("ready")
                do("key e",2.5)
                do("wood 2000 tip",.8)
                do("key c",2.5)         # one lashing off, the other stays
                do("ready")
                do("slot 2",.6)         # boards
                do(f"wood {rest} end",.8)
                do("cut 2400",.4)
                cut(7.)
                rest-=2404
                do("wood 2400",.8)
                do("key r")
                cut(9.)
                do("ready")
                do("slot 0")
                do("key e",1.4)         # take one board and put it back on the pile
                do("ready")
                do("key e",2.)
                do("ready")
                do("slot 3",.6)
                do("key b",1.8)         # the top board comes up, then stands as a post
                do("ready")
                do("hold",.4)
                do("release",6.)
                do("ready")
                do("slot 1",.6)         # what is left of the trunk: halves, then one half into quarters
                do(f"wood {rest}",.8)
                cut(6.)
                do("ready")
                cut(6.)
                do("ready")
                do("slot 8",.6)
                do("stump",.8)
                do("hold",.2)
                do("release",2.5)
                do("ready")
                do("slot 6",.6)
                do("ground 0 .4",.6)    # not on the landing
                do("hold",.2)
                do("release",.6)
                do("ready")
                for x in (-3.2,-2.6):
                    do(f"ground {x} 3.4",.3)
                    do("hold",1.6)
                    do("release",.4)
                do("slot 7",.6)
                do("ground .2 4.6",.3)
                do("hold",.4)
                do("release",1.)
                do("key r")
                for z in (2,2.7,3.4):
                    do(f"ground 2.4 {z}",.3)
                    do("hold",1.5)
                    do("release",.4)
                do("ready",1.)
                result=run("camp")
                axe_fall("camp")
                seen=observations("camp")
                ready=[s for s in seen if not s["job"]]
                pieces=lambda s,shape,mm: [p for p in s["wood"] if p[1]==shape and abs(p[2]-mm)<3]
                assert "branches" not in seen[-1]["message"] and not result["fault"],result["fault"]
                assert any(s["shoulder"] and pieces(s,1,300) for s in ready) and any(s["hand"] for s in ready)
                stacked={p[2] for s in ready for p in s["wood"] if p[0]==s["stack_preview"]==s["shoulder"]}
                assert {400,500,2400}<=stacked,stacked
                assert any(s["preview"] and s["shoulder"] and not s["stack_preview"] for s in ready)
                pile=[p for p in result["poses_mm"] if p[3]==1 and p[4] in (300,400,500)]
                assert len(pile)==3 and max(p[9] for p in pile)-min(p[9] for p in pile)>200,pile
                tied=[s for s in ready if len(s["lashings"])==2]
                assert tied and any("lashing" in s["message"].lower() and not s["strikes"]>tied[0]["strikes"] for s in tied)
                hauled=[s for s in ready if len(s["rope"])==2 and len(s["lashings"])==2 and .2<s["rope_at"]<.8]
                assert hauled and max(s["effort"] for s in hauled)>.2
                moves=[math.dist(a[3:],b[3:]) for a,b in zip(pieces(hauled[0],3,2000),pieces(hauled[-1],3,2000))]
                assert len(moves)==2 and min(moves)>.5,moves
                print("Hauled both lashed pieces",moves,"m")
                assert len(result["bindings"])==1 and result["bindings"][0] in tied[0]["bindings"]
                # A free-standing post has no joint. Recover the actual cord in the undone lashing.
                assert result["pack"]["Cord"]+result["bindings"][0][-1]==seen[3]["pack"]["Cord"]
                boards=pieces(result,2,2400)
                spread=max(math.dist(a[3:],b[3:]) for a in boards for b in boards)
                print(len(boards),"boards within",spread,"m, energy",result["energy"],"ground",json.dumps(result["ground"]))
                assert len(boards)>=5 and spread<1.3 and result["members"]==1
                assert len(pieces(result,3,2000))==2 and len(pieces(result,3,rest))==1 and len(pieces(result,4,rest))==2
                assert result["stumps_removed"]==1
                assert any("landing" in s["message"] for s in seen) and result["ground"]["soil_m2"]>1
                assert result["ground"]["path_m2"]>1.5 and result["ground"]["clear_m2"]>result["ground"]["soil_m2"]+result["ground"]["path_m2"]+.6
                back=play("return",[(3,"ready")],4)
                for key in ("poses_mm","bindings","members","stumps_removed","pack","hotbar","tree_hash"):
                    assert back[key]==result[key],(key,back[key],result[key])
                for key in ("cells","soil_m2","path_m2","clear_m2"):
                    assert back["ground"][key]==result["ground"][key],key
                for name,at in dict(stack="wood 2400",rounds="wood 400 face",tied="wood 2000",bed="ground -2.9 3.4").items():
                    play(name,[(3,"ready"),(3.3,"view"),(3.6,at)],6,True)
            elif view=="lash":  # two halves roped together at both ends, hauled by the middle, then parted
                do("view")
                do("slot 2",.6)
                do("wood 12000 end",.8)
                do("cut 3000",.4)
                cut(7.)
                do("slot 1",.6)
                do("wood 3000",.8)
                cut(6.)
                do("slot 9",.6)
                for end in ("end","tip"):
                    do("wood 3000 "+end,.8)
                    do("hold",.2)
                    do("release",1.2)
                    do("aim 3000 "+end,.5)
                    do("ready")
                    do("key c",2.2)
                    do("ready")
                do("wood 3000",.8)
                do("hold",.2)
                do("release",.8)
                do("ready")
                do("hold")          # too heavy to pull without heaving
                walk(7.)
                do("release")
                do("ready")
                do("key e",2.5)
                do("wood 3000 tip",.8)
                do("key c",2.5)
                do("ready")
                result=run("lash")
                states=observations("lash")
                firm=[s for s in states if len(s["lashings"])==2]
                assert firm and len(result["lashings"])==1,[len(s["lashings"]) for s in states]
                hauled=[s for s in states if len(s["rope"])==2 and 1200<s["rope_at"]*3000<1800]
                assert len(hauled)>=2 and max(s["effort"] for s in hauled)>.8
                halves=lambda s: {p[0]:p[3:] for p in s["wood"] if p[2]==3000}
                first,last=halves(hauled[0]),halves(hauled[-1])
                moved=[math.dist(first[k],last[k]) for k in first]
                print("Both halves hauled",moved,"m")
                assert len(moved)==2 and min(moved)>.8 and abs(moved[0]-moved[1])<.6
                spread=[l[3]-l[4] for s in states for l in s["lashings"]]
                assert max(spread)<.12,max(spread)      # the turns held
                assert result["pack"]["Cord"]==firm[0]["pack"]["Cord"]+3
                back=play("parted",[(2.6,"wood 3000"),(3,"ready"),(3.2,"view"),(3.5,"slot 9"),(4,"hold"),(4.2,"release"),
                                    (5.4,"aim 3000 tip"),(5.8,"ready")],6.5,True)
                assert [l[:3] for l in back["lashings"]]==[l[:3] for l in result["lashings"]]
            else:   # boards or a beam from a two metre log, sawn across and then along
                do("view")
                do("slot 2",.6)
                do("wood 12000 end",.8)
                do("cut 2000",.4)
                cut(7.)
                do("wood 2000",.8)
                do("key r")                     # boards
                if view=="beam":
                    do("key r")                 # and on to a beam
                do("ready")
                cut(7.5)
                do("ready")
                if view=="beam":
                    do("key e",1.5)
                    do("key b")
                    do("key r")
                    do("key c")
                    do("ready")
                    do("hold",.4)
                    do("release",6.)
                    do("built")
                    result=run("beam")
                    states=observations("beam")
                    assert any(s["horizontal"] and s["preview"] and not s["placement"] for s in states)
                    assert result["horizontal"] and result["members"]==1 and not result["shoulder"]
                elif view=="build":
                    do("slot 9",.6)
                    do("key c",4.)              # lash the stack, then untie and lift the top board
                    do("ready")
                    do("key e",3.)
                    do("slot 3",.6)
                    do("key b",1.6)             # lifts it, then goes straight on to placing
                    do("key r")
                    do("key c",.4)
                    do("ready")
                    do("key r",.4)
                    do("hold",.4)
                    do("release",6.)
                    do("built",.5)
                    do("slot 1",.6)
                    do("hold",.4)
                    do("release",5.)
                    do("ready")
                    result=run("frame")
                    states=observations("frame")
                    stack=next(s["rope"] for s in states if len(s["rope"])>1)
                    assert any(s["shoulder"]==stack[-1] for s in states)
                    assert any(s["members"]==1 for s in states)
                    assert any(s["horizontal"] and s["preview"] and s["shoulder"] for s in states)
                    assert not result["members"] and result["pieces"]==max(s["pieces"] for s in states)
                else:
                    boards=lambda s: [p for p in s["wood"] if p[1]==2]
                    do("slot 9",.6)
                    do("key c",4.)
                    do("ready")
                    walk(6.)
                    result=run("work")
                    states=observations("work")
                    sawn=next(s for s in states if boards(s))
                    spread=max(math.dist(a[3:],b[3:]) for a in boards(sawn) for b in boards(sawn))
                    print(len(boards(sawn)),"boards, butts within",spread,"m")
                    assert len(boards(sawn))>=5 and spread<1.3
                    stack=states[-1]
                    assert len(result["rope"])>1
                    def board(s,key):
                        return next(piece[3:] for piece in s["wood"] if piece[0]==key)
                    for key in result["rope"]:
                        assert math.dist(board(stack,key),board(result,key))>1
        else:
            result=play("haul",steps+[(15,"hold"),(22,"ready")],23,walk=(15,23))
            dist=travel(observations("haul")[-2],result)
            print("Butt travelled",dist,"m")
            assert len(result["rope"])==1 and result["load_kg"]>100 and dist>.2
        assert not result["stock_cm3"] and not result["huts"]
        back=play("reload",[(3,"ready")],4)
        assert back["members"]==result["members"]
        assert back["pieces"]==result["pieces"] and not back["rope"] and back["tree_hash"]==result["tree_hash"]


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    p.add_argument("view",choices=["haul","work","build","rope","rack","map","hands","split","lash","cuts","beam","plant","foliage","snow","ground","preview","camp","motion"])
    a=p.parse_args()
    exercise(a.out,a.view)
