# SPDX-License-Identifier: GPL-3.0-or-later
"""Atlas and trim-sheet regions (V1.4 Phase T.5). Pure Python (no bpy): tests/test_atlas.py.

A region is a rectangle of a material's texture space, stored on the material, so every map of the material
(base colour, normal, ORM...) shares it: the maps are sampled with the same UVs. Assigning a region to faces
rewrites their UVs into the rectangle - nothing changes in the runtime, which simply renders the UVs.

Coordinates: regions are kept in Blender UV space (u right, v up, 0..1; the image's bottom-left is (0, 0)).
Pixel rectangles are given as artists read them in image editors - x right, y DOWN from the top-left corner - and
converted here.

Padding is an inset in texels on each side, so mip levels do not blend a neighbour's texels into the region
(at least 2^k texels keep k mip levels clean). Trim sheets that tile along one axis use a region that spans the
full width (or height) of the texture with that axis left unclamped (`tile_u` / `tile_v`): faces then keep their
UV length along it and repeat.
"""
import json
import math

KEY = "bobbin_atlas_regions"


def pixel_region(name, x, y, w, h, img_w, img_h):
    """Region from a pixel rectangle (x, y from the top-left, as image editors show it)."""
    if w <= 0 or h <= 0 or img_w <= 0 or img_h <= 0:
        raise ValueError(f"region {name!r}: width and height must be positive")
    if x < 0 or y < 0 or x + w > img_w or y + h > img_h:
        raise ValueError(f"region {name!r}: {w}x{h} at ({x}, {y}) is outside the {img_w}x{img_h} texture")
    return {"name": name, "u0": x / img_w, "v0": 1.0 - (y + h) / img_h, "u1": (x + w) / img_w, "v1": 1.0 - y / img_h}


def grid_regions(cols, rows, prefix="cell"):
    """cols x rows equal cells, named prefix_<row>_<col> with row 0 at the top (reading order)."""
    if cols < 1 or rows < 1 or cols * rows > 1024:
        raise ValueError("grid: 1..1024 cells")
    out = []
    for r in range(rows):
        for c in range(cols):
            out.append({"name": f"{prefix}_{r}_{c}", "u0": c / cols, "u1": (c + 1) / cols,
                        "v0": 1.0 - (r + 1) / rows, "v1": 1.0 - r / rows})
    return out


def strip_regions(heights_px, img_h, prefix="trim"):
    """Horizontal trim-sheet strips (full width, tile along U) from the strip heights in pixels, top to bottom."""
    if sum(heights_px) > img_h or any(h <= 0 for h in heights_px):
        raise ValueError(f"trim strips {heights_px} do not fit a texture {img_h} px high")
    out, y = [], 0
    for i, h in enumerate(heights_px):
        out.append({"name": f"{prefix}_{i}", "u0": 0.0, "u1": 1.0, "v0": 1.0 - (y + h) / img_h, "v1": 1.0 - y / img_h,
                    "tile_u": True})
        y += h
    return out


def region_from_uvs(name, uvs):
    """Region covering the given UV points (e.g. the selected UVs in the UV editor), clamped to 0..1."""
    if not uvs:
        raise ValueError("no UVs selected")
    us = [min(max(u, 0.0), 1.0) for u, _ in uvs]
    vs = [min(max(v, 0.0), 1.0) for _, v in uvs]
    if max(us) - min(us) < 1e-6 or max(vs) - min(vs) < 1e-6:
        raise ValueError("the selected UVs cover no area")
    return {"name": name, "u0": min(us), "v0": min(vs), "u1": max(us), "v1": max(vs)}


def validate(regions):
    """(problems, notes) for a region list."""
    problems, notes = [], []
    names = set()
    for r in regions:
        n = r.get("name", "")
        if not n:
            problems.append("a region has no name")
        elif n in names:
            problems.append(f"region name {n!r} is used twice")
        names.add(n)
        try:
            u0, v0, u1, v1 = (float(r[k]) for k in ("u0", "v0", "u1", "v1"))
        except (KeyError, TypeError, ValueError):
            problems.append(f"region {n!r}: missing coordinates")
            continue
        if not (0.0 <= u0 < u1 <= 1.0 and 0.0 <= v0 < v1 <= 1.0):
            problems.append(f"region {n!r}: must lie inside the texture (0..1) with positive size")
    rects = [r for r in regions if all(k in r for k in ("u0", "v0", "u1", "v1"))]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            if a["u0"] < b["u1"] and b["u0"] < a["u1"] and a["v0"] < b["v1"] and b["v0"] < a["v1"]:
                notes.append(f"regions {a['name']!r} and {b['name']!r} overlap")
    return problems, notes


def load(text):
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def dump(regions):
    return json.dumps(regions, sort_keys=True, separators=(",", ":"))


def mip_levels_clean(padding_px):
    """Mip levels that stay free of neighbouring texels with this inset."""
    return int(math.floor(math.log2(padding_px))) + 1 if padding_px >= 1 else 0


def remap(uvs, region, padding_px=0, img_size=(1024, 1024), rotation=0, mirror_u=False, mirror_v=False,
          keep_aspect=False):
    """Map the UV points `uvs` (a face selection's UVs) into `region`. The selection's UV bounding box is
    rotated (0/90/180/270 degrees anticlockwise) and mirrored, then fitted into the region inset by `padding_px`.
    With `keep_aspect` the selection keeps its proportions (centred). A region with tile_u / tile_v keeps the
    selection's UV length along that axis (the trim repeats). Returns the new UV points."""
    if rotation not in (0, 90, 180, 270):
        raise ValueError("rotation must be 0, 90, 180 or 270")
    if not uvs:
        return []
    w, h = img_size
    pu, pv = padding_px / max(w, 1), padding_px / max(h, 1)
    u0, v0, u1, v1 = region["u0"] + pu, region["v0"] + pv, region["u1"] - pu, region["v1"] - pv
    if u1 <= u0 or v1 <= v0:
        raise ValueError(f"region {region.get('name')!r}: padding {padding_px} px leaves no area")
    us = [p[0] for p in uvs]
    vs = [p[1] for p in uvs]
    bu0, bv0 = min(us), min(vs)
    bw, bh = max(us) - bu0, max(vs) - bv0
    pts = []
    for u, v in uvs:   # normalise the selection to 0..1 (degenerate axes collapse to the centre)
        x = (u - bu0) / bw if bw > 1e-12 else 0.5
        y = (v - bv0) / bh if bh > 1e-12 else 0.5
        if mirror_u:
            x = 1.0 - x
        if mirror_v:
            y = 1.0 - y
        for _ in range(rotation // 90):
            x, y = 1.0 - y, x
        pts.append((x, y))
    sw, sh = (bh, bw) if rotation in (90, 270) else (bw, bh)     # selection extent after rotation
    rw, rh = u1 - u0, v1 - v0
    tile_u, tile_v = region.get("tile_u", False), region.get("tile_v", False)
    if keep_aspect and sw > 1e-12 and sh > 1e-12 and not (tile_u or tile_v):
        aspect = (sw * w) / (sh * h)     # selection aspect in texels
        if rw * w / (rh * h) > aspect:
            nw = rh * h * aspect / w
            u0, rw = u0 + (rw - nw) / 2, nw
        else:
            nh = rw * w / aspect / h
            v0, rh = v0 + (rh - nh) / 2, nh
    out = []
    for x, y in pts:
        nu = (region["u0"] + x * sw) if tile_u else (u0 + x * rw)
        nv = (region["v0"] + y * sh) if tile_v else (v0 + y * rh)
        out.append((nu, nv))
    return out
