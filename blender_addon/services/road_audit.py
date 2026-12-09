# SPDX-License-Identifier: GPL-3.0-or-later
"""V1.5 road engineering audit. Pure Python (no bpy): tests/test_road_audit.py.

Finds what makes a road wrong to drive or walk, from its 3D centreline, the ground, and what it crosses:

  gradient            windowed grade steeper than the road class allows
  step                abrupt height change along the road (a ramp/bridge approach that does not meet)
  depression          a sag deep enough to read as a dip (and to hold water)
  cutting/embankment  runs where the road is well below/above the ground
  tight radius        tighter than the class's gameplay turning radius
  narrow              narrower than the class's gameplay width
  crossing            road/road, road/rail and road/water crossings classified by vertical separation:
                      at-grade crossing, level crossing, overpass/underpass, footbridge/subway, bridge over water,
                      and the errors between: insufficient separation, road at water level, low bridge
  wrong-level junction  a road end meeting another road at a different height

Values come from data/roads/engineering.json (gameplay defaults, configurable, not design standards).
Coordinates are metres in one frame with +Z up. Each finding: {kind, severity (error|warning|info), at (x, y, z),
subject, other, value, detail}.
"""
import json
import math
from pathlib import Path

SEVERITY = ("error", "warning", "info")
FOOT_KINDS = {"footway", "pedestrian", "cycleway", "path", "steps"}
CONFIG_PATH = Path(__file__).resolve().parents[2] / "data" / "roads" / "engineering.json"


def load_config(path=None):
    p = Path(path) if path else CONFIG_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def profile(config, kind):
    return config["profiles"].get(kind) or config["profiles"]["default"]


def lengths(points):
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return s


def _f(kind, severity, at, subject, detail, value=None, other=None):
    return {"kind": kind, "severity": severity, "at": tuple(round(float(c), 3) for c in at), "subject": subject,
            "other": other, "value": None if value is None else round(float(value), 4), "detail": detail}


def _z_at(points, s_list, s):
    for k in range(1, len(points)):
        if s_list[k] >= s:
            a, b = points[k - 1], points[k]
            t = 0.0 if s_list[k] == s_list[k - 1] else (s - s_list[k - 1]) / (s_list[k] - s_list[k - 1])
            return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
    return tuple(points[-1])


# ---- along one road ------------------------------------------------------------------------------------------
def gradients(road, config):
    pts, s = road["points"], lengths(road["points"])
    window = config["thresholds"]["grade_window_m"]
    limit = profile(config, road.get("kind", "default"))["max_grade"]
    out, run = [], None
    j = 0
    for i in range(len(pts)):
        while j < len(pts) - 1 and s[j] - s[i] < window:
            j += 1
        if s[j] - s[i] < window * 0.99:
            break
        g = abs(pts[j][2] - pts[i][2]) / (s[j] - s[i])
        if g > limit:
            if run is None or g > run[0]:
                run = (g, i, j)
        elif run is not None:
            out.append(run)
            run = None
    if run is not None:
        out.append(run)
    return [_f("gradient", "warning" if g < limit * 1.5 else "error",
               _z_at(pts, s, (s[i] + s[j]) / 2), road["name"],
               f"{g * 100:.1f}% over {s[j] - s[i]:.0f} m (limit {limit * 100:.0f}% for {road.get('kind', 'default')})",
               g) for g, i, j in out]


def steps(road, config, kind="step"):
    """Abrupt height changes along a sampled line (road centreline, or a surface profile across a bridge joint)."""
    pts = road["points"]
    t = config["thresholds"]
    limit = t["approach_step_m"] if kind == "approach step" else t["step_m"]
    steepness = 0.1 if kind == "approach step" else 0.5     # a lip at a joint is a bump even over half a metre
    out = []
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        dz = abs(b[2] - a[2])
        if dz > limit and d <= t["step_run_m"] and dz / max(d, 1e-3) > steepness:
            out.append(_f(kind, "error", ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, max(a[2], b[2])), road["name"],
                          f"{dz:.2f} m height change in {d:.2f} m", dz))
    return out


def depressions(road, config):
    pts, s = road["points"], lengths(road["points"])
    t = config["thresholds"]
    half = t["dip_window_m"] / 2
    out = []
    zs = [p[2] for p in pts]
    for i in range(1, len(pts) - 1):
        if not (zs[i] <= zs[i - 1] and zs[i] <= zs[i + 1] and (zs[i] < zs[i - 1] or zs[i] < zs[i + 1])):
            continue
        left = max(zs[k] for k in range(len(pts)) if s[i] - half <= s[k] <= s[i])
        right = max(zs[k] for k in range(len(pts)) if s[i] <= s[k] <= s[i] + half)
        depth = min(left, right) - zs[i]
        if depth > t["dip_m"]:
            out.append(_f("depression", "warning", pts[i], road["name"],
                          f"sag {depth:.2f} m deep within {t['dip_window_m']:.0f} m (dip; holds water)", depth))
    return out


