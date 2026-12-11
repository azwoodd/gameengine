import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
import grading


def level_ground(z=0.0):
    return lambda p: np.full(len(p), float(z))


def road(points, bridge=False, level=None, kind='road'):
    return {'line': np.array(points, dtype=float), 'kind': kind, 'bridge': bridge,
            'level': (1 if bridge else 0) if level is None else level}


def steepest(xy, z):
    return float((np.abs(np.diff(z)) / np.linalg.norm(np.diff(xy, axis=0), axis=1)).max())


def at(result, x=None, y=None):
    xy, z = result
    axis = 0 if x is not None else 1
    order = np.argsort(xy[:, axis])
    return float(np.interp(x if x is not None else y, xy[order, axis], z[order]))


class Profiles(unittest.TestCase):
    def test_sampled_crossing_is_not_a_junction_between_levels(self):
        # Both densified lines contain exactly (150, 0); they do not connect.
        lines = [road([[0, 0], [300, 0]], True), road([[150, -48], [150, 48]])]
        out = grading.solve(lines, level_ground(0))
        self.assertGreaterEqual(at(out[0], x=150), grading.CLEARANCE['road'] + 0.7 - 0.01)
        np.testing.assert_allclose(out[1][1], 0, atol=0.01)

    def test_clearance_is_to_underside_not_top_of_deck(self):
        out = grading.solve([road([[0, 0], [300, 0]], True),
                             road([[150, -49], [150, 49]])], level_ground(0))
        self.assertGreaterEqual(at(out[0], x=150) - 0.7, grading.CLEARANCE['road'] - 0.01)

    def test_a_bridge_in_pieces_runs_straight_between_its_real_ends(self):
        ground = lambda p: np.where(p[:, 0] <= 0, 10.0, np.where(p[:, 0] >= 100, 14.0, 0.0))
        lines = [road([[-30, 0], [0, 0]]), road([[0, 0], [50, 0]], True), road([[50, 0], [100, 0]], True),
                 road([[100, 0], [130, 0]])]
        out = grading.solve(lines, ground)
        for k in (1, 2):
            xy, z = out[k]
            np.testing.assert_allclose(z, 10 + 4 * xy[:, 0] / 100, atol=0.05)

    def test_a_flyover_clears_the_road_under_it_and_ramps_back_down(self):
        lines = [road([[-100, 0], [0, 0]]), road([[0, 0], [300, 0]], True), road([[300, 0], [400, 0]]),
                 road([[150, -50], [150, 50]])]
        out = grading.solve(lines, level_ground(5))
        self.assertGreaterEqual(at(out[1], x=150), 5 + grading.CLEARANCE['road'] - 0.01)
        self.assertLessEqual(steepest(*out[1]), grading.BRIDGE_GRADIENT['road'] + 1e-3)
        np.testing.assert_allclose([out[1][1][0], out[1][1][-1]], 5, atol=0.01)
        np.testing.assert_allclose(out[3][1], 5, atol=0.01)  # the road underneath stays on the ground

    def test_a_higher_level_clears_the_deck_below_it(self):
        lines = [road([[-100, 0], [0, 0]]), road([[0, 0], [400, 0]], True, 1), road([[400, 0], [500, 0]]),
                 road([[200, -300], [200, -250]]), road([[200, -250], [200, 250]], True, 2),
                 road([[200, 250], [200, 300]]), road([[100, -20], [300, -20]])]
        out = grading.solve(lines, level_ground(0))
        self.assertGreaterEqual(at(out[4], y=0) - at(out[1], x=200), grading.CLEARANCE['road'] - 0.01)

    def test_a_spike_in_the_terrain_does_not_become_a_wall_in_the_road(self):
        ground = lambda p: np.where(np.abs(p[:, 0] - 60) < 4, -4.0, 0.0)
        xy, z = grading.solve([road([[0, 0], [120, 0]])], ground)[0]
        self.assertLessEqual(steepest(xy, z), grading.GROUND_GRADIENT['road'] + 1e-3)
        self.assertAlmostEqual(float(z[0]), 0.0, delta=0.01)

    def test_a_real_slope_is_left_alone(self):
        xy, z = grading.solve([road([[0, 0], [120, 0]])], lambda p: 0.05 * p[:, 0])[0]
        np.testing.assert_allclose(z, 0.05 * xy[:, 0], atol=1e-6)

    def test_footpaths_follow_the_ground_however_steep(self):
        ground = lambda p: np.where(p[:, 0] > 60, 5.0, 0.0)
        xy, z = grading.solve([road([[0, 0], [120, 0]], kind='paved')], ground)[0]
        np.testing.assert_allclose(z, ground(xy), atol=1e-6)

    def test_steps_joining_a_bridge_halfway_do_not_pull_it_down(self):
        ground = lambda p: np.where((p[:, 0] <= 0) | (p[:, 0] >= 96), 8.0, 0.0)
        lines = [road([[-30, 0], [0, 0]]), road([[0, 0], [48, 0]], True), road([[48, 0], [96, 0]], True),
                 road([[96, 0], [130, 0]]), road([[48, 0], [48, 20]], kind='paved')]
        out = grading.solve(lines, ground)
        for k in (1, 2):
            np.testing.assert_allclose(out[k][1], 8, atol=0.05)

    def test_bumps_under_a_bridge_do_not_become_steps_in_the_deck(self):
        ground = lambda p: np.where((p[:, 0] > 100) & (p[:, 0] < 130), 4.0, 0.0)
        lines = [road([[-30, 0], [0, 0]]), road([[0, 0], [240, 0]], True), road([[240, 0], [270, 0]])]
        xy, z = grading.solve(lines, ground)[1]
        self.assertLessEqual(steepest(xy, z), grading.BRIDGE_GRADIENT['road'] + 1e-3)
        self.assertGreaterEqual(float((z - ground(xy)).min()), -0.01)

    def test_a_bridge_with_unmapped_ends_sits_on_the_ground_without_steps(self):
        ground = lambda p: 2.0 * np.sin(p[:, 0] / 3)
        xy, z = grading.solve([road([[0, 0], [60, 0]], True)], ground)[0]
        self.assertLessEqual(steepest(xy, z), grading.BRIDGE_GRADIENT['road'] + 1e-3)
        self.assertLess(float(np.abs(z).max()), 3.0)

    def test_a_short_bridge_between_very_different_levels_gets_ramps(self):
        ground = lambda p: np.where(p[:, 0] >= 212, 7.0, 0.0)
        lines = [road([[0, 0], [200, 0]]), road([[200, 0], [212, 0]], True), road([[212, 0], [400, 0]])]
        out = grading.solve(lines, ground)
        for xy, z in out:
            self.assertLessEqual(steepest(xy, z), grading.GROUND_GRADIENT['road'] + 1e-3)
        self.assertAlmostEqual(float(out[0][1][-1]), float(out[1][1][0]), places=6)

    def test_lines_meeting_at_a_junction_agree(self):
        ground = lambda p: 3 * np.sin(p[:, 0] / 4) + p[:, 1] * 0.02
        lines = [road([[0, 0], [50, 0]]), road([[50, 0], [100, 0]]), road([[50, 0], [50, 60]])]
        out = grading.solve(lines, ground)
        self.assertEqual(len({round(float(out[0][1][-1]), 6), round(float(out[1][1][0]), 6),
                              round(float(out[2][1][0]), 6)}), 1)


