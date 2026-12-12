"""Compare neighbouring expedition landings at common WGS84 points.

Analysis only. The launcher and the game never import this, and it changes no terrain or tree. The heights
come from the live sampler (expedition_ground.grid). The checks read the same pinned files another way: the
rasters through their own georeferencing, the frame through PROJ's topocentric step and the geoid through
PROJ's vertical shift. Metres and degrees throughout. Differences are the neighbour minus the first landing.
"""
from collections import namedtuple
from functools import lru_cache
import json
import math
from pathlib import Path
import subprocess
import tempfile
import types

import numpy as np
from pyproj import Geod, Transformer
import rasterio
from rasterio.windows import Window
from scipy.interpolate import RegularGridInterpolator

import expedition_ground as earth

WGS84 = Geod(ellps="WGS84")
GEOID = earth.LOCAL/"2"/"us_nga_egm08_25.tif"
HALF, STEP, WALK = 2048., 8., 1050.  # grid half-width, grid step, walkable radius
Site = namedtuple("Site", "name pin")
SITES = (Site("loweswater", (54.5775, -3.3512)),  # 1 m from Holme Wood, but on the 8 m expedition grid
         Site("cumbria-hills", (54.6, -3.4)),
         Site("swiss-valley", (46.5982, 7.9075)))
DISTANCES, BEARINGS = (100, 500, 1000), (90, 0, 30)
SLOPES = {"0-5": (0, 5), "5-15": (5, 15), "15-30": (15, 30), "30+": (30, 91)}  # degrees
LIMITS = dict(bias=.02, rmse=.25)  # clean pairs measured 0.003 and 0.14 at worst; half a post gives 3.4


def available(lat, lon):
    y, x = math.floor(lat), math.floor(lon)
    return (y, x) == (54, -4) or (earth.CACHE/earth.tile_name(y, x)).is_dir()


def variant(*swaps):
    """The live sampler in a private module with named text changes. The file on disk is not touched."""
    text = Path(earth.__file__).read_text("utf8")
    for old, new, count in swaps:
        if text.count(old) != count:
            raise ValueError(f"expedition_ground.py changed: {old!r} found {text.count(old)} times")
        text = text.replace(old, new)
    module = types.ModuleType("expedition_ground_variant")
    exec(compile(text, "expedition_ground_variant.py", "exec"), module.__dict__)
    return module


def shared_vegetation(lat, lon):
    """The live sampler, with the woodland pattern measured from one shared origin instead of each pin."""
    module = variant(("    growing = np.clip(", "    u, v, lat, lon = SHARED(ew, ns)\n    growing = np.clip(", 1))
    origin = Frame(lat, lon)
    module.SHARED = lambda ew, ns: (*origin.local(ns, ew), *earth.location(lat, lon))
    return module


class Frame:
    """The landing's local frame: +X east, -Z north, origin on the ellipsoid."""
    def __init__(self, lat, lon):
        self.lat, self.lon = earth.location(lat, lon)
        self.topo = Transformer.from_pipeline(
            f"+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad +step +proj=cart +ellps=WGS84 "
            f"+step +proj=topocentric +ellps=WGS84 +lat_0={self.lat!r} +lon_0={self.lon!r} +h_0=0")

    def point(self, lat, lon, h=0.):
        lat, lon, h = np.broadcast_arrays(*map(np.float64, (lat, lon, h)))
        e, n, u = self.topo.transform(lon, lat, h)
        return np.asarray(e), np.asarray(u), -np.asarray(n)

    def local(self, lat, lon):
        x, _, z = self.point(lat, lon)
        return x, z

    def world(self, x, z):
        """WGS84 position that the sampler gives to a grid coordinate: tangent plane, then straight down."""
        x, z = np.broadcast_arrays(*map(np.float64, (x, z)))
        lon, lat, _ = self.topo.transform(x, -z, np.zeros_like(x), direction="INVERSE")
        return np.asarray(lat), np.asarray(lon)


class Landing(Frame):
    def __init__(self, lat, lon, sampler=earth):
        super().__init__(lat, lon)
        self.mm, self.habitat, _ = sampler.grid(lat, lon, False)

    def nodes(self):
        u = np.arange(-HALF, HALF+1, STEP)
        return self.world(*np.meshgrid(u, u))

    def height(self, lat, lon):
        """LandingGrid in engine/app/ExpeditionStore.cpp: bilinear on the 8 m grid, rounded to 1 mm."""
        x, z = (np.clip(c/STEP+256, 0, 512) for c in self.local(lat, lon))
        i, j = np.minimum(511, x.astype(int)), np.minimum(511, z.astype(int))
        u, v, g = x-i, z-j, self.mm
        mm = (1-v)*((1-u)*g[j, i]+u*g[j, i+1])+v*((1-u)*g[j+1, i]+u*g[j+1, i+1])
        return np.floor(mm+.5)/1000

    def field(self, lat, lon):
        """WorldForgeNature::field: the nearest 4 m habitat texel (wood, rock, shore, water)."""
        x, z = (np.clip(np.floor(c/4+.5).astype(int)+512, 0, 1024) for c in self.local(lat, lon))
        return self.habitat[z, x]


