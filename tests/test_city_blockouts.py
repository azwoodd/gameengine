from pathlib import Path
import sys
import unittest
import numpy as np
import shapely
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'geo_worker'))
from city_blockouts import Terrain, merge, copied
import json, tempfile
from common import MeshBuilder, MaterialTable
from sources import Feature
from buildings import plan, blockout_mesh
from glb import read_glb


class CopyMarker(unittest.TestCase):
    """--regrade never copies, so it must still find a finished copy of the named source."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.source, self.world = Path(self.tmp.name) / 'county', Path(self.tmp.name) / 'copy'
        (self.source / 'store').mkdir(parents=True)
        (self.world / 'store/revisions').mkdir(parents=True)
        (self.world / 'store/revisions/abc').write_text('{}')
        (self.source / 'store/active').write_text('abc\n')
    def tearDown(self): self.tmp.cleanup()
    def mark(self, **info):
        (self.world / 'URBAN_COPY.json').write_text(json.dumps(
            {'source': str(self.source.resolve()), 'baseline': 'abc', 'complete': True, **info}))

    def test_a_finished_copy_of_the_named_source_is_accepted(self):
        self.mark()
        self.assertEqual(copied(self.source, self.world)['baseline'], 'abc')

    def test_no_marker_unfinished_copy_other_source_or_same_folder_are_refused(self):
        with self.assertRaises(ValueError): copied(self.source, self.world)
        self.mark(complete=False)
        with self.assertRaises(ValueError): copied(self.source, self.world)
        self.mark(source=str(Path(self.tmp.name) / 'elsewhere'))
        with self.assertRaises(ValueError): copied(self.source, self.world)
        self.mark(baseline='missing')
        with self.assertRaises(ValueError): copied(self.source, self.world)
        with self.assertRaises(ValueError): copied(self.world, self.world)

    def test_a_source_that_moved_on_since_the_copy_is_refused(self):
        self.mark()
        (self.source / 'store/active').write_text('def\n')
        with self.assertRaises(ValueError): copied(self.source, self.world)


class Blockouts(unittest.TestCase):
    def test_group_preserves_separate_footprints_and_height(self):
        mt=MaterialTable()
        terrain=Terrain(lambda x,y: np.full(np.shape(x),10.))
        group=MeshBuilder(mt,[125,125,0])
        count=0
        for x,height in [(10,6),(40,15)]:
            f=Feature('test',str(x),'building',shapely.box(x,10,x+10,20),{'height':height})
            b=plan(f,terrain,None)
            part=blockout_mesh(b,mt,[x,10,0])
            count += part.parts['concrete'][4]
            merge(group,part,'concrete')
        raw,_=group.glb()
        _,primitives=read_glb(raw)
        p=primitives[0]['POSITION'][:,[0,2,1]]*[1,-1,1]+[125,125,0]
        self.assertEqual(len(p),count)
        self.assertAlmostEqual(p[:,2].max(),25)
        self.assertEqual((p[:,0].min(),p[:,0].max()),(10,50))
        self.assertFalse(((p[:,0]>20)&(p[:,0]<40)).any())

    def test_missing_terrain_refuses_fabricated_foundation(self):
        terrain=Terrain(lambda x,y: np.full(np.shape(x),np.nan))
        with self.assertRaises(ValueError): terrain.bilinear(np.array([1]),np.array([2]))

    def test_dense_blocks_split_into_parts_within_the_mesh_limit(self):
        mt=MaterialTable()
        group=MeshBuilder(mt,[0,0,0])
        terrain=Terrain(lambda x,y: np.full(np.shape(x),10.))
        ring=shapely.Point(50,50).buffer(30,quad_segs=500)  # about 2000 corners: 14k vertices each
        part=blockout_mesh(plan(Feature('test','r','building',ring,{'height':9}),terrain,None),mt,[0,0,0])
        for _ in range(8): merge(group,part,'concrete')
        self.assertGreater(len(group.parts),1)
        self.assertTrue(all(p[4]<=65536 for p in group.parts.values()))
        self.assertEqual(sum(p[4] for p in group.parts.values()),8*part.parts['concrete'][4])


if __name__=='__main__': unittest.main()
