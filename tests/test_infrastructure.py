import sys
import unittest
from pathlib import Path

import numpy as np
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import grading
import infrastructure as infra
from glb import read_glb
from test_grading import Terrain2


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


class GradedGround(unittest.TestCase):
    def test_refined_channel_meets_existing_coarse_neighbour_edge(self):
        # The neighbour represents this bank by a straight span; evaluating the
        # analytical carve at extra vertices must not pull one side below it.
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), {}, [canal(-200, 300)],
                                      edge_constraints=[(0, 0, np.array([0, 100]), np.array([20, 21]))])
        p = vertices(parts)
        edge = p[np.abs(p[:, 0]) < 1e-6]
        np.testing.assert_allclose(edge[:, 2], 20 + 0.01 * edge[:, 1], atol=1e-8)

    def test_authored_corner_does_not_erase_adjacent_region_ground(self):
        class Model(infra.BaseSurface):
            def __init__(self): pass
            def region(self, key):
                if key != '-1,0': return None
                tris, normals, kinds = grid(-1000, 0, 0, 1000)
                return tris, normals, kinds, shapely.STRtree(shapely.polygons(tris[:, :, :2]))
        model = Model()
        got = model.height([[-1, 200], [0, 200], [0, 1000], [1, 200]])
        np.testing.assert_allclose(got[:3], [21.98, 22, 30])
        self.assertTrue(np.isnan(got[3]))  # authored interior is still excluded

    def test_every_vertex_follows_the_given_ground(self):
        height = lambda p: 5 + np.sin(p[:, 0] / 7) + 0.01 * p[:, 1]
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), {'road': shapely.box(0, 40, 100, 47)}, [], height=height)
        p = vertices(parts)
        np.testing.assert_allclose(p[:, 2], height(p[:, :2]), atol=1e-9)

    def test_water_stands_at_its_own_level_below_the_bank_walls(self):
        parts, water = infra.build_region(*grid(0, 0, 100, 100), {}, [canal(-200, 300)],
                                          height=lambda p: np.full(len(p), 12.0),
                                          water_height=lambda p: np.full(len(p), 10.0))
        np.testing.assert_allclose(water[:, :, 2], 10 - infra.FREEBOARD)
        deep = vertices(parts, 'bed')[:, 2]
        self.assertAlmostEqual(float(deep.min()), 10 - infra.FREEBOARD - infra.WATER['canal'][1], places=3)

    def test_extra_lines_put_vertices_where_a_neighbouring_square_will_look_for_them(self):
        rim = shapely.segmentize(shapely.linestrings([[0, 0], [0, 100]]), 3.125)
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), {}, [], height=lambda p: p[:, 1] * 0, extra_lines=[rim])
        p = vertices(parts)
        self.assertEqual(len(np.unique(np.round(p[np.abs(p[:, 0]) < 1e-6, 1], 3))), 33)

    def test_parapets_leave_junction_mouths_open(self):
        mt = infra.MaterialTable()
        mb = infra.MeshBuilder(mt, [0, 0, 0])
        line = np.array([[0.0, 0], [10, 0], [20, 0]])
        infra.deck(mb, line, 8.0, np.zeros(3), 'road', is_open=lambda point, height: point[0] > 10)
        p = np.concatenate(mb.parts['concrete'][0])
        walls = p[p[:, 2] > 0.5]
        self.assertTrue(len(walls))
        self.assertLessEqual(float(walls[:, 0].max()), 10.0 + 1e-6)


