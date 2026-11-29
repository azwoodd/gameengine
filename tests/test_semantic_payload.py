"""Final independent audit defect: a correct SHA-256 and OWPK envelope must not admit a malformed GEO1 payload."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/assetc"))
GOLDEN = ROOT/"fixtures/golden"

from assetc import envelope, unwrap, validate_geo1, validate_payload  # noqa: E402

def geo1(points, indices):
    return (struct.pack("<4sII", b"GEO1", len(points), len(indices)) +
            b"".join(struct.pack("<3f", *p) for p in points) +
            b"".join(struct.pack("<I", i) for i in indices))

TRI = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]

def malformed():
    good = geo1(TRI, [0, 1, 2])
    return {
        "arbitrary bytes": b"not a mesh at all, but hashed correctly",
        "wrong magic": b"GEO2" + good[4:],
        "zero vertices": struct.pack("<4sII", b"GEO1", 0, 3) + struct.pack("<3I", 0, 0, 0),
        "zero indices": struct.pack("<4sII", b"GEO1", 3, 0) + good[12:48],
        "vertex limit": struct.pack("<4sII", b"GEO1", 65537, 3) + good[12:],
        "not triangles": geo1(TRI, [0, 1]),
        "truncated": good[:-1],
        "trailing": good + b"\0",
        "huge counts": struct.pack("<4sII", b"GEO1", 0xffffffff, 0xffffffff),
        "index range": geo1(TRI, [0, 1, 3]),
        "nan vertex": geo1([(math.nan, 0, 0), *TRI[1:]], [0, 1, 2]),
        "inf vertex": geo1([(math.inf, 0, 0), *TRI[1:]], [0, 1, 2]),
        "short header": b"GEO1\x03\x00",
    }

class PayloadSemantics(unittest.TestCase):
    def test_golden_fixture_still_valid(self):
        self.assertEqual(validate_geo1(unwrap((GOLDEN/"wedge.mesh").read_bytes())), (4, 12))

    def test_malformed_rejected(self):
        for name, payload in malformed().items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_payload(payload)

class RevisionActivation(unittest.TestCase):
    def setUp(self):
        from revision import change, current, verify
        self.change, self.current, self.verify = change, current, verify
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root/"store"
        shutil.copy(GOLDEN/"wedge.glb", self.root)
        shutil.copy(GOLDEN/"source.json", self.root)
        self.good = self.change(self.store, "none", self.root/"source.json")

    def forge(self, payload):
        """Write a revision whose index, object digests and envelope are all internally consistent."""
        index = json.loads((self.store/"revisions"/self.good).read_bytes())
        data = envelope(payload)
        key = hashlib.sha256(data).hexdigest()
        (self.store/"objects"/key).write_bytes(data)
        for asset in index["assets"]:
            index["assets"][asset] = key
        index["parent"] = self.good
        raw = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
        rev = hashlib.sha256(raw).hexdigest()
        (self.store/"revisions"/rev).write_bytes(raw)
        return rev

    def test_forged_revision_cannot_activate(self):
        for name, payload in malformed().items():
            with self.subTest(name=name):
                rev = self.forge(payload)
                with self.assertRaises(ValueError):
                    self.verify(self.store, rev)
                with self.assertRaises(ValueError):
                    self.change(self.store, self.good, rollback=rev)
                self.assertEqual(self.current(self.store), self.good)
                self.verify(self.store, self.good)

if __name__ == "__main__":
    unittest.main()
