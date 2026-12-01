# SPDX-License-Identifier: GPL-3.0-or-later
"""Engine, world-project and GIS-Python discovery and validation (pure Python, no bpy).

Nothing here assumes a drive letter or a fixed install location: every path comes from the add-on
preferences, the scene's world setting, or an explicit environment variable."""
import json
import os
from pathlib import Path
import sys

from .common import read_json, valid_uuid

EXE = ".exe" if sys.platform == "win32" else ""
TOOL_NAMES = ("bobbin_meshtool", "bobbin_texc")
RUNTIME_NAMES = ("BobbinMill", "bobbin")
PROBE_NAME = "bobbin_probe"
WORLD_KEYS = ("version", "id", "crs", "origin_e", "origin_n", "h0", "chunk_m", "cell_m", "buffer_m")


class Report:
    """Collected diagnostics: (level, message) with level in ERROR, WARNING, INFO."""

    def __init__(self):
        self.items = []

    def error(self, message):
        self.items.append(("ERROR", message))

    def warning(self, message):
        self.items.append(("WARNING", message))

    def info(self, message):
        self.items.append(("INFO", message))

    @property
    def ok(self):
        return not any(level == "ERROR" for level, _ in self.items)

    def extend(self, other):
        self.items.extend(other.items)

    def lines(self):
        return [f"{level}: {message}" for level, message in self.items]


def as_path(value):
    if value is None:
        return None
    value = str(value).strip()
    return Path(value).expanduser() if value else None


def find_tools_dir(engine_dir, override=None, environ=None):
    """Native compiler tools: explicit override, then BOBBIN_TOOLS_DIR, then engine/build/tools, engine/tools/bin."""
    environ = os.environ if environ is None else environ
    candidates = []
    if as_path(override):
        candidates.append(as_path(override))
    if environ.get("BOBBIN_TOOLS_DIR"):
        candidates.append(Path(environ["BOBBIN_TOOLS_DIR"]))
    if engine_dir:
        engine_dir = Path(engine_dir)
        candidates += [engine_dir / "build" / "tools", engine_dir / "tools" / "bin", engine_dir / "bin"]
    for folder in candidates:
        if all((folder / (name + EXE)).is_file() for name in TOOL_NAMES):
            return folder
    return None


def _executables(folder, names):
    for name in names:
        path = folder / (name + EXE)
        if path.is_file() and (sys.platform == "win32" or os.access(path, os.X_OK)):
            return path
    return None


def find_runtime(engine_dir, names=RUNTIME_NAMES):
    """Runtime executable in engine/bin, or a CMake build tree engine/build/<preset>/[engine/]."""
    if not engine_dir:
        return None
    engine_dir = Path(engine_dir)
    folders = [engine_dir / "bin", engine_dir]
    build = engine_dir / "build"
    if build.is_dir():
        for preset in sorted(p for p in build.iterdir() if p.is_dir()):
            folders += [preset / "engine", preset, preset / "engine" / "Release", preset / "Release"]
    for folder in folders:
        found = _executables(folder, names)
        if found:
            return found
    return None


def engine_report(engine_dir, tools_override=None, environ=None):
    """Validate an engine location. Returns (Report, info dict)."""
    report = Report()
    engine = as_path(engine_dir)
    info = {"engine": engine, "revision_py": None, "assetc": None, "geo_worker": None, "tools": None,
            "runtime": None, "probe": None, "materials_json": None}
    if engine is None:
        report.error("Engine location is not set (Preferences > Add-ons > Bobbin Mill WorldBuilder).")
        return report, info
    if not engine.is_dir():
        report.error(f"Engine location does not exist: {engine}")
        return report, info
    revision = engine / "tools" / "assetc" / "revision.py"
    if revision.is_file():
        info["revision_py"] = revision
        info["assetc"] = revision.parent
    else:
        report.error(f"{engine} has no tools/assetc/revision.py; choose the folder that contains tools/ and geo_worker/.")
    geo = engine / "geo_worker"
    if (geo / "generate.py").is_file() and (geo / "assemble.py").is_file():
        info["geo_worker"] = geo
    else:
        report.warning("No geo_worker/generate.py + assemble.py: chunk generation is unavailable.")
    tools = find_tools_dir(engine, tools_override, environ)
    if tools:
        info["tools"] = tools
    else:
        report.error("Native tools bobbin_meshtool/bobbin_texc not found (tools-dir preference, BOBBIN_TOOLS_DIR, "
                     "engine/build/tools or engine/tools/bin). Build them: cmake -S tools/native -B build/tools.")
    runtime = find_runtime(engine)
    if runtime:
        info["runtime"] = runtime
    else:
        report.warning("No runtime executable (BobbinMill) in engine/bin or engine/build/*: "
                       "runtime acknowledgement only works if an engine is started separately.")
    info["probe"] = find_runtime(engine, (PROBE_NAME,))
    materials = engine / "assets" / "starter_materials.json"
    if materials.is_file():
        info["materials_json"] = materials
    else:
        report.warning("assets/starter_materials.json not found: the starter material library is unavailable.")
    if report.ok:
        report.info(f"Engine OK: {engine}")
    return report, info


