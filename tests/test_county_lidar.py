import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
import county_lidar


class Fetch(unittest.TestCase):
    def test_a_stalled_download_is_started_again(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as z: z.writestr('tile.tif', b'heights' * 100)

        class Reply:
            headers = {}
            def __init__(self, fail): self.fail = fail
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def raise_for_status(self): pass
            status_code = 200
            def iter_content(self, size):
                yield archive.getvalue()[:20]
                if self.fail: raise ConnectionError('Read timed out.')
                yield archive.getvalue()[20:]

        class Session:
            calls = 0
            def request(self, method, url, **kw):
                Session.calls += 1
                return Reply(Session.calls == 1)

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'tile.zip'
            county_lidar.fetch(Session(), 'u', target, pause=0)
            self.assertEqual(target.read_bytes(), archive.getvalue())
        self.assertEqual(Session.calls, 2)


if __name__ == '__main__':
    unittest.main()
