import sys
import unittest
from pathlib import Path

import numpy as np
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
import infrastructure as infra


def slope(x, y):
    return 20 + 0.02 * x + 0.01 * y


def grid(x0, y0, x1, y1, step=25.0, hole=None):
    """Base terrain like the published regions: 25 m triangles, optionally missing a rectangle."""
    tris = []
    for x in np.arange(x0, x1, step):
        for y in np.arange(y0, y1, step):
            if hole and hole[0] <= x < hole[2] and hole[1] <= y < hole[3]:
                continue
            c = [[x, y], [x + step, y], [x + step, y + step], [x, y + step]]
            for a, b, d in ((0, 1, 2), (0, 2, 3)):
                tris.append([[*c[k], slope(*c[k])] for k in (a, b, d)])
    tris = np.array(tris)
    normals = np.tile([-0.02, -0.01, 1.0], (len(tris), 3, 1))
    return tris, normals, np.array(['grass'] * len(tris))


def canal(x0, x1, y=50.0, width=11.0):
    line = shapely.linestrings([[x0, y], [x1, y]])
    return {'polygon': line.buffer(width / 2, quad_segs=2), 'kind': 'canal', 'level': None}


def vertices(parts, material=None):
    return np.concatenate([p[0] for name, p in parts.items() if material in (None, name)])


def below(parts):
    p = vertices(parts)
    return p[:, 2] - slope(p[:, 0], p[:, 1])


def area(parts):
    total = 0.0
    for p, _, _, index in parts.values():
        t = p[index.reshape(-1, 3), :2]
        u, v = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        total += np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2
    return total


class Carving(unittest.TestCase):
    def test_narrow_canal_cuts_a_dip_and_leaves_the_rest_on_the_base_surface(self):
        parts, water = infra.build_region(*grid(0, 0, 100, 100), {}, [canal(-200, 300)])
        self.assertAlmostEqual(area(parts), 100 * 100, delta=0.1)
        p, offset = vertices(parts), below(parts)
        away = np.abs(p[:, 1] - 50) >= 5.6
        np.testing.assert_allclose(offset[away], 0, atol=2e-3)
        self.assertAlmostEqual(offset.min(), -(infra.FREEBOARD + 1.5), delta=0.02)
        self.assertGreater(len(water), 0)
        flat = water.reshape(-1, 3)
        np.testing.assert_allclose(flat[:, 2] - slope(flat[:, 0], flat[:, 1]), -infra.FREEBOARD, atol=2e-3)

    def test_water_is_not_dammed_at_a_region_edge(self):
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), {}, [canal(-200, 300)])
        p, offset = vertices(parts), below(parts)
        edge = (np.abs(p[:, 0] - 100) < 1e-6) & (np.abs(p[:, 1] - 50) < 3)
        self.assertTrue(edge.any())
        self.assertLess(offset[edge].min(), -1.0)

    def test_neighbouring_regions_share_their_edge(self):
        water = [canal(-200, 400, y=60)]
        left, _ = infra.build_region(*grid(0, 0, 100, 100), {}, water)
        right, _ = infra.build_region(*grid(100, 0, 200, 100), {}, water)
        def edge(parts):
            p = vertices(parts)
            p = p[np.abs(p[:, 0] - 100) < 1e-6]
            return np.unique(np.round(p, 2), axis=0)
        np.testing.assert_allclose(edge(left), edge(right), atol=0.011)

    def test_road_without_a_mapped_bridge_stays_up_as_a_causeway(self):
        road = infra.paint_geometry([{'kind': 'road', 'line': np.array([[50.0, -20], [50, 120]]), 'width': 6,
                                      'pavement': True, 'bridge': False}])
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), road, [canal(-200, 300)])
        p = vertices(parts, 'asphalt')
        np.testing.assert_allclose(p[:, 2], slope(p[:, 0], p[:, 1]), atol=2e-3)
        self.assertIn('pavement', parts)
        self.assertAlmostEqual(p[:, 0].min(), 47, delta=0.05)
        self.assertAlmostEqual(p[:, 0].max(), 53, delta=0.05)

    def test_authored_ground_is_left_alone_and_its_edge_gets_a_wall_where_water_meets_it(self):
        hole = (25, 25, 75, 75)
        authored = shapely.box(*hole)
        parts, water = infra.build_region(*grid(0, 0, 100, 100, hole=hole), {}, [canal(-200, 300)], authored)
        self.assertAlmostEqual(area({k: v for k, v in parts.items() if k != 'concrete'}), 100 * 100 - 50 * 50, delta=0.2)
        flat = water.reshape(-1, 3)
        centre = water.mean(axis=1)
        self.assertFalse(((centre[:, 0] > 25) & (centre[:, 0] < 75)).any())
        self.assertIn('concrete', parts)  # the wall closing the step down from authored ground
        wall = parts['concrete'][0]
        self.assertTrue(np.all((np.abs(wall[:, 0] - 25) < 1e-3) | (np.abs(wall[:, 0] - 75) < 1e-3)))
        self.assertAlmostEqual((wall[:, 2] - slope(wall[:, 0], wall[:, 1])).max(), 0, delta=2e-3)
        self.assertGreater(len(flat), 0)


