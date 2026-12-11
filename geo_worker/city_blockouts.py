"""Bounded city-centre building blockouts in a separate county-world copy.

Uses the existing geographic building planner and blockout mesher. A 500 m
group owns each whole footprint by centroid; grouped meshes retain a
per-building source catalogue for later individual authoring. Buildings stand
on the published terrain. Never Publish All.
"""
import argparse
import gc
import hashlib
import json
import math
from pathlib import Path
import shutil
import sqlite3
import sys
import time
import uuid

import numpy as np
import shapely
from shapely.affinity import translate
import buildings
from common import MaterialTable, MeshBuilder
from glb import MAX_VERTS_PER_PRIMITIVE
from playable import read, ROOT
from playable_sources import atomic, save
from sources import Feature
import acquire
import revision

NS = uuid.UUID('d0953cd5-17ca-4f84-a6b2-46927e5bd074')
def ident(text): return str(uuid.uuid5(NS, text))


def fork(source, target):
    if source.resolve() == target.resolve() or target.resolve().is_relative_to(source.resolve()):
        raise ValueError('a separate urban world folder is required')
    active = (source/'store/active').read_text().strip()
    marker = target/'URBAN_COPY.json'
    if target.exists() and not marker.exists(): raise ValueError('destination exists without urban-copy marker')
    target.mkdir(parents=True, exist_ok=True)
    if marker.exists():
        info = read(marker)
        if info['source'] != str(source.resolve()) or info['baseline'] != active:
            raise ValueError('source changed; do not overwrite an existing urban copy')
        if info.get('complete'): return info
    info = {'source': str(source.resolve()), 'baseline': active, 'complete': False}
    save(marker, info)
    if shutil.disk_usage(target).free < 5 << 30: raise ValueError('need 5 GiB free to preserve the county copy')
    for folder in ('source', 'store/objects', 'store/revisions'):
        for src in (source/folder).rglob('*'):
            if not src.is_file(): continue
            dst = target/src.relative_to(source)
            if not dst.exists() or acquire.sha256_file(dst) != acquire.sha256_file(src):
                atomic(dst, src.read_bytes())
    for src in source.glob('*.json'):
        if src.name != 'URBAN_COPY.json': atomic(target/src.name, src.read_bytes())
    if (source/'store/active').read_text().strip() != active: raise ValueError('source changed during copy')
    revision.verify(target/'store', active)
    atomic(target/'store/active', (active+'\n').encode())
    info['complete'] = True
    save(marker, info)
    return info


def copied(source, target):
    """The finished copy of `source` at `target`, checked without copying anything."""
    if source.resolve() == target.resolve() or target.resolve().is_relative_to(source.resolve()):
        raise ValueError('a separate urban world folder is required')
    marker = target/'URBAN_COPY.json'
    if not marker.exists(): raise ValueError('not an urban copy: no URBAN_COPY.json')
    info = read(marker)
    if info.get('source') != str(source.resolve()): raise ValueError('this world was copied from another source')
    if not info.get('complete'): raise ValueError('the copy never finished')
    if not (target/'store/revisions'/info['baseline']).exists(): raise ValueError('the copy lost its baseline')
    # As fork() refuses: the copy stands for the source as it was, so the source must not have moved on. (The store
    # itself is re-verified by every revision.change() that publishes into it.)
    if (source/'store/active').read_text().strip() != info['baseline']: raise ValueError('source changed since the copy')
    return info


class Terrain:
    def __init__(self, heights): self.heights = heights
    def bilinear(self, x, y):
        result = self.heights(x,y)
        if not np.isfinite(result).all(): raise ValueError('missing terrain underneath building')
        return result


def merge(destination, source, material):
    for positions,normals,uvs,indices,count in source.parts.values():
        name, number = material, 0
        while name in destination.parts and destination.parts[name][4]+count > MAX_VERTS_PER_PRIMITIVE:
            number += 1
            name = f'{material}#{number}'
        destination.add(name, np.concatenate(positions)+source.origin,
                        np.concatenate(normals), np.concatenate(uvs)*source.mt.tile_m('concrete'),
                        np.concatenate(indices))