def validate_world_json(world):
    """Subset of schemas/world.schema.json. Returns a list of problems."""
    problems = []
    if not isinstance(world, dict):
        return ["world.json is not a JSON object"]
    missing = [k for k in WORLD_KEYS if k not in world]
    if missing:
        problems.append("world.json missing " + ", ".join(missing))
    extra = sorted(set(world) - set(WORLD_KEYS))
    if extra:
        problems.append("world.json has unknown fields " + ", ".join(extra))
    if world.get("version") != 1:
        problems.append("world.json version must be 1")
    if not valid_uuid(world.get("id")):
        problems.append("world.json id must be a canonical UUID")
    for key, lo, hi in (("chunk_m", 1, 100000), ("cell_m", 1, 10000), ("buffer_m", 0, 100000)):
        value = world.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not lo <= value <= hi:
            problems.append(f"world.json {key} must be a number in [{lo}, {hi}]")
    for key in ("origin_e", "origin_n"):
        if not isinstance(world.get(key), (int, float)):
            problems.append(f"world.json {key} must be a number")
    if world.get("h0") is not None and not isinstance(world.get("h0"), (int, float)):
        problems.append("world.json h0 must be a number or null")
    return problems


def world_report(world_dir):
    """Validate a world project folder (world.json, source/, store/). Returns (Report, world dict or None)."""
    report = Report()
    root = as_path(world_dir)
    if root is None:
        report.error("World project folder is not set (WorldBuilder > Project).")
        return report, None
    if not root.is_dir():
        report.error(f"World project folder does not exist: {root}")
        return report, None
    try:
        world = read_json(root / "world.json")
    except (ValueError, OSError) as error:
        report.error(f"world.json unreadable: {error}")
        return report, None
    if world is None:
        report.error(f"{root} has no world.json; choose the folder that contains world.json, source/ and store/.")
        return report, None
    for problem in validate_world_json(world):
        report.error(problem)
    if not (root / "source").is_dir():
        report.warning("source/ does not exist yet; it is created on first publish.")
    store = root / "store"
    if not store.is_dir():
        report.info("store/ does not exist yet; the first publish creates it.")
    elif (store / "active").is_file():
        active = (store / "active").read_text("ascii", "replace").strip()
        report.info(f"Active revision {active[:12]}")
    if report.ok:
        report.info(f"World OK: {root}")
    return report, world


def gis_python_command(python, engine_dir=None):
    """Command that checks an external GIS Python can run geo_worker. V1.4: geo_worker/deps.py (every package
    the worker imports, versions and functional probes); the V1.2 numpy + shapely check without an engine."""
    deps = Path(engine_dir) / "geo_worker" / "deps.py" if engine_dir else None
    if deps is not None and deps.is_file():
        return [str(python), "-I", "-W", "ignore", str(deps), "--stage", "all"]
    code = ("import json, sys; import numpy, shapely; "
            "print(json.dumps({'python': sys.version.split()[0], 'numpy': numpy.__version__, "
            "'shapely': shapely.__version__}))")
    return [str(python), "-I", "-c", code]


def gis_python_report(python):
    report = Report()
    path = as_path(python)
    if path is None:
        report.error("External GIS Python is not set (needed only for chunk generation).")
    elif not path.is_file():
        report.error(f"External GIS Python does not exist: {path}")
    return report


def parse_gis_check(stdout):
    try:
        return json.loads(stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
