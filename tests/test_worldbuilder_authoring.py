"""V1.2 WorldBuilder Blender-first authoring rules (pure Python, no Blender): blank world projects, water
bodies from flat sheets, vehicle definition staging/validation, and the runtime forms used for deltas.
Also checks the dev test world's graded terrain against its roads (no terrain above a road surface)."""
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "blender_addon"
sys.path.insert(0, str(ROOT / "tools" / "assetc"))


def _load(names):
    pkg = types.ModuleType("wb_addon")
    pkg.__path__ = [str(ADDON)]
    sys.modules.setdefault("wb_addon", pkg)
    sub = types.ModuleType("wb_addon.services")
    sub.__path__ = [str(ADDON / "services")]
    sys.modules.setdefault("wb_addon.services", sub)
    out = {}
    for name in names:
        key = f"wb_addon.services.{name}"
        if key in sys.modules:
            out[name] = sys.modules[key]
            continue
        spec = importlib.util.spec_from_file_location(key, ADDON / "services" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        spec.loader.exec_module(module)
        out[name] = module
    return types.SimpleNamespace(**out)


S = _load(["common", "schema", "manifest", "authoring"])
A = S.authoring


def grid_sheet(nx, ny, step=1.0, z=0.0, hole=None):
    verts = [(i * step, j * step, z) for j in range(ny + 1) for i in range(nx + 1)]
    faces = []
    for j in range(ny):
        for i in range(nx):
            if hole and (i, j) in hole:
                continue
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    return verts, faces


class WorldProjectTests(unittest.TestCase):
    def test_new_world_valid_and_refuses_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "my world"
            doc = A.create_world_project(folder)
            self.assertTrue((folder / "store").is_dir() and (folder / "source" / "vehicles").is_dir())
            schema = json.loads((ROOT / "schemas" / "world.schema.json").read_text())
            self.assertEqual(sorted(doc), sorted(schema["required"]))
            self.assertEqual(S.schema.errors(doc, schema), [])
            self.assertTrue(S.common.valid_uuid(doc["id"]))
            with self.assertRaises(ValueError):
                A.create_world_project(folder)
            busy = Path(tmp) / "busy"
            busy.mkdir()
            (busy / "a.txt").write_text("x")
            with self.assertRaises(ValueError):
                A.create_world_project(busy)


class WaterTests(unittest.TestCase):
    def test_subdivided_sheet_gives_outline_corners(self):
        verts, faces = grid_sheet(4, 3, 2.5, z=1.25)
        rec, _ = A.water_record("8d8d0b2e-0f1c-4a3e-9d31-5c1f2b7a9e10", verts, faces, 1.5, exits=[(0, -1, 1.4)])
        self.assertEqual(len(rec["polygon_m"]), 4)  # collinear edge points removed
        self.assertAlmostEqual(abs(A.polygon_area(rec["polygon_m"])), 10.0 * 7.5)
        self.assertEqual(rec["surface_z_m"], 1.25)
        self.assertEqual(rec["bottom_z_m"], -0.25)
        runtime = A.compile_water(rec)
        self.assertEqual(runtime["exits_m"], [[0.0, 1.4, 1.0]])  # (x, z, -y)
        self.assertTrue(all(p[1] == -q[1] for p, q in zip(runtime["polygon_m"], rec["polygon_m"])))

    def test_rejections(self):
        verts, faces = grid_sheet(3, 3)
        tilted = [(x, y, 0.1 * x) for x, y, _ in verts]
        with self.assertRaisesRegex(ValueError, "not flat"):
            A.water_record("x", tilted, faces, 1.0)
        v2, f2 = grid_sheet(3, 3, hole={(1, 1)})
        with self.assertRaisesRegex(ValueError, "several boundary loops"):
            A.water_record("x", v2, f2, 1.0)
        cube_faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        cube = [(x, y, 0.0) for x in (0, 1) for y in (0, 1)] * 2
        with self.assertRaisesRegex(ValueError, "no open boundary"):
            A.boundary_loop(cube_faces)
        with self.assertRaisesRegex(ValueError, "depth"):
            A.water_record("x", verts, faces, 0.0)

    def test_compiler_accepts_record_and_matches_runtime_form(self):
        """The add-on's runtime form equals what tools/assetc/v3.py compiles from the same source record."""
        import v3
        verts, faces = grid_sheet(2, 2, 3.0, z=-0.3)
        rec, _ = A.water_record("8d8d0b2e-0f1c-4a3e-9d31-5c1f2b7a9e10", verts, faces, 1.7, exits=[(1, 7, 0.0)])
        self.assertEqual(v3.compile_feature("water", rec, ROOT), A.compile_water(rec))


class VehicleTests(unittest.TestCase):
    def test_stage_engine_definition_and_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.mkdir()
            rel, doc = A.stage_vehicle_definition("hatchback", source, ROOT)
            self.assertEqual(rel, "vehicles/hatchback.json")
            self.assertEqual((source / rel).read_bytes(), (ROOT / "data/vehicles/hatchback.json").read_bytes())
            rec = A.vehicle_record("0b8e4a1c-2f3d-4e5f-8a9b-1c2d3e4f5a6b", rel, [6.0, -2.0, 0.02], -90.0)
            import v3
            self.assertEqual(v3.compile_feature("vehicles", rec, source), A.compile_vehicle(rec, source))
            self.assertEqual(A.compile_vehicle(rec, source)["position_m"], [6.0, 0.02, 2.0])

    def test_definition_checks_match_runtime_requirements(self):
        good = json.loads((ROOT / "data/vehicles/hatchback.json").read_text())
        self.assertEqual(A.check_vehicle_definition(good), [])
        bad = json.loads(json.dumps(good))
        bad["wheels"][0], bad["wheels"][1] = bad["wheels"][1], bad["wheels"][0]
        self.assertTrue(any("left (-X)" in p for p in A.check_vehicle_definition(bad)))
        bad = json.loads(json.dumps(good))
        bad["wheels"] = bad["wheels"][:3]
        self.assertTrue(A.check_vehicle_definition(bad))
        bad = json.loads(json.dumps(good))
        bad["suspension"]["anti_roll_stiffness"] = 15000
        self.assertTrue(A.check_vehicle_definition(bad))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "not found"):
                A.stage_vehicle_definition("no_such_car", Path(tmp), ROOT)


