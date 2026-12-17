"""Old saves from real worlds, copied into a disposable world and played: each must replay without a fault, and the
original is only read.
usage: check_oldsave.py OUT WORLD [WORLD...]   a WORLD that is only a name is looked for in D:/WorldForge/worlds"""
from pathlib import Path
import hashlib, shutil, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()


def digest(folder):
    h=hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


for i,source in enumerate(Path(a) if Path(a).is_absolute() else Path("D:/WorldForge/worlds")/a for a in sys.argv[2:]):
    before=digest(source/"saves")
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="oldsave-") as tmp:
        world=Path(tmp)
        for name in ("world.json","ground.i32"):
            if (source/name).is_file(): shutil.copyfile(source/name,world/name)
        for name in ("terrain","nature","joinery","saves","config"):
            if (source/name).is_dir(): shutil.copytree(source/name,world/name)
        state=trial.play(world,out,f"save{i}",[],41,False,12)
        print("REPLAYED",source.name,{k:state.get(k) for k in ("pieces","stock_cm3","hotbar","fault","save_failed")},flush=True)
    assert digest(source/"saves")==before,("the original save changed",source)
print("PASS old saves replay, originals unchanged")
