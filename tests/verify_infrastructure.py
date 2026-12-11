"""Read-only checks of generated (and, with --published, published) county infrastructure.

Every square with infrastructure must cover all of its base ground (no holes to fall through), never rise
above it (bar a pavement's kerb), meet its neighbours at shared edges, and keep its water at or below ground level. Graded squares
rise and fall with the survey by design, so they are checked for cover, edges and water standing over its own
bed's banks instead, and their range is reported. Outliers are listed rather than hidden.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
import acquire
import city_blockouts
import infrastructure as infra
from glb import read_glb


def load(path, origin):
    """[(material name, vertices in authoring metres, triangle indices)]"""
    meta, primitives = read_glb(path.read_bytes())
    out = []
    for material, prim in zip(meta['materials'], primitives):
        p = prim['POSITION'].astype(float)
        out.append((material['name'], np.column_stack([p[:, 0], -p[:, 2], p[:, 1]]) + [*origin, 0],
                    prim['INDICES'].reshape(-1, 3).astype(np.int64)))
    return out


def interpolate(tris, tree, xy):
    """Highest ground at each point, NaN where none."""
    out = np.full(len(xy), np.nan)
    pi, ti = tree.query(shapely.points(xy), predicate='intersects')
    if not len(pi): return out
    t = tris[ti]; a, b, c = t[:, 0], t[:, 1], t[:, 2]; p = xy[pi]
    v0, v1, v2 = b[:, :2] - a[:, :2], c[:, :2] - a[:, :2], p - a[:, :2]
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    ok = np.abs(den) > 1e-9; den = np.where(ok, den, 1)
    s = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den; u = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    z = np.where(ok, a[:, 2] + s * (b[:, 2] - a[:, 2]) + u * (c[:, 2] - a[:, 2]), -np.inf)
    top = np.full(len(xy), -np.inf); np.maximum.at(top, pi, z)
    out[np.isfinite(top)] = top[np.isfinite(top)]
    return out

def spill(ground, water, bounds, reach=2.0):
    """Water heights minus the ground `reach` metres outside the water's edge, for edge points away from the square's sides."""
    wt = np.concatenate([p[t] for _, p, t in water])
    area = shapely.union_all(shapely.polygons(wt[:, :, :2])).buffer(0.01)
    ring = shapely.segmentize(shapely.boundary(area.buffer(reach)), 4.0)
    pts = shapely.get_coordinates(ring)
    keep = shapely.contains_xy(shapely.box(*bounds).buffer(-reach - 0.5), pts[:, 0], pts[:, 1])
    pts = pts[keep]
    if not len(pts): return np.array([]), 0
    gt = np.concatenate([p[t] for _, p, t in ground])
    bank = interpolate(gt, shapely.STRtree(shapely.polygons(gt[:, :, :2])), pts)
    wtree = shapely.STRtree(shapely.points(np.concatenate([p for _, p, _ in water])[:, :2]))
    wz = np.concatenate([p for _, p, _ in water])[:, 2]
    near = wtree.nearest(shapely.points(pts))
    over = wz[near] - bank
    return over[np.isfinite(over)], int(np.isnan(bank).sum())


def plan_area(parts):
    total = 0.0
    for _, p, tri in parts:
        t = p[tri, :2]
        u, v = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        total += float((u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()) / 2
    return total


def edge_profile(parts, axis, value):
    """Lowest surface height along the line axis == value, as (positions along it, heights)."""
    points = np.concatenate([p[np.abs(p[:, axis] - value) < 0.002] for _, p, _ in parts])
    if not len(points): return None
    along = np.round(points[:, 1 - axis], 2)
    order = np.lexsort((points[:, 2], along))
    along, z = along[order], points[order, 2]
    first = np.unique(along, return_index=True)[1]
    return along[first], z[first]


def main(args):
    world = args.world
    terrain = infra.read(world / 'source/playable/generation.json')['regions']
    manifest = infra.read(world / 'source/urban/generation.json')['regions']
    surface = infra.BaseSurface(world / 'source/playable', terrain, keep=4)
    folder = world / 'source/urban'
    failures, deep, high, seams = [], [], [], []
    keys = sorted(manifest, key=lambda k: tuple(map(int, k.split(','))))
    if args.graded_only:
        selected = {k for k, r in manifest.items() if r.get('graded')}
        # Include west/south neighbours so both sides of the trial boundary are checked.
        keys = [k for k in keys if k in selected or any(
            f'{int(k.split(",")[0]) + di},{int(k.split(",")[1]) + dj}' in selected
            for di, dj in ((1, 0), (0, 1)))]
    if args.limit: keys = keys[:args.limit]
    cache = {}

    def parts_of(key):
        if key not in cache:
            i, j = key.split(',')
            record = manifest.get(key)
            source = folder / f'surface_{i}_{j}.glb' if record and record.get('sha256') else None
            if source is None:
                cache[key] = None
            else:
                b = record['bounds_local']
                origin = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                cache[key] = [x for x in load(source, origin) if '~deck' not in x[0] and x[0].split('#')[0] != infra.KERB_MATERIAL]
        return cache[key]

    lowest, highest, vertices, checked = 0.0, 0.0, 0, 0
    graded_squares, rise, fall, floating = 0, 0.0, 0.0, []
    for key in keys:
        parts = parts_of(key)
        if parts is None: continue
        i, j = map(int, key.split(','))
        base = surface.region(key)
        tris = base[0]
        u, v = tris[:, 1, :2] - tris[:, 0, :2], tris[:, 2, :2] - tris[:, 0, :2]
        expected = float(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()) / 2
        found = plan_area(parts)
        if abs(found - expected) > 25.0:
            failures.append(f'{key}: covers {found:.0f} of {expected:.0f} square metres')
        ground = np.concatenate([p for _, p, _ in parts])
        # vertical authored-edge walls sit on the boundary; their tops equal the base and bottoms are below it
        offset = ground[:, 2] - surface.height(ground[:, :2])
        offset = offset[np.isfinite(offset)]
        vertices += len(offset)
        record = manifest[key]
        if record.get('graded'):
            graded_squares += 1
            rise, fall = max(rise, offset.max()), min(fall, offset.min())
            if np.abs(offset).max() > 40: failures.append(f'{key}: ground {np.abs(offset).max():.0f} m from the old terrain')
        else:
            lowest, highest = min(lowest, offset.min()), max(highest, offset.max())
            if offset.max() > infra.KERB + 0.02:  # pavements stand a kerb above it, nothing else does
                failures.append(f'{key}: ground rises {offset.max():.2f} m above the terrain')
            if offset.min() < -4.0: deep.append((round(float(offset.min()), 1), key))
        if record.get('water_sha256'):
            b = record['bounds_local']
            water = np.concatenate([p for _, p, _ in load(folder / f'water_{i}_{j}.glb',
                                                          ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))])
            if record.get('graded'):  # water against the built ground just outside its edge
                over, _ = spill(parts, load(folder / f'water_{i}_{j}.glb', ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)), b)
                if not len(over): failures.append(f'{key}: no bank found beside its water')
                elif (over > 0.3).any():
                    floating.append((int((over > 0.3).sum()), round(float(over.max()), 2), key))
            else:
                above = water[:, 2] - surface.height(water[:, :2])
                above = above[np.isfinite(above)]
                if len(above) and above.max() > 1.0: high.append((round(float(above.max()), 1), key))
        for axis, other in ((0, f'{i + 1},{j}'), (1, f'{i},{j + 1}')):
            neighbour = parts_of(other)
            if neighbour is None: continue
            value = record['bounds_local'][2 + axis]
            a, b = edge_profile(parts, axis, value), edge_profile(neighbour, axis, value)
            if a is None or b is None: continue
            along = np.union1d(a[0], b[0])
            along = along[(along >= max(a[0][0], b[0][0])) & (along <= min(a[0][-1], b[0][-1]))]
            gap = float(np.abs(np.interp(along, *a) - np.interp(along, *b)).max()) if len(along) else 0.0
            if gap > args.seam_tolerance: seams.append((round(gap, 4), key, other))
        checked += 1
        for old in [k for k in cache if int(k.split(',')[0]) < i - 1]:
            del cache[old]

    if args.published:
        active = (world / 'store/active').read_text().strip()
        index = infra.read(world / 'store/revisions' / active)
        marker = infra.read(world / 'URBAN_COPY.json')
        baseline = infra.read(world / 'store/revisions' / marker['baseline'])
        current = {p['id']: p for p in index['placements']}
        # A copy may republish the squares this world regenerated and re-stand its building blocks, nothing else;
        # each rebuilt asset must match its regenerated file and change only in its geometry.
        redone = sorted(k for k, r in manifest.items() if r.get('graded'))
        rebuilt, gone = {}, set()
        for k, r in manifest.items():
            if not r.get('sha256') or r.get('published') != infra.content(r): continue
            i, j = k.split(',')
            for kind, field, free in (('surface', 'sha256', ('bounds', 'collision', 'mesh', 'materials')),
                                      ('water', 'water_sha256', ('bounds', 'mesh', 'materials')),
                                      ('marks', 'marks_sha256', ('bounds', 'mesh', 'materials'))):
                if r.get(field):
                    if acquire.sha256_file(folder / f'{kind}_{i}_{j}.glb') != r[field]:
                        failures.append(f'{k}: {kind} file differs from its record')
                    rebuilt[infra.ident(f'{kind}:{k}')] = free
                elif kind != 'surface':
                    gone |= {infra.ident(f'place-{kind}:{k}'), infra.ident(f'{kind}:{k}')}
        if redone:
            blocks = infra.read(world / 'source/urban-buildings/generation.json')
            if blocks.get('graded') != redone: failures.append('building blocks were not re-stood on the graded ground')
            for g, rec in blocks['groups'].items():
                i, j = g.split(',')
                if rec.get('published_sha256') == rec['sha256'] and rec.get('revision') != marker['baseline'] and \
                        acquire.sha256_file(world / f'source/urban-buildings/buildings_{i}_{j}.glb') == rec['sha256']:
                    rebuilt[city_blockouts.ident('asset:' + g)] = ('bounds', 'collision', 'mesh')
        if any(current.get(p['id']) != p and p['id'] not in gone for p in baseline['placements']):
            failures.append('a placement of the source county changed or disappeared')
        for k, a in baseline['assets'].items():
            now = index['assets'].get(k)
            if now == a or (now is None and k in gone): continue
            free = rebuilt.get(k)
            if now is None or free is None or {f: v for f, v in now.items() if f not in free} != \
                    {f: v for f, v in a.items() if f not in free}:
                failures.append('an asset of the source county changed or disappeared')
                break
        for key in keys:
            if not manifest[key].get('sha256'): continue
            asset = index['assets'].get(infra.ident('surface:' + key))
            if not asset or asset.get('covers') != infra.terrain_ident('placement:' + key) or not asset['collision']:
                failures.append(f'{key}: surface not published over its terrain')
            if manifest[key].get('marks_sha256'):
                paint = index['assets'].get(infra.ident('marks:' + key))
                if not paint or paint['collision']: failures.append(f'{key}: road markings not published as paint')
            if manifest[key].get('water_sha256'):
                wet = index['assets'].get(infra.ident('water:' + key))
                if not wet or not wet.get('water_surface') or wet['collision']:
                    failures.append(f'{key}: water not published as water')

    failures.extend(f'{a} -> {b}: terrain seam {gap} m exceeds {args.seam_tolerance} m' for gap, a, b in seams)
    print(json.dumps({'regions_checked': checked, 'ground_vertices': vertices,
                      'ground_above_terrain_max_m': round(float(highest), 4),
                      'deepest_cut_m': round(float(lowest), 2),
                      'regions_cut_deeper_than_4m': len(deep), 'worst_cuts': sorted(deep)[:8],
                      'regions_with_water_over_1m_above_ground': len(high), 'worst_water': sorted(high, reverse=True)[:8],
                      'seam_tolerance_m': args.seam_tolerance,
                      'edges_exceeding_tolerance': len(seams), 'worst_edges': sorted(seams, reverse=True)[:8],
                      'graded_squares': graded_squares, 'graded_max_rise_m': round(float(rise), 2),
                      'graded_max_fall_m': round(float(fall), 2),
                      'graded_squares_with_water_over_30cm_above_bank': len(floating),
                      'worst_floating': sorted(floating, reverse=True)[:6],
                      'failures': len(failures), 'first_failures': failures[:10]}, indent=1))
    return 1 if failures else 0


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--world', type=Path, required=True)
    p.add_argument('--published', action='store_true')
    p.add_argument('--limit', type=int)
    p.add_argument('--graded-only', action='store_true')
    p.add_argument('--seam-tolerance', type=float, default=0.02)
    sys.exit(main(p.parse_args()))
