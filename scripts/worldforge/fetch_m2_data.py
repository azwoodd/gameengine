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
import sys
import tempfile
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
import xml.etree.ElementTree as ET

ROOT = Path(r"D:\WorldForge\downloads\m2")
COP = "https://copernicus-dem-30m.s3.amazonaws.com/"
PREFIX = "Copernicus_DSM_COG_10_N54_00_W004_00_DEM/"
META = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/"
PROJ = "https://cdn.proj.org/"
COVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
# Published ETags for multipart objects observed on 2026-12-12. These are
# continuity checks in addition to the local SHA-256, not replacements for it.
MULTIPART = {
    "2/us_nga_egm08_25.tif": "c873f04972c6df1749dc7295028a0882-10",
    "3/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif": "868aecf9c2b731a6bb888747e6152080-5",
    "4/031311031.tif": "c1acf39c40d65e99dde8dc0d34befd66-20",
    "4/031311031.geojson": "f69c424bbdc8e2b7d11324b1d02f9b0e-5",
    # D-28 southern objects, read by HEAD only on 2026-12-12 (no transfer). Used only if the actual
    # 031311031 raster confirms a southern gap.
    "4/031311033.tif": "1caf76e68c432f53cfcd0374c4fe8dc1-26",
    "4/031311033.geojson": "d97ba94bcb8473b709fdb19ec4a6249c-5",
}
ROLES = {"1": "production", "2": "production", "3": "production", "4": "production",
         "7": "validation", "8": "validation", "9": "validation", "O1": "validation"}
DEFERRED = {"5": "EA Survey DTM, NY12sw and NY11nw, 110 MB each: public URI resolved 2026-12-12 but served "
                 "unsized (chunked, no ETag or MD5, Range ignored); awaits a decision on a cap-only class",
            "6": "EA Survey first-return DSM, same tiles, caps and state as 5"}
# BGS Geology 625k GeoPackage (OGL), validation only (D-20). Download page
# https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/ (created 2024-12-05). Served directly with no
# redirect, ranges accepted, no ETag or MD5; the size is from Content-Range, 2026-12-12. The page's
# per-load "refresh" nonce is not part of the pinned URL.
BGS_625K = "https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/?wpdmdl=115345"
# OS Downloads API, release 2026-10 (requeried 2026-12-12: GB GeoPackage 52461242 bytes, MD5 below).
OS_RIVERS = "https://api.os.uk/downloads/v1/products/OpenRivers/downloads?area=GB&format=GeoPackage&redirect"
# The only sources allowed one redirect: exact HTTPS host and exact object path of the reviewed release.
# The signed query of the destination is temporary: never logged, printed or stored.
REVIEWED_REDIRECTS = {OS_RIVERS: ("omseprd1stdstordownload.blob.core.windows.net",
                                  "/downloads/OpenRivers/2026-10/allGB/Geopackage/oprvrs_gpkg_gb.zip")}
PROVIDER_MD5 = {"9/oprvrs_gpkg_gb.zip": "dd777b3f966fb814ae2352d9c2076cd4",
                # Single-part S3 object: its ETag (HEAD, 2026-12-12) is the MD5 of the bytes.
                "4/031311033.tif.msk": "dc127580d539ba21572502ca57c3cd61"}


@dataclass(frozen=True)
class Source:
    dataset: str
    url: str
    size: int
    kind: str
    filename: str = ""

    @property
    def name(self):
        return self.filename or self.url.rsplit("/", 1)[1]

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
    yield Source("9", OS_RIVERS, 52461242, "zip", "oprvrs_gpkg_gb.zip")
    yield Source("O1", BGS_625K, 16680428, "zip", "BGS_Geology_625k_bedrock_gpkg.zip")


def southern_sources():
    # D-28 only. Never add these to the unconditional acquisition plan.
    yield Source("4", META+"chm/031311033.tif", 215758038, "tiff")
    yield Source("4", META+"msk/031311033.tif.msk", 6215877, "tiff")
    yield Source("4", META+"metadata/031311033.geojson", 35802591, "json")


