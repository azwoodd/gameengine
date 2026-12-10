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
from playable_sources import atomic, save, dbf_records, polygon_at, BOROUGHS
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
# Elevation tint only (not land-cover data): ground above this height above sea level uses the upland material.
UPLAND_ODN_M = 300
RECIPE = {'step_m': STEP, 'upland_odn_m': UPLAND_ODN_M, 'uv': 'region-metres', 'version': 2}
# Visual detail levels for distant regions; borders stay locked, collision keeps full detail.
LOD = {'ratios': [0.35, 0.12, 0.04], 'max_error': 0.008}
MATERIALS = {'grass': ('base-terrain-grass', 'Base terrain grass', [.19, .28, .09, 1]),
             'moor': ('base-terrain-moor', 'Base terrain upland', [.27, .23, .11, 1])}
# Surface detail only: the colour is flat because the available grass photograph is mostly bare soil.
GRASS_TEXTURES = {'normal': 'tex/grass/sparse_grass_nor_gl_2k.png', 'orm': 'tex/grass/sparse_grass_arm_2k.jpg'}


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


def authored_signature(ground, bounds, reach=101):
    """What authored ground shapes this region: outline edges within the 100 m blend (plus the half metre used for
    normals) and footprints that close. Empty where there are none. A changed value means regenerate."""
    x0, y0, x1, y1 = bounds[0]-reach, bounds[1]-reach, bounds[2]+reach, bounds[3]+reach
    low, high = ground.edges[:, :, :2].min(axis=1), ground.edges[:, :, :2].max(axis=1)  # edges are axis-aligned
    use = (high[:, 0] >= x0) & (low[:, 0] <= x1) & (high[:, 1] >= y0) & (low[:, 1] <= y1)
    edges = sorted(sorted(np.round(e, 4).tolist()) for e in ground.edges[use])
    boxes = sorted([round(float(c), 4) for c in b] for b in ground.boxes
                   if b[2] > x0 and b[0] < x1 and b[3] > y0 and b[1] < y1)
    if not edges and not boxes: return ''
    return hashlib.sha256(json.dumps([edges, boxes]).encode()).hexdigest()


def check_mode(refine, before, ground):
    """Only --refine may run once ground has been authored since the copy: a plain run would keep the regions
    built against the old ground and build any missing ones against the new."""
    everywhere = [-1e9, -1e9, 1e9, 1e9]
    if not refine and authored_signature(before, everywhere) != authored_signature(ground, everywhere):
        raise ValueError('ground has been authored since this county was copied; run with --refine')


def needs_refine(old, signature, before_signature):
    """Rebuild this region? An unfinished record always; a finished one if the ground around it changed.
    Records made before signatures existed were built from the original ground (before_signature)."""
    if not old: return False
    if old.get('state') not in ('generated', 'published', 'authored'): return True
    return old.get('authored', before_signature) != signature


def removed(rec):
    """True when authored ground covers the whole region, so its base terrain comes out of the world.
    A record without a mesh for any other reason is unfinished and must never delete published ground."""
    if rec.get('sha256'): return False
    if rec.get('state') != 'authored':
        raise ValueError(f"region is {rec.get('state')!r} with no mesh; generate it before publishing")
    return True


