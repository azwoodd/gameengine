"""Load cached provider data into the project-local authoring frame.

Authoring frame (docs/COORDINATE_SYSTEM.md): x = E - origin_e (east), y = N - origin_n (north),
z = height - H0 (up), metres.  Everything downstream (generate.py and friends) works in this frame
on plain numpy / shapely objects, so tests can build a `Sources` from synthetic arrays without any
GIS runtime.  Only `load_cached()` needs rasterio + pyproj.
"""
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


class Raster:
    """North-up raster in the authoring frame.

    data[r, c] is the value of the pixel whose centre is at
    x = x0 + (c + 0.5) * res, y = y1 - (r + 0.5) * res (x0 = left edge, y1 = top edge).
    Values are float64 heights relative to H0; NaN = nodata.
    """

    def __init__(self, data, x0, y1, res=1.0):
        self.data = np.asarray(data, dtype=np.float64)
        self.x0 = float(x0)
        self.y1 = float(y1)
        self.res = float(res)

    @property
    def bounds(self):
        h, w = self.data.shape
        return (self.x0, self.y1 - h * self.res, self.x0 + w * self.res, self.y1)

    def bilinear(self, x, y):
        """Bilinear interpolation between pixel centres; NaN outside coverage or near nodata."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        h, w = self.data.shape
        fc = (x - self.x0) / self.res - 0.5
        fr = (self.y1 - y) / self.res - 0.5
        c0 = np.floor(fc)
        r0 = np.floor(fr)
        tc = fc - c0
        tr = fr - r0
        c0 = c0.astype(np.int64)
        r0 = r0.astype(np.int64)
        ok = (c0 >= 0) & (r0 >= 0) & (c0 + 1 < w) & (r0 + 1 < h)
        c0c = np.clip(c0, 0, w - 2)
        r0c = np.clip(r0, 0, h - 2)
        d = self.data
        v00 = d[r0c, c0c]
        v01 = d[r0c, c0c + 1]
        v10 = d[r0c + 1, c0c]
        v11 = d[r0c + 1, c0c + 1]
        top = v00 + (v01 - v00) * tc
        bot = v10 + (v11 - v10) * tc
        out = top + (bot - top) * tr
        return np.where(ok, out, np.nan)

    def centres_in(self, geom):
        """Pixel-centre values whose centre lies inside a shapely geometry (row-major order)."""
        import shapely
        minx, miny, maxx, maxy = geom.bounds
        h, w = self.data.shape
        c_lo = max(int(math.floor((minx - self.x0) / self.res)), 0)
        c_hi = min(int(math.ceil((maxx - self.x0) / self.res)), w)
        r_lo = max(int(math.floor((self.y1 - maxy) / self.res)), 0)
        r_hi = min(int(math.ceil((self.y1 - miny) / self.res)), h)
        if c_lo >= c_hi or r_lo >= r_hi:
            return np.zeros(0)
        cc, rr = np.meshgrid(np.arange(c_lo, c_hi), np.arange(r_lo, r_hi))
        xs = self.x0 + (cc + 0.5) * self.res
        ys = self.y1 - (rr + 0.5) * self.res
        inside = shapely.contains_xy(geom, xs, ys)
        vals = self.data[rr[inside], cc[inside]]
        return vals[np.isfinite(vals)]


@dataclass
class Feature:
    provider: str          # "overture"
    id: str                # provider feature id (Overture GERS id)
    layer: str             # "building", "segment", "water", "land_use", "land", "infrastructure"
    geom: object           # shapely geometry in the authoring frame (x, y)
    props: dict
    licence: str = "ODbL-1.0"


@dataclass
class Sources:
    world: dict
    dtm: Raster | None
    dsm: Raster | None
    features: list = field(default_factory=list)
    inputs: dict = field(default_factory=dict)        # dataset name -> sha256 (for chunk reports)
    coverage: dict = field(default_factory=dict)       # dataset name -> authoring-frame bounds
    notes: list = field(default_factory=list)

    def of(self, layer):
        return [f for f in self.features if f.layer == layer]


OVERTURE_LAYERS = {
    "buildings-building": "building",
    "transportation-segment": "segment",
    "base-water": "water",
    "base-land_use": "land_use",
    "base-land": "land",
    "base-infrastructure": "infrastructure",
}


def load_cached(world_dir, cache_root=None):
    """Read the EA rasters (windowed) and Overture GeoJSON caches for this world."""
    import rasterio
    import shapely
    from pyproj import Transformer
    from rasterio.windows import from_bounds

    world_dir = Path(world_dir)
    cache_root = Path(cache_root or ROOT / "data/cache")
    world = json.loads((world_dir / "world.json").read_text(encoding="utf-8"))
    geo = json.loads((world_dir / "geo.json").read_text(encoding="utf-8"))
    if world["h0"] is None:
        raise SystemExit("world.json h0 is null: a validated fixed vertical datum is required")
    e0, n0, h0 = world["origin_e"], world["origin_n"], world["h0"]
    from acquire import acquisition_bounds
    box = acquisition_bounds(world, geo)
    src = Sources(world=world, dtm=None, dsm=None)
    import geocache
    ea = geocache.ea_index(world_dir, cache_root)  # V1.4: this project's tiles (geo_sources.json), else V1.3 index
    for role in ("dtm", "dsm"):
        tile = ea["products"][role]["tiles"]
        if len(tile) == 1:  # the V1.2 path, unchanged (Castlefield outputs stay byte-identical)
            path = ROOT / tile[0]["geotiff"]
            with rasterio.open(path) as ds:
                if ds.crs.to_epsg() != 27700 or ds.res != (1.0, 1.0):
                    raise SystemExit(f"{path}: expected EPSG:27700 at 1 m")
                win = from_bounds(*box, transform=ds.transform).round_offsets().round_lengths()
                a = ds.read(1, window=win, masked=True).astype(np.float64).filled(np.nan)
                wt = ds.window_transform(win)
                r = Raster(a - h0, wt.c - e0, wt.f - n0, 1.0)
                b = ds.bounds
                src.coverage[role] = [b.left - e0, b.bottom - n0, b.right - e0, b.top - n0]
        else:  # V1.3: an area across 5 km tile boundaries is mosaicked
            from h0 import mosaic
            paths = [ROOT / t["geotiff"] for t in tile]
            a, wt = mosaic(paths, box)
            r = Raster(a - h0, wt.c - e0, wt.f - n0, 1.0)
            bounds = []
            for path in paths:
                with rasterio.open(path) as ds:
                    if ds.res != (1.0, 1.0):
                        raise SystemExit(f"{path}: expected 1 m")
                    bounds.append(ds.bounds)
            src.coverage[role] = [min(b.left for b in bounds) - e0, min(b.bottom for b in bounds) - n0,
                                  max(b.right for b in bounds) - e0, max(b.top for b in bounds) - n0]
        setattr(src, role, r)
        for t in tile:
            src.inputs[f"ea:{ea['products'][role]['product']}:{ea['products'][role]['year']}" +
                       (f":{t['tile_label']}" if len(tile) > 1 else "")] = t["members"][Path(t["geotiff"]).name]
    t = Transformer.from_crs(4326, 27700, always_xy=True)
    off = geo.get("vector_alignment_offset_m", [0.0, 0.0])
    dx, dy = float(off[0]), float(off[1])

    def to_local(coords):
        e, n = t.transform(coords[:, 0], coords[:, 1])
        return np.stack([np.asarray(e) - e0 + dx, np.asarray(n) - n0 + dy], axis=1)

    dirs = geocache.overture_dirs(world_dir, geo, cache_root)
    for folder, layer in OVERTURE_LAYERS.items():
        if folder not in dirs:
            raise SystemExit(f"Overture {folder} has not been acquired for this world: run Acquire Geographic Data")
        sel = json.loads((dirs[folder] / "selection.json").read_text(encoding="utf-8"))
        src.inputs[f"overture:{geo['overture_release']}:{folder}"] = sel["features_sha256"]
        fc = json.loads((dirs[folder] / "features.geojson").read_text(encoding="utf-8"))
        for f in fc["features"]:
            g = shapely.geometry.shape(f["geometry"])
            if layer == "water" and f["properties"].get("subtype") == "physical":
                continue  # ocean-scale label polygons (e.g. North Sea) are not local water
            g = shapely.transform(g, to_local)
            lic = sorted({s.get("license") or "unknown" for s in (f["properties"].get("sources") or [])})
            src.features.append(Feature("overture", f["id"], layer, g, f["properties"], "/".join(lic)))
    src.features.sort(key=lambda f: (f.layer, f.id))
    src.notes.append(f"Overture WGS84 -> EPSG:27700 via pyproj {t.description!r}; OSTN15 grid "
                     f"unavailable; vector alignment offset applied (dx, dy) = ({dx}, {dy}) m")
    return src
