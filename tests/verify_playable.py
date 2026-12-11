"""Offline checks against actual generated regions and the preserved published baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import math
import sys
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'geo_worker'))
from playable import read, AuthoredGround, ident, REGION, STEP, MATERIALS
from glb import read_glb
from playable_sources import save
from preview_sources import load_terrain50
import assetc
from payloads import validate_msh2


def verify(world, cache=ROOT / 'data/cache/playable', complete=False):
    baseline = read(world / 'PLAYABLE_TERRAIN_COPY.json')['baseline']
    old = read(world / 'store/revisions' / baseline)
    active = (world / 'store/active').read_text().strip()
    new = read(world / 'store/revisions' / active)
    for name in ('assets', 'materials', 'collections'):
        assert all(new[name].get(k) == v for k, v in old[name].items()), f'changed original {name}'
    placements = {p['id']: p for p in new['placements']}
    assert all(placements[p['id']] == p for p in old['placements']), 'changed Castlefield placement'
    assert old['features'] == new['features'], 'changed Castlefield features'
    ground = AuthoredGround(world, baseline)
    manifest = read(world / 'source/playable/generation.json')
    config = read(world / 'world.json')
    bng = read(cache / 'boundary/boundary.json')['bounds_bng']
    full = [v-config['origin_e' if k % 2 == 0 else 'origin_n'] for k, v in enumerate(bng)]
    every = {f'{i},{j}' for j in range(math.floor(full[1]/REGION), math.ceil(full[3]/REGION))
             for i in range(math.floor(full[0]/REGION), math.ceil(full[2]/REGION))}
    assert manifest['regions'].keys() <= every, 'region outside the county rectangle'
    if complete:
        assert manifest['regions'].keys() == every, f'{len(every - manifest["regions"].keys())} regions missing'
    # Nothing but terrain was added: no road, building, prop or feature appears outside the authored world.
    old_ids = {p['id'] for p in old['placements']}
    based = {k: r for k, r in manifest['regions'].items() if r.get('sha256')}
    for key, r in manifest['regions'].items():  # a region without a mesh must be proven fully authored
        if key in based: continue
        x0, y0, x1, y1 = r['bounds_local']
        # footprints sit on the lattice, so every cell centre inside one means covered (overlaps cannot inflate it)
        assert x1 > x0 and y1 > y0 and all(v % STEP == 0 for v in (x0, y0, x1, y1)), f'region {key} off the lattice'
        cx, cy = np.meshgrid(np.arange(x0, x1, STEP)+STEP/2, np.arange(y0, y1, STEP)+STEP/2)
        assert r['state'] == 'authored' and ground.inside(cx, cy).all(), f'region {key} has no ground'
    assert {p['id'] for p in new['placements']} - old_ids == {ident('placement:'+k) for k in based}, \
        'placements other than terrain regions were added'
    assert set(new['assets']) - set(old['assets']) == {ident('asset:'+k) for k in based}, \
        'assets other than terrain regions were added'
    assert set(new['materials']) - set(old['materials']) <= {ident(m[0]) for m in MATERIALS.values()}, \
        'unexpected material added'
    coarse, _ = load_terrain50(cache, config)
    # Beyond this local box the EA 1 m tile no longer contributes, so heights are pure OS Terrain 50.
    fine_box = [380000-config['origin_e'], 395000-config['origin_n'], 385000-config['origin_e'], 400000-config['origin_n']]
    datum_error, datum_points, lod_triangles, low, high = 0.0, 0, {}, math.inf, -math.inf
    boundaries, area, total_bytes, seam_max, vertices = {}, 0., 0, 0., 0
    authored_xy = {tuple(p[:2]) for p in ground.vertices}
    outer_heights = {}
    for key, r in based.items():
        i, j = map(int, key.split(','))
        raw = (world / f'source/playable/region_{i}_{j}.glb').read_bytes()
        assert hashlib.sha256(raw).hexdigest() == r['sha256']
        assert r['state'] == 'published'
        assert ident('asset:'+key) in new['assets'] and ident('placement:'+key) in placements
        record = new['assets'][ident('asset:'+key)]
        assert record.get('base_terrain') is True and record['collision'], 'region without terrain flag or collision'
        mesh = validate_msh2(assetc.unwrap((world / 'store/objects' / record['mesh']).read_bytes(), limit=64 << 20))
        for level, (_, ranges) in enumerate(mesh['lod_table']):
            lod_triangles[level] = lod_triangles.get(level, 0) + sum(count for _, count in ranges) // 3
        _, prims = read_glb(raw)
        x0, y0, x1, y1 = r['bounds_local']
        allpos, subarea = [], 0.
        for prim in prims:
            p = prim['POSITION'].astype(float)[:, [0, 2, 1]] * [1, -1, 1]
            p += [(x0+x1)/2, (y0+y1)/2, 0]
            t = prim['INDICES'].reshape(-1, 3)
            u, v = p[t[:, 1], :2]-p[t[:, 0], :2], p[t[:, 2], :2]-p[t[:, 0], :2]
            a = (u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0])/2
            assert np.all(a > 0), 'degenerate/inverted generated terrain'
            centre = p[t].mean(axis=1)
            assert not ground.inside(centre[:, 0], centre[:, 1]).any(), 'terrain under authored ground'
            subarea += a.sum()
            allpos.append(p)
        p = np.concatenate(allpos)
        for point in p:
            xy = tuple(point[:2])
            if xy in authored_xy: outer_heights.setdefault(xy, []).append(point[2])
        outside = ((p[:, 0] < fine_box[0]-1) | (p[:, 0] > fine_box[2]+1) |
                   (p[:, 1] < fine_box[1]-1) | (p[:, 1] > fine_box[3]+1))
        if outside.any():
            error = np.abs(p[outside, 2]-coarse.bilinear(p[outside, 0], p[outside, 1]))
            datum_error, datum_points = max(datum_error, float(error.max())), datum_points+int(outside.sum())
        low, high = min(low, float(p[:, 2].min())), max(high, float(p[:, 2].max()))
        expected = (x1-x0)*(y1-y0)
        for a, b, c, d in ground.boxes:
            expected -= max(0, min(x1, c)-max(x0, a))*max(0, min(y1, d)-max(y0, b))
        assert abs(subarea-expected) < .01, 'incomplete terrain footprint'
        area += subarea
        vertices += len(p)
        total_bytes += len(raw)
        for axis, value, neighbour in [(0,x0,(i-1,j)),(0,x1,(i+1,j)),(1,y0,(i,j-1)),(1,y1,(i,j+1))]:
            edge = p[np.abs(p[:, axis]-value)<1e-5]
            # An authored footprint can occupy the other side of this region
            # boundary. That edge belongs to the authored/base seam, not a
            # base/base adjacency.
            authored = np.zeros(len(edge), dtype=bool)
            for a,b,c,d in ground.boxes:
                authored |= ((edge[:,0]>=a-1e-5)&(edge[:,0]<=c+1e-5)&
                             (edge[:,1]>=b-1e-5)&(edge[:,1]<=d+1e-5))
            edge = edge[~authored]
            edge = np.unique(edge, axis=0)
            edge = edge[np.lexsort((edge[:, 2], edge[:, 1], edge[:, 0]))]
            edgekey = tuple(sorted(((i,j), neighbour)))
            if edgekey in boundaries:
                other = boundaries.pop(edgekey)
                assert edge.shape == other.shape, 'T junction at region seam'
                error = float(np.max(np.abs(edge-other))) if len(edge) else 0
                seam_max = max(seam_max, error)
                assert error < 1e-4, 'region height crack'
            else: boundaries[edgekey] = edge
    outer_error = 0.
    for point in ground.vertices:
        assert tuple(point[:2]) in outer_heights, 'missing authored boundary knot'
        error = min(abs(h-point[2]) for h in outer_heights[tuple(point[:2])])
        outer_error = max(outer_error, error)
    assert outer_error <= ground.existing_seam_max_m + 1e-4, 'new authored seam error exceeds preserved discontinuities'
    assert datum_error < 0.01, f'heights differ from OS Terrain 50 by {datum_error:.3f} m'
    if complete:
        whole = (full[2]-full[0])*(full[3]-full[1])
        covered = area + sum((c-a)*(d-b) for a, b, c, d in ground.boxes)
        assert abs(covered-whole) < 1, f'coverage {covered} of {whole} m2'
    # The engine recovers anything 100 m below the lowest placement origin, water bed or spawn.
    lowest_content = min([p['runtime_m'][1] for p in new['placements']] + [w['bottom_y_m'] for w in new['features']['water']])
    assert low > lowest_content-100, 'terrain reaches below the kill plane'
    result = {'revision': active, 'complete_county': complete,
              'datum_checked_vertices': datum_points, 'datum_max_error_m': datum_error,
              'elevation_range_odn_m': [round(low+config['h0'], 1), round(high+config['h0'], 1)],
              'lod_triangles': [lod_triangles[k] for k in sorted(lod_triangles)], 'baseline_placements_preserved': len(old['placements']),
              'regions': len(manifest['regions']), 'generated_area_m2': area,
              'authored_area_m2': sum((c-a)*(d-b) for a,b,c,d in ground.boxes),
              'source_glb_bytes': total_bytes, 'vertices': vertices, 'region_seam_max_m': seam_max,
              'existing_authored_internal_seam_max_m': ground.existing_seam_max_m,
              'authored_boundary_max_error_m': outer_error}
    save(world / 'source/playable/verification.json', result)
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--world', type=Path, required=True)
    p.add_argument('--cache', type=Path, default=ROOT / 'data/cache/playable')
    p.add_argument('--complete', action='store_true', help='require every region of the county rectangle')
    a = p.parse_args()
    verify(a.world, a.cache, a.complete)
