"""Offline globe for the spawn screen: pinned inputs, place search and orthographic projection.

Nothing here opens a window, draws, writes a file or uses a network. The two inputs under
D:\\WorldForge\\downloads\\atlas are checked by size and SHA-256 and decoded from those same bytes.
Search covers the 7,342 towns and settlements of Natural Earth 5.1.2. It is not a street address
search, and a result is a map pin only: expedition_ground still decides whether the land there can
be used. Angles are degrees, screen X grows right and screen Y grows down.

Example
    import globe
    import expedition_ground as earth

    places = globe.load_places()                          # once, at start-up
    hit = places.search("springfield illinois")[0]        # name, region, country, lat, lon, population
    view = dict(cx=550, cy=330, radius=240)               # the disc on screen, in pixels
    spot = globe.project(hit.lat, hit.lon, 20, -60, **view)   # (x, y), or None behind the globe
    click = globe.inverse(*spot, 20, -60, **view)         # (lat, lon), or None outside the disc
    u, v = globe.texture_uv(*click)                       # into globe.texture(), 2048 x 1024
    pin = earth.location(*click)                          # or globe.entry("46.8797° N", "121.7269° W")
"""
import hashlib
import io
import math
import re
import struct
from typing import NamedTuple
import unicodedata
import zipfile
import zlib

import expedition_ground as earth

ATLAS = earth.ROOT/"downloads"/"atlas"
PLACES = ("ne_10m_populated_places.zip", 2811199, "cd149186f03d2603e0410da399b980a4357d0ac32d3a2305a49ed3dffcc41d7b")
TEXTURE = ("bluemarble-2048.png", 1511379, "ae6214b078ed0864c96f74bcb10ae3021f6eb116f8059797efe0fa9ea8b89d35")
STEM = "ne_10m_populated_places"
RECORDS = 7342
MOST = 50            # upper bound on one result list
LONGEST = 120        # characters in a query
FIELDS = ("NAME", "NAMEASCII", "ADM1NAME", "ADM0NAME", "LATITUDE", "LONGITUDE", "POP_MAX")


class Place(NamedTuple):
    name: str         # UTF-8, as printed
    region: str       # first-level division, empty for 119 records
    country: str
    lat: float
    lon: float
    population: int   # POP_MAX, ranking only
    plain: str        # NAMEASCII
    record: int       # position in the pinned table


# --- inputs -----------------------------------------------------------------------------------------

def pinned(pin, folder=ATLAS):
    """The whole file, or ValueError. Callers decode these bytes and never reopen the path."""
    name, size, sha = pin
    with (folder/name).open("rb") as f:
        blob = f.read(size+1)
    if len(blob) != size:
        raise ValueError(f"{name}: unexpected size")
    if hashlib.sha256(blob).hexdigest() != sha:
        raise ValueError(f"{name}: hash mismatch")
    return blob


def png_size(blob):
    if blob[:8] != b"\x89PNG\r\n\x1a\n" or blob[12:16] != b"IHDR" or blob[24:29] != b"\x08\x02\0\0\0":
        raise ValueError("Expected an 8-bit RGB PNG")
    return struct.unpack(">2I", blob[16:24])


def texture(folder=ATLAS):
    """PNG bytes of the globe colour map. Colour only: no land, height or biome meaning."""
    blob = pinned(TEXTURE, folder)
    if png_size(blob) != (2048, 1024):
        raise ValueError("Unexpected globe texture size")
    return blob