@lru_cache
def dem(y, x):
    return earth.sources(y, x, False)[0]


def surface(lat, lon):
    """GLO-30 orthometric height, bilinear between posts, from the file's own georeferencing. One tile only."""
    y, x = math.floor(np.min(lat)), math.floor(np.min(lon))
    with rasterio.open(dem(y, x)) as src:
        (c0, r0), (c1, r1) = (~src.transform*p for p in ((np.min(lon), np.max(lat)), (np.max(lon), np.min(lat))))
        win = Window(int(c0)-2, int(r0)-2, int(c1)-int(c0)+5, int(r1)-int(r0)+5)
        if win.col_off < 0 or win.row_off < 0 or win.col_off+win.width > src.width or win.row_off+win.height > src.height:
            raise ValueError("The independent read covers the inside of one tile only")
        lons = [src.xy(0, win.col_off+i)[0] for i in range(win.width)]
        lats = [src.xy(win.row_off+j, 0)[1] for j in range(win.height)]
        data = src.read(1, window=win).astype(float)
    return RegularGridInterpolator((lats[::-1], lons), data[::-1])(np.stack((lat, lon), -1))


@lru_cache
def shift():
    grid = earth.checked(GEOID, earth.GEOID).as_posix()
    return Transformer.from_pipeline(
        "+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad "
        f"+step +proj=vgridshift +grids={grid} +multiplier=1 +step +proj=unitconvert +xy_in=rad +xy_out=deg")


def geoid(lat, lon):
    """EGM2008 undulation N from PROJ: ellipsoidal height h = orthometric height H + N."""
    lat, lon = np.broadcast_arrays(np.float64(lat), np.float64(lon))
    return np.asarray(shift().transform(lon, lat, np.zeros_like(lat))[2])


def exact_post(lat, lon):
    """H and N read straight from the two files at a position that is a post in both."""
    out = []
    for path in (dem(math.floor(lat), math.floor(lon)), GEOID):
        with rasterio.open(path) as src:
            col, row = ~src.transform*(lon, lat)
            if max(abs(col % 1-.5), abs(row % 1-.5)) > 1e-5:
                raise ValueError("Not a post of both rasters")
            out.append(float(next(src.sample([(lon, lat)]))[0]))
    return out


def neighbour(pin, metres, bearing):
    lon, lat, _ = WGS84.fwd(pin[1], pin[0], bearing, metres)
    return earth.location(lat, lon)


def stats(d, lat=None, lon=None):
    if not len(d):
        return dict(points=0)
    k = int(np.argmax(abs(d)))
    out = dict(points=len(d), bias=d.mean(), rmse=math.sqrt((d*d).mean()), p95=np.quantile(abs(d), .95), worst=d[k])
    if lat is not None:
        out["worst_at"] = [round(float(lat[k]), 7), round(float(lon[k]), 7)]
    return {k: round(float(v), 5) if isinstance(v, (float, np.floating)) else v for k, v in out.items()}