class DevWorldLayoutTests(unittest.TestCase):
    """The dev test world grades terrain to the roads: sample every road corridor and check the terrain stays
    at or below the road surface (V1.1 Castlefield had terrain poking through roads)."""

    @classmethod
    def setUpClass(cls):
        # testworld imports bpy/bmesh at module level; provide inert stand-ins for the pure layout functions.
        for name in ("bpy", "bmesh", "mathutils"):
            if name not in sys.modules:
                m = types.ModuleType(name)
                m.Vector = tuple
                sys.modules[name] = m
        sys.modules.setdefault("wb_addon.services.identity", types.SimpleNamespace(ASSET="a", PLACEMENT="p"))
        cls.T = _load(["testworld"]).testworld

    def test_terrain_below_roads(self):
        T = self.T
        worst = -1e9
        for x in [i * 0.5 - 100 for i in range(401)]:
            for y in (-3.5, 0.0, 3.5):
                worst = max(worst, T.terrain_z(x, y) - T.ROAD_Z)
        for y in [T.MAIN_ROAD_HALF + i * 0.5 for i in range(int((T.RAMP_Y[1] - T.MAIN_ROAD_HALF) / 0.5))]:
            for x in (T.RAMP_X[0], 40.0, T.RAMP_X[1]):
                worst = max(worst, T.terrain_z(x, y) - (T.ramp_z(y) + T.ROAD_Z))
        self.assertLessEqual(worst, 1e-9)

    def test_ramp_and_pond_geometry(self):
        T = self.T
        self.assertAlmostEqual(T.PLATEAU_Z, 4.8)
        # Earthworks: embankment slope 1:2 beside the ramp, 8 % along it.
        self.assertAlmostEqual(T.terrain_z(T.RAMP_X[1] + 2.0, 36.0), T.ramp_z(36.0) - 1.0)
        outline = T.water_outline()
        for x, y in outline:  # the water edge is where the bed meets the surface
            self.assertAlmostEqual(T.pond_bed(x, y), T.WATER_Z, places=6)
        self.assertAlmostEqual(T.terrain_z(-50.0, -40.0), T.POND_BED)
        # the east bank is a gentle beach (safe entry/exit), the others are steep
        self.assertLess(math.degrees(math.atan(T.POND_SLOPES[1])), 15.0)
        self.assertEqual(T.terrain_z(0.0, -85.0), -T.RAVINE_DEPTH)


if __name__ == "__main__":
    unittest.main()
