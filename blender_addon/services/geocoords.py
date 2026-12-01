# SPDX-License-Identifier: GPL-3.0-or-later
"""Coordinates and area estimates for creating and expanding geographic projects (V1.4 brief §9). Pure Python
(no bpy, no pyproj): tests/test_geocoords.py.

  latlon_to_bng / bng_to_latlon   WGS84 <-> British National Grid (OSGB36 / EPSG:27700) with the Ordnance Survey
                                  7-parameter Helmert transformation and the Transverse Mercator projection.
                                  Accurate to a few metres - for previews and picking an area only; acquisition
                                  uses pyproj (OSTN15 where installed), as before.
  parse_grid_ref / grid_ref       OS grid references ("SJ 83797 97561", "SJ8397")
  parse_location                  free text: "53.4757, -2.2549", "383250 397625", a grid reference
  area_report                     chunk count, area, terrain vertices, disk / memory / time estimates
"""
import math
import re

# Ellipsoids
AIRY = (6377563.396, 6356256.909)
GRS80 = (6378137.000, 6356752.3141)
# National Grid projection
F0, LAT0, LON0, E0, N0 = 0.9996012717, math.radians(49.0), math.radians(-2.0), 400000.0, -100000.0
# OS Helmert WGS84 -> OSGB36 (tx, ty, tz m; s ppm; rx, ry, rz arc-seconds)
HELMERT = (-446.448, 125.157, -542.060, 20.4894, -0.1502, -0.2470, -0.8421)
LETTERS = "ABCDEFGHJKLMNOPQRSTUVWXYZ"           # no I


def _to_cartesian(lat, lon, h, ell):
    a, b = ell
    e2 = 1 - (b * b) / (a * a)
    nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    return ((nu + h) * math.cos(lat) * math.cos(lon), (nu + h) * math.cos(lat) * math.sin(lon),
            ((1 - e2) * nu + h) * math.sin(lat))


def _from_cartesian(x, y, z, ell):
    a, b = ell
    e2 = 1 - (b * b) / (a * a)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(10):
        nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        lat = math.atan2(z + e2 * nu * math.sin(lat), p)
    return lat, math.atan2(y, x)


def _helmert(x, y, z, sign=1.0):
    tx, ty, tz, s, rx, ry, rz = (sign * v for v in HELMERT)
    s = s * 1e-6
    rx, ry, rz = (math.radians(v / 3600.0) for v in (rx, ry, rz))
    return (tx + (1 + s) * x - rz * y + ry * z, ty + rz * x + (1 + s) * y - rx * z,
            tz - ry * x + rx * y + (1 + s) * z)


def _meridional(lat):
    a, b = AIRY
    n = (a - b) / (a + b)
    d, s = lat - LAT0, lat + LAT0
    return b * F0 * ((1 + n + 5 / 4 * n ** 2 + 5 / 4 * n ** 3) * d
                     - (3 * n + 3 * n ** 2 + 21 / 8 * n ** 3) * math.sin(d) * math.cos(s)
                     + (15 / 8 * n ** 2 + 15 / 8 * n ** 3) * math.sin(2 * d) * math.cos(2 * s)
                     - 35 / 24 * n ** 3 * math.sin(3 * d) * math.cos(3 * s))


def _tm_forward(lat, lon):
    a, b = AIRY
    e2 = 1 - (b * b) / (a * a)
    sl, cl, tl = math.sin(lat), math.cos(lat), math.tan(lat)
    nu = a * F0 / math.sqrt(1 - e2 * sl * sl)
    rho = a * F0 * (1 - e2) / (1 - e2 * sl * sl) ** 1.5
    eta2 = nu / rho - 1
    m = _meridional(lat)
    i = m + N0
    ii = nu / 2 * sl * cl
    iii = nu / 24 * sl * cl ** 3 * (5 - tl ** 2 + 9 * eta2)
    iiia = nu / 720 * sl * cl ** 5 * (61 - 58 * tl ** 2 + tl ** 4)
    iv = nu * cl
    v = nu / 6 * cl ** 3 * (nu / rho - tl ** 2)
    vi = nu / 120 * cl ** 5 * (5 - 18 * tl ** 2 + tl ** 4 + 14 * eta2 - 58 * tl ** 2 * eta2)
    dl = lon - LON0
    return (E0 + iv * dl + v * dl ** 3 + vi * dl ** 5,
            i + ii * dl ** 2 + iii * dl ** 4 + iiia * dl ** 6)


