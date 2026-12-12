"""Build an isolated, disposable Loweswater nature pilot. Only production fields and CC0 inputs."""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import sys
import zipfile
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m2_loweswater_views as views
import m2_loweswater_runs as runs

ROOT = Path(r"D:\WorldForge")
SOURCE = ROOT/"tests"/"m2-ground-south-C"
LIB = Path(r"D:\Downloads\environmentassets")
PACK = "c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd"
ANALYSIS = "c2a6956be8e043de13130d10c21a508094719648e217acf7b8218a56a7abef16"
INDEX = "1e2a8c6993796df1b1cc80c6889d7faf44cca82a219f3f03b4a016df34df113b"
ANCHOR = (54.57750791559553, -3.351243678446849)
LAYERS = ("leafy_grass", "forest_floor", "mossy_rock", "river_small_rocks")


def checked(path, sha):
    if path.resolve(strict=True) != path or runs.sha256(path) != sha:
        raise ValueError(f"source identity mismatch {path}")
    return path


def ramp(x, a, b):
    t = np.clip((x-a)/(b-a), 0., 1.)
    return t*t*(3.-2.*t)


def habitat():
    """A 4 km map in local XZ, half-open lake edge in alpha. No land-use labels."""
    base = SOURCE/"analysis"
    meta = json.loads(checked(base/"manifest.json", ANALYSIS).read_bytes())
    tr = views.lw.projection()
    def xz(x, y):
        lon, lat = tr.transform(x, y, errcheck=True)
        return np.array(views.local_xz(ANCHOR, lat, lon))
    # Linearise grid convergence over the small pilot, preserving the exact spawn.
    ex, ny = 312755., 521095.
    origin = xz(ex, ny)
    axes = np.array([(xz(ex+100, ny)-origin)/100, (xz(ex, ny-100)-origin)/100]).T
    inv = np.linalg.inv(axes)
    z, x = np.mgrid[-2048:2049:4, -2048:2049:4].astype("f4")
    col = (ex-308015+inv[0, 0]*x+inv[0, 1]*z)/30
    row = (525385-ny+inv[1, 0]*x+inv[1, 1]*z)/30

    def field(name):
        s = meta["fields"][name]
        path = checked(base/(name+".bin"), s["sha256"])
        a = np.fromfile(path, s["dtype"]).reshape(s["shape"]).astype("f4")
        return ndi.map_coordinates(np.nan_to_num(a), (row, col), order=1)

    rng = np.random.default_rng(31017)
    def pattern(width):
        noise = rng.standard_normal((int(4100/width)+6,)*2, dtype=np.float32)
        return ndi.map_coordinates(noise, ((z+2048)/width+2, (x+2048)/width+2), order=3)

    slope, altitude = field("slope_deg"), field("ground_orthometric_m")
    wet = ramp(field("wetness_index"), 6, 12)
    edge = ndi.gaussian_filter(field("pilot_lake"), 1.5)
    coarse, mid, fine = pattern(98), pattern(33), pattern(9)
    stone = ramp(slope+3*mid+4*fine, 18, 38)
    # Closed groves, damp margins, wind-exposed fells and open glades.
    shelter = 1.-ramp(altitude+20*mid, 275, 485)
    fertility = .85*coarse+.58*mid+.32*fine+.42*wet+.35
    woods = ramp(fertility, -.6, .95)*shelter*(1.-stone)
    woods *= ramp(np.hypot(x, z), 8, 24)
    shore = ramp(edge+.04*fine, .025, .45)
    weights = np.stack([woods*.92*(1-shore), stone*(1-shore), shore, edge], axis=2)
    result = np.rint(weights*255).clip(0, 255).astype("u1")
    if not (np.any(edge > .9) and np.any(woods > .8) and np.isfinite(weights).all()):
        raise ValueError("invalid habitat")
    return result


def branch():
    # Original compound leaf sprays with a woody midrib. Draw at 2x before mip generation.
    rng = np.random.default_rng(70025)
    out = Image.new("RGBA", (1024, 1024), (77, 110, 31, 0))
    d = ImageDraw.Draw(out)
    def shoot(at, end, depth):
        delta = end-at
        perp = np.array([-delta[1], delta[0]])
        d.line([tuple(at), tuple(end)], (83, 65, 29, 255), width=2+depth*3)
        for i in range(1, 9):
            t = i*.112
            p = at+t*delta
            tip = p+delta*rng.uniform(.1, .26)+perp*((-1)**i*(.42-.32*t)*rng.uniform(.65, 1.25))
            if depth:
                shoot(p, tip, depth-1)
            else:
                v = tip-p
                v *= 64/max(2, np.linalg.norm(v))*rng.uniform(.6, 1.4)
                w = np.array([-v[1], v[0]])*.31
                color = np.array([99, 127, 38])*rng.uniform(.5, 1.32)
                for sign in (1., -1.):
                    pts = [p, p+.27*v+sign*w*.84, p+.56*v+sign*w, p+v]
                    d.polygon([tuple(s) for s in pts], tuple(int(q) for q in color)+(255,))
                    color *= .8
    for target in ((487, 113), (159, 390), (836, 330)):
        shoot(np.array([512., 1000.]), np.array(target), 2)
    return out.resize((512, 512), Image.Resampling.LANCZOS)


