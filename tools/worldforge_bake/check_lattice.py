"""Run with the guarded Python interpreter and a freshly built worldforge_lattice."""
import argparse
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack


def test_height(sk, x, y, z):
    return int(sk % 100001) - 50000


class Lattice(unittest.TestCase):
    def test_m1a_golden(self):
        golden = dict(line.strip().split(" = ") for line in args.golden.read_text(encoding="utf-8").splitlines()
                      if line.startswith("tile_at.L16."))
        self.assertEqual(pack.locate(args.exe, 54.58, -3.35), int(golden["tile_at.L16.loweswater"], 16))
        self.assertEqual(pack.locate(args.exe, 0.5, 179.9), int(golden["tile_at.L16.dateline_eq"], 16))

    def test_loweswater_key_and_positions(self):
        # Approximate WGS84 corners of BNG play area plus 500 m blend. Not survey control.
        corners = [(54.564616,-3.382601), (54.591568,-3.383514),
                   (54.565137,-3.336218), (54.592090,-3.337101)]
        keys = pack.rectangle([pack.locate(args.exe, *c) for c in corners])
        centre = pack.locate(args.exe, 54.578355, -3.359859)
        self.assertIn(centre, keys)
        print(f"Loweswater envelope including blend and halo: {len(keys)} chunks, centre {centre:016x}")
        face, i, j = pack.tile_parts(centre)
        # Independent oracle ONLY for the +Z face interior, never used to generate packs.
        self.assertEqual(face, 4)
        _, rows = next(pack.lattice(args.exe, [centre]))
        maximum = 0.0
        count = 0
        for offset, (sk, x, y, z) in enumerate(rows):
            v, u = divmod(offset, 129)
            a, b = 128*i+u, 128*j+v
            self.assertEqual(sk, (4 << 61) | (23 << 56) | (a << 28) | b)
            tx, ty = [math.tan((n / 2**22 - 1)*math.pi/4) for n in (a, b)]
            r = 1/math.sqrt((tx*tx+ty*ty)/6378137.0**2 + 1/6356752.314245179**2)
            maximum = max(maximum, math.dist((x,y,z), (tx*r,ty*r,r)))
            count += 1
        self.assertEqual(count, 16641)
        print(f"{count} sample keys checked, max ECEF residual {maximum:.3g} m")
        self.assertLess(maximum, 1e-6)

    def test_across_face_and_corner(self):
        # (+X,+Y,+Z) corner is shared by three faces. Each pair shares a full edge.
        keys = [pack.tile_id(f, 65535, 65535) for f in (0, 2, 4)]
        rows = [dict((k,(x,y,z)) for k,x,y,z in p) for _,p in pack.lattice(args.exe, keys)]
        self.assertEqual(len(set(rows[0]).intersection(rows[1], rows[2])), 1)
        for a, b in ((0,1), (1,2), (2,0)):
            common = rows[a].keys() & rows[b].keys()
            self.assertEqual(len(common), 129)
            for k in common:
                self.assertEqual(rows[a][k], rows[b][k])

    def test_repeat_and_corruption(self):
        face, i, j = pack.tile_parts(pack.locate(args.exe, 54.578355, -3.359859))
        keys = [pack.tile_id(face, i+d, j+e) for d in (0,1) for e in (0,1)]
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"first", Path(tmp)/"second"
            sha = pack.write_fixture(a, args.exe, keys, test_height, "key-mod-v1")
            self.assertEqual(sha, pack.write_fixture(b, args.exe, keys[::-1], test_height, "key-mod-v1"))
            print("Four-tile fixture manifest SHA256", sha)
            for file in a.iterdir():
                self.assertEqual(file.read_bytes(), (b/file.name).read_bytes())
            for (key, field), (original, points) in zip(pack.read_fixture(a,sha), pack.lattice(args.exe,keys), strict=True):
                self.assertEqual(key, original)
                self.assertEqual(field, tuple(test_height(*p) for p in points))
            with self.assertRaisesRegex(ValueError, "manifest hash"):
                list(pack.read_fixture(a, "0"*64))
            next(a.glob("*.i32")).write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "tile size"):
                list(pack.read_fixture(a, sha))

    def test_bad_border_not_published(self):
        keys = [pack.tile_id(4, i, 101) for i in (120,121)]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"invalid"
            values = iter(range(pack.COUNT*2))
            with self.assertRaisesRegex(ValueError, "shared height"):
                pack.write_fixture(out, args.exe, keys, lambda *p: next(values), "conflict")
            self.assertFalse((out/"manifest.json").exists())

    def test_fail_closed(self):
        for key in [0, -1, 1 << 64, 7 << 61, (16 << 56) | 65536]:
            with self.assertRaises(ValueError):
                pack.tile_parts(key)
        with self.assertRaises(ValueError):
            pack.rectangle([pack.tile_id(f, 0, 0) for f in range(4)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--golden", type=Path, required=True)
    args = parser.parse_args()
    unittest.main(argv=[sys.argv[0]], verbosity=2)
