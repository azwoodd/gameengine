import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
from urban_sources import database, intersecting_groups


class CacheTests(unittest.TestCase):
    def test_interrupted_group_rolls_back_geometry_and_spatial_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'features.sqlite'
            db = database(path, {'release': 'frozen'})
            try:
                with db:
                    db.execute('INSERT INTO features VALUES(1,?,?,?,?)',
                               ('base/water','id',b'geometry','{}'))
                    db.execute('INSERT INTO bounds VALUES(1,0,10,0,10)')
                    raise InterruptedError('simulated cancellation')
            except InterruptedError: pass
            self.assertEqual(db.execute('SELECT count(*) FROM features').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM bounds').fetchone()[0], 0)
            db.close()
            resumed = database(path, {'release': 'frozen'})
            self.assertEqual(json.loads(resumed.execute('SELECT value FROM config').fetchone()[0]), {'release':'frozen'})
            resumed.close()
            with self.assertRaisesRegex(ValueError, 'configuration differs'):
                database(path, {'release': 'different'})

    def test_missing_statistics_are_read_not_discarded(self):
        class Column:
            statistics = None
            def __init__(self, name): self.path_in_schema = name
        class Row:
            def column(self, i): return Column(['bbox.xmin','bbox.ymin','bbox.xmax','bbox.ymax'][i])
        class Metadata:
            num_row_groups, num_columns = 2, 4
            def row_group(self, i): return Row()
        self.assertEqual(intersecting_groups(Metadata(), [0,0,1,1]), [0,1])


if __name__ == '__main__': unittest.main()
