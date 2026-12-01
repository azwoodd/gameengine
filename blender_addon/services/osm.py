# SPDX-License-Identifier: GPL-3.0-or-later
"""OpenStreetMap import (V1.2): a user-downloaded .osm XML file (openstreetmap.org > Export) to editable
building footprints and road centrelines in the world's authoring frame.

Pure Python (no bpy, no pyproj): tests/test_osm.py. Coordinates: WGS84 lat/lon -> OSGB36 by the Ordnance
Survey 7-parameter Helmert transformation, then the OS National Grid Transverse Mercator projection
(EPSG:27700). Accuracy of the Helmert step is about 5 m (OS: "A guide to coordinate systems in Great
Britain"); the OSTN15 grid would be needed for better - align by eye in Blender if needed.

Data licence: OSM data is (c) OpenStreetMap contributors under the ODbL 1.0. The importer records
provenance (source/osm_provenance.json); a published game must credit OpenStreetMap contributors.
"""
import hashlib
import math
import xml.etree.ElementTree as ET

MAX_BYTES = 200 << 20
MAX_BUILDINGS = 20000
MAX_ROADS = 20000
DEFAULT_LEVEL_M = 3.0
DEFAULT_BUILDING_M = 9.0
ROAD_WIDTHS = {"motorway": 11.0, "trunk": 10.0, "primary": 9.0, "secondary": 7.3, "tertiary": 6.5,
               "unclassified": 6.0, "residential": 6.0, "living_street": 5.0, "service": 4.0, "pedestrian": 5.0,
               "motorway_link": 6.0, "trunk_link": 6.0, "primary_link": 6.0, "secondary_link": 6.0, "tertiary_link": 6.0}


# ---- WGS84 -> OSGB36 National Grid -------------------------------------------------------------------------
def _to_cartesian(lat, lon, h, a, b):
    e2 = 1 - (b * b) / (a * a)
    s = math.sin(lat)
    nu = a / math.sqrt(1 - e2 * s * s)
    return ((nu + h) * math.cos(lat) * math.cos(lon), (nu + h) * math.cos(lat) * math.sin(lon), ((1 - e2) * nu + h) * s)


def _to_geodetic(x, y, z, a, b):
    e2 = 1 - (b * b) / (a * a)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(10):
        nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        lat = math.atan2(z + e2 * nu * math.sin(lat), p)
    return lat, math.atan2(y, x)


def wgs84_to_bng(lat_deg, lon_deg):
    """(easting, northing) in metres, EPSG:27700, via the OS Helmert transformation (about 5 m)."""
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    x, y, z = _to_cartesian(lat, lon, 0.0, 6378137.000, 6356752.3141)  # GRS80/WGS84
    tx, ty, tz = -446.448, 125.157, -542.060
    s = 20.4894e-6
    rx, ry, rz = (math.radians(v / 3600) for v in (-0.1502, -0.2470, -0.8421))
    x2 = tx + (1 + s) * x - rz * y + ry * z
    y2 = ty + rz * x + (1 + s) * y - rx * z
    z2 = tz - ry * x + rx * y + (1 + s) * z
    a, b = 6377563.396, 6356256.909  # Airy 1830
    lat, lon = _to_geodetic(x2, y2, z2, a, b)
    F0, lat0, lon0, N0, E0 = 0.9996012717, math.radians(49), math.radians(-2), -100000, 400000
    e2 = 1 - (b * b) / (a * a)
    n = (a - b) / (a + b)
    sl, cl = math.sin(lat), math.cos(lat)
    nu = a * F0 / math.sqrt(1 - e2 * sl * sl)
    rho = a * F0 * (1 - e2) / (1 - e2 * sl * sl) ** 1.5
    eta2 = nu / rho - 1
    dlat, slat = lat - lat0, lat + lat0
    M = b * F0 * ((1 + n + 1.25 * n ** 2 + 1.25 * n ** 3) * dlat
                  - (3 * n + 3 * n ** 2 + 21 / 8 * n ** 3) * math.sin(dlat) * math.cos(slat)
                  + (15 / 8 * n ** 2 + 15 / 8 * n ** 3) * math.sin(2 * dlat) * math.cos(2 * slat)
                  - 35 / 24 * n ** 3 * math.sin(3 * dlat) * math.cos(3 * slat))
    t2 = math.tan(lat) ** 2
    I = M + N0
    II = nu / 2 * sl * cl
    III = nu / 24 * sl * cl ** 3 * (5 - t2 + 9 * eta2)
    IIIA = nu / 720 * sl * cl ** 5 * (61 - 58 * t2 + t2 * t2)
    IV = nu * cl
    V = nu / 6 * cl ** 3 * (nu / rho - t2)
    VI = nu / 120 * cl ** 5 * (5 - 18 * t2 + t2 * t2 + 14 * eta2 - 58 * t2 * eta2)
    dl = lon - lon0
    N = I + II * dl ** 2 + III * dl ** 4 + IIIA * dl ** 6
    E = E0 + IV * dl + V * dl ** 3 + VI * dl ** 5
    return E, N


