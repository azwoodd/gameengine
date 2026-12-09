"""V1.5 wide-area sources for the derived geographic preview only (never used to build or publish a world).

  terrain50   OS Terrain 50 (50 m DTM, ODN heights, Open Government Licence v3). Only the 10 km tiles that
              cover the preview extent are read, by HTTP range requests into the published GB archive.
  overture    Overture Maps (frozen release, public S3 GeoParquet): roads/rail, water, buildings and
              administrative boundaries in the extent, reduced at read time to compact local geometry so no
              city-sized GeoJSON is ever held in memory or written.

Everything goes into a preview cache directory (default data/cache/preview) with a provenance record per
source. The project's own data/cache and geo_sources.json are never touched.
"""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import time
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquire  # noqa: E402  (session, request, RangeFile, s3_list, probe_first_row_group, OVERTURE)

ROOT = Path(__file__).resolve().parents[1]
TERRAIN50 = ("https://api.os.uk/downloads/v1/products/Terrain50/downloads?area=GB&"
             "format=ASCII+Grid+and+GML+%28Grid%29&redirect")
TERRAIN50_LICENCE = ("Contains OS data (c) Crown copyright and database right. Open Government Licence v3.0. "
                     "OS Terrain 50, 50 m grid, heights in metres above Ordnance Datum Newlyn.")
LETTERS = "ABCDEFGHJKLMNOPQRSTUVWXYZ"
# Overture types the preview draws, and the columns kept (geometry is reduced to local BNG at once).
OVERTURE_TYPES = {
    "transportation/segment": ("subtype", "class"),
    "base/water": ("subtype", "class"),
    "buildings/building": ("height", "num_floors", "subtype", "class"),
    "divisions/division_boundary": ("subtype", "class", "admin_level"),
}
MAX_FEATURES = 600_000


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def preview_bounds(world, size_km, margin=500):
    half = size_km * 500 + margin
    return (world["origin_e"] - half, world["origin_n"] - half, world["origin_e"] + half, world["origin_n"] + half)


