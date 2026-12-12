"""Loweswater WP2. Produce an uncorrected surface preview, never a playable ground pack.

Run with guarded Python -I -B. The analysis rectangle is specified in BNG. The only
authoritative sample positions come from the compiled forge bridge. Neither EA
nor the OS validation grids are inputs to this module.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import warnings
import xml.etree.ElementTree as ET

import numpy as np
import pyproj
from pyproj.enums import TransformDirection
from pyproj.transformer import TransformerGroup
import rasterio
from rasterio.windows import Window, from_bounds

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]/"scripts"/"worldforge"))
import fetch_m2_data as acquisition
from elevation import GeographicWindow, lon_lat
import pack

ANALYSIS_CENTRE = (312200, 521200)
# The original north edge clipped the lake. Keep the approved analysis window fixed.
CENTRE = (312300, 521450)
PLAY = 1000
BAND = 500
ANALYSIS = 4200
H = "EGM2008 orthometric m"
N = "EGM2008 undulation m"
SAMPLES = np.dtype([("key", "<u8"), ("xyz", "<f8", (3,))])
DEM_NOTICE = ("produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence "
              "and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; "
              "all rights reserved")
DISCLAIMER = ("The organisations in charge of the Copernicus programme by law or by delegation do "
              "not incur any liability for any use of the Copernicus WorldDEM-30")


def projection():
    """Pin OSGB36 transform (6) even on machines with OSTN15 installed for validation."""
    pyproj.network.set_network_enabled(False)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", "Best transformation is not available due to missing Grid")
        group = TransformerGroup(27700, 4326, always_xy=True, allow_ballpark=False)
    for tr in group.transformers:
        if "OSGB36 to WGS 84 (6)" in tr.description and not any(op.grids for op in tr.operations):
            return tr
    raise ValueError("required grid-free OSGB36 transform unavailable")


def corners(tr, half):
    centre = ANALYSIS_CENTRE if half == ANALYSIS else CENTRE
    return [tr.transform(centre[0]+dx, centre[1]+dy, errcheck=True)
            for dx in (-half, half) for dy in (-half, half)]


def keys_for(exe, tr):
    return pack.rectangle([pack.locate(exe, lat, lon) for lon, lat in corners(tr, PLAY+BAND)])


def verified_inputs(root, datasets, *, south=False):
    """Accept only the exact production allowlist. Re-read bytes before opening any raster.
    south=True also requires the D-28 southern canopy objects (dataset 4), verified the same way."""
    if not set(datasets) <= {"1", "2", "3", "4"}:
        raise ValueError("validation or unapproved input")
    if south and "4" not in datasets:
        raise ValueError("the southern canopy objects belong to dataset 4")
    root = root.resolve(strict=True)
    manifest = root/"manifest.json"
    if manifest.is_symlink() or manifest.stat().st_size > 1024**2:
        raise ValueError("unexpected manifest")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    if record.get("version") != 1:
        raise ValueError("unknown acquisition version")
    hashes = {}
    specs = list(acquisition.sources()) + (list(acquisition.southern_sources()) if south else [])
    for spec in specs:
        if spec.dataset not in datasets:
            continue
        path = root/spec.key
        item = record["files"].get(spec.key, {})
        if (path.resolve(strict=True) != path or item.get("role") != "production" or
                item.get("dataset") != spec.dataset or item.get("url") != spec.url or
                item.get("bytes") != spec.size or path.stat().st_size != spec.size):
            raise ValueError("source identity mismatch for "+spec.key)
        with path.open("rb") as f:
            sha = acquisition.checked_bytes(f, spec)
        if sha != item.get("sha256"):
            raise ValueError("source digest mismatch for "+spec.key)
        hashes[spec.key] = sha
    return hashes


def footprint_counts(src, tr, half):
    """Count 20 m BNG cell centres strictly beyond each edge. Ignore internal cloud/nodata holes."""
    if (src.crs is None or src.count != 1 or src.transform.a <= 0 or src.transform.e >= 0 or
            src.transform.b != 0 or src.transform.d != 0):
        raise ValueError("unrecognised canopy raster footprint")
    offsets = np.arange(-half+10, half, 20)
    centre = ANALYSIS_CENTRE if half == ANALYSIS else CENTRE
    east, north = np.meshgrid(centre[0]+offsets, centre[1]+offsets)
    lon, lat = tr.transform(east, north, errcheck=True)
    mapper = pyproj.Transformer.from_crs(4326, src.crs, always_xy=True, allow_ballpark=False)
    x, y = mapper.transform(lon, lat, errcheck=True)
    b = src.bounds
    inside_x = (x >= b.left) & (x < b.right)
    inside_y = (y > b.bottom) & (y <= b.top)
    total = x.size
    inside = int(np.count_nonzero(inside_x & inside_y))
    south = int(np.count_nonzero(inside_x & (y < b.bottom)))
    if not inside or inside + south != total:
        raise ValueError("footprint differs from expected north tile with possible southern gap")
    return total, south


def canopy_footprint(root):
    hashes = verified_inputs(root, {"4"})
    name = "4/031311031.tif"
    tr = projection()
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"):
        with rasterio.open(root/name, driver="GTiff") as src:
            play, play_south = footprint_counts(src, tr, PLAY)
            analysis, south = footprint_counts(src, tr, ANALYSIS)
            return {"sha256": hashes[name], "bounds": tuple(src.bounds), "crs": str(src.crs),
                    "play_total": play, "play_south": play_south,
                    "analysis_total": analysis, "analysis_south": south}


def check_vertical(xml):
    if len(xml) > 128*1024 or b"<!DOCTYPE" in xml.upper():
        raise ValueError("unexpected provider XML")
    root = ET.fromstring(xml)
    # This provider uses both the short descriptive label "Geoid EGM08"
    # and the full GML datum. Require the vertical CRS and datum together.
    ns = "{http://www.opengis.net/gml}"
    refs = list(root.iter(ns+"VerticalCRS"))
    names = [el.text for ref in refs for datum in ref.iter(ns+"VerticalDatum")
             for el in datum.iter(ns+"name")]
    labels = [(el.text or "").strip() for el in root.iter() if "EGM" in (el.text or "").upper()]
    if (len(refs) != 1 or refs[0].get(ns+"id") != "ogp-crs-3855" or names != ["EGM2008 geoid"] or
            any(v not in ('vertical: "WGS 84 Geoid EGM08"', 'EGM2008 geoid') for v in labels)):
        raise ValueError("missing or ambiguous EGM2008 vertical reference")
    return {"vertical_crs": 3855, "labels": labels}


def geographic_window(path, bounds, datum):
    """Read only a padded north-up window. Never warp through a vertical CRS."""
    with rasterio.open(path, driver="GTiff") as src:
        if src.crs is None or src.crs.to_epsg() not in (4326, 4979) or src.count != 1:
            raise ValueError("unsupported source CRS or band count")
        if src.scales != (1.0,) or src.offsets != (0.0,) or src.units[0] not in (None, "m", "metre", "meter"):
            raise ValueError("unsupported source scaling or units")
        if datum == N:
            tags = src.tags()
            if (tags.get("TYPE") != "VERTICAL_OFFSET_GEOGRAPHIC_TO_VERTICAL" or
                    "EGM2008" not in tags.get("TIFFTAG_IMAGEDESCRIPTION", "").upper()):
                raise ValueError("unexpected EGM2008 geoid metadata")
        frame = from_bounds(*bounds, transform=src.transform)
        left, top = int(np.floor(frame.col_off))-3, int(np.floor(frame.row_off))-3
        width, height = int(np.ceil(frame.width))+7, int(np.ceil(frame.height))+7
        if (min(left, top) < 0 or left+width > src.width or top+height > src.height or
                not 0 < width*height <= 1024**2):
            raise ValueError("required source window or halo unavailable")
        window = Window(left, top, width, height)
        return GeographicWindow(src.read(1, window=window, masked=True), src.window_transform(window), datum)


def blend_u16(east, north):
    """Separable smoothstep. Value and derivative match at both ends, including corners."""
    def axis(pos, centre):
        u = np.clip((PLAY+BAND-np.abs(pos-centre))/BAND, 0., 1.)
        return u*u*(3.-2.*u)
    weight = axis(east, CENTRE[0])*axis(north, CENTRE[1])
    if not np.isfinite(weight).all():
        raise ValueError("invalid regional coordinate")
    return np.rint(65535.*weight).astype("<u2")


def write_surface(out, exe, tr, keys, surface, geoid, evidence):
    from elevation import corrected_mm
    recipe = {"recipe": "loweswater-wp2-v1", "inputs": evidence,
              "height": "GLO-30 DSM H + EGM2008 N once, cardinal cubic, nearest even mm",
              "corrections": [], "reconstruction": False,
              "bng_centre_m": CENTRE, "half_side_m": PLAY, "blend_m": BAND,
              "blend": "product of axis smoothsteps", "projection": tr.definition,
              "versions": {"numpy": np.__version__, "proj": pyproj.proj_version_str,
                           "rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__}}
    def evaluate(block):
        xyz = np.frombuffer(block, dtype=SAMPLES)["xyz"]
        lon, lat = lon_lat(xyz)
        e, n = tr.transform(lon, lat, direction=TransformDirection.INVERSE, errcheck=True)
        weights = blend_u16(e, n)
        heights = corrected_mm(surface, geoid, xyz)
        return heights.tobytes(), weights.tobytes()

    return pack.write_tiles(out, exe, keys, evaluate, recipe, purpose="surface-preview")


def load_sources(root, tr):
    digests = verified_inputs(root, {"1", "2"})
    def source(suffix):
        key, = [key for key in digests if key.endswith(suffix)]
        return root/key
    vertical = check_vertical(source(".xml").read_bytes())
    lons, lats = zip(*corners(tr, ANALYSIS))
    bounds = (min(lons), min(lats), max(lons), max(lats))
    surface = geographic_window(source("_DEM.tif"), bounds, H)
    geoid = geographic_window(source("us_nga_egm08_25.tif"), bounds, N)
    return surface, geoid, {"sha256": digests, "vertical": vertical,
                             "notices": [DEM_NOTICE, DISCLAIMER, "EGM2008, NGA"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    tr = projection()
    out = args.out.resolve()
    if out.exists() or not out.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)):
        parser.error("use a fresh directory under D:\\WorldForge\\tests")
    if shutil.disk_usage(out.parent).free < 2*1024**3:
        raise ValueError("insufficient disk reserve")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO",
                      GDAL_NUM_THREADS="1", GDAL_CACHEMAX=32*1024**2):
        surface, geoid, evidence = load_sources(acquisition.ROOT, tr)
        for e, n in [CENTRE, (311500, 521000), (312900, 520500), (312200, 522000)]:
            lon, lat = tr.transform(e, n, errcheck=True)
            h, offset = surface.sample(lon, lat), geoid.sample(lon, lat)
            print(f"BNG {e} {n}: DSM {h:.3f}, N {offset:.3f}, ellipsoid {h+offset:.3f} m")
        keys = keys_for(args.exe, tr)
        sha = write_surface(out, args.exe, tr, keys, surface, geoid, evidence)
        print("WP2 surface preview", len(keys), "tiles, manifest SHA256", sha)


if __name__ == "__main__":
    main()
