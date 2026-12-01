"""GIS Python dependency check for the geographic worker (V1.4, brief §7). Standard library only at import time.

    python -I geo_worker/deps.py [--stage acquire|generate|all]

Prints one JSON line: {"ok", "python", "packages": {name: {"ok", "version", "required", "problem", "used_by"}},
"missing": [...], "install": "<pip command>", "ostn15": bool|null}. Exit code 0 when every package the stage needs
imports, is new enough and passes a functional probe of what the worker actually calls; 2 otherwise.

Minimum versions come from the APIs the worker uses (not guesses):
  shapely 2.1   constrained_delaunay_triangles, orient_polygons (2.1); contains_xy, make_valid, union_all (2.0)
  numpy 1.24    array API used throughout
  pyproj 3.6    TransformerGroup(..., always_xy) with unavailable_operations
  rasterio 1.3  rasterio.merge.merge(bounds=, res=, nodata=, dtype=), windowed reads
  requests 2.28 EA survey API / downloads (sessions, streaming)
  pyarrow 14    pyarrow.parquet over HTTP range reads (Overture GeoParquet)
"""
import argparse
import importlib
import json
import sys

PACKAGES = [
    # import name, pip name, minimum version, stages, probe description
    ("numpy", "numpy", (1, 24), ("acquire", "generate")),
    ("shapely", "shapely", (2, 1), ("acquire", "generate")),
    ("pyproj", "pyproj", (3, 6), ("acquire", "generate")),
    ("rasterio", "rasterio", (1, 3), ("acquire", "generate")),
    ("requests", "requests", (2, 28), ("acquire",)),
    ("pyarrow", "pyarrow", (14, 0), ("acquire",)),
]
MIN_PYTHON = (3, 10)


def _version_tuple(text):
    parts = []
    for p in str(text).split("."):
        digits = "".join(c for c in p if c.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


def _probe(name, mod):
    """Exercise what the worker calls; returns a problem string or None."""
    if name == "shapely":
        import shapely
        for fn in ("constrained_delaunay_triangles", "orient_polygons", "contains_xy", "make_valid", "union_all"):
            if not hasattr(shapely, fn):
                return f"shapely.{fn} missing"
        tris = shapely.constrained_delaunay_triangles(shapely.box(0, 0, 1, 1))
        if tris.is_empty:
            return "constrained_delaunay_triangles returned nothing"
    elif name == "pyproj":
        from pyproj.transformer import TransformerGroup
        g = TransformerGroup(4326, 27700, always_xy=True)
        if not g.transformers:
            return "no WGS84 -> EPSG:27700 transformation available (PROJ database missing?)"
    elif name == "rasterio":
        import rasterio
        from rasterio.merge import merge  # noqa: F401
        if "GTiff" not in rasterio.drivers.raster_driver_extensions().values() and \
                "GTiff" not in getattr(rasterio, "supported_drivers", {}):
            return "GDAL has no GeoTIFF driver"
    elif name == "pyarrow":
        import pyarrow.parquet  # noqa: F401
    elif name == "numpy":
        import numpy
        if numpy.zeros(3).sum() != 0:
            return "numpy does not work"
    return None


def check(stage="all"):
    out = {"python": sys.version.split()[0], "executable": sys.executable, "stage": stage, "packages": {},
           "missing": [], "ostn15": None}
    py_ok = sys.version_info[:2] >= MIN_PYTHON
    if not py_ok:
        out["python_problem"] = f"Python {'.'.join(map(str, MIN_PYTHON))} or newer is needed"
    for name, pip, minimum, stages in PACKAGES:
        if stage != "all" and stage not in stages:
            continue
        entry = {"required": ".".join(map(str, minimum)), "used_by": list(stages), "ok": False, "version": None,
                 "problem": None}
        try:
            mod = importlib.import_module(name)
            entry["version"] = str(getattr(mod, "__version__", "?"))
            if _version_tuple(entry["version"]) < minimum:
                entry["problem"] = f"version {entry['version']} is older than {entry['required']}"
            else:
                entry["problem"] = _probe(name, mod)
        except Exception as error:  # ImportError, DLL load failures, broken installs
            entry["problem"] = f"{type(error).__name__}: {error}"[:300]
        entry["ok"] = entry["problem"] is None
        if not entry["ok"]:
            out["missing"].append(pip)
        out["packages"][name] = entry
    if out["packages"].get("pyproj", {}).get("ok"):
        try:
            from pyproj.transformer import TransformerGroup
            g = TransformerGroup(4326, 27700, always_xy=True)
            out["ostn15"] = bool(g.transformers and "OSTN15" in (g.transformers[0].description or ""))
        except Exception:  # noqa: BLE001 - informational only
            out["ostn15"] = None
    out["ok"] = py_ok and not out["missing"]
    out["install"] = (f'"{sys.executable}" -m pip install --upgrade ' +
                      " ".join(f'"{p}>={next(".".join(map(str, m)) for n, pp, m, _ in PACKAGES if pp == p)}"'
                               for p in out["missing"])) if out["missing"] else ""
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--stage", default="all", choices=("all", "acquire", "generate"))
    a = p.parse_args(argv)
    report = check(a.stage)
    print(json.dumps(report))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
