"""County infrastructure cache: exact GeoParquet footer selection, bounded batches, SQLite RTree.

Preserves unsimplified geometries and road level/bridge/connectivity metadata.
Every release file's footer is checked: preview first-row heuristics are not a
coverage guarantee. Completed row groups resume transactionally after cancellation.
Run under scripts/guard.py; this does not modify any published world.
"""
import argparse
import io
import json
from pathlib import Path
import shutil
import sqlite3
import time

import acquire
from playable_sources import CheckedRangeFile, save

KEEP = ['id', 'geometry', 'bbox', 'subtype', 'class', 'subclass', 'names', 'sources',
        'connectors', 'road_flags', 'rail_flags', 'level_rules', 'width_rules', 'road_surface',
        'road_access_restrictions', 'road_lanes', 'height', 'num_floors', 'source_tags']

# Broad, explicit development envelope covering Castlefield, the commercial
# centre, Northern Quarter, Ancoats and adjoining inner-city streets. Not an
# administrative definition of "city centre".
CITY_BOUNDS = [382000, 396500, 386500, 400500]


def import_buildings(db, folder, destination):
    import shapely
    record = json.loads((folder/'selection.json').read_text())
    source = folder/'features.jsonl'
    if acquire.sha256_file(source) != record['features_sha256']:
        raise ValueError('building preview digest mismatch')
    b = record['bbox_bng']
    if not (b[0] <= CITY_BOUNDS[0] and b[1] <= CITY_BOUNDS[1] and b[2] >= CITY_BOUNDS[2] and b[3] >= CITY_BOUNDS[3]):
        raise ValueError('building cache does not cover city-centre envelope')
    extent = shapely.box(*CITY_BOUNDS)
    count = 0
    with db, source.open(encoding='utf-8') as stream:
        for line in stream:
            f = json.loads(line)
            geom = shapely.from_wkt(f['wkt'])
            if not geom.intersects(extent): continue
            props = json.dumps(f['p'], separators=(',', ':'), allow_nan=False)
            old = db.execute('SELECT rowid,geometry,properties FROM features WHERE dataset=? AND fid=?',
                             ('buildings/building', f['id'])).fetchone()
            raw = shapely.to_wkb(geom)
            if old:
                if (old[1], old[2]) != (raw, props): raise ValueError('building cache changed')
            else:
                cursor = db.execute('INSERT INTO features(dataset,fid,geometry,properties) VALUES(?,?,?,?)',
                                    ('buildings/building', f['id'], raw, props))
                x0,y0,x1,y1 = geom.bounds
                db.execute('INSERT INTO bounds VALUES(?,?,?,?,?)', (cursor.lastrowid,x0,x1,y0,y1))
            count += 1
    save(destination/'buildings-building-selection.json', {
        'source': str(source), 'source_sha256': record['features_sha256'], 'release': record['release'],
        'bounds_bng': CITY_BOUNDS, 'features': count, 'complete': True,
        'geometry_note': 'Reused preview footprints, simplified by 1 m upstream; blockout reference only.',
        'height_note': 'Retained Overture height/floor count where present; missing heights require labelled estimates.',
        'licence': record['licence']})
    return count


def database(path, config):
    db = sqlite3.connect(path)
    db.executescript('''
      PRAGMA journal_mode=WAL;
      PRAGMA synchronous=FULL;
      PRAGMA cache_size=-16384;
      CREATE TABLE IF NOT EXISTS config(value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS files(key TEXT PRIMARY KEY, etag TEXT, bytes INTEGER, groups_json TEXT);
      CREATE TABLE IF NOT EXISTS completed(key TEXT, rg INTEGER, count INTEGER, PRIMARY KEY(key,rg));
      CREATE TABLE IF NOT EXISTS features(rowid INTEGER PRIMARY KEY, dataset TEXT, fid TEXT,
        geometry BLOB, properties TEXT, UNIQUE(dataset,fid));
      CREATE VIRTUAL TABLE IF NOT EXISTS bounds USING rtree(rowid,minx,maxx,miny,maxy);
    ''')
    encoded = json.dumps(config, sort_keys=True)
    old = db.execute('SELECT value FROM config').fetchone()
    if old and old[0] != encoded:
        db.close()
        raise ValueError('cache configuration differs; use a new cache directory')
    if not old:
        db.execute('INSERT INTO config VALUES(?)', (encoded,))
        db.commit()
    return db


