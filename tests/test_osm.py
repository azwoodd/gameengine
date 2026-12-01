"""V1.2 OSM import (blender_addon/services/osm.py): WGS84 -> EPSG:27700 (OS Helmert + TM) and parsing of a
synthetic .osm fixture into footprints and road centrelines in the authoring frame."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))
spec = importlib.util.spec_from_file_location("wb_addon.services.osm", ROOT / "blender_addon/services/osm.py")
O = importlib.util.module_from_spec(spec)
spec.loader.exec_module(O)


class Projection(unittest.TestCase):
    # Reference values from pyproj 4326 -> 27700 (Helmert pipeline, no OSTN15 grid), recorded 2026-11-30.
    REF = [((53.4750, -2.2550), (383172.21, 397615.92)), ((51.5007, -0.1246), (530269.90, 179640.72)),
           ((57.1497, -2.0943), (394393.29, 806539.26)), ((50.0657, -5.7132), (134369.61, 25005.05))]

    def test_matches_reference(self):
        for (lat, lon), (e, n) in self.REF:
            ge, gn = O.wgs84_to_bng(lat, lon)
            self.assertAlmostEqual(ge, e, delta=0.02)
            self.assertAlmostEqual(gn, n, delta=0.02)

    def test_matches_pyproj_when_available(self):
        try:
            from pyproj import Transformer
        except ImportError:
            self.skipTest("pyproj not installed")
        t = Transformer.from_crs(4326, 27700, always_xy=True)
        for lat in (50.2, 52.0, 53.47, 55.9, 58.5):
            for lon in (-5.5, -3.0, -2.25, 0.5):
                pe, pn = t.transform(lon, lat)
                e, n = O.wgs84_to_bng(lat, lon)
                self.assertLess(abs(e - pe) + abs(n - pn), 0.02)


class Parse(unittest.TestCase):
    def setUp(self):
        self.r = O.parse((ROOT / "fixtures/osm/synthetic_block.osm").read_bytes(), 383000, 397500)

    def test_buildings(self):
        b = {x["id"]: x for x in self.r["buildings"]}
        self.assertEqual(sorted(b), ["100", "101", "102"])
        self.assertEqual(b["100"]["height"], 15.5)
        self.assertEqual(b["101"]["height"], 10.5)   # 3 levels x 3 m + pitched roof allowance
        self.assertEqual(b["102"]["height"], 9.0)    # default
        self.assertEqual(b["100"]["name"], "Test Mill")
        for x in b.values():                          # counter-clockwise (positive area), closing node dropped
            ring = x["points"]
            area = 0.5 * sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring)))
            self.assertGreater(area, 0)
            self.assertEqual(len(ring), 4)
        w = max(p[0] for p in b["100"]["points"]) - min(p[0] for p in b["100"]["points"])
        self.assertAlmostEqual(w, 20.0, delta=0.3)    # metres preserved by the projection

    def test_roads(self):
        roads = {x["id"]: x for x in self.r["roads"]}
        self.assertEqual(sorted(roads), ["200", "201"])  # footway excluded by default; 203 has a missing node
        self.assertEqual(roads["201"]["width"], 9.0)
        self.assertEqual(roads["200"]["width"], 6.0)
        self.assertTrue(any("203" in w for w in self.r["warnings"]))
        with_foot = O.parse((ROOT / "fixtures/osm/synthetic_block.osm").read_bytes(), 383000, 397500, include_footways=True)
        self.assertIn("202", {x["id"] for x in with_foot["roads"]})

    def test_rejects_non_osm(self):
        with self.assertRaises(ValueError):
            O.parse(b"<html></html>", 0, 0)
        with self.assertRaises(ValueError):
            O.parse(b"not xml", 0, 0)


class BuildingTags(unittest.TestCase):
    def test_kind_material_shop_and_oneway(self):
        nodes = "".join(f'<node id="{i}" lat="{53.474 + dy}" lon="{-2.258 + dx}"/>'
                        for i, (dx, dy) in enumerate([(0, 0), (0.0003, 0), (0.0003, 0.0002), (0, 0.0002), (0, -0.001), (0.001, -0.001)], 1))
        data = (f'<osm version="0.6">{nodes}'
                '<way id="1"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/>'
                '<tag k="building" v="Retail"/><tag k="building:material" v="Sandstone"/><tag k="shop" v="bakery"/></way>'
                '<way id="2"><nd ref="5"/><nd ref="6"/><tag k="highway" v="residential"/><tag k="oneway" v="-1"/></way>'
                '</osm>').encode()
        r = O.parse(data, 383000, 397500)
        b = r["buildings"][0]
        self.assertEqual((b["kind"], b["material"], b["shop"]), ("retail", "sandstone", True))
        road = r["roads"][0]
        self.assertTrue(road["oneway"])
        self.assertGreater(road["points"][0][0], road["points"][1][0])  # oneway=-1: reversed (runs west)


class Centre(unittest.TestCase):
    def test_centre_snapped_and_great_britain_only(self):
        data = (ROOT / "fixtures/osm/synthetic_block.osm").read_bytes()
        e, n = O.centre_bng(data)
        self.assertEqual((e % 10, n % 10), (0, 0))
        r = O.parse(data, e, n)
        x0, y0, x1, y1 = r["bounds"]
        self.assertLess(abs((x0 + x1) / 2), 10.0)   # the block is centred on the new origin
        self.assertLess(abs((y0 + y1) / 2), 10.0)
        paris = b'<osm version="0.6"><node id="1" lat="48.8566" lon="2.3522"/></osm>'
        with self.assertRaises(ValueError):
            O.centre_bng(paris)
        with self.assertRaises(ValueError):
            O.centre_bng(b'<osm version="0.6"></osm>')


if __name__ == "__main__":
    unittest.main()


class BoundaryClipping(unittest.TestCase):
    """V1.3 §9: roads clipped to the imported area; buildings outside it skipped."""

    def test_road_clipped_to_area(self):
        clip = O.clip_polyline
        box = (0.0, 0.0, 100.0, 100.0)
        self.assertEqual(clip([(-50.0, 50.0), (150.0, 50.0)], box), [[(0.0, 50.0), (100.0, 50.0)]])
        # leaves and comes back: two pieces
        pieces = clip([(10.0, 10.0), (10.0, 150.0), (90.0, 150.0), (90.0, 10.0)], box)
        self.assertEqual(len(pieces), 2)
        self.assertEqual(pieces[0], [(10.0, 10.0), (10.0, 100.0)])
        self.assertEqual(pieces[1], [(90.0, 100.0), (90.0, 10.0)])
        self.assertEqual(clip([(200.0, 0.0), (300.0, 0.0)], box), [])
        self.assertEqual(clip([(10.0, 10.0), (20.0, 10.0), (30.0, 20.0)], box), [[(10.0, 10.0), (20.0, 10.0), (30.0, 20.0)]])

    def test_footprint_inside(self):
        box = (0.0, 0.0, 100.0, 100.0)
        square = [(95.0, 95.0), (115.0, 95.0), (115.0, 115.0), (95.0, 115.0)]   # centroid (105, 105)
        self.assertFalse(O.inside_box(square, box))
        self.assertFalse(O.inside_box(square, box, "all"))
        self.assertTrue(O.inside_box([(p[0] - 10, p[1] - 10) for p in square], box))   # centroid (95, 95)


class Structures(unittest.TestCase):
    """V1.3 brief §9: bridges, tunnels and railways are classified, not draped on the terrain."""

    OSM = b"""<?xml version='1.0'?><osm version='0.6'>
