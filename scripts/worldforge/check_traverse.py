"""Continuous travel from spawn with no scripted ground/position changes. Run under guard."""
import contextlib,io,json,math,sys,tempfile
from pathlib import Path
import check_survival as trial
import survey_stream

out=Path(sys.argv[1])
out.mkdir()
pin="africa"
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="traverse-") as tmp:
    root=Path(tmp)
    trial.inputs(pin,root)
    stop,worker=survey_stream.start(root)
    def key(t,text):
        return dict(t0=t,t1=t+.1,action="camp "+text)
    graphical="render" in sys.argv
    steps=[key(360,"ready"),key(361,"flight on"),
           dict(t0=362,t1=365,jump=True,sprint=True),
           dict(t0=366,t1=640,move_y=-1,sprint=True),
           dict(t0=640,t1=662,move_x=1,sprint=True),
           key(710,"flight off"),key(760,"ready")]
    if graphical:
        for s in steps:
            s["t0"]-=354
            s["t1"]-=354
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            trial.play(root,out,"trip",steps,408 if graphical else 762, graphical,12,virtual=24 if graphical else None)
    finally:
        stop.set()
        worker.join()
        folder=root/"cache"/"survey-v1"
        for name in ("survey.log","want.txt"):
            if (folder/name).exists(): (out/name).write_bytes((folder/name).read_bytes())
        print("Pages",len(list((root/"terrain"/"survey-v1").glob("*.bin"))),flush=True)
        if (out/"trip.json").exists():
            rep=json.loads((out/"trip.json").read_bytes())
            wf=rep["worldforge"]
            points=[p for p in wf["track"] if 366<p["t"]+(354 if graphical else 0)<663]
            at=wf["expedition"]["builder_xz"]
            print("End",at,"distance",math.hypot(*at),"waits",rep["collision_waits"],
                  "empty samples",sum(p["tiles"]==0 for p in points),wf["tiles"],flush=True)
    assert math.hypot(*at)>4000 and wf["tiles"]["seam_max_gap_m"]<.0001
    ground=wf["ground_under_player"]
    assert ground["samples"] and not ground["holes"] and not ground["below_ground"]
    assert points and all(p["tiles"] for p in points) and not wf["expedition"]["noclip"]
    if graphical:
        assert not rep["collision_waits"]
    print("PASS continuous input and safe landing")

