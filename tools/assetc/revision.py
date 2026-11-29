"""Local development revision store for the mesh fixture. The working directory is private."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import sys
import tempfile

from assetc import bounded, compile_fixture, envelope, require, unwrap

def digest(data):
    return hashlib.sha256(data).hexdigest()

def atomically_write(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

def immutable(path, data):
    if path.exists():
        require(bounded(path) == data, "stored object differs from its digest")
    else:
        atomically_write(path, data)

@contextmanager
def writer(root):
    root.mkdir(exist_ok=True)
    with (root/"writer.lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

def token(value):
    require(isinstance(value,str) and re.fullmatch("[0-9a-f]{64}", value), "invalid revision ID")
    return value

def current(root):
    path = root/"active"
    return token(bounded(path).decode("ascii").strip()) if path.exists() else "none"

def verify(root, rev):
    raw = bounded(root/"revisions"/token(rev))
    require(digest(raw)==rev, "invalid revision digest")
    index = json.loads(raw)
    require(index["version"]==1, "unsupported revision")
    for key in set(index["assets"].values()):
        data = bounded(root/"objects"/token(key))
        require(digest(data)==key, "object digest mismatch")
        unwrap(data)
    return index

def change(root, expected, source=None, rollback=None):
    if expected != "none":
        token(expected)
    # Compilation may fail without touching the store. One writer installs changes.
    if source is not None:
        meshes, placements = compile_fixture(source)
    with writer(root):
        require(current(root)==expected, "parent conflict")
        if source is not None:
            for folder in ("objects","revisions"):
                (root/folder).mkdir(exist_ok=True)
            keys = {}
            for key, mesh in meshes.items():
                data = envelope(mesh)
                keys[key] = digest(data)
                immutable(root/"objects"/keys[key],data)
            index = {"version":1,"parent":expected,"assets":keys,"placements":placements}
            raw = json.dumps(index,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
            rev = digest(raw)
            immutable(root/"revisions"/rev,raw)
        else:
            rev = token(rollback)
        verify(root,rev)
        atomically_write(root/"active",rev.encode()+b"\n")
        return rev

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("store",type=Path)
    p.add_argument("expected",help="current revision digest or none")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--source",type=Path)
    group.add_argument("--rollback")
    args = p.parse_args()
    try:
        print(json.dumps({"active":change(args.store,args.expected,args.source,args.rollback)}))
    except (ValueError, OSError, KeyError, TypeError, IndexError, OverflowError, RecursionError) as error:
        print(json.dumps({"error":str(error)}))
        sys.exit(1)
