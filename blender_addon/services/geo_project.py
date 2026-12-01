# SPDX-License-Identifier: GPL-3.0-or-later
"""New geographic world project (V1.3, brief §8). Pure Python (no bpy): tests/test_geo_project.py.

The user gives an area in British National Grid metres (EPSG:27700). The project origin is the area's south-west
corner snapped down to the chunk grid; the chunks covering the area are listed for acquisition; terrain spacing
and the surface used for the terrain mesh (DTM = bare earth, DSM = first return incl. buildings and trees) are
recorded. H0 (vertical datum) is pending until geo_worker/h0.py has read the real DTM. Everything stays in the
world folder: world.json (schema) + geo.json (worker configuration), the same files Castlefield uses.
"""
import datetime
import math
import uuid

GB_EXTENT = (0.0, 0.0, 700000.0, 1300000.0)    # National Grid false-origin extent (metres)
MAX_SIDE_M = 5000.0                              # one acquisition request; larger areas: several projects
OVERTURE_RELEASE = "2026-11-18.0"                # the frozen release the worker was validated with
SURFACES = ("dtm", "dsm")


def plan_area(min_e, min_n, max_e, max_n, chunk_m=250, cell_m=125):
    """Validated project layout: {"origin_e", "origin_n", "chunks": [[i, j]], "size_m": (w, h)}. Raises ValueError
    with a message for the user."""
    for name, v in (("min easting", min_e), ("min northing", min_n), ("max easting", max_e), ("max northing", max_n)):
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{name} must be a number")
    if not (max_e > min_e and max_n > min_n):
        raise ValueError("the area needs max easting > min easting and max northing > min northing")
    if min_e < GB_EXTENT[0] or min_n < GB_EXTENT[1] or max_e > GB_EXTENT[2] or max_n > GB_EXTENT[3]:
        raise ValueError("the area is outside the British National Grid (EPSG:27700): eastings 0-700000, "
                         "northings 0-1300000")
    if max_e - min_e > MAX_SIDE_M or max_n - min_n > MAX_SIDE_M:
        raise ValueError(f"the area is larger than {MAX_SIDE_M / 1000:.0f} km on a side: split it into projects")
    if chunk_m <= 0 or cell_m <= 0 or chunk_m % cell_m:
        raise ValueError("the chunk size must be a whole multiple of the tile (cell) size")
    origin_e = math.floor(min_e / chunk_m) * chunk_m
    origin_n = math.floor(min_n / chunk_m) * chunk_m
    i1 = math.ceil((max_e - origin_e) / chunk_m)
    j1 = math.ceil((max_n - origin_n) / chunk_m)
    chunks = [[i, j] for j in range(j1) for i in range(i1)]
    return {"origin_e": int(origin_e), "origin_n": int(origin_n), "chunks": chunks,
            "size_m": (i1 * chunk_m, j1 * chunk_m), "chunk_m": int(chunk_m), "cell_m": int(cell_m),
            "tiles": len(chunks) * (chunk_m // cell_m) ** 2}


def world_record(layout, world_id=None):
    """world.json (schemas/world.schema.json). h0 0.0 is a placeholder until geo_worker/h0.py fixes it
    (geo.json h0_pending)."""
    return {"version": 1, "id": world_id or str(uuid.uuid4()), "crs": "EPSG:27700",
            "origin_e": layout["origin_e"], "origin_n": layout["origin_n"], "h0": 0.0,
            "chunk_m": layout["chunk_m"], "cell_m": layout["cell_m"], "buffer_m": 25}


def geo_record(layout, name, spacing_m=1.0, surface="dtm", margin_m=100, today=None):
    if surface not in SURFACES:
        raise ValueError("surface must be dtm or dsm")
    if not 0.5 <= spacing_m <= 10.0:
        raise ValueError("terrain spacing must be 0.5 to 10 m")
    return {
        "version": 1,
        "note": f"Geographic worker configuration for {name} (WorldBuilder V1.3 New Geographic Project).",
        "h0_pending": True,
        "h0_reason": "pending: Acquire Geographic Data runs geo_worker/h0.py on the real DTM",
        "vertical_datum": "Ordnance Datum Newlyn (OSGM15), metres",
        "driving_side": "left",
        "acquisition_date": (today or datetime.date.today()).isoformat(),
        "acquire_chunks": layout["chunks"],
        "acquire_margin_m": int(margin_m),
        "ea_products": {"dtm": "lidar_composite_dtm", "dsm": "lidar_composite_first_return_dsm"},
        "terrain_surface": surface,
        "overture_release": OVERTURE_RELEASE,
        "overture_types": ["buildings/building", "transportation/segment", "base/water", "base/land_use",
                           "base/land", "base/infrastructure"],
        "terrain_spacing_m": float(spacing_m),
        "vector_alignment_offset_m": [0.0, 0.0],
        "vector_alignment_evidence": {"method": "not calibrated yet (Acquire Geographic Data runs "
                                                "geo_worker/calibrate.py when buildings and LiDAR overlap)"},
    }


def readiness(world_dir):
    """Problems that must be fixed before chunks can be generated (V1.4: generation is refused until the
    geographic data is ready, instead of failing inside the worker). Empty for worlds without geo.json."""
    import json
    from pathlib import Path
    root = Path(world_dir)
    geo_path = root / "geo.json"
    if not geo_path.is_file():
        return []
    problems = []
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    if geo.get("h0_pending"):
        problems.append("the vertical datum (H0) is not fixed yet: run Acquire Geographic Data")
    if not (root / "provenance.json").is_file():
        problems.append("provenance.json is missing: run Acquire Geographic Data (it records licences and coverage)")
    return problems


def acquisition_steps(python, geo_worker, world_dir, calibrate=True):
    """[(title, command)] run one after another by the Acquire Geographic Data task."""
    w = str(world_dir)
    # V1.4: dependencies first (a missing package stops here with the install command, not half-way through a
    # download); a final validation of the provenance record last.
    steps = [("dependencies", [python, "-I", str(geo_worker / "deps.py"), "--stage", "acquire"]),
             ("EA LiDAR (survey discovery, DTM, DSM)", [python, "-B", str(geo_worker / "acquire.py"), "ea", "--world", w]),
             ("Overture Maps vectors", [python, "-B", str(geo_worker / "acquire.py"), "overture", "--world", w]),
             ("vertical datum H0", [python, "-B", str(geo_worker / "h0.py"), "--world", w])]
    if calibrate:
        steps.append(("vector alignment", [python, "-B", str(geo_worker / "calibrate.py"), "--world", w, "--write"]))
    # Licence / attribution / coverage record: generation refuses to run without it (publication gate, AC-23).
    steps.append(("provenance", [python, "-B", str(geo_worker / "provenance.py"), "build", "--world", w]))
    steps.append(("final validation", [python, "-B", str(geo_worker / "provenance.py"), "validate", "--world", w]))
    return steps