# ---- OSM parsing --------------------------------------------------------------------------------------------
def _num(text):
    """Leading number of an OSM value ('12', '12.5 m', '12;14' -> 12.0); None when absent/invalid."""
    if not text:
        return None
    t = text.strip().split(";")[0].replace(",", ".")
    num = ""
    for ch in t:
        if ch.isdigit() or ch in ".-":
            num += ch
        else:
            break
    try:
        v = float(num)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


RAILWAYS = {"rail", "light_rail", "tram", "subway", "narrow_gauge", "funicular", "monorail", "preserved"}
BRIDGE_VALUES = {"yes", "viaduct", "aqueduct", "boardwalk", "cantilever", "covered", "movable", "trestle",
                 "simple_brunnel"}
TUNNEL_VALUES = {"yes", "building_passage", "culvert", "avalanche_protector"}


def building_height(tags):
    return building_height_source(tags)[0]


def building_height_source(tags):
    """(height m, source): 'height tag', 'levels tag' or 'default' - V1.3 records where a height came from, so
    LiDAR (DSM - DTM) can replace guesses but never an explicit survey tag."""
    h = _num(tags.get("height"))
    if h is not None and 2.0 <= h <= 600.0:
        return h, "height tag"
    levels = _num(tags.get("building:levels"))
    if levels is not None and 1 <= levels <= 200:
        return levels * DEFAULT_LEVEL_M + (1.5 if tags.get("roof:shape") not in (None, "flat") else 0.5), "levels tag"
    return DEFAULT_BUILDING_M, "default"


def structure(tags):
    """('bridge' | 'tunnel' | None, layer int) of a highway or railway way (V1.3, brief §9: grade-separated
    infrastructure is not draped on the terrain)."""
    try:
        layer = int(float((tags.get("layer") or "0").split(";")[0]))
    except ValueError:
        layer = 0
    layer = max(-5, min(5, layer))
    if (tags.get("bridge") or "").strip().lower() in BRIDGE_VALUES or tags.get("man_made") == "bridge":
        return "bridge", layer
    if (tags.get("tunnel") or "").strip().lower() in TUNNEL_VALUES or tags.get("covered") == "yes" and layer < 0:
        return "tunnel", layer
    return None, layer


def deck_profile(points, z_start, z_end):
    """Heights along a bridge deck: straight between the abutment heights by arc length (a deck does not follow
    the ground it spans)."""
    if len(points) < 2:
        return [z_start] * len(points)
    d = [0.0]
    for a, b in zip(points, points[1:]):
        d.append(d[-1] + math.dist(a[:2], b[:2]))
    total = d[-1] or 1.0
    return [z_start + (z_end - z_start) * s / total for s in d]


