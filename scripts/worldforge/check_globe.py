"""Run under scripts/guard.py. The process refuses every socket and address lookup."""
import io
import math
from pathlib import Path
import random
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expedition_ground as earth
import globe


def offline(event, args):
    if event.startswith(("socket.connect", "socket.getaddrinfo", "socket.gethostby", "socket.sendto", "urllib.")):
        raise PermissionError(f"network blocked in tests: {event}")


sys.addaudithook(offline)
VIEW = dict(cx=400., cy=300., radius=250.)


def apart(a, b):
    """Great-circle separation in degrees, well conditioned at every distance."""
    def unit(lat, lon):
        lat, lon = math.radians(lat), math.radians(lon)
        return math.cos(lat)*math.cos(lon), math.cos(lat)*math.sin(lon), math.sin(lat)
    return math.degrees(2*math.asin(min(1., math.dist(unit(*a), unit(*b))/2)))


def table(rows, count=None, coding=b"UTF-8", drop=None, tail=b"\x1a"):
    """A small DBF in a ZIP with the same field names and types as Natural Earth."""
    fields = [("NAME", "C", 40), ("NAMEASCII", "C", 40), ("ADM1NAME", "C", 40), ("ADM0NAME", "C", 40),
              ("LATITUDE", "N", 11), ("LONGITUDE", "N", 11), ("POP_MAX", "N", 12)]
    fields = [f for f in fields if f[0] != drop]
    size = 1+sum(w for _, _, w in fields)
    head = struct.pack("<4BIHH20x", 3, 122, 5, 13, len(rows) if count is None else count, 33+32*len(fields), size)
    for name, kind, width in fields:
        head += struct.pack("<11sc4xBB14x", name.encode(), kind.encode(), width, 0)
    body = b"".join(b" "+b"".join(str(r[n]).encode("utf8").ljust(w)[:w] for n, _, w in fields) for r in rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(globe.STEM+".dbf", head+b"\r"+body+tail)
        z.writestr(globe.STEM+".cpg", coding)
    return out.getvalue()


def row(name, region="R", country="C", lat="1.5", lon="2.5", people="10", plain=None):
    return dict(NAME=name, NAMEASCII=plain or name, ADM1NAME=region, ADM0NAME=country, LATITUDE=lat,
                LONGITUDE=lon, POP_MAX=people)


class Inputs(unittest.TestCase):
    def test_network_is_blocked(self):
        import socket
        import urllib.request
        self.assertRaises(PermissionError, socket.create_connection, ("127.0.0.1", 9), 1)
        self.assertRaises(PermissionError, socket.getaddrinfo, "example.invalid", 80)
        self.assertRaises(PermissionError, urllib.request.urlopen, "http://127.0.0.1:9/")

    def test_pins_match_the_provenance_record(self):
        text = (Path(__file__).resolve().parents[2]/"research/worldforge/ASSET_PROVENANCE.md").read_text("utf8")
        for name, size, sha in (globe.PLACES, globe.TEXTURE):
            line = next(v for v in text.splitlines() if v.startswith(f"| [{name}]"))
            self.assertIn(f"| {size} | `{sha}` |", line)

    def test_changed_inputs_are_refused_before_decoding(self):
        with tempfile.TemporaryDirectory(dir=earth.ROOT/"tests", prefix="globe-") as d:
            folder = Path(d)
            for pin, load in ((globe.PLACES, globe.load_places), (globe.TEXTURE, globe.texture)):
                good = (globe.ATLAS/pin[0]).read_bytes()
                flipped = bytearray(good)
                flipped[len(good)//2] ^= 1
                for bad, why in ((bytes(flipped), "hash"), (good[:-1], "size"), (good+b"x", "size"), (b"", "size")):
                    (folder/pin[0]).write_bytes(bad)
                    with patch.object(globe, "read_places", side_effect=AssertionError("decoded")), \
                            patch.object(globe, "png_size", side_effect=AssertionError("decoded")), \
                            self.assertRaisesRegex(ValueError, why):
                        load(folder)
                (folder/pin[0]).unlink()
                self.assertRaises(FileNotFoundError, load, folder)

    def test_malformed_tables_are_refused(self):
        ok = [row("A"), row("B")]
        self.assertEqual([p.name for p in globe.read_places(table(ok), 2)], ["A", "B"])
        for blob, why in ((table(ok, count=3), "records"), (table(ok, coding=b"1252"), "UTF-8"),
                          (table(ok, drop="POP_MAX"), "POP_MAX"), (table(ok, tail=b""), "length"),
                          (table([row("A"), row("")]), "name"), (table([row("A"), row("B", lat="91")]), "latitude"),
                          (table([row("A"), row("B", lon="nan")]), "longitude"),
                          (table([row("A"), row("B", lat="x")]), "float")):
            with self.assertRaisesRegex(ValueError, why):
                globe.read_places(blob, 2)
        broken = bytearray(table(ok))
        broken[60] ^= 0xff
        self.assertRaises((zipfile.BadZipFile, ValueError, globe.zlib.error), globe.read_places, bytes(broken), 2)

    def test_real_table(self):
        self.assertEqual(len(PLACES.places), 7342)
        self.assertEqual(sum(p.name != p.plain for p in PLACES.places), 774)   # 779 raw, 5 by a doubled space
        for p in PLACES.places:
            self.assertEqual((p.lat, p.lon), earth.location(p.lat, p.lon))
            self.assertTrue(p.name and p.country and p.population >= 0)
            self.assertFalse(any("  " in v for v in (p.name, p.region, p.country, p.plain)), p)

    def test_texture_is_the_pinned_map_and_the_right_way_round(self):
        blob = globe.texture()
        self.assertEqual(globe.png_size(blob), (2048, 1024))
        from PIL import Image
        with Image.open(io.BytesIO(blob)) as im:
            def colour(lat, lon):
                u, v = globe.texture_uv(lat, lon)
                x, y = min(2047, int(u*2048)), min(1023, int(v*1024))
                box = im.convert("RGB").crop((max(0, x-3), max(0, y-3), min(2048, x+4), min(1024, y+4)))
                px = list(box.get_flattened_data() if hasattr(box, "get_flattened_data") else box.getdata())
                return [sum(p[i] for p in px)/len(px) for i in range(3)]
            for name, at in (("Pacific", (0, -150)), ("Atlantic", (30, -40)), ("Indian", (-30, 80)),
                             ("Date line", (30, 179.9)), ("Date line west", (30, -179.9))):
                r, g, b = colour(*at)
                self.assertGreater(b, r+10, (name, r, g, b))
            for name, at in (("Sahara", (23, 10)), ("Arabia", (21, 50)), ("Australia", (-25, 130))):
                r, g, b = colour(*at)
                self.assertGreater(r, b+20, (name, r, g, b))
            for name, at in (("Greenland", (75, -40)), ("Antarctica", (-85, 60))):
                r, g, b = colour(*at)          # ice is bright and neutral, open sea is (10, 10, 51)
                self.assertGreater(min(r, g, b), 120, name)
                self.assertLess(max(r, g, b)-min(r, g, b), 40, name)


class Search(unittest.TestCase):
    def names(self, query, **kw):
        return [(p.name, p.region, p.country) for p in PLACES.search(query, **kw)]

    def test_landmarks(self):
        for query, want, lat, lon in (("Zurich", "Zürich", 47.38, 8.55), ("zürich", "Zürich", 47.38, 8.55),
                                      ("sao paulo", "São Paulo", -23.56, -46.63), ("LODZ", "Łódź", 51.78, 19.45),
                                      ("Tromso", "Tromsø", 69.64, 18.99), ("Suva", "Suva", -18.13, 178.44),
                                      ("tay ninh", "Tây Ninh", 11.32, 106.15), ("İstanbul", "Istanbul", 41.1, 29.)):
            top = PLACES.search(query)[0]
            self.assertEqual(top.name, want, query)
            self.assertLess(apart((top.lat, top.lon), (lat, lon)), .05, query)

    def test_accents_never_change_the_answer(self):
        for p in PLACES.places[::37]:
            self.assertEqual(globe.fold(p.name.upper()), globe.fold(p.name), p.name)
            self.assertEqual([q.record for q in PLACES.search(p.name)],
                             [q.record for q in PLACES.search("  "+p.name.upper()+" ")], p.name)

    def test_every_place_can_be_found_by_either_spelling(self):
        for p in PLACES.places[::11]:
            for spelling in (p.name, p.plain):
                hits = PLACES.search(f"{spelling}, {p.region or p.country}", limit=globe.MOST)
                self.assertIn(p.record, [q.record for q in hits], (spelling, p))

    def test_ambiguous_names_are_all_offered_largest_first(self):
        self.assertEqual(self.names("London")[:3], [("London", "Westminster", "United Kingdom"),
                         ("London", "Ontario", "Canada"), ("London", "Kentucky", "United States of America")])
        five = PLACES.search("Springfield", limit=5)
        self.assertEqual({p.name for p in five}, {"Springfield"})
        self.assertEqual(len({p.region for p in five}), 5)
        self.assertEqual([p.population for p in five], sorted((p.population for p in five), reverse=True))

    def test_qualifiers_choose_between_namesakes(self):
        for query, region in (("London, Ontario", "Ontario"), ("london canada", "Ontario"), ("London, UK", "Westminster"),
                              ("Springfield Illinois", "Illinois"), ("springfield, usa", "Massachusetts"),
                              ("Manchester, new ham", "New Hampshire")):
            self.assertEqual(PLACES.search(query)[0].region, region, query)
        self.assertEqual(self.names("London, Japan"), [])

    def test_prefix_region_and_country(self):
        self.assertEqual(self.names("manches")[0][0], "Manchester")
        self.assertEqual(self.names("Norway")[:2], [("Norway House", "Manitoba", "Canada"), ("Oslo", "Oslo", "Norway")])
        self.assertTrue(all(p.country == "Norway" for p in PLACES.search("Norway")[1:]))
        self.assertEqual(self.names("Cumbria"), [("Carlisle", "Cumbria", "United Kingdom")])
        self.assertEqual(self.names("york new")[0][0], "New York")

    def test_bounds(self):
        for query in ("", "   ", "\t\n", ",", "...", "́", "zzzzqqq", "a"*5000, "\0"):
            self.assertEqual(PLACES.search(query), [], repr(query[:9]))
        self.assertEqual(len(PLACES.search("a")), 8)
        self.assertEqual(len(PLACES.search("a", limit=globe.MOST)), globe.MOST)
        for limit in (0, -1, globe.MOST+1, 2.5, None, True):
            self.assertRaises(ValueError, PLACES.search, "a", limit=limit)
        self.assertRaises(TypeError, PLACES.search, None)

    def test_order_is_total_and_repeatable(self):
        tied = globe.Gazetteer(globe.read_places(table([row("B", "Y"), row("B", "X"), row("B", "X")]), 3))
        self.assertEqual([(p.region, p.record) for p in tied.search("b")], [("X", 1), ("X", 2), ("Y", 0)])
        again = globe.load_places()
        for q in ("san", "new", "London", "north"):
            self.assertEqual(again.search(q), PLACES.search(q))


class Coordinates(unittest.TestCase):
    def test_exact_entry(self):
        self.assertEqual(globe.entry("54.57750791559553", "-3.351243678446849"), earth.location(*earth.ANCHOR))
        self.assertEqual(globe.entry("0", "180"), (0, -180))
        # The form shown in the owner's reference: degree sign and hemisphere letter.
        self.assertEqual(globe.entry("46.8797° N", "121.7269° W"), (46.8797, -121.7269))
        self.assertEqual(globe.entry(" 33.5 s", "70.25e "), (-33.5, 70.25))

    def test_refusals(self):
        for lat, lon in (("", "1"), ("1", ""), ("90.1", "0"), ("0", "-181"), ("nan", "0"), ("0", "inf"), ("1 E", "2"),
                         ("1", "2 N"), ("-1 S", "2"), ("1,5", "2"), ("1 2", "3"), ("1e1", "2"), ("N", "2"), ("0x1", "2")):
            with self.assertRaises(ValueError, msg=(lat, lon)):
                globe.entry(lat, lon)


class Projection(unittest.TestCase):
    def test_orientation(self):
        for at, want in (((0, 0), (400, 300)), ((90, 0), (400, 50)), ((-90, 0), (400, 550)), ((0, 30), (525, 300)),
                         ((0, -30), (275, 300)), ((30, 0), (400, 175)), ((-30, 0), (400, 425)), ((0, 90), (650, 300))):
            x, y = globe.project(*at, 0, 0, **VIEW)
            self.assertLess(math.dist((x, y), want), 1e-9, at)

    def test_agrees_with_proj(self):
        from pyproj import Transformer
        rng = random.Random(1212)
        worst, seen = 0., 0
        for _ in range(60):
            lat0, lon0 = rng.uniform(-90, 90), rng.uniform(-180, 180)
            ortho = Transformer.from_crs("+proj=longlat +R=1 +no_defs",
                                         f"+proj=ortho +lat_0={lat0} +lon_0={lon0} +R=1 +no_defs", always_xy=True)
            for _ in range(40):
                lat, lon = math.degrees(math.asin(rng.uniform(-1, 1))), rng.uniform(-180, 180)
                if abs(apart((lat, lon), (lat0, lon0))-90) < .01:
                    continue
                east, north = ortho.transform(lon, lat)
                ours = globe.project(lat, lon, lat0, lon0, 0, 0, 1)
                self.assertEqual(ours is None, not math.isfinite(east), (lat, lon, lat0, lon0))
                if ours:
                    worst, seen = max(worst, math.dist(ours, (east, -north))), seen+1
        print(f"MEASURE proj comparison points {seen} worst {worst:.3e} radii")
        self.assertGreater(seen, 1000)
        self.assertLess(worst, 1e-9)

    def test_seeded_round_trips(self):
        rng = random.Random(54577)
        worst, seen = 0., 0
        while seen < 20000:
            centre = rng.uniform(-90, 90), rng.uniform(-540, 540)
            lat, lon = math.degrees(math.asin(rng.uniform(-1, 1))), rng.uniform(-180, 180)
            away = apart((lat, lon), centre)
            at = globe.project(lat, lon, *centre, **VIEW)
            self.assertEqual(at is None, away > 90)
            if at is None or away > 89.9 or abs(lat) > 89.9:
                continue
            back = globe.inverse(*at, *centre, **VIEW)
            worst = max(worst, abs(back[0]-lat), abs((back[1]-lon+180) % 360-180))
            seen += 1
        print(f"MEASURE round trips {seen} worst {worst:.3e} degrees")
        self.assertLess(worst, 1e-6)

    def test_antimeridian(self):
        for centre in (180, -180, 540, 179.5, -179.5):
            for lon in (179.999999, -179.999999, 180, -180, 170, -170):
                back = globe.inverse(*globe.project(10, lon, 5, centre, **VIEW), 5, centre, **VIEW)
                self.assertTrue(-180 <= back[1] < 180)
                self.assertLess(apart(back, (10, lon)), 1e-6)
        left = globe.project(0, 179, 0, 180, **VIEW)
        right = globe.project(0, -179, 0, 180, **VIEW)
        self.assertLess(left[0], 400)
        self.assertGreater(right[0], 400)

    def test_poles(self):
        for pole in (90, -90):
            for lon in (-180, -45, 0, 133):
                self.assertLess(math.dist(globe.project(pole, lon, pole, 20, **VIEW), (400, 300)), 1e-9)
            lat, lon = globe.inverse(400, 300, pole, 20, **VIEW)
            self.assertAlmostEqual(lat, pole, 9)
            self.assertTrue(math.isfinite(lon) and -180 <= lon < 180)
            # North up at the pole: the centre meridian runs straight down from the north pole.
            x, y = globe.project(pole-math.copysign(10, pole), 20, pole, 20, **VIEW)
            self.assertAlmostEqual(x, 400, 9)
            self.assertEqual(y > 300, pole > 0)
        self.assertLess(apart(globe.inverse(*globe.project(89.9999, 77, 60, 0, **VIEW), 60, 0, **VIEW), (89.9999, 77)), 1e-6)

    def test_limb_and_back(self):
        self.assertIsNone(globe.project(0, 90.001, 0, 0, **VIEW))
        self.assertIsNone(globe.project(0, 180, 0, 0, **VIEW))
        self.assertIsNone(globe.project(-40, -100, 40, 80, **VIEW))
        self.assertIsNotNone(globe.project(0, 89.999, 0, 0, **VIEW))
        for i in range(720):
            a = math.radians(i/2)
            at = lambda r: (400+r*math.cos(a), 300-r*math.sin(a))
            self.assertIsNone(globe.inverse(*at(250.0001), 33, 71, **VIEW))
            edge = globe.inverse(*at(250*(1-1e-12)), 33, 71, **VIEW)
            self.assertLess(abs(apart(edge, (33, 71))-90), 1e-3)
        for corner in ((0, 0), (800, 600), (-1e9, 3)):
            self.assertIsNone(globe.inverse(*corner, 0, 0, **VIEW))

    def test_bad_views(self):
        for kw in (dict(radius=0), dict(radius=-1), dict(radius=math.nan), dict(cx=math.inf)):
            self.assertRaises(ValueError, globe.project, 0, 0, 0, 0, **{**VIEW, **kw})
            self.assertRaises(ValueError, globe.inverse, 400, 300, 0, 0, **{**VIEW, **kw})
        for at in ((91, 0, 0, 0), (0, 0, 91, 0), (math.nan, 0, 0, 0), (0, 0, 0, math.inf)):
            self.assertRaises(ValueError, globe.project, *at, **VIEW)
        self.assertRaises(ValueError, globe.inverse, math.nan, 0, 0, 0, **VIEW)

    def test_texture_wraps(self):
        for lon, u in ((-180, 0), (180, 0), (0, .5), (90, .75), (-90, .25), (540, 0), (360, .5), (-540, 0)):
            self.assertAlmostEqual(globe.texture_uv(0, lon)[0], u, 12)
        self.assertEqual([globe.texture_uv(v, 0)[1] for v in (90, 0, -90)], [0, .5, 1])
        for lon in (math.nextafter(180, 0), math.nextafter(-180, -200), 1e-17, -1e-17, 179.9999999999):
            self.assertTrue(0 <= globe.texture_uv(0, lon)[0] < 1, lon)


class Example(unittest.TestCase):
    def test_the_documented_example_runs(self):
        text = globe.__doc__.split("Example\n", 1)[1]
        code = "\n".join(v[4:] for v in text.splitlines() if v.startswith("    "))
        self.assertIn("search(", code)
        scope = {}
        exec(compile(code, "example", "exec"), scope)
        self.assertEqual(scope["pin"], earth.location(*scope["pin"]))


def measure():
    loads = []
    for _ in range(5):
        t = time.perf_counter()
        globe.load_places()
        loads.append((time.perf_counter()-t)*1e3)
    t = time.perf_counter()
    globe.texture()
    tex = (time.perf_counter()-t)*1e3
    queries = ["a", "london", "san", "new york", "springfield illinois", "são", "zzzz", "united states of america",
               "north", "London, UK", "s", "e a", "saint petersburg russia", "x"]
    queries += [p.name[:n] for p in PLACES.places[::97] for n in (1, 3, 40)]
    times = []
    for _ in range(3):
        for q in queries:
            t = time.perf_counter()
            PLACES.search(q)
            times.append((time.perf_counter()-t)*1e3)
    times.sort()
    print(f"MEASURE load ms median {sorted(loads)[2]:.1f} max {max(loads):.1f}; texture check ms {tex:.1f}")
    print(f"MEASURE query ms n {len(times)} p50 {times[len(times)//2]:.2f} p95 {times[int(len(times)*.95)]:.2f} "
          f"max {times[-1]:.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    PLACES = globe.load_places() if hasattr(globe, "load_places") else None
    if not unittest.main(verbosity=2, exit=False).result.wasSuccessful():
        raise SystemExit(1)
    measure()