def _tm_inverse(e, n):
    a, b = AIRY
    e2 = 1 - (b * b) / (a * a)
    lat, m = LAT0, 0.0
    while True:
        lat = (n - N0 - m) / (a * F0) + lat
        m = _meridional(lat)
        if abs(n - N0 - m) < 1e-5:
            break
    sl, cl, tl = math.sin(lat), math.cos(lat), math.tan(lat)
    nu = a * F0 / math.sqrt(1 - e2 * sl * sl)
    rho = a * F0 * (1 - e2) / (1 - e2 * sl * sl) ** 1.5
    eta2 = nu / rho - 1
    vii = tl / (2 * rho * nu)
    viii = tl / (24 * rho * nu ** 3) * (5 + 3 * tl ** 2 + eta2 - 9 * tl ** 2 * eta2)
    ix = tl / (720 * rho * nu ** 5) * (61 + 90 * tl ** 2 + 45 * tl ** 4)
    x = 1 / (cl * nu)
    xi = 1 / (cl * 6 * nu ** 3) * (nu / rho + 2 * tl ** 2)
    xii = 1 / (cl * 120 * nu ** 5) * (5 + 28 * tl ** 2 + 24 * tl ** 4)
    xiia = 1 / (cl * 5040 * nu ** 7) * (61 + 662 * tl ** 2 + 1320 * tl ** 4 + 720 * tl ** 6)
    de = e - E0
    return (lat - vii * de ** 2 + viii * de ** 4 - ix * de ** 6,
            LON0 + x * de - xi * de ** 3 + xii * de ** 5 - xiia * de ** 7)


def latlon_to_bng(lat, lon):
    """WGS84 degrees -> (easting, northing) metres."""
    x, y, z = _to_cartesian(math.radians(lat), math.radians(lon), 0.0, GRS80)
    x, y, z = _helmert(x, y, z, 1.0)
    la, lo = _from_cartesian(x, y, z, AIRY)
    return _tm_forward(la, lo)


def bng_to_latlon(e, n):
    """(easting, northing) metres -> WGS84 degrees (lat, lon)."""
    la, lo = _tm_inverse(e, n)
    x, y, z = _to_cartesian(la, lo, 0.0, AIRY)
    x, y, z = _helmert(x, y, z, -1.0)
    la, lo = _from_cartesian(x, y, z, GRS80)
    return math.degrees(la), math.degrees(lo)


