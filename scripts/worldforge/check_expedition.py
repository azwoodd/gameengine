"""Run under scripts/guard.py. Never reads a player's camp. No network required."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth


class EarthTests(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(earth.location(0,180), (0,-180))
        self.assertEqual(earth.location(-0.,-0.), (0,0))
        for p in [(90.1,0),(0,-181),(float("nan"),0),(0,float("inf"))]:
            self.assertRaises(ValueError,earth.location,*p)
        self.assertRaises(ValueError,earth.tile_name,-91,0)
        self.assertEqual(earth.tile_name(-7,-2),"Copernicus_DSM_COG_10_S07_00_W002_00_")

    def test_network_limits(self):
        self.assertRaises(ValueError,earth.DirectOnly().redirect_request)
        with patch.object(earth.urllib.request,"build_opener") as opener:
            res = opener.return_value.open.return_value.__enter__.return_value
            url = earth.AWS+"test"
            res.status = 200
            res.geturl.return_value = url
            with tempfile.TemporaryDirectory(dir=earth.ROOT/"tests") as d:
                target = Path(d)/"test"
                for hdr in ({},{"Content-Length":"1001"}):
                    res.headers = hdr
                    self.assertRaises(ValueError,earth.fetch,url,target,1000)
                self.assertFalse(target.exists())
                res.headers = {"Content-Length":"500"}
                res.read.side_effect = [b"x"*501,b""]
                self.assertRaises(ValueError,earth.fetch,url,target,1000)
                self.assertEqual(target.stat().st_size,0)

    def test_real_glo30(self):
        h, f, inputs = earth.grid(54.6,-3.4,False)
        self.assertEqual(h.shape,(513,513))
        self.assertEqual(f.shape,(1025,1025,4))
        self.assertLess(f[512,512,3],55)
        self.assertEqual(inputs[0]["DEM"]["sha256"],earth.LOCAL_HASH["DEM"])
        # Compare the centre to independent raster point reads at exact postings.
        import rasterio
        with rasterio.open(earth.LOCAL/"1"/(earth.tile_name(54,-4)+"DEM.tif")) as src:
            surface = float(next(src.sample([(-3.4,54.6)]))[0])
        with rasterio.open(earth.LOCAL/"2"/"us_nga_egm08_25.tif") as geo:
            undulation = float(next(geo.sample([(-3.4,54.6)]))[0])
        self.assertLess(abs(h[256,256]/1000.-surface-undulation),.5)
        self.assertGreater(int(h.max())-int(h.min()),20000)

    def test_offshore(self):
        with self.assertRaisesRegex(ValueError,"water"):
            earth.grid(54.55,-3.85,False)

    def test_cached_tile(self):
        if not (earth.CACHE/earth.tile_name(46,7)).is_dir():
            self.skipTest("No Swiss test tile cached")
        with patch.object(earth,"fetch",side_effect=AssertionError("unexpected download")):
            _, _, evidence = earth.sources(46,7,True)
            self.assertEqual(evidence["DEM"]["bytes"]+evidence["WBM"]["bytes"],41843318)
            h,_,_=earth.grid(46.5982,7.9075,False)
            self.assertEqual(h[256,256],854288)


def exercise():
    """Repeated real game processes, test-world only. Fail closed on truncated camp history."""
    exe = Path(__file__).resolve().parents[2]/"build/windows-runtime/engine/BobbinMill.exe"
    parent = earth.ROOT/"tests"
    template = earth.prepare(parent,*earth.ANCHOR)
    with tempfile.TemporaryDirectory(dir=parent,prefix="camp-check-") as temp:
        work = Path(temp)
        # Copy only immutable inputs, including no player or test progress.
        shutil.copyfile(template/"world.json",work/"world.json")
        for sub in ("terrain","nature","joinery"):
            shutil.copytree(template/sub,work/sub)

        def run(name, steps, duration, expect=0):
            script = work/f"{name}.json"
            script.write_text(json.dumps({"steps":[dict(t0=t,t1=t+.12,action=a) for t,a in steps]}), encoding="utf8")
            proc = subprocess.run([exe,"--headless","--worldforge",work,"--duration",str(duration),
                                   "--script",script,"--log",work/(name+".log"),"--report",work/(name+"-out")],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if proc.returncode != expect:
                raise RuntimeError((name,proc.returncode,proc.stdout.decode(errors="replace")[-2700:]))
            if not expect:
                report = json.loads((work/(name+"-out.json")).read_bytes())
                assert not report["script_failed"]
                assert [r["check"] for r in report["script_results"]]==[a for _,a in steps if a.startswith("camp ")]
                state = report["worldforge"]["expedition"]
                assert not state["save_failed"] and not state["pending"]
                print(name, state, flush=True)
                return state, report["final"]["position"]

        def operations():
            with closing(sqlite3.connect(work/"saves"/"camp-v2.sqlite")) as db:
                return db.execute("SELECT count(*) FROM ops WHERE instr(payload,CAST('field' AS BLOB))=0").fetchone()[0]

        wheel, _ = run("wheel",[(3,"camp ready"),(3.1,"camp approach"),(3.3,"camp capture hold"),
                                (3.5,"camp wheel hold"),
                                (3.7,"camp wheel hands"),(4,"camp wheel close"),(4.65,"camp release")],5)
        assert wheel["selection_count"]==1 and wheel["slot"]==9 and not wheel["wheel"]
        assert wheel["aim"] and wheel["swings"]==0 and operations()==0
        assert wheel["hotbar"]==[0]*10 and wheel["hunger"]<100000 and wheel["clock_s"]>8*3600
        empty, _ = run("empty",[(3,"camp slot 1"),(3.25,"camp slot 6"),(3.5,"camp slot 9")],4)
        assert empty["hotbar"]==[0]*10 and empty["selection_count"]==0 and operations()==0
        walk, _ = run("explore",[(3,"camp ready"),(3.25,"camp view"),(3.5,"camp snow"),
                                 (3.8,"teleport 1 178.6 0"),(4.6,"camp view"),(4.9,"camp map")],5.6)
        assert not walk["first_person"] and walk["map"] and 0<walk["snow"]<=1 and walk["tracks"]>=1
        assert walk["hotbar"]==[0]*10 and operations()==0
        initial, pos = run("fall",[(3,"camp ready"),(3.3,"camp empty"),(4,"camp approach"),(5,"camp hold"),
                                  (8.8,"camp ready"),(28.8,"camp release"),(29,"camp falling")],29.3)
        assert initial["falling"]==1 and initial["hotbar"]==[0]*10 and initial["swings"]==48
        hits=[json.loads(line.split("camp ",1)[1]) for line in (work/"fall.log").read_text(encoding="utf8").splitlines()
              if '"ev":"contact"' in line]
        # trace_line omits zero values, including the first five punches.
        assert len({hit["site"] for hit in hits})==1 and [hit.get("v",0) for hit in hits]==[k//6 for k in range(1,49)]
        print("Bare hands landed 48 contacts on one tree, with one notch per six hits")
        back = f"teleport {pos[0]} {pos[1]+.1} {pos[2]}"
        one, _ = run("down",[(3,"camp down"),(3.2,back),(4,"camp gather"),(4.3,"camp gather")],5.2)
        assert one["pieces"]==1 and not one["cleared"] and not one["stock_cm3"]
        assert one["hotbar"]==[0]*10 and one["slot"]==9
        # The old C / B shelter shortcut cannot generate stock or a prefab.
        attempted, _ = run("shortcut",[(3,back),(3.2,"camp craft"),(3.6,"camp craft"),
                                        (4,"camp build"),(4.5,"camp place")],5)
        assert attempted["pieces"]==1 and not attempted["strikes"] and not attempted["marks"]
        assert not any(attempted[k] for k in ("huts","members","bundles","stock_cm3","milled_cm3"))
        loaded, _ = run("restore",[(3,back),(3.2,"camp gather"),(3.6,"camp craft")],4.3)
        for key in ("pieces","huts","cleared","tree_hash","stock_cm3","milled_cm3","bundles","hotbar"):
            assert loaded[key]==one[key],key
        with sqlite3.connect(work/"saves"/"camp-v2.sqlite") as con:
            con.execute("DELETE FROM ops WHERE seq=(SELECT max(seq) FROM ops)")
        con.close()
        run("truncated",[],1,6)
        assert "camp history truncated" in (work/"truncated.log").read_text(encoding="utf8",errors="replace")
        print("PASS  recovery, one persistent trunk, no instant gathering or prefab and rejection of truncated history")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--game",action="store_true")
    args=parser.parse_args()
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(EarthTests)).wasSuccessful():
        raise SystemExit(1)
    if args.game:
        exercise()
