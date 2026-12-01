"""A04.2 synthetic private store. All changes run against disposable temporary files."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools/assetc"))
GOLDEN = ROOT/"fixtures/golden"

def uid(n):
    return str(uuid.UUID(int=n))

class Publishing(unittest.TestCase):
    def setUp(self):
        from revision import change, current, verify
        self.change, self.current, self.verify = change,current,verify
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = self.root/"store"
        self.src = self.root/"source.json"
        self.packet = self.root/"packet.json"
        shutil.copy(GOLDEN/"wedge.glb",self.root)
        s = json.loads((GOLDEN/"source.json").read_text(encoding="utf-8"))
        self.world = s["id"]
        self.asset_a = s["assets"][0]["id"]
        self.asset_b = uid(101)
        s["assets"].append({"id":self.asset_b,"glb":"wedge.glb"})
        self.a,self.b = [p["id"] for p in s["placements"]]
        self.p = dict(s["placements"][0],id=uid(102),asset=self.asset_b)
        s["placements"].append(self.p)
        self.source = s
        self.src.write_text(json.dumps(s), encoding="utf-8", newline="\n")
        self.group_a,self.group_b = uid(103),uid(104)
        groups = self.root/"groups.json"
        groups.write_text(json.dumps({self.group_a:[self.a],self.group_b:[self.b,self.p["id"]]}), encoding="utf-8", newline="\n")
        self.start = self.change(self.store,"none",self.src,collections=groups)
        self.head = self.start

    def delta(self,kind,**fields):
        self.packet.write_text(json.dumps(dict(version=1,world=self.world,kind=kind,**fields)), encoding="utf-8", newline="\n")
        self.head = self.change(self.store,self.head,delta=self.packet)
        return self.verify(self.store,self.head)

    def test_scoped_merge_and_rollback(self):
        first = self.verify(self.store,self.start)
        new = dict(self.p,id=uid(105),asset=self.asset_a)
        placed = self.delta("placement",value=new)
        self.assertEqual(len(placed["placements"]),4)
        grouped = self.delta("collection",id=self.group_a,attach=[new["id"]],detach=[])
        self.assertEqual(grouped["collections"][self.group_b],first["collections"][self.group_b])
        self.assertCountEqual(grouped["collections"][self.group_a],[self.a,new["id"]])
        for p in first["placements"]:
            self.assertIn(p,grouped["placements"])
        self.assertEqual(grouped["assets"],first["assets"])
        self.assertEqual(len(list((self.store/"objects").iterdir())),1)
        # Flip the winding of one triangle. Geometry bytes change while the asset ID survives.
        raw = bytearray((self.root/"wedge.glb").read_bytes())
        n = struct.unpack_from("<I",raw,12)[0]
        meta = json.loads(raw[20:20+n])
        prim = meta["meshes"][0]["primitives"][0]
        acc = meta["accessors"][prim["indices"]]
        self.assertEqual(acc["componentType"],5123)
        offset = 28+n+meta["bufferViews"][acc["bufferView"]].get("byteOffset",0)+acc.get("byteOffset",0)
        raw[offset:offset+4] = raw[offset+2:offset+4]+raw[offset:offset+2]
        (self.root/"variant.glb").write_bytes(raw)
        updated = self.delta("asset",value={"id":self.asset_a,"glb":"variant.glb"})
        self.assertNotEqual(updated["assets"][self.asset_a],first["assets"][self.asset_a])
        self.assertEqual(updated["assets"][self.asset_b],first["assets"][self.asset_b])
        self.assertEqual(updated["collections"],grouped["collections"])
        gone = self.delta("delete",type="placement",id=new["id"])
        self.assertEqual(gone["collections"],first["collections"])
        self.assertEqual(gone["placements"],first["placements"])
        self.assertEqual(self.change(self.store,self.head,rollback=self.start),self.start)
        self.assertEqual(self.verify(self.store,self.start),first)

    def test_reject_and_preserve(self):
        previous = self.verify(self.store,self.start)
        for kind, fields in [("placement",{"value":dict(self.p,asset=uid(678))}),
                            ("collection",{"id":self.group_a,"attach":[self.b],"detach":[]}),
                            ("delete",{"type":"asset","id":self.asset_a}),
                            ("delete",{"type":"collection","id":self.group_a}),
                            ("chunk",{"id":uid(150)}),
                            ("asset",{"value":{"id":self.asset_a,"glb":"../wedge.glb"}})]:
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                self.delta(kind,**fields)
            self.assertEqual(self.current(self.store),self.start)
        subset = copy.deepcopy(self.source)
        subset["placements"].pop()
        self.src.write_text(json.dumps(subset), encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(ValueError,"explicit deletion"):
            self.change(self.store,self.start,self.src)
        self.assertEqual(self.current(self.store),self.start)
        self.assertEqual(self.verify(self.store,self.start),previous)
        self.delta("placement",value=dict(self.p,position_m=[1,2,3]))
        with self.assertRaisesRegex(ValueError,"parent conflict"):
            self.change(self.store,self.start,delta=self.packet)
        self.assertEqual(self.current(self.store),self.head)

    def test_corrupt_rollback_target_preserves_active(self):
        self.delta("placement",value=dict(self.p,position_m=[1,2,3]))
        forged = self.verify(self.store,self.start)
        forged["placements"][0]["asset"] = uid(284)
        raw = json.dumps(forged).encode()
        rev = hashlib.sha256(raw).hexdigest()
        (self.store/"revisions"/rev).write_bytes(raw)
        with self.assertRaisesRegex(ValueError,"missing asset"):
            self.change(self.store,self.head,rollback=rev)
        self.assertEqual(self.current(self.store),self.head)

    def test_read_legacy_and_migrate(self):
        old = self.verify(self.store,self.start)
        legacy = {k:old[k] for k in ["parent","assets","placements"]}
        legacy["version"] = 1
        raw = json.dumps(legacy).encode()
        rev = hashlib.sha256(raw).hexdigest()
        (self.store/"revisions"/rev).write_bytes(raw)
        self.change(self.store,self.start,rollback=rev)
        self.assertEqual(self.verify(self.store,rev),legacy)
        migrated = self.change(self.store,rev,self.src)
        self.assertEqual(self.verify(self.store,migrated)["version"],2)
        self.assertEqual(self.verify(self.store,rev),legacy)