def region_mesh(bounds, heights, ground, upland_local=math.inf):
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
    # Only regions that reach the authored footprint need the per-quad checks; the
    # rest of the county is a plain lattice (same vertex order either way).
    a, b, c, d = ground.bounds
    near = x1 >= a-1e-5 and x0 <= c+1e-5 and y1 >= b-1e-5 and y0 <= d+1e-5
    for y in np.arange(y0, y1, STEP):
        for x in np.arange(x0, x1, STEP):
            if near and ground.inside(np.array([x+STEP/2]), np.array([y+STEP/2]))[0]: continue
            corners = [(x, y), (x+STEP, y), (x+STEP, y+STEP), (x, y+STEP)]
            ring = []
            for p, q in zip(corners, corners[1:]+corners[:1]):
                ring.append(p)
                if not near: continue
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
    if not verts: return None, [], []
    xy = np.asarray(verts)
    z = heights(xy[:, 0], xy[:, 1])
    dx = (heights(xy[:, 0]+.5, xy[:, 1])-heights(xy[:, 0]-.5, xy[:, 1]))
    dy = (heights(xy[:, 0], xy[:, 1]+.5)-heights(xy[:, 0], xy[:, 1]-.5))
    normals = np.stack([-dx, -dy, np.ones(len(z))], axis=1)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    mb = MeshBuilder(MaterialTable(), [(x0+x1)/2, (y0+y1)/2, 0])
    points = np.column_stack([xy, z])
    # Texture metres from the region corner: small numbers for precision, and 2 m tiles
    # repeat a whole number of times across 1 km so neighbours line up.
    uv = xy - np.floor(np.array([x0, y0]) / REGION) * REGION
    tri = np.asarray(tris)
    high = z[tri].mean(axis=1) > upland_local
    for name, use in (('grass', ~high), ('moor', high)):
        if not use.any(): continue
        ids, local = np.unique(tri[use], return_inverse=True)
        mb.add(name, points[ids], normals[ids], uv[ids], local.ravel())
    raw, names = mb.glb()
    return raw, [float(z.min()), float(z.max())], names


def material_value(source_dir, name):
    key, label, colour = MATERIALS[name]
    textured = all((source_dir / v).is_file() for v in GRASS_TEXTURES.values())
    value = {'id': ident(key), 'name': label, 'base_color': colour, 'metallic': 0,
             'roughness': 1, 'alpha': 'opaque', 'alpha_cutoff': .5, 'surface': 'grass', 'max_size': 1024,
             'textures': {k: (GRASS_TEXTURES.get(k) if textured else None)
                          for k in ('base', 'normal', 'orm', 'ao', 'roughness', 'metallic')}}
    if textured:  # world-space patchiness hides the 2 m texture repeat over open fields
        value['variation'] = {'macro': .6, 'wear': 0, 'damp': 0, 'detail': .3, 'scale_m': 60, 'seed': 7}
    return value


def publish(args, world, folder, path, manifest, keys):
    """Bounded transactions through the normal compiler; a region already published as generated is skipped."""
    source_dir = args.world / 'source'
    first = True
    for start in range(0, len(keys), args.batch):
        current = (args.world / 'store/active').read_text().strip()
        index = read(args.world / 'store/revisions' / current)
        placed = {p['id'] for p in index['placements']}
        operations, done = [], []
        for i, j in keys[start:start+args.batch]:
            key = f'{i},{j}'
            rec = manifest['regions'].get(key)
            if rec is None: continue  # refine never creates regions that were not generated
            aid, pid = ident('asset:'+key), ident('placement:'+key)
            if removed(rec):
                if pid in placed: operations.append({'kind': 'delete', 'type': 'placement', 'id': pid})
                if aid in index['assets']: operations.append({'kind': 'delete', 'type': 'asset', 'id': aid})
                if pid in placed or aid in index['assets']: done.append(key)
                continue
            if rec.get('published_sha256') == rec['sha256'] and aid in index['assets'] and pid in placed:
                rec['state'] = 'published'
                continue
            x0, y0, x1, y1 = rec['bounds_local']
            operations += [{'kind': 'asset', 'value': {'id': aid, 'glb': f'playable/region_{i}_{j}.glb',
                            'materials': [ident(MATERIALS[n][0]) for n in rec['materials']], 'collision': 'mesh',
                            'lod': LOD, 'cast_shadow': True, 'base_terrain': True}},
                           {'kind': 'placement', 'value': {'id': pid, 'asset': aid,
                            'position_m': [(x0+x1)/2, (y0+y1)/2, 0], 'rotation_xyzw': [0, 0, 0, 1], 'scale': 1}}]
            done.append(key)
        if done:
            if first:  # materials first, so every asset in this and later batches can reference them
                operations = [{'kind': 'material', 'value': material_value(source_dir, n)} for n in MATERIALS] + operations
                first = False
            packet = source_dir / 'playable.delta.json'
            save(packet, {'version': 2, 'world': world['id'], 'kind': 'transaction', 'operations': operations})
            digest = revision.change(args.world / 'store', current, delta=packet, tools=args.tools,
                                     cancel=args.cancel, cache=ROOT / 'build/assetc-cache')
            for key in done:
                rec = manifest['regions'][key]
                if rec.get('sha256'):
                    rec.update({'state': 'published', 'revision': digest, 'published_sha256': rec['sha256']})
                else:
                    rec.update({'state': 'authored', 'revision': digest})
            print(json.dumps({'published_regions': len(done), 'done': start+len(keys[start:start+args.batch]),
                              'of': len(keys), 'revision': digest}), flush=True)
        save(path, manifest)


