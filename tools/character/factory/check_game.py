"""Run under scripts/guard.py. Never writes to an existing expedition."""
import json,sys,csv
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image

repo=Path(__file__).resolve().parents[3]
exe=repo/"build/windows-runtime/engine/FreeWorld.exe"
base=Path("D:/WorldForge/tests/expedition-+54.5775079_-003.3512437")
out=Path(sys.argv[1]) if len(sys.argv)>1 and not sys.argv[1].startswith("--") else Path("D:/WorldForge/Factory/Checks")
out.mkdir(exist_ok=True)


def render(name,commands,extra=(),duration=6):
    route=out/(name+".route.json")
    steps=[dict(t0=t,t1=t+.1,action="camp "+action) for t,action in commands]
    steps.extend(extra)
    route.write_text(json.dumps(dict(steps=steps)))
    result=subprocess.run([exe,"--worldforge",work,"--virtual-fps","15","--duration",str(duration),"--camera-trace",out/(name+".camera.csv"),
        "--backend","d3d11","--width","1280","--height","720","--time","12",
        "--script",route,"--screenshot",out/(name+".png"),"--screenshot-at",str(duration-.4),
        "--log",out/(name+".log"),"--report",out/name],capture_output=True)
    if result.returncode:
        print(result.stdout[-700:],result.stderr[-700:])
    result.check_returncode()
    report=json.loads((out/(name+".json")).read_bytes())
    assert not report["script_failed"],name
    print(name,flush=True)
    Image.open(out/(name+".png")).resize((896,504)).save(out/(name+"-small.png"))
    return report["worldforge"]["expedition"]