def estimated_height(osm_height, source, dsm_height, min_dsm=2.5):
    """(height, source, note): an explicit height tag is kept (a disagreeing DSM is noted); levels-derived and
    default heights are replaced by the LiDAR estimate when there is one."""
    if dsm_height is None or dsm_height < min_dsm:
        return osm_height, source, None
    if source == "height tag":
        note = None
        if abs(osm_height - dsm_height) > max(3.0, 0.35 * dsm_height):
            note = f"height tag {osm_height:.1f} m disagrees with LiDAR {dsm_height:.1f} m"
        return osm_height, source, note
    return round(dsm_height, 2), "LiDAR DSM - DTM", None


def parse(data, origin_e, origin_n, include_footways=False):
    """Parse OSM XML bytes. Returns {"buildings": [{"id", "points" [(x, y)] ccw, "height", "name"}],
    "roads": [{"id", "points" [(x, y)], "highway", "width", "name"}], "bounds", "sha256", "warnings"}.
    Points are in the authoring frame (metres east/north of the world origin)."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"OSM file is larger than {MAX_BYTES >> 20} MiB; export a smaller area")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"not an OSM XML file: {error}") from error
    if root.tag != "osm":
        raise ValueError("not an OSM XML file (root element is not <osm>)")
    nodes = {}
    for nd in root.iter("node"):
        try:
            e, n = wgs84_to_bng(float(nd.get("lat")), float(nd.get("lon")))
        except (TypeError, ValueError):
            continue
        nodes[nd.get("id")] = (round(e - origin_e, 3), round(n - origin_n, 3))
    buildings, roads, railways, warnings = [], [], [], []
    for way in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        refs = [nd.get("ref") for nd in way.findall("nd")]
        pts = [nodes[r] for r in refs if r in nodes]
        if len(pts) != len(refs):
            warnings.append(f"way {way.get('id')}: {len(refs) - len(pts)} node(s) outside the export, skipped")
            continue
        if "building" in tags and tags.get("building") != "no":
            if len(pts) < 4 or pts[0] != pts[-1]:
                continue
            ring = pts[:-1]
            area = 0.5 * sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring)))
            if abs(area) < 4.0:
                continue
            if area < 0:
                ring = ring[::-1]
            if len(buildings) < MAX_BUILDINGS:
                levels = _num(tags.get("building:levels"))
                roof_h = _num(tags.get("roof:height"))
                height, hsrc = building_height_source(tags)
                buildings.append({"id": way.get("id"), "points": ring, "height": round(height, 2), "height_source": hsrc,
                                  "name": tags.get("name") or tags.get("addr:housename") or "",
                                  "levels": int(levels) if levels is not None and 1 <= levels <= 200 else None,
                                  "roof": (tags.get("roof:shape") or "flat").strip().lower(),
                                  "roof_height": roof_h if roof_h is not None and 0 < roof_h < 60 else None,
                                  "kind": (tags.get("building") or "yes").strip().lower(),
                                  "material": (tags.get("building:material") or "").strip().lower(),
                                  "shop": bool(tags.get("shop") or tags.get("amenity") in ("cafe", "restaurant", "pub", "bank", "pharmacy", "fast_food", "bar"))})
        elif tags.get("railway") in RAILWAYS:
            if len(pts) >= 2:
                kind, layer = structure(tags)
                tracks = _num(tags.get("tracks"))
                tracks = int(tracks) if tracks and 1 <= tracks <= 8 else 1
                railways.append({"id": way.get("id"), "points": pts, "railway": tags["railway"], "tracks": tracks,
                                 "gauge_mm": _num(tags.get("gauge")) or 1435.0, "structure": kind, "layer": layer,
                                 "width": round(3.4 + 4.0 * (tracks - 1), 2), "name": tags.get("name") or "",
                                 "usage": tags.get("usage") or ""})
        elif "highway" in tags:
            hw = tags["highway"]
            if hw in ("footway", "path", "cycleway", "steps", "bridleway", "track") and not include_footways:
                continue
            if hw not in ROAD_WIDTHS and hw not in ("footway", "path", "cycleway", "steps", "bridleway", "track"):
                continue
            if len(pts) >= 2 and len(roads) < MAX_ROADS:
                width = _num(tags.get("width")) or ROAD_WIDTHS.get(hw, 2.0)
                ow = (tags.get("oneway") or "").strip().lower()
                oneway = ow in ("yes", "1", "true", "-1") or (hw in ("motorway", "motorway_link") and ow != "no") \
                    or tags.get("junction") == "roundabout"
                if ow == "-1":
                    pts = pts[::-1]  # oneway=-1: traffic runs against the way's direction
                kind, layer = structure(tags)
                roads.append({"id": way.get("id"), "points": pts, "highway": hw, "width": round(min(max(width, 2.0), 30.0), 2),
                              "name": tags.get("name") or "", "oneway": oneway, "structure": kind, "layer": layer})
    xs = [p[0] for p in nodes.values()] or [0.0]
    ys = [p[1] for p in nodes.values()] or [0.0]
    return {"buildings": buildings, "roads": roads, "railways": railways, "bounds": (min(xs), min(ys), max(xs), max(ys)),
            "sha256": hashlib.sha256(data).hexdigest(), "warnings": warnings[:50]}


def centre_bng(data, snap=10.0):
    """National Grid (easting, northing) of the centre of the export's nodes, snapped to `snap` metres - a
    world origin that keeps the imported coordinates small. Also checks the area lies in or near Great
    Britain (the National Grid is only valid there). Raises ValueError."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"OSM file is larger than {MAX_BYTES >> 20} MiB; export a smaller area")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"not an OSM XML file: {error}") from error
    lats, lons = [], []
    for nd in root.iter("node"):
        try:
            lats.append(float(nd.get("lat")))
            lons.append(float(nd.get("lon")))
        except (TypeError, ValueError):
            continue
    if not lats:
        raise ValueError("the OSM file has no nodes")
    lat, lon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
    if not (49.0 <= lat <= 61.5 and -9.0 <= lon <= 2.5):
        raise ValueError(f"the area ({lat:.3f}, {lon:.3f}) is outside Great Britain: the world's British National "
                         "Grid frame would distort it (other regions are not supported yet)")
    e, n = wgs84_to_bng(lat, lon)
    return round(e / snap) * snap, round(n / snap) * snap


