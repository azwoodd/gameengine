# SPDX-License-Identifier: GPL-3.0-or-later
"""Procedural building shells (V1.2) for imported OSM footprints: storeys, window bays with recessed glass,
a door, and flat / gabled / hipped / pyramidal roofs. Pure Python (no bpy): tests/test_buildings.py.

Authoring frame: +X east, +Y north, +Z up, metres; the footprint is counter-clockwise in plan at z = 0.
Output is one mesh with material slots WALL (0), ROOF (1), GLASS (2), DOOR (3): every face is wound to face
out of the building (walls) or up (roofs), so no normal recalculation is needed. The result is an editable
starting point - model the real building over it.
"""
import math

WALL, ROOF, GLASS, DOOR, LIT = range(5)  # LIT: a window glowing at night (emissive library material, V1.2)
DEFAULTS = {"storey": 3.0, "bay": 3.2, "window_w": 1.3, "window_h": 1.6, "sill": 0.9, "depth": 0.15,
            "door_w": 1.1, "door_h": 2.2, "pitch_deg": 35.0, "uv_m": 2.0, "max_roof_m": 6.0}
# Facade styles (V1.2): window layout per building use. "shop" adds a glazed ground floor (shopfront).
STYLES = {
    "residential": {},
    "office": {"bay": 3.0, "window_w": 2.3, "window_h": 2.0, "sill": 0.6, "storey": 3.5},
    "industrial": {"bay": 6.0, "window_w": 3.0, "window_h": 1.2, "sill": 2.4, "storey": 5.0},
    "civic": {"bay": 4.0, "window_w": 1.5, "window_h": 2.6, "sill": 1.0, "storey": 4.0},
}
SHOPFRONT = {"window_w": 2.7, "window_h": 2.6, "sill": 0.35}


def style_for(tags_kind, shop=False, levels=None):
    """Facade style for an OSM building: (style name, shopfront?)."""
    k = (tags_kind or "").lower()
    if k in ("office", "commercial") and (levels or 0) >= 4:
        style = "office"
    elif k in ("industrial", "warehouse", "factory", "manufacture", "hangar", "storage_tank", "barn"):
        style = "industrial"
    elif k in ("church", "cathedral", "chapel", "civic", "public", "government", "school", "university", "hospital",
               "train_station", "museum", "college"):
        style = "civic"
    else:
        style = "residential"
    front = shop or k in ("retail", "shop", "supermarket", "kiosk") or (k == "commercial" and (levels or 0) < 4)
    return style, front and style != "industrial"


def wall_material(tags_kind, material_tag=None, seed=0):
    """Starter-library wall material: building:material when given, else by use with variation."""
    m = (material_tag or "").lower()
    direct = {"brick": "brick", "stone": "stone", "sandstone": "sandstone", "concrete": "concrete", "plaster": "concrete",
              "cement_block": "concrete", "wood": "wood", "timber_framing": "wood", "metal": "metal", "glass": "glass"}
    if m in direct:
        return direct[m]
    style, _ = style_for(tags_kind)
    choices = {"residential": ["brick", "brick", "brick", "sandstone", "concrete"], "office": ["concrete", "sandstone", "concrete"],
               "industrial": ["brick", "metal", "concrete"], "civic": ["stone", "sandstone", "brick"]}[style]
    return choices[seed % len(choices)]
ROOF_SHAPES = ("flat", "gabled", "hipped", "pyramidal")


def _area2(ring):
    return sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring)))


def _convex(ring):
    n = len(ring)
    for i in range(n):
        a, b, c = ring[i - 1], ring[i], ring[(i + 1) % n]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) < -1e-9:
            return False
    return True


def _rectangular(ring, tol_deg=12.0):
    """4 corners with every angle within tol of 90 degrees."""
    if len(ring) != 4:
        return False
    for i in range(4):
        a, b, c = ring[i - 1], ring[i], ring[(i + 1) % 4]
        u = (a[0] - b[0], a[1] - b[1])
        v = (c[0] - b[0], c[1] - b[1])
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-6 or lv < 1e-6:
            return False
        cos = (u[0] * v[0] + u[1] * v[1]) / (lu * lv)
        if abs(cos) > math.sin(math.radians(tol_deg)):
            return False
    return True


def roof_plan(ring, shape, height, roof_height=None, params=None):
    """Choose the roof actually built and its height. Pitched shapes need a (near) rectangle (gabled, hipped)
    or a convex footprint (pyramidal); otherwise the roof is flat. Returns (shape, roof height, eaves)."""
    p = dict(DEFAULTS, **(params or {}))
    shape = shape if shape in ROOF_SHAPES else "flat"
    if shape in ("gabled", "hipped") and not _rectangular(ring):
        shape = "pyramidal" if _convex(ring) else "flat"
    if shape == "pyramidal" and not _convex(ring):
        shape = "flat"
    if shape == "flat":
        return "flat", 0.0, height
    if shape == "pyramidal":
        cx = sum(q[0] for q in ring) / len(ring)
        cy = sum(q[1] for q in ring) / len(ring)
        span = min(math.hypot(q[0] - cx, q[1] - cy) for q in ring)
    else:
        sides = [math.dist(ring[i], ring[(i + 1) % 4]) for i in range(4)]
        span = min(sides) / 2
    rh = roof_height if roof_height and roof_height > 0 else span * math.tan(math.radians(p["pitch_deg"]))
    rh = min(rh, p["max_roof_m"], height * 0.5)
    return shape, rh, height - rh


