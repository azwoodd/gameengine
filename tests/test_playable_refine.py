"""Which regions a change of authored ground forces to be rebuilt, and regions it removes entirely."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
from playable import authored_signature, region_mesh


class Ground:
    def __init__(self, boxes):
        self.boxes = boxes
        corners = [(x, y, 10.0) for a, b, c, d in boxes for x in (a, c) for y in (b, d)]
        self.vertices = np.unique(np.asarray(corners, dtype=float), axis=0)
        self.bounds = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                       max(b[2] for b in boxes), max(b[3] for b in boxes)]

    def inside(self, x, y):
        out = np.zeros(np.shape(x), dtype=bool)
        for a, b, c, d in self.boxes:
            out |= (x > a) & (x < c) & (y > b) & (y < d)
        return out


class Refine(unittest.TestCase):
    def test_only_touched_regions_change(self):
        before = Ground([[0, 0, 500, 500]])
        after = Ground([[0, 0, 500, 500], [3000, 3000, 3250, 3250]])
        near, far, home = [3000, 3000, 4000, 4000], [8000, 8000, 9000, 9000], [0, 0, 1000, 1000]
        self.assertNotEqual(authored_signature(before, near), authored_signature(after, near))
        self.assertEqual(authored_signature(before, far), authored_signature(after, far))
        self.assertEqual(authored_signature(before, home), authored_signature(after, home))
        # within the 100 m blend of the new ground, although not overlapping it
        beside = [3300, 3000, 4300, 4000]
        self.assertNotEqual(authored_signature(before, beside), authored_signature(after, beside))

    def test_fully_authored_region_has_no_base_terrain(self):
        ground = Ground([[0, 0, 100, 100]])
        flat = lambda x, y: np.zeros(np.shape(x))
        self.assertIsNone(region_mesh([0, 0, 100, 100], flat, ground)[0])


if __name__ == '__main__':
    unittest.main()