def provenance(filename, result):
    return {"source": "OpenStreetMap (user export)", "file": filename, "sha256": result["sha256"],
            "licence": "ODbL-1.0", "attribution": "(c) OpenStreetMap contributors",
            "crs": "WGS84 -> EPSG:27700 by OS 7-parameter Helmert + OSGB TM (about 5 m); OSTN15 not applied",
            "buildings": len(result["buildings"]), "roads": len(result["roads"]),
            "railways": len(result.get("railways", []))}


# ---- V1.3: boundary handling (brief §9) ------------------------------------------------------------------
def clip_polyline(points, box):
    """Pieces of the plan polyline inside box (x0, y0, x1, y1) - Liang-Barsky per segment, consecutive inside
    segments joined. A road running far outside the imported area becomes the part(s) inside it."""
    x0, y0, x1, y1 = box
    pieces, cur = [], []
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t0, t1 = 0.0, 1.0
        ok = True
        for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
            if abs(p) < 1e-12:
                if q < 0:
                    ok = False
                    break
                continue
            r = q / p
            if p < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                ok = False
                break
        if not ok:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        pa = (a[0] + dx * t0, a[1] + dy * t0)
        pb = (a[0] + dx * t1, a[1] + dy * t1)
        if cur and math.dist(cur[-1], pa) < 1e-6:
            cur.append(pb)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [pa, pb]
        if t1 < 1.0:  # leaves the box inside this segment
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return [p for p in pieces if sum(math.dist(u, v) for u, v in zip(p, p[1:])) > 0.5]


def inside_box(points, box, how="centroid"):
    """True when the footprint belongs to the area: its centroid ('centroid') or every corner ('all') inside."""
    x0, y0, x1, y1 = box
    if how == "all":
        return all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in points)
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    return x0 <= cx <= x1 and y0 <= cy <= y1