def compare(a, b, count=20000, seed=1212):
    """Heights and water of two landings at random WGS84 points anywhere in their overlap."""
    bx, bz = a.local(b.lat, b.lon)
    edge, rng = HALF-STEP, np.random.default_rng(seed)
    x, z = (rng.uniform(max(-edge, c-edge), min(edge, c+edge), count) for c in (bx, bz))
    lat, lon = a.world(x, z)
    inside = np.max(np.abs(b.local(lat, lon)), axis=0) < edge  # the frames are turned slightly
    x, z, lat, lon = x[inside], z[inside], lat[inside], lon[inside]

    ha, hb = a.height(lat, lon), b.height(lat, lon)
    d = hb-ha
    # What each sampler would return at this point without its 8 m grid.
    where = [f.world(*f.local(lat, lon)) for f in (a, b)]
    exact = [surface(*p)+geoid(*p) for p in where]
    offsets = [np.hypot(*(p-q for p, q in zip(f.local(lat, lon), f.local(*w)))).max() for f, w in zip((a, b), where)]
    gx, gz = (surface(*a.world(x+4*i, z+4*j))-surface(*a.world(x-4*i, z-4*j)) for i, j in ((1, 0), (0, 1)))
    slope = np.degrees(np.arctan(np.hypot(gx, gz)/8))
    ya, yb = a.point(lat, lon, ha)[1], b.point(lat, lon, ha)[1]

    wa, wb = (f.field(lat, lon)[:, 3].astype(int) for f in (a, b))
    wet = (wa > 25) | (wb > 25)
    off = (wa > 25) != (wb > 25)
    # Phase of the neighbour's grid against the first one, 0 to 0.5 of a cell on each axis.
    phase = [abs(float(c)/STEP-round(float(c)/STEP)) for c in (bx, bz)]
    return dict(
        pins=[[a.lat, a.lon], [b.lat, b.lon]], separation_m=round(float(WGS84.inv(a.lon, a.lat, b.lon, b.lat)[2]), 3),
        grid_phase=[round(p, 4) for p in phase], all=stats(d, lat, lon),
        **{k: stats(d[m], lat[m], lon[m]) for k, (lo, hi) in SLOPES.items() for m in [(slope >= lo) & (slope < hi)]},
        map_offset_max_m=round(float(max(offsets)), 6), source_difference_max_m=round(float(abs(exact[1]-exact[0]).max()), 6),
        resampling=[stats(h-e) for h, e in zip((ha, hb), exact)],
        local_y_difference_max_m=round(float(abs(yb-ya).max()), 4),
        water=dict(points=len(d), wet_in_either=int(wet.sum()), disagree=int(off.sum()),
                   largest_texel_difference=int(abs(wa-wb).max())))


RECORD = np.dtype([("key", "<u8"), ("foot", "<f8", 3), ("h", "<f8", 2), ("lattice", "<f8", 3),
                   ("mm", "<i4", 2), ("flags", "<u4"), ("pad", "<u4")])
A, B, A_OPEN, B_OPEN, SAMPLED = 1, 2, 4, 8, 16  # accepted live, accepted without the pin clearing, every 64th


def save(landing, folder):
    """The files landing_probe reads. Same bytes and same world description as a prepared expedition."""
    folder.mkdir()
    landing.mm.tofile(folder/"ground.i32")
    landing.habitat.tofile(folder/"habitat.rgba")
    (folder/"world.json").write_text(json.dumps(dict(
        anchor=dict(lat_deg=landing.lat, lon_deg=landing.lon), pin=[landing.lat, landing.lon],
        terrain=dict(generator="terrain.expedition", major=1, minor=0, sha256=earth.digest(folder/"ground.i32")))), encoding="utf8")
    return folder


def run(probe, out, *folders, mode=()):
    done = subprocess.run([probe, *mode, out, *folders], capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise RuntimeError((done.returncode, done.stderr[-900:]))
    return json.loads(done.stdout), np.fromfile(out, RECORD)


def beside_holme_wood(probe, scratch):
    """Holme Wood's baked, canopy-corrected ground against a landing 100 m away on the raw surface grid.

    The pack's full-weight square ends 545 m east and 645 m south of the Holme Wood pin. Beyond that the pack
    fades into the synthetic planet, so the two areas are reported apart.
    """
    home = earth.prepare(scratch, *earth.ANCHOR)  # the shared test template, never a player's folder
    pin = neighbour(earth.ANCHOR, 100, 90)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="landing-home-") as d:
        head, r = run(probe, Path(d)/"ground.bin", home, save(Landing(*pin), Path(d)/"grid"), mode=["--ground"])
    d = (r["mm"][:, 1]-r["mm"][:, 0])/1000
    lat, lon = geodetic(r["foot"])
    x, z = Frame(*earth.ANCHOR).local(lat, lon)
    full = (x < 525) & (z < 625)  # 20 m of margin for the angle between the two grids
    def part(m):
        return dict(stats(d[m], lat[m], lon[m]), median=round(float(np.median(d[m])), 3),
                    within_1m=round(float((abs(d[m]) < 1).mean()), 4))
    return dict(pin=pin, pack=earth.PACK, pack_tiles=head["pack_tiles"], corrected_ground=part(full), fade=part(~full))


