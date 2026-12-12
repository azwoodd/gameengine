"""D-19 Loweswater acquisition. Dry run by default. Use only with scripts/guard.py.

Original source objects remain outside the repository. A successful transfer does
not approve geographic coverage, source notices or inclusion in a published pack.
"""
import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request
import xml.etree.ElementTree as ET

ROOT = Path(r"D:\WorldForge\downloads\m2")
COP = "https://copernicus-dem-30m.s3.amazonaws.com/"
PREFIX = "Copernicus_DSM_COG_10_N54_00_W004_00_DEM/"
META = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/"
PROJ = "https://cdn.proj.org/"
COVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
ROLES = {"1": "production", "2": "production", "3": "production", "4": "production",
         "7": "validation", "8": "validation"}
DEFERRED = {"5": "verify EA DTM ZIP endpoint and terms, NY12sw and NY11nw, 110 MB each",
            "6": "verify EA first return ZIP endpoint, same tiles and caps",
            "9": "verify OS Open Rivers release, URL, MD5 and redirect target, cap 80 MB",
            "O1": "verify BGS 625k GeoPackage distribution URL and terms, cap 200 MB"}


@dataclass(frozen=True)
class Source:
    dataset: str
    url: str
    size: int
    kind: str

    @property
    def name(self):
        return self.url.rsplit("/", 1)[1]

    @property
    def key(self):
        return self.dataset + "/" + self.name


def sources():
    for code, size in (("DEM", 15250864), ("WBM", 101862), ("EDM", 146759),
                       ("FLM", 144770), ("HEM", 15896861)):
        sub = "" if code == "DEM" else "AUXFILES/"
        yield Source("1", COP+PREFIX+sub+PREFIX[:-4]+code+".tif", size, "tiff")
    yield Source("1", COP+PREFIX+"Copernicus_DSM_10_N54_00_W004_00.xml", 44711, "xml")
    yield Source("1", COP+PREFIX+"INFO/eula_F.pdf", 117522, "pdf")
    yield Source("2", PROJ+"us_nga_egm08_25.tif", 80585622, "tiff")
    yield Source("3", COVER+"ESA_WorldCover_10m_2021_v200_N54W006_Map.tif", 39101570, "tiff")
    yield Source("4", META+"chm/031311031.tif", 164740478, "tiff")
    yield Source("4", META+"msk/031311031.tif.msk", 6126889, "tiff")
    yield Source("4", META+"metadata/031311031.geojson", 38629966, "json")
    yield Source("7", PROJ+"uk_os_OSGM15_GB.tif", 1540925, "tiff")
    yield Source("8", PROJ+"uk_os_OSTN15_NTv2_OSGBtoETRS.tif", 3035814, "tiff")


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect requires source review")


def request(url):
    response = build_opener(DirectOnly()).open(Request(url, headers={"Accept-Encoding": "identity"}), timeout=40)
    if response.status != 200 or response.geturl() != url or response.headers.get("Content-Encoding", "identity") != "identity":
        response.close()
        raise ValueError("unexpected HTTP response")
    return response


def cop_catalogue():
    # Only metadata. Reject unknown or renamed objects rather than guessing an alternative.
    query = urlencode({"list-type": 2, "prefix": PREFIX, "max-keys": 100})
    with request(COP+"?"+query) as stream:
        body = stream.read(256*1024+1)
    if len(body) > 256*1024 or b"<!DOCTYPE" in body.upper():
        raise ValueError("invalid listing")
    doc = ET.fromstring(body)
    if doc.findtext("{*}IsTruncated") != "false":
        raise ValueError("incomplete listing")
    return {COP+e.findtext("{*}Key"): int(e.findtext("{*}Size")) for e in doc.findall("{*}Contents")}