def grid_ref(e, n):
    """BNG 10 km square name, e.g. (380000, 390000) -> SJ89."""
    e100, n100 = int(e // 100000), int(n // 100000)
    l1 = (19 - n100) // 5 * 5 + (e100 + 10) // 5
    l2 = (19 - n100) * 5 % 25 + e100 % 5
    return LETTERS[l1] + LETTERS[l2] + str(int(e % 100000 // 10000)) + str(int(n % 100000 // 10000))


def cmd_terrain50(box, cache):
    out = cache / "terrain50"
    out.mkdir(parents=True, exist_ok=True)
    s = acquire.session()
    head = acquire.request(s, "GET", TERRAIN50, headers={"Range": "bytes=0-0"})
    url, size = head.url, int(head.headers["Content-Range"].split("/")[1])
    release = url.split("/Terrain50/")[1].split("/")[0] if "/Terrain50/" in url else "unknown"
    counter = [0]
    archive = zipfile.ZipFile(io.BufferedReader(acquire.RangeFile(s, url, size, counter), buffer_size=1 << 16))
    names = {Path(n).name.split("_")[0].upper(): n for n in archive.namelist() if n.endswith(".zip")}
    tiles = []
    for e in range(int(box[0] // 10000) * 10000, int(box[2]), 10000):
        for n in range(int(box[1] // 10000) * 10000, int(box[3]), 10000):
            ref = grid_ref(e, n)
            member = names.get(ref)
            if member is None:                       # sea / outside GB: genuinely no data
                tiles.append({"ref": ref, "missing": True})
                continue
            inner = zipfile.ZipFile(io.BytesIO(archive.read(member)))    # CRC-checked by zipfile
            asc = next(m for m in inner.namelist() if m.lower().endswith(".asc"))
            raw = inner.read(asc)
            (out / f"{ref}.asc").write_bytes(raw)
            tiles.append({"ref": ref, "member": member, "asc": f"{ref}.asc", "sha256": sha256(raw),
                          "zip_crc32": archive.getinfo(member).CRC, "llx": e, "lly": n})
    record = {"source": "OS Terrain 50", "url": url.split("?")[0], "release": release, "archive_bytes": size,
              "licence": TERRAIN50_LICENCE, "bounds_bng": list(box), "tiles": tiles,
              "bytes_transferred": counter[0], "acquired": time.strftime("%Y-%m-%d")}
    (out / "terrain50.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return {"terrain50_tiles": sum(not t.get("missing") for t in tiles), "bytes": counter[0], "release": release}


def load_terrain50(cache, world):
    """Mosaic of the cached tiles as one Raster (relative to H0, local frame); verified against the record."""
    from sources import Raster
    import numpy as np
    folder = cache / "terrain50"
    record = json.loads((folder / "terrain50.json").read_text(encoding="utf-8"))
    tiles = [t for t in record["tiles"] if not t.get("missing")]
    if not tiles:
        return None, record
    x0, y0 = min(t["llx"] for t in tiles), min(t["lly"] for t in tiles)
    x1, y1 = max(t["llx"] for t in tiles) + 10000, max(t["lly"] for t in tiles) + 10000
    data = np.full((int(y1 - y0) // 50, int(x1 - x0) // 50), np.nan)
    for t in tiles:
        raw = (folder / t["asc"]).read_bytes()
        if sha256(raw) != t["sha256"]:
            raise ValueError(f"Terrain 50 cache digest mismatch: {t['asc']}")
        lines = raw.decode("ascii").split("\n")
        header = {k.lower(): float(v) for k, v in (l.split() for l in lines[:5])}
        if header["cellsize"] != 50 or header["ncols"] != 200 or header["nrows"] != 200:
            raise ValueError(f"Unexpected Terrain 50 grid {t['asc']}")
        grid = np.array([[float(v) for v in l.split()] for l in lines[5:205]])
        nodata = header.get("nodata_value")
        if nodata is not None:
            grid[grid == nodata] = np.nan
        r = int(y1 - (header["yllcorner"] + 10000)) // 50
        c = int(header["xllcorner"] - x0) // 50
        data[r:r + 200, c:c + 200] = grid
    # ESRI ASCII grid: value at the cell centre (xllcorner + 25 m). OS documents the same lattice.
    return Raster(data - world["h0"], x0 - world["origin_e"], y1 - world["origin_n"], 50.0), record


def cmd_overture(box, cache, release, reuse_probes=()):
    import pyarrow.parquet as pq
    import shapely
    from pyproj import Transformer
    ll = acquire.bng_to_wgs84_bbox(list(box))
    to_bng = Transformer.from_crs(4326, 27700, always_xy=True)
    s = acquire.session()
    counter = [0]
    result = {}
    for theme_type, keep in OVERTURE_TYPES.items():
        theme, typ = theme_type.split("/")
        out = cache / "overture" / release / f"{theme}-{typ}"
        out.mkdir(parents=True, exist_ok=True)
        files = acquire.s3_list(s, f"release/{release}/theme={theme}/type={typ}/")
        probe_path = out / "probe.json"
        probe = json.loads(probe_path.read_text(encoding="utf-8")) if probe_path.exists() else {}
        for folder in reuse_probes:                  # read-only reuse of an earlier project's footer probes
            p = Path(folder) / release / f"{theme}-{typ}" / "probe.json"
            if p.is_file():
                probe = {**json.loads(p.read_text(encoding="utf-8")), **probe}
        for f in files:
            if f["key"] not in probe:
                probe[f["key"]] = acquire.probe_first_row_group(s, f"{acquire.OVERTURE}/{f['key']}", f["size"], counter)
        probe_path.write_text(json.dumps(probe, indent=0, sort_keys=True), encoding="utf-8")
        cx, cy = (ll[0] + ll[2]) / 2, (ll[1] + ll[3]) / 2
        cand = set()
        for i, f in enumerate(files):
            bb = probe.get(f["key"])
            if bb and abs((bb[0] + bb[2]) / 2 - cx) < 8 and abs((bb[1] + bb[3]) / 2 - cy) < 8:
                cand.update({i, max(i - 1, 0)})
        features, selected = [], []
        for i in sorted(cand):
            f = files[i]
            pf = pq.ParquetFile(io.BufferedReader(acquire.RangeFile(s, f"{acquire.OVERTURE}/{f['key']}", f["size"],
                                                                    counter), buffer_size=1 << 20))
            md = pf.metadata
            names = [md.row_group(0).column(c).path_in_schema for c in range(md.num_columns)]
            ix = [names.index(n) for n in ("bbox.xmin", "bbox.ymin", "bbox.xmax", "bbox.ymax")]
            schema = set(pf.schema_arrow.names)
            columns = ["id", "geometry", "bbox"] + [k for k in keep if k in schema]
            hit = [r for r in range(md.num_row_groups)
                   if acquire.intersects(tuple(md.row_group(r).column(c).statistics.min if k < 2 else
                                               md.row_group(r).column(c).statistics.max
                                               for k, c in enumerate(ix)), ll)]
            if not hit:
                continue
            selected.append({"key": f["key"], "etag": f["etag"], "row_groups": hit})
            for r in hit:                            # one row group at a time: bounded memory
                for rec in pf.read_row_group(r, columns=columns).to_pylist():
                    b = rec["bbox"]
                    if not acquire.intersects((b["xmin"], b["ymin"], b["xmax"], b["ymax"]), ll):
                        continue
                    g = shapely.from_wkb(rec["geometry"])
                    g = shapely.transform(g, lambda c: __import__("numpy").stack(
                        to_bng.transform(c[:, 0], c[:, 1]), axis=1))
                    g = g.simplify(1.0 if theme == "buildings" else 2.0, preserve_topology=True)
                    if g.is_empty:
                        continue
                    props = {k: rec.get(k) for k in keep if rec.get(k) is not None}
                    features.append({"id": rec["id"], "wkt": shapely.to_wkt(g, rounding_precision=2), "p": props})
                    if len(features) > MAX_FEATURES:
                        raise ValueError(f"{theme_type}: more than {MAX_FEATURES} features; reduce the extent")
        features.sort(key=lambda f: f["id"])
        raw = "\n".join(json.dumps(f, separators=(",", ":"), sort_keys=True) for f in features).encode()
        (out / "features.jsonl").write_bytes(raw)
        record = {"release": release, "theme": theme, "type": typ, "bucket": acquire.OVERTURE, "bbox_wgs84": ll,
                  "bbox_bng": list(box), "selected": selected, "features": len(features), "features_sha256": sha256(raw),
                  "crs": "EPSG:27700 (converted from OGC:CRS84 at read time)",
                  "licence": "Overture Maps Foundation; per-theme licences (ODbL for OSM-derived data, CDLA "
                             "Permissive 2.0 and others). See https://docs.overturemaps.org/attribution/",
                  "acquired": time.strftime("%Y-%m-%d")}
        (out / "selection.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
        result[theme_type] = len(features)
    return {"overture": result, "bytes": counter[0]}


def load_overture(cache, release, box):
    """[(shapely geometry in BNG, kind, props)] for the preview, verified against each selection record."""
    import shapely
    out = []
    for theme_type in OVERTURE_TYPES:
        theme, typ = theme_type.split("/")
        folder = cache / "overture" / release / f"{theme}-{typ}"
        sel = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
        raw = (folder / "features.jsonl").read_bytes()
        if sha256(raw) != sel["features_sha256"]:
            raise ValueError(f"Preview Overture cache digest mismatch: {theme_type}")
        b = sel["bbox_bng"]
        if b[0] > box[0] or b[1] > box[1] or b[2] < box[2] or b[3] < box[3]:
            raise ValueError(f"Preview Overture extract does not cover the extent: {theme_type}")
        for line in raw.splitlines():
            f = json.loads(line)
            p = f["p"]
            if theme == "transportation":
                kind = "rail" if p.get("subtype") == "rail" else "water" if p.get("subtype") == "water" else "road"
            elif theme == "base":
                if p.get("subtype") == "physical":
                    continue
                kind = "water"
            elif theme == "buildings":
                kind = "building"
            else:
                kind = "boundary"
            out.append((shapely.from_wkt(f["wkt"]), kind, p))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["terrain50", "overture", "all"])
    ap.add_argument("--world", type=Path, required=True)
    ap.add_argument("--size-km", type=int, choices=(8, 12, 16), default=16)
    ap.add_argument("--cache", type=Path, default=ROOT / "data/cache/preview")
    ap.add_argument("--reuse-probes", type=Path, nargs="*", default=[],
                    help="read-only Overture cache folders whose probe.json files may be reused")
    a = ap.parse_args()
    world = json.loads((a.world / "world.json").read_text(encoding="utf-8"))
    geo = json.loads((a.world / "geo.json").read_text(encoding="utf-8"))
    box = preview_bounds(world, a.size_km)
    report = {"bounds_bng": box}
    if a.command in ("terrain50", "all"):
        report.update(cmd_terrain50(box, a.cache))
    if a.command in ("overture", "all"):
        report.update(cmd_overture(box, a.cache, geo["overture_release"], a.reuse_probes))
    print(json.dumps(report))
