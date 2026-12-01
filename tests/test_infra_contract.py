"""V1.4 brief §14/§30: dimension register, component profiles and registered-asset validation (no Blender)."""
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender_addon"))
from services import infra_contract as IC  # noqa: E402


class Register(unittest.TestCase):
    def test_register_is_consistent(self):
        doc, reg = IC.load_register(ROOT)
        self.assertEqual(IC.register_problems(doc), [])
        self.assertGreater(len(reg), 40)
        self.assertEqual(reg["rail.gauge.standard"]["value"], 1.435)
        # honesty rules: nothing from an unread primary source is labelled verified by source
        for d in doc["dimensions"]:
            self.assertIn(d["status"], ("verified_by_project", "secondary_source", "unverified"), d["key"])
        self.assertEqual(reg["viaduct.msjar.arches"]["status"], "unverified")
        self.assertEqual(reg["carriageway.preset.residential"]["category"], "configurable_default")


class Profiles(unittest.TestCase):
    def test_every_profile_is_valid(self):
        _, reg = IC.load_register(ROOT)
        profiles = IC.load_profiles(ROOT)
        self.assertGreaterEqual(len(profiles), 19)
        families = {p["family"] for p in profiles.values()}
        for f in ("road", "kerb", "pavement", "railway", "sleeper", "ballast", "turnout", "viaduct", "steel_bridge",
                  "concrete_bridge", "canal", "towpath", "retaining_wall"):
            self.assertIn(f, families)
        for pid, p in profiles.items():
            self.assertEqual(IC.profile_problems(p, reg), [], pid)

    def test_rules_catch_mistakes(self):
        _, reg = IC.load_register(ROOT)
        kerb = IC.load_profiles(ROOT)["kerb.hb2"]
        bad = dict(kerb, dimensions=dict(kerb["dimensions"], height={"value": 0.3, "ref": "kerb.hb2.height", "fixed": True}))
        self.assertTrue(any("does not match register" in p for p in IC.profile_problems(bad, reg)))
        bad = dict(kerb, transforms={"stretch": ["y"], "mirror": True})
        self.assertTrue(any("may be stretched" in p for p in IC.profile_problems(bad, reg)))
        bad = dict(kerb, cross_section=dict(kerb["cross_section"], slots=["concrete"]))
        self.assertTrue(any("segments" in p for p in IC.profile_problems(bad, reg)))
        bad = dict(kerb, dimensions={"x": {"value": 1, "ref": "no.such.key", "fixed": True}})
        self.assertTrue(any("unknown register key" in p for p in IC.profile_problems(bad, reg)))
        bad = dict(kerb, frame=dict(kerb["frame"], up="+Y"))
        self.assertTrue(IC.profile_problems(bad, reg))


def kerb_asset(size=(0.125, 0.915, 0.255), connectors=None, version=1):
    conns = connectors if connectors is not None else [
        {"name": "start", "position": [0, 0, 0], "forward": [0, -1, 0], "up": [0, 0, 1], "type": "kerb_end"},
        {"name": "end", "position": [0, 0.915, 0], "forward": [0, 1, 0], "up": [0, 0, 1], "type": "kerb_end"}]
    return {"version": 1, "asset_id": "6f1c2d3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f", "name": "My HB2 kerb",
            "profile": "kerb.hb2", "profile_version": 1, "asset_version": version, "family": "kerb",
            "kind": "rigid_module", "tags": ["concrete", "castlefield"],
            "dimensions": {"size": list(size)}, "connectors": conns, "material_slots": ["concrete"],
            "collision": {"mode": "box"}, "lods": ["LOD1_kerb"], "source": {"blend": "kit.blend", "datablock": "kerb"}}


class Assets(unittest.TestCase):
    def setUp(self):
        self.prof = IC.load_profiles(ROOT)["kerb.hb2"]

    def test_good_kerb(self):
        problems, warnings = IC.asset_findings(kerb_asset(), self.prof)
        self.assertEqual((problems, warnings), ([], []))

    def test_scaled_kerb_and_connectors(self):
        problems, _ = IC.asset_findings(kerb_asset(size=(0.1, 0.915, 0.2)), self.prof)
        self.assertTrue(any("width is 0.100" in p for p in problems) and any("height" in p for p in problems), problems)
        problems, _ = IC.asset_findings(kerb_asset(connectors=[]), self.prof)
        self.assertTrue(any("CONN_start" in p for p in problems), problems)
        wrong = kerb_asset()
        wrong["connectors"][1]["forward"] = [1, 0, 0]
        problems, _ = IC.asset_findings(wrong, self.prof)
        self.assertTrue(any("points" in p for p in problems), problems)
        problems, _ = IC.asset_findings(kerb_asset(), self.prof, uv_layers=0)
        self.assertIn("no UV map", problems)

    def test_library_and_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = IC.load_library(tmp)
            self.assertEqual(IC.upsert(doc, kerb_asset()), "added")
            self.assertEqual(IC.upsert(doc, kerb_asset(version=2)), "updated")
            with self.assertRaises(ValueError):
                IC.upsert(doc, kerb_asset(version=1))
            other = dict(kerb_asset(), asset_id=str(uuid.uuid4()), name="Sleeper", family="sleeper", tags=["rail"],
                         profile="sleeper.concrete", kind="instance",
                         favourite=True, dimensions={"size": [2.5, 0.285, 0.21]})
            IC.upsert(doc, other)
            IC.save_library(tmp, doc)
            doc = IC.load_library(tmp)
            self.assertEqual(len(doc["assets"]), 2)
            self.assertEqual([a["name"] for a in IC.filter_assets(doc["assets"])], ["Sleeper", "My HB2 kerb"])
            self.assertEqual([a["name"] for a in IC.filter_assets(doc["assets"], "hb2 kerb")], ["My HB2 kerb"])
            self.assertEqual([a["name"] for a in IC.filter_assets(doc["assets"], favourites=True)], ["Sleeper"])
            self.assertEqual([a["name"] for a in IC.filter_assets(doc["assets"], size_min=[1.0, None, None])], ["Sleeper"])
            self.assertEqual(IC.filter_assets(doc["assets"], tags=["castlefield"])[0]["name"], "My HB2 kerb")


if __name__ == "__main__":
    unittest.main()
