"""Provider acquisition into the immutable local cache (data/cache/).

Subcommands (all network access is bounded: max 3 attempts per request, backoff):

  python -B geo_worker/acquire.py ea        --world worlds/castlefield
  python -B geo_worker/acquire.py overture  --world worlds/castlefield
  python -B geo_worker/acquire.py osm       --world worlds/castlefield


The acquisition area is the union of the buffered context windows of the chunks listed in
<world>/geo.json "acquire_chunks", widened by "acquire_margin_m" so features crossing the
context are retrieved whole.  Nothing here invents a URL: the EA tile URIs come from the
Defra Data Services Platform search response, the Overture keys come from the public bucket
listing of a frozen release.
"""
import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import struct
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from grid import bounds as tile_bounds  # noqa: E402
import geocache  # noqa: E402
from geocache import progress  # noqa: E402

EA_SEARCH = "https://environment.data.gov.uk/tiles/collections/survey/search"
OVERTURE = "https://overturemaps-us-west-2.s3.amazonaws.com"
OVERPASS = "https://overpass-api.de/api/interpreter"
UA = "bobbin-mill-geo-worker/1 (+offline cache builder)"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_world(world_dir):
    world_dir = Path(world_dir)
    world = json.loads((world_dir / "world.json").read_text(encoding="utf-8"))
    geo = json.loads((world_dir / "geo.json").read_text(encoding="utf-8"))
    return world, geo


def acquisition_bounds(world, geo):
    """Union of buffered chunk contexts plus margin, EPSG:27700 [minE, minN, maxE, maxN]."""
    boxes = [tile_bounds(world, i, j)["context"] for i, j in geo["acquire_chunks"]]
    m = geo.get("acquire_margin_m", 0)
    return [min(b[0] for b in boxes) - m, min(b[1] for b in boxes) - m,
            max(b[2] for b in boxes) + m, max(b[3] for b in boxes) + m]


def bng_to_wgs84_bbox(box, steps=16):
    from pyproj import Transformer
    t = Transformer.from_crs(27700, 4326, always_xy=True)
    xs, ys = [], []
    for k in range(steps + 1):
        f = k / steps
        for e, n in ((box[0] + f * (box[2] - box[0]), box[1]), (box[0] + f * (box[2] - box[0]), box[3]),
                     (box[0], box[1] + f * (box[3] - box[1])), (box[2], box[1] + f * (box[3] - box[1]))):
            lon, lat = t.transform(e, n)
            xs.append(lon)
            ys.append(lat)
    return [min(xs), min(ys), max(xs), max(ys)]


def session():
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = UA
    return s


def request(s, method, url, attempts=3, timeout=180, **kw):
    """At most `attempts` tries with exponential backoff; raises the last error."""
    last = None
    for k in range(attempts):
        try:
            r = s.request(method, url, timeout=timeout, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code} from {url}")
            r.raise_for_status()
            return r
        except Exception as e:  # network errors, proxy resets
            last = e
            if k + 1 < attempts:
                time.sleep(5 * 2 ** k)
    raise last


# --------------------------------------------------------------------------------------------
# Environment Agency LIDAR Composite (Defra Data Services Platform)

