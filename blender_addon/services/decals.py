# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh decals (V1.4 brief §23-§25: texture decals, local repairs, oil stains, road wear, signage on walls).
Pure Python (no bpy): tests/test_decals.py.

A decal is a small grid in its own plane (centre, size, rotation about the projection axis) projected onto the
surfaces below it: each grid vertex is placed on the surface hit (ray along -axis) and lifted `offset` metres along
the surface normal, so the decal follows road crowns, kerbs and slopes and does not z-fight. Grid cells whose
corners miss the surface (or land on a step much higher or lower than their neighbours: a kerb edge) are left out,
so a decal never bridges a gap. UVs run 0..1 across the decal (the whole texture). Decals are published as ordinary
placements with an alpha-blended or masked material, no collision and no shadow - the existing renderer path.
"""
import math

DEFAULTS = {"size_x": 2.0, "size_y": 2.0, "rotation_deg": 0.0, "offset": 0.008, "divisions": 8, "max_step": 0.06}


def grid(centre, size_x, size_y, rotation_deg, divisions):
    """[(x, y)] plan positions of a (divisions + 1)^2 grid (row-major), centred and rotated about +Z."""
    c, s = math.cos(math.radians(rotation_deg)), math.sin(math.radians(rotation_deg))
    out = []
    for j in range(divisions + 1):
        for i in range(divisions + 1):
            u, v = (i / divisions - 0.5) * size_x, (j / divisions - 0.5) * size_y
            out.append((centre[0] + u * c - v * s, centre[1] + u * s + v * c))
    return out


def project(centre, params, cast):
    """cast(x, y) -> ((hx, hy, hz), (nx, ny, nz)) or None: the surface under a plan point. Returns (verts, faces,
    uvs, dropped) - quads in counter-clockwise order seen from above, UVs 0..1."""
    p = dict(DEFAULTS, **(params or {}))
    n = int(p["divisions"])
    pts = grid(centre, p["size_x"], p["size_y"], p["rotation_deg"], n)
    hits = [cast(x, y) for x, y in pts]
    verts, index = [], {}
    for k, h in enumerate(hits):
        if h is None:
            continue
        (hx, hy, hz), (nx, ny, nz) = h
        ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        index[k] = len(verts)
        verts.append((hx + nx / ln * p["offset"], hy + ny / ln * p["offset"], hz + nz / ln * p["offset"]))
    faces, uvs, dropped = [], [], 0
    for j in range(n):
        for i in range(n):
            ks = [j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i]
            if not all(k in index for k in ks):
                dropped += 1
                continue
            zs = [verts[index[k]][2] for k in ks]
            if max(zs) - min(zs) > p["max_step"] + 0.25 * max(p["size_x"], p["size_y"]) / n:
                dropped += 1                            # spans a step (kerb edge, wall foot): leave a gap
                continue
            faces.append(tuple(index[k] for k in ks))
            uvs.append(tuple((i2 / n, j2 / n) for i2, j2 in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))))
    return verts, faces, uvs, dropped