<node id='1' lat='53.4750' lon='-2.2560'/><node id='2' lat='53.4750' lon='-2.2540'/>
<node id='3' lat='53.4752' lon='-2.2560'/><node id='4' lat='53.4752' lon='-2.2540'/>
<node id='5' lat='53.4754' lon='-2.2560'/><node id='6' lat='53.4754' lon='-2.2540'/>
<node id='7' lat='53.4756' lon='-2.2560'/><node id='8' lat='53.4756' lon='-2.2540'/>
<way id='10'><nd ref='1'/><nd ref='2'/><tag k='highway' v='primary'/><tag k='bridge' v='viaduct'/><tag k='layer' v='1'/></way>
<way id='11'><nd ref='3'/><nd ref='4'/><tag k='highway' v='residential'/><tag k='tunnel' v='yes'/><tag k='layer' v='-1'/></way>
<way id='12'><nd ref='5'/><nd ref='6'/><tag k='railway' v='rail'/><tag k='tracks' v='2'/><tag k='bridge' v='yes'/></way>
<way id='13'><nd ref='7'/><nd ref='8'/><tag k='railway' v='abandoned'/></way>
<way id='14'><nd ref='7'/><nd ref='8'/><tag k='railway' v='tram'/></way>
</osm>"""

    def test_classification(self):
        r = O.parse(self.OSM, 383000, 397500)
        roads = {x["id"]: x for x in r["roads"]}
        self.assertEqual((roads["10"]["structure"], roads["10"]["layer"]), ("bridge", 1))
        self.assertEqual((roads["11"]["structure"], roads["11"]["layer"]), ("tunnel", -1))
        rails = {x["id"]: x for x in r["railways"]}
        self.assertEqual(sorted(rails), ["12", "14"])            # abandoned line not imported
        self.assertEqual((rails["12"]["structure"], rails["12"]["tracks"], rails["12"]["width"]), ("bridge", 2, 7.4))
        self.assertIsNone(rails["14"]["structure"])
        self.assertEqual(O.provenance("x.osm", r)["railways"], 2)

    def test_deck_profile_is_straight_between_abutments(self):
        z = O.deck_profile([(0, 0), (30, 0), (40, 0)], 10.0, 14.0)
        self.assertEqual(z[0], 10.0)
        self.assertAlmostEqual(z[1], 13.0)
        self.assertEqual(z[2], 14.0)

    def test_height_sources(self):
        self.assertEqual(O.building_height_source({"height": "12"}), (12.0, "height tag"))
        self.assertEqual(O.building_height_source({"building:levels": "2"})[1], "levels tag")
        self.assertEqual(O.building_height_source({}), (O.DEFAULT_BUILDING_M, "default"))
        self.assertEqual(O.estimated_height(9.0, "default", 13.4), (13.4, "LiDAR DSM - DTM", None))
        self.assertEqual(O.estimated_height(6.5, "levels tag", 7.2)[1], "LiDAR DSM - DTM")
        h, src, note = O.estimated_height(30.0, "height tag", 12.0)
        self.assertEqual((h, src), (30.0, "height tag"))
        self.assertIn("disagrees", note)
        self.assertEqual(O.estimated_height(9.0, "default", 1.0), (9.0, "default", None))   # trees/sheds: ignored