class GradedSquare(unittest.TestCase):
    def test_a_road_lies_in_its_cutting_and_the_bridge_crosses_above_it(self):
        bounds = (0, 0, 200, 200)
        tris, normals, kinds = grid(*bounds)
        tris[:, :, 2] = 0
        base = infra.BaseSurface(None, {})
        base.cache['0,0'] = (tris, normals, kinds, shapely.STRtree(shapely.polygons(tris[:, :, :2])))

        def way(points, level=0):
            props = {'subtype': 'road', 'class': 'primary', 'level_rules': [{'value': level}] if level else None}
            return shapely.linestrings(points), props

        ways = [way([[20, 100], [180, 100]]), way([[100, 20], [100, 60]]), way([[100, 60], [100, 140]], 1),
                way([[100, 140], [100, 180]])]

        class Sources:
            def query(self, dataset, box):
                return [(str(i), g, p) for i, (g, p) in enumerate(ways)] if dataset == 'transportation/segment' else []

        pieces = [q for _, g, p in Sources().query('transportation/segment', bounds)
                  for q in infra.transport_pieces(p, shapely.get_coordinates(g))]
        dip = lambda p: np.where(np.abs(p[:, 1] - 100) < 12, -6.0, 0.0)
        graded = grading.Grading(Terrain2(dip), base.height, {'0,0': bounds}, pieces)
        raw, names, _, marks, report = infra.region_glbs(base, Sources(), infra.Water(Sources(), base, [], None),
                                                         None, '0,0', bounds, graded)
        meta, primitives = read_glb(raw)

        def heights(name, reach=3):  # near the middle of the square, relative to the old ground
            p = np.concatenate([q['POSITION'] for n, q in zip(names, primitives) if n.split('#')[0] == name])
            return p[(np.abs(p[:, 0]) < reach) & (np.abs(p[:, 2]) < reach), 1]

        np.testing.assert_allclose(heights('asphalt'), -6, atol=0.05)
        top = heights('asphalt~deck', 7)  # the deck is wider than the patch of road below
        self.assertGreater(float(top.min()), -6 + grading.CLEARANCE['road'] - 0.05)
        self.assertEqual(report['decks'], 1)
        # the road's painted lines lie just above it, down in the cutting, and never on the bridge
        painted = np.concatenate([q['POSITION'] for q in read_glb(marks)[1]])
        in_cutting = (np.abs(painted[:, 2]) < 1) & (np.abs(painted[:, 0]) > 15) & (np.abs(painted[:, 0]) < 50)
        self.assertTrue(in_cutting.any())
        np.testing.assert_allclose(painted[in_cutting, 1], -6 + infra.MARK_Z, atol=0.05)
        on_bridge = (np.abs(painted[:, 0]) < 1) & (np.abs(painted[:, 2]) > 15) & (np.abs(painted[:, 2]) < 38)
        self.assertFalse(on_bridge.any())


def street(x=50.0, width=6.0, pavement=True, cls='residential', y0=-20.0, y1=120.0):
    return {'kind': 'road', 'line': np.array([[x, y0], [x, y1]]), 'width': width, 'pavement': pavement,
            'bridge': False, 'level': 0, 'cls': cls}


class Kerbs(unittest.TestCase):
    """Like the LAG streets: a pavement stands a kerb above the road and falls back to the ground behind it."""
    def test_pavement_steps_up_at_the_road_edge_and_back_down_at_its_back(self):
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), infra.paint_geometry([street()]), [])
        p = vertices(parts, 'pavement')
        lift = p[:, 2] - slope(p[:, 0], p[:, 1])
        at_road = np.isclose(np.abs(p[:, 0] - 50), 3, atol=0.01)
        at_back = np.isclose(np.abs(p[:, 0] - 50), 3 + infra.PAVEMENT_W, atol=0.01)
        self.assertTrue(at_road.any() and at_back.any())
        np.testing.assert_allclose(lift[at_road], infra.KERB, atol=2e-3)
        np.testing.assert_allclose(lift[at_back], 0, atol=2e-3)
        np.testing.assert_allclose(below({'g': parts['grass']}), 0, atol=2e-3)  # the ground behind is untouched
        np.testing.assert_allclose(below({'a': parts['asphalt']}), 0, atol=2e-3)

    def test_a_kerb_face_closes_the_step_and_faces_the_road(self):
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), infra.paint_geometry([street()]), [])
        p, n, _, index = parts[infra.KERB_MATERIAL]
        lift = p[:, 2] - slope(p[:, 0], p[:, 1])
        np.testing.assert_allclose(np.abs(p[:, 0] - 50), 3, atol=0.01)  # only along the road edges
        self.assertAlmostEqual(lift.min(), 0, delta=2e-3)
        self.assertAlmostEqual(lift.max(), infra.KERB, delta=2e-3)
        tri = p[index.reshape(-1, 3)]
        facing = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 0]
        towards_road = np.sign(50 - tri[:, :, 0].mean(axis=1))
        self.assertTrue((np.sign(facing) == towards_road).all())
        # the face spans the whole kerb line inside the region, on both sides
        for side in (47, 53):
            y = p[np.isclose(p[:, 0], side, atol=0.01), 1]
            self.assertAlmostEqual(y.min(), 0, delta=0.01)
            self.assertAlmostEqual(y.max(), 100, delta=0.01)

    def test_a_road_without_a_pavement_has_no_kerb(self):
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), infra.paint_geometry([street(pavement=False)]), [])
        self.assertNotIn(infra.KERB_MATERIAL, parts)
        np.testing.assert_allclose(below(parts), 0, atol=2e-3)

    def test_rails_in_the_road_stay_level_with_it(self):
        tram = {'kind': 'tram', 'line': np.array([[50.0, -20], [50, 120]]), 'width': 4.8, 'pavement': False,
                'bridge': False, 'level': 0, 'cls': 'tram'}
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), infra.paint_geometry([street(width=10), tram]), [])
        np.testing.assert_allclose(below({'r': parts['rail']}), 0, atol=2e-3)

    def test_kerbs_meet_across_a_region_edge(self):
        road = [{**street(), 'line': np.array([[-50.0, 50], [250, 50]])}]
        def edge(x0):
            parts, _ = infra.build_region(*grid(x0, 0, x0 + 100, 100), infra.paint_geometry(road), [])
            p = np.concatenate([parts[k][0] for k in ('pavement', 'grass', 'asphalt')])
            p = p[np.abs(p[:, 0] - 100) < 1e-6]
            return np.unique(np.round(p, 3), axis=0)
        np.testing.assert_allclose(edge(0), edge(100), atol=2e-3)


