"""Read-only checks of generated (and, with --published, published) county infrastructure.

Every square with infrastructure must cover all of its base ground (no holes to fall through), never rise
above it, meet its neighbours at shared edges, and keep its water at or below ground level. Outliers are
listed rather than hidden.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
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
                cache[key] = [x for x in load(source, origin) if '~deck' not in x[0]]
        return cache[key]

    lowest, highest, vertices, checked = 0.0, 0.0, 0, 0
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
        lowest, highest = min(lowest, offset.min()), max(highest, offset.max())
        if offset.max() > 0.02: failures.append(f'{key}: ground rises {offset.max():.2f} m above the terrain')
        if offset.min() < -4.0: deep.append((round(float(offset.min()), 1), key))
        record = manifest[key]
        if record.get('water_sha256'):
            b = record['bounds_local']
            water = np.concatenate([p for _, p, _ in load(folder / f'water_{i}_{j}.glb',
                                                          ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))])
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
            if gap > 0.15: seams.append((round(gap, 2), key, other))
        checked += 1
        for old in [k for k in cache if int(k.split(',')[0]) < i - 1]:
            del cache[old]

    if args.published:
        active = (world / 'store/active').read_text().strip()
        index = infra.read(world / 'store/revisions' / active)
        marker = infra.read(world / 'URBAN_COPY.json')
        baseline = infra.read(world / 'store/revisions' / marker['baseline'])
        current = {p['id']: p for p in index['placements']}
        if any(current.get(p['id']) != p for p in baseline['placements']):
            failures.append('a placement of the source county changed or disappeared')
        if any(index['assets'].get(k) != a for k, a in baseline['assets'].items()):
            failures.append('an asset of the source county changed or disappeared')
        for key in keys:
            if not manifest[key].get('sha256'): continue
            asset = index['assets'].get(infra.ident('surface:' + key))
            if not asset or asset.get('covers') != infra.terrain_ident('placement:' + key) or not asset['collision']:
                failures.append(f'{key}: surface not published over its terrain')
            if manifest[key].get('water_sha256'):
                wet = index['assets'].get(infra.ident('water:' + key))
                if not wet or not wet.get('water_surface') or wet['collision']:
                    failures.append(f'{key}: water not published as water')

    print(json.dumps({'regions_checked': checked, 'ground_vertices': vertices,
                      'ground_above_terrain_max_m': round(float(highest), 4),
                      'deepest_cut_m': round(float(lowest), 2),
                      'regions_cut_deeper_than_4m': len(deep), 'worst_cuts': sorted(deep)[:8],
                      'regions_with_water_over_1m_above_ground': len(high), 'worst_water': sorted(high, reverse=True)[:8],
                      'edges_with_step_over_15cm': len(seams), 'worst_edges': sorted(seams, reverse=True)[:8],
                      'failures': len(failures), 'first_failures': failures[:10]}, indent=1))
    return 1 if failures else 0


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--world', type=Path, required=True)
    p.add_argument('--published', action='store_true')
    p.add_argument('--limit', type=int)
    sys.exit(main(p.parse_args()))
