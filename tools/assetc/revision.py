"""Local development revision store for the mesh fixture. The working directory is private."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import tempfile
import uuid

try:
    import msvcrt
except ImportError:  # POSIX development/CI hosts; Windows keeps its byte-range lock.
    msvcrt = None
    import fcntl

from assetc import MAX_BYTES, bounded, cell, compile_fixture, compile_mesh, compile_placement
from assetc import distinct, envelope, require, safe, shape, unwrap, validate_payload

class ParentConflict(ValueError):
    """The active revision is not the expected parent, or another writer holds the lock (exit code 4)."""


SOURCE_PROPERTIES = json.loads((Path(__file__).resolve().parents[2]/"schemas/source.schema.json").read_text(encoding="utf-8"))["properties"]

def no_reparse(path):
    """The store is private. Reject existing links, including unrecognised Windows reparse tags."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if hasattr(info, "st_file_attributes"):
        require(not (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                f"reparse point in store: {path.name}")
    else:
        require(not stat.S_ISLNK(info.st_mode), f"symbolic link in store: {path.name}")
    return path

def stored(root, *parts):
    path = root
    for part in parts:
        path = no_reparse(path/part)
    return path

def canonical_id(value):
    require(type(value) is str and str(uuid.UUID(value)) == value, "invalid UUID")
    return value

def read_json(path):
    return json.loads(bounded(path), object_pairs_hook=distinct)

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
    for component in (*reversed(root.absolute().parents), root.absolute()):
        no_reparse(component)
    root.mkdir(exist_ok=True)
    with stored(root,"writer.lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if msvcrt is not None:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.lockf(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0)
        except OSError as error:
            raise ParentConflict("writer lock held by another publisher") from error
        try:
            yield
        finally:
            handle.seek(0)
            if msvcrt is not None:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.lockf(handle.fileno(), fcntl.LOCK_UN, 1, 0)

def token(value):
    require(isinstance(value,str) and re.fullmatch("[0-9a-f]{64}", value), "invalid revision ID")
    return value

def current(root):
    path = stored(root,"active")
    return token(bounded(path).decode("ascii").strip()) if path.exists() else "none"

def validate(index):
    version = index["version"]
    require(type(version) is int and version in (1,2), "unsupported revision")
    expected = {"version","parent","assets","placements"}
    if version == 2:
        expected |= {"world","cell_m","collections"}
    require(set(index)==expected, "invalid revision fields")
    if index["parent"] != "none":
        token(index["parent"])
    assets, placements = index["assets"], index["placements"]
    collections = index.get("collections", {})
    require(type(assets) is dict and type(placements) is list and type(collections) is dict
            and max(len(assets),len(placements),len(collections)) <= 4096, "revision record limit")
    ids = set()
    if version == 2:
        ids.add(canonical_id(index["world"]))
        shape(index["cell_m"], SOURCE_PROPERTIES["cell_m"])
    for key, value in assets.items():
        ids.add(canonical_id(key))
        token(value)
    require(len(ids)==len(assets)+(version==2), "duplicate world/asset UUID")
    positions = set()
    for p in placements:
        require(type(p) is dict and set(p)=={"id","asset","runtime_m","rotation_xyzw","scale","owner_cell"},
                "invalid compiled placement fields")
        key = canonical_id(p["id"])
        require(key not in ids and p["asset"] in assets, "duplicate placement or missing asset")
        ids.add(key)
        positions.add(key)
        props = SOURCE_PROPERTIES["placements"]["items"]["properties"]
        shape(p["runtime_m"],props["position_m"])
        shape(p["rotation_xyzw"],props["rotation_xyzw"])
        shape(p["scale"],props["scale"])
        require(abs(sum(x*x for x in p["rotation_xyzw"])-1)<1e-5, "invalid rotation")
        owner = p["owner_cell"]
        require(type(owner) is list and len(owner)==2 and
                all(type(i) is int and -(2**31)<=i<2**31 for i in owner), "invalid cell identifier")
        if version == 2:
            require(owner==cell(p["runtime_m"],index["cell_m"]), "incorrect owner cell")
    owned = set()
    for key, members in collections.items():
        require(canonical_id(key) not in ids, "duplicate collection UUID")
        ids.add(key)
        require(type(members) is list and len(members)<=4096, "collection membership limit")
        for member in members:
            require(member in positions and member not in owned, "unknown or multiply owned placement")
            owned.add(member)

def verify(root, rev):
    import v3
    raw = bounded(stored(root,"revisions",token(rev)), v3.INDEX_LIMIT)
    require(digest(raw)==rev, "invalid revision digest")
    index = json.loads(raw, object_pairs_hook=distinct)
    if type(index) is dict and index.get("version") == 3:
        # Version 3: larger limits, typed references (MSH2/GEO1 meshes, COL1 collision, DDS textures).
        v3.validate_index(index)
        return v3.verify_objects(root, index)
    require(len(raw) <= MAX_BYTES, "fixture file limit")
    validate(index)
    total = 0
    for key in set(index["assets"].values()):
        path = stored(root,"objects",token(key))
        total += path.stat().st_size
        require(total <= MAX_BYTES, "aggregate revision payload limit")
        data = bounded(path)
        require(digest(data)==key, "object digest mismatch")
        # Integrity is not validity: the runtime must be able to load every active payload.
        validate_payload(unwrap(data))
    return index

def apply_delta(index, document, directory):
    require(type(document) is dict and type(document.get("version")) is int and document["version"]==1
            and document.get("world")==index["world"], "delta version/world mismatch")
    kind = document.get("kind")
    common = {"kind","version","world"}
    fields = {"asset":{"value"}, "placement":{"value"}, "collection":{"id","attach","detach"},
              "delete":{"type","id"}}
    require(kind in fields and set(document)==(common | fields[kind]), "unsupported delta operation or fields")
    placements = {p["id"]:p for p in index["placements"]}
    groups = index["collections"]
    payloads = {}
    if kind == "asset":
        value = document["value"]
        shape(value,SOURCE_PROPERTIES["assets"]["items"])
        data = envelope(compile_mesh(safe(directory,value["glb"])))
        key = digest(data)
        index["assets"][value["id"]] = key
        payloads[key] = data
    elif kind == "placement":
        value = document["value"]
        shape(value,SOURCE_PROPERTIES["placements"]["items"])
        placements[value["id"]] = compile_placement(value,index["cell_m"])
    elif kind == "collection":
        key = canonical_id(document["id"])
        attach,detach = document["attach"],document["detach"]
        for members in (attach,detach):
            require(type(members) is list and len(members)<=4096 and
                    len({canonical_id(i) for i in members})==len(members),"invalid member list")
        members = set(groups.get(key,[]))
        require(set(detach)<=members and not (set(detach)&set(attach)), "invalid detach")
        groups[key] = sorted((members-set(detach))|set(attach))
    else:
        target,key = document["type"],canonical_id(document["id"])
        if target == "asset":
            del index["assets"][key]
        elif target == "placement":
            del placements[key]
            for members in groups.values():
                if key in members:
                    members.remove(key)
        elif target == "collection":
            require(not groups[key], "detach placements before deleting a collection")
            del groups[key]
        else:
            raise ValueError("unsupported deletion type")
    index["placements"] = list(placements.values())
    return payloads

def change(root, expected, source=None, rollback=None, *, delta=None, collections=None,
           cancel=None, tools=None, cache=None, progress=None):
    """Publish one change. cancel: path whose existence cancels (checked between compile steps and before
    pointer replacement); tools/cache: native tool and texture cache directories; progress: callable(dict)."""
    import v3
    from toolchain import Context
    require(sum(x is not None for x in (source, rollback, delta))==1, "choose exactly one operation")
    require(collections is None or source is not None, "collection snapshot requires full source")
    if expected != "none":
        token(expected)
    ctx = Context(tools=tools, cache=cache, cancel=cancel, progress=progress)
    ctx.checkpoint("compile")
    # Compilation may fail without touching the store. One writer installs changes.
    modern = False
    if source is not None:
        document, size = v3.read_document(source)
        modern = type(document) is dict and document.get("version") == 2
        if modern:
            require(collections is None, "version-2 sources carry their own collections")
            ctx.emit("stage", stage="compile", source=str(source))
            parts, compiled = v3.compile_source(ctx, source, document)
        else:
            require(size <= MAX_BYTES, "fixture file limit")
            meshes, placements = compile_fixture(source,src=document)
            group_snapshot = read_json(collections) if collections else None
    with writer(root):
        if current(root) != expected:
            raise ParentConflict("parent conflict")
        if rollback is not None:
            rev = token(rollback)
        else:
            prior = verify(root,expected) if expected != "none" else None
            for folder in ("objects","revisions"):
                stored(root,folder).mkdir(exist_ok=True)
            if source is not None and modern:
                index = v3.snapshot_index(parts, document, prior, expected)
                payloads = compiled
            elif source is not None:
                require(not prior or prior["version"] < 3,
                        "store is at revision version 3; publish a version-2 source manifest")
                payloads, keys = {}, {}
                for asset,mesh in meshes.items():
                    data = envelope(mesh)
                    key = digest(data)
                    payloads[key] = data
                    keys[asset] = key
                groups = prior.get("collections",{}) if prior else {}
                if group_snapshot is not None and prior:
                    require(group_snapshot==groups, "edit collection membership via explicit delta")
                if prior:
                    require(set(prior["assets"])<=keys.keys() and
                            {p["id"] for p in prior["placements"]}<={p["id"] for p in placements},
                            "full source omits existing IDs; use explicit deletion")
                    if prior["version"] == 2:
                        require(prior["world"]==document["id"] and prior["cell_m"]==document["cell_m"],
                                "world identity or grid changed")
                index = {"version":2,"parent":expected,"assets":keys,"placements":placements,
                         "world":document["id"],"cell_m":document["cell_m"],
                         "collections":group_snapshot if group_snapshot is not None else groups}
            else:
                packet, size = v3.read_document(delta)
                if type(packet) is dict and packet.get("version") == 2:
                    index, payloads = v3.apply_packet(ctx, prior, expected, packet, delta.parent)
                else:
                    require(size <= MAX_BYTES, "fixture file limit")
                    require(not prior or prior["version"] != 3,
                            "version-3 revisions take version-2 delta packets")
                    require(prior and prior["version"]==2, "publish a complete version-2 snapshot first")
                    index = prior
                    index["parent"] = expected
                    payloads = apply_delta(index,packet,delta.parent)
            if index["version"] == 3:
                v3.validate_index(index)
            else:
                validate(index)
            ctx.checkpoint("store")
            for key, data in payloads.items():
                immutable(stored(root,"objects",key),data)
            raw = json.dumps(index,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
            require(len(raw)<=(v3.INDEX_LIMIT if index["version"] == 3 else MAX_BYTES), "revision index limit")
            rev = digest(raw)
            immutable(stored(root,"revisions",rev),raw)
        verify(root,rev)
        ctx.checkpoint("pointer replacement")
        atomically_write(stored(root,"active"),rev.encode()+b"\n")
        ctx.emit("selected", revision=rev, **ctx.stats)
        return rev

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("store",type=Path)
    p.add_argument("expected",help="current revision digest or none")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--source",type=Path)
    group.add_argument("--rollback")
    group.add_argument("--delta",type=Path)
    p.add_argument("--collections",type=Path,help="initial collection UUID to placement UUID-list mapping")
    p.add_argument("--cancel-file",type=Path,help="cancel (exit 5) if this path exists at a checkpoint")
    p.add_argument("--tools-dir",type=Path,help="directory holding bobbin_meshtool/bobbin_texc")
    p.add_argument("--cache-dir",type=Path,help="compile cache directory (default build/assetc-cache)")
    p.add_argument("--progress",action="store_true",help="JSON-lines progress events on stderr")
    args = p.parse_args()
    from toolchain import Cancelled, CompileError
    def report(event):
        print(json.dumps(event,sort_keys=True),file=sys.stderr,flush=True)
    try:
        print(json.dumps({"active":change(args.store,args.expected,args.source,args.rollback,
                                          delta=args.delta,collections=args.collections,
                                          cancel=args.cancel_file,tools=args.tools_dir,cache=args.cache_dir,
                                          progress=report if args.progress else None)}))
    except ParentConflict as error:
        print(json.dumps({"error":str(error),"exit":4}))
        sys.exit(4)
    except Cancelled as error:
        print(json.dumps({"error":str(error),"exit":5}))
        sys.exit(5)
    except (CompileError, OSError) as error:
        print(json.dumps({"error":str(error),"exit":6,"subject":getattr(error,"subject",None)}))
        sys.exit(6)
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError, struct.error) as error:
        print(json.dumps({"error":str(error),"exit":1,"subject":getattr(error,"subject",None)}))
        sys.exit(1)
