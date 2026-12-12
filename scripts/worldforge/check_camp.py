"""Crash only camp_probe children inside a fresh fixture directory. Run under the project guard."""
import collections
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

PROBE = Path(__file__).resolve().parents[2]/"build/windows-runtime/engine/camp_probe.exe"


def run(folder, mode, prefix, count, expected=0, reason=""):
    child = subprocess.run([PROBE, folder, mode, str(prefix), str(count)], capture_output=True,
                           text=True, timeout=25)
    output = (child.stdout + child.stderr).strip()
    if child.returncode != expected or reason not in output:
        raise RuntimeError((folder, mode, child.returncode, output))
    if mode in ("bench", "recover") and not expected:
        return json.loads(child.stdout.splitlines()[-1])
    return output


def probe(root):
    hist = collections.Counter()
    def test(name, mode, prefix, count, expected):
        folder = root/name
        folder.mkdir()
        result = run(folder, mode, prefix, count, 77 if mode in ("commit","queued","durable") else 0)
        if mode=="bench":
            print("writer",result)
        record=run(folder,"recover",expected,count)
        if record["durable"] != expected:
            raise AssertionError(record)
        hist[expected]+=1
        print(name, record, flush=True)
        return folder

    # Before and after each meaningful economic boundary, and during later batches.
    for end in (8,9,10,11,12,36):
        for mode in ("queued","commit","durable"):
            start=end-1 if end<=12 else end-12
            test(f"{mode}-{end}",mode,start,end,end if mode=="durable" else start)
    test("shutdown","shutdown",7,12,12)
    test("failure","error",9,12,9)
    test("queue","blocked",0,128,128)
    clean=test("durable-all","bench",0,168,168)
    print("histogram", dict(sorted(hist.items())))
    print("planted",run(clean,"planted",168,168,2,"prefix bytes"))
    print("wrong world",run(clean,"wrong",168,168,2,"identity"))
    for case,statement in {
        "version":"UPDATE camp SET version=2",
        "missing":"DELETE FROM ops WHERE seq=7",
        "tail":"DELETE FROM ops WHERE seq=168",
        "payload":"UPDATE ops SET payload=X'80' WHERE seq=8",
        "head":"UPDATE camp SET head=4",
        "reorder":"UPDATE ops SET seq=CASE seq WHEN 1 THEN -1 ELSE seq END;"
                  "UPDATE ops SET seq=1 WHERE seq=2; UPDATE ops SET seq=2 WHERE seq=-1",
        "damage":None
    }.items():
        path=root/case
        path.mkdir()
        db=path/"fixture.sqlite"
        shutil.copyfile(clean/db.name,db)
        if statement:
            conn=sqlite3.connect(db)
            with conn:
                conn.executescript(statement)
            conn.close()
        else:
            with db.open("r+b") as f:
                f.write(bytes(100))
        print(case,run(path,"recover",0,168,2,"REFUSED"))
    print("PASS camp recovery, exclusive open, capacity, detection and duplicate credit checks")


if __name__=="__main__":
    print("probe sha256",hashlib.sha256(PROBE.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory(prefix="camp-probe-",dir=r"D:\WorldForge\tests") as temp:
        probe(Path(temp))
