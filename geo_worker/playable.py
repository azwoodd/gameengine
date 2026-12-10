"""Generate terrain-only regions into a separate published world. No Blender scene is read.

The normal asset compiler remains the only store writer. Outputs and region state
are checkpointed individually; publication uses bounded v2 transactions.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import sys
import time
import uuid

import numpy as np
from common import MeshBuilder, MaterialTable
from playable_sources import atomic, save
from preview_sources import load_terrain50
from preview import CachedTerrain
import acquire

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/assetc'))
import assetc
import revision
from payloads import validate_col1

NAMESPACE = uuid.UUID('d403d3af-67e0-4ec8-9b50-4e882ccfd724')
REGION = 1000
STEP = 25


def ident(text): return str(uuid.uuid5(NAMESPACE, text))
def read(path): return json.loads(path.read_text(encoding='utf-8-sig'))


def copy_world(source, target):
    """Resume copies without replacing existing files; active is installed last."""
    if source.resolve() == target.resolve() or target.resolve().is_relative_to(source.resolve()):
        raise ValueError('separate destination required')
    marker = target / 'PLAYABLE_TERRAIN_COPY.json'
    active = (source / 'store/active').read_text(encoding='utf-8-sig').strip()
    if target.exists() and not marker.exists():
        raise ValueError('destination exists without this generator marker')
    target.mkdir(parents=True, exist_ok=True)
    if marker.exists():
        info = read(marker)
        if info['source'] != str(source.resolve()) or info['baseline'] != active:
            raise ValueError('source active revision changed; explicit new copy required')
        if info.get('complete'):
            return info
    info = {'source': str(source.resolve()), 'baseline': active, 'complete': False}
    save(marker, info)
    if shutil.disk_usage(target).free < 5 << 30:
        raise ValueError('need 5 GiB free for copied source and terrain')
    for name in ('world.json', 'geo.json', 'geo_sources.json', 'provenance.json'):
        atomic(target / name, (source / name).read_bytes())
    # Keep authoring inputs for future edits, but do not copy mutable inboxes,
    # saves, runtime acknowledgements or the pending Blender scene.
    for directory in ('source', 'store/objects', 'store/revisions'):
        for src in (source / directory).rglob('*'):
            if not src.is_file(): continue
            dst = target / src.relative_to(source)
            if not dst.exists() or acquire.sha256_file(dst) != acquire.sha256_file(src):
                atomic(dst, src.read_bytes())
    if (source / 'store/active').read_text(encoding='utf-8-sig').strip() != active:
        raise ValueError('source revision changed during copy')
    atomic(target / 'store/active', (active + '\n').encode())
    revision.verify(target / 'store', active)
    info['complete'] = True
    save(marker, info)
    return info


class AuthoredGround:
    """Prove named published ground meshes fill rectangles, then use exact outer edges.

