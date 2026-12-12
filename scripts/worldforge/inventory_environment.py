"""Read one collector snapshot without touching the source library or active files."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import time
import zipfile


def png_header(f):
    header = f.read(29)
    if len(header) < 29 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError("missing PNG header")
    w, h, depth = struct.unpack_from(">IIB", header, 16)
    if max(w, h) != 2048 or min(w, h) == 0:
        raise ValueError(f"review image dimensions {w}x{h}")
    return [w, h, depth]


def inspect_file(folder, item, hashes):
    path = (folder / item["name"]).resolve(strict=True)
    if path.parent != folder or path.name != item["name"]:
        raise ValueError("unexpected map path")
    start = path.stat()
    size = start.st_size
    if not 0 < size <= 512 * 1024**2 or (item.get("size") and item["size"] != size):
        raise ValueError("file size differs from catalogue or exceeds inspection limit")
    result = {"file": path.name, "bytes": size, "channels": {}}
    if path.suffix.lower() == ".zip":
        # No extraction. Accept only flat map names and bounded PNG header reads.
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > 128 or sum(i.file_size for i in infos) > 1024**3:
                raise ValueError("archive outside review limits")
            seen = set()
            for entry in infos:
                name = entry.filename
                if (not name or any(x in name for x in ("/", "\\", ":")) or
                        name.casefold() in seen or entry.file_size > 128 * 1024**2):
                    raise ValueError("review archive member")
                seen.add(name.casefold())
                if name.lower().endswith(".png") and name.startswith(path.stem + "_"):
                    channel = Path(name).stem.split("_")[-1]
                    if channel in result["channels"]:
                        raise ValueError("duplicate map channel")
                    with z.open(entry) as f:
                        result["channels"][channel] = png_header(f)
            if "Color" not in result["channels"]:
                raise ValueError("no colour map")
            if len({tuple(v[:2]) for v in result["channels"].values()}) != 1:
                raise ValueError("map aspect or size mismatch")
    elif path.suffix.lower() == ".png":
        with path.open("rb") as f:
            result["channels"][item["channel"]] = png_header(f)
    else:
        raise ValueError("unrecognised map type")
    if hashes:
        sha = hashlib.sha256()
        md5 = hashlib.md5(usedforsecurity=False)
        with path.open("rb") as f:
            while block := f.read(1024**2):
                sha.update(block)
                md5.update(block)
                time.sleep(0.012)
        result["sha256"] = sha.hexdigest()
        if item.get("md5"):
            if md5.hexdigest() != item["md5"].lower():
                raise ValueError("provider checksum mismatch")
            result["provider_md5_match"] = True
    end = path.stat()
    if (start.st_size, start.st_mtime_ns) != (end.st_size, end.st_mtime_ns):
        raise ValueError("changed during inspection")
    return result


def inspect(root, hashes=False):
    raw = (root / "manifest.json").read_bytes()
    data = json.loads(raw)
    if data["schema_version"] != 1:
        raise ValueError("unsupported collector schema")
    base = (root / "Materials").resolve(strict=True)
    if base.parent != root:
        raise ValueError("unexpected Materials directory")
    statuses, counts, ids, records = Counter(), Counter(), set(), []
    for row in data["materials"]:
        key = row["source"] + "/" + row["id"]
        if key.casefold() in ids:
            raise ValueError("duplicate provider ID")
        ids.add(key.casefold())
        statuses[row["status"]] += 1
        record = {k: row.get(k) for k in ("source", "id", "status", "folder", "category",
                  "tags", "source_tags", "page", "licence", "licence_url", "resolution", "error")}
        records.append(record)
        if row["status"] != "downloaded":
            continue
        try:
            folder = (root / row["folder"]).resolve(strict=True)
            if not folder.is_relative_to(base) or folder.name != row["id"] or not row["files"]:
                raise ValueError("missing or unexpected material path")
            record["maps"] = [inspect_file(folder, item, hashes) for item in row["files"]]
            counts[row["source"]] += 1
        except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile) as e:
            record["review"] = str(e)
    return {"manifest_sha256": hashlib.sha256(raw).hexdigest(), "statuses": statuses,
            "header_checks_passed": counts, "records": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(r"D:\Downloads\environmentassets"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hash", action="store_true", help="throttled SHA256 and provider MD5 if supplied")
    args = parser.parse_args()
    root = args.source.resolve(strict=True)
    if args.out.resolve().is_relative_to(root):
        parser.error("output must be outside the source library")
    report = inspect(root, args.hash)
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=True)
    print({k: v for k, v in report.items() if k != "records"})
    for r in report["records"]:
        if "review" in r:
            print(r["id"], r["review"])