def placement(probe, a, b, shared, work):
    """Trees accepted and their root heights at the same natural candidates, walkable from both pins."""
    folders = [save(p, work/n) for p, n in ((a, "a"), (b, "b"), (shared, "shared"))]
    head, live = run(probe, work/"live.bin", folders[0], folders[1])
    _, same = run(probe, work/"shared.bin", folders[0], folders[2])

    def count(r, one, two):
        p, q = (r["flags"] & one) != 0, (r["flags"] & two) != 0
        return dict(first=int(p.sum()), neighbour=int(q.sum()), both=int((p & q).sum()),
                    only_first=int((p & ~q).sum()), only_neighbour=int((q & ~p).sum()),
                    shared_fraction=round(float((p & q).sum()/max(1, (p | q).sum())), 4))
    def cleared(one, without):
        p, q = (live["flags"] & one) != 0, (live["flags"] & without) != 0
        return dict(removed=int((q & ~p).sum()), appeared=int((p & ~q).sum()))
    lat, lon = geodetic(live["foot"])
    d = live["h"][:, 1]-live["h"][:, 0]
    both = (live["flags"] & 3) == 3
    some = (live["flags"] & SAMPLED) != 0
    # The C++ height source and this module's copy of it must agree at real terrain lattice points.
    at = geodetic(live["lattice"][some])
    for i, f in enumerate((a, b)):
        worst = abs(f.height(*at)*1000-live["mm"][some, i]).max()
        if worst > 1.01:
            raise RuntimeError(f"The game's height source differs by {worst} mm")
    return dict(candidates=head["candidates"], live=count(live, A, B), without_clearing=count(live, A_OPEN, B_OPEN),
                clearing_first=cleared(A, A_OPEN), clearing_neighbour=cleared(B, B_OPEN),
                shared_vegetation=count(same, A_OPEN, B_OPEN), lattice_points_checked=int(some.sum()),
                roots_of_shared_trees=stats(d[both], lat[both], lon[both]), roots_of_candidates=stats(d[some], lat[some], lon[some]))


def geodetic(xyz):
    lon, lat, _ = Transformer.from_crs(4978, 4979, always_xy=True).transform(*np.asarray(xyz).T)
    return np.asarray(lat), np.asarray(lon)


def measure(probe, scratch):
    out = dict(format="landing-continuity", version=1, probe_sha256=earth.digest(Path(probe)), geoid=earth.GEOID, sites=[])
    for site in SITES:
        if not available(*site.pin):
            continue
        first = Landing(*site.pin)
        pairs, refused = [], []
        for metres in DISTANCES:
            for bearing in BEARINGS:
                # A refused pin (water or too steep) is recorded, then the bearing moves on by 20 degrees.
                for turn in range(0, 360, 20):
                    pin = neighbour(site.pin, metres, bearing+turn)
                    try:
                        other = Landing(*pin)
                        break
                    except ValueError as e:
                        refused.append(dict(pin=pin, metres=metres, bearing=bearing+turn, reason=str(e)))
                else:
                    raise RuntimeError(f"no landing {metres} m from {site.name}")
                row = dict(metres=metres, bearing=bearing+turn, **compare(first, other))
                row["within_limits"] = abs(row["all"]["bias"]) <= LIMITS["bias"] and row["all"]["rmse"] <= LIMITS["rmse"]
                if bearing == BEARINGS[-1]:
                    with tempfile.TemporaryDirectory(dir=scratch, prefix="landing-trees-") as d:
                        row["trees"] = placement(probe, first, other, Landing(*pin, shared_vegetation(*site.pin)), Path(d))
                pairs.append(row)
        out["sites"].append(dict(name=site.name, pin=list(site.pin), dem_sha256=earth.digest(dem(math.floor(site.pin[0]), math.floor(site.pin[1]))),
                                 pairs=pairs, refused=refused))
    out["beside_holme_wood"] = beside_holme_wood(probe, scratch)
    return out


def report(results):
    for s in results["sites"]:
        for p in s["pairs"]:
            a = p["all"]
            yield (f"MEASURE {s['name']} {p['metres']} m at {p['bearing']}: n {a['points']} bias {a['bias']:+.4f} rmse {a['rmse']:.4f} "
                   f"p95 {a['p95']:.4f} worst {a['worst']:+.3f} at {a['worst_at']} phase {p['grid_phase']} "
                   f"map {p['map_offset_max_m']*1000:.3f} mm source {p['source_difference_max_m']*1000:.3f} mm "
                   f"local-y {p['local_y_difference_max_m']:.3f} water {p['water']['disagree']}/{p['water']['wet_in_either']}")
            yield "        " + " | ".join(f"{k} deg n {p[k]['points']} rmse {p[k].get('rmse', 0):.4f} p95 {p[k].get('p95', 0):.4f}" for k in SLOPES)
            if t := p.get("trees"):
                for k in ("live", "without_clearing", "shared_vegetation"):
                    yield f"MEASURE   trees {k}: {t[k]}"
                yield f"MEASURE   clearing {t['clearing_first']} {t['clearing_neighbour']} candidates {t['candidates']}"
                yield f"MEASURE   roots shared trees {t['roots_of_shared_trees']} candidates {t['roots_of_candidates']}"
        yield f"MEASURE {s['name']} refused pins: {[(r['metres'], r['bearing'], r['reason'][:24]) for r in s['refused']]}"
    yield f"MEASURE beside Holme Wood: {results['beside_holme_wood']}"