def intersecting_groups(metadata, bbox):
    if metadata.num_row_groups == 0: return []
    names = [metadata.row_group(0).column(c).path_in_schema for c in range(metadata.num_columns)]
    indices = [names.index(n) for n in ('bbox.xmin', 'bbox.ymin', 'bbox.xmax', 'bbox.ymax')]
    hits = []
    for r in range(metadata.num_row_groups):
        stats = [metadata.row_group(r).column(c).statistics for c in indices]
        # Missing statistics require reading, never silently skipping coverage.
        if any(s is None or not s.has_min_max for s in stats):
            hits.append(r)
        elif acquire.intersects((stats[0].min, stats[1].min, stats[2].max, stats[3].max), bbox):
            hits.append(r)
    return hits


def run(args):
    import numpy as np
    import pyarrow.parquet as pq
    import shapely
    from pyproj import Transformer
    started = time.monotonic()
    boundary = json.loads(args.boundary.read_text(encoding='utf-8'))
    # Context beyond the playable border retains crossings whose source ends lie outside.
    box = [v + (-250 if k < 2 else 250) for k, v in enumerate(boundary['bounds_bng'])]
    ll = acquire.bng_to_wgs84_bbox(box)
    args.cache.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(args.cache).free < 2 << 30: raise ValueError('need 2 GiB free for infrastructure cache')
    config = {'version': 1, 'release': args.release, 'bounds_bng': box, 'bbox_wgs84': ll,
              'crs': 'EPSG:27700', 'geometry': 'unsimplified', 'columns': KEEP}
    db = database(args.cache / 'features.sqlite', config)
    transform = Transformer.from_crs(4326, 27700, always_xy=True)
    def bng(coords):
        return np.stack(transform.transform(coords[:, 0], coords[:, 1]), axis=1)
    s, transferred = acquire.session(), [0]
    totals = {}
    try:
        for dataset in args.dataset:
            theme, typ = dataset.split('/')
            files = acquire.s3_list(s, f'release/{args.release}/theme={theme}/type={typ}/')
            if not files: raise ValueError(f'no files in frozen release for {dataset}')
            # Fetch known local hits first so downstream inspection can start;
            # still inspect every other footer before declaring coverage complete.
            hint = Path(__file__).resolve().parents[1]/'data/cache/preview/overture'/args.release/f'{theme}-{typ}'/'selection.json'
            known = {f['key'] for f in json.loads(hint.read_text())['selected']} if hint.exists() else set()
            files.sort(key=lambda f: (f['key'] not in known, f['key']))
            save(args.cache / f'{theme}-{typ}-listing.json', files)
            for number, file in enumerate(files):
                if args.cancel and args.cancel.exists(): raise InterruptedError('cancelled; resume is safe')
                key = file['key']
                previous = db.execute('SELECT etag,bytes,groups_json FROM files WHERE key=?', (key,)).fetchone()
                if previous and (previous[0], previous[1]) != (file['etag'], file['size']):
                    raise ValueError('frozen source changed; use a new cache')
                completed = {r[0] for r in db.execute('SELECT rg FROM completed WHERE key=?', (key,))}
                if previous and set(json.loads(previous[2])) <= completed: continue
                stream = io.BufferedReader(CheckedRangeFile(s, f'{acquire.OVERTURE}/{key}', file['size'], transferred),
                                           buffer_size=1 << 20)
                with stream:
                    pf = pq.ParquetFile(stream)
                    groups = intersecting_groups(pf.metadata, ll)
                    with db:
                        db.execute('INSERT OR REPLACE INTO files VALUES(?,?,?,?)',
                                   (key, file['etag'], file['size'], json.dumps(groups)))
                    columns = [c for c in KEEP if c in pf.schema_arrow.names]
                    for rg in groups:
                        if rg in completed: continue
                        count = 0
                        with db:
                            for batch in pf.iter_batches(batch_size=512, row_groups=[rg], columns=columns,
                                                         use_threads=False):
                                if args.cancel and args.cancel.exists(): raise InterruptedError('cancel requested')
                                for record in batch.to_pylist():
                                    b = record['bbox']
                                    if not acquire.intersects((b['xmin'], b['ymin'], b['xmax'], b['ymax']), ll): continue
                                    geom = shapely.transform(shapely.from_wkb(record.pop('geometry')), bng)
                                    if geom.is_empty or not acquire.intersects(geom.bounds, box): continue
                                    if not geom.is_valid: geom = shapely.make_valid(geom)
                                    props = json.dumps(acquire._jsonable(record), separators=(',', ':'), allow_nan=False)
                                    raw = shapely.to_wkb(geom)
                                    existing = db.execute('SELECT rowid,geometry,properties FROM features WHERE dataset=? AND fid=?',
                                                          (dataset, record['id'])).fetchone()
                                    if existing:
                                        if existing[1] != raw or existing[2] != props:
                                            raise ValueError('conflicting duplicate source ID')
                                        continue
                                    cursor = db.execute('INSERT INTO features(dataset,fid,geometry,properties) VALUES(?,?,?,?)',
                                                        (dataset, record['id'], raw, props))
                                    x0,y0,x1,y1 = geom.bounds
                                    db.execute('INSERT INTO bounds VALUES(?,?,?,?,?)', (cursor.lastrowid,x0,x1,y0,y1))
                                    count += 1
                            db.execute('INSERT INTO completed VALUES(?,?,?)', (key, rg, count))
                        print(json.dumps({'dataset': dataset, 'file': number+1, 'files': len(files),
                                          'row_group': rg, 'features_added': count, 'bytes': transferred[0]}), flush=True)
                if number % 10 == 0:
                    print(json.dumps({'dataset': dataset, 'footers_checked': number+1, 'files': len(files),
                                      'bytes': transferred[0]}), flush=True)
            totals[dataset] = db.execute('SELECT count(*) FROM features WHERE dataset=?', (dataset,)).fetchone()[0]
            record = {**config, 'dataset': dataset, 'features': totals[dataset], 'files_checked': len(files),
                      'complete': True, 'source': acquire.OVERTURE,
                      'attribution': '© OpenStreetMap contributors, Overture Maps Foundation',
                      'licence': 'ODbL 1.0 for transportation; base source licences retained in per-feature sources',
                      'licence_reference': 'https://docs.overturemaps.org/attribution/'}
            save(args.cache / f'{theme}-{typ}-selection.json', record)
        if args.preview_buildings:
            totals['buildings/building'] = import_buildings(db, args.preview_buildings, args.cache)
        db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    finally:
        db.close()
    report = {'features': totals, 'elapsed_s': time.monotonic()-started,
              'bytes_transferred': transferred[0], 'database_bytes': (args.cache/'features.sqlite').stat().st_size,
              'database_sha256': acquire.sha256_file(args.cache/'features.sqlite')}
    save(args.cache / 'acquisition-report.json', report)
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--boundary', type=Path, required=True)
    p.add_argument('--release', default='2026-11-18.0')
    p.add_argument('--dataset', action='append', choices=['transportation/segment','base/water','buildings/building'], default=[])
    p.add_argument('--preview-buildings', type=Path, help='reuse verified city-centre building footprints')
    p.add_argument('--cancel', type=Path)
    run(p.parse_args())
