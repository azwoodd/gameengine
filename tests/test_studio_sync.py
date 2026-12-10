import importlib.util
import json
import tempfile
import unittest
import uuid
from pathlib import Path

# Load the pure protocol module without importing the bpy-dependent addon package.
spec = importlib.util.spec_from_file_location("studio_sync", Path(__file__).resolve().parents[1] / "blender_addon" / "services" / "studio_sync.py")
studio_sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(studio_sync)
read_selection = studio_sync.read_selection

class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = self.root / 'store'
        self.store.mkdir()
        self.packet = dict(version=1, world=str(uuid.uuid4()), revision='a'*64,
                           placement=str(uuid.uuid4()), asset=str(uuid.uuid4()))
        (self.root/'world.json').write_text(json.dumps({'id':self.packet['world']}),encoding='utf-8')
        (self.store/'active').write_text('a'*64+'\n',encoding='utf-8')
        self.path = self.store/'studio_selection.json'
        self.write(self.packet)
    def write(self, packet):
        self.path.write_text(json.dumps(packet),encoding='utf-8')
    def test_valid(self):
        self.assertEqual(read_selection(self.root),self.packet)
    def test_stale(self):
        (self.store/'active').write_text('b'*64)
        with self.assertRaisesRegex(ValueError,'stale'):
            read_selection(self.root)
    def test_world(self):
        self.write(dict(self.packet,world=str(uuid.uuid4())))
        with self.assertRaisesRegex(ValueError,'different world'):
            read_selection(self.root)
    def test_unknown_fields(self):
        self.write(dict(self.packet,path='arbitrary'))
        with self.assertRaises(ValueError):
            read_selection(self.root)
    def test_bad_id(self):
        self.write(dict(self.packet,placement='../file'))
        with self.assertRaises(ValueError):
            read_selection(self.root)
    def test_bad_digest(self):
        self.write(dict(self.packet,revision='invalid'))
        with self.assertRaises(ValueError):
            read_selection(self.root)
    def test_oversize(self):
        self.path.write_bytes(b'x'*4097)
        with self.assertRaisesRegex(ValueError,'size limit'):
            read_selection(self.root)
    def test_bad_version(self):
        self.write(dict(self.packet,version=True))
        with self.assertRaises(ValueError):
            read_selection(self.root)
    def test_group(self):
        entries=[{k:self.packet[k] for k in ('placement','asset')},
                 dict(placement=str(uuid.uuid4()),asset=str(uuid.uuid4()))]
        group=dict(version=2,world=self.packet['world'],revision=self.packet['revision'],placements=entries)
        self.write(group)
        self.assertEqual([p['placement'] for p in studio_sync.read_selections(self.root)], [e['placement'] for e in entries])
        with self.assertRaisesRegex(ValueError,'one object'):
            read_selection(self.root)  # legacy single-object consumer must never silently drop members
        for bad in ([],entries*2,entries+[dict(entries[0],placement='../x')],entries+[dict(entries[0],extra=True)]):
            self.write(dict(group,placements=bad))
            with self.assertRaises(ValueError): studio_sync.read_selections(self.root)
if __name__=='__main__':
    unittest.main()
