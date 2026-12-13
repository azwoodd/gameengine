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
            if walk:
                route.append(dict(t0=walk[0]+delay,t1=walk[1]+delay,move_y=-.7))
            return trial.play(root,out,name,route,end+delay,render)
        def observations(name):
            report=json.loads((out/(name+".json")).read_bytes())
            return [s["detail"] for s in report["script_results"]]
        def travel(first,second):
            a,b=first["wood"][0],second["wood"][0]
            return math.dist(a[3:],b[3:])
        if view=="rope":
            result=play("rope", steps+[(14.5,"view"),(15,"hold")],18,True,(15,18))
            assert result["rope"] and result["first_person"]
            return
        if view=="foliage":
            result=play("crown",steps[:8],14,True)
            assert result["down"]==result["pieces"]==1 and not result["falling"]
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
        if view in ("work","build","beam","planks"):
            steps+=[(15,"key e"),(16.5,"slot 2"),(17,"hold"),(17.4,"release"),
                    (31,"ready"),(31.2,"hold"),(31.5,"release"),(105,"ready"),
                    (106,"slot 1"),(106.2,"key c"),(119,"ready"),
                    (120,"slot 2"),(120.3,"key c"),(184,"ready"),
                    (185,"slot 9"),(185.3,"key c"),(191,"ready")]
            if view=="planks":
                # Save a real sawing run. On the second visit only the walk
                # back to the log is skipped. Finish tying in the rendered game.
                before=play("cut",steps[:-2],186)
                report=json.loads((out/"cut.json").read_bytes())
                x,y,z=report["final"]["position"]
                bx,bz=min((p[3:] for p in before["wood"] if p[1]==2),key=lambda p:math.dist(p,(x,z)))
                yaw=math.degrees(math.atan2(x-bx,z-bz))
                actions=[(4,f"teleport {x} {y+.2} {z}"),(4.2,f"yaw {yaw}"),(4.6,"camp view"),
                         (5,"camp slot 9"),(5.4,"camp key c"),(11,"camp hold")]
                route=[dict(t0=t,t1=t+.12,action=a) for t,a in actions]
                route.append(dict(t0=11,t1=13,move_y=-.6))
                result=trial.play(root,out,"planks",route,13,True)
                assert len(result["rope"])>1
                return
            if view=="beam":
                steps=[s for s in steps if s[0]<=105]
                steps+=[(106,"key f"),(179,"ready"),(180,"key e"),(182,"key b"),
                        (182.4,"key r"),(182.8,"key c"),(183.2,"ready"),(184,"hold"),
                        (184.4,"release"),(218,"built")]
                result=play("beam",steps,220)
                states=observations("beam")
                assert any(s["horizontal"] and s["preview"] and not s["placement"] for s in states)
                assert result["horizontal"] and result["members"]==1 and not result["shoulder"]
            elif view=="build":
                steps+=[(192,"key e"),(195,"slot 3"),(195.4,"key e"),(197,"key b"),
                        (197.3,"key r"),(197.6,"key c"),(198,"ready"),(198.2,"key r"),
                        (198.6,"hold"),(199,"release"),(206,"built"),(206.5,"slot 1"),
                        (207,"hold"),(207.4,"release"),(212,"ready")]
                result=play("frame",steps,213)
                states=observations("frame")
                stack=next(s["rope"] for s in states if len(s["rope"])>1)
                assert any(s["shoulder"]==stack[-1] for s in states)
                assert any(s["members"]==1 for s in states)
                assert any(s["horizontal"] and s["preview"] and s["shoulder"] for s in states)
                assert not result["members"] and result["pieces"]==max(s["pieces"] for s in states)
            else:
                result=play("work",steps+[(192,"hold")],196,walk=(192,196))
                stack=observations("work")[-1]
                assert result["pieces"]>3 and len(result["rope"])>1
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
    p.add_argument("view",choices=["haul","work","build","rope","rack","map","planks","beam","plant","foliage","snow"])
    a=p.parse_args()
    exercise(a.out,a.view)
