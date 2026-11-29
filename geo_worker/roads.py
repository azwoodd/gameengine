"""Road centrelines, profiles, ribbons, pavements and bridge decks (authoring frame).

Everything that must agree across a chunk boundary is computed once per source segment from the
cache (split points, arc length, heights, offsets), then each chunk takes the runs it owns.
Widths / lanes / pavements not present in the source are explicit estimates (recorded per road).
"""
import math
from dataclasses import dataclass, field

import numpy as np

from common import split_polyline_on_grid, partition_by_chunk

# Class defaults (estimates).  width = carriageway (kerb to kerb) metres; lanes = total lanes.
CLASS_DEFAULTS = {
    "motorway": (11.0, 6), "trunk": (10.0, 4), "primary": (9.0, 2), "secondary": (8.0, 2),
    "tertiary": (7.0, 2), "residential": (6.0, 2), "unclassified": (6.0, 2), "living_street": (5.0, 1),
    "service": (4.0, 1), "pedestrian": (6.0, 0), "footway": (2.0, 0), "path": (1.8, 0),
    "cycleway": (2.0, 0), "steps": (2.0, 0), "track": (3.0, 1), "bridleway": (2.0, 0),
    "unknown": (4.0, 1),
}
# Small vertical offsets above the road profile so overlapping ribbons do not z-fight.
CLASS_OFFSET = {
    "motorway": 0.070, "trunk": 0.068, "primary": 0.066, "secondary": 0.064, "tertiary": 0.062,
    "residential": 0.060, "unclassified": 0.058, "living_street": 0.056, "service": 0.054,
    "pedestrian": 0.052, "cycleway": 0.050, "footway": 0.048, "steps": 0.047, "path": 0.046,
    "track": 0.045, "bridleway": 0.045, "unknown": 0.044,
}
VEHICLE = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential", "unclassified",
           "living_street", "service", "track", "unknown"}
