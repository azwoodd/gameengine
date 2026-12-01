import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
G = ROOT/"fixtures/golden"
sys.path.insert(0,str(ROOT/"tools/assetc"))
from assetc import basis, cell, compile_fixture, envelope, read_mesh, safe, unwrap
from geo_worker.grid import bounds

class Geometry(unittest.TestCase):
    def test_mesh(self):
        points,indices = read_mesh(G/"wedge.glb")
        human = json.loads((G/"geometry.json").read_text(encoding="utf-8"))
        self.assertEqual([list(p) for p in points],human["points"])
        self.assertEqual(indices,human["indices"])
        self.assertEqual([list(map(min,zip(*points))),list(map(max,zip(*points)))],human["bounds"])

    def test_expected(self):
        assets,placements=compile_fixture(G/"source.json")
        expected=json.loads((G/"expected.json").read_text(encoding="utf-8"))
        self.assertEqual(placements,expected["placements"])
        self.assertEqual(len(assets),1)
        for key,mesh in assets.items():
            data = envelope(mesh)
            self.assertEqual(data,(G/"wedge.mesh").read_bytes())
            self.assertEqual(hashlib.sha256(data).hexdigest()+".mesh",expected["assets"][key])

    def test_rotated_front(self):
        _, placements=compile_fixture(G/"source.json")
        x,y,z,w=placements[1]["rotation_xyzw"]
        front=[1-2*(y*y+z*z),2*(x*y+w*z),2*(x*z-w*y)]
        self.assertTrue(all(abs(a-b)<1e-6 for a,b in zip(front,[0,0,-1])))

    def test_inverse_and_signed_cells(self):
        for x,e in [(-125.01,-2),(-125,-1),(-.01,-1),(0,0),(124.999,0),(125,1),(1e9,8000000)]:
            p=basis([x,x,1])
            self.assertEqual([p[0],-p[2],p[1]],[x,x,1])
            self.assertEqual(cell(p,125),[e,e])

    def test_grid_seam(self):
        world=json.loads((ROOT/"sample_worlds/castlefield.world.json").read_text(encoding="utf-8"))
        first, east=[bounds(world,i,0) for i in [0,1]]
        self.assertEqual(first["context"],[382975,397475,383275,397775])
        self.assertEqual(east["bounds"],[383250,397500,383500,397750])
        self.assertEqual(first["bounds"][2],east["bounds"][0])
        self.assertIsNone(first["h0"])

    def test_dds(self):
        for name,fmt in [("base",99),("normal",83),("orm",98)]:
            data=(G/"maps"/(name+".dds")).read_bytes()
            self.assertEqual(data[:4],b"DDS ")
            self.assertEqual(struct.unpack_from("<I",data,4)[0],124)
            self.assertEqual(struct.unpack_from("<II",data,12),(4,4))
            self.assertEqual(struct.unpack_from("<I",data,28)[0],3)
            self.assertEqual(data[84:88],b"DX10")
            self.assertEqual(struct.unpack_from("<I",data,128)[0],fmt)
            self.assertEqual(len(data)-148,3*16)

    def test_owpk_damage(self):
        original=(G/"wedge.mesh").read_bytes()
        for offset in [0,4,6,8,12,16,24,32,70]:
            with self.subTest(offset=offset):
                data=bytearray(original)
                data[offset]^=1
                with self.assertRaises(ValueError):
                    unwrap(data)
        for data in [b"",original[:-1],original+b"\0"]:
            with self.assertRaises(ValueError):
                unwrap(data)

    def test_paths(self):
        for path in ["../x","/etc","C:x","a\\b","x:stream","NUL.txt","a/../b","con.","file "]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                safe(G,path)

    def test_invalid_manifests(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            shutil.copy(G/"wedge.glb",p)
            for case in json.loads((G/"invalid.json").read_text(encoding="utf-8")):
                src=json.loads((G/"source.json").read_text(encoding="utf-8"))
                group,i,k=case["field"].split(".")
                src[group][int(i)][k]=case["value"]
                (p/"source.json").write_text(json.dumps(src), encoding="utf-8", newline="\n")
                with self.subTest(case=case), self.assertRaisesRegex(ValueError,case["error"]):
                    compile_fixture(p/"source.json")

    def test_native_corruption_if_built(self):
        exe=ROOT/"build/windows/bobbin.exe"
        if not exe.exists():
            self.skipTest("Build Windows probe first")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.mesh"
            original=unwrap((G/"wedge.mesh").read_bytes())
            for payload in [original[:-1],original[:-4]+b"\xff"*4,
                            original[:12]+struct.pack("<f",math.nan)+original[16:]]:
                p.write_bytes(envelope(payload))
                r=subprocess.run([str(exe),str(p)],capture_output=True,timeout=3)
                self.assertEqual(r.returncode,1)
            self.assertEqual(json.loads(subprocess.check_output([str(exe),str(G/"wedge.mesh")])),
                             {"vertices":4,"indices":12})

class Revision(unittest.TestCase):
    def test_delta_stale_parent_and_rollback(self):
        from revision import change,current
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            store=root/"store"
            shutil.copy(G/"wedge.glb",root)
            source=root/"source.json"
            src=json.loads((G/"source.json").read_text(encoding="utf-8"))
            source.write_text(json.dumps(src), encoding="utf-8", newline="\n")
            a=change(store,"none",source)
            src["placements"][0]["position_m"][0]+=150
            source.write_text(json.dumps(src), encoding="utf-8", newline="\n")
            b=change(store,a,source)
            self.assertNotEqual(a,b)
            self.assertEqual(len(list((store/"objects").iterdir())),1)
            with self.assertRaisesRegex(ValueError,"parent conflict"):
                change(store,a,source)
            self.assertEqual(current(store),b)
            self.assertEqual(change(store,b,rollback=a),a)
            src["assets"][0]["glb"]="../missing"
            source.write_text(json.dumps(src), encoding="utf-8", newline="\n")
            with self.assertRaises(ValueError):
                change(store,a,source)
            self.assertEqual(current(store),a)

if __name__=="__main__":
    unittest.main()
