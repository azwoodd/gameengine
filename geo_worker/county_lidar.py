"""Environment Agency 1 m LiDAR terrain (DTM) for the whole of Greater Manchester.

Uses the same Defra catalogue search and product as acquire.py. Only the archives are kept (the GeoTIFF
inside is read directly from them), downloads resume, and every archive is checked before it counts.
  python -B geo_worker/county_lidar.py --boundary data/cache/playable/boundary/greater_manchester.geojson \
      --cache data/cache/ea-county          (lists tiles and total size; add --download to fetch)
Contains Environment Agency information (c) Environment Agency and database right; Open Government Licence v3.0.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import time

import shapely
from shapely.geometry import shape

from acquire import EA_SEARCH, request, session, sha256_file, _zip_ok
from playable_sources import save

PRODUCT, YEAR = 'lidar_composite_dtm', '2022'  # the survey Castlefield already uses


def search_area(boundary):
    """The county outline, loosely simplified, as the WGS84 polygon the catalogue wants."""
    from pyproj import Transformer
    document = json.loads(boundary.read_text(encoding='utf-8-sig'))
    geometry = document.get('geometry') or document['features'][0]['geometry']
    county = shape(geometry)
    if county.bounds[0] < 1000: raise ValueError('boundary is expected in British National Grid metres')
    outline = county.buffer(300).simplify(250)
    if outline.geom_type != 'Polygon': outline = outline.convex_hull
    to_wgs = Transformer.from_crs(27700, 4326, always_xy=True).transform
    ring = [list(to_wgs(x, y)) for x, y in shapely.get_coordinates(outline.exterior)]
    return county, {'type': 'Polygon', 'coordinates': [ring]}


def catalogue(s, aoi):
    reply = request(s, 'POST', EA_SEARCH, data=json.dumps(aoi), headers={'Content-Type': 'application/geo+json'})
    hits = [x for x in reply.json()['results'] if x['product']['id'] == PRODUCT and x['resolution']['id'] == '1'
            and str(x['year']['id']) == YEAR]
    if not hits: raise ValueError(f'no {PRODUCT} {YEAR} 1 m tiles found')
    tiles = {x['tile']['label']: x['uri'] for x in hits}
    for label in tiles:  # it becomes part of a file name
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', label): raise ValueError(f'unexpected tile name: {label!r}')
    return sorted(tiles.items())


def size_of(s, url):
    with request(s, 'GET', url, stream=True, timeout=300) as reply:  # headers only; the body is not read
        return int(reply.headers.get('Content-Length') or 0)


def fetch(s, url, path, attempts=4, pause=15):
    """Download one archive, starting it again if the connection stalls partway."""
    for attempt in range(1, attempts + 1):
        try:
            return fetch_once(s, url, path)
        except Exception as error:
            if attempt == attempts: raise
            print(json.dumps({'retry': path.name, 'attempt': attempt, 'error': type(error).__name__}), flush=True)
            time.sleep(pause * attempt)


def fetch_once(s, url, path):
    part = path.with_suffix('.part')
    with request(s, 'GET', url, stream=True, timeout=900) as reply:
        total = int(reply.headers.get('Content-Length') or 0)
        got = 0
        with open(part, 'wb') as out:
            for block in reply.iter_content(1 << 20):
                out.write(block)
                got += len(block)
    if total and got != total: raise ValueError(f'{path.name}: incomplete ({got} of {total} bytes)')
    if not _zip_ok(part): raise ValueError(f'{path.name}: damaged archive')
    part.replace(path)


def run(args):
    started = time.monotonic()
    args.cache.mkdir(parents=True, exist_ok=True)
    county, aoi = search_area(args.boundary)
    s = session()
    tiles = catalogue(s, aoi)
    index_path = args.cache / 'index.json'
    index = json.loads(index_path.read_text(encoding='utf-8')) if index_path.exists() else {
        'search_url': EA_SEARCH, 'product': PRODUCT, 'year': YEAR, 'resolution_m': 1, 'tiles': {},
        'attribution': '(c) Environment Agency copyright and/or database right. Open Government Licence v3.0.'}
    if not args.download:
        total = 0
        for number, (label, url) in enumerate(tiles, 1):
            total += size_of(s, url)
            if number % 10 == 0: print(json.dumps({'sized': number, 'of': len(tiles)}), flush=True)
        print(json.dumps({'tiles': len(tiles), 'bytes': total, 'gib': round(total / 2**30, 2)}))
        return
    for number, (label, url) in enumerate(tiles, 1):
        if args.cancel and args.cancel.exists(): raise InterruptedError('cancelled; finished tiles are kept')
        path = args.cache / f'{PRODUCT}-{YEAR}-1m-{label}.zip'
        known = index['tiles'].get(label)
        if not (known and path.exists() and path.stat().st_size == known['bytes']):
            if shutil.disk_usage(args.cache).free < 20 << 30: raise ValueError('less than 20 GiB free: stopping')
            if sum(t['bytes'] for t in index['tiles'].values()) > args.max_gib * 2**30:
                raise ValueError(f'more than {args.max_gib} GiB downloaded: stopping to check with the owner')
            if not (path.exists() and _zip_ok(path)):
                fetch(s, url, path)
            index['tiles'][label] = {'archive': path.name, 'bytes': path.stat().st_size,
                                     'sha256': sha256_file(path), 'uri': url}
            save(index_path, index)
        print(json.dumps({'tile': label, 'done': number, 'of': len(tiles),
                          'mib': round(sum(t['bytes'] for t in index['tiles'].values()) / 2**20)}), flush=True)
    print(json.dumps({'tiles': len(tiles), 'bytes': sum(t['bytes'] for t in index['tiles'].values()),
                      'seconds': round(time.monotonic() - started)}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--boundary', type=Path, required=True)
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--download', action='store_true')
    p.add_argument('--cancel', type=Path)
    p.add_argument('--max-gib', type=float, default=8.0)
    run(p.parse_args())
