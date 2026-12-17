"""A small isolated shoreline in a disposable Holme copy. Real dip and pour inputs."""
import hashlib
import json
from check_homestead import visit, trial, tempfile, Path, sys

out = Path(sys.argv[1])
out.mkdir()
trial.GAME = trial.GAME.with_name("FreeWorld.exe")
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="drawdown-") as tmp:
    root = Path(tmp)
    trial.inputs("holme", root)
    # One wet sample, surrounded by dry ground. Only the copy changes.
    habitat = root / "nature" / "habitat.rgba"
    raw = bytearray(habitat.read_bytes())
    # Tag 354 measured 174.3778 m here, below the local 174.446 m water plane.
    for x in range(492, 495):
        for z in range(481, 484):
            raw[(1025*z+x)*4+3] = 98 if (x,z)==(493,482) else 0
    habitat.write_bytes(raw)
    manifest = habitat.with_name("manifest.json")
    data = json.loads(manifest.read_bytes())
    data["sha256"][habitat.name] = hashlib.sha256(raw).hexdigest()
    manifest.write_text(json.dumps(data), encoding="utf8")
    meta = root / "world.json"
    data = json.loads(meta.read_bytes())
    data["nature"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    meta.write_text(json.dumps(data), encoding="utf8")

    visit(root, out, "make", ["ready","admin refill","slot 0",("ground -2 4",1.2),
                              ("make bucket",9.),"ready",("key e",.65),"ready"])
    def shore(name, actions):
        state = visit(root,out,name,["ready","slot 0",("ground -76.125 -120.575",1.3),
                                    ("view",.5), "ready"]+actions+["ready"],True)
        bucket, = state["buckets"]
        print(name.upper(), bucket, state["source_draw_ml"], state["source_profile"], flush=True)
        assert bucket[2] and state["source_draw_ml"] == bucket[1]*250
        assert not state["surface_ml"] and not state["absorbed_ml"]
        return state
    before = shore("before",[])
    after = shore("after",[("hold",6.),"release",("ready",1.5)])
    assert 0 < after["source_draw_ml"] < 12000, after["message"]
    dry = shore("reopen",[("hold",.6),"release"])
    assert dry["source_draw_ml"] == after["source_draw_ml"]
    wet = shore("return",[("ease",6.),"ease off",("ready",1.5)])
    assert wet["source_draw_ml"] == before["source_draw_ml"] == 0
    print("PASS isolated pond, exhaustion, persistence, and full return")