class Terrain(unittest.TestCase):
    def test_tiles_are_read_from_their_archives_into_local_metres(self):
        import rasterio
        from rasterio.transform import from_origin
        row, col = np.mgrid[0:10, 0:10]
        heights = ((9 - row) * 100 + col).astype('float32')  # file rows run north to south
        heights[0, 9] = -9999
        with tempfile.TemporaryDirectory() as folder:
            tif = Path(folder) / 't.tif'
            with rasterio.open(tif, 'w', driver='GTiff', width=10, height=10, count=1, dtype='float32',
                               crs='EPSG:27700', transform=from_origin(1000, 2010, 1, 1), nodata=-9999) as ds:
                ds.write(heights, 1)
            with zipfile.ZipFile(Path(folder) / 'tile.zip', 'w') as z: z.write(tif, 't.tif')
            dtm = grading.Dtm(folder, (1000, 2000), 5.0)
            got = dtm.height([[0.5, 0.5], [9.5, 0.5], [0.5, 9.5], [4.0, 0.5], [9.5, 9.5], [50.0, 50.0]])
        np.testing.assert_allclose(got[:4], [-5, 4, 895, -1.5], atol=1e-4)
        self.assertTrue(np.isnan(got[4:]).all())  # a hole in the survey, and outside it

    def test_an_archive_naming_its_tile_outside_a_plain_path_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('../t.tif', 'a!b.tif', '/t.tif', 'C:/t.tif', 'x/../../t.tif'):
                with zipfile.ZipFile(Path(folder) / 'tile.zip', 'w') as z: z.writestr(name, b'not a tif')
                with self.assertRaises(ValueError, msg=name): grading.Dtm(folder, (0, 0), 0.0)


