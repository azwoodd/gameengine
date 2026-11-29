"""Native tool discovery, invocation, cancellation and the content-hash compile cache for tools/assetc."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]
TOOL_NAMES = ("bobbin_meshtool", "bobbin_texc")
# Bump when the Python side of a compile changes in a way that alters output bytes for the same inputs.
COMPILER_VERSION = "assetc-v2.1"


class CompileError(RuntimeError):
    """A native tool is missing or failed, or compiled output is unusable (exit code 6)."""


class Cancelled(Exception):
    """The cancel file appeared; nothing was selected (exit code 5)."""


def tools_dir(explicit=None):
    """Explicit argument, then BOBBIN_TOOLS_DIR, then <repo>/build/tools."""
    if explicit is not None:
        return Path(explicit)
    env = os.environ.get("BOBBIN_TOOLS_DIR")
    return Path(env) if env else REPO/"build"/"tools"


def find_tool(name, directory=None):
    folder = tools_dir(directory)
    path = folder/(name + (".exe" if sys.platform == "win32" else ""))
    if not path.is_file():
        raise CompileError(
            f"native tool {path.name} not found in {folder}. Build it with: cmake -S tools/native -B build/tools "
            f"-G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/tools -j2, or set BOBBIN_TOOLS_DIR "
            f"(or --tools-dir) to the directory that holds it")
    return path


def tools_available(directory=None):
    try:
        for name in TOOL_NAMES:
            find_tool(name, directory)
        return True
    except CompileError:
        return False


_IDENTITY = {}


def tool_identity(path):
    """SHA-256 of the executable plus its --version report. Any rebuild invalidates cached outputs."""
    path = Path(path)
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _IDENTITY:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        version = run_tool([path, "--version"], timeout=30)
        _IDENTITY[key] = {"sha256": digest, "version": version}
    return _IDENTITY[key]


def run_tool(command, *, timeout=1800):
    """Run a native tool, parse its single JSON stdout line; raise CompileError on any failure."""
    command = [str(c) for c in command]
    try:
        proc = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CompileError(f"{Path(command[0]).name} could not run: {error}") from error
    text = proc.stdout.decode("utf8", "replace").strip().splitlines()
    report = None
    if text:
        try:
            report = json.loads(text[-1])
        except ValueError:
            report = None
    if proc.returncode != 0 or not isinstance(report, dict) or "error" in report:
        detail = report.get("error") if isinstance(report, dict) else proc.stderr.decode("utf8", "replace")[-400:]
        raise CompileError(f"{Path(command[0]).name} failed (exit {proc.returncode}): {detail}")
    return report


class Context:
    """Per-publish settings shared by the mesh and texture compilers."""

    def __init__(self, *, tools=None, cache=None, cancel=None, progress=None):
        self.tools = tools
        self.cache = Path(cache) if cache is not None else Path(
            os.environ.get("BOBBIN_ASSET_CACHE") or REPO/"build"/"assetc-cache")
        self.cancel = Path(cancel) if cancel is not None else None
        self.progress = progress
        self.texc_quality = os.environ.get("BOBBIN_TEXC_QUALITY", "quick")
        self.texc_threads = max(1, min(int(os.environ.get("BOBBIN_TEXC_THREADS", "2")), 16))
        self.stats = {"texture_cache_hits": 0, "texture_compiles": 0, "mesh_cache_hits": 0, "mesh_compiles": 0}

    def checkpoint(self, stage):
        if self.cancel is not None and self.cancel.exists():
            raise Cancelled(f"cancelled before {stage}")

    def emit(self, event, **fields):
        if self.progress is not None:
            self.progress(dict(event=event, **fields))

    def tool(self, name):
        return find_tool(name, self.tools)

    # ---- content-hash cache: key -> (payload bytes, report) ------------------------------------------
    def cache_paths(self, kind, key):
        folder = self.cache/kind/key[:2]
        return folder/(key + ".bin"), folder/(key + ".json")

    def cache_get(self, kind, key):
        data_path, meta_path = self.cache_paths(kind, key)
        try:
            data = data_path.read_bytes()
            meta = json.loads(meta_path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            return None
        if not isinstance(meta, dict) or meta.get("sha256") != hashlib.sha256(data).hexdigest():
            return None  # torn or tampered entry: recompile
        return data, meta

    def cache_put(self, kind, key, data, meta):
        data_path, meta_path = self.cache_paths(kind, key)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        meta = dict(meta, sha256=hashlib.sha256(data).hexdigest())
        for path, blob in ((data_path, data), (meta_path, json.dumps(meta, sort_keys=True).encode())):
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                handle.write(blob)
                tmp = Path(handle.name)
            os.replace(tmp, path)


def cache_key(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
