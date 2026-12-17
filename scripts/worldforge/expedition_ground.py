"""Bounded, on-demand Earth landings. No fallback heights, network substitution or M2 pack writes."""
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import urllib.request

ROOT = Path(r"D:\WorldForge")
PILOT = ROOT/"worlds"/"loweswater-nature"
CACHE = ROOT/"caches"/"expedition-dem"
LOCAL = ROOT/"downloads"/"m2"
AWS = "https://copernicus-dem-30m.s3.amazonaws.com/"
ANCHOR = (54.57750791559553, -3.351243678446849)
NATURE = "67e75d57c01419b0d956449d8169a43496f51be1bac4470c184c883df4f28388"
PACK = "c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd"
GEOID = "4191d471eefebf24091b56dbc604353cb3b8cf8cc70e448bb9ae56a272bef17a"
LOCAL_HASH = {"DEM": "067d6bfb110a87ebfe9a4a5bbbb766078e922faf714cb6c7fa544fb01a4bd3e6",
              "WBM": "c45190ffb5020c0dd75a28cbea6841a66344e547fe7f541143cd0aac27f9a74e"}
NOTICE = ("produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space "
          "GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved")
DISCLAIMER = ("The organisations in charge of the Copernicus programme by law or by delegation do not "
              "incur any liability for any use of the Copernicus WorldDEM-30")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked(path, expected):
    if path.resolve(strict=True) != path or digest(path) != expected:
        raise ValueError(f"File identity mismatch at {path}")
    return path


