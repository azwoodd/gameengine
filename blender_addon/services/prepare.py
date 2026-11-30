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
