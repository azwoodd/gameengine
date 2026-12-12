"""Fixtures for the stream validation measure (validation only; never an input to the bake)."""
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_streams as vs


def gp_line(points, *, z=False, little=True):
    """A GeoPackage geometry blob: GP header (with a 2-D envelope) plus a WKB LineString."""
    pts = np.asarray(points, dtype=float)
    order = "<" if little else ">"
    env = struct.pack(order+"4d", pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max())
    flags = 0b0000_0010 | (1 if little else 0)                  # envelope [minx,maxx,miny,maxy]
    head = b"GP" + bytes([0, flags]) + struct.pack(order+"i", 27700) + env
    kind = 1002 if z else 2
    body = bytes([1 if little else 0]) + struct.pack(order+"II", kind, len(pts))
    for x, y in pts:
        body += struct.pack(order+("3d" if z else "2d"), *((x, y, 7.) if z else (x, y)))
    return head+body


class Reading(unittest.TestCase):
    def gpkg(self, rows):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)/"rivers.gpkg"
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, "
                    "geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)")
        con.execute("INSERT INTO gpkg_geometry_columns VALUES ('watercourse_link', 'geometry', 'LINESTRING', 27700, 0, 0)")
        con.execute("CREATE TABLE watercourse_link (fid INTEGER PRIMARY KEY, form TEXT, geometry BLOB)")
        con.executemany("INSERT INTO watercourse_link (form, geometry) VALUES (?, ?)", rows)
        con.commit()
        con.close()
        return path

    def test_lines_in_bbox_with_form_filter(self):
        path = self.gpkg([("inlandRiver", gp_line([(0, 0), (100, 0)])),
                          ("lake", gp_line([(0, 50), (100, 50)])),
                          ("inlandRiver", gp_line([(5000, 0), (5100, 0)])),
                          ("inlandRiver", gp_line([(0, 90), (50, 90), (90, 120)], z=True, little=False))])
        lines = vs.read_lines(path, "watercourse_link", bbox=(-10, -10, 200, 200), exclude_forms=("lake",))
        self.assertEqual(len(lines), 2)
        np.testing.assert_array_equal(lines[0], [[0, 0], [100, 0]])
        np.testing.assert_array_equal(lines[1], [[0, 90], [50, 90], [90, 120]])

    def test_unexpected_geometry_refused(self):
        good = gp_line([(0, 0), (1, 1)])
        bad = good[:41] + struct.pack("<I", 3) + good[45:]   # WKB type code 3 (polygon) after header and byte order
        path = self.gpkg([("inlandRiver", bad)])
        with self.assertRaisesRegex(ValueError, "line"):
            vs.read_lines(path, "watercourse_link", bbox=(-10, -10, 200, 200))


class Measure(unittest.TestCase):
    def test_parallel_lines(self):
        a = [np.array([[0., 0.], [100., 0.]])]
        near = [np.array([[0., 20.], [100., 20.]])]
        far = [np.array([[0., 40.], [100., 40.]])]
        self.assertEqual(vs.length_within(a, near, tol=30., step=5.), (100., 100.))
        self.assertEqual(vs.length_within(a, far, tol=30., step=5.), (0., 100.))

    def test_partial_and_window(self):
        a = [np.array([[0., 0.], [200., 0.]])]
        b = [np.array([[0., 10.], [100., 10.]])]
        within, total = vs.length_within(a, b, tol=30., step=5.)
        self.assertAlmostEqual(total, 200.)
        self.assertAlmostEqual(within, 130., delta=5.)          # up to x = 100 + sqrt(30^2 - 10^2) = 128.3
        keep = lambda e, n: e < 150.
        within, total = vs.length_within(a, b, tol=30., step=5., keep=keep)
        self.assertAlmostEqual(total, 150., delta=5.)

    def test_model_segments_follow_flow(self):
        strahler = np.array([[0, 0, 0], [0, 1, 0], [0, 1, 0]], dtype=np.uint8)
        flow = np.full((3, 3), 255, dtype=np.uint8)
        flow[2, 1] = 0          # north
        flow[1, 1] = 7          # north-west
        east, north = np.meshgrid([0., 30., 60.], [60., 30., 0.])
        segs = vs.model_segments(strahler, flow, east, north)
        self.assertEqual(len(segs), 2)
        lengths = sorted(float(np.hypot(*np.diff(s, axis=0)[0])) for s in segs)
        self.assertAlmostEqual(lengths[0], 30.)
        self.assertAlmostEqual(lengths[1], 30*np.sqrt(2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