# ---- OS grid references ------------------------------------------------------------------------------------
def parse_grid_ref(text):
    """'SJ 83797 97561' / 'SJ8397' -> (easting, northing) of the square's south-west corner (metres), or None."""
    t = re.sub(r"\s+", "", text or "").upper()
    m = re.fullmatch(r"([A-HJ-Z])([A-HJ-Z])(\d*)", t)
    if not m or len(m.group(3)) % 2 or len(m.group(3)) > 10:
        return None
    l1, l2 = LETTERS.index(m.group(1)), LETTERS.index(m.group(2))
    e100 = ((l1 - 2) % 5) * 5 + (l2 % 5)
    n100 = (19 - (l1 // 5) * 5) - (l2 // 5)
    digits = m.group(3)
    k = len(digits) // 2
    scale = 10 ** (5 - k) if k else 100000
    e = e100 * 100000 + (int(digits[:k]) * scale if k else 0)
    n = n100 * 100000 + (int(digits[k:]) * scale if k else 0)
    if not (0 <= e < 700000 and 0 <= n < 1300000):
        return None
    return float(e), float(n)


def grid_ref(e, n, digits=10):
    e100, n100 = int(e // 100000), int(n // 100000)
    if not (0 <= e100 < 7 and 0 <= n100 < 13):
        return None
    l1 = (19 - n100) - (19 - n100) % 5 + (e100 + 10) // 5
    l2 = ((19 - n100) * 5) % 25 + e100 % 5
    k = digits // 2
    ee = int((e % 100000) // 10 ** (5 - k))
    nn = int((n % 100000) // 10 ** (5 - k))
    return f"{LETTERS[l1]}{LETTERS[l2]} {ee:0{k}d} {nn:0{k}d}"


def parse_location(text):
    """(easting, northing, how) from free text, or None. Accepts "lat, lon" (WGS84 degrees), "E N" (metres) and
    OS grid references."""
    t = (text or "").strip()
    g = parse_grid_ref(t)
    if g:
        return g[0], g[1], "OS grid reference"
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", t)]
    if len(nums) == 2:
        a, b = nums
        if -90 <= a <= 90 and -180 <= b <= 180 and (abs(a) > 40 or "." in t):
            e, n = latlon_to_bng(a, b)
            return e, n, "latitude/longitude (WGS84)"
        if 0 <= a < 700000 and 0 <= b < 1300000:
            return a, b, "British National Grid"
    return None


def acquisition_box(min_e, min_n, max_e, max_n, chunk_m=250, buffer_m=25, margin_m=100):
    """The BNG box Acquire requests for an area (geo_worker/acquire.py acquisition_bounds): the area snapped to
    whole chunks, plus the chunk buffer and the acquisition margin."""
    oe, on = math.floor(min_e / chunk_m) * chunk_m, math.floor(min_n / chunk_m) * chunk_m
    ee = oe + math.ceil((max_e - oe) / chunk_m) * chunk_m
    en = on + math.ceil((max_n - on) / chunk_m) * chunk_m
    m = buffer_m + margin_m
    return [oe - m, on - m, ee + m, en + m]


def wgs84_bbox(box, steps=16):
    """[min lon, min lat, max lon, max lat] enclosing a BNG box (edges sampled, like acquire.bng_to_wgs84_bbox)."""
    lats, lons = [], []
    for k in range(steps + 1):
        f = k / steps
        for e, n in ((box[0] + f * (box[2] - box[0]), box[1]), (box[0] + f * (box[2] - box[0]), box[3]),
                     (box[0], box[1] + f * (box[3] - box[1])), (box[2], box[1] + f * (box[3] - box[1]))):
            la, lo = bng_to_latlon(e, n)
            lats.append(la)
            lons.append(lo)
    return [min(lons), min(lats), max(lons), max(lats)]


def parse_nominatim(text):
    """[(label, lat, lon)] from an OpenStreetMap Nominatim jsonv2 search response."""
    import json
    out = []
    for item in json.loads(text or "[]"):
        try:
            out.append((str(item.get("display_name", ""))[:160], float(item["lat"]), float(item["lon"])))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


# ---- estimates ---------------------------------------------------------------------------------------------
# From the validated Castlefield chunks (V1.3/V1.4): per 250 m chunk at 1 m terrain spacing, full procedural mode.
PER_CHUNK = {"disk_mib": 28.0, "terrain_vertices": 63000, "blender_mib": 120.0, "generate_s": 30.0,
             "overview_vertices": 1300}
MODE_FACTOR = {"full": 1.0, "blockout": 0.6, "reference": 0.4, "terrain": 0.35}


def area_report(min_e, min_n, max_e, max_n, chunk_m=250, spacing=1.0, mode="full"):
    """Numbers for the project dialog: chunks, area, corners in lat/lon, estimates (rough: building density and
    terrain vary)."""
    origin_e = math.floor(min_e / chunk_m) * chunk_m
    origin_n = math.floor(min_n / chunk_m) * chunk_m
    ni = math.ceil((max_e - origin_e) / chunk_m)
    nj = math.ceil((max_n - origin_n) / chunk_m)
    chunks = ni * nj
    scale = (chunk_m / 250.0) ** 2 / (spacing * spacing)
    f = MODE_FACTOR.get(mode, 1.0)
    sw = bng_to_latlon(min_e, min_n)
    ne = bng_to_latlon(max_e, max_n)
    centre = bng_to_latlon((min_e + max_e) / 2, (min_n + max_n) / 2)
    terrain = int(chunks * PER_CHUNK["terrain_vertices"] * scale)
    return {"chunks": chunks, "grid": (ni, nj), "area_km2": (max_e - min_e) * (max_n - min_n) / 1e6,
            "snapped": (origin_e, origin_n, origin_e + ni * chunk_m, origin_n + nj * chunk_m),
            "sw_latlon": sw, "ne_latlon": ne, "centre_latlon": centre,
            "grid_ref": grid_ref((min_e + max_e) / 2, (min_n + max_n) / 2, 8),
            "terrain_vertices": terrain,
            "disk_mib": chunks * PER_CHUNK["disk_mib"] * f * max(scale, 0.25),
            "blender_full_mib": chunks * PER_CHUNK["blender_mib"] * f * max(scale, 0.25),
            "overview_vertices": chunks * PER_CHUNK["overview_vertices"],
            "generate_min": chunks * PER_CHUNK["generate_s"] * f * max(scale, 0.25) / 60.0,
            "england": in_england_approx(*centre)}


# Rough outline of England (lat, lon) for the "EA LiDAR covers England" note - not a boundary dataset.
ENGLAND = [(55.81, -2.03), (55.0, -1.4), (54.0, -0.1), (53.0, 0.4), (52.9, 1.8), (51.4, 1.45), (50.9, 1.0),
           (50.7, -1.1), (50.5, -3.5), (49.95, -5.7), (50.6, -5.0), (51.2, -4.2), (51.4, -3.1), (51.7, -2.65),
           (52.2, -3.0), (52.6, -3.1), (53.0, -3.0), (53.4, -3.05), (53.75, -3.05), (54.5, -3.6), (54.95, -3.1),
           (55.81, -2.03)]


def in_england_approx(lat, lon):
    inside = False
    pts = ENGLAND
    for k in range(len(pts) - 1):
        (y0, x0), (y1, x1) = pts[k], pts[k + 1]
        if (y0 > lat) != (y1 > lat) and lon < (x1 - x0) * (lat - y0) / (y1 - y0) + x0:
            inside = not inside
    return inside


def describe(report):
    r = report
    lat, lon = r["centre_latlon"]
    lines = [f"{r['chunks']} chunk(s) ({r['grid'][0]} x {r['grid'][1]}), {r['area_km2']:.2f} km2; centre "
             f"{lat:.5f}, {lon:.5f} ({r['grid_ref']})",
             f"terrain about {r['terrain_vertices'] / 1e6:.2f} M vertices at full detail; overview "
             f"{r['overview_vertices']} vertices",
             f"estimates: {r['disk_mib']:.0f} MiB on disk, {r['blender_full_mib']:.0f} MiB in Blender with every chunk "
             f"loaded, about {r['generate_min']:.0f} min to generate"]
    if not r["england"]:
        lines.append("outside England (approximately): Environment Agency LiDAR covers England only")
    return lines