def building(ring, height, levels=None, roof="flat", roof_height=None, windows=True, door=True, params=None,
             style="residential", shopfront=False, lit_fraction=0.0, seed=0, ground_floor_m=None):
    """Building shell for a counter-clockwise footprint ring [(x, y)] at z = 0. height: total height incl. roof
    (OSM 'height'); levels: storeys (OSM building:levels) or None to derive from the storey height.
    Returns {"verts": [(x, y, z)], "faces": [(i, ...)], "materials": [slot], "uvs": [[(u, v)] per face corner],
    "roof": shape built, "eaves": eaves height, "storeys": n}. ground_floor_m (V1.3): height of the ground storey
    (shopfronts, raised ground floors); the upper storeys share the rest. None = equal storeys (V1.2 output)."""
    p = dict(DEFAULTS, **STYLES.get(style, {}), **(params or {}))
    ring = [tuple(q[:2]) for q in ring]
    if len(ring) < 3:
        raise ValueError("a footprint needs at least 3 corners")
    if _area2(ring) < 0:
        ring = ring[::-1]
    shape, rh, eaves = roof_plan(ring, roof, height, roof_height, p)
    storeys = int(levels) if levels and levels >= 1 else max(1, int(round(eaves / p["storey"])))
    storeys = max(1, min(storeys, 200))
    fh = eaves / storeys
    # V1.3: storey boundaries; with ground_floor_m the ground storey has its own height (V1.2: all equal).
    bounds_z = [f * fh for f in range(storeys + 1)]
    if ground_floor_m and storeys > 1:
        gf = min(max(float(ground_floor_m), 2.2), eaves - 2.2 * (storeys - 1))
        if gf >= 2.2:
            upper = (eaves - gf) / (storeys - 1)
            bounds_z = [0.0] + [gf + upper * f for f in range(storeys)]
    verts, faces, mats, uvs = [], [], [], []
    s_off = 0.0  # running distance along the perimeter (continuous wall UVs)

    def quad(points, mat, uv):
        base = len(verts)
        verts.extend(points)
        faces.append(tuple(range(base, base + len(points))))
        mats.append(mat)
        uvs.append(uv)

    n_edges = len(ring)
    lengths = [math.dist(ring[i], ring[(i + 1) % n_edges]) for i in range(n_edges)]
    door_edge = max(range(n_edges), key=lambda i: lengths[i]) if door else -1
    for i in range(n_edges):
        a, b = ring[i], ring[(i + 1) % n_edges]
        L = lengths[i]
        if L < 1e-6:
            continue
        t = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        n = (t[1], -t[0])  # outward for a counter-clockwise ring

        def P(s, z, inset=0.0):
            return (a[0] + t[0] * s - n[0] * inset, a[1] + t[1] * s - n[1] * inset, z)

        def wall(s0, s1, z0, z1, inset=0.0, mat=WALL):
            if s1 - s0 < 1e-6 or z1 - z0 < 1e-6:
                return
            uv = [((s_off + s0) / p["uv_m"], z0 / p["uv_m"]), ((s_off + s1) / p["uv_m"], z0 / p["uv_m"]),
                  ((s_off + s1) / p["uv_m"], z1 / p["uv_m"]), ((s_off + s0) / p["uv_m"], z1 / p["uv_m"])]
            if mat != WALL:
                uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
            quad([P(s0, z0, inset), P(s1, z0, inset), P(s1, z1, inset), P(s0, z1, inset)], mat, uv)

        def opening(s0, s1, z0, z1, mat):
            d = p["depth"]
            wu = lambda s, z: ((s_off + s) / p["uv_m"], z / p["uv_m"])  # noqa: E731
            quad([P(s0, z0), P(s0, z0, d), P(s0, z1, d), P(s0, z1)], WALL,
                 [wu(s0, z0), wu(s0 + d, z0), wu(s0 + d, z1), wu(s0, z1)])            # left reveal (faces +t)
            quad([P(s1, z0), P(s1, z1), P(s1, z1, d), P(s1, z0, d)], WALL,
                 [wu(s1, z0), wu(s1, z1), wu(s1 - d, z1), wu(s1 - d, z0)])            # right reveal (faces -t)
            if z0 > 1e-6:
                quad([P(s0, z0), P(s1, z0), P(s1, z0, d), P(s0, z0, d)], WALL,
                     [wu(s0, z0), wu(s1, z0), wu(s1, z0 + d), wu(s0, z0 + d)])        # sill (faces up)
            quad([P(s0, z1), P(s0, z1, d), P(s1, z1, d), P(s1, z1)], WALL,
                 [wu(s0, z1), wu(s0, z1 - d), wu(s1, z1 - d), wu(s1, z1)])            # head (faces down)
            wall(s0, s1, z0, z1, inset=d, mat=mat)                                    # pane / door at the back

        bays = int(L // p["bay"]) if windows else 0
        win_w = min(p["window_w"], p["bay"] - 0.6)
        if bays < 1 or fh < 2.2:
            wall(0.0, L, 0.0, eaves)
        else:
            margin = (L - bays * p["bay"]) / 2
            centres = [margin + p["bay"] * (k + 0.5) for k in range(bays)]
            door_bay = bays // 2 if i == door_edge else -1
            for f in range(storeys):
                z0 = bounds_z[f]
                z1 = bounds_z[f + 1]
                fh_f = z1 - z0
                edges_s = [0.0]
                cols = []
                shop = shopfront and f == 0
                for k, c in enumerate(centres):
                    is_door = f == 0 and k == door_bay
                    w = p["door_w"] if is_door else (min(SHOPFRONT["window_w"], p["bay"] - 0.4) if shop else win_w)
                    s0, s1 = c - w / 2, c + w / 2
                    if is_door:
                        oz0, oz1 = z0, z0 + min(p["door_h"], fh_f - 0.3)
                    elif shop:
                        oz0 = z0 + SHOPFRONT["sill"]
                        oz1 = min(oz0 + SHOPFRONT["window_h"], z1 - 0.3)
                    else:
                        oz0 = z0 + min(p["sill"], fh_f * 0.3)
                        oz1 = min(oz0 + p["window_h"], z1 - 0.4)
                    mat = DOOR if is_door else GLASS
                    if mat == GLASS and lit_fraction > 0:  # deterministic per window: same building, same lights
                        h = (seed * 73856093 ^ (i + 1) * 19349663 ^ (f + 1) * 83492791 ^ (k + 1) * 2654435761) & 0xFFFFFFFF
                        if (h % 1000) / 1000.0 < lit_fraction:
                            mat = LIT
                    cols.append((s0, s1, oz0, oz1, mat))
                    edges_s.append(s0)
                    edges_s.append(s1)
                edges_s.append(L)
                for k in range(0, len(edges_s), 2):  # piers between the openings, full storey height
                    wall(edges_s[k], edges_s[k + 1], z0, z1)
                for s0, s1, oz0, oz1, mat in cols:
                    wall(s0, s1, z0, oz0)   # below the sill
                    wall(s0, s1, oz1, z1)   # above the head
                    opening(s0, s1, oz0, oz1, mat)
        s_off += L

    # ---- roof ----
    def roof_uv(pts):
        return [(q[0] / p["uv_m"], q[1] / p["uv_m"]) for q in pts]

    def poly(points, mat):
        quad(list(points), mat, roof_uv(points) if mat == ROOF else
             [((q[0] + q[1]) / p["uv_m"], q[2] / p["uv_m"]) for q in points])

    top = [(q[0], q[1], eaves) for q in ring]
    if shape == "flat":
        poly(top, ROOF)
    elif shape == "pyramidal":
        cx = sum(q[0] for q in ring) / len(ring)
        cy = sum(q[1] for q in ring) / len(ring)
        apex = (cx, cy, eaves + rh)
        for k in range(len(top)):
            poly([top[k], top[(k + 1) % len(top)], apex], ROOF)
    else:
        sides = [math.dist(top[k][:2], top[(k + 1) % 4][:2]) for k in range(4)]
        k0 = 0 if sides[0] + sides[2] >= sides[1] + sides[3] else 1   # long sides: k0 and k0 + 2
        A, B, C, D = (top[(k0 + j) % 4] for j in range(4))            # AB and CD are the long sides
        mid_da = ((D[0] + A[0]) / 2, (D[1] + A[1]) / 2, eaves + rh)
        mid_bc = ((B[0] + C[0]) / 2, (B[1] + C[1]) / 2, eaves + rh)
        if shape == "gabled":
            r1, r2 = mid_da, mid_bc
            poly([A, B, r2, r1], ROOF)
            poly([C, D, r1, r2], ROOF)
            poly([B, C, r2], WALL)   # gable ends: wall
            poly([D, A, r1], WALL)
        else:  # hipped: the ridge is inset by half the short side at each end
            half = math.dist(A[:2], D[:2]) / 2
            length = math.dist(mid_da[:2], mid_bc[:2])
            inset = min(half, length / 2 - 1e-3)
            ux, uy = (mid_bc[0] - mid_da[0]) / length, (mid_bc[1] - mid_da[1]) / length
            r1 = (mid_da[0] + ux * inset, mid_da[1] + uy * inset, eaves + rh)
            r2 = (mid_bc[0] - ux * inset, mid_bc[1] - uy * inset, eaves + rh)
            poly([A, B, r2, r1], ROOF)
            poly([C, D, r1, r2], ROOF)
            poly([B, C, r2], ROOF)
            poly([D, A, r1], ROOF)
    return {"verts": verts, "faces": faces, "materials": mats, "uvs": uvs, "roof": shape, "eaves": eaves,
            "storeys": storeys}