URBAN_PAVEMENT = {"trunk", "primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}
PAVEMENT_W = 2.0     # estimated pavement width each side
KERB_H = 0.12        # kerb / raised pavement height
FALLOFF = 6.0        # terrain blending distance beyond the flattened cross-section (<= buffer 25 m)
DECK_T = 0.6
PARAPET_H = 1.0
PARAPET_T = 0.3
PIER_SPACING = 20.0
COMPLEX_SPAN = 30.0

SURFACE_MAT = {"paving_stones": "pavement", "sett": "cobble", "cobblestone": "cobble", "unhewn_cobblestone": "cobble",
               "concrete": "concrete", "unpaved": "soil", "dirt": "soil", "gravel": "soil", "ground": "soil",
               "metal": "metal", "wood": "wood", "paved": None, "asphalt": "asphalt"}


@dataclass
class RoadPiece:
    sid: str                      # stable source id: "<overture segment id>#<piece index>"
    segment: object               # sources.Feature
    subtype: str
    cls: str
    name: str | None
    mode: str                     # ground | elevated | underground
    level: int
    width: float
    width_estimated: bool
    lanes: int
    lanes_estimated: bool
    oneway: bool
    material: str
    sidewalk: bool                # mapped sidewalk footway (raised, kerbed)
    pavement: tuple = (False, False)   # generated pavement (left, right)
    verts: list = field(default_factory=list)
    xy: np.ndarray = None
    s: np.ndarray = None
    z: np.ndarray = None          # road surface profile (before class offset)
    nrm: np.ndarray = None        # unit left normal per vertex
    z_method: str = ""
    flags: dict = field(default_factory=dict)

    @property
    def offset(self):
        return CLASS_OFFSET.get(self.cls, 0.044) + (0.0 if self.mode == "ground" else 0.0)

    @property
    def half(self):
        return self.width / 2

    def footprint_half(self):
        """Half width of the terrain area flattened to the profile."""
        side = PAVEMENT_W if any(self.pavement) else 0.0
        return self.half + side + 0.5


def _rule_at(rules, key, frac=0.5):
    for r in rules or []:
        b = r.get("between")
        if b is None or b[0] <= frac <= b[1]:
            return r.get(key)
    return None


def _breaks(props):
    fr = {0.0, 1.0}
    for name in ("road_flags", "rail_flags", "level_rules"):
        for r in props.get(name) or []:
            if r.get("between"):
                fr.update(float(v) for v in r["between"])
    return sorted(f for f in fr if 0.0 <= f <= 1.0)


def _flags_at(props, frac):
    out = set()
    for name in ("road_flags", "rail_flags"):
        for r in props.get(name) or []:
            b = r.get("between")
            if b is None or b[0] <= frac <= b[1]:
                out.update(r.get("values") or [])
    return out


def _cut(points, f0, f1):
    """Sub-polyline between length fractions f0 < f1 (planar)."""
    p = np.asarray(points, dtype=np.float64)
    seg = np.hypot(*(p[1:] - p[:-1]).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    a, b = f0 * total, f1 * total

    def at(d):
        k = min(max(int(np.searchsorted(cum, d, side="right") - 1), 0), len(seg) - 1)
        t = 0.0 if seg[k] == 0 else (d - cum[k]) / seg[k]
        return p[k] + (p[k + 1] - p[k]) * t
    out = [at(a)] if f0 > 0 else [p[0]]
    for k in range(1, len(p) - 1):
        if a < cum[k] < b:
            out.append(p[k])
    out.append(at(b) if f1 < 1 else p[-1])
    return np.array(out)


def _oneway(props):
    for r in props.get("access_restrictions") or []:
        w = r.get("when") or {}
        if r.get("access_type") == "denied" and w.get("heading") in ("backward", "forward") and \
                not w.get("mode") and not w.get("using") and not w.get("vehicle") and r.get("between") is None:
            return True
    return False


def build_pieces(src, chunk_m):
    """Split every road/rail segment into homogeneous pieces (bridge/tunnel/level) with profiles."""
    pieces = []
    for f in src.of("segment"):
        p = f.props
        subtype = p.get("subtype")
        if subtype not in ("road", "rail") or f.geom.geom_type != "LineString":
            continue
        coords = np.asarray(f.geom.coords)[:, :2]
        if len(coords) < 2 or f.geom.length < 0.05:
            continue
        br = _breaks(p)
        for k in range(len(br) - 1):
            f0, f1 = br[k], br[k + 1]
            if f1 - f0 < 1e-9:
                continue
            mid = (f0 + f1) / 2
            fl = _flags_at(p, mid)
            level = _rule_at(p.get("level_rules"), "value", mid) or 0
            if "is_tunnel" in fl or level < 0:
                mode = "underground"
            elif "is_bridge" in fl or level > 0:
                mode = "elevated"
            else:
                mode = "ground"
            if subtype == "rail" and mode != "elevated":
                continue   # ground-level rail is not generated in V1 (recorded in the chunk report)
            pts = _cut(coords, f0, f1)
            keep = np.concatenate([[True], np.hypot(*(pts[1:] - pts[:-1]).T) > 1e-6])
            pts = pts[keep]
            if len(pts) < 2:
                continue
            if np.hypot(*(pts[-1] - pts[0])) < 1e-6 and len(pts) < 3:
                continue
            cls = p.get("class") or "unknown"
            if subtype == "rail":
                cls_key = "rail"
                width, lanes = 9.0 if cls == "standard_gauge" else 7.0, 0
                west = lest = True
            else:
                cls_key = cls
                dw, dl = CLASS_DEFAULTS.get(cls, CLASS_DEFAULTS["unknown"])
                wv = _rule_at(p.get("width_rules"), "value", mid)
                width, west = (float(wv), False) if wv else (dw, True)
                lanes, lest = dl, True
            surf = _rule_at(p.get("road_surface"), "value", mid)
            if subtype == "rail":
                mat = "stone"
            elif surf in SURFACE_MAT and SURFACE_MAT[surf]:
                mat = SURFACE_MAT[surf]
            else:
                mat = "asphalt" if cls in VEHICLE else "pavement"
            oneway = _oneway(p)
            if oneway and lanes > 1 and lest:
                lanes = max(1, lanes // 2)
            name = (p.get("names") or {}).get("primary")
            piece = RoadPiece(sid=f"{f.id}#{k}", segment=f, subtype=subtype, cls=cls_key, name=name, mode=mode,
                              level=int(level), width=width, width_estimated=west, lanes=lanes,
                              lanes_estimated=lest, oneway=oneway, material=mat,
                              sidewalk=(p.get("subclass") == "sidewalk"))
            piece.flags = {"source_flags": sorted(fl), "fraction": [round(f0, 9), round(f1, 9)]}
            piece.verts = split_polyline_on_grid(pts, chunk_m, max_step=2.0)
            piece.xy = np.array([[v[0], v[1]] for v in piece.verts])
            piece.s = np.array([v[2] for v in piece.verts])
            piece._src_pts = pts
            pieces.append(piece)
    pieces.sort(key=lambda r: r.sid)
    _decide_pavements(pieces)
    _normals(pieces)
    _profiles(src, pieces)
    return pieces


def _normals(pieces):
    for r in pieces:
        pts = r._src_pts
        d = pts[1:] - pts[:-1]
        ln = np.hypot(d[:, 0], d[:, 1])
        ln[ln == 0] = 1
        left = np.stack([-d[:, 1] / ln, d[:, 0] / ln], axis=1)
        nrm = []
        last = len(r.verts) - 1
        for i, v in enumerate(r.verts):
            k = v[3]
            if v[4] == "orig" and 0 < i < last and k + 1 < len(left):
                n = left[k] + left[k + 1]
                ln_ = math.hypot(*n)
                n = n / ln_ if ln_ > 1e-9 else left[k]
                cosv = float(np.dot(n, left[k]))
                nrm.append(n / max(cosv, 0.5))
            else:
                nrm.append(left[k])
        r.nrm = np.array(nrm)


def _decide_pavements(pieces):
    import shapely
    side_walks = [r for r in pieces if r.sidewalk and r.mode == "ground"]
    lines = shapely.union_all([shapely.LineString(r.xy) for r in side_walks]) if side_walks else None
    for r in pieces:
        if r.mode != "ground" or r.subtype != "road" or r.cls not in URBAN_PAVEMENT:
            continue
        pts = r._src_pts
        line = shapely.LineString(pts)
        sides = []
        for sign in (1, -1):
            hit = 0
            for frac in (0.25, 0.5, 0.75):
                a = line.interpolate(frac, normalized=True)
                b = line.interpolate(min(frac + 0.01, 1.0), normalized=True)
                dx, dy = b.x - a.x, b.y - a.y
                ln = math.hypot(dx, dy) or 1
                q = shapely.Point(a.x - sign * dy / ln * (r.half + 1.5), a.y + sign * dx / ln * (r.half + 1.5))
                if lines is not None and lines.distance(q) < 2.5:
                    hit += 1
            sides.append(hit < 2)
        r.pavement = (sides[0], sides[1])


def endpoint_height(dtm, x, y):
    """Junction height at a point: median of a 5 x 5 m DTM stencil (function of the point only)."""
    o = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    gx, gy = np.meshgrid(x + o, y + o)
    v = dtm.bilinear(gx.ravel(), gy.ravel())
    v = v[np.isfinite(v)]
    return float(np.median(v)) if len(v) else 0.0


def _smooth(s, z, half_window):
    out = np.empty_like(z)
    for i in range(len(z)):
        m = np.abs(s - s[i]) <= half_window
        out[i] = z[m].mean()
    return out


def _profiles(src, pieces):
    dtm, dsm = src.dtm, src.dsm
    ground_ends = set()
    for r in pieces:
        if r.mode == "ground":
            for v in (r.verts[0], r.verts[-1]):
                ground_ends.add((round(v[0], 2), round(v[1], 2)))
    for r in pieces:
        xs, ys, s = r.xy[:, 0], r.xy[:, 1], r.s
        L = s[-1] if s[-1] > 0 else 1.0
        g = dtm.bilinear(xs, ys)
        if not np.isfinite(g).all():
            g = np.where(np.isfinite(g), g, np.nanmedian(g) if np.isfinite(g).any() else 0.0)
            r.flags["dtm_gaps"] = True
        e0 = endpoint_height(dtm, xs[0], ys[0])
        e1 = endpoint_height(dtm, xs[-1], ys[-1])
        if r.mode == "ground":
            base = _smooth(s, g, 6.0)
            z = base + (e0 - base[0]) * (1 - s / L) + (e1 - base[-1]) * (s / L)
            r.z_method = "dtm_smoothed_12m"
        elif r.mode == "elevated":
            touches0 = (round(xs[0], 2), round(ys[0], 2)) in ground_ends
            touches1 = (round(xs[-1], 2), round(ys[-1], 2)) in ground_ends
            if dsm is not None:
                d = dsm.bilinear(xs, ys)
                d = np.where(np.isfinite(d), d, g)
                med = np.array([np.median(d[max(0, i - 3):i + 4]) for i in range(len(d))])
                base = _smooth(s, med, 4.0)
                base = np.maximum(base, g + 0.3)
                a0 = e0 if touches0 else base[0]
                a1 = e1 if touches1 else base[-1]
                z = base + (a0 - base[0]) * (1 - s / L) + (a1 - base[-1]) * (s / L)
                r.z_method = "dsm_deck_median_smoothed"
            else:
                z = e0 + (e1 - e0) * s / L
                r.z_method = "linear_between_ends_no_dsm"
            r.flags["deck_span_m"] = round(float(L), 2)
            if L > COMPLEX_SPAN or r.subtype == "rail":
                r.flags["manual_review"] = "complex bridge/viaduct: simplified deck, verify soffit, piers and arches"
        else:
            z = e0 + (e1 - e0) * s / L
            r.z_method = "linear_between_portals_estimated"
        r.z = z


def terrain_influence(pieces, bounds_xy, pad=None):
    """Ground pieces whose flattened corridor (plus falloff) can touch an axis-aligned box."""
    out = []
    for r in pieces:
        if r.mode != "ground":
            continue
        reach = r.footprint_half() + FALLOFF + 0.01
        mn = r.xy.min(axis=0) - reach
        mx = r.xy.max(axis=0) + reach
        if mn[0] <= bounds_xy[2] and mx[0] >= bounds_xy[0] and mn[1] <= bounds_xy[3] and mx[1] >= bounds_xy[1]:
            out.append(r)
    return out


def flatten(pieces, x, y, base):
    """Blend terrain heights towards road profiles (order-independent: strongest weight wins)."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    best_w = np.zeros_like(x)
    best_z = np.zeros_like(x)
    for r in pieces:
        a = r.xy[:-1]
        b = r.xy[1:]
        za = r.z[:-1]
        zb = r.z[1:]
        ab = b - a
        l2 = (ab ** 2).sum(axis=1)
        l2[l2 == 0] = 1e-12
        px = x[:, None] - a[None, :, 0]
        py = y[:, None] - a[None, :, 1]
        t = np.clip((px * ab[None, :, 0] + py * ab[None, :, 1]) / l2[None, :], 0.0, 1.0)
        dx = px - t * ab[None, :, 0]
        dy = py - t * ab[None, :, 1]
        d2 = dx * dx + dy * dy
        k = np.argmin(d2, axis=1)
        rows = np.arange(len(x))
        d = np.sqrt(d2[rows, k])
        zr = za[k] + (zb[k] - za[k]) * t[rows, k]
        core = r.footprint_half()
        w = 1.0 - np.clip((d - core) / FALLOFF, 0.0, 1.0)
        w = w * w * (3 - 2 * w)
        take = w > best_w
        best_w = np.where(take, w, best_w)
        best_z = np.where(take, zr, best_z)
    return base + (best_z - base) * best_w, best_w


def runs_in_chunk(piece, chunk, chunk_m):
    return [idx for c, idx in partition_by_chunk(piece.verts, chunk_m) if c == tuple(chunk)]


def ribbon_mesh(mb, r, idx):
    """Carriageway (+ kerbs / pavements) for vertex run `idx` of a ground piece."""
    xy = r.xy[idx]
    nrm = r.nrm[idx]
    s = r.s[idx]
    z = r.z[idx] + r.offset
    h = r.half
    n = len(idx)
    left = xy + nrm * h
    right = xy - nrm * h
    raise_ = KERB_H if r.sidewalk else 0.0
    top = z + raise_
    pos = np.concatenate([np.column_stack([left, top]), np.column_stack([right, top])])
    nor = np.tile([0.0, 0.0, 1.0], (2 * n, 1))
    uv = np.concatenate([np.column_stack([np.full(n, -h), s]), np.column_stack([np.full(n, h), s])])
    tri = []
    for i in range(n - 1):
        a, b, c, d = i, i + 1, n + i + 1, n + i
        tri += [a, d, c, a, c, b]   # CCW seen from above: left edge -> right edge
    mb.add(r.material, pos, nor, uv, tri)
    if r.sidewalk:
        _kerb(mb, left, z - 0.05, top, s, outward=+1, nrm=nrm)
        _kerb(mb, right, z - 0.05, top, s, outward=-1, nrm=nrm)
    for side, sign in ((0, 1), (1, -1)):
        if not r.pavement[side]:
            continue
        inner = xy + sign * nrm * h
        outer = xy + sign * nrm * (h + PAVEMENT_W)
        ptop = z + KERB_H + 0.004
        _kerb(mb, inner, z, ptop, s, outward=-sign, nrm=nrm)  # kerb face looks at the carriageway
        a_ = np.column_stack([inner, ptop])
        b_ = np.column_stack([outer, ptop])
        pos = np.concatenate([a_, b_])
        uv = np.concatenate([np.column_stack([np.full(n, 0.0), s]), np.column_stack([np.full(n, PAVEMENT_W), s])])
        tri = []
        for i in range(n - 1):
            a, b, c, d = i, i + 1, n + i + 1, n + i
            tri += ([a, b, c, a, c, d] if sign > 0 else [a, d, c, a, c, b])
        mb.add("pavement", pos, np.tile([0.0, 0.0, 1.0], (2 * n, 1)), uv, tri)
        _kerb(mb, outer, z - 0.1, ptop, s, outward=sign, nrm=nrm)


def _kerb(mb, edge, z0, z1, s, outward, nrm):
    """Vertical strip along an edge polyline from z0 to z1, facing `outward` * left normal."""
    for i in range(len(edge) - 1):
        p0, p1 = edge[i], edge[i + 1]
        d = p1 - p0
        right = np.array([d[1], -d[0]])
        want = outward * (nrm[i] + nrm[i + 1])
        if float(np.dot(right, want)) >= 0:
            mb.wall("concrete", p0, p1, float(min(z0[i], z0[i + 1])), float(max(z1[i], z1[i + 1])), u0=float(s[i]))
        else:
            mb.wall("concrete", p1, p0, float(min(z0[i], z0[i + 1])), float(max(z1[i], z1[i + 1])), u0=float(s[i]))


def deck_mesh(mb, r, idx, src, obstacles):
    """Simple bridge deck: slab, parapets and paired columns that leave the space below walkable."""
    xy = r.xy[idx]
    nrm = r.nrm[idx]
    s = r.s[idx]
    ztop = r.z[idx] + r.offset
    h = r.half
    n = len(idx)
    left = xy + nrm * h
    right = xy - nrm * h
    top_mat = "stone" if r.subtype == "rail" else ("wood" if r.cls in ("footway", "path", "cycleway", "steps")
                                                   else r.material)
    side_mat = "metal" if top_mat == "wood" else "stone"
    pos = np.concatenate([np.column_stack([left, ztop]), np.column_stack([right, ztop])])
    uv = np.concatenate([np.column_stack([np.full(n, -h), s]), np.column_stack([np.full(n, h), s])])
    tri, tri_b = [], []
    for i in range(n - 1):
        a, b, c, d = i, i + 1, n + i + 1, n + i
        tri += [a, d, c, a, c, b]
        tri_b += [a, b, c, a, c, d]
    mb.add(top_mat, pos, np.tile([0.0, 0.0, 1.0], (2 * n, 1)), uv, tri)
    zb = ztop - DECK_T
    posb = np.concatenate([np.column_stack([left, zb]), np.column_stack([right, zb])])
    mb.add(side_mat, posb, np.tile([0.0, 0.0, -1.0], (2 * n, 1)), uv, tri_b)
    for i in range(n - 1):
        mb.wall(side_mat, left[i + 1], left[i], float(min(zb[i], zb[i + 1])), float(max(ztop[i], ztop[i + 1]) + PARAPET_H),
                u0=float(s[i]))
        mb.wall(side_mat, right[i], right[i + 1], float(min(zb[i], zb[i + 1])), float(max(ztop[i], ztop[i + 1]) + PARAPET_H),
                u0=float(s[i]))
        inl = left[i:i + 2] - nrm[i:i + 2] * PARAPET_T
        inr = right[i:i + 2] + nrm[i:i + 2] * PARAPET_T
        zt = float(max(ztop[i], ztop[i + 1]))
        mb.wall(side_mat, inl[0], inl[1], zt, zt + PARAPET_H, u0=float(s[i]))
        mb.wall(side_mat, inr[1], inr[0], zt, zt + PARAPET_H, u0=float(s[i]))
        mb.quad(side_mat, [*left[i], zt + PARAPET_H], [*inl[0], zt + PARAPET_H], [*inl[1], zt + PARAPET_H],
                [*left[i + 1], zt + PARAPET_H])
        mb.quad(side_mat, [*right[i], zt + PARAPET_H], [*right[i + 1], zt + PARAPET_H], [*inr[1], zt + PARAPET_H],
                [*inr[0], zt + PARAPET_H])
    piers = []
    if r.s[-1] > COMPLEX_SPAN:
        import shapely
        first = math.ceil(s[0] / PIER_SPACING) * PIER_SPACING
        q = first
        while q < s[-1] - 5.0:
            if q > 5.0 and (q < s[-1]):
                i = int(np.searchsorted(s, q, side="right") - 1)
                i = min(max(i, 0), n - 2)
                t = (q - s[i]) / (s[i + 1] - s[i]) if s[i + 1] > s[i] else 0
                c = xy[i] + (xy[i + 1] - xy[i]) * t
                nn = nrm[i]
                zt = ztop[i] + (ztop[i + 1] - ztop[i]) * t - DECK_T
                for sign in (1, -1):
                    pc = c + sign * nn * (h - 0.6)
                    if obstacles is not None and obstacles.distance(shapely.Point(*pc)) < 0.6:
                        continue
                    g = src.dtm.bilinear([pc[0]], [pc[1]])[0]
                    g = float(g) if np.isfinite(g) else float(zt - 5)
                    if zt - g < 1.0:
                        continue
                    _column(mb, pc, 0.4, g - 0.5, float(zt), "stone")
                    piers.append([round(float(pc[0]), 3), round(float(pc[1]), 3)])
            q += PIER_SPACING
    return piers


def _column(mb, c, half, z0, z1, mat):
    x, y = c
    pts = [(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)]
    u = 0.0
    for k in range(4):
        u = mb.wall(mat, pts[k], pts[(k + 1) % 4], z0, z1, u0=u)