class Frontage(unittest.TestCase):
    """City streets are paved up to the buildings, as in Castlefield, but never over water."""
    def test_city_streets_are_paved_up_to_the_buildings(self):
        building = shapely.box(60, 0, 80, 100)  # its front is 7 m back from the road edge
        paint = infra.paint_geometry([street()], [building])
        self.assertTrue(paint['frontage'].buffer(0.01).contains(shapely.box(53, 0, 60, 100)))
        self.assertFalse(paint['frontage'].contains(shapely.Point(40, 50)))  # no building on the other side

    def test_a_building_far_back_keeps_its_green(self):
        paint = infra.paint_geometry([street()], [shapely.box(80, 0, 100, 100)])  # 27 m back
        self.assertNotIn('frontage', paint)  # empty categories are left out

    def test_a_canal_between_street_and_buildings_stays_water(self):
        cut = {'polygon': shapely.box(56, -50, 62, 150), 'kind': 'canal', 'level': None}
        paint = infra.paint_geometry([street()], [shapely.box(65, 0, 90, 100)])
        parts, water = infra.build_region(*grid(0, 0, 100, 100), paint, [cut])
        self.assertGreater(len(water), 0)
        flat = water.reshape(-1, 3)
        self.assertTrue(((flat[:, 0] > 55.9) & (flat[:, 0] < 62.1)).all())
        self.assertAlmostEqual(below({'b': parts['bed']}).min(), -(infra.FREEBOARD + 1.5), delta=0.02)

    def test_a_frontage_street_gets_its_kerb(self):
        paint = infra.paint_geometry([street(pavement=False)], [shapely.box(60, 0, 80, 100)])
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), paint, [])
        p = parts[infra.KERB_MATERIAL][0]
        np.testing.assert_allclose(p[:, 0], 53, atol=0.01)  # the building side only

    def test_water_at_the_road_edge_is_never_lifted_into_a_kerb(self):
        cut = {'polygon': shapely.box(53, -50, 59, 150), 'kind': 'canal', 'level': None}
        paint = infra.paint_geometry([street(pavement=False)], [shapely.box(62, 0, 90, 100)])
        parts, _ = infra.build_region(*grid(0, 0, 100, 100), paint, [cut])
        self.assertNotIn(infra.KERB_MATERIAL, parts)