def cmd_ea(args):
    world, geo = load_world(args.world)
    box = acquisition_bounds(world, geo)
    ll = bng_to_wgs84_bbox(box)
    aoi = {"type": "Polygon", "coordinates": [[[ll[0], ll[1]], [ll[2], ll[1]], [ll[2], ll[3]],
                                               [ll[0], ll[3]], [ll[0], ll[1]]]]}
    cache = ROOT / "data/cache/ea"
    cache.mkdir(parents=True, exist_ok=True)
    s = session()
    progress("EA survey discovery", message="searching the Defra catalogue for 1 m LiDAR tiles")
    r = request(s, "POST", EA_SEARCH, data=json.dumps(aoi),
                headers={"Content-Type": "application/geo+json"})
    (cache / "survey_search_aoi.json").write_text(json.dumps(aoi, indent=1) + "\n", encoding="utf-8", newline="\n")
    (cache / "survey_search_response.json").write_bytes(r.content)
    results = r.json()["results"]
    index = {"search_url": EA_SEARCH, "search_method": "POST application/geo+json (WGS84 AOI)",
             "aoi_bng": box, "aoi_wgs84": ll, "acquired": geo["acquisition_date"], "products": {}}
    for role, product in geo["ea_products"].items():
        hits = [x for x in results if x["product"]["id"] == product and x["resolution"]["id"] == "1"]
        if not hits:
            raise SystemExit(f"EA search returned no 1 m tiles for {product}")
        year = max(x["year"]["id"] for x in hits)
        tiles = []
        for x in sorted((x for x in hits if x["year"]["id"] == year), key=lambda x: x["tile"]["id"]):
            name = f"{product}-{year}-1m-{x['tile']['label']}.zip"
            path = cache / name
            stage = f"EA {role.upper()} acquisition"
            if path.exists() and not _zip_ok(path):    # interrupted or damaged earlier download
                progress(stage, dataset=x["tile"]["label"], message=f"{name} is damaged: downloading it again")
                path.unlink()
            fresh = not path.exists()
            if fresh:
                with request(s, "GET", x["uri"], stream=True, timeout=900) as resp:
                    total = int(resp.headers.get("Content-Length") or 0) or None
                    tmp = path.with_suffix(".part")
                    got, last = 0, 0
                    with open(tmp, "wb") as f:
                        for block in resp.iter_content(1 << 20):
                            f.write(block)
                            got += len(block)
                            if got - last >= (4 << 20):
                                progress(stage, dataset=x["tile"]["label"], done=got, total=total, unit="bytes")
                                last = got
                    if total is not None and got != total:
                        raise SystemExit(f"{name}: download incomplete ({got} of {total} bytes) - retry")
                    tmp.replace(path)
                if not _zip_ok(path):
                    path.unlink()
                    raise SystemExit(f"{name}: downloaded archive is damaged - retry")
            progress(stage, dataset=x["tile"]["label"], message="downloaded" if fresh else "cached")
            out = cache / role
            out.mkdir(exist_ok=True)
            members = {}
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    base = Path(info.filename).name
                    if not re.fullmatch(r"[A-Za-z0-9_.-]+", base) or info.is_dir():
                        raise SystemExit(f"unexpected archive member {info.filename!r}")
                    target = out / base
                    if not target.exists():
                        target.write_bytes(z.read(info))
                    members[base] = sha256_file(target)
            tif = [m for m in members if m.endswith(".tif")]
            tiles.append({"tile_id": x["tile"]["id"], "tile_label": x["tile"]["label"], "uri": x["uri"],
                          "archive": f"data/cache/ea/{name}", "archive_sha256": sha256_file(path),
                          "archive_bytes": path.stat().st_size, "members": members,
                          "geotiff": f"data/cache/ea/{role}/{tif[0]}", "bounds_bng": _raster_bounds(out / tif[0])})
        index["products"][role] = {"product": product, "label": hits[0]["product"]["label"],
                                   "year": year, "resolution_m": 1, "tiles": tiles}
    # V1.4: the tile list belongs to THIS project (geo_sources.json). V1.3 rewrote the shared
    # data/cache/ea/index.json, so acquiring a second project changed the first project's inputs.
    problems = geocache.raster_covers(index, box)
    if problems:
        raise SystemExit("EA LiDAR does not cover the area: " + "; ".join(problems))
    geocache.update_sources(args.world, "ea", index)
    print(json.dumps({k: {"year": v["year"], "tiles": [t["tile_label"] for t in v["tiles"]]}
                      for k, v in index["products"].items()}))


def _zip_ok(path):
    try:
        with zipfile.ZipFile(path) as z:
            return z.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


def _raster_bounds(tif):
    import rasterio
    with rasterio.open(tif) as ds:
        b = ds.bounds
        return [b.left, b.bottom, b.right, b.top]


# --------------------------------------------------------------------------------------------
# Overture Maps (public S3 bucket, frozen release, HTTP range reads of GeoParquet)

