"""Gallop across a terrain survey edge and return on foot via the atlas."""
import contextlib,io,json,sys,tempfile,math
from pathlib import Path
import check_survival as trial
import survey_stream

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="ridecross-") as tmp:
    world=Path(tmp)
    trial.inputs("holme",world)
    cache=world/"cache"/"survey-v1"
    cache.mkdir(parents=True,exist_ok=True)
    anchor=json.loads((world/"world.json").read_bytes())["anchor"]
    survey_stream.publish(cache,(anchor["lat_deg"],anchor["lon_deg"]),(-1,0),False)
    old=(cache/"-1_0.bin").read_bytes()
    stop,worker=survey_stream.start(world)
    def visit(name,keys,end,ride=False):
        route=[dict(t0=t,t1=t+.09,action="camp "+key) for t,key in keys]
        if ride: route.append(dict(t0=13,t1=16.8,move_y=1,sprint=True))
        with contextlib.redirect_stdout(io.StringIO()):
            state=trial.play(world,out,name,route,end,True,11,resume=True)
        report=json.loads((out/(name+".json")).read_bytes())
        print(name,state["builder_xz"],state["companions"],state["mounted"],state["pack"],flush=True)
        return state,[item["detail"] for item in report["script_results"]]
    try:
        result,steps=visit("ride",[(3,"ready"),(3.2,"seek 104"),(4.3,"key e"),(6.6,"ready"),
              (7,"ground 96 -2042"),(11,"ready"),(11.3,"slot 0"),(11.7,"horse"),(11.95,"key f"),
              (12.55,"key f"),(13,"ready"),(16.9,"ready")],17.6,True)
        ground=json.loads((out/"ride.json").read_bytes())["worldforge"]["ground_under_player"]
        assert ground["samples"] and not ground["holes"] and not ground["below_ground"],ground
        assert result["mounted"] and result["companions"]==1
        assert steps[-2]["builder_xz"][1]>-2048>result["builder_xz"][1]
        assert math.dist(steps[-2]["builder_xz"],result["builder_xz"])>20
    finally:
        stop.set()
        worker.join()
    # A legacy survey must survive migration byte-for-byte, in both locations.
    assert (world/"terrain"/"survey-v1"/"0_-3.bin").is_file()
    assert (world/"terrain"/"survey-v1"/"-1_0.bin").read_bytes()==old
    assert (cache/"-1_0.bin").read_bytes()==old and not (cache/"0_-3.bin").exists()
    back,_=visit("horseback",[(5,"ready")],7)
    assert back["companions"]==1 and not back["mounted"] and back["restored"]
    assert math.dist(back["builder_xz"],result["builder_xz"])<1
    print("PASS gallop, survey transition and offline rejoin",flush=True)
    # End in flight so the regular exit path cannot write a position.
    path=world/"saves"/"last-walk.json"
    orders=[dict(t0=t,t1=t+.1,action="camp "+op) for t,op in
            [(7,"ready"),(8,"ground 96 -2180"),(29,"ready"),(34,"flight on")]]
    orders.append(dict(t0=35,t1=38,move_y=1,sprint=True))
    with contextlib.redirect_stdout(io.StringIO()):
        flying=trial.play(world,out,"airborne",orders,39,True,11,resume=True,virtual=24)
    mark=json.loads(path.read_bytes())
    assert flying["noclip"] and math.dist(flying["builder_xz"],(mark["x"],mark["z"]))>30
    assert abs(mark["z"]+2178.7)<1
    again,_=visit("checkpoint",[(5,"ready")],7)
    assert again["companions"]==1 and math.dist(again["builder_xz"],(mark["x"],mark["z"]))<1
    print("PASS restored last grounded travel checkpoint after exit in flight",mark["x"],mark["z"])

