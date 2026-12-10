from pathlib import Path
import sys
import unittest
import numpy as np
import shapely
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'geo_worker'))
from channels import Channel, mesh_cell, partition_cell


class ChannelTests(unittest.TestCase):
    def test_narrow_channel_survives_coarse_grid(self):
        channel = Channel(shapely.box(10,-10,16,60))
        a = mesh_cell(shapely.box(0,0,25,25), [channel], lambda x,y: x*0+10)
        self.assertGreater(len(a['bed']),0)
        self.assertAlmostEqual(a['bed'][:,:,2].min(),8.2)
        self.assertAlmostEqual(a['water'][:,:,2].min(),9.7)
        self.assertAlmostEqual(a['ground'][:,:,2].min(),10)

    def test_adjacent_cells_match_and_river_keeps_longitudinal_fall(self):
        channel = Channel(shapely.box(10,-10,16,60))
        results = [mesh_cell(shapely.box(0,y,25,y+25), [channel], lambda x,y: 10-y*.01) for y in (0,25)]
        def edge(result):
            p=np.concatenate([result[k].reshape(-1,3) for k in ('ground','bank','bed')])
            return np.unique(np.round(p[np.abs(p[:,1]-25)<1e-8],7),axis=0)
        np.testing.assert_array_equal(edge(results[0]),edge(results[1]))
        self.assertGreater(results[0]['water'][:,:,2].max(),results[1]['water'][:,:,2].min())

    def test_island_remains_dry_and_footprint_is_complete(self):
        water=shapely.Polygon([(0,0),(30,0),(30,30),(0,30)],holes=[[(10,10),(20,10),(20,20),(10,20)]])
        c=Channel(water)
        pieces=partition_cell(shapely.box(0,0,30,30),[c])
        ground=next(g for kind,g,_ in pieces if kind=='ground')
        self.assertEqual(ground.area,100)
        self.assertAlmostEqual(sum(g.area for _,g,_ in pieces),900)

    def test_overlap_and_unsuitable_width_refused(self):
        with self.assertRaises(ValueError): Channel(shapely.box(0,0,1,10))
        c=Channel(shapely.box(0,0,10,10))
        with self.assertRaises(ValueError): partition_cell(shapely.box(0,0,25,25),[c,c])


if __name__=='__main__': unittest.main()