Fail closed for nonrectangular/sculpted topology rather than masking an AABB that
could contain holes. Such a future ground edit needs a polygon override extension.
"""
    def __init__(self, world, baseline):
        index = read(world / 'store/revisions' / baseline)
        names = read(world / 'source/worldbuilder/names.json')['assets']
        assets = {k for k, v in names.items() if v['name'].startswith('terrain ')}
        self.boxes, edges, self.assets = [], {}, []
        self.existing_seam_max_m = 0.0
        for pl in index['placements']:
            if pl['asset'] not in assets: continue
            if pl['scale'] != 1 or not np.allclose(pl['rotation_xyzw'], [0, 0, 0, 1], atol=1e-7):
                raise ValueError('authored ground transform needs polygon override support')
            a = index['assets'][pl['asset']]
            raw = (world / 'store/objects' / a['collision']).read_bytes()
            if hashlib.sha256(raw).hexdigest() != a['collision']:
                raise ValueError('authored collision digest mismatch')
            payload = assetc.unwrap(raw, limit=64 << 20)
            info = validate_col1(payload)
            if info['kind'] != 'mesh': raise ValueError('ground must have mesh collision')
            count = info['vertices']
            xyz = np.frombuffer(payload, '<f4', count=count*3, offset=64).reshape(-1, 3).astype(float)
            xyz += pl['runtime_m']
            xyz = xyz[:, [0, 2, 1]] * [1, -1, 1]
            # Weld the material splits; verify a single-valued, manifold rectangle.
            verts, inv = np.unique(np.round(xyz, 6), axis=0, return_inverse=True)
            indices = np.frombuffer(payload, '<u4', count=info['indices'], offset=64+count*12)
            tris = inv[indices].reshape(-1, 3)
            xy = verts[:, :2]
            lo, hi = xy.min(axis=0), xy.max(axis=0)
            u, v = xy[tris[:, 1]]-xy[tris[:, 0]], xy[tris[:, 2]]-xy[tris[:, 0]]
            area = (u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0]) / 2
            if not (np.all(area > 0) and abs(area.sum()-np.prod(hi-lo)) < .01):
                raise ValueError('authored ground does not fill an upward rectangle')
            pairs = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
            pairs, counts = np.unique(pairs, axis=0, return_counts=True)
            if np.any(counts > 2): raise ValueError('nonmanifold authored terrain')
            boundary = pairs[counts == 1]
            for pair in boundary:
                p, q = verts[pair]
                if not any(abs(p[k]-v) < 1e-5 and abs(q[k]-v) < 1e-5
                           for k in (0, 1) for v in (lo[k], hi[k])):
                    raise ValueError('authored ground has interior gaps')
                key = tuple(sorted((tuple(p[:2]), tuple(q[:2]))))
                if key in edges:
                    old = edges.pop(key)
                    old = sorted(old, key=lambda v: tuple(v[:2]))
                    new = sorted((p, q), key=lambda v: tuple(v[:2]))
                    self.existing_seam_max_m = max(self.existing_seam_max_m,
                                                  float(np.max(np.abs(np.asarray(old)-new))))
                else: edges[key] = (p, q)
            self.boxes.append([*lo, *hi])
            self.assets.append({'asset': pl['asset'], 'placement': pl['id'], 'collision': a['collision']})
        if not self.boxes: raise ValueError('no proven authored ground found')
        self.edges = np.asarray(list(edges.values()))
        self.vertices = np.unique(self.edges.reshape(-1, 3), axis=0)
        self.bounds = [*self.vertices[:, :2].min(axis=0), *self.vertices[:, :2].max(axis=0)]
        print(json.dumps({'authored_terrain_assets': len(self.assets), 'bounds': self.bounds,
                          'existing_internal_seam_max_m': self.existing_seam_max_m}), flush=True)
        for b in self.boxes:
            if any(abs(v / STEP - round(v / STEP)) > 1e-5 for v in b):
                raise ValueError('authored footprint is not aligned to the base lattice')

    def inside(self, x, y):
        result = np.zeros(np.shape(x), dtype=bool)
        for a, b, c, d in self.boxes:
            result |= (x > a) & (x < c) & (y > b) & (y < d)
        return result

    def blend(self, x, y, height):
        result = height.copy()
        a, b, c, d = self.bounds
        use = (x >= a-100) & (x <= c+100) & (y >= b-100) & (y <= d+100)
        if not use.any(): return result
        points = np.stack([x[use], y[use]], axis=1)
        best = np.full(len(points), np.inf)
        target = np.zeros(len(points))
        for p, q in self.edges:
            v = q[:2]-p[:2]
            t = np.clip(((points-p[:2])*v).sum(axis=1)/np.dot(v, v), 0, 1)
            delta = points - (p[:2]+t[:, None]*v)
            dist = (delta*delta).sum(axis=1)
            nearer = dist < best
            best[nearer] = dist[nearer]
            target[nearer] = p[2] + t[nearer]*(q[2]-p[2])
        f = np.clip(np.sqrt(best)/100, 0, 1)
        f = f*f*(3-2*f)
        result[use] = target*(1-f)+height[use]*f
        return result


class Heights:
    def __init__(self, stack, cache, world, fine_path, ground):
        self.coarse, self.record = load_terrain50(cache, world)
        self.fine = CachedTerrain(stack, [fine_path], world) if fine_path else None
        self.ground = ground

    def __call__(self, x, y):
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        h = self.coarse.bilinear(x, y)
        if not np.isfinite(h).all(): raise ValueError('missing genuine DTM coverage')
        if self.fine:
            f = self.fine.sample(x, y)
            ds = self.fine.datasets[0]
            e, n = x+self.fine.world['origin_e'], y+self.fine.world['origin_n']
            distance = np.minimum.reduce([e-ds.bounds.left, ds.bounds.right-e, n-ds.bounds.bottom, ds.bounds.top-n])
            weight = np.clip(distance / 500, 0, 1)
            weight = weight*weight*(3-2*weight)
            h = np.where(np.isfinite(f), h*(1-weight)+np.nan_to_num(f)*weight, h)
        return self.ground.blend(x, y, h)


def region_mesh(bounds, heights, ground):
    x0, y0, x1, y1 = bounds
    # Ordinary quads share the same global 25 m lattice. Boundary quads acquire
    # every actual 1 m authored edge vertex and use a fan: no T junctions.
    verts, tris, lookup = [], [], {}
    def vertex(xy):
        key = tuple(xy)
        if key not in lookup:
            lookup[key] = len(verts)
            verts.append(key)
        return lookup[key]
    for y in np.arange(y0, y1, STEP):
        for x in np.arange(x0, x1, STEP):
            if ground.inside(np.array([x+STEP/2]), np.array([y+STEP/2]))[0]: continue
            corners = [(x, y), (x+STEP, y), (x+STEP, y+STEP), (x, y+STEP)]
            ring = []
            for p, q in zip(corners, corners[1:]+corners[:1]):
                ring.append(p)
                pts = ground.vertices[:, :2]
                delta = np.asarray(q)-p
                t = ((pts-p)*delta).sum(axis=1)/(STEP*STEP)
                on = (np.abs((pts[:, 0]-p[0])*delta[1]-(pts[:, 1]-p[1])*delta[0]) < 1e-5) & (t > 1e-6) & (t < 1-1e-6)
                for pt in pts[on][np.argsort(t[on])]: ring.append(tuple(pt))
            ids = [vertex(p) for p in ring]
            if len(ids) == 4:
                tris.extend([(ids[0], ids[1], ids[2]), (ids[0], ids[2], ids[3])])
            else:
                mid = vertex((x+STEP/2, y+STEP/2))
                tris.extend((mid, a, b) for a, b in zip(ids, ids[1:]+ids[:1]))
    if not verts: return None, []
    xy = np.asarray(verts)
    z = heights(xy[:, 0], xy[:, 1])
    dx = (heights(xy[:, 0]+.5, xy[:, 1])-heights(xy[:, 0]-.5, xy[:, 1]))
    dy = (heights(xy[:, 0], xy[:, 1]+.5)-heights(xy[:, 0], xy[:, 1]-.5))
    normals = np.stack([-dx, -dy, np.ones(len(z))], axis=1)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    mb = MeshBuilder(MaterialTable(), [(x0+x1)/2, (y0+y1)/2, 0])
    mb.add('grass', np.column_stack([xy, z]), normals, xy / 8, np.asarray(tris).ravel())
    raw, _ = mb.glb()
    return raw, [float(z.min()), float(z.max())]


def run(args):
    started = time.monotonic()
    baseline = copy_world(args.source, args.world)
    world = read(args.world / 'world.json')
    boundary = read(args.cache / 'boundary/boundary.json')
    ground = AuthoredGround(args.world, baseline['baseline'])
    folder = args.world / 'source/playable'
    folder.mkdir(exist_ok=True)
    fine_path = args.fine
    if fine_path:
        expected = read(args.source / 'geo_sources.json')['ea']['products']['dtm']['tiles'][0]
        if acquire.sha256_file(fine_path) != expected['members'][fine_path.name]:
            raise ValueError('EA DTM hash mismatch')
    inputs = {'boundary': acquire.sha256_file(args.cache / 'boundary/boundary.json'),
              'tiles': {t['ref']: t['sha256'] for t in read(args.cache / 'terrain50/terrain50.json')['tiles']},
              'fine': acquire.sha256_file(fine_path) if fine_path else None,
              'baseline': baseline['baseline'], 'step_m': STEP, 'version': 1}
    path = folder / 'generation.json'
    manifest = read(path) if path.exists() else {'inputs': inputs, 'regions': {}, 'runs': []}
    if manifest['inputs'] != inputs: raise ValueError('generation inputs changed; explicit migration required')
    local = [v-world['origin_e' if k%2 == 0 else 'origin_n'] for k, v in enumerate(boundary['bounds_bng'])]
    if args.extent:
        local = [max(local[0], -args.extent/2), max(local[1], -args.extent/2),
                 min(local[2], args.extent/2), min(local[3], args.extent/2)]
    keys = [(i, j) for j in range(math.floor(local[1]/REGION), math.ceil(local[3]/REGION))
            for i in range(math.floor(local[0]/REGION), math.ceil(local[2]/REGION))]
    # Region clipping is always to the final world bounds so staged runs resume
    # without changing already generated geometry.
    full = [v-world['origin_e' if k%2 == 0 else 'origin_n'] for k, v in enumerate(boundary['bounds_bng'])]
    with ExitStack() as stack:
        heights = Heights(stack, args.cache, world, fine_path, ground)
        for i, j in keys:
            if args.cancel and args.cancel.exists(): raise InterruptedError('cancel requested; completed regions retained')
            key = f'{i},{j}'
            target = folder / f'region_{i}_{j}.glb'
            old = manifest['regions'].get(key, {})
            if old.get('sha256') and target.exists() and acquire.sha256_file(target) == old['sha256']: continue
            if shutil.disk_usage(folder).free < 1 << 30: raise ValueError('need 1 GiB free generation headroom')
            bounds = [max(i*REGION, full[0]), max(j*REGION, full[1]),
                      min((i+1)*REGION, full[2]), min((j+1)*REGION, full[3])]
            manifest['regions'][key] = {'state': 'generating', 'bounds_local': bounds}
            save(path, manifest)
            try:
                raw, elevations = region_mesh(bounds, heights, ground)
                if raw is None: raise ValueError('region fully authored; explicit empty record needed')
                atomic(target, raw)
                manifest['regions'][key].update({'state': 'generated', 'sha256': hashlib.sha256(raw).hexdigest(),
                                                'bytes': len(raw), 'elevations_local': elevations})
            except Exception as error:
                manifest['regions'][key].update({'state': 'failed', 'error': str(error)})
                save(path, manifest)
                raise
            save(path, manifest)
            print(json.dumps({'region': key, 'state': 'generated', 'bytes': len(raw)}), flush=True)
        save(folder / 'authored_ground.json', {'assets': ground.assets, 'footprints': ground.boxes,
                                              'boundary_vertices': ground.vertices.tolist()})
    if args.publish:
        material_id = ident('base-terrain-grass')
        for start in range(0, len(keys), 64):
            current = (args.world / 'store/active').read_text().strip()
            index = read(args.world / 'store/revisions' / current)
            operations = []
            if material_id not in index['materials']:
                operations.append({'kind': 'material', 'value': {'id': material_id, 'name': 'Geographical grass',
                    'base_color': [.25, .36, .17, 1], 'metallic': 0, 'roughness': 1, 'alpha': 'opaque',
                    'alpha_cutoff': .5, 'surface': 'grass', 'max_size': 1024,
                    'textures': {k: None for k in ('base', 'normal', 'orm', 'ao', 'roughness', 'metallic')}}})
            done = []
            for i, j in keys[start:start+64]:
                key = f'{i},{j}'
                rec = manifest['regions'][key]
                aid, pid = ident('asset:'+key), ident('placement:'+key)
                if aid in index['assets'] and any(p['id'] == pid for p in index['placements']):
                    rec['state'] = 'published'
                    continue
                x0, y0, x1, y1 = rec['bounds_local']
                operations += [{'kind': 'asset', 'value': {'id': aid, 'glb': f'region_{i}_{j}.glb',
                                'materials': [material_id], 'collision': 'mesh', 'lod': None, 'cast_shadow': True}},
                               {'kind': 'placement', 'value': {'id': pid, 'asset': aid,
                                'position_m': [(x0+x1)/2, (y0+y1)/2, 0], 'rotation_xyzw': [0, 0, 0, 1], 'scale': 1}}]
                done.append(key)
            if operations:
                packet = folder / 'publish.json'
                save(packet, {'version': 2, 'world': world['id'],
                              'kind': 'transaction', 'operations': operations})
                digest = revision.change(args.world / 'store', current, delta=packet, tools=args.tools,
                                         cancel=args.cancel, cache=ROOT / 'build/assetc-cache')
                for key in done: manifest['regions'][key].update({'state': 'published', 'revision': digest})
                print(json.dumps({'published_regions': len(done), 'revision': digest}), flush=True)
            save(path, manifest)
    manifest['runs'].append({'extent_m': args.extent, 'regions_requested': len(keys),
                             'elapsed_s': time.monotonic()-started})
    save(path, manifest)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--world', type=Path, required=True)
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--fine', type=Path)
    p.add_argument('--extent', type=int, help='progressive gate extent in metres; omit for full envelope')
    p.add_argument('--publish', action='store_true')
    p.add_argument('--tools', type=Path, default=ROOT / 'build/tools')
    p.add_argument('--cancel', type=Path)
    run(p.parse_args())
