"""Exercise a copied, disposable v1, a live first night, close/reopen and refusal of a damaged v2."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_survival as trial


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise(out, fixture):
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="visit-check-") as tmp:
        root=Path(tmp)
        trial.inputs("holme",root)
        old=root/"saves"/"camp-v1.sqlite"
        new=old.with_name("camp-v2.sqlite")
        if fixture:
            # Produce this with the last pre-v2 executable, only in this scratch folder.
            steps=[dict(t0=t,t1=t+.1,action="camp "+a) for t,a in
                   [(360,"ready"),(361,"approach"),(362,"hold"),(366,"release"),
                    (369,"gather"),(370,"craft"),(371,"collected")]]
            # "collected" requires remaining offcut stock.
            state=trial.play(root,out,"legacy",steps,372)
            assert state["cleared"]==1 and state["bundles"] and not new.exists()
            shutil.copyfile(old,out/"fixture.sqlite")
            return
        old.parent.mkdir()
        shutil.copyfile(out/"fixture.sqlite",old)
        before=digest(old)
        legacy=json.loads((out/"legacy.json").read_bytes())["worldforge"]["expedition"]
        first=trial.play(root,out,"upgrade",[],1)
        assert new.is_file() and digest(old)==before
        for key in ("tree_hash","stock_cm3","bundles","huts","cleared"):
            assert first[key]==legacy[key],key
        steps,duration=trial.day("day","holme")
        state=trial.play(root,out,"night",steps,duration)
        assert state["goals"]==63 and state["fires"]==1 and state["day"]==2 and state["pack"]["Berries"]
        # Launcher does not pass --time on a return visit.
        args=[trial.GAME,"--headless","--worldforge",root,"--virtual-fps","15","--duration","1",
              "--log",out/"return.log","--report",out/"return"]
        subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        back=json.loads((out/"return.json").read_bytes())["worldforge"]["expedition"]
        assert back["restored"] and not back["save_failed"] and not back["pending"]
        for key in ("pack","fires","goals","day","tree_hash","stock_cm3","bundles"):
            assert back[key]==state[key],key
        assert 0<=back["clock_s"]-state["clock_s"]<=32
        assert digest(old)==before
        with sqlite3.connect(new) as db:
            db.execute("DELETE FROM ops WHERE seq=(SELECT max(seq) FROM ops)")
        db.close()
        trial.play(root,out,"truncated",[],1,expect=6)
        assert "camp history truncated" in (out/"truncated.log").read_text(encoding="utf8",errors="replace")
        assert digest(old)==before
        print("PASS v1 unchanged, upgrade, first night, leave/return and refusal of damaged v2",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    p.add_argument("--fixture",action="store_true")
    a=p.parse_args()
    exercise(a.out,a.fixture)
