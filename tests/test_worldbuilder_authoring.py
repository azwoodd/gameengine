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
            schema = json.loads((ROOT / "schemas" / "world.schema.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(doc), sorted(schema["required"]))
            self.assertEqual(S.schema.errors(doc, schema), [])
            self.assertTrue(S.common.valid_uuid(doc["id"]))
            with self.assertRaises(ValueError):
                A.create_world_project(folder)
            busy = Path(tmp) / "busy"
            busy.mkdir()
            (busy / "a.txt").write_text("x", encoding="utf-8", newline="\n")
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
        good = json.loads((ROOT / "data/vehicles/hatchback.json").read_text(encoding="utf-8"))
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


class VehicleTemplateFitTests(unittest.TestCase):
    """fit_vehicle_definition: template parts (runtime vehicle frame) -> definition."""

    def setUp(self):
        self.base = json.loads((ROOT / "data/vehicles/hatchback.json").read_text(encoding="utf-8"))
        R = 0.33
        self.wheels = [{"centre": [x, R, z], "radius": R, "width": 0.22, "asset": f"{'L' if x < 0 else 'R'}" + "0" * 35}
                       for z in (1.3, -1.35) for x in (0.8, -0.8)]  # deliberately unordered (rear first, right first)
        self.bounds = ([-0.9, 0.15, -2.1], [0.9, 1.5, 2.1])

    def test_orders_pairs_flags_and_fits_sizes(self):
        doc, problems = A.fit_vehicle_definition(self.base, self.bounds, self.wheels, seat=[0.35, 0.55, 0.1],
                                                 exits=[[1.5, 0.05, 0.1]], com=[0, 0.55, 0], drive="RWD",
                                                 body_asset="B" + "0" * 35)
        self.assertEqual(problems, [])
        xs_zs = [(w["position"][0], w["position"][2]) for w in doc["wheels"]]
        self.assertEqual(xs_zs, [(-0.8, -1.35), (0.8, -1.35), (-0.8, 1.3), (0.8, 1.3)])  # front first, left first
        self.assertEqual([w["steer"] for w in doc["wheels"]], [True, True, False, False])
        self.assertEqual([w["drive"] for w in doc["wheels"]], [False, False, True, True])  # RWD
        self.assertEqual([w["handbrake"] for w in doc["wheels"]], [False, False, True, True])
        attach = A.static_suspension_length(self.base)
        self.assertAlmostEqual(doc["wheels"][0]["position"][1], 0.33 + attach, places=4)
        self.assertEqual(doc["tyres"]["radius"], 0.33)
        self.assertEqual(doc["body"], {"half_extents": [0.9, 0.675, 2.1], "offset": [0.0, 0.825, 0.0]})
        self.assertEqual(doc["center_of_mass_offset"], [0.0, -0.275, 0.0])
        self.assertEqual(doc["visual"]["wheels"], ["L" + "0" * 35, "R" + "0" * 35, "L" + "0" * 35, "R" + "0" * 35])
        self.assertEqual(doc["mass_kg"], self.base["mass_kg"])  # dynamics from the base

    def test_motorcycle_template(self):
        import json as _json
        bike = _json.loads((ROOT / "data" / "vehicles" / "motorbike.json").read_text(encoding="utf-8"))
        bounds = ([-0.25, 0.3, -1.0], [0.25, 1.2, 1.0])
        wheels = [{"centre": [0.02, 0.31, 0.76], "radius": 0.31, "width": 0.12, "asset": "W" + "0" * 35},
                  {"centre": [-0.01, 0.31, -0.74], "radius": 0.31, "width": 0.12, "asset": "W" + "0" * 35}]
        doc, problems = A.fit_vehicle_definition(bike, bounds, wheels, seat=[0, 0.85, 0.1], exits=[[0.9, 0.05, 0.0]])
        self.assertEqual(problems, [])
        self.assertEqual(doc["controller"], "motorcycle")
        self.assertEqual([w["position"][2] for w in doc["wheels"]], [-0.74, 0.76])          # front first
        self.assertEqual([w["position"][0] for w in doc["wheels"]], [0.0, 0.0])             # on the centre line
        self.assertEqual([w.get("steer", False) for w in doc["wheels"]], [True, False])
        self.assertEqual([w.get("drive", False) for w in doc["wheels"]], [False, True])
        self.assertEqual(A.check_vehicle_definition(bike), [])
        # off-centre or side-by-side wheels are not a bike
        wide = [dict(wheels[0], centre=[0.5, 0.31, 0.76]), wheels[1]]
        _, p = A.fit_vehicle_definition(bike, bounds, wide)
        self.assertTrue(any("centre line" in x for x in p))
        side = [dict(wheels[0], centre=[0.0, 0.31, 0.1]), dict(wheels[1], centre=[0.0, 0.31, -0.1])]
        _, p = A.fit_vehicle_definition(bike, bounds, side)
        self.assertTrue(any("one behind the other" in x for x in p))
        broken = dict(bike, wheels=list(reversed(bike["wheels"])))
        self.assertTrue(A.check_vehicle_definition(broken))

    def test_rejections(self):
        _, p = A.fit_vehicle_definition(self.base, self.bounds, self.wheels[:3])
        self.assertTrue(any("4, 6 or 8" in x for x in p))
        _, p = A.fit_vehicle_definition(self.base, self.bounds, self.wheels[:2])
        self.assertTrue(any("motorcycle" in x for x in p))
        _, p = A.fit_vehicle_definition(self.base, self.bounds, self.wheels, seat=[0, 3.0, 0])
        self.assertTrue(any("seat is outside" in x for x in p))
        _, p = A.fit_vehicle_definition(self.base, self.bounds, self.wheels, exits=[[0.5, 0.05, 0.0]])
        self.assertTrue(any("exit 0" in x for x in p))
        bad = [dict(w) for w in self.wheels]
        bad[0]["radius"] = 0.5
        _, p = A.fit_vehicle_definition(self.base, self.bounds, bad)
        self.assertTrue(any("same radius" in x for x in p))
        cm = [dict(w, radius=w["radius"] * 100, centre=[c * 100 for c in w["centre"]]) for w in self.wheels]
        _, p = A.fit_vehicle_definition(self.base, ([-90, 15, -210], [90, 150, 210]), cm)
        self.assertTrue(any("in metres" in x for x in p))

    def test_compiler_requires_visual_assets(self):
        import v3
        doc, _ = A.fit_vehicle_definition(self.base, self.bounds, self.wheels, body_asset="B" + "0" * 35)
        index = {"version": 3, "parent": "none", "world": "5f1e2d3c-4b5a-4968-8776-655443322110", "cell_m": 125,
                 "materials": {}, "assets": {}, "placements": [],
                 "collections": {}, "features": {k: [] for k in ("spawns", "water", "interiors", "doors", "vehicles", "roads")}}
        index["features"]["vehicles"].append({"id": "0b8e4a1c-2f3d-4e5f-8a9b-1c2d3e4f5a6b", "definition": doc, "position_m": [0, 0, 0], "yaw_deg": 0})
        with self.assertRaisesRegex(Exception, "visual references missing asset"):
            v3.validate_index(index)


if __name__ == "__main__":
    unittest.main()