class RangeFile(io.RawIOBase):
    """Seekable read-only file over HTTP range requests (bounded retries)."""

    def __init__(self, s, url, size, counter):
        self.s, self.url, self.size, self.pos, self.counter = s, url, size, 0, counter

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        r = request(self.s, "GET", self.url, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}"})
        data = r.content
        b[:len(data)] = data
        self.pos += len(data)
        self.counter[0] += len(data)
        return len(data)


def s3_list(s, prefix):
    out, token = [], None
    while True:
        params = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        text = request(s, "GET", OVERTURE + "/", params=params).text
        for item in re.findall(r"<Contents>(.*?)</Contents>", text):
            key = re.search(r"<Key>([^<]*)</Key>", item).group(1)
            etag = re.search(r"<ETag>([^<]*)</ETag>", item).group(1)
            size = re.search(r"<Size>(\d+)</Size>", item).group(1)
            out.append({"key": key, "etag": etag.replace("&quot;", "").strip('"'), "size": int(size)})
        m = re.search(r"<NextContinuationToken>([^<]*)</NextContinuationToken>", text)
        if not m:
            return out
        token = m.group(1)


def _bbox_stats(row_group_columns):
    out = {}
    for cc in row_group_columns:
        md = cc.get(3, {})
        path = ".".join(x.decode() for x in md.get(3, []))
        st = md.get(12, {})
        if path.startswith("bbox.") and 5 in st and 6 in st:
            out[path] = (struct.unpack("<d", st[6])[0], struct.unpack("<d", st[5])[0])
    return (out["bbox.xmin"][0], out["bbox.ymin"][0], out["bbox.xmax"][1], out["bbox.ymax"][1])


def probe_first_row_group(s, url, size, counter, prefix=48000):
    """Decode only the start of the Parquet footer to get the first row group's bbox."""
    from thrift_lite import Reader
    tail = request(s, "GET", url, headers={"Range": f"bytes={size - 8}-{size - 1}"}).content
    n = struct.unpack("<I", tail[:4])[0]
    start = size - 8 - n
    data = request(s, "GET", url, headers={"Range": f"bytes={start}-{min(start + prefix, size - 9)}"}).content
    counter[0] += 8 + len(data)
    got = []

    def cb(path, items):
        if path == (4,):
            got.append(items[-1])
    try:
        Reader(data, cb).struct()
    except EOFError:
        pass
    if not got:
        return None
    return _bbox_stats(got[0][1])


