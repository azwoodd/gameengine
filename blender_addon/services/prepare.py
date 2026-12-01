# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare Imported Asset (V1.3, brief §12.6 / §13): decisions for a whole imported hierarchy. Pure Python (no bpy),
so the rules are unit-tested; operators/prepare.py applies them in Blender.

The flow the brief asks for: import -> inspect (report, nothing changed) -> prepare (apply) -> review warnings ->
publish. The source file on disk is never touched; preparation edits the imported Blender objects only.
"""
import math
import re

# Small parts that a player should not collide with (foliage, cables, fittings). Names are a hint only; the size
# rule decides when the name says nothing.
DECORATIVE = re.compile(r"(leaf|leaves|foliage|plant|grass|ivy|vine|flower|bush|branch|twig|wire|cable|rope|chain|"
                        r"decal|sticker|poster|sign_?text|graffiti|lamp_?bulb|bulb|candle|cup|bottle|book|paper|"
                        r"curtain|cloth|fabric|hair|fur)", re.I)
SMALL_EXTENT_M = 0.35        # every dimension below this: decorative (no collision)
THIN_PANEL_M = 0.02          # a thin sheet (glass pane, decal plane) under this thickness
LOD_TRIANGLES = 20000        # meshes above this get LODs (0.5, 0.25) when preparing
SCALE_TOO_SMALL_M = 0.05     # whole asset smaller than this: probably authored in another unit
SCALE_TOO_LARGE_M = 2000.0


def classify_collision(name, dims, triangles, current="mesh"):
    """(collision mode, reason) for one mesh: 'none' for small or decorative parts, 'mesh' otherwise - triangle mesh
    keeps doorways, stairs and interiors walkable (a box or convex hull would close every opening)."""
    dims = [abs(float(d)) for d in dims]
    if max(dims) < SMALL_EXTENT_M:
        return "none", f"small ({max(dims):.2f} m)"
    if DECORATIVE.search(name or ""):
        return "none", "decorative (name)"
    if triangles == 0:
        return "none", "no faces"
    return "mesh", "structure: triangle mesh keeps openings and interiors"


def scale_advice(extent_m):
    """A message when the whole asset's largest dimension suggests a unit mistake, else None."""
    if extent_m <= 0:
        return "the asset has no size"
    if extent_m < SCALE_TOO_SMALL_M:
        return (f"the asset is {extent_m:.3f} m across: probably authored in another unit (x100 would make it "
                f"{extent_m * 100:.2f} m); scale it before publishing")
    if extent_m > SCALE_TOO_LARGE_M:
        return (f"the asset is {extent_m:.0f} m across: probably centimetres (x0.01 would make it {extent_m / 100:.1f} m); "
                "scale it before publishing")
    return None


def needs_scale_bake(scale, tol=1e-4):
    """True when a world scale cannot be a placement scale (negative, zero or non-uniform)."""
    sx, sy, sz = (float(v) for v in scale)
    if min(sx, sy, sz) <= 0:
        return True
    return max(abs(sx - sy), abs(sx - sz)) > tol * max(abs(sx), 1e-9)


def mirrored(scale):
    sx, sy, sz = (float(v) for v in scale)
    return sx * sy * sz < 0


def lod_choice(triangles):
    """(enable, ratios) for a mesh of `triangles`."""
    if triangles > LOD_TRIANGLES:
        return True, "0.5, 0.25"
    return False, None


def alpha_mode(blend_hint, alpha_from_texture, alpha_value):
    """WorldBuilder alpha mode from the Blender material: blend_hint is Material.surface_render_method /
    blend_method ('BLENDED'/'BLEND', 'DITHERED'/'CLIP'/'HASHED', 'OPAQUE'...)."""
    if not alpha_from_texture and alpha_value >= 0.999:
        return "opaque"
    if blend_hint in ("BLENDED", "BLEND"):
        return "blend"
    if alpha_from_texture:
        return "mask"
    return "blend" if alpha_value < 0.999 else "opaque"


class Report:
    """What Inspect found / Prepare changed, grouped for the panel and the clipboard."""

    def __init__(self):
        self.meshes = 0
        self.changes = []
        self.warnings = []
        self.problems = []

    def text(self):
        lines = [f"{self.meshes} mesh object(s)"]
        lines += [f"changed: {c}" for c in self.changes]
        lines += [f"warning: {w}" for w in self.warnings]
        lines += [f"problem: {p}" for p in self.problems]
        return "\n".join(lines)


