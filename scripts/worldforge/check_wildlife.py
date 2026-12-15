"""Exercise the live landing, tool input, field journal and generated farms under guard."""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import check_survival as trial


def exercise(out):
    out.mkdir()
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="wild-") as tmp:
        root=Path(tmp)
        trial.inputs("holme",root)
        def play(name,steps,end,render=False):
            # A six-minute wait can leave only scavenged bodies in the hunting area.
            delay=0 if render or name in ("hunt","gather") else 360
            actions=[dict(t0=t+delay,t1=t+delay+.1,action="camp "+a) for t,a in steps]
            return trial.play(root,out,name,actions,end+delay,render,hour=12,virtual=None if delay else 0)
        hunt=play("hunt",[(3,"ready"),(3.5,"key f"),(4,"slot 1"),(5,"seek 4"),
                          (5.22,"hold"),(5.45,"release"),(5.7,"key e"),(8.4,"ready")],8.6)
        # Gather immediately when in reach. If the deer ran beyond reach, approach
        # the saved location promptly, before a scavenger can take it.
        body=hunt["fallen"][0]
        if not body[-1]:
            approach=f"ground {body[2]/1000} {body[3]/1000}"
            hunt=play("gather",[(3,"ready"),(4,approach),(4.7,"key e"),(8,"ready")],9)
        assert any(c[0]==body[0] and c[-1] for c in hunt["fallen"])
        assert 0<hunt["animals"]<=18
        meat=hunt["pack"].get("Raw meat")
        assert meat and meat>=1
        kill=next(c[0] for c in hunt["fallen"] if c[-1])
        farm=play("farm",[(3,"ready"),(4,"ground 36 4"),(18,"ready")],19)
        box=min((c for c in farm["camps"] if c[1]==3),key=lambda c:(c[2]-36000)**2+(c[4]-4000)**2)
        assert any(c[0]==box[0]-1 and c[1]==1 for c in farm["camps"])
        approach=f"ground {box[2]/1000} {box[4]/1000}"
        visit=play("store",[(3,"ready"),(4,approach),(5.5,"key f"),(6,"key d"),(6.5,"key e"),
                            (7,"key f"),(8,"ready")],9)
        assert any(c[0]==kill and c[-1] for c in visit["fallen"])
        assert not any(a[0]==kill for a in visit["wildlife"])
        assert visit["crops"] and visit["ground"]["path_m2"]>0 and visit["ground"]["soil_m2"]>0
        def chest(s):
            return [c for c in s["camps"] if c[1]==3]
        assert chest(visit) and visit["pack"]!=hunt["pack"]
        back=play("return",[(3,"ready"),(4,approach),(5,"key f"),(5.3,"key d"),(5.5,"ready")],6.5,True)
        assert back["chest_id"]==box[0]
        assert chest(back)==chest(visit) and back["pack"]==visit["pack"]
        assert back["pack"]["Raw meat"]==meat and back["restored"]
        print("PASS  deer, meat, farm, soil, path and chest persisted")


if __name__=="__main__":
    exercise(Path(sys.argv[1]))