def write_mips(im, path):
    with path.open("xb") as f:
        while True:
            f.write(im.tobytes())
            if im.width == 1:
                break
            im = im.resize((im.width//2, im.height//2), Image.Resampling.BOX)


def materials(base):
    report = json.loads(checked(ROOT/"tests"/"m2-material-library-check.json", INDEX).read_bytes())
    listing = checked(LIB/"manifest.csv", report["listing_sha256"]["manifest.csv"])
    with listing.open(encoding="utf-8-sig") as f:
        info = {r["id"]: r for r in csv.DictReader(f) if r["source"] == "PolyHaven"}
    data = {r["id"]: r for r in report["records"] if r["source"] == "PolyHaven"}
    sources = {}
    for j, key in enumerate(LAYERS):
        record = info[key]
        if record["licence"] != "CC0-1.0" or record["status"] != "downloaded":
            raise ValueError(key)
        sources[key] = dict(page=record["page"], licence=record["licence"], files={})
        files = {f["name"]: f["sha256"] for f in data[key]["files"]}
        for i, channel in enumerate(("albedo", "normal_gl", "arm")):
            name = f"{key}_{channel}_2k.png"
            p = checked(LIB/record["folder"]/name, files[name])
            sources[key]["files"][name] = files[name]
            with Image.open(p) as src:
                if src.size != (2048, 2048):
                    raise ValueError(name)
                write_mips(src.convert("RGB").resize((512, 512), Image.Resampling.LANCZOS).convert("RGBA"),
                           base/f"{3*j+i}.rgba")
    write_mips(branch(), base/"12.rgba")
    item = next(r for r in report["records"] if r["source"] == "ambientCG" and r["id"] == "Bark001")
    with listing.open(encoding="utf-8-sig") as f:
        record = next(r for r in csv.DictReader(f) if r["source"] == "ambientCG" and r["id"] == "Bark001")
    if record["licence"] != "CC0-1.0" or record["status"] != "downloaded":
        raise ValueError("bark licence")
    name = "Bark001_2K-PNG.zip"
    sha = next(f["sha256"] for f in item["files"] if f["name"] == name)
    sources["Bark001"] = dict(page=record["page"], licence=record["licence"], files={name: sha})
    with zipfile.ZipFile(checked(LIB/record["folder"]/name, sha)) as z:
        for j, channel in enumerate(("Color", "NormalGL"), 13):
            with z.open(f"Bark001_2K-PNG_{channel}.png") as f, Image.open(f) as src:
                if src.size != (1024, 2048):
                    raise ValueError(name)
                write_mips(src.convert("RGB").resize((512, 512), Image.Resampling.LANCZOS).convert("RGBA"),
                           base/f"{j}.rgba")
    return sources


def prepare(out):
    out = out.resolve()
    if out.exists() or out.parent not in (ROOT/"tests", ROOT/"worlds"):
        raise ValueError("use a fresh pilot world under tests or worlds")
    checked(SOURCE/"pack"/"manifest.json", PACK)
    with TemporaryDirectory(dir=out.parent) as tmp:
        world = Path(tmp)/"world"
        runs.make_world(world, SOURCE/"pack", ANCHOR)
        base = world/"nature"
        base.mkdir()
        field = habitat()
        field.tofile(base/"habitat.rgba")
        sources = materials(base)
        doc = {"version": 2, "pack": PACK, "anchor": list(ANCHOR), "analysis": ANALYSIS, "sources": sources,
               "sha256": {f.name: runs.sha256(f) for f in sorted(base.iterdir())}}
        (base/"manifest.json").write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
        m = json.loads((world/"world.json").read_bytes())
        m.update(name="loweswater-nature", nature=runs.sha256(base/"manifest.json"))
        (world/"world.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
        world.rename(out)
        print(out, m["nature"], "wood, rock, shore, lake means", field.mean(axis=(0, 1)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    prepare(ap.parse_args().out)