def triangle_count(polygon_sizes):
    return sum(max(0, n - 2) for n in polygon_sizes)


def extent(points):
    if not points:
        return 0.0
    lo = [min(p[k] for p in points) for k in range(3)]
    hi = [max(p[k] for p in points) for k in range(3)]
    return math.dist(lo, hi)


# ---- V1.4: normal and winding diagnostics -------------------------------------------------------------------
DEGENERATE_AREA_M2 = 1e-10
FLIPPED_NORMALS_FRACTION = 0.05      # custom normals opposing their face on more than this share of corners


def _face_area_normal(coords, poly):
    """(area, unit normal or None) of a polygon by Newell's method."""
    nx = ny = nz = 0.0
    for i, a in enumerate(poly):
        x0, y0, z0 = coords[a]
        x1, y1, z1 = coords[poly[(i + 1) % len(poly)]]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    return length / 2.0, ((nx / length, ny / length, nz / length) if length > 0 else None)


def winding_report(coords, polys):
    """Topology facts for one mesh: coords [(x, y, z)], polys [[vertex index, ...]] (Blender order = counter-
    clockwise seen from the front). Returns {"faces", "degenerate", "open_edges", "nonmanifold_edges",
    "inconsistent_edges", "closed", "signed_volume", "inside_out"}.

    An interior edge whose two faces traverse it in the same direction means the faces disagree about which side is
    the front (one of them is flipped). A closed, consistently wound mesh with negative signed volume is inside out:
    every face points inwards (common after a mirrored export)."""
    edges = {}
    degenerate = 0
    volume = 0.0
    for poly in polys:
        if len(poly) < 3:
            degenerate += 1
            continue
        area, _ = _face_area_normal(coords, poly)
        if area <= DEGENERATE_AREA_M2:
            degenerate += 1
        for i, a in enumerate(poly):
            b = poly[(i + 1) % len(poly)]
            if a == b:
                continue
            key = (a, b) if a < b else (b, a)
            edges.setdefault(key, []).append(1 if a < b else -1)
        # signed volume: fan triangles against the origin
        p0 = coords[poly[0]]
        for i in range(1, len(poly) - 1):
            p1, p2 = coords[poly[i]], coords[poly[i + 1]]
            volume += (p0[0] * (p1[1] * p2[2] - p1[2] * p2[1]) - p0[1] * (p1[0] * p2[2] - p1[2] * p2[0])
                       + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])) / 6.0
    open_edges = sum(1 for d in edges.values() if len(d) == 1)
    nonmanifold = sum(1 for d in edges.values() if len(d) > 2)
    inconsistent = sum(1 for d in edges.values() if len(d) == 2 and d[0] == d[1])
    closed = bool(edges) and open_edges == 0 and nonmanifold == 0
    return {"faces": len(polys), "degenerate": degenerate, "open_edges": open_edges,
            "nonmanifold_edges": nonmanifold, "inconsistent_edges": inconsistent, "closed": closed,
            "signed_volume": volume, "inside_out": closed and inconsistent == 0 and volume < 0}


def normal_findings(name, report, flipped_corner_fraction=0.0, has_custom_normals=False):
    """(fixable, warnings) messages for one mesh from winding_report() and the custom-normal check. `fixable` are
    corrected by Prepare (recalculate outside); warnings need the author's judgement."""
    fixable, warnings = [], []
    if report["inconsistent_edges"]:
        fixable.append(f"{name}: {report['inconsistent_edges']} edge(s) between faces wound in opposite directions "
                       "(some faces are flipped) -> normals recalculated consistently")
    if report["inside_out"]:
        fixable.append(f"{name}: closed mesh is inside out (negative volume {report['signed_volume']:.3g} m3: every "
                       "face points inwards) -> normals recalculated outwards")
    if report["degenerate"]:
        warnings.append(f"{name}: {report['degenerate']} zero-area face(s) (no normal; shading and collision may "
                        "show artefacts) - Merge by Distance / Delete Loose in Edit Mode")
    if report["nonmanifold_edges"]:
        warnings.append(f"{name}: {report['nonmanifold_edges']} edge(s) shared by more than two faces "
                        "(winding cannot be checked there)")
    if has_custom_normals and flipped_corner_fraction > FLIPPED_NORMALS_FRACTION:
        warnings.append(f"{name}: {flipped_corner_fraction:.0%} of custom (split) normals point away from their "
                        "face - the mesh will look dark or inside out; clear them (Mesh Data > Normals > Clear "
                        "Custom Split Normals) or re-export with correct normals")
    return fixable, warnings
