"""Which regions a change of authored ground forces to be rebuilt, and when base terrain may be removed."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
from playable import authored_signature, check_mode, needs_refine, region_mesh, removed


class Ground:
    """Rectangles with corner vertices only, so edges can be far longer than the blend distance."""
    def __init__(self, boxes):
        self.boxes = boxes
        edges = []
        for a, b, c, d in boxes:
            corners = [(a, b, 10.0), (c, b, 10.0), (c, d, 10.0), (a, d, 10.0)]
            edges += list(zip(corners, corners[1:] + corners[:1]))
        self.edges = np.asarray(edges, dtype=float)
        self.vertices = np.unique(self.edges.reshape(-1, 3), axis=0)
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

    def test_long_edge_passing_a_region_counts(self):
        before = Ground([[0, 0, 500, 500]])
        after = Ground([[0, 0, 500, 500], [2000, 5000, 6000, 5500]])  # 4 km edges, corners only
        below = [3000, 4000, 4000, 4950]  # 50 m under the middle of the long edge, no corner nearby
        self.assertNotEqual(authored_signature(before, below), authored_signature(after, below))

    def test_unfinished_regions_are_rebuilt(self):
        # an interrupted run leaves the new signature on a record that has no mesh yet
        for state in ('generating', 'failed'):
            self.assertTrue(needs_refine({'state': state, 'authored': 'new'}, 'new', 'old'), state)
        self.assertFalse(needs_refine({'state': 'published', 'authored': 'new'}, 'new', 'old'))
        self.assertTrue(needs_refine({'state': 'published', 'authored': 'old'}, 'new', 'old'))
        self.assertFalse(needs_refine({'state': 'published'}, 'old', 'old'))  # made before signatures existed
        self.assertFalse(needs_refine({}, 'new', 'old'))  # never generated

    def test_only_fully_authored_regions_are_removed(self):
        self.assertFalse(removed({'state': 'published', 'sha256': 'x'}))
        self.assertTrue(removed({'state': 'authored'}))
        for state in ('generating', 'failed'):
            with self.assertRaises(ValueError):
                removed({'state': state})

    def test_plain_generation_refused_once_ground_is_authored(self):
        # it would keep stale regions and build missing ones against different ground
        before = Ground([[0, 0, 500, 500]])
        after = Ground([[0, 0, 500, 500], [3000, 3000, 3250, 3250]])
        check_mode(False, before, Ground([[0, 0, 500, 500]]))
        check_mode(True, before, after)
        with self.assertRaises(ValueError):
            check_mode(False, before, after)

    def test_fully_authored_region_has_no_base_terrain(self):
        ground = Ground([[0, 0, 100, 100]])
        flat = lambda x, y: np.zeros(np.shape(x))
        self.assertIsNone(region_mesh([0, 0, 100, 100], flat, ground)[0])


if __name__ == '__main__':
    unittest.main()