def run(args):
    from infrastructure import BaseSurface, Sources, make_grading  # infrastructure imports fork() from here
    start = time.monotonic()
    # --regrade works on a world that already has blocks, standing them on its graded ground.
    info = copied(args.source, args.world) if args.regrade else fork(args.source, args.world)
    world = read(args.world/'world.json')
    footprints = read(args.world/'source/playable/authored_ground.json')['footprints']
    exclusion = shapely.union_all([shapely.box(*b) for b in footprints])
    surface = BaseSurface(args.world/'source/playable',
                          read(args.world/'source/playable/generation.json')['regions'])
    ground = surface.height
    graded = None
    if args.regrade:
        roads = read(args.world/'source/urban/generation.json')
        if not roads.get('graded'): raise ValueError('this world has no graded squares')
        graded = make_grading(world, surface.regions, surface, Sources(args.cache, world), exclusion,
                              roads['graded'], args.dtm)
        ground = lambda xy: np.where(np.isfinite(surface.height(xy)), graded.height(xy), np.nan)
    height = Terrain(lambda x,y: ground(np.column_stack([np.ravel(x),np.ravel(y)])).reshape(np.shape(x)))
    selection = read(args.cache/'buildings-building-selection.json')
    if not selection.get('complete'): raise ValueError('incomplete city building source')
    folder = args.world/'source/urban-buildings'
    folder.mkdir(exist_ok=True)
    path = folder/'generation.json'
    inputs = {'source_sha256': selection['source_sha256'], 'baseline': info['baseline'],
              'city_bounds_bng': selection['bounds_bng'], 'group_m': args.group, 'version': 2}
    if args.regrade:
        manifest = read(path)
        same = lambda a: {k: v for k, v in a.items() if k != 'baseline'}  # the copy has its own baseline
        if same(manifest['inputs']) != same(inputs): raise ValueError('blockout inputs changed; explicit rebuild required')
        stamp = sorted(read(args.world/'source/urban/generation.json')['graded'])
        if manifest.get('graded') != stamp:
            for record in manifest['groups'].values(): record['sha256'] = None
            manifest['graded'] = stamp
    else:
        manifest = read(path) if path.exists() else {'inputs': inputs, 'groups': {}}
        if manifest['inputs'] != inputs: raise ValueError('blockout inputs changed; explicit rebuild required')
    db = sqlite3.connect(f'file:{(args.cache/"features.sqlite").as_posix()}?mode=ro', uri=True)
    # Only lightweight identifiers are retained globally; geometry is loaded one
    # group at a time, never the entire county or a Blender scene.
    owners, preserved = {}, 0
    for fid, raw in db.execute('SELECT fid,geometry FROM features WHERE dataset=? ORDER BY fid', ('buildings/building',)):
        geom = translate(shapely.from_wkb(raw), -world['origin_e'], -world['origin_n'])
        if geom.is_empty or geom.geom_type not in ('Polygon','MultiPolygon'): continue
        if geom.intersects(exclusion):
            preserved += 1
            continue
        c = geom.centroid
        owners.setdefault((math.floor(c.x/args.group),math.floor(c.y/args.group)),[]).append(fid)
    mt = MaterialTable()
    no_ground = 0
    for i,j in sorted(owners):
        key = f'{i},{j}'
        target = folder/f'buildings_{i}_{j}.glb'
        prior = manifest['groups'].get(key,{})
        if target.exists() and acquire.sha256_file(target) == prior.get('sha256'): continue
        if args.cancel and args.cancel.exists(): raise InterruptedError('blockout generation cancelled safely')
        mb = MeshBuilder(mt,[(i+.5)*args.group,(j+.5)*args.group,0])
        catalogue = []
        for fid in owners[(i,j)]:
            raw, props = db.execute('SELECT geometry,properties FROM features WHERE dataset=? AND fid=?',
                                   ('buildings/building',fid)).fetchone()
            geom = translate(shapely.from_wkb(raw),-world['origin_e'],-world['origin_n'])
            try:
                plan = buildings.plan(Feature('overture',fid,'building',geom,json.loads(props)),height,None)
            except ValueError:  # no published terrain under part of it
                no_ground += 1
                continue
            if plan is None: continue
            merge(mb,buildings.blockout_mesh(plan,mt,mb.origin),'concrete')
            catalogue.append({'id':fid,'height_m':plan.height,'height_method':plan.method,
                              'bounds_local':list(geom.bounds),'ground_m':plan.ground_min})
        if mb.empty(): continue
        lo,hi = mb.bounds()
        if max(hi[:2]-lo[:2]) > 1800: raise ValueError('building group exceeds streaming overlap budget')
        raw,names = mb.glb()
        atomic(target,raw)
        save(folder/f'buildings_{i}_{j}.json',catalogue)
        manifest['groups'][key] = {'sha256':hashlib.sha256(raw).hexdigest(),'buildings':len(catalogue),
                                    'parts':len(names),'bytes':len(raw),'origin':mb.origin.tolist(),'state':'generated'}
        save(path,manifest)
        print(json.dumps({'group':key,'buildings':len(catalogue),'bytes':len(raw)}),flush=True)
    db.close()
    manifest.update({'preserved_footprints': preserved, 'skipped_without_ground': no_ground})
    graded = ground = height = None  # free the survey before publishing
    gc.collect()
    if args.publish:
        material = ident('concrete')
        groups = list(manifest['groups'])
        for start_group in range(0,len(groups),128):
            current = (args.world/'store/active').read_text().strip()
            index = read(args.world/'store/revisions'/current)
            operations, done = [], []
            if material not in index['materials']:
                operations.append({'kind':'material','value':{'id':material,'name':'City building blockout',
                    'base_color':[.46,.43,.39,1],'metallic':0,'roughness':1,'alpha':'opaque','alpha_cutoff':.5,
                    'surface':'concrete','max_size':1024,
                    'textures':{k:None for k in ('base','normal','orm','ao','roughness','metallic')},
                    'variation':{'macro':.12,'wear':0,'damp':0,'detail':.15,'scale_m':20,'seed':21}}})
            for key in groups[start_group:start_group+128]:
                rec = manifest['groups'][key]
                aid,pid = ident('asset:'+key),ident('placement:'+key)
                if rec.get('published_sha256') == rec['sha256'] and aid in index['assets']: continue
                i,j = map(int,key.split(','))
                operations += [{'kind':'asset','value':{'id':aid,'glb':f'urban-buildings/buildings_{i}_{j}.glb',
                                  'materials':[material]*rec['parts'],'collision':'mesh',
                                  'lod':{'ratios':[.5,.2],'max_error':.005},'cast_shadow':True}},
                               {'kind':'placement','value':{'id':pid,'asset':aid,'position_m':rec['origin'],
                                  'rotation_xyzw':[0,0,0,1],'scale':1}}]
                done.append(key)
            if done:
                delta = args.world/'source/urban-buildings.delta.json'
                save(delta,{'version':2,'world':world['id'],'kind':'transaction','operations':operations})
                digest = revision.change(args.world/'store',current,delta=delta,tools=ROOT/'build/tools',
                                          cancel=args.cancel,cache=ROOT/'build/assetc-cache')
                for key in done:
                    rec = manifest['groups'][key]
                    rec.update({'state':'published','published_sha256':rec['sha256'],'revision':digest})
                save(path,manifest)
                print(json.dumps({'published_groups':len(done),'revision':digest}),flush=True)
    manifest['elapsed_s'] = time.monotonic()-start
    save(path,manifest)
    print(json.dumps({'groups':len(manifest['groups']),
                      'buildings':sum(g['buildings'] for g in manifest['groups'].values()),
                      'preserved_footprints':preserved,'skipped_without_ground':no_ground}),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--world',type=Path,required=True)
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--group',type=int,default=500)
    p.add_argument('--cancel',type=Path)
    p.add_argument('--publish',action='store_true')
    p.add_argument('--regrade',action='store_true',help='stand existing blocks on the graded ground')
    p.add_argument('--dtm',type=Path,default=ROOT/'data/cache/ea-county')
    run(p.parse_args())
