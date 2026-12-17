"""One F input should operate the foreground target, even at the landing rack."""
from check_homestead import visit, trial, tempfile, Path, sys

out=Path(sys.argv[1])
out.mkdir()
trial.GAME=trial.GAME.with_name("FreeWorld.exe")
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="context-") as tmp:
    w=Path(tmp)
    trial.inputs("holme",w)
    s=visit(w,out,"horse",["ready","slot 0",("horse",.23),("key f",.62),"ready"],True)
    print("HORSE",s["mounted"],s["kit"],s["message"],flush=True)
    assert s["mounted"] or "wild root" in s["message"]
    assert not s["kit"],"F on horse also took tools"
    back=visit(w,out,"return",["ready"])
    assert not back["kit"]
    rack=visit(w,out,"menu",["ready",("key g",.6),("key f",1.),"ready"])
    assert rack["kit"],rack["message"]
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="rack-") as tmp:
    w=Path(tmp)
    trial.inputs("holme",w)
    s=visit(w,out,"rack",["ready",("key f",1.),"ready"])
    assert s["kit"]
    assert visit(w,out,"reload",["ready"])["kit"]
    print("PASS F operates horse alone and still collects equipment at an empty rack approach")
