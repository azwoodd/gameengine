# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-first authoring records (V1.2): new world projects, water bodies and vehicle spawns.

Pure Python (no bpy) so the rules are unit-tested outside Blender (tests/test_worldbuilder_authoring.py).
Frames: authoring = +X east, +Y north, +Z up, metres from the world origin (the source manifest frame).
"""
import json
import math
from pathlib import Path
import shutil

from .common import basis, new_uuid, read_json, write_json

WORLD_DEFAULTS = {"chunk_m": 250, "cell_m": 125, "buffer_m": 0}
MAX_WATER_POINTS = 256           # source.v2 schema: water polygon_m maxItems
MAX_WATER_EXITS = 64
WATER_FLATNESS_M = 0.02          # a water surface must be flat to 2 cm
VEHICLE_DIR = "vehicles"         # vehicle definitions live under source/vehicles/
VEHICLE_DEFINITION_LIMIT = 1 << 20


# ---- world projects ---------------------------------------------------------------------------------------
def new_world_document(origin_e=0.0, origin_n=0.0, h0=0.0, cell_m=None):
    """world.json for a Blender-authored world. The schema fixes the CRS to British National Grid; for a world
    that is not tied to a real place the origin is simply (0, 0) and H0 0 m."""
    doc = {"version": 1, "id": new_uuid(), "crs": "EPSG:27700", "origin_e": float(origin_e), "origin_n": float(origin_n),
           "h0": float(h0), **WORLD_DEFAULTS}
    if cell_m is not None:
        doc["cell_m"] = float(cell_m)
    return doc


def create_world_project(folder, origin_e=0.0, origin_n=0.0, h0=0.0):
    """Create <folder>/world.json, source/ and store/. Refuses to touch an existing world. Returns world.json."""
    folder = Path(folder)
    if (folder / "world.json").exists():
        raise ValueError(f"{folder} already holds a world (world.json); choose an empty folder")
    if folder.exists() and any(p.name not in {".DS_Store", "Thumbs.db"} for p in folder.iterdir()):
        raise ValueError(f"{folder} is not empty; choose an empty or new folder")
    doc = new_world_document(origin_e, origin_n, h0)
    for sub in ("source", "store", f"source/{VEHICLE_DIR}"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    write_json(folder / "world.json", doc)
    return doc


# ---- water ------------------------------------------------------------------------------------------------
def boundary_loop(faces):
    """Ordered vertex indices of the single outer boundary of a face set (edges used by exactly one face).
    faces: sequences of vertex indices. Raises ValueError for no boundary, several loops (holes or separate
    pieces) or a non-manifold boundary."""
    count = {}
    for face in faces:
        n = len(face)
        for k in range(n):
            a, b = face[k], face[(k + 1) % n]
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1
    edges = [e for e, c in count.items() if c == 1]
    if not edges:
        raise ValueError("water mesh has no open boundary (it must be a flat sheet, not a closed volume)")
    neighbours = {}
    for a, b in edges:
        neighbours.setdefault(a, []).append(b)
        neighbours.setdefault(b, []).append(a)
    if any(len(v) != 2 for v in neighbours.values()):
        raise ValueError("water mesh boundary is not a simple loop (touching corners or stray edges)")
    start = min(neighbours)
    loop, prev, cur = [start], None, start
    while True:
        a, b = neighbours[cur]
        nxt = a if a != prev else b
        if nxt == start:
            break
        loop.append(nxt)
        prev, cur = cur, nxt
        if len(loop) > len(neighbours):
            raise ValueError("water mesh boundary could not be ordered")
    if len(loop) != len(neighbours):
        raise ValueError("water mesh has several boundary loops (holes or separate pieces); use one sheet per water body")
    return loop


def simplify_collinear(points, tol=1e-4):
    """Drop points that lie on the straight line between their neighbours (a subdivided plane's edges)."""
    out = list(points)
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(cross) <= tol * max(1e-9, math.dist(a, c)):
                del out[i]
                changed = True
                break
    return out


def polygon_area(points):
    return 0.5 * sum(points[i - 1][0] * points[i][1] - points[i][0] * points[i - 1][1] for i in range(len(points)))


def water_record(fid, world_vertices, faces, depth_m, exits=()):
    """Source water feature from a flat mesh in world space. world_vertices: [(x, y, z)] authoring frame."""
    problems = []
    if not world_vertices or not faces:
        raise ValueError("water mesh has no faces")
    zs = [v[2] for v in world_vertices]
    if max(zs) - min(zs) > WATER_FLATNESS_M:
        raise ValueError(f"water surface is not flat ({max(zs) - min(zs):.3f} m height range; at most "
                         f"{WATER_FLATNESS_M} m) - keep the sheet level, the surface height is its Z")
    if not (0.05 <= depth_m <= 1000):
        raise ValueError(f"water depth {depth_m} m out of range (0.05 .. 1000 m)")
    loop = boundary_loop(faces)
    pts = simplify_collinear([(round(world_vertices[i][0], 4) + 0.0, round(world_vertices[i][1], 4) + 0.0) for i in loop])
    if len(pts) < 3:
        raise ValueError("water outline has fewer than 3 corners")
    if len(pts) > MAX_WATER_POINTS:
        raise ValueError(f"water outline has {len(pts)} corners (at most {MAX_WATER_POINTS}); simplify the sheet")
    if abs(polygon_area(pts)) < 0.25:
        raise ValueError("water outline is degenerate (area < 0.25 m2)")
    if len(exits) > MAX_WATER_EXITS:
        raise ValueError(f"{len(exits)} water exits (at most {MAX_WATER_EXITS})")
    surface = round(sum(zs) / len(zs), 4) + 0.0
    record = {"id": fid, "polygon_m": [list(p) for p in pts], "surface_z_m": surface,
              "bottom_z_m": round(surface - depth_m, 4) + 0.0}
    if exits:
        record["exits"] = [[round(c, 4) + 0.0 for c in e] for e in exits]
    return record, problems


def compile_water(value):
    """Runtime form written by tools/assetc/v3.py compile_feature (for delta comparison)."""
    out = {"id": value["id"], "polygon_m": [[x + 0.0, -y + 0.0] for x, y in value["polygon_m"]],
           "surface_y_m": value["surface_z_m"], "bottom_y_m": value["bottom_z_m"]}
    if "exits" in value:
        out["exits_m"] = [basis(p) for p in value["exits"]]
    return out


# ---- vehicles ---------------------------------------------------------------------------------------------
def check_vehicle_definition(doc):
    """Structural checks that match the runtime parser's hard requirements (engine/gameplay/Vehicle.cpp
    parse_vehicle), so a bad definition fails at publish time instead of being rejected in the game."""
    p = []
    if not isinstance(doc, dict):
        return ["vehicle definition must be a JSON object"]
    if doc.get("version") != 1:
        p.append("vehicle definition: version must be 1")
    m = doc.get("mass_kg")
    if not isinstance(m, (int, float)) or not 50 <= m <= 40000:
        p.append("vehicle definition: mass_kg must be 50 .. 40000")
    wheels = doc.get("wheels")
    controller = doc.get("controller", "car")
    if controller not in ("car", "motorcycle"):
        p.append('vehicle definition: controller must be "car" or "motorcycle"')
    if controller == "motorcycle":
        try:
            ok = (isinstance(wheels, list) and len(wheels) == 2 and wheels[0]["position"][2] < wheels[1]["position"][2]
                  and all(abs(w["position"][0]) < 0.05 for w in wheels) and wheels[0].get("steer") and not wheels[1].get("steer")
                  and wheels[1].get("drive") and not wheels[0].get("drive"))
        except (KeyError, TypeError, IndexError):
            ok = False
        if not ok:
            p.append("vehicle definition: a motorcycle has 2 wheels on the centre line (x = 0), listed front (-Z, steers) "
                     "then rear (drives)")
    elif not isinstance(wheels, list) or len(wheels) not in (2, 4, 6, 8):
        p.append("vehicle definition: wheels must list 2, 4, 6 or 8 wheels")
    else:
        if not any(isinstance(w, dict) and w.get("drive") for w in wheels):
            p.append("vehicle definition: at least one driven wheel")
        for i in range(0, len(wheels) - 1, 2):
            a, b = wheels[i], wheels[i + 1]
            try:
                if not a["position"][0] < b["position"][0]:
                    p.append(f"vehicle definition: wheel pair {i // 2} must be listed left (-X) then right (+X)")
                if bool(a.get("drive")) != bool(b.get("drive")):
                    p.append(f"vehicle definition: wheel pair {i // 2} must both be driven or both not")
            except (KeyError, TypeError, IndexError):
                p.append(f"vehicle definition: wheel pair {i // 2} needs [x, y, z] positions")
    su = doc.get("suspension", {})
    if isinstance(su, dict) and "anti_roll_stiffness" in su and not 0 <= su["anti_roll_stiffness"] <= 5000:
        p.append("vehicle definition: suspension.anti_roll_stiffness must be 0 .. 5000 N/m")
    return p


def stage_vehicle_definition(path, source_dir, engine_dir=None):
    """Resolve a vehicle definition (path relative to source/, absolute, or a name of a definition in the
    engine's data/vehicles/) and copy it under source/vehicles/. Returns (relative path, parsed JSON)."""
    source_dir = Path(source_dir)
    raw = str(path).strip()
    if not raw:
        raise ValueError("vehicle: no definition file chosen")
    candidates = [source_dir / raw, Path(raw)]
    if engine_dir:
        candidates.append(Path(engine_dir) / "data" / "vehicles" / (raw if raw.endswith(".json") else raw + ".json"))
    src = next((c for c in candidates if c.is_file()), None)
    if src is None:
        raise ValueError(f"vehicle definition {raw!r} not found (relative to source/, absolute, or a name in data/vehicles/)")
    if src.stat().st_size > VEHICLE_DEFINITION_LIMIT:
        raise ValueError(f"vehicle definition {src.name} is larger than 1 MiB")
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError(f"vehicle definition {src.name}: invalid JSON: {error}") from error
    problems = check_vehicle_definition(doc)
    if problems:
        raise ValueError("; ".join(problems))
    try:
        rel = src.resolve().relative_to(source_dir.resolve())
    except ValueError:
        rel = Path(VEHICLE_DIR) / src.name
        dst = source_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.is_file() or dst.read_bytes() != src.read_bytes():
            shutil.copyfile(src, dst)
    return rel.as_posix(), doc


def vehicle_record(fid, rel_definition, position_m, yaw_deg):
    return {"id": fid, "definition": rel_definition, "position_m": [round(c, 4) + 0.0 for c in position_m],
            "yaw_deg": round(float(yaw_deg), 4) + 0.0}


def compile_vehicle(value, source_dir):
    definition = read_json(Path(source_dir) / value["definition"])
    return {"id": value["id"], "definition": definition, "position_m": basis(value["position_m"]),
            "yaw_deg": value["yaw_deg"]}


# ---- vehicle templates (ADR-015) ---------------------------------------------------------------------------
def static_suspension_length(doc):
    su = doc.get("suspension", {})
    lo, hi, f = su.get("min_length", 0.25), su.get("max_length", 0.45), su.get("frequency_hz", 1.6)
    compression = 9.81 / (2 * math.pi * f) ** 2
    return min(hi, max(lo, hi - compression))


def _fit_motorcycle(doc, problems, lo, hi, centre, wheels, seat, exits, com, body_asset):
    """Two-wheeler template (V1.2, Jolt MotorcycleController): wheels in line on the centre line, the front one
    steers, the rear one drives. Dynamics come from the base (default: the motorbike definition)."""
    if doc.get("controller") != "motorcycle":
        problems.append("a two-wheeled vehicle needs motorcycle dynamics: set Dynamics from to 'motorbike' or "
                        "another definition with \"controller\": \"motorcycle\"")
    front, rear = sorted(wheels, key=lambda w: w["centre"][2])
    for w, label in ((front, "front"), (rear, "rear")):
        if abs(w["centre"][0]) > 0.15:
            problems.append(f"{label} wheel must be on the bike's centre line (x = 0, found {w['centre'][0]:.2f} m)")
    if rear["centre"][2] - front["centre"][2] < 0.6:
        problems.append("the wheels must be one behind the other (at least 0.6 m apart along the bike)")
    radius = max(w["radius"] for w in wheels)
    if not 0.1 <= radius <= 1.5:
        problems.append(f"wheel radius {radius:.3f} m out of range (0.1 .. 1.5 m); is the wheel mesh in metres?")
    attach = static_suspension_length(doc)
    doc["controller"] = "motorcycle"
    doc["wheels"] = [{"position": [0.0, round(front["centre"][1] + attach, 4), round(front["centre"][2], 4) + 0.0], "steer": True},
                     {"position": [0.0, round(rear["centre"][1] + attach, 4), round(rear["centre"][2], 4) + 0.0],
                      "drive": True, "handbrake": True}]
    doc.setdefault("tyres", {})
    doc["tyres"]["radius"] = round(radius, 4)
    doc["tyres"]["width"] = round(max(w["width"] for w in wheels), 4)
    doc.setdefault("suspension", {})["anti_roll_stiffness"] = 0
    if seat is not None:
        if not all(lo[k] - 0.3 <= seat[k] <= hi[k] + 0.3 for k in range(3)):
            problems.append("rider seat is outside the bike")
        doc["seat"] = [round(v, 4) + 0.0 for v in seat]
    if exits:
        for k, e in enumerate(exits):
            if lo[0] - 0.3 < e[0] < hi[0] + 0.3 and lo[2] - 0.3 < e[2] < hi[2] + 0.3:
                problems.append(f"exit {k} is under or too close to the bike (needs 0.3 m clearance for the player)")
        doc["exits"] = [[round(v, 4) + 0.0 for v in e] for e in exits]
    if com is not None:
        doc["center_of_mass_offset"] = [round(com[k] - centre[k], 4) + 0.0 for k in range(3)]
    visual = {}
    if body_asset:
        visual["body"] = body_asset
    assets = [front.get("asset"), rear.get("asset")]
    if all(assets):
        visual["wheels"] = assets
    elif any(assets):
        problems.append("either every wheel or no wheel must have a mesh")
    if visual:
        doc["visual"] = visual
    problems += check_vehicle_definition(doc)
    return doc, problems


def fit_vehicle_definition(base, body_bounds, wheels, seat=None, exits=(), com=None, drive="FWD", body_asset=None,
                           name=None):
    """Vehicle definition from template parts, everything in the runtime vehicle frame (+X right, +Y up,
    -Z forward; origin = the template root). Dynamics (mass, engine, gearbox, brakes, suspension tuning, tyre
    friction) come from `base`; geometry is fitted from the parts:
      body_bounds: (min xyz, max xyz) of the body mesh -> collision box;
      wheels: [{"centre": xyz, "radius": r, "width": w, "asset": uuid or None}] -> paired, ordered, flagged;
      seat / exits / com: points (None/empty keep the base values).
    Returns (definition, problems)."""
    doc = json.loads(json.dumps(base))
    problems = []
    if name:
        doc["name"] = name
    lo, hi = body_bounds
    half = [round((hi[k] - lo[k]) / 2, 4) for k in range(3)]
    centre = [round((hi[k] + lo[k]) / 2, 4) + 0.0 for k in range(3)]
    if min(half) < 0.1:
        problems.append(f"vehicle body is too thin for a collision box ({[2 * h for h in half]} m)")
    doc["body"] = {"half_extents": half, "offset": centre}
    if len(wheels) == 2:
        return _fit_motorcycle(doc, problems, lo, hi, centre, wheels, seat, exits, com, body_asset)
    if len(wheels) not in (4, 6, 8):
        problems.append(f"a car template needs 4, 6 or 8 wheels (found {len(wheels)})")
        return doc, problems
    axles = []
    for w in sorted(wheels, key=lambda w: w["centre"][2]):
        if axles and abs(axles[-1][0]["centre"][2] - w["centre"][2]) < 0.15:
            axles[-1].append(w)
        else:
            axles.append([w])
    if any(len(a) != 2 for a in axles):
        problems.append("wheels must form left/right pairs on axles (same Z within 15 cm): "
                        + ", ".join(str(len(a)) for a in axles) + " wheel(s) per axle found")
        return doc, problems
    radius = max(w["radius"] for w in wheels)
    width = max(w["width"] for w in wheels)
    if not 0.1 <= radius <= 1.5:
        problems.append(f"wheel radius {radius:.3f} m out of range (0.1 .. 1.5 m); is the wheel mesh in metres?")
    if any(abs(w["radius"] - radius) > 0.02 for w in wheels):
        problems.append("all wheels must have the same radius (within 2 cm) - the controller uses one tyre size")
    attach = static_suspension_length(doc)
    out_wheels, visuals = [], []
    for k, axle in enumerate(axles):
        left, right = sorted(axle, key=lambda w: w["centre"][0])
        if not left["centre"][0] < 0 < right["centre"][0]:
            problems.append(f"axle {k}: one wheel must be left (-X) and one right (+X) of the vehicle centre")
        front, rear = k == 0, k == len(axles) - 1
        for w in (left, right):
            c = w["centre"]
            out_wheels.append({"position": [round(c[0], 4) + 0.0, round(c[1] + attach, 4), round(c[2], 4) + 0.0],
                               "steer": front, "drive": drive == "AWD" or (front and drive == "FWD") or (rear and drive == "RWD"),
                               "handbrake": rear})
            visuals.append(w.get("asset"))
    doc["wheels"] = out_wheels
    doc.setdefault("tyres", {})
    doc["tyres"]["radius"] = round(radius, 4)
    doc["tyres"]["width"] = round(width, 4)
    inside = lambda p, m=0.0: all(lo[k] + m <= p[k] <= hi[k] - m for k in range(3))
    if seat is not None:
        if not inside(seat):
            problems.append("driver seat is outside the body")
        doc["seat"] = [round(v, 4) + 0.0 for v in seat]
    if exits:
        for k, e in enumerate(exits):
            if lo[0] - 0.35 < e[0] < hi[0] + 0.35 and lo[2] - 0.35 < e[2] < hi[2] + 0.35:
                problems.append(f"exit {k} is under or too close to the body (needs 0.35 m clearance for the player)")
        doc["exits"] = [[round(v, 4) + 0.0 for v in e] for e in exits]
    if com is not None:
        if not inside(com):
            problems.append("centre of mass is outside the body")
        doc["center_of_mass_offset"] = [round(com[k] - centre[k], 4) + 0.0 for k in range(3)]
    visual = {}
    if body_asset:
        visual["body"] = body_asset
    if all(visuals):
        visual["wheels"] = visuals
    elif any(visuals):
        problems.append("either every wheel or no wheel must have a mesh")
    if visual:
        doc["visual"] = visual
    problems += check_vehicle_definition(doc)
    return doc, problems