with tempfile.TemporaryDirectory(dir=out) as temp:
    work=Path(temp)
    for item in ("world.json","ground.i32","terrain","nature","joinery"):
        src=base/item
        if src.is_file():
            shutil.copy2(src,work/item)
        if src.is_dir():
            shutil.copytree(src,work/item)
    if "--fit" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        profile.parent.mkdir(exist_ok=True)
        for name,look,action in [
            ("blouse",[1,12,8,4,2,0,4,3,2,0,0],"portrait"),
            ("shirt",[0,10,1,3,6,0,7,5,2,0,0],"portrait"),
            ("jacket",[0,13,3,3,6,2,5,6,0,0,1],"portrait"),
            ("skirt",[1,12,8,4,2,3,4,5,4,0,0],"preview")]:
            profile.write_bytes(bytes(look))
            render(name,[(3,"ready"),(4,"wardrobe "+action)])
        render("walk",[(3,"ready")],[dict(t0=3.2,t1=6.2,move_y=1)])
        profile.write_bytes(bytes([0,10,1,3,6,0,7,5,2,0,0]))
        render("timber",[(3,"ready"),(3.3,"kit"),(3.9,"slot 7"),(4.5,"view"),(5.1,"hold")],duration=7.4)
        render("side",[(3,"ready"),(3.3,"slot 7"),(4,"archer aside -1.57"),(4.7,"hold")],duration=7)
        sys.exit(0)
    if "--sample" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        profile.parent.mkdir(exist_ok=True)
        for sex in (0,1):
            profile.write_bytes(bytes([sex,10,8 if sex else 1,3,6,3,0,5,1,0,0]))
            report=render("sample"+str(sex),[(3,"ready"),(4,"wardrobe preview")])
            assert report["outfit_count"]>=6 and report["outfit_slot"]==3
        report=render("sample-save",[(3,"ready"),(4,"wardrobe test")])
        assert profile.read_bytes()[5]==4
        report=render("sample-reload",[(3,"ready"),(4,"wardrobe preview")])
        assert report["outfit_slot"]==4
        sys.exit(0)
    if "--focus" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        profile.parent.mkdir(exist_ok=True)
        for name,look in [("portrait",[0,10,1,3,6,0,7,5,2,0,0]),
                          ("freckles",[1,12,8,4,2,1,3,6,2,0,0]),
                          ("side",[0,12,2,3,4,0,7,5,0,0,0])]:
            profile.write_bytes(bytes(look))
            render(name,[(3,"ready"),(4,"wardrobe portrait")])
        render("standing",[(3,"ready")])
        render("coil-eyes",[(3,"ready"),(3.3,"kit"),(3.9,"slot 9"),(4.3,"view")])
        render("archer-eyes",[(3,"ready"),(3.3,"slot 7"),(4,"view"),(4.7,"hold")], duration=7)
        sys.exit(0)
    render("outfitter",[(3,"ready"),(4,"wardrobe preview")])
    render("change",[(3,"ready"),(4,"wardrobe test")])
    saved=(work/"saves/appearance-v1.bin").read_bytes()
    assert saved[0]==1 and saved[5]==1
    render("reload",[(3,"ready"),(4,"wardrobe preview")])

    if "--hands" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        profile.write_bytes(bytes([0,10,1,3,6,0,7,5,2,0,0]))
        render("hair",[(3,"ready"),(4,"wardrobe portrait")])
        render("standing",[(3,"ready")])
        coil=render("coil",[(3,"ready"),(3.3,"kit"),(3.9,"slot 9")],
                    [dict(t0=4.3,t1=6,move_y=.45)])
        assert coil["kit"] and coil["slot"]==8
        eyes=render("coil-eyes",[(3,"ready"),(3.5,"slot 9"),(4,"view")])
        assert eyes["first_person"]
        render("archer",[(3,"ready"),(3.3,"slot 7"),(4,"archer aside -1.57"),(4.7,"hold")], duration=7)
        render("archer-eyes",[(3,"ready"),(3.3,"slot 7"),(4,"view"),(4.7,"hold")], duration=7)
        profile.write_bytes(bytes([1,12,8,4,2,1,3,6,2,0,0]))
        render("crouch-aim",[(3,"ready"),(3.3,"slot 7"),(4,"archer aside 2.4"),(4.7,"hold")],
               [dict(t0=4.1,t1=7.1,crouch=True,move_y=.4)],7)
    if "--portrait" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        for name,look,action in [
            ("blouse",[1,10,8,3,2,0,7,5,1,0,0],"preview"),
            ("portrait",[0,10,2,3,6,0,7,5,2,1,0],"portrait"),
            ("tailor",[0,11,4,1,2,1,7,7,1,3,1],"preview"),
            ("woman",[1,11,8,4,2,2,4,3,2,0,0],"portrait")]:
            profile.write_bytes(bytes(look))
            render(name,[(3,"ready"),(4,"wardrobe "+action)])
    if "--materials" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        for name,look,action in [
            ("linen",[0,12,1,4,6,0,4,5,0,0,1],"preview"),
            ("freckles",[1,12,8,4,2,0,4,3,2,0,0],"portrait"),
            ("older",[0,13,1,4,6,2,5,6,2,0,1],"portrait"),
            ("gingham",[1,13,8,4,2,0,1,6,4,0,0],"preview")]:
            profile.write_bytes(bytes(look))
            render(name,[(3,"ready"),(4,"wardrobe "+action)])
    if "--motion" in sys.argv:
        profile=work/"saves/appearance-v1.bin"
        profile.write_bytes(bytes([1,6,5,3,5,2,1,3,4]))
        render("dress",[(3,"ready"),(4,"wardrobe preview")])
        profile.write_bytes(bytes([0,8,2,2,4,0,0,6,2]))
        render("swim",[(1.5,"ready"),(3,"ground -100 -103")],
               [dict(t0=1.6,t1=2.9,move_y=1,sprint=True),dict(t0=4,t1=15,move_y=1,sprint=True),
                dict(t0=13,t1=13.1,jump=True)],16)
        with (out/"swim.camera.csv").open() as f:
            states={row["state"] for row in csv.DictReader(f)}
        print("Movement states",states,flush=True)
        low=render("crouch",[(2,"ready")],[dict(t0=2.2,t1=6.2,crouch=True,move_y=1)])
        assert low["posture"]>.98
        render("tool",[(3,"ready"),(3.3,"kit"),(3.6,"slot 1")])
        assert {"run","swim","jump"}<=states
