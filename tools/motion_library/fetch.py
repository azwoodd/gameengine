"""Resumable, verified downloads for the collector.

A file is written to <name>.part beside its destination, with <name>.part.json recording the URL, the
server's ETag / Last-Modified and the expected size. A restart resumes with an HTTP Range request only when
the server advertises byte ranges and still reports the same ETag/Last-Modified; otherwise it starts again.
The stream is capped at the expected size (or the reservation when the size is unknown), free space is
re-checked every few megabytes, HTML error pages are rejected, the file signature and checksum are verified,
and only then is the file atomically renamed into place."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "AyseMotionCollector/0.1 (offline asset tool)"
CHUNK = 1 << 20
SIGNATURES = {"zip": [b"PK\x03\x04", b"PK\x05\x06"], "fbx": [b"Kaydara FBX Binary"], "bvh": [b"HIERARCHY"],
              "glb": [b"glTF"], "txt": [], "html_ok": []}


class FetchError(RuntimeError):
    pass


def digest(path, algo="sha256"):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def sniff(path, kind):
    with open(path, "rb") as f:
        head = f.read(512)
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped[:15].lower().startswith((b"<!doctype html", b"<html")) and kind != "html_ok":
        raise FetchError(f"{path.name}: the server sent an HTML page, not a {kind} file")
    sigs = SIGNATURES.get(kind, [])
    if sigs and not any(stripped.startswith(s) or head.startswith(s) for s in sigs):
        raise FetchError(f"{path.name}: not a {kind} file (starts {head[:16]!r})")


def _open(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout)


def probe(url):
    """HEAD request: (size or None, etag, last_modified, accepts_ranges)."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        size = r.headers.get("Content-Length")
        return (int(size) if size and size.isdigit() else None, r.headers.get("ETag"),
                r.headers.get("Last-Modified"), r.headers.get("Accept-Ranges", "").lower() == "bytes")


def download(url, dest, kind, expected_size=None, checksum=None, ledger=None, log=print, cancel=None,
             max_bytes=None, retries=4):
    """Fetch url into dest (resuming a matching .part). Returns {"bytes", "sha256", "etag", ...}."""
    dest = Path(dest)
    if ledger is not None:
        ledger.check_path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    meta_path = dest.with_name(dest.name + ".part.json")
    size, etag, modified, ranges = probe(url)
    if expected_size and size and size != expected_size:
        raise FetchError(f"{dest.name}: server reports {size} bytes, the registry expects {expected_size}")
    total = size or expected_size
    cap = total or max_bytes
    if cap is None:
        raise FetchError(f"{dest.name}: unknown size and no byte cap")
    have = 0
    if part.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            meta = {}
        same = meta.get("url") == url and ((etag and meta.get("etag") == etag) or
                                           (not etag and modified and meta.get("last_modified") == modified))
        if ranges and same and part.stat().st_size <= cap:
            have = part.stat().st_size
            log(f"  resuming {dest.name} at {have / 1e6:.1f} MB")
        else:
            part.unlink()
    meta_path.write_text(json.dumps({"url": url, "etag": etag, "last_modified": modified, "size": total}),
                         encoding="utf-8")
    attempt = 0
    while True:
        if have and total and have >= total:
            break
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with _open(url, headers) as r:
                if have and r.status != 206:
                    have = 0  # the server ignored the range: start again
                    part.unlink(missing_ok=True)
                got_etag = r.headers.get("ETag")
                if etag and got_etag and got_etag != etag:
                    raise FetchError(f"{dest.name}: content changed during download")
                mode = "ab" if have else "wb"
                last = time.monotonic()
                with open(part, mode) as f:
                    while True:
                        if cancel is not None and cancel():
                            raise FetchError("cancelled")
                        block = r.read(CHUNK)
                        if not block:
                            break
                        if have + len(block) > cap:
                            raise FetchError(f"{dest.name}: stream exceeds {cap} bytes")
                        f.write(block)
                        have += len(block)
                        if ledger is not None and have % (16 * CHUNK) < CHUNK and not ledger.floor_ok(cap - have):
                            raise FetchError("free space reached the floor; paused (the .part file resumes later)")
                        if time.monotonic() - last > 5:
                            last = time.monotonic()
                            log(f"  {dest.name}: {have / 1e6:.0f} / {cap / 1e6:.0f} MB")
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            attempt += 1
            if attempt > retries:
                raise FetchError(f"{dest.name}: {e}") from e
            wait = min(60, 2 ** attempt)
            log(f"  {dest.name}: {e}; retrying in {wait} s")
            time.sleep(wait)
            have = part.stat().st_size if part.exists() and ranges else 0
            if not ranges:
                part.unlink(missing_ok=True)
    if total and part.stat().st_size != total:
        raise FetchError(f"{dest.name}: {part.stat().st_size} bytes, expected {total}")
    sniff(part, kind)
    sha = digest(part)
    if checksum:
        algo, _, want = checksum.partition(":")
        got = sha if algo == "sha256" else digest(part, algo)
        if got.lower() != want.lower():
            part.unlink()
            raise FetchError(f"{dest.name}: {algo} {got} does not match the published {want}")
    os.replace(part, dest)
    meta_path.unlink(missing_ok=True)
    return {"bytes": dest.stat().st_size, "sha256": sha, "etag": etag, "last_modified": modified, "url": url,
            "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
