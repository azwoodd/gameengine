"""Pure protocol/adapter tests; no bpy, GPU or MCP SDK required."""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

pkg = types.ModuleType('_bm_studio_test')
pkg.__path__ = [str(ROOT / 'blender_addon' / 'services')]
sys.modules[pkg.__name__] = pkg
sessions = load('_bm_studio_test.studio_sessions', ROOT / 'blender_addon/services/studio_sessions.py')
bridge = load('_bm_mcp_test', ROOT / 'tools/studio_mcp/bridge.py')

class WorldFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / 'store'
        self.store.mkdir()
        self.packet = dict(version=1, world=str(uuid.uuid4()), revision='a'*64,
                           placement=str(uuid.uuid4()), asset=str(uuid.uuid4()))
        (self.root/'world.json').write_text(json.dumps({'id': self.packet['world']}))
        (self.store/'active').write_text('a'*64+'\n')

class SessionTests(WorldFixture):
    def setUp(self):
        super().setUp()
        self.session = sessions.create_directory(self.root)
        self.edit = self.session/'edit.blend'
        self.matrix = [[int(i == j) for j in range(4)] for i in range(4)]
        self.doc = sessions.write_descriptor(self.session, self.packet, self.matrix, 'c'*64)
        self.edit.touch()
    def rewrite(self):
        (self.session/'session.json').write_text(json.dumps(self.doc))
    def test_valid(self):
        self.assertEqual(sessions.load_descriptor(self.root, self.edit), self.doc)
    def test_unique_session(self):
        self.assertNotEqual(sessions.create_directory(self.root), self.session)
    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            sessions.write_descriptor(self.session, self.packet, self.matrix, 'c'*64)
    def test_stale(self):
        (self.store/'active').write_text('b'*64)
        with self.assertRaisesRegex(ValueError, 'stale'):
            sessions.load_descriptor(self.root, self.edit)
    def test_wrong_world(self):
        self.doc['selection']['world'] = str(uuid.uuid4()); self.rewrite()
        with self.assertRaisesRegex(ValueError, 'different world'):
            sessions.load_descriptor(self.root, self.edit)
    def test_outside(self):
        with self.assertRaisesRegex(ValueError, 'Choose edit.blend'):
            sessions.load_descriptor(self.root, self.root/'edit.blend')
    def test_nonfinite_transform(self):
        self.doc['source_matrix'][0][0] = float('nan'); self.rewrite()
        with self.assertRaisesRegex(ValueError, 'transform'):
            sessions.load_descriptor(self.root, self.edit)
    def test_invalid_fingerprint(self):
        self.doc['source_fingerprint'] = 'bad'; self.rewrite()
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            sessions.load_descriptor(self.root, self.edit)
    def test_missing_edit(self):
        self.edit.unlink()
        with self.assertRaisesRegex(ValueError, 'Save'):
            sessions.load_descriptor(self.root, self.edit)

class MCPBackendTests(WorldFixture):
    def setUp(self):
        super().setUp()
        exe = self.root/'bobbin_catalogue'
        exe.touch()
        self.b = bridge.WorldBridge(self.root, exe)
    def fake_result(self, revision='a'*64, change=False):
        def run(args, **kwargs):
            self.assertEqual(args[0], str(self.b.catalogue))
            self.assertEqual(args[1], str(self.b.store))
            self.assertFalse(kwargs['shell'])
            self.assertEqual(kwargs['timeout'], 30)
            kwargs['stdout'].write(json.dumps({'ok': True, 'revision': revision,
                'entries': [{'id': self.packet['placement']}]}).encode())
            if change:
                (self.store/'active').write_text('b'*64)
            return types.SimpleNamespace(returncode=0)
        return run
    def test_no_runtime(self):
        result = self.b.status()
        self.assertIsNone(result['runtime_status'])
        self.assertTrue(result['runtime_status_stale'])
    def test_matching_runtime(self):
        (self.store/'runtime_status.json').write_text(json.dumps({'active_revision': 'a'*64}))
        self.assertTrue(self.b.status()['revision_matches'])
    def test_invalid_query(self):
        for kind, query, limit in [('shell', '', 1), ('assets', 'x'*257, 1), ('assets', '', 101), ('assets', '', True)]:
            with self.assertRaises(ValueError): self.b.search(kind, query, limit)
    def test_read_only_entity(self):
        with patch.object(bridge.subprocess, 'run', side_effect=self.fake_result()):
            self.assertEqual(self.b.entity(self.packet['placement'])['placement']['id'], self.packet['placement'])
    def test_revision_changed(self):
        with patch.object(bridge.subprocess, 'run', side_effect=self.fake_result(change=True)):
            with self.assertRaisesRegex(RuntimeError, 'Revision changed'):
                self.b.search('assets')
        self.assertFalse(self.b.lock.locked())
    def test_busy(self):
        self.b.lock.acquire()
        try:
            with self.assertRaisesRegex(RuntimeError, 'busy'): self.b.search('assets')
        finally:
            self.b.lock.release()
    def test_invalid_id(self):
        with self.assertRaises(ValueError): self.b.entity('../world.json')

if __name__ == '__main__':
    unittest.main()