def cut_fill(road, ground, config):
    pts, s = road["points"], lengths(road["points"])
    t = config["thresholds"]
    out = []
    run = None

    def close(run):
        kind, i0, i1, worst, at = run
        if s[i1] - s[i0] >= t["cut_fill_min_length_m"]:
            sev = "warning" if worst > t["tall_fill_m"] else "info"
            out.append(_f(kind, sev, at, road["name"],
                          f"{s[i1] - s[i0]:.0f} m long, up to {worst:.1f} m "
                          + ("below the ground" if kind == "cutting" else "above the ground")
                          + (" (consider a structure)" if sev == "warning" else ""), worst))
    for i, p in enumerate(pts):
        g = ground(p[0], p[1])
        kind = None
        if g is not None:
            d = p[2] - g
            if d > t["cut_fill_m"]:
                kind, depth = "embankment", d
            elif d < -t["cut_fill_m"]:
                kind, depth = "cutting", -d
        if run is not None and (kind != run[0]):
            close(run)
            run = None
        if kind is not None:
            if run is None:
                run = [kind, i, i, depth, p]
            else:
                run[2] = i
                if depth > run[3]:
                    run[3], run[4] = depth, p
    if run is not None:
        close(run)
    return out


def geometry(road, config):
    from .road_network import min_radius
    prof = profile(config, road.get("kind", "default"))
    out = []
    pts = road["points"]
    if len(pts) >= 3:
        r = min_radius([tuple(p) for p in pts])
        if r is not None and r < prof["min_radius_m"]:
            out.append(_f("tight radius", "warning", pts[len(pts) // 2], road["name"],
                          f"radius {r:.1f} m < {prof['min_radius_m']:g} m gameplay turning radius", r))
    w = road.get("width_m")
    if w is not None and w + 1e-6 < prof["width_m"]:
        out.append(_f("narrow", "info", pts[len(pts) // 2], road["name"],
                      f"{w:.2f} m wide < {prof['width_m']:g} m gameplay width for {road.get('kind', 'default')}", w))
    return out


# ---- between lines ---------------------------------------------------------------------------------------------
def _hit(a, b, c, d):
    den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
    u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return t, u
    return None


def _bbox(pts, pad=0.0):
    return (min(p[0] for p in pts) - pad, min(p[1] for p in pts) - pad,
            max(p[0] for p in pts) + pad, max(p[1] for p in pts) + pad)


def _overlap(b1, b2):
    return b1[0] <= b2[2] and b2[0] <= b1[2] and b1[1] <= b2[3] and b2[1] <= b1[3]


def intersections(p, q):
    """[(point on p (x, y, z), z on q)] where polylines p and q cross in plan. q may be 2D + level (z=None)."""
    out = []
    if not _overlap(_bbox(p), _bbox(q)):
        return out
    for i in range(len(p) - 1):
        a, b = p[i], p[i + 1]
        sb = _bbox((a, b))
        for j in range(len(q) - 1):
            c, d = q[j], q[j + 1]
            if not _overlap(sb, _bbox((c, d))):
                continue
            h = _hit(a, b, c, d)
            if h is None:
                continue
            t, u = h
            at = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
            zq = None if len(c) < 3 or c[2] is None else c[2] + (d[2] - c[2]) * u
            out.append((at, zq))
    return out


def _ends_meet(r1, r2, reach):
    """An end of r1 lies on r2 (at any height): a junction or joint, not a crossing."""
    for e in (r1["points"][0], r1["points"][-1]):
        n = _nearest_z(r2["points"], e[0], e[1])
        if n is not None and n[0] <= max(reach, (r2.get("width_m") or 0.0) / 2):
            return True
    return False


def crossings(roads, rails, water, config):
    t = config["thresholds"]
    out = []
    level, deck = t["junction_level_m"], t["deck_depth_m"]
    for k, r1 in enumerate(roads):
        for r2 in roads[k + 1:]:
            if _ends_meet(r1, r2, t["junction_reach_m"]) or _ends_meet(r2, r1, t["junction_reach_m"]):
                continue  # a junction or joint: see wrong_level_junctions
            foot = r1.get("kind") in FOOT_KINDS or r2.get("kind") in FOOT_KINDS
            for at, z2 in intersections(r1["points"], r2["points"]):
                dz = at[2] - z2
                upper, lower = (r1, r2) if dz > 0 else (r2, r1)
                sep = abs(dz)
                need = t["clearance_over_road_m"] + deck
                if sep <= level:
                    out.append(_f("at-grade crossing", "info", at, r1["name"], "roads cross at one level: a junction",
                                  sep, r2["name"]))
                elif sep < need:
                    out.append(_f("insufficient separation", "error", at, upper["name"],
                                  f"passes {sep:.2f} m above {lower['name']}; a crossing needs <= {level:g} m "
                                  f"(junction) or >= {need:g} m (clearance {t['clearance_over_road_m']:g} m + "
                                  f"deck {deck:g} m)", sep, lower["name"]))
                else:
                    kind = ("footbridge" if upper.get("kind") in FOOT_KINDS else
                            "subway" if lower.get("kind") in FOOT_KINDS else "overpass") if foot else "overpass"
                    out.append(_f(kind, "info", at, upper["name"], f"{sep:.1f} m above {lower['name']}", sep,
                                  lower["name"]))
        for rail in rails:
            for at, zr in intersections(r1["points"], rail["points"]):
                dz = at[2] - zr
                sep = abs(dz)
                need = t["clearance_over_rail_m"] + deck
                if sep <= level:
                    out.append(_f("level crossing", "warning", at, r1["name"], f"crosses {rail['name']} at rail level",
                                  sep, rail["name"]))
                elif sep < need:
                    out.append(_f("insufficient separation", "error", at, r1["name"],
                                  f"{'above' if dz > 0 else 'below'} {rail['name']} by {sep:.2f} m; needs >= {need:g} m",
                                  sep, rail["name"]))
                else:
                    out.append(_f("road over rail" if dz > 0 else "rail over road", "info", at, r1["name"],
                                  f"{sep:.1f} m {'above' if dz > 0 else 'below'} {rail['name']}", sep, rail["name"]))
        for w in water:
            if w.get("lines"):            # bank lines (e.g. a mesh's boundary edges), not one ring
                lines = [[tuple(p[:2]) + (None,) for p in ln] for ln in w["lines"]]
            else:
                ring = [tuple(p[:2]) + (None,) for p in w["outline"]]
                if ring[0][:2] != ring[-1][:2]:
                    ring.append(ring[0])
                lines = [ring]
            hits = [h for ln in lines for h in intersections(r1["points"], ln)]
            if not hits:
                continue
            at = max(hits, key=lambda h: -h[0][2])[0]          # the lowest crossing point of the bank
            low = min(h[0][2] for h in hits)
            above = low - w["level"]
            if above < t["freeboard_m"]:
                out.append(_f("road at water level", "error", at, r1["name"],
                              f"crosses {w['name']} {above:.2f} m above the water: needs a bridge or culvert",
                              above, w["name"]))
            elif above < t["clearance_over_water_m"]:
                out.append(_f("low bridge over water", "warning", at, r1["name"],
                              f"{above:.2f} m above {w['name']} (< {t['clearance_over_water_m']:g} m)", above, w["name"]))
            else:
                out.append(_f("bridge over water", "info", at, r1["name"], f"{above:.1f} m above {w['name']}", above,
                              w["name"]))
    return out


def _nearest_z(points, x, y):
    best = None
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / L2))
        px, py = a[0] + dx * u, a[1] + dy * u
        d = math.hypot(x - px, y - py)
        if best is None or d < best[0]:
            best = (d, a[2] + (b[2] - a[2]) * u)
    return best