def southern_gap(root):
    """Require geometric evidence from the actual verified raster, not nominal quadkey arithmetic."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"/"worldforge_bake"))
    try:
        from loweswater import canopy_footprint
    finally:
        sys.path.pop(0)
    report = canopy_footprint(root)
    print("031311031 raster footprint", json.dumps(report, sort_keys=True), flush=True)
    return report["analysis_south"] > 0


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect requires source review")


class ReviewedRedirect(HTTPRedirectHandler):
    """At most one redirect, only for a reviewed source, only to its exact HTTPS host and object path.
    Messages name scheme, host and path only, never the signed query."""
    def __init__(self, url):
        super().__init__()
        if url not in REVIEWED_REDIRECTS:
            raise ValueError("redirect requires source review")
        self.host, self.path = REVIEWED_REDIRECTS[url]
        self.used = False

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        where = f"{u.scheme}://{u.hostname}{u.path}"
        try:
            port = u.port
        except ValueError:
            port = -1
        if (self.used or code not in (301, 302, 303, 307, 308) or u.scheme != "https" or
                u.hostname != self.host or u.path != self.path or u.username or u.password or
                port not in (None, 443)):
            raise ValueError("redirect destination not reviewed: " + where)
        self.used = True
        return Request(newurl, headers={"Accept-Encoding": "identity"})


def request(url):
    if url in REVIEWED_REDIRECTS:
        handler = ReviewedRedirect(url)
        response = build_opener(handler).open(Request(url, headers={"Accept-Encoding": "identity"}), timeout=40)
        final = urlsplit(response.geturl())
        if (response.status != 200 or not handler.used or final.hostname != handler.host or
                final.path != handler.path or response.headers.get("Content-Encoding", "identity") != "identity"):
            response.close()
            raise ValueError("unexpected HTTP response")
        return response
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
                     "json": marker.startswith(b"{"), "pdf": chunk.startswith(b"%PDF-"),
                     "zip": chunk.startswith(b"PK\x03\x04")}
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


def multipart_tag(file):
    parts = []
    with file.open("rb") as f:
        while block := f.read(8*1024**2):
            parts.append(hashlib.md5(block, usedforsecurity=False).digest())
    return hashlib.md5(b"".join(parts), usedforsecurity=False).hexdigest()+"-"+str(len(parts))


def read_range(spec, start, tag):
    """Only continue the same object, at the exact next byte, without redirects."""
    headers = {"Accept-Encoding": "identity", "If-Match": '"'+tag+'"', "Range": f"bytes={start}-"}
    response = build_opener(DirectOnly()).open(Request(spec.url, headers=headers), timeout=40)
    h = response.headers
    if (response.status != 206 or response.geturl() != spec.url or
            h.get("Content-Encoding", "identity") != "identity" or
            h.get("ETag") != headers["If-Match"] or
            h.get("Content-Length") != str(spec.size-start) or
            h.get("Content-Range") != f"bytes {start}-{spec.size-1}/{spec.size}"):
        response.close()
        raise ValueError("unexpected range or object version")
    return response


def resume_part(spec, part, deadline, reader=read_range):
    """Private staging only. A guard stop can leave a prefix but never publish it."""
    tag = MULTIPART[spec.key]
    if part.is_symlink() or part.resolve() != part.absolute():
        raise ValueError("unexpected partial file path")
    start = part.stat().st_size if part.exists() else 0
    if start > spec.size:
        raise ValueError("oversized partial file")
    if start < spec.size:
        with reader(spec, start, tag) as response, part.open("ab" if start else "xb") as dest:
            if dest.tell() != start:
                raise ValueError("staged length changed")
            while dest.tell() < spec.size:
                if time.monotonic() >= deadline:
                    dest.flush()
                    os.fsync(dest.fileno())
                    print("Paused at", dest.tell(), "of", spec.size, "bytes", flush=True)
                    return None
                remaining = spec.size-dest.tell()
                block = response.read(min(64*1024, remaining))
                if not block or len(block) > remaining:
                    raise ValueError("incomplete or excessive range")
                dest.write(block)
            dest.flush()
            os.fsync(dest.fileno())
    # A recovered prefix may predate this downloader. Require the exact provider
    # multipart fingerprint for the WHOLE file before trusting any of its bytes.
    if multipart_tag(part) != tag:
        raise ValueError("provider multipart digest mismatch")
    with part.open("rb") as f:
        return checked_bytes(f, spec)


def acquire(root, spec, records, opener=request, *, deadline=None, recover=None):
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
    def publish(part, sha):
        if spec.key in PROVIDER_MD5:
            md5 = hashlib.md5(usedforsecurity=False)
            with part.open("rb") as f:
                while block := f.read(1024**2):
                    md5.update(block)
            if md5.hexdigest() != PROVIDER_MD5[spec.key]:
                raise ValueError("provider MD5 mismatch")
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
    if deadline is not None and spec.key in MULTIPART:
        part = target.with_name(target.name+".partial")
        if recover is not None:
            if (recover.name != "data.part" or recover.parent.parent != target.parent or
                    not recover.parent.name.startswith("tmp") or recover.resolve(strict=True) != recover or
                    not recover.is_file() or not 0 < recover.stat().st_size <= spec.size):
                raise ValueError("unexpected interrupted transfer")
            with recover.open("rb") as old_part, part.open("xb") as new_part:
                shutil.copyfileobj(old_part, new_part, length=1024**2)
        sha = resume_part(spec, part, deadline)
        if sha is None:
            return "paused"
        publish(part, sha)
    else:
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
            publish(part, sha)
    return "downloaded"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="transfer selected objects sequentially")
    parser.add_argument("--slice-seconds", type=int, help="pause multipart transfers before the guard timeout")
    parser.add_argument("--recover-part", type=Path, help="copy an interrupted pre-resume prefix for --object")
    parser.add_argument("--object", choices=[s.key for s in sources()], help="limit selected datasets to one file")
    parser.add_argument("--south-if-needed", action="store_true",
                        help="check actual 031311031 coverage before any D-28 acquisition")
    parser.add_argument("--datasets", nargs="+", choices=sorted(ROLES), default=["1", "2", "3", "4"])
    args = parser.parse_args()
    todo = [s for s in sources() if s.dataset in args.datasets]
    if args.object:
        todo = [s for s in todo if s.key == args.object]
        if not todo or args.south_if_needed:
            parser.error("--object must match a selected dataset and cannot be combined with --south-if-needed")
    if args.slice_seconds is not None and not 1 <= args.slice_seconds <= 3500:
        parser.error("allow 1 to 3500 seconds, leaving at least 100 seconds of guard headroom")
    if args.recover_part and (not args.slice_seconds or args.object not in MULTIPART):
        parser.error("--recover-part requires --slice-seconds and a pinned multipart --object")
    deadline = time.monotonic()+args.slice_seconds if args.slice_seconds else None
    print("Pending validation endpoints:", DEFERRED)
    if args.south_if_needed and "4" not in args.datasets:
        parser.error("--south-if-needed requires dataset 4")
    if not args.fetch:
        for spec in todo:
            print(spec.key, spec.size, ROLES[spec.dataset], spec.url)
        print("Total bytes", sum(s.size for s in todo))
        if args.south_if_needed:
            print("Conditional only, if raster confirms southern gap:", sum(s.size for s in southern_sources()))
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
        if deadline and time.monotonic() >= deadline:
            print("Paused before", spec.key, flush=True)
            return
        result = acquire(ROOT, spec, manifest, deadline=deadline, recover=args.recover_part)
        print(spec.key, result, flush=True)
        if result == "paused":
            return
    if args.south_if_needed and southern_gap(ROOT):
        for spec in southern_sources():
            if deadline and time.monotonic() >= deadline:
                print("Paused before", spec.key, flush=True)
                return
            result = acquire(ROOT, spec, manifest, deadline=deadline)
            print(spec.key, result, flush=True)
            if result == "paused":
                return


if __name__ == "__main__":
    main()