def read_places(blob, expected=RECORDS):
    """Decode the DBF straight from the ZIP bytes, one record at a time. Nothing is extracted."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.read(STEM+".cpg").strip().upper() != b"UTF-8":
            raise ValueError("Place names are not declared UTF-8")
        with z.open(STEM+".dbf") as f:
            count, head, size = struct.unpack("<4xIHH20x", f.read(32))
            if count != expected:
                raise ValueError(f"Expected {expected} records, found {count}")
            if z.getinfo(STEM+".dbf").file_size != head+count*size+1:
                raise ValueError("Unexpected table length")
            table, columns, at = f.read(head-32), {}, 1
            for i in range(0, len(table)-31, 32):
                name, width = table[i:i+11].split(b"\0")[0].decode("ascii"), table[i+16]
                columns[name] = slice(at, at+width)
                at += width
            if missing := [n for n in FIELDS if n not in columns]:
                raise ValueError(f"Missing fields {missing}")
            if at != size:
                raise ValueError("Unexpected record length")
            out = []
            for i in range(count):
                row = f.read(size)
                name, plain, region, country, lat, lon, people = (
                    " ".join(row[columns[n]].decode("utf8").strip(" \0").split()) for n in FIELDS)
                if row[:1] != b" " or not name or not country:
                    raise ValueError(f"Record {i} is deleted or has no name")
                lat, lon = earth.location(float(lat), float(lon))
                out.append(Place(name, region, country, lat, lon, max(0, int(float(people))), plain or name, i))
            f.read()      # reaching the end makes zipfile verify the CRC
    return out


def load_places(folder=ATLAS):
    return Gazetteer(read_places(pinned(PLACES, folder)))


# --- search -----------------------------------------------------------------------------------------

LETTERS = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i",
                         "ħ": "h", "ŧ": "t", "ŋ": "n", "ə": "e", "'": "", "’": "", "‘": "", "ʻ": "", "`": ""})


def fold(text):
    """Case, accents, apostrophes and punctuation removed. Words separated by one space."""
    text = unicodedata.normalize("NFKD", text.casefold()).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c)).translate(LETTERS)
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())


def initials(country):
    words = [w for w in fold(country).split() if w not in ("of", "the", "and")]
    return "".join(w[0] for w in words) if len(words) > 1 else ""


class Gazetteer:
    """Ranked search. Better name matches first, then larger places, then a fixed order."""

    def __init__(self, places):
        self.places = tuple(places)
        order = sorted(self.places, key=lambda p: (-p.population, p.name, p.region, p.country, p.record))
        self._rows = []
        for p in order:
            names = tuple(dict.fromkeys((fold(p.name), fold(p.plain))))
            area = " ".join((fold(p.region), fold(p.country)))
            self._rows.append((p, names, " "+" ".join(names), " "+area, initials(p.country)))

    def search(self, query, limit=8):
        """Up to `limit` places. "London, Ontario" and "london canada" both narrow by area."""
        if type(limit) is not int or not 1 <= limit <= MOST:
            raise ValueError(f"limit must be 1 to {MOST}")
        if not isinstance(query, str):
            raise TypeError("query must be text")
        if len(query) > LONGEST:
            return []
        name, _, rest = query.partition(",")
        name, within = fold(name), fold(rest).split()
        if not name:
            return []
        words = name.split()
        tiers = [[] for _ in range(5)]
        for place, names, text, area, short in self._rows:
            def inside(word):
                return " "+word in area or (len(word) > 1 and short.startswith(word))
            if within and not all(map(inside, within)):
                continue
            if name in names:
                tier = 0
            elif any(n.startswith(name) for n in names):
                tier = 1
            else:
                named = [" "+w in text for w in words]
                if all(named):
                    tier = 2
                elif all(n or inside(w) for n, w in zip(named, words)):
                    tier = 3 if any(named) else 4
                else:
                    continue
            tiers[tier].append(place)
            if len(tiers[0]) == limit:
                break
        return [p for tier in tiers for p in tier][:limit]


# --- coordinates ------------------------------------------------------------------------------------

NUMBER = re.compile(r"\s*([+-]?)(\d{1,3}(?:\.\d*)?|\.\d+)\s*°?\s*([NSEW]?)\s*", re.IGNORECASE | re.ASCII)


def entry(lat, lon):
    """Two typed fields to the exact landing pin. Decimal degrees, optionally with ° and N, S, E or W."""
    values = []
    for text, letters in ((lat, "NS"), (lon, "EW")):
        m = NUMBER.fullmatch(text)
        sign, number, letter = m.groups() if m else ("", "", "")
        letter = letter.upper()
        if not m or (letter and (letter not in letters or sign)):
            raise ValueError("Enter decimal degrees, for example 54.5775 and -3.3512.")
        values.append(-float(number) if sign == "-" or letter in ("S", "W") else float(number))
    return earth.location(*values)


# --- projection -------------------------------------------------------------------------------------

EDGE = 1e-12      # rounding allowance at the limb, in radii


def wrap(lon):
    """Longitude in [-180, 180), matching expedition_ground.location."""
    lon = math.fmod(lon, 360.)
    lon = lon-360. if lon >= 180. else lon+360. if lon < -180. else lon
    return -180. if lon >= 180. else lon


def _check(lat, lon, *rest):
    if not all(map(math.isfinite, (lat, lon, *rest))) or not -90 <= lat <= 90:
        raise ValueError("Use a latitude from -90 to 90 and finite numbers")


def project(lat, lon, centre_lat, centre_lon, cx, cy, radius):
    """Screen position of a point on the globe seen from above the centre, or None on the far side."""
    _check(lat, lon, cx, cy, radius)
    _check(centre_lat, centre_lon)
    if radius <= 0:
        raise ValueError("The globe needs a positive radius")
    a, b, d = math.radians(lat), math.radians(centre_lat), math.radians(wrap(lon)-wrap(centre_lon))
    east = math.cos(a)*math.sin(d)
    north = math.cos(b)*math.sin(a)-math.sin(b)*math.cos(a)*math.cos(d)
    towards = math.sin(b)*math.sin(a)+math.cos(b)*math.cos(a)*math.cos(d)
    return None if towards < -EDGE else (cx+radius*east, cy-radius*north)


def inverse(x, y, centre_lat, centre_lon, cx, cy, radius):
    """Latitude and longitude under a screen position, or None outside the disc."""
    _check(centre_lat, centre_lon, x, y, cx, cy, radius)
    if radius <= 0:
        raise ValueError("The globe needs a positive radius")
    east, north = (x-cx)/radius, (cy-y)/radius
    left = 1.-east*east-north*north
    if left < -EDGE:
        return None
    towards, b = math.sqrt(max(0., left)), math.radians(centre_lat)
    up = math.cos(b)*north+math.sin(b)*towards            # along the polar axis
    out = math.cos(b)*towards-math.sin(b)*north           # in the equatorial plane, centre meridian
    flat = math.hypot(east, out)
    turn = math.degrees(math.atan2(east, out)) if flat > 1e-15 else 0.      # longitude is free at a pole
    return math.degrees(math.atan2(up, flat)), wrap(wrap(centre_lon)+turn)


def texture_uv(lat, lon):
    """Texture coordinates: u in [0, 1) from 180 W eastwards, v from the north pole down."""
    _check(lat, lon)
    return (wrap(lon)+180.)/360. % 1., (90.-lat)/180.
