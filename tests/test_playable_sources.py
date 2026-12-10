import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
import playable_sources as sources


class SourceTests(unittest.TestCase):
    def test_polygon_hole_and_island(self):
        rings = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)],
                 [(2, 2), (8, 2), (8, 8), (2, 8), (2, 2)],
                 [(20, 0), (22, 0), (22, 2), (20, 2), (20, 0)]]
        data = struct.pack('<I4dII3I', 5, 0, 0, 22, 10, 3, 15, 0, 5, 10)
        data += b''.join(struct.pack('<dd', *p) for ring in rings for p in ring)
        with tempfile.TemporaryDirectory() as tmp:
            shp, shx = Path(tmp)/'a.shp', Path(tmp)/'a.shx'
            shp.write_bytes(bytes(108) + data)
            shx.write_bytes(bytes(100) + struct.pack('>II', 50, len(data)//2))
            polygon = sources.polygon_at(shp, shx, 0)
            self.assertEqual(polygon.area, 68)
            self.assertEqual(polygon.geom_type, 'MultiPolygon')

    def test_ranges_reject_full_download_and_truncation(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
        for status, header, body in [(200, '', b'full archive'),
                                     (206, 'bytes 0-3/100', b'abc'),
                                     (206, 'bytes 0-4/100', b'abcde')]:
            r = Response()
            r.status_code, r.headers, r.raw = status, {'Content-Range': header}, io.BytesIO(body)
            with patch.object(sources.acquire, 'request', return_value=r):
                f = sources.CheckedRangeFile(None, 'https://example.test', 100, [0])
                with self.assertRaises(ValueError): f.readinto(bytearray(4))
                self.assertEqual(f.tell(), 0)

    def test_exact_range(self):
        class Response:
            status_code = 206
            headers = {'Content-Range': 'bytes 0-3/100'}
            raw = io.BytesIO(b'abcd')
            def __enter__(self): return self
            def __exit__(self, *args): pass
        with patch.object(sources.acquire, 'request', return_value=Response()):
            counter, target = [0], bytearray(4)
            f = sources.CheckedRangeFile(None, 'https://example.test', 100, counter)
            self.assertEqual(f.readinto(target), 4)
            self.assertEqual(target, b'abcd')
            self.assertEqual(counter, [4])


if __name__ == '__main__': unittest.main()