def checked_bytes(stream, spec, dest=None):
    sha = hashlib.sha256()
    count = 0
    while True:
        chunk = stream.read(min(1024**2, spec.size-count+1))
        if not chunk:
            break
        if count+len(chunk) > spec.size:
            raise ValueError("source exceeds approved byte count")
        if count == 0:
            marker = chunk.lstrip(b"\xef\xbb\xbf \r\n\t")
            valid = {"tiff": chunk[:4] in (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"),
                     "xml": marker.startswith(b"<") and b"<html" not in marker[:512].lower(),
                     "json": marker.startswith(b"{"), "pdf": chunk.startswith(b"%PDF-")}
            if not valid[spec.kind]:
                raise ValueError("unexpected file header")
        sha.update(chunk)
        count += len(chunk)
        if dest is not None:
            dest.write(chunk)
    if count != spec.size:
        raise ValueError("incomplete file")
    return sha.hexdigest()


def save_manifest(root, manifest):
    with tempfile.NamedTemporaryFile(dir=root, delete=False, mode="w", encoding="utf-8") as tmp:
        json.dump(manifest, tmp, sort_keys=True, indent=2)
        tmp.write("\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    Path(tmp.name).replace(root/"manifest.json")


def acquire(root, spec, records, opener=request):
    target = root/spec.key
    if not target.resolve().is_relative_to(root.resolve()) or target.is_symlink():
        raise ValueError("path outside dataset directory")
    old = records["files"].get(spec.key)
    identity = {"url": spec.url, "bytes": spec.size, "role": ROLES[spec.dataset], "dataset": spec.dataset}
    if target.exists():
        if not old or any(old.get(k) != v for k, v in identity.items()):
            raise ValueError("existing file without matching acquisition record")
        with target.open("rb") as stream:
            if checked_bytes(stream, spec) != old["sha256"]:
                raise ValueError("local checksum mismatch")
        return "verified"
    if shutil.disk_usage(root).free < spec.size + 2*1024**3:
        raise ValueError("insufficient free storage")
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        part = Path(temp)/"data.part"
        with opener(spec.url) as stream:
            length = stream.headers.get("Content-Length")
            if length is not None and int(length) != spec.size:
                raise ValueError("provider size changed")
            with part.open("xb") as out:
                sha = checked_bytes(stream, spec, out)
                out.flush()
                os.fsync(out.fileno())
        if old and (old.get("sha256") != sha or any(old.get(k) != v for k, v in identity.items())):
            raise ValueError("source changed since earlier acquisition")
        records["files"][spec.key] = {**identity, "sha256": sha,
                                      "acquired_utc": datetime.now(timezone.utc).isoformat()}
        # Persist the digest first. On interruption a missing file can be re-fetched only
        # with matching bytes. On Windows rename is atomic and rejects existing files.
        save_manifest(root, records)
        if os.name == "nt":
            part.rename(target)
        else:
            os.link(part, target)
    return "downloaded"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="transfer selected objects sequentially")
    parser.add_argument("--datasets", nargs="+", choices=sorted(ROLES), default=["1", "2", "3", "4"])
    args = parser.parse_args()
    todo = [s for s in sources() if s.dataset in args.datasets]
    print("Pending validation endpoints:", DEFERRED)
    print("Review coverage of 031311031 before use. Southern neighbour not approved.")
    if not args.fetch:
        for spec in todo:
            print(spec.key, spec.size, ROLES[spec.dataset], spec.url)
        print("Total bytes", sum(s.size for s in todo))
        return
    if ROOT.resolve() != ROOT or not ROOT.parent.is_dir():
        raise ValueError("unexpected data directory")
    ROOT.mkdir(exist_ok=True)
    path = ROOT/"manifest.json"
    if path.is_symlink():
        raise ValueError("unexpected manifest link")
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"version": 1, "files": {}}
    if manifest.get("version") != 1 or not isinstance(manifest.get("files"), dict):
        raise ValueError("unknown manifest schema")
    if any(s.dataset == "1" and not (ROOT/s.key).exists() for s in todo):
        listing = cop_catalogue()
        for spec in todo:
            if spec.dataset == "1" and listing.get(spec.url) != spec.size:
                raise ValueError("check Copernicus object name or size before transfer: "+spec.key)
    for spec in todo:
        print(spec.key, acquire(ROOT, spec, manifest), flush=True)


if __name__ == "__main__":
    main()
