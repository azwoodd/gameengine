# SPDX-License-Identifier: GPL-3.0-or-later
"""Layered terrain weights and splat images (V1.3 ADR-024, brief §11). Pure Python (no bpy):
tests/test_terrain_layers.py.

Four layers, like the brief's example: grass (layer 1, takes whatever weight is left), soil, gravel, rock. A splat
image stores the weights of layers 2..4 in R, G, B; the engine blends the layers' library textures, each tiled in
world metres, so the texture coordinates of neighbouring tiles always agree.

Weights are a deterministic function of the world position only (slope and height from ALL the selected terrain
tiles together, distance to the nearest road surface), and the splat's texel centres sit exactly on the tile's
edges (the engine and the Blender preview both sample with that half-texel remap). Two tiles that share an edge
therefore store identical weights along it, so no seam appears between them.
"""
import math
import struct
import zlib

DEFAULT_LAYERS = ("grass", "soil", "gravel", "rock")
DEFAULT_RULES = {
    "rock_slope_deg": (32.0, 45.0),   # rock fades in between these slopes
    "soil_slope_deg": (16.0, 30.0),   # bare soil on banks
    "gravel_road_m": (0.5, 3.0),      # full gravel within 0.5 m of a road surface, none beyond 3 m
    "rock_above_m": None,             # optional: rock above this height (m, world frame), fading over 5 m
    "texel_m": 1.0,                   # splat spacing (adjusted so the tile holds a whole number of texels)
}
MIN_RES, MAX_RES = 8, 1024     # multiples of 4: block compression keeps them exact (no resampling)


def smoothstep(a, b, x):
    if b == a:
        return 1.0 if x >= b else 0.0
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def layer_weights(slope_deg, road_dist, height, rules=None):
    """(soil, gravel, rock) weights in [0, 1] with a sum <= 1; grass takes the remainder. Priority: rock, then
    gravel, then soil, each taking a share of what the previous ones left."""
    r = dict(DEFAULT_RULES, **(rules or {}))
    rock = smoothstep(*r["rock_slope_deg"], slope_deg)
    if r["rock_above_m"] is not None and height is not None:
        rock = max(rock, smoothstep(r["rock_above_m"], r["rock_above_m"] + 5.0, height))
    near, far = r["gravel_road_m"]
    gravel = 0.0 if road_dist is None else 1.0 - smoothstep(near, far, road_dist)
    soil = smoothstep(*r["soil_slope_deg"], slope_deg)
    g = gravel * (1.0 - rock)
    s = soil * (1.0 - rock - g)
    return max(s, 0.0), max(g, 0.0), rock


class _Grid:
    """Plan-view bucket index of triangles ((x, y, z) * 3)."""

    def __init__(self, triangles, cell):
        self.cell = cell
        self.tris = list(triangles)
        self.buckets = {}
        for k, t in enumerate(self.tris):
            xs = [p[0] for p in t]
            ys = [p[1] for p in t]
            for i in range(math.floor(min(xs) / cell), math.floor(max(xs) / cell) + 1):
                for j in range(math.floor(min(ys) / cell), math.floor(max(ys) / cell) + 1):
                    self.buckets.setdefault((i, j), []).append(k)

    def near(self, x, y, radius=0.0):
        c = self.cell
        seen = set()
        for i in range(math.floor((x - radius) / c), math.floor((x + radius) / c) + 1):
            for j in range(math.floor((y - radius) / c), math.floor((y + radius) / c) + 1):
                for k in self.buckets.get((i, j), ()):
                    if k not in seen:
                        seen.add(k)
                        yield self.tris[k]


def _barycentric(t, x, y):
    (ax, ay, _), (bx, by, _), (cx, cy, _) = t
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(d) < 1e-12:
        return None
    u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / d
    v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / d
    return u, v, 1.0 - u - v


class HeightField:
    """Terrain height at a plan position from triangles of every selected tile (so a shared edge gives one value)."""

    def __init__(self, triangles, cell=4.0):
        self.grid = _Grid(triangles, cell)

    def height(self, x, y):
        best = None
        for t in self.grid.near(x, y):
            b = _barycentric(t, x, y)
            if b is None or min(b) < -1e-7:
                continue
            z = b[0] * t[0][2] + b[1] * t[1][2] + b[2] * t[2][2]
            # Several triangles contain an edge/vertex point; on a shared edge they agree, elsewhere (overlaps,
            # bridges) take the highest so the result does not depend on the order the tiles were given in.
            best = z if best is None else max(best, z)
        return best

    def slope_deg(self, x, y, h=1.0):
        """Slope from central differences of the height field (one-sided where a neighbour is outside)."""
        z0 = self.height(x, y)
        if z0 is None:
            return 0.0, None
        grads = []
        for dx, dy in ((h, 0.0), (0.0, h)):
            zp = self.height(x + dx, y + dy)
            zm = self.height(x - dx, y - dy)
            if zp is not None and zm is not None:
                grads.append((zp - zm) / (2 * h))
            elif zp is not None:
                grads.append((zp - z0) / h)
            elif zm is not None:
                grads.append((z0 - zm) / h)
            else:
                grads.append(0.0)
        return math.degrees(math.atan(math.hypot(*grads))), z0


