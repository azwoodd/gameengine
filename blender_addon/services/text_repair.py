# SPDX-License-Identifier: GPL-3.0-or-later
"""Repair project text files written in the Windows code page (V1.4 defect U01). Pure Python (no bpy):
tests/test_text_encoding.py.

V1.3's geographic worker wrote chunk.json / manifest.json with json.dump(ensure_ascii=False) through Python's
default text encoding, which on Windows is the ANSI code page (cp1252). A curly apostrophe in a place name
("Merchant’s Warehouse") became byte 0x92, and WorldBuilder - which reads UTF-8 - could not open the file.

A file is repaired only when every check passes; otherwise it is left untouched and reported:
  * it is not valid UTF-8 (UTF-8 files, with or without a byte-order mark, are fine as they are);
  * it decodes strictly as cp1252 (bytes cp1252 leaves undefined - 0x81 0x8D 0x8F 0x90 0x9D - are refused);
  * a .json/.geojson file parses as JSON from that text;
  * written back as UTF-8, it decodes to exactly the same text and parses to exactly the same JSON value
    (identifiers, geometry references and names are therefore unchanged).
The original bytes are kept next to the file as <name>.cp1252.bak (never overwriting an earlier backup).
"""
import json
import os
from pathlib import Path
import tempfile

TEXT_SUFFIXES = {".json", ".geojson", ".jsonl", ".txt", ".csv", ".md", ".toml"}
SKIP_DIRS = {"store", "objects", ".git", "__pycache__", "meshes", "tex", "extracted", "logs"}
LEGACY = "cp1252"


def classify(data):
    """'utf-8', 'utf-8-bom', 'cp1252' (repairable candidate) or 'unknown'."""
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            data[3:].decode("utf-8")
            return "utf-8-bom"
        except UnicodeDecodeError:
            return "unknown"
    try:
        data.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        data.decode(LEGACY)
        return LEGACY
    except UnicodeDecodeError:
        return "unknown"


def scan(root):
    """[(path, kind)] for project text files that are not plain UTF-8 under `root` (generated meshes, the
    revision store and backups are skipped)."""
    out = []
    root = Path(root)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in sorted(files):
            p = Path(dirpath) / name
            if p.suffix.lower() not in TEXT_SUFFIXES or name.endswith(".bak"):
                continue
            try:
                kind = classify(p.read_bytes())
            except OSError:
                continue
            if kind != "utf-8":
                out.append((p, kind))
    return sorted(out)


def _backup_path(p):
    b = p.with_name(p.name + ".cp1252.bak")
    k = 1
    while b.exists():
        b = p.with_name(f"{p.name}.cp1252.{k}.bak")
        k += 1
    return b


def repair(path):
    """Repair one file. Returns (changed, message). Raises nothing for ordinary problems: the message says why
    the file was left as it is."""
    p = Path(path)
    data = p.read_bytes()
    kind = classify(data)
    if kind == "utf-8":
        return False, f"{p.name}: already UTF-8"
    if kind == "unknown":
        return False, f"{p.name}: neither UTF-8 nor {LEGACY} - left untouched, restore it from a backup"
    text = data[3:].decode("utf-8") if kind == "utf-8-bom" else data.decode(LEGACY)
    is_json = p.suffix.lower() in (".json", ".geojson")
    value = None
    if is_json:
        try:
            value = json.loads(text)
        except ValueError as error:
            return False, f"{p.name}: does not parse as JSON after decoding ({error}) - left untouched"
    new = text.encode("utf-8")
    if new.decode("utf-8") != text or (is_json and json.loads(new.decode("utf-8")) != value):
        return False, f"{p.name}: round trip check failed - left untouched"
    backup = _backup_path(p)
    backup.write_bytes(data)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".wb-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    what = "byte-order mark removed" if kind == "utf-8-bom" else f"{LEGACY} -> UTF-8"
    return True, f"{p.name}: {what} (backup {backup.name})"


def repair_all(root):
    """Repair every candidate under `root`. Returns (repaired, messages)."""
    repaired, messages = 0, []
    for p, _ in scan(root):
        changed, msg = repair(p)
        repaired += changed
        messages.append(f"{p.relative_to(root)}: {msg.split(': ', 1)[1]}")
    return repaired, messages
