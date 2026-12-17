"""Safe, selective archive extraction.

Before anything is written the whole member list is inspected: absolute paths, drive letters, '..' segments,
symbolic-link members (Unix mode bits), duplicate names, an implausible compression ratio and the total
expanded size are refused or budgeted. Only members matching the caller's patterns are extracted, nested
archives are never opened automatically, and each member is streamed with a byte cap equal to its declared
size."""
import fnmatch
import os
import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_RATIO = 200  # expanded / compressed, per member
NESTED = (".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz")


class ArchiveError(RuntimeError):
    pass


def _safe_name(name):
    if "\\" in name:
        name = name.replace("\\", "/")
    p = PurePosixPath(name)
    if p.is_absolute() or (p.parts and ":" in p.parts[0]) or any(part == ".." for part in p.parts) or not p.parts:
        raise ArchiveError(f"unsafe member path: {name!r}")
    return p


JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}


def inspect(path, patterns=("*",)):
    """Members selected by patterns: [(info, safe relative path)], plus totals. Raises on unsafe archives."""
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ArchiveError(f"{Path(path).name}: not a valid zip ({e})") from e
    with z:
        seen, chosen, total, nested, junk = set(), [], 0, [], 0
        for info in z.infolist():
            rel = _safe_name(info.filename)
            key = str(rel).lower()
            if key in seen:
                raise ArchiveError(f"duplicate member {info.filename!r}")
            seen.add(key)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise ArchiveError(f"symbolic link member {info.filename!r}")
            if info.is_dir():
                continue
            if rel.parts[0] == "__MACOSX" or rel.name.startswith("._") or rel.name in JUNK:
                junk += 1  # macOS resource forks and folder metadata: never motion data
                continue
            if info.compress_size and info.file_size / max(1, info.compress_size) > MAX_RATIO:
                raise ArchiveError(f"member {info.filename!r} expands {info.file_size / info.compress_size:.0f}x")
            if not any(fnmatch.fnmatch(str(rel), pat) or fnmatch.fnmatch(str(rel).lower(), pat.lower())
                       for pat in patterns):
                continue
            if rel.suffix.lower() in NESTED:
                nested.append(str(rel))
                continue
            chosen.append((info, rel))
            total += info.file_size
        return {"members": chosen, "expanded_bytes": total, "nested_skipped": nested, "count": len(chosen),
                "junk_skipped": junk}


def extract(path, dest, patterns=("*",), ledger=None, what=None):
    """Extract selected members into dest (reserving their expanded size). Returns the written relative paths."""
    dest = Path(dest)
    plan = inspect(path, patterns)
    if ledger is not None:
        ledger.check_path(dest)
    written = []

    def run():
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path) as z:
            for info, rel in plan["members"]:
                out = dest.joinpath(*rel.parts)
                if dest.resolve() not in out.resolve().parents:
                    raise ArchiveError(f"{rel} escapes {dest}")
                if out.exists() and out.stat().st_size == info.file_size:
                    written.append(str(rel))
                    continue
                out.parent.mkdir(parents=True, exist_ok=True)
                tmp = out.with_name(out.name + ".partial")
                left = info.file_size
                with z.open(info) as src, open(tmp, "wb") as f:
                    while True:
                        block = src.read(1 << 20)
                        if not block:
                            break
                        left -= len(block)
                        if left < 0:
                            raise ArchiveError(f"{rel} is larger than declared")
                        f.write(block)
                os.replace(tmp, out)
                written.append(str(rel))
    if ledger is not None:
        with ledger.reserve(plan["expanded_bytes"], what or f"extract {Path(path).name}"):
            run()
    else:
        run()
    return written, plan
