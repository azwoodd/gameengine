"""Live wolf commands in an isolated camp, with earned food."""
from pathlib import Path
import json, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="pet-") as tmp:
    world=Path(tmp)
    trial.inputs("holme",world)
    def visit(name,keys,end,render=True):
        # Hunt before the local pack has several minutes to clear the area.
        delay=0
        steps=[dict(t0=t+delay,t1=t+delay+.09,action="camp "+op) for t,op in keys]
        if name=="offer":
            steps.insert(3,dict(t0=4,t1=end,crouch=True))
        return trial.play(world,out,name,steps,end+delay,render and '--headless' not in sys.argv[2:],12,
                          virtual=0)
    hunt=visit("hunt",[(3,"ready"),(3.5,"key f"),(4,"slot 1"),(5,"seek 4"),
                      (5.22,"hold"),(5.45,"release"),(5.7,"key e"),(8.4,"ready")],8.6,False)
    body=next(c for c in hunt["fallen"] if c[1]==0 and (not c[-1] or hunt['pack'].get('Raw meat')))
    if not body[-1]:
        hunt=visit("gather",[(3,"ready"),(4,f"ground {body[2]/1000} {body[3]/1000}"),(4.7,"key e")],8.5)
    assert hunt["pack"].get("Raw meat")==1
    route=[(3,"ready"),(3.4,"ground -5 5"),(3.9,"slot 0")]
    if "offer" in sys.argv[2:]:
        # Stand outside the 26 m protected landing and wait well beyond bite range timing.
        route[1]=(3.4,"ground -34 5")
        pet=visit("offer",route+[(4.5,"petwolf"),(6.5,"ready"),(7,"key f"),
                                 (7.6,"hold"),(7.78,"release"),(8.4,"ready")],9)
        history=json.loads((out/"offer.json").read_bytes())["script_results"]
        before=next(s["detail"] for s in history if s["detail"].get("wild_hint","").startswith("F   Offer raw meat"))
        assert before["posture"]>.5 and before["pack"]["Raw meat"]==1
        assert before["health"]==pet["health"]==hunt["health"]
    else:
        pet=visit("sit",route+[(4.5,"petwolf"),(4.67,"key f"),(5.2,"hold"),(5.38,"release")],6.3)
    assert pet["companions"]==pet["waiting"]==1
    assert not pet["pack"].get("Raw meat")
    back=visit("follow",route+[(5.5,"hold"),(5.68,"release")],6.6)
    assert back["restored"] and back["companions"]==1 and not back["waiting"]
    print("PASS tamed, sat, reloaded and recalled wolf")
