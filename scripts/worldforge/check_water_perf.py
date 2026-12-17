"""Compare the same camera before, during and after a dip. Fixed simulation rate."""
import csv
import json
import statistics
from check_homestead import visit, trial, tempfile, Path, sys

out = Path(sys.argv[1])
out.mkdir()
trial.GAME = trial.GAME.with_name("FreeWorld.exe")
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="water-frame-") as tmp:
    root = Path(tmp)
    trial.inputs("holme", root)
    visit(root, out, "make", ["ready","admin refill","slot 0",("ground -2 4",1.2),
                              ("make bucket",9.),"ready",("key e",.65),"ready"])
    actions = [(9,"ready"),(9.4,"slot 0"),(10,"seek 120"),(14,"ready"),
               (19,"hold"),(26,"release"),(27,"ready"),(33,"ready")]
    steps = [dict(t0=t,t1=t+.12,action="camp "+key) for t,key in actions]
    d = trial.play(root,out,"dip",steps,34,True,12,virtual=30)
    assert d["source_draw_ml"] == 12000 and d["buckets"][0][1] == 48
    report = json.loads((out/"dip.json").read_bytes())
    print("DEVICE",report["adapter"],report["resolution"],report["virtual_fps"])
    with (out/"dip.csv").open() as f:
        rows = list(csv.DictReader(f))
    results = {}
    for name,lo,hi in (("before",15,19),("moving",19.5,25),("after",29,33)):
        samples=[r for r in rows if lo<=float(r["t"])<hi]
        assert len(samples)>=100, (name,len(samples))
        summary={"frames":len(samples)}
        for key in ("cpu_ms","gpu_ms","gpu_transparent_ui_ms"):
            values=sorted(float(r[key]) for r in samples)
            summary[key]=[round(statistics.median(values),3),values[int(.95*len(values))],values[int(.99*len(values))]]
        for key in ("private","vram_local"):
            summary[key]=round(max(int(r[key]) for r in samples)/1048576,1)
        results[name]=summary
        print(name.upper(),summary)
    (out/"timings.json").write_text(json.dumps(results,indent=2),encoding="utf8")
    print("PASS 12 L debited, fixed camera, timings [median, p95, p99] ms, memory MiB")
