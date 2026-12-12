"""The four unsized EA Survey deliveries approved for validation only, 12 Dec 2026.
No general cap-only mode. No extraction, redirects, resume or replacement of pinned objects.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import zipfile

import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_m2_data as acq

CAP = 110_000_000
TILES = {"NY1020": ("NY12sw", 520000), "NY1015": ("NY11nw", 515000)}
PRODUCTS = {"5": "lidar_composite_dtm", "6": "lidar_composite_first_return_dsm"}
SOURCES = {
    f"{dataset}/{product}-2022-1-{name}.zip":
    (f"https://environment.data.gov.uk/tiles/collections/survey/{product}/2022/1/{tile}", bottom)
    for tile, (name, bottom) in TILES.items() for dataset, product in PRODUCTS.items()
}


def transfer(src, dest, cap=CAP):
    if src.headers.get_content_type() != "application/zip":
        raise ValueError("EA response was not a ZIP")
    size, h = 0, hashlib.sha256()
    while True:
        buf = src.read(min(1 << 18, cap-size+1))
        if not buf:
            break
        size += len(buf)
        if size > cap:
            raise ValueError("EA response over cap")
        h.update(buf)
        dest.write(buf)
    return size, h.hexdigest()


def inspect(path, bottom):
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries) > 64 or sum(e.file_size for e in entries) > 150_000_000:
            raise ValueError("unexpected EA archive contents")
        tifs = [e.filename for e in entries if e.filename.lower().endswith((".tif", ".tiff"))]
        if len(tifs) != 1 or any(c in tifs[0] for c in (":", "..", "\\", "!")) or tifs[0].startswith("/"):
            raise ValueError(f"expected one local TIFF, got {tifs!r}")
        if z.testzip() is not None:
            raise ValueError("bad EA CRC")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"):
        with rasterio.open(f"zip://{path.as_posix()}!{tifs[0]}", driver="GTiff") as src:
            if (src.crs is None or src.crs.to_epsg() != 27700 or src.count != 1 or
                    src.shape != (5000, 5000) or src.dtypes != ("float32",) or
                    tuple(src.transform)[:6] != (1., 0., 310000., 0., -1., float(bottom+5000))):
                raise ValueError(f"wrong EA grid {src.crs} {src.shape} {src.dtypes} {src.transform}")
            if not src.read(1, masked=True, out_shape=(64, 64)).count():
                raise ValueError("empty EA delivery")
    return tifs[0]


def verify(root, key, record):
    url, bottom = SOURCES[key]
    path = root/key
    if (record["url"] != url or record["role"] != "validation" or record["dataset"] != key[0]
            or path.resolve(strict=True) != path or not 0 < path.stat().st_size == record["bytes"] <= CAP):
        raise ValueError("EA identity mismatch")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != record["sha256"]:
            raise ValueError("EA digest mismatch")
    if inspect(path, bottom) != record["member"]:
        raise ValueError("changed EA raster")
    return f"zip://{path.as_posix()}!{record['member']}"


def acquire(key):
    url, bottom = SOURCES[key]
    root = acq.ROOT.resolve(strict=True)
    path = root/key
    path.parent.mkdir(exist_ok=True)
    if path.resolve() != path:
        raise ValueError("external path")
    original = (root/"manifest.json").read_bytes()
    manifest = json.loads(original)
    if manifest["version"] != 1:
        raise ValueError("unknown manifest")
    files = manifest["files"]
    if key in files:
        verify(root, key, files[key])
    else:
        if path.exists():
            raise ValueError("untracked EA file")
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            part = Path(tmp)/path.name
            print("receiving", key, flush=True)
            with acq.request(url) as src, part.open("xb") as dst:
                if path.name.lower() != (src.headers.get_filename() or "").lower():
                    raise ValueError("wrong EA product name " + str(src.headers.get_filename()))
                size, sha = transfer(src, dst)
                dst.flush()
                os.fsync(dst.fileno())
            member = inspect(part, bottom)
            files[key] = dict(dataset=key[0], role="validation", url=url, member=member, bytes=size,
                              sha256=sha, acquired_utc=datetime.now(timezone.utc).isoformat(),
                              integrity="direct HTTPS + 110 MB cap + ZIP CRC + grid + SHA-256 on receipt")
            if (root/"manifest.json").read_bytes() != original:
                raise ValueError("acquisition manifest changed")
            part.rename(path)
            acq.save_manifest(root, manifest)
    print(key, files[key]["bytes"], files[key]["sha256"], files[key]["member"], flush=True)


if __name__ == "__main__":
    for item in SOURCES:
        acquire(item)
