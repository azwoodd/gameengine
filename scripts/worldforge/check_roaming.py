"""Cross the old limit and survey seam with normal movement, offline and under guard."""
from pathlib import Path
import sys, tempfile, json, contextlib, io
import check_survival as trial
import survey_stream

out=Path(sys.argv[1])
out.mkdir()
pin=sys.argv[2] if len(sys.argv)>2 else "africa"
trial.PINS["ice"]=(-85.2283058,-14.9522287)
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="roam-") as tmp:
    root=Path(tmp)
    trial.inputs(pin,root)
    stop,worker=survey_stream.start(root)
    def visit(name,commands,end,walk=None):
        steps=[dict(t0=t,t1=t+.09,action="camp "+cmd) for t,cmd in commands]
        if walk: steps.append(dict(t0=walk[0],t1=walk[1],move_y=1.,sprint=True))
        with contextlib.redirect_stdout(io.StringIO()):
            state=trial.play(root,out,name,steps,end,True,12,resume=name in ("beyond","revisit"))
        print(name,state["builder_xz"],state["pack"],flush=True)
        return state
    try:
        edge=800 if pin=="holme" else 1050
        if pin=="ice":
            snow=visit("polar",[(3,"ready"),(4,"strike view"),(9,"ready")],11.85,(4.3,9))
            assert snow["tracks"] and snow["snow_surface"]
        else:
            x=int(sys.argv[3]) if len(sys.argv)>3 else 96
            cross=visit("cross",[(3,"ready"),(3.3,f"ground {x} {-edge+6}"),(6,"ready"),(10,"ready")],11,(6,10))
            assert cross["builder_xz"][1]<-edge
            far=visit("seam",[(3,"ready"),(3.2,f"ground {x} -1580"),(7,"ready"),
                              (7.3,f"ground {x} -2042"),(10,"ready"),(15,"ready")],16,(10,15))
            assert far["builder_xz"][1]<-2048
            world=json.loads((out/"seam.json").read_bytes())["worldforge"]
            assert not world["ground_under_player"]["holes"] and not world["ground_under_player"]["below_ground"]
            tiles=world["tiles"]
            assert tiles["unloaded"]>0 and tiles["seam_max_gap_m"]<.0001
            folder=root/"terrain"/"survey-v1"
            page=folder/("0_-3.bin")
            assert page.is_file()
            before=page.read_bytes()
            gathered=visit("beyond",[(3,"ready"),(3.4,f"ground {x} -2180"),(7,"ready"),
                (7.2,"seek 100"),(8,"key e"),(11,"ready")],12)
            assert gathered["builder_xz"][1]<-2048 and gathered["pack"].get("Stone")
            if "extend" in sys.argv:
                # Approach the next new boundary after leaving the original DEM behind.
                onward=visit("onward",[(3,"ready"),(3.3,f"ground {x} -2550"),(7,"ready"),
                    (7.4,f"ground {x} -3066"),(11,"ready"),(16,"ready")],17,(11,16))
                assert onward["builder_xz"][1]<-3072 and (folder/"0_-4.bin").is_file()
                print("PASS second new survey seam")
            stop.set()
            worker.join()
            back=visit("revisit",[(4,"ready"),(8,"ready")],9)
            assert abs(back["builder_xz"][1]-gathered["builder_xz"][1])<1
            assert back["restored"] and back["pack"]==gathered["pack"] and before==page.read_bytes()
            print("PASS old edge, survey seam, gathering, offline replay")
    finally:
        stop.set()
        worker.join()
        for name in ("survey.log","want.txt"):
            f=root/"cache"/"survey-v1"/name
            if f.exists(): (out/name).write_bytes(f.read_bytes())