def borough_polygons(cache):
    base = cache / 'boundary/district_borough_unitary_region'
    found = {}
    for row, fields in dbf_records(base.with_suffix('.dbf')):
        for code in set(fields.values()) & BOROUGHS.keys():
            found[code] = polygon_at(base.with_suffix('.shp'), base.with_suffix('.shx'), row)
    if found.keys() != BOROUGHS.keys(): raise ValueError('missing borough polygons')
    return found


def write_places(args, world, baseline, manifest):
    """Named travel targets for the engine, limited to generated regions. Borough entries are a point
    inside the official polygon, not a town centre."""
    index = read(args.world / 'store/revisions' / baseline)
    spawn = index['features']['spawns'][0]['position_m']
    places = [{'name': 'Castlefield (start)', 'x': spawn[0], 'y': spawn[1], 'z': spawn[2]}]
    def add(name, easting, northing, note):
        x, n = easting-world['origin_e'], northing-world['origin_n']
        if f'{math.floor(x/REGION)},{math.floor(n/REGION)}' in manifest['regions']:
            places.append({'name': name, 'x': round(x, 1), 'z': round(-n, 1),
                           'bng': [round(easting), round(northing)], 'note': note})
    polygons = borough_polygons(args.cache)
    for code, name in BOROUGHS.items():
        point = polygons[code].representative_point()
        add(name, point.x, point.y, 'point inside the borough')
    import shapely
    from shapely.ops import unary_union
    coarse, _ = load_terrain50(args.cache, world)
    county = unary_union(list(polygons.values()))
    rows, cols = np.indices(coarse.data.shape)
    e = coarse.x0 + (cols+.5)*coarse.res + world['origin_e']
    n = coarse.y1 - (rows+.5)*coarse.res + world['origin_n']
    inside = shapely.contains_xy(county, e, n)
    heights = np.where(inside, coarse.data, -np.inf)
    top = np.unravel_index(np.argmax(heights), heights.shape)
    add('Highest ground in the county', float(e[top]), float(n[top]),
        f'{heights[top]+world["h0"]:.0f} m above sea level (OS Terrain 50)')
    save(args.world / 'places.json', {'origin_bng': [world['origin_e'], world['origin_n']],
                                      'h0_odn_m': world['h0'], 'places': places})


