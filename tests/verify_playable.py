"""Offline checks against actual generated regions and the preserved published baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'geo_worker'))
from playable import read, AuthoredGround, ident
from glb import read_glb
from playable_sources import save


def verify(world):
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
    boundaries, area, total_bytes, seam_max, vertices = {}, 0., 0, 0., 0
    authored_xy = {tuple(p[:2]) for p in ground.vertices}
    outer_heights = {}
    for key, r in manifest['regions'].items():
        i, j = map(int, key.split(','))
        raw = (world / f'source/playable/region_{i}_{j}.glb').read_bytes()
        assert hashlib.sha256(raw).hexdigest() == r['sha256']
        assert r['state'] == 'published'
        assert ident('asset:'+key) in new['assets'] and ident('placement:'+key) in placements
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
    result = {'revision': active, 'baseline_placements_preserved': len(old['placements']),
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
    verify(p.parse_args().world)
