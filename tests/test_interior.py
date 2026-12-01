"""Connectivity oracle for the authored room graph, separate from renderer frustum clipping."""
import json
from pathlib import Path
import unittest
from tools.assetc.assetc import basis,cell

G = Path(__file__).resolve().parents[1]/"fixtures/golden"

class FixtureSemantics(unittest.TestCase):
    def test_common_coordinate_rows(self):
        for line in (G/"coordinates.tsv").read_text(encoding="utf-8").splitlines():
            x,y,z,rx,ry,rz,e,n=map(float,line.split())
            self.assertEqual(basis([x,y,z]),[rx,ry,rz])
            self.assertEqual(cell([rx,ry,rz],125),[e,n])

    def test_room_cycle_window_and_door(self):
        fixture=json.loads((G/"interior.json").read_text(encoding="utf-8"))
        first,second=[r["id"] for r in fixture["rooms"]]
        endpoints={first,second,"outside"}
        def reachable(kind,closed):
            seen=set()
            queue=["outside"]
            while queue:
                room=queue.pop()
                if room in seen:
                    continue
                seen.add(room)
                for p in fixture["portals"]:
                    self.assertTrue({p["a"],p["b"]} <= endpoints)
                    if p[kind] and not (closed and p["door"]) and room in (p["a"],p["b"]):
                        queue.append(p["b"] if room==p["a"] else p["a"])
            return seen
        self.assertEqual(reachable("walk",True),{"outside"})
        self.assertEqual(reachable("walk",False),endpoints)
        self.assertEqual(reachable("see",True),endpoints)
        self.assertEqual(len({p["id"] for p in fixture["portals"]}),3)