def run(args):
    started = time.monotonic()
    if args.refine:  # works on the county world alone; the Castlefield copy may have moved on
        baseline = read(args.world / 'PLAYABLE_TERRAIN_COPY.json')
        if not baseline.get('complete'): raise ValueError('county world copy is incomplete; generate it first')
    else:
        if not args.source: raise ValueError('--source is required to generate')
        baseline = copy_world(args.source, args.world)
    world = read(args.world / 'world.json')
    boundary = read(args.cache / 'boundary/boundary.json')
    before = AuthoredGround(args.world, baseline['baseline'])
    active = (args.world / 'store/active').read_text(encoding='utf-8-sig').strip()
    ground = before
    if active != baseline['baseline']:  # has ground been authored since the copy was made?
        revision.verify(args.world / 'store', active)
        ground = AuthoredGround(args.world, active)
    check_mode(args.refine, before, ground)
    folder = args.world / 'source/playable'
    folder.mkdir(exist_ok=True)
    fine_path = args.fine
    if fine_path:
        expected = read(args.world / 'geo_sources.json')['ea']['products']['dtm']['tiles'][0]
        if acquire.sha256_file(fine_path) != expected['members'][fine_path.name]:
            raise ValueError('EA DTM hash mismatch')
    inputs = {'boundary': acquire.sha256_file(args.cache / 'boundary/boundary.json'),
              'tiles': {t['ref']: t['sha256'] for t in read(args.cache / 'terrain50/terrain50.json')['tiles']},
              'fine': acquire.sha256_file(fine_path) if fine_path else None,
              'baseline': baseline['baseline'], **RECIPE}
    path = folder / 'generation.json'
    manifest = read(path) if path.exists() else {'inputs': inputs, 'regions': {}, 'runs': []}
    if manifest['inputs'] != inputs:
        sources = ('boundary', 'tiles', 'fine', 'baseline')
        if not args.regenerate or any(manifest['inputs'][k] != inputs[k] for k in sources):
            raise ValueError('generation inputs changed; explicit migration required')
        # Same verified sources, new mesh recipe: keep the old record, regenerate, republish by stable ID.
        save(folder / f"generation.v{manifest['inputs'].get('version', 1)}.json", manifest)
        manifest = {'inputs': inputs, 'regions': {}, 'runs': manifest['runs']}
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
        made = 0
        for i, j in keys:
            if args.cancel and args.cancel.exists(): raise InterruptedError('cancel requested; completed regions retained')
            key = f'{i},{j}'
            target = folder / f'region_{i}_{j}.glb'
            old = manifest['regions'].get(key, {})
            bounds = [max(i*REGION, full[0]), max(j*REGION, full[1]),
                      min((i+1)*REGION, full[2]), min((j+1)*REGION, full[3])]
            signature = authored_signature(ground, bounds)
            if args.refine:  # only regions whose surrounding authored ground changed
                if not needs_refine(old, signature, authored_signature(before, bounds)): continue
            elif old.get('sha256') and target.exists() and acquire.sha256_file(target) == old['sha256']: continue
            if shutil.disk_usage(folder).free < 1 << 30: raise ValueError('need 1 GiB free generation headroom')
            manifest['regions'][key] = {'state': 'generating', 'bounds_local': bounds, 'authored': signature}
            save(path, manifest)
            try:
                raw, elevations, names = region_mesh(bounds, heights, ground, UPLAND_ODN_M-world['h0'])
                if raw is None:
                    manifest['regions'][key]['state'] = 'authored'
                else:
                    atomic(target, raw)
                    manifest['regions'][key].update({'state': 'generated', 'sha256': hashlib.sha256(raw).hexdigest(),
                                                     'bytes': len(raw), 'elevations_local': elevations,
                                                     'materials': names})
            except Exception as error:
                manifest['regions'][key].update({'state': 'failed', 'error': str(error)})
                save(path, manifest)
                raise
            made += 1
            if made % 64 == 0:
                save(path, manifest)
                print(json.dumps({'generated_regions': made, 'of': len(keys), 'last': key}), flush=True)
        save(folder / 'authored_ground.json', {'assets': ground.assets, 'footprints': ground.boxes,
                                              'boundary_vertices': ground.vertices.tolist()})
    save(path, manifest)
    if args.publish:
        publish(args, world, folder, path, manifest, keys)
    write_places(args, world, baseline['baseline'], manifest)
    manifest['runs'].append({'extent_m': args.extent, 'regions_requested': len(keys), 'ground_revision': active,
                             'elapsed_s': time.monotonic()-started})
    save(path, manifest)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, help='published world to copy (not needed with --refine)')
    p.add_argument('--world', type=Path, required=True)
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--fine', type=Path)
    p.add_argument('--extent', type=int, help='progressive gate extent in metres; omit for full envelope')
    p.add_argument('--publish', action='store_true')
    p.add_argument('--regenerate', action='store_true', help='accept a new mesh recipe over the same verified sources')
    p.add_argument('--refine', action='store_true',
                   help='after publishing new authored "terrain ..." ground: rebuild only the regions it touches')
    p.add_argument('--batch', type=int, default=256, help='regions per publish transaction')
    p.add_argument('--tools', type=Path, default=ROOT / 'build/tools')
    p.add_argument('--cancel', type=Path)
    run(p.parse_args())