def _point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    t = 0.0 if ll <= 0 else min(max(((px - ax) * dx + (py - ay) * dy) / ll, 0.0), 1.0)
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


class RoadDistance:
    """Plan distance to the nearest road-surface triangle (0 inside), or None beyond `reach` metres."""

    def __init__(self, triangles, reach=3.0, cell=4.0):
        self.reach = reach
        self.grid = _Grid(triangles, cell)

    def __call__(self, x, y):
        best = None
        for t in self.grid.near(x, y, self.reach):
            b = _barycentric(t, x, y)
            if b is not None and min(b) >= -1e-9:
                return 0.0
            for a, c in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                d = _point_segment(x, y, a[0], a[1], c[0], c[1])
                if best is None or d < best:
                    best = d
        return best if best is not None and best <= self.reach else None


def tile_bounds(points, snap=1e-3):
    """Plan bounds (x0, y0, x1, y1) of a tile's world vertices, rounded to `snap` so float noise in two tiles'
    shared edge cannot move it."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    r = lambda v: round(v / snap) * snap  # noqa: E731
    return r(min(xs)), r(min(ys)), r(max(xs)), r(max(ys))


def resolution(bounds, texel_m=1.0):
    """(columns, rows): about texel_m apart, rounded UP to a multiple of 4 - the texture compiler would otherwise
    shrink a block-compressed texture to a multiple of 4 and resample it, moving the edge texels off the tile's
    edges (a visible seam). Equal tiles get equal grids."""
    x0, y0, x1, y1 = bounds

    def count(span):
        n = int(round(span / texel_m)) + 1
        return min(MAX_RES, max(MIN_RES, (n + 3) // 4 * 4))
    return count(x1 - x0), count(y1 - y0)


def sample_positions(bounds, size):
    """Texel centre positions: row 0 = north edge (image top), column 0 = west edge; edges/corners exactly on the
    tile bounds."""
    x0, y0, x1, y1 = bounds
    w, h = size
    xs = [x0 + (x1 - x0) * i / (w - 1) for i in range(w)]
    ys = [y1 - (y1 - y0) * j / (h - 1) for j in range(h)]
    return xs, ys


def splat(bounds, heights, roads=None, rules=None, size=None):
    """(width, height, rows): rows = list of bytes (RGB 8-bit, top row first). R/G/B = soil/gravel/rock."""
    r = dict(DEFAULT_RULES, **(rules or {}))
    size = size or resolution(bounds, r["texel_m"])
    xs, ys = sample_positions(bounds, size)
    rows = []
    for y in ys:
        row = bytearray()
        for x in xs:
            slope, z = heights.slope_deg(x, y)
            d = roads(x, y) if roads is not None else None
            s, g, k = layer_weights(slope, d, z, r)
            row += bytes((_byte(s), _byte(g), _byte(k)))
        rows.append(bytes(row))
    return size[0], size[1], rows


def _byte(v):
    return int(round(min(max(v, 0.0), 1.0) * 255))


def uv_for(bounds, x, y):
    """Blender UV (v up) of a world plan position in the splat: (0, 0) south-west corner, (1, 1) north-east."""
    x0, y0, x1, y1 = bounds
    return (x - x0) / (x1 - x0), (y - y0) / (y1 - y0)


def preview_mapping(size):
    """(scale, offset) applied to the splat UV in the Blender preview: the same half-texel remap as the engine."""
    w, h = size
    return ((w - 1) / w, (h - 1) / h), (0.5 / w, 0.5 / h)


def png_rgb(width, height, rows):
    """Minimal PNG writer (8-bit RGB, no interlace). Deterministic: same rows -> same bytes."""
    assert len(rows) == height and all(len(r) == 3 * width for r in rows)
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def coverage(rows):
    """Mean weight per layer (grass, soil, gravel, rock) for the report."""
    n = 0
    sums = [0.0, 0.0, 0.0]
    for row in rows:
        for k in range(0, len(row), 3):
            for c in range(3):
                sums[c] += row[k + c] / 255.0
            n += 1
    if not n:
        return (1.0, 0.0, 0.0, 0.0)
    s, g, r = (v / n for v in sums)
    return (max(0.0, 1.0 - s - g - r), s, g, r)