class GradedOrder(unittest.TestCase):
    """A graded square pins its edges to its ungraded neighbours, so it is built after them and again when they change."""
    def test_graded_squares_come_after_the_rest_in_their_order(self):
        self.assertEqual(infra.generation_order(['0,0', '5,5', '0,1', '6,6'], ['0,0', '0,1']), ['5,5', '6,6', '0,0', '0,1'])

    def test_a_graded_square_records_its_ungraded_neighbours(self):
        regions = {'-1,0': {'sha256': 'a'}, '0,-1': {'state': 'empty'}, '1,0': {'sha256': 'c'}}
        self.assertEqual(infra.pins('0,0', ['0,0', '1,0'], regions), {'-1,0': 'a', '0,-1': None, '0,1': None})

    def test_a_neighbour_rebuilt_since_makes_a_graded_square_due_again(self):
        regions = {'-1,0': {'sha256': 'a'}}
        record = {'state': 'generated', 'graded': 'g', 'pins': infra.pins('0,0', ['0,0'], regions)}
        self.assertTrue(infra.pinned_current(record, '0,0', ['0,0'], regions))
        regions['-1,0'] = {'sha256': 'b'}
        self.assertFalse(infra.pinned_current(record, '0,0', ['0,0'], regions))
        self.assertTrue(infra.pinned_current({'state': 'generated'}, '5,5', ['0,0'], regions))  # ungraded: no pins


class Markings(unittest.TestCase):
    def test_a_two_way_street_gets_a_dashed_centre_line(self):
        marks = infra.road_markings([street(width=7)], (0, 0, 100, 100))
        self.assertFalse(marks.is_empty)
        c = shapely.get_coordinates(marks)
        np.testing.assert_allclose(c[:, 0], 50, atol=infra.LINE_W / 2 + 1e-6)
        self.assertLess(marks.area, 100 * infra.LINE_W * 0.6)  # dashed, not solid
        self.assertGreater(marks.area, 100 * infra.LINE_W * 0.2)

    def test_narrow_lanes_and_paths_get_none(self):
        self.assertTrue(infra.road_markings([street(width=4.5)], (0, 0, 100, 100)).is_empty)
        self.assertTrue(infra.road_markings([{**street(width=8), 'kind': 'paved'}], (0, 0, 100, 100)).is_empty)

    def test_main_roads_also_get_edge_lines(self):
        marks = infra.road_markings([street(width=10, cls='primary')], (0, 0, 100, 100))
        x = shapely.get_coordinates(marks)[:, 0]
        self.assertTrue((np.abs(x - (50 - 5 + infra.EDGE_IN)) < 0.2).any())
        self.assertTrue((np.abs(x - (50 + 5 - infra.EDGE_IN)) < 0.2).any())

    def test_lines_stop_short_of_a_junction(self):
        cross = {**street(width=7), 'line': np.array([[-20.0, 50], [50, 50]])}
        main = [{**street(width=7), 'line': np.array([[50.0, -20], [50, 50]])},
                {**street(width=7), 'line': np.array([[50.0, 50], [50, 120]])}]
        marks = infra.road_markings(main + [cross], (0, 0, 100, 100))
        clear = shapely.Point(50, 50).buffer(3.5 + 1.0)
        self.assertFalse(marks.intersects(clear))
        # a road carrying on through a two-way join keeps its line
        through = infra.road_markings(main, (0, 0, 100, 100))
        self.assertTrue(through.intersects(shapely.box(49, 45, 51, 55)))

    def test_marks_are_cut_at_the_region_edge_and_follow_one_pattern_either_side(self):
        road = [{**street(width=7), 'line': np.array([[-200.0, 50], [400, 50]])}]
        left = infra.road_markings(road, (0, 0, 100, 100))
        right = infra.road_markings(road, (100, 0, 200, 100))
        whole = infra.road_markings(road, (0, 0, 200, 100))
        self.assertAlmostEqual(left.area + right.area, whole.area, places=4)
        self.assertLessEqual(shapely.bounds(left)[2], 100 + 1e-9)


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

    def test_pieces_say_which_tier_they_are_on(self):
        props = {'subtype': 'road', 'class': 'primary', 'level_rules': [{'value': 2, 'between': [0.5, 1.0]}]}
        pieces = infra.transport_pieces(props, np.array([[0.0, 0], [100, 0]]))
        self.assertEqual([(p['bridge'], p['level']) for p in pieces], [(False, 0), (True, 2)])

    def test_an_underpass_is_a_road_but_a_tunnel_is_not_drawn(self):
        line = np.array([[0.0, 0], [100, 0]])
        under = {'subtype': 'road', 'class': 'primary', 'level_rules': [{'value': -1}]}
        self.assertEqual([(p['kind'], p['bridge']) for p in infra.transport_pieces(under, line)], [('road', False)])
        tunnel = {**under, 'road_flags': [{'values': ['is_tunnel']}]}
        self.assertEqual(infra.transport_pieces(tunnel, line), [])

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
