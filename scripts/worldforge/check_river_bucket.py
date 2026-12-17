"""Reproduce the Niagara bucket failure without loading or writing player saves."""
from check_niagara import copy_world, digest, trial, tempfile, Path, sys
import shutil

out = Path(sys.argv[1])
out.mkdir()
trial.GAME = trial.GAME.with_name("FreeWorld.exe")
before = digest()
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="niagara-water-") as tmp:
    world = Path(tmp)
    copy_world(world, False)

    def visit(name, actions, render=True, root=world):
        t = 3 if render else 360
        steps = []
        for key, dt in actions:
            steps.append(dict(t0=t, t1=t+.11, action="camp "+key))
            t += dt
        state = trial.play(root, out, name, steps, t+.6, render, 13, virtual=30 if render else 15)
        print("LEDGER", name, *(state[k] for k in ("builder_xz","feet_y","buckets","source_draw_ml","surface_ml","absorbed_ml","message")), flush=True)
        return state

    visit("make", [("ready",.3),("admin refill",.4),("slot 0",.4),("ground -2 4",1.2),
                   ("make bucket",9.),("ready",.4),("key e",.7),("ready",.4)], False)
    pos = [("ready",.3),("slot 0",.4),("ground -249 24",4.),("ready",.4)]
    def check(state, units):
        assert state["buckets"][0][1] == units, state["message"]
        assert state["source_draw_ml"] == units*250 + state["surface_ml"] + state["absorbed_ml"]
    if "land" not in sys.argv[2:]:
        check(visit("before", pos), 0)
        check(visit("dip", pos+[("hold",.6),("release",.25)]), 5)
        check(visit("full", pos+[("hold",7.),("release",.4)]), 48)
        # Move out of the 16 m mask and back with the same bucket after reload.
        for name, z in (("south",36),("north",10)):
            away = pos[:2]+[(f"ground -249 {z}",4.),("sight -249 141 24.45",1.)]
            check(visit(name, away), 48)
        check(visit("reopen", pos), 48)
        check(visit("return", pos+[("ease",7.),("ease off",.4)]), 0)
        from PIL import Image
        # Fixed D3D11 daylight camera, channel immediately ahead of the avatar.
        # On 346 this region changes from blue-grey to exposed brown gravel.
        for name in ("before","dip","full","reopen","return"):
            with Image.open(out/(name+".png")) as frame:
                assert frame.size == (1600,900)
                patch = frame.convert("RGB").crop((680,345,890,395))
                exposed = sum(r>b+15 for r,g,b in patch.get_flattened_data())/(patch.width*patch.height)
                print("GRAVEL", name, exposed, flush=True)
                assert exposed < .05, (name,exposed)
    check(visit("refill", pos+[("hold",8.),("release",.4)], "fast" not in sys.argv[2:]), 48)
    land = pos[:2]+[("ground -242 24",4.),("ready",.4)]
    # Branch the same full bucket so each picture starts with identical weather
    # and ground. The capture lands 0.15 seconds after the last action's delay.
    for label,delay in (("impact",.12),("one-second",.85),("pouring",3.)):
        with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="water-frame-") as tmp_frame:
            root=Path(tmp_frame)
            copy_world(root,False)
            shutil.copytree(world/"saves",root/"saves")
            frame=visit(label,land+[("view",.4),("sight -242 141.6 24.45",.8),("ease",delay)],root=root)
            units=frame["buckets"][0][1]
            assert 0<units<48
            check(frame,units)
    wet = visit("land", land+[("ease",7.),("ease off",.3)])
    check(wet, 0)
    assert wet["surface_ml"]+wet["absorbed_ml"] == 12000
    check(visit("land-reopen",land+[("view",.4),("sight -242 141.6 24.45",.8)]), 0)
assert before == digest()
