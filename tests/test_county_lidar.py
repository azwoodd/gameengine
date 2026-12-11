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


class Catalogue(unittest.TestCase):
    def search(self, label):
        class Reply:
            status_code = 200
            def raise_for_status(self): pass
            def json(self):
                return {'results': [{'product': {'id': county_lidar.PRODUCT}, 'resolution': {'id': '1'},
                                     'year': {'id': county_lidar.YEAR}, 'tile': {'label': label}, 'uri': 'u'}]}

        class Session:
            def request(self, method, url, **kw): return Reply()

        return county_lidar.catalogue(Session(), {})

    def test_a_tile_name_that_could_leave_the_cache_folder_is_refused(self):
        self.assertEqual(self.search('SD50ne'), [('SD50ne', 'u')])
        for label in ('../../evil', 'a/b', 'a' + chr(92) + 'b', 'C:x', ''):
            with self.assertRaises(ValueError, msg=label): self.search(label)


if __name__ == '__main__':
    unittest.main()