class MeetingAuthoredWater(unittest.TestCase):
    def test_overlapping_records_share_one_level_that_starts_at_the_authored_level(self):
        hole = (0, 0, 50, 100)
        authored = shapely.box(*hole)
        level = slope(50, 50) - 2.0
        joins = infra.authored_joins([(shapely.box(10, 45, 50, 55), level)], authored)
        records = [canal(50.5, 300), canal(20, 300, width=13.0)]  # the first stops just short of the edge
        parts, water = infra.build_region(*grid(0, 0, 200, 100, hole=hole), {}, records, authored, joins)
        p = water.reshape(-1, 3)
        places, which = np.unique(np.round(p[:, :2], 2), axis=0, return_inverse=True)
        spread = max(np.ptp(p[which.ravel() == k, 2]) for k in range(len(places)))
        self.assertLess(spread, 1e-3)
        np.testing.assert_allclose(p[np.abs(p[:, 0] - 50) < 1e-6, 2], level, atol=0.01)
        far = p[p[:, 0] > 199]
        np.testing.assert_allclose(far[:, 2], slope(far[:, 0], far[:, 1]) - infra.FREEBOARD, atol=0.05)

    def test_water_not_reaching_authored_water_is_left_alone(self):
        self.assertEqual(infra.authored_joins([(shapely.box(10, 45, 40, 55), 5.0)], shapely.box(0, 0, 50, 100)), [])


class StillWater(unittest.TestCase):
    class Dam:
        """Flat water surface at 100 m behind a dam whose face (y < 10) drops to 80 m."""
        def height(self, xy):
            xy = np.asarray(xy, dtype=float).reshape(-1, 2)
            return np.where(xy[:, 1] < 10, 80.0, 100.0)

    def body(self):
        water = infra.Water(None, self.Dam(), [], None)
        return water.body('reservoir', shapely.box(0, 0, 100, 100), {'subtype': 'reservoir'})

    def test_level_comes_from_the_water_in_the_terrain_not_the_foot_of_the_dam(self):
        self.assertAlmostEqual(self.body()['level'], 100 - infra.FREEBOARD)

    def test_water_is_never_above_ground_and_cuts_are_bounded(self):
        body = {**self.body(), 'level': 60.0}  # a badly wrong level must not dig a 40 m pit
        tris, normals, kinds = grid(0, 0, 100, 100)
        parts, water = infra.build_region(tris, normals, kinds, {}, [body])
        self.assertGreater(below(parts).min(), -(2.5 + infra.FREEBOARD + 1.0) - 1e-3)
        parts, water = infra.build_region(tris, normals, kinds, {}, [{**body, 'level': 500.0}])
        flat = water.reshape(-1, 3)
        self.assertLess((flat[:, 2] - slope(flat[:, 0], flat[:, 1])).max(), 0)


class SourceRules(unittest.TestCase):
    def test_travel_points_move_onto_the_nearest_open_road(self):
        road = {'kind': 'road', 'line': np.array([[0.0, 0], [100, 0]]), 'bridge': False}
        path = {'kind': 'paved', 'line': np.array([[0.0, 8], [100, 8]]), 'bridge': False}
        bridge = {'kind': 'road', 'line': np.array([[40.0, 9], [60, 9]]), 'bridge': True}
        np.testing.assert_allclose(infra.nearest_road([road, path, bridge], (50, 10), 100), (50, 0))
        self.assertIsNone(infra.nearest_road([road], (50, 500), 100))

    def test_bridges_never_enter_authored_ground(self):
        authored = shapely.box(25, -10, 75, 10)
        piece = {'kind': 'rail', 'line': np.array([[0.0, 0], [100, 0]]), 'width': 4.8, 'pavement': False, 'bridge': True}
        outside = infra.outside_authored(piece, authored)
        self.assertEqual([(p['line'][0][0], p['line'][-1][0]) for p in outside], [(0, 25), (75, 100)])
        self.assertEqual(outside[0]['kind'], 'rail')
        self.assertEqual(infra.outside_authored({**piece, 'line': np.array([[30.0, 0], [70, 0]])}, authored), [])

    def test_water_that_is_not_open_is_ignored(self):
        self.assertIsNone(infra.water_kind({'subtype': 'stream', 'source_tags': [['tunnel', 'culvert']]}, 'LineString'))
        self.assertIsNone(infra.water_kind({'class': 'swimming_pool'}, 'Polygon'))
        self.assertEqual(infra.water_kind({'subtype': 'canal', 'class': 'drain'}, 'LineString'), 'ditch')
        self.assertEqual(infra.water_kind({'subtype': 'reservoir'}, 'Polygon'), 'still')
        self.assertEqual(infra.water_kind({'subtype': 'water'}, 'Polygon'), 'pond')
        # the "sea" outlines in this data are what supply the tidal Mersey at the western edge
        self.assertEqual(infra.water_kind({'subtype': 'physical', 'class': 'sea'}, 'Polygon'), 'pond')

    def test_segments_split_at_tunnels_and_bridges(self):
        props = {'subtype': 'road', 'class': 'residential',
                 'road_flags': [{'values': ['is_tunnel'], 'between': [0.0, 0.25]},
                                {'values': ['is_bridge'], 'between': [0.5, 0.75]}]}
        pieces = infra.transport_pieces(props, np.array([[0.0, 0], [100, 0]]))
        self.assertEqual([(p['bridge'], p['line'][0][0], p['line'][-1][0]) for p in pieces],
                         [(False, 25, 50), (True, 50, 75), (False, 75, 100)])
        self.assertTrue(all(p['kind'] == 'road' and p['pavement'] for p in pieces))

    def test_pavements_and_abandoned_lines_are_skipped(self):
        line = np.array([[0.0, 0], [10, 0]])
        self.assertEqual(infra.transport_pieces({'subtype': 'road', 'class': 'footway', 'subclass': 'sidewalk'}, line), [])
        self.assertEqual(infra.transport_pieces({'subtype': 'rail', 'class': 'standard_gauge',
                                                 'rail_flags': [{'values': ['is_abandoned']}]}, line), [])


if __name__ == '__main__':
    unittest.main()
