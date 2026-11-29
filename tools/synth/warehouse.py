"""Fictional two-room warehouse (G5) added to Castlefield as manual additions.

  python3 -B tools/synth/warehouse.py [--world worlds/castlefield]

NOT a real floor plan and not a real building: an invented brick shed placed on open grass near
the Castlefield spawn. Writes GLBs to <world>/source/manual/warehouse/ and records the shell, the
interior door panel, the furniture placements and the interior/door features as `additions` in
<world>/source/overrides.json (docs/GEOGRAPHIC_PIPELINE.md). Existing override entries are kept;
only additions whose ids this script owns are replaced. Deterministic.

Frames: authoring (x east, y north, z up) for placements; rooms and portals are in the shell
placement's local runtime frame (x east, y up, z = -north), origin at the building's south-west
outer corner at finished-floor level, identity rotation. See docs/WAREHOUSE_INTERIOR.md.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from meshkit import Mesh, r6, sid, yaw_quat  # noqa: E402

KEY = "castlefield-warehouse-g5"
# South-west outer corner at finished floor level (authoring metres). Ground inside the 20 x 14 m
# footprint (sampled from the generated terrain GLBs) is 7.90..8.36 m, so the floor sits at 8.40.
ORIGIN = (155.2, 80.5, 8.40)
W, D = 20.0, 14.0          # outer footprint (x east, y north)
T = 0.3                    # exterior wall thickness
XI0, XI1 = 9.9, 10.1       # interior partition
CEIL = 4.0                 # finished ceiling height
WALL_TOP = 4.3
FOUND = -0.7               # walls and slab continue below the floor to meet the sloping ground

# Openings in local authoring coordinates.
ENTRANCE = {"wall": "west", "y": (10.6, 12.1), "z": (0.0, 2.4)}          # open doorway, outside <-> A
DOORWAY = {"wall": "partition", "y": (5.0, 6.3), "z": (0.0, 2.25)}       # A <-> B, fitted with a door
WINDOW_B = {"wall": "south", "x": (13.0, 16.0), "z": (1.0, 2.4)}        # B -> outside, see only
WINDOW_A = {"wall": "south", "x": (3.0, 6.0), "z": (1.0, 2.4)}          # A -> outside, see only
ROOM_A = ((T, 0.0, T), (XI0, CEIL, D - T))       # (x, z, y) ranges in authoring local, see rooms()
ROOM_B = ((XI1, 0.0, T), (W - T, CEIL, D - T))

DOOR_W, DOOR_H, DOOR_T = 1.26, 2.22, 0.06
DOOR_POS = (10.0, sum(DOORWAY["y"]) / 2, 0.0)    # door panel placement (panel centre, floor level)


def ids():
    p = lambda *x: sid("manual", KEY, *x)  # noqa: E731
    return {"shell_asset": p("asset", "shell"), "shell": p("placement", "shell"),
            "door_asset": p("asset", "door_panel"), "door_placement": p("placement", "door_panel"),
            "interior": p("interior"), "room_a": p("room", "A"), "room_b": p("room", "B"),
            "portal_entrance": p("portal", "entrance"), "portal_door": p("portal", "door"),
            "portal_window_b": p("portal", "window_b"), "portal_window_a": p("portal", "window_a"),
            "door": p("door", "A-B")}


def wall_x(m, x0, x1, y0, y1, z0, z1, openings):
    """Wall running along y (x0..x1 thick) with openings [(ya, yb, za, zb)], built from boxes."""
    ys = [y0]
    for ya, yb, za, zb in sorted(openings):
        m.box("brick", (x0, ys[-1], z0), (x1, ya, z1))
        if za > max(z0, 0.0):
            m.box("brick", (x0, ya, z0), (x1, yb, za))
        m.box("brick", (x0, ya, zb), (x1, yb, z1))
        ys.append(yb)
    m.box("brick", (x0, ys[-1], z0), (x1, y1, z1))


def wall_y(m, y0, y1, x0, x1, z0, z1, openings):
    """Wall running along x (y0..y1 thick) with openings [(xa, xb, za, zb)]."""
    xs = [x0]
    for xa, xb, za, zb in sorted(openings):
        m.box("brick", (xs[-1], y0, z0), (xa, y1, z1))
        if za > max(z0, 0.0):
            m.box("brick", (xa, y0, z0), (xb, y1, za))
        m.box("brick", (xa, y0, zb), (xb, y1, z1))
        xs.append(xb)
    m.box("brick", (xs[-1], y0, z0), (x1, y1, z1))


def shell_mesh():
    m = Mesh(order=("brick", "concrete", "slate", "glass"))
    e, dw, wb, wa = ENTRANCE, DOORWAY, WINDOW_B, WINDOW_A
    # floor slab (inside the walls) + threshold in the entrance + external landing step
    m.box("concrete", (T, T, FOUND), (W - T, D - T, 0.0), skip=("-z",))
    m.box("concrete", (0.0, e["y"][0], FOUND), (T, e["y"][1], 0.0), skip=("-z",))
    m.box("concrete", (-1.5, e["y"][0] - 0.25, FOUND + 0.1), (0.0, e["y"][1] + 0.25, -0.1), skip=("-z",))
    # exterior walls
    wall_x(m, 0.0, T, 0.0, D, FOUND, WALL_TOP, [(e["y"][0], e["y"][1], e["z"][0], e["z"][1])])
    wall_x(m, W - T, W, 0.0, D, FOUND, WALL_TOP, [])
    wall_y(m, 0.0, T, T, W - T, FOUND, WALL_TOP,
           [(wa["x"][0], wa["x"][1], wa["z"][0], wa["z"][1]), (wb["x"][0], wb["x"][1], wb["z"][0], wb["z"][1])])
    wall_y(m, D - T, D, T, W - T, FOUND, WALL_TOP, [])
    # partition between rooms A and B with the doorway
    wall_x(m, XI0, XI1, T, D - T, 0.0, CEIL, [(dw["y"][0], dw["y"][1], dw["z"][0], dw["z"][1])])
    # ceiling slab
    m.box("concrete", (T, T, CEIL), (W - T, D - T, WALL_TOP), skip=("+z",))
    # window panes (both faces, in the wall mid-plane)
    for win in (wa, wb):
        (x0, x1), (z0, z1), y = win["x"], win["z"], T / 2
        m.quad("glass", (x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))
        m.quad("glass", (x1, y, z0), (x0, y, z0), (x0, y, z1), (x1, y, z1))
    # pitched slate roof, ridge along x at mid-depth, 0.3 m overhang, 0.15 m thick
    ov, th, yr = 0.3, 0.15, D / 2
    slope = 2.0 / yr
    zr = WALL_TOP + 2.0
    ze = WALL_TOP - ov * slope
    xa, xb = -ov, W + ov
    m.quad("slate", (xa, -ov, ze), (xb, -ov, ze), (xb, yr, zr), (xa, yr, zr))
    m.quad("slate", (xb, D + ov, ze), (xa, D + ov, ze), (xa, yr, zr), (xb, yr, zr))
    m.quad("slate", (xb, -ov, ze - th), (xa, -ov, ze - th), (xa, yr, zr - th), (xb, yr, zr - th))
    m.quad("slate", (xa, D + ov, ze - th), (xb, D + ov, ze - th), (xb, yr, zr - th), (xa, yr, zr - th))
    m.quad("slate", (xa, -ov, ze - th), (xb, -ov, ze - th), (xb, -ov, ze), (xa, -ov, ze))          # eave edges
    m.quad("slate", (xb, D + ov, ze - th), (xa, D + ov, ze - th), (xa, D + ov, ze), (xb, D + ov, ze))
    for x, s in ((xa, -1), (xb, 1)):                                                                 # verges
        south = [(x, -ov, ze - th), (x, yr, zr - th), (x, yr, zr), (x, -ov, ze)]
        north = [(x, yr, zr - th), (x, D + ov, ze - th), (x, D + ov, ze), (x, yr, zr)]
        for q in (south, north):
            m.poly("slate", q[::-1] if s < 0 else q)
    # brick gables (outer faces) closing the roof space
    m.poly("brick", [(0.0, D, WALL_TOP), (0.0, 0.0, WALL_TOP), (0.0, yr, zr - th)])
    m.poly("brick", [(W, 0.0, WALL_TOP), (W, D, WALL_TOP), (W, yr, zr - th)])
    return m


def door_mesh():
    m = Mesh(order=("wood", "metal"))
    hw = DOOR_W / 2
    m.box("wood", (-DOOR_T / 2, -hw, 0.01), (DOOR_T / 2, hw, DOOR_H))
    for sx in (-1, 1):                                   # handles on both faces, near the free edge
        a, b = sx * DOOR_T / 2, sx * (DOOR_T / 2 + 0.04)
        m.box("metal", (min(a, b), hw - 0.16, 1.0), (max(a, b), hw - 0.08, 1.06))
    return m


def crate_mesh(s):
    m = Mesh(order=("wood", "metal"))
    m.box("wood", (-s / 2, -s / 2, 0.0), (s / 2, s / 2, s), skip=("-z",))
    b = 0.025
    for z in (0.08 * s, 0.9 * s):                        # metal bands, slightly proud
        m.box("metal", (-s / 2 - b, -s / 2 - b, z), (s / 2 + b, s / 2 + b, z + 0.06), skip=("-z",))
    return m


def table_mesh():
    m = Mesh(order=("wood", "metal"))
    m.box("wood", (-0.9, -0.45, 0.72), (0.9, 0.45, 0.77))
    for x in (-0.82, 0.82):
        for y in (-0.37, 0.37):
            m.box("metal", (x - 0.03, y - 0.03, 0.0), (x + 0.03, y + 0.03, 0.72))
    return m


def shelving_mesh():
    m = Mesh(order=("metal", "wood"))
    for x in (-1.0, 1.0):
        for y in (-0.25, 0.25):
            m.box("metal", (x - 0.03, y - 0.03, 0.0), (x + 0.03, y + 0.03, 2.2))
    for z in (0.15, 0.8, 1.45, 2.1):
        m.box("wood", (-1.0, -0.25, z), (1.0, 0.25, z + 0.03))
    return m


PROPS = {"crate": lambda: crate_mesh(1.2), "crate_small": lambda: crate_mesh(0.8), "table": table_mesh,
         "shelving": shelving_mesh}

# (prop, local x, local y, local z, yaw): local authoring offsets from ORIGIN; all inside a room.
FURNITURE = [
    ("shelving", 2.6, 13.35, 0.0, 0.0), ("shelving", 5.0, 13.35, 0.0, 0.0),
    ("crate", 1.2, 1.2, 0.0, 0.0), ("crate_small", 1.2, 1.2, 1.2, 15.0), ("crate", 1.3, 2.6, 0.0, 8.0),
    ("table", 3.0, 6.0, 0.0, 0.0),
    ("crate", 18.5, 12.5, 0.0, 0.0), ("crate", 17.1, 12.5, 0.0, 0.0), ("crate", 18.5, 11.1, 0.0, 0.0),
    ("crate_small", 18.5, 12.5, 1.2, -10.0), ("shelving", 19.35, 6.0, 0.0, 90.0),
    ("table", 14.5, 8.0, 0.0, 0.0), ("crate_small", 11.0, 1.0, 0.0, 30.0),
]


def to_world(lx, ly, lz):
    return r6([ORIGIN[0] + lx, ORIGIN[1] + ly, ORIGIN[2] + lz])


def runtime_local(lx, ly, lz):
    """Authoring local offset -> shell-local runtime frame (x east, y up, z = -north)."""
    return r6([lx, lz, -ly])


def rooms(k):
    out = []
    for rid, ((x0, z0, y0), (x1, z1, y1)) in ((k["room_a"], ROOM_A), (k["room_b"], ROOM_B)):
        out.append({"id": rid, "bounds": [r6([x0, z0, -y1]), r6([x1, z1, -y0])]})
    return out


def portals(k):
    e, dw, wb, wa = ENTRANCE, DOORWAY, WINDOW_B, WINDOW_A

    def xplane(x, y, z):
        return [runtime_local(x, y[0], z[0]), runtime_local(x, y[1], z[0]), runtime_local(x, y[1], z[1]),
                runtime_local(x, y[0], z[1])]

    def yplane(y, x, z):
        return [runtime_local(x[0], y, z[0]), runtime_local(x[1], y, z[0]), runtime_local(x[1], y, z[1]),
                runtime_local(x[0], y, z[1])]
    return [
        {"id": k["portal_entrance"], "a": "outside", "b": k["room_a"], "polygon": xplane(T / 2, e["y"], e["z"]),
         "see": True, "walk": True, "door": None},
        {"id": k["portal_door"], "a": k["room_a"], "b": k["room_b"], "polygon": xplane((XI0 + XI1) / 2, dw["y"], dw["z"]),
         "see": True, "walk": True, "door": k["door"]},
        {"id": k["portal_window_b"], "a": k["room_b"], "b": "outside", "polygon": yplane(T / 2, wb["x"], wb["z"]),
         "see": True, "walk": False, "door": None},
        {"id": k["portal_window_a"], "a": k["room_a"], "b": "outside", "polygon": yplane(T / 2, wa["x"], wa["z"]),
         "see": True, "walk": False, "door": None},
    ]


def additions():
    """(override addition records, {glb relative path: bytes})."""
    k = ids()
    files, out = {}, []

    def placement(name, asset_id, glb, mesh, collision, pid, local, yaw, note):
        data, names = mesh.glb()
        files[glb] = data
        out.append({"id": pid, "kind": "manual",
                    "asset": {"id": asset_id, "glb": glb, "materials": names, "collision": collision, "lod": None,
                              "cast_shadow": True},
                    "placement": {"id": pid, "asset": asset_id, "position_m": to_world(*local),
                                  "rotation_xyzw": yaw_quat(yaw), "scale": 1.0},
                    "meta": {"fictional": True, "note": note}})
    placement("shell", k["shell_asset"], "manual/warehouse/shell.glb", shell_mesh(), "mesh", k["shell"],
              (0.0, 0.0, 0.0), 0.0, "fictional two-room warehouse shell (G5); not a real floor plan")
    placement("door_panel", k["door_asset"], "manual/warehouse/door_panel.glb", door_mesh(), "box",
              k["door_placement"], DOOR_POS, 0.0, "interior door panel between rooms A and B")
    prop_mesh = {n: f() for n, f in PROPS.items()}
    counts = {}
    for name, lx, ly, lz, yaw in FURNITURE:
        n = counts.get(name, 0)
        counts[name] = n + 1
        placement(name, sid("manual", KEY, "asset", name), f"manual/warehouse/{name}.glb", prop_mesh[name], "box",
                  sid("manual", KEY, "placement", name, n), (lx, ly, lz), yaw, f"warehouse furniture ({name})")
    interior = {"id": k["interior"], "shell": k["shell"], "rooms": rooms(k), "portals": portals(k)}
    door = {"id": k["door"], "placement": k["door_placement"], "hinge_local_m": r6([0.0, 0.0, DOOR_W / 2]),
            "open_deg": 90.0, "portal": k["portal_door"], "open": False}
    out.append({"id": k["interior"], "kind": "manual", "feature_list": "interiors", "feature": interior,
                "meta": {"fictional": True, "note": "warehouse rooms A and B (G5)"}})
    out.append({"id": k["door"], "kind": "manual", "feature_list": "doors", "feature": door,
                "meta": {"fictional": True, "note": "interior door A<->B, closed by default"}})
    return out, files


def write(world_dir):
    world_dir = Path(world_dir)
    src = world_dir / "source"
    recs, files = additions()
    for rel, data in sorted(files.items()):
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    path = src / "overrides.json"
    ov = json.loads(path.read_text()) if path.exists() else {"version": 1}
    for key in ("locks", "deletions", "replacements", "additions"):
        ov.setdefault(key, [])
    mine = {r["id"] for r in recs}
    ov["additions"] = [a for a in ov["additions"] if a.get("id") not in mine] + recs
    path.write_text(json.dumps(ov, indent=1) + "\n")
    return recs


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--world", default=str(ROOT / "worlds/castlefield"))
    a = p.parse_args(argv)
    recs = write(a.world)
    print(json.dumps({"additions": len(recs), "ids": ids()}, indent=1))


if __name__ == "__main__":
    main()