def wrong_level_junctions(roads, config):
    t = config["thresholds"]
    out = []
    for r1 in roads:
        for e in (r1["points"][0], r1["points"][-1]):
            for r2 in roads:
                if r2 is r1:
                    continue
                reach = max(t["junction_reach_m"], (r2.get("width_m") or 0.0) / 2)
                n = _nearest_z(r2["points"], e[0], e[1])
                if n is None or n[0] > reach:
                    continue
                dz = abs(e[2] - n[1])
                if dz > t["junction_level_m"]:
                    out.append(_f("wrong-level junction", "error", e, r1["name"],
                                  f"ends {dz:.2f} m {'above' if e[2] > n[1] else 'below'} {r2['name']}", dz, r2["name"]))
    return out


def deck_collision(parts):
    """Bridge parts [{name, collision}] whose collision is not the render mesh itself."""
    return [_f("bridge collision", "error", p.get("at", (0, 0, 0)), p["name"],
               f"collision '{p['collision']}' does not follow the deck surface; use mesh collision", None)
            for p in parts if p["collision"] != "mesh"]


def audit(roads, rails=(), water=(), ground=None, config=None, surface_profiles=()):
    """All findings, most severe first. roads/rails: [{name, kind, points [(x, y, z)], width_m}]; water: [{name,
    outline [(x, y)] or lines [[(x, y), ...]], level}]; ground(x, y) -> z or None; surface_profiles: [{name, points}] sampled across bridge
    joints (approach steps)."""
    config = config or load_config()
    roads = [r for r in roads if len(r["points"]) >= 2]
    out = []
    for r in roads:
        out += gradients(r, config) + steps(r, config) + depressions(r, config) + geometry(r, config)
        if ground is not None and not r.get("on_structure"):     # a bridge/viaduct deck is not an embankment
            out += cut_fill(r, ground, config)
    out += crossings(roads, [r for r in rails if len(r["points"]) >= 2], list(water), config)
    out += wrong_level_junctions(roads, config)
    for prof in surface_profiles:
        out += steps(prof, config, kind="approach step")
    out.sort(key=lambda f: (SEVERITY.index(f["severity"]), f["kind"], f["subject"]))
    return out


def summary(findings):
    counts = {}
    for f in findings:
        counts.setdefault(f["severity"], {}).setdefault(f["kind"], 0)
        counts[f["severity"]][f["kind"]] += 1
    return counts