def location(lat, lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Use latitude -90 to 90 and longitude -180 to 180.")
    lat, lon = round(lat, 7)+0., round(lon, 7)+0.
    return lat, -180. if lon == 180 else lon


def destination(parent, lat, lon):
    lat, lon = location(lat, lon)
    return parent/f"expedition-{lat:+011.7f}_{lon:+012.7f}"


def tile_name(y, x):
    if not (-90 <= y < 90 and -180 <= x < 180):
        raise ValueError("Outside raster coverage")
    return f"Copernicus_DSM_COG_10_{'NS'[y<0]}{abs(y):02}_00_{'EW'[x<0]}{abs(x):03}_00_"


class DirectOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Terrain redirects are disabled")


def fetch(url, path, cap):
    with urllib.request.build_opener(DirectOnly()).open(url, timeout=25) as response:
        size = int(response.headers.get("Content-Length", "-1"))
        if response.status != 200 or response.geturl() != url or not 0 < size <= cap:
            raise ValueError("Missing size or terrain download over limit")
        with path.open("xb") as out:
            while block := response.read(262144):
                if out.tell()+len(block) > size:
                    raise ValueError("Excess terrain data")
                out.write(block)
            if out.tell() != size:
                raise ValueError("Incomplete terrain data")


def inspect(path, y, x, role):
    import rasterio
    with rasterio.open(path) as src:
        a = src.transform
        if (src.driver != "GTiff" or src.count != 1 or src.crs.to_epsg() != 4326 or
                src.dtypes != (("float32",) if role == "DEM" else ("uint8",)) or src.height != 3600 or
                src.width not in (3600, 2400, 1800, 1200, 720, 360) or a.b or a.d or
                abs(a.a*src.width-1)+abs(a.e*3600+1)+abs(a.c+a.a/2-x)+abs(a.f+a.e/2-y-1) > 1e-7):
            raise ValueError(f"Unexpected raster layout at {path}")
        return src.width


def sources(y, x, online):
    if not online or (y, x)==(54,-4):
        return resolve_pair(y,x,online)
    # Guard the cache budget across launcher instances. Windows releases the
    # byte-range lock even if the launcher exits before publishing the tile.
    import msvcrt
    CACHE.mkdir(parents=True, exist_ok=True)
    if CACHE.resolve()!=CACHE:
        raise ValueError("Unexpected terrain cache path")
    with (CACHE/"budget.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as e:
            raise ValueError("Another landing is loading terrain. Try again shortly.") from e
        return resolve_pair(y,x,online)


def resolve_pair(y, x, online):
    name = tile_name(y, x)
    local = (y, x) == (54, -4)
    base = LOCAL/"1" if local else CACHE/name
    records = {}
    remaining = 65_000_000
    if not base.exists() and not online:
        raise ValueError("This location needs a terrain download.")
    if not local:
        CACHE.mkdir(parents=True, exist_ok=True)
        if CACHE.resolve() != CACHE:
            raise ValueError("Unexpected terrain cache path")
    new = not base.exists() and not local
    if new:
        available = 2_000_000_000-sum(p.stat().st_size for p in CACHE.rglob("*") if p.is_file())
        remaining = min(remaining, available-8192)
        if remaining <= 0 or shutil.disk_usage(CACHE).free < 10_000_000_000:
            raise ValueError("Terrain cache full or insufficient free space")
    elif not local:
        records = json.loads((base/"source.json").read_bytes())
    with TemporaryDirectory(dir=CACHE if new else ROOT/"caches") as temp:
        dest = Path(temp)/"tile" if new else base
        if new:
            dest.mkdir()
        for role in ("DEM", "WBM"):
            path = dest/(name+role+".tif")
            url = AWS+name+"DEM/"+("AUXFILES/" if role == "WBM" else "")+path.name
            if new:
                fetch(url, path, remaining)
            expected = digest(path) if new else LOCAL_HASH[role] if local else records[role]["sha256"]
            checked(path, expected)
            remaining -= path.stat().st_size
            if remaining < 0:
                raise ValueError("Raster pair exceeds 65 MB")
            width = inspect(path, y, x, role)
            if not new and not local and (records[role]["width"] != width or records[role]["url"] != url
                                          or records[role]["bytes"] != path.stat().st_size):
                raise ValueError("Terrain cache metadata mismatch")
            if role == "WBM" and width != records["DEM"]["width"]:
                raise ValueError("Water and elevation grids disagree")
            if new or local:
                records[role] = dict(sha256=expected, bytes=path.stat().st_size, width=width, url=url,
                                     acquired_utc=dt.datetime.now(dt.timezone.utc).isoformat() if new else "M2")
        if new:
            (dest/"source.json").write_text(json.dumps(records, indent=2), encoding="utf8")
            dest.rename(base)
    return base/(name+"DEM.tif"), base/(name+"WBM.tif"), records


def grid(lat, lon, online, page=None, verified=None, step=8., border=False, coast_path=None):
    """Sample the landing or one page of 128 posts a side. Source resolution remains ~30 m.
    With border the one post beyond each edge is returned too, and the cover stays on the posts."""
    rounded=location(lat,lon)
    if page is None:
        lat,lon=rounded
    import numpy as np
    import rasterio
    from rasterio.windows import Window
    from pyproj import Transformer
    from scipy.ndimage import map_coordinates
    # Project the local tangent plane back to the WGS84 ellipsoid. No global metres-per-degree scale.
    a, b = math.radians(lat), math.radians(lon)
    sa, ca, sb, cb = math.sin(a), math.cos(a), math.sin(b), math.cos(b)
    x0, y0, z0 = Transformer.from_crs(4979, 4978, always_xy=True).transform(lon, lat, 0)
    if page is None:
        u, v = np.meshgrid(np.arange(-2048, 2049, 8.), np.arange(-2048, 2049, 8.))
    else:
        # One sample beyond each border keeps slope, rock and forest shared.
        axis = np.arange(-1, 130)*float(step)
        u, v = np.meshgrid(axis+page[0]*128*step, axis+page[1]*128*step)
    ew, ns, _ = Transformer.from_crs(4978, 4979, always_xy=True).transform(
        x0-sb*u+sa*cb*v, y0+cb*u+sa*sb*v, z0-ca*v)
    ew = (ew+180)%360-180
    # One-degree tiles include their north and west edges. Sample each latitude row
    # with its own width (the longitudinal posting changes with latitude).
    row = np.floor((90-ns)*3600).astype(int)
    fy = (90-ns)*3600-row
    east = np.floor(ew).astype(int)
    tiles = set()
    requests = []
    for j in (0, 1):
        south = 89-(row+j)//3600
        for y in np.unique(south):
            for x in np.unique(east):
                mask = (south == y) & (east == x)
                if not mask.any():
                    continue
                tiles.add((int(y), int(x)))
                # A bilinear neighbour can cross the eastern edge.
                if np.any(ew[mask]-x > 1-1/360):
                    tiles.add((int(y), (int(x)+181)%360-180))
                requests.append((mask, int(y), int(x), j))
    if len(tiles) > 4:
        raise ValueError("This polar window exceeds the four-tile landing limit.")
    data = {}
    def source(y, x):
        if (y, x) not in tiles:
            raise ValueError("Unexpected raster boundary")
        if (y, x) not in data:
            data[y, x] = sources(y, x, online) if verified is None else verified.sources(y,x,online)
        return data[y, x]

    height = np.zeros_like(u)
    wet = np.zeros_like(u)
    marine = np.zeros_like(u) if coast_path is not None else None
    for mask, y, x, j in requests:
        width = source(y, x)[2]["DEM"]["width"]
        col = (ew[mask]-x)*width
        rows = (row[mask]+j)%3600
        fraction = col-np.floor(col)
        for i in (0, 1):
            cols = np.floor(col).astype(int)+i
            weight = (fy[mask] if j else 1-fy[mask])*(fraction if i else 1-fraction)
            for cross in (False, True):
                which = (cols >= width) == cross
                if not which.any():
                    continue
                dem, water, _ = source(y, (x+181)%360-180 if cross else x)
                r, c = rows[which], cols[which]%width
                first, left = int(r.min()), int(c.min())
                win = Window(left, first, int(c.max())+1-left, int(r.max())+1-first)
                for path, dest in ((dem, height), (water, wet)):
                    with rasterio.open(path) as src:
                        vals = src.read(1, window=win, masked=True)[r-first, c-left]
                    if (np.ma.is_masked(vals) or not np.isfinite(vals).all() or
                            (dest is height and (vals.min() < -500 or vals.max() > 9000)) or
                            (dest is wet and vals.max() > 3)):
                        raise ValueError("Missing or invalid terrain samples")
                    field = dest[mask]
                    field[which] += weight[which]*(vals.data if dest is height else vals.data != 0)
                    dest[mask] = field
                    if marine is not None and dest is wet:
                        ocean = marine[mask]
                        ocean[which] += weight[which]*(vals.data == 1)
                        marine[mask] = ocean
    if page is None and wet[256, 256] > .2:
        raise ValueError("The pin is over water. Move inland and try again.")
    if marine is not None and np.any(marine >= .5):
        # Class 1 in Copernicus WBM is ocean. Never infer salt water from
        # elevation or missing data. Signed distance in decimetres on 8 m posts.
        from scipy.ndimage import distance_transform_edt
        sea = marine >= .5
        d = distance_transform_edt(sea)-distance_transform_edt(~sea)
        d -= .5*np.sign(d)
        np.clip(np.rint(80*d),-32767,32767).astype("<i2").tofile(coast_path)
    geoid = checked(LOCAL/"2"/"us_nga_egm08_25.tif", GEOID) if verified is None else verified.geoid()
    with rasterio.open(geoid) as geo:
        # Wrap longitude, including the last half-post before 180 E.
        strip = geo.read(1, window=Window(0, max(0, int((90-ns.max())*24)-1), geo.width, 6))
        strip = np.concatenate((strip, strip[:, :1]), axis=1)
        n = map_coordinates(strip, [(90-ns)*24-max(0, int((90-ns.max())*24)-1), (ew+180)*24], order=1)
    if not np.isfinite(n).all() or np.max(abs(n)) > 120:
        raise ValueError("Geoid sample outside range")
    # Climate proxy only. No modern land-use masks. Mix woodland with openings,
    # expose bedrock on steep slopes and leave high or polar ground naturally bare.
    slope = np.hypot(*np.gradient(height, step))
    if page is None and slope[256, 256] > .68:
        raise ValueError("Slope too steep to stand here. Choose a gentler landing.")
    rock = np.clip((slope-.31)*2.6, 0., 1.)
    growing = np.clip((68-abs(lat)-np.maximum(height, 0)*.012)*.20, 0., 1.)
    wood = growing*np.clip(.64+.25*np.sin(u*.014+v*.026+lon)+.23*np.cos(v*.049-lat)+
                           .12*np.cos(u*.091-v*.012), 0., 1.)*(1-rock)
    rock = np.maximum(rock, 1-growing)
    habitat = np.stack((wood, rock, np.minimum(1, wet*3), wet), axis=-1)
    from scipy.ndimage import zoom
    if border:
        return np.rint((height+n)*1000).astype("<i4"), np.rint(habitat*255).astype("u1"), [v[2] for v in data.values()]
    if page is not None:
        height, n, habitat = height[1:-1,1:-1], n[1:-1,1:-1], habitat[1:-1,1:-1]
    ratio = (2*height.shape[0]-1)/height.shape[0]
    habitat = zoom(np.rint(habitat*255).astype("u1"), (ratio, ratio, 1), order=1)
    return np.rint((height+n)*1000).astype("<i4"), habitat, [v[2] for v in data.values()]


def timber(world):
    """Compile the owner's verified CC0 albedos to runtime mip chains, outside the save identity."""
    from PIL import Image
    base = Path(r"D:\Downloads\timberassets")
    assets = (("wood/color.png", "264e61b9f17d0e941e1ee11e727d6f015f68da554226e6e453fbbabe5cd31221"),
              ("roof/color.jpg", "5865ef77c2555691e9e01709a9d0d30f23c46bda238d65ef5f8faac1b91abc9f"),
              ("end/color.png", "7d84c5dcedf587264ce695e2e2dd6482a22d7ff06816ac753991be8a6b2d30ed"))
    if (world/"joinery").exists():
        return
    with TemporaryDirectory(dir=world) as work:
        cache = Path(work)/"joinery"
        cache.mkdir()
        for i, (path, sha) in enumerate(assets):
            with Image.open(checked(base/path, sha)) as im, (cache/f"{i}.rgba").open("xb") as out:
                level = im.convert("RGBA").resize((512,512),Image.Resampling.LANCZOS)
                for size in (256,128,64,32,16,8,4,2,1):
                    out.write(level.tobytes())
                    level = level.resize((size,size),Image.Resampling.BOX)
                out.write(level.tobytes())
        cache.rename(world/"joinery")


def prepare(parent, lat, lon, online=False, progress=None):
    report = progress or (lambda stage: None)
    report("Checking the expedition record")
    lat, lon = location(lat, lon)
    if parent not in (ROOT/"worlds", ROOT/"tests") or parent.resolve() != parent:
        raise ValueError("Unexpected expedition parent")
    out = destination(parent, lat, lon)
    if out.exists():
        doc = json.loads((out/"world.json").read_bytes())
        if out.resolve() != out or doc.get("expedition") != 1 or doc.get("pin") != [lat, lon]:
            raise ValueError("A different world already exists here")
        report("Restoring the expedition")
        timber(out)
        return out
    if shutil.disk_usage(parent).free < 10_000_000_000:
        raise ValueError("Insufficient free space")
    report("Checking the field surveys")
    original = json.loads(checked(PILOT/"nature"/"manifest.json", NATURE).read_bytes())
    with TemporaryDirectory(dir=parent) as tmp:
        world = Path(tmp)/"world"
        base = world/"nature"
        base.mkdir(parents=True)
        if (lat, lon) == location(*ANCHOR):
            report("Preparing the Loweswater survey")
            checked(PILOT/"terrain"/"height"/"manifest.json", PACK)
            shutil.copytree(PILOT/"terrain"/"height", world/"terrain"/"height")
            doc = json.loads((PILOT/"world.json").read_bytes())
            if doc["terrain"]["pack"]["manifest_sha256"] != PACK or doc["nature"] != NATURE:
                raise ValueError("Pilot pins changed")
            for name in ("habitat.rgba", "manifest.json"):
                shutil.copyfile(PILOT/"nature"/name, base/name)
        else:
            report("Surveying terrain and waterways")
            coast=base/"coast.i16"
            heights, field, evidence = grid(lat, lon, online, coast_path=coast)
            if coast.exists():
                original["sha256"][coast.name]=digest(coast)
                original["coast"]="Copernicus WBM class 1, signed distance dm, estimated shelf v1"
            heights.tofile(world/"ground.i32")
            field.tofile(base/"habitat.rgba")
            sha = digest(world/"ground.i32")
            original.update(version=3, pack=sha, anchor=[lat, lon], analysis="expedition-v1",
                            inputs=evidence, geoid=GEOID, notices=[NOTICE, DISCLAIMER])
            original["sha256"]["habitat.rgba"] = digest(base/"habitat.rgba")
            (base/"manifest.json").write_text(json.dumps(original, sort_keys=True, indent=2), encoding="utf8")
            doc = dict(format="worldforge-world", version=1, anchor=dict(lat_deg=lat, lon_deg=lon),
                       terrain=dict(generator="terrain.expedition", major=1, minor=0, sha256=sha),
                       nature=digest(base/"manifest.json"), note="GLO-30 surface with EGM2008, ecological preview")
        report("Preparing the wilderness")
        for i in range(15):
            name = f"{i}.rgba"
            shutil.copyfile(checked(PILOT/"nature"/name, original["sha256"][name]), base/name)
        doc.update(expedition=1, name=out.name, pin=[lat, lon], save="saves/world.wfsave")
        (world/"world.json").write_text(json.dumps(doc, indent=2), encoding="utf8")
        report("Preparing the timber stands")
        timber(world)
        report("Recording the expedition")
        world.rename(out)
    return out