def intersects(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def cmd_overture(args):
    import pyarrow.parquet as pq
    import shapely
    world, geo = load_world(args.world)
    box = acquisition_bounds(world, geo)
    ll = bng_to_wgs84_bbox(box)
    release = geo["overture_release"]
    s = session()
    counter = [0]
    root = ROOT / "data/cache/overture" / release
    root.mkdir(parents=True, exist_ok=True)
    summary, used = {}, {}
    types = list(geo["overture_types"])
    for n_type, theme_type in enumerate(types):
        theme, typ = theme_type.split("/")
        base = root / f"{theme}-{typ}"
        base.mkdir(exist_ok=True)
        stage = "Overture datasets"
        # V1.4: reuse an extract only if it covers this project's area (V1.3 reused any extract of the dataset).
        found = None if args.refresh else geocache.find_extract(base, ll)
        if found is not None:
            used[f"{theme}-{typ}"] = geocache.rel(found)
            summary[theme_type] = "cached"
            progress(stage, dataset=theme_type, done=n_type + 1, total=len(types), unit="datasets",
                     message=f"reusing an extract that covers the area ({found.name})")
            continue
        key = geocache.extract_key("overture", release, theme_type, ll)
        out = base / "extracts" / key
        k = 1
        while out.exists():                          # never overwrite an extract another project may use
            out = base / "extracts" / f"{key}-r{k}"
            k += 1
        out.mkdir(parents=True)
        target = out / "features.geojson"
        progress(stage, dataset=theme_type, done=n_type, total=len(types), unit="datasets",
                 message="listing the release files")
        files = s3_list(s, f"release/{release}/theme={theme}/type={typ}/")
        out_probe = base
        probe_path = out_probe / "probe.json"    # coverage independent: shared by every extract
        probe = json.loads(probe_path.read_text(encoding="utf-8")) if probe_path.exists() else {}
        todo = [f for f in files if f["key"] not in probe]

        def job(f):
            return f["key"], probe_first_row_group(s, f"{OVERTURE}/{f['key']}", f["size"], counter)
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            for n_done, (fkey, bb) in enumerate(ex.map(job, todo), 1):
                probe[fkey] = bb
                if n_done % 10 == 0 or n_done == len(todo):
                    progress(stage, dataset=theme_type, done=n_done, total=len(todo), unit="files probed",
                             bytes_=counter[0])
        probe_path.write_text(json.dumps(probe, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        # Files are spatially clustered but the global order is not a documented curve.  Take every
        # file whose first row group lies within 8 degrees of the target, plus its predecessor (the
        # target may lie in the tail of the previous file); then confirm with exact footer stats.
        cx, cy = (ll[0] + ll[2]) / 2, (ll[1] + ll[3]) / 2
        cand = set()
        for i, f in enumerate(files):
            bb = probe.get(f["key"])
            if bb and abs((bb[0] + bb[2]) / 2 - cx) < 8 and abs((bb[1] + bb[3]) / 2 - cy) < 8:
                cand.update({i, max(i - 1, 0)})
        selected, rows = [], []
        for n_cand, i in enumerate(sorted(cand), 1):
            f = files[i]
            progress(stage, dataset=theme_type, done=n_cand, total=len(cand), unit="candidate files",
                     bytes_=counter[0])
            pf = pq.ParquetFile(io.BufferedReader(RangeFile(s, f"{OVERTURE}/{f['key']}", f["size"], counter),
                                                  buffer_size=1 << 20))
            md = pf.metadata
            names = [md.row_group(0).column(c).path_in_schema for c in range(md.num_columns)]
            ix = [names.index(n) for n in ("bbox.xmin", "bbox.ymin", "bbox.xmax", "bbox.ymax")]
            hit = []
            for r in range(md.num_row_groups):
                st = [md.row_group(r).column(c).statistics for c in ix]
                rb = (st[0].min, st[1].min, st[2].max, st[3].max)
                if intersects(rb, ll):
                    hit.append(r)
            if not hit:
                continue
            selected.append({"key": f["key"], "etag": f["etag"], "size": f["size"], "row_groups": hit})
            table = pf.read_row_groups(hit)
            for rec in table.to_pylist():
                b = rec["bbox"]
                if intersects((b["xmin"], b["ymin"], b["xmax"], b["ymax"]), ll):
                    rows.append(rec)
        feats = []
        for rec in sorted(rows, key=lambda r: r["id"]):
            g = shapely.from_wkb(rec.pop("geometry"))
            feats.append({"type": "Feature", "id": rec["id"], "geometry": json.loads(shapely.to_geojson(g)),
                          "properties": _jsonable(rec)})
        fc = {"type": "FeatureCollection", "name": f"overture-{release}-{theme}-{typ}",
              "crs_note": "OGC:CRS84 (WGS84 lon/lat) as published by Overture", "features": feats}
        target.write_text(json.dumps(fc, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
        sel = {"release": release, "theme": theme, "type": typ, "bucket": OVERTURE,
               "extract_key": out.name, "extractor_version": geocache.EXTRACTOR_VERSION,
               "bbox_wgs84": ll, "bbox_bng": box, "files_listed": len(files), "candidates": sorted(cand),
               "selected": selected, "features": len(feats), "acquired": geo["acquisition_date"],
               "features_sha256": sha256_file(target)}
        (out / "selection.json").write_text(json.dumps(sel, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        summary[theme_type] = len(feats)
        used[f"{theme}-{typ}"] = geocache.rel(out)
        progress(stage, dataset=theme_type, done=n_type + 1, total=len(types), unit="datasets", bytes_=counter[0],
                 message=f"{len(feats)} features")
    geocache.update_sources(args.world, "overture", {"release": release, "datasets": used})
    print(json.dumps({"overture": summary, "bytes_downloaded": counter[0]}))


def _jsonable(v):
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, bytes):
        return v.hex()
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


# --------------------------------------------------------------------------------------------
# OpenStreetMap via Overpass (records the attempt either way)

OVERPASS_QUERY = """[out:json][timeout:120];
(
  way["highway"]({s},{w},{n},{e});
  way["building"]({s},{w},{n},{e});
  relation["building"]({s},{w},{n},{e});
  way["waterway"]({s},{w},{n},{e});
  way["natural"="water"]({s},{w},{n},{e});
  relation["natural"="water"]({s},{w},{n},{e});
  way["landuse"]({s},{w},{n},{e});
  way["leisure"]({s},{w},{n},{e});
  node["natural"="tree"]({s},{w},{n},{e});
);
out body geom;"""


def cmd_osm(args):
    world, geo = load_world(args.world)
    ll = bng_to_wgs84_bbox(acquisition_bounds(world, geo))
    q = OVERPASS_QUERY.format(s=ll[1], w=ll[0], n=ll[3], e=ll[2])
    cache = ROOT / "data/cache/osm"
    cache.mkdir(parents=True, exist_ok=True)
    log = {"url": OVERPASS, "query": q, "attempted": geo["acquisition_date"], "attempts": 3}
    try:
        r = request(session(), "POST", OVERPASS, data={"data": q}, timeout=300)
        (cache / "overpass.json").write_bytes(r.content)
        log.update(status="ok", sha256=sha256_file(cache / "overpass.json"), bytes=len(r.content))
    except Exception as e:
        log.update(status="failed", error=f"{type(e).__name__}: {e}"[:500])
    (cache / "attempt.json").write_text(json.dumps(log, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: log[k] for k in ("status",) if k in log} | {"error": log.get("error")}))
    return 0 if log["status"] == "ok" else 2


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["ea", "overture", "osm", "adopt"])
    p.add_argument("--world", default=str(ROOT / "worlds/castlefield"))
    p.add_argument("--refresh", action="store_true", help="re-query even if cached")
    args = p.parse_args(argv)
    return {"ea": cmd_ea, "overture": cmd_overture, "osm": cmd_osm, "adopt": cmd_adopt}[args.command](args)


def cmd_adopt(args):
    """Record a V1.3 project's current cache in its geo_sources.json (no download), after checking that the EA
    tiles and every Overture extract cover the project's area. From then on other projects cannot change its
    inputs. Refuses (nothing written) when anything does not cover the area: re-acquire that project instead."""
    world, geo = load_world(args.world)
    box = acquisition_bounds(world, geo)
    ll = bng_to_wgs84_bbox(box)
    if geocache.read_sources(args.world):
        print(json.dumps({"adopted": False, "reason": "geo_sources.json already exists"}))
        return 0
    legacy = ROOT / "data/cache/ea/index.json"
    if not legacy.is_file():
        raise SystemExit("no V1.3 EA index to adopt: run Acquire Geographic Data")
    index = json.loads(legacy.read_text(encoding="utf-8"))
    for prod in index["products"].values():
        for t in prod["tiles"]:
            t.setdefault("bounds_bng", _raster_bounds(ROOT / t["geotiff"]))
    problems = geocache.raster_covers(index, box)
    used = {}
    root = ROOT / "data/cache/overture" / geo["overture_release"]
    for theme_type in geo["overture_types"]:
        name = theme_type.replace("/", "-")
        found = geocache.find_extract(root / name, ll)
        if found is None:
            problems.append(f"Overture {theme_type}: no cached extract covers the area")
        else:
            used[name] = geocache.rel(found)
    if problems:
        raise SystemExit("cannot adopt: " + "; ".join(problems) + " - run Acquire Geographic Data for this world")
    geocache.update_sources(args.world, "ea", index)
    geocache.update_sources(args.world, "overture", {"release": geo["overture_release"], "datasets": used})
    print(json.dumps({"adopted": True, "ea_tiles": {k: len(v["tiles"]) for k, v in index["products"].items()},
                      "overture": used}))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