class Surface(unittest.TestCase):
    def test_a_road_is_level_across_and_the_ground_returns_beside_it(self):
        heights = np.tile(np.arange(60, dtype=np.float32)[:, None] * 0.5, (1, 60))  # climbs 1 in 2 northwards
        out = grading.flatten(grading.Raster(0, 0, heights), np.array([[[0, 30, 15.0], [60, 30, 15.0]]]), [4.0])
        np.testing.assert_allclose(out.sample([[30, 26.5], [30, 30], [30, 33.5]]), 15.0, atol=0.01)
        np.testing.assert_allclose(out.sample([[30, 5.5], [30, 50.5]]), [2.5, 25.0], atol=1e-4)

    def test_a_road_keeps_its_own_level_beside_a_higher_one(self):
        flat = grading.Raster(0, 0, np.zeros((60, 60), np.float32))
        ways = np.array([[[0, 30, 0.0], [60, 30, 0.0]], [[0, 40, 6.0], [60, 40, 6.0]]])
        out = grading.flatten(flat, ways, [4.0, 4.0])
        np.testing.assert_allclose(out.sample([[30, 30], [30, 32.5], [30, 40], [30, 42.5]]), [0, 0, 6, 6], atol=0.01)

    def test_a_cut_only_line_never_raises_the_ground(self):
        heights = np.zeros((60, 60), np.float32)
        heights[:, 30:] = -6
        out = grading.flatten(grading.Raster(0, 0, heights), np.array([[[0, 30, 1.0], [60, 30, 1.0]]]), [4.0],
                              cut_only=True)
        np.testing.assert_allclose(out.values, heights)

    def test_graded_ground_meets_the_old_ground_at_the_edge_of_the_graded_area(self):
        terrain = grading.Raster(0, 0, np.full((200, 200), 10.0, np.float32))
        ground = grading.Ground(terrain, lambda p: np.zeros(len(p)), shapely.box(0, 0, 200, 200))
        got = ground(np.array([[0.0, 100], [100, 100], [grading.FADE / 2, 100], [250, 100]]))
        np.testing.assert_allclose(got, [0, 10, 5, 0], atol=1e-6)

    def test_flat_ground_stays_coarse_and_a_cutting_is_followed(self):
        height = lambda p: np.where(np.abs(p[:, 0] - 50) < 8, -4.0, 0.0)
        tris = grading.refine((0, 0, 100, 100), height)
        self.assertEqual(int((tris[:, :, 0].min(axis=1) >= 75).sum()), 8)  # four 25 m squares, two triangles each
        self.assertGreater(len(tris), 200)
        np.testing.assert_allclose(tris[:, :, 2].ravel(), height(tris[:, :, :2].reshape(-1, 2)), atol=1e-9)
        a, b = tris[:, 1, :2] - tris[:, 0, :2], tris[:, 2, :2] - tris[:, 0, :2]
        area = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
        self.assertTrue((area > 0).all())
        self.assertAlmostEqual(float(area.sum()), 10000.0, places=6)

    def test_squares_with_no_old_ground_are_left_to_the_authored_model(self):
        height = lambda p: np.where((p[:, 0] < 50) & (p[:, 1] < 50), np.nan, 1.0)
        tris = grading.refine((0, 0, 100, 100), height)
        a, b = tris[:, 1, :2] - tris[:, 0, :2], tris[:, 2, :2] - tris[:, 0, :2]
        self.assertAlmostEqual(float((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / 2), 7500.0, places=6)


class Terrain2:
    """A stand-in for the survey: heights from a function."""
    def __init__(self, f): self.f = f
    def height(self, p): return self.f(np.asarray(p, dtype=float).reshape(-1, 2))
    def window(self, box):
        x0, y0 = int(np.floor(box[0])), int(np.floor(box[1]))
        gx, gy = np.meshgrid(np.arange(x0, int(np.ceil(box[2]))) + 0.5, np.arange(y0, int(np.ceil(box[3]))) + 0.5)
        return grading.Raster(x0, y0, self.f(np.column_stack([gx.ravel(), gy.ravel()])).reshape(gx.shape).astype(np.float32))


def piece(points, bridge=False, width=7.0):
    return {**road(points, bridge), 'width': width, 'pavement': False}


class Together(unittest.TestCase):
    squares = {'0,0': (0, 0, 200, 200), '1,0': (200, 0, 400, 200)}

    def make(self, f, pieces):
        return grading.Grading(Terrain2(f), lambda p: np.zeros(len(p)), self.squares, pieces)

    def test_curved_bridge_has_identical_full_width_ports_across_tiles(self):
        g = self.make(lambda p: np.zeros(len(p)),
                      [piece([[50, 70], [200, 100], [350, 170]], True)])
        (left,), (right,) = g.decks(self.squares['0,0']), g.decks(self.squares['1,0'])
        for side in (-1, 1):
            a = left[1][-1] + side * left[0]['deck_offsets'][-1] * 3.5
            b = right[1][0] + side * right[0]['deck_offsets'][0] * 3.5
            np.testing.assert_allclose(a, b, atol=1e-8)

    def test_a_flyover_is_cut_at_a_square_edge_at_the_same_height_on_both_sides(self):
        g = self.make(lambda p: np.zeros(len(p)), [piece([[40, 100], [60, 100]]), piece([[60, 100], [340, 100]], True),
                                                   piece([[340, 100], [380, 100]]), piece([[200, 60], [200, 140]])])
        (left,), (right,) = g.decks(self.squares['0,0']), g.decks(self.squares['1,0'])
        self.assertAlmostEqual(float(left[1][-1, 0]), 200.0, places=6)
        self.assertAlmostEqual(float(right[1][0, 0]), 200.0, places=6)
        self.assertAlmostEqual(float(left[2][-1]), float(right[2][0]), places=6)
        self.assertGreaterEqual(float(left[2][-1]), grading.CLEARANCE['road'] - 0.01)

    def test_height_anywhere_is_graded_inside_the_squares_and_unchanged_outside(self):
        g = self.make(lambda p: np.full(len(p), 7.0), [])
        np.testing.assert_allclose(g.height(np.array([[100.0, 100], [300, 100], [500, 100]])), [7, 7, 0], atol=1e-6)

    def test_a_cutting_in_the_survey_is_kept_and_the_road_lies_level_in_it(self):
        dip = lambda p: np.where(np.abs(p[:, 1] - 100) < 12, -6.0, 0.0)
        g = self.make(dip, [piece([[20, 100], [180, 100]])])
        height, _ = g.surfaces(self.squares['0,0'])
        np.testing.assert_allclose(height(np.array([[100.0, 97], [100, 100], [100, 103], [100, 140]])), [-6, -6, -6, 0], atol=0.01)

    def test_a_deck_lower_than_the_terrain_cuts_the_ground_down_to_clear_it(self):
        mound = lambda p: np.where((np.abs(p[:, 0] - 108) < 5), 3.0, 0.0)
        g = self.make(mound, [piece([[20, 100], [100, 100]]), piece([[100, 100], [140, 100]], True),
                              piece([[140, 100], [180, 100]])])
        height, _ = g.surfaces(self.squares['0,0'])
        (deck,) = g.decks(self.squares['0,0'])
        along = np.interp(108, deck[1][:, 0], deck[2])
        self.assertLessEqual(float(height(np.array([[108.0, 100]]))[0]), along - 0.05)


if __name__ == '__main__':
    unittest.main()
