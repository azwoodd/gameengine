"""Resumable, terrain-only OS acquisition. Run under scripts/guard.py on Windows.

Boundary-Line districts are unioned by their official GSS codes. No geocoding,
OSM buildings or invented envelope is involved. Large archive members stream to
disk; zipfile verifies their CRC before an atomic rename.
"""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import struct
import time
import zipfile

import acquire
from preview_sources import TERRAIN50, TERRAIN50_LICENCE, grid_ref

BOUNDARY = ('https://api.os.uk/downloads/v1/products/BoundaryLine/downloads?'
            'area=GB&format=ESRI%C2%AE+Shapefile&redirect')
BOROUGHS = dict(zip((f'E080000{i:02}' for i in range(1, 11)),
                   ('Bolton', 'Bury', 'Manchester', 'Oldham', 'Rochdale',
                    'Salford', 'Stockport', 'Tameside', 'Trafford', 'Wigan')))


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + '.part')
    with part.open('wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    part.replace(path)


def save(path, value):
    atomic(path, (json.dumps(value, indent=1, allow_nan=False) + '\n').encode())


class CheckedRangeFile(acquire.RangeFile):
    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        end = self.pos + n - 1
        with acquire.request(self.s, 'GET', self.url, stream=True,
                             headers={'Range': f'bytes={self.pos}-{end}'}) as r:
            if r.status_code != 206 or r.headers.get('Content-Range') != f'bytes {self.pos}-{end}/{self.size}':
                raise ValueError('provider returned an unexpected archive range')
            data = r.raw.read(n + 1)
        if len(data) != n:
            raise ValueError('incomplete or oversized archive range')
        b[:n] = data
        self.pos += n
        self.counter[0] += n
        return n


def remote_zip(url):
    s = acquire.session()
    r = acquire.request(s, 'GET', url, stream=True, headers={'Range': 'bytes=0-0'})
    if r.status_code != 206 or not r.headers.get('Content-Range', '').startswith('bytes 0-0/'):
        raise ValueError('provider did not honour bounded range request')
    size = int(r.headers['Content-Range'].split('/')[-1])
    count = [0]
    z = zipfile.ZipFile(io.BufferedReader(CheckedRangeFile(s, r.url, size, count), buffer_size=65536))
    r.close()
    return z, r.url.split('?')[0], size, count


def dbf_records(path):
    """Read fixed-width dBase records without a GIS installation; retain row indices."""
    with path.open('rb') as f:
        h = f.read(32)
        rows, start, width = struct.unpack_from('<IHH', h, 4)
        fields = []
        while f.tell() < start - 1:
            d = f.read(32)
            if d[0] == 13:
                break
            fields.append((d[:11].split(b'\0')[0].decode('ascii'), d[16]))
        f.seek(start)
        for i in range(rows):
            raw = f.read(width)
            if len(raw) != width:
                raise ValueError('truncated DBF')
            if raw[:1] == b'*':
                continue
            pos, row = 1, {}
            for name, length in fields:
                row[name] = raw[pos:pos+length].decode('latin1').strip()
                pos += length
            yield i, row


def polygon_at(shp, shx, row):
    """Boundary-Line polygon rings use ESRI winding; symmetric difference preserves holes."""
    from shapely.geometry import Polygon
    with shx.open('rb') as f:
        f.seek(100 + row * 8)
        offset, length = struct.unpack('>II', f.read(8))
    if length > 32 << 20:
        raise ValueError('boundary feature exceeds 64 MiB')
    with shp.open('rb') as f:
        f.seek(offset * 2 + 8)
        data = f.read(length * 2)
    if len(data) != length * 2 or struct.unpack_from('<I', data)[0] != 5:
        raise ValueError('expected complete Polygon shape')
    parts, points = struct.unpack_from('<II', data, 36)
    starts = list(struct.unpack_from(f'<{parts}I', data, 44)) + [points]
    coords = list(struct.iter_unpack('<dd', data[44 + parts * 4:]))
    if len(coords) != points:
        raise ValueError('invalid shape point count')
    result = Polygon()
    for a, b in zip(starts, starts[1:]):
        ring = Polygon(coords[a:b])
        if not ring.is_valid:
            raise ValueError('invalid source polygon ring')
        result = result.symmetric_difference(ring)
    if not result.is_valid or result.is_empty:
        raise ValueError('invalid boundary topology')
    return result


def boundary(cache, world):
    from shapely.geometry import mapping, box
    from shapely.ops import unary_union
    cache.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(cache).free < 1 << 30:
        raise ValueError('need 1 GiB free for boundary acquisition')
    z, url, size, counter = remote_zip(BOUNDARY)
    stem = 'Data/GB/district_borough_unitary_region'
    record_path = cache / 'archive.json'
    old = json.loads(record_path.read_text()) if record_path.exists() else {}
    record = {'source': 'OS Boundary-Line', 'url': url, 'archive_bytes': size,
              'licence': 'Contains OS data © Crown copyright and database right 2026. Open Government Licence v3.0.',
              'members': {}}
    for ext in ('.dbf', '.shx', '.shp', '.prj'):
        name = stem + ext
        target = cache / Path(name).name
        info = z.getinfo(name)
        previous = old.get('members', {}).get(name, {})
        valid = (old.get('url') == url and target.exists() and target.stat().st_size == info.file_size
                 and previous.get('sha256') == acquire.sha256_file(target))
        if not valid:
            part = target.with_suffix(ext + '.part')
            with z.open(name) as source, part.open('wb') as dest:
                shutil.copyfileobj(source, dest, 1 << 20)
                dest.flush()
                os.fsync(dest.fileno())
            if part.stat().st_size != info.file_size:
                raise ValueError('incomplete boundary member')
            part.replace(target)
        record['members'][name] = {'sha256': acquire.sha256_file(target), 'bytes': info.file_size,
                                   'zip_crc32': info.CRC}
        # Preserve remaining verified member records across interrupted resumes.
        save(record_path, {**record, 'members': {**old.get('members', {}), **record['members']}})
        print(json.dumps({'boundary_member': name, 'cached': valid}), flush=True)
    found = {}
    base = cache / Path(stem).name
    for row, fields in dbf_records(base.with_suffix('.dbf')):
        codes = set(fields.values()) & BOROUGHS.keys()
        for code in codes:
            if code in found:
                raise ValueError('duplicate borough code')
            found[code] = polygon_at(base.with_suffix('.shp'), base.with_suffix('.shx'), row)
    if found.keys() != BOROUGHS.keys():
        raise ValueError(f'missing boroughs: {BOROUGHS.keys() - found.keys()}')
    county = unary_union(list(found.values()))
    origin = [world['origin_e'], world['origin_n']]
    bounds = list(county.bounds)
    grid = world['chunk_m']
    chunks = [math.floor((bounds[k] - origin[k % 2]) / grid) if k < 2 else
              math.ceil((bounds[k] - origin[k % 2]) / grid) for k in range(4)]
    envelope = [origin[k % 2] + chunks[k] * grid for k in range(4)]
    if not box(*envelope).covers(county):
        raise ValueError('aligned envelope does not cover county')
    record.update({'bytes_transferred_this_run': counter[0], 'crs': 'EPSG:27700',
                   'origin_bng': origin, 'h0_odn_m': world['h0'], 'bounds_bng': envelope,
                   'county_bounds_bng': bounds, 'county_area_km2': county.area / 1e6,
                   'county_coverage_percent': 100, 'chunk_range_half_open': chunks,
                   'logical_chunks': (chunks[2]-chunks[0])*(chunks[3]-chunks[1]),
                   'width_m': envelope[2]-envelope[0], 'height_m': envelope[3]-envelope[1],
                   'area_km2': (envelope[2]-envelope[0])*(envelope[3]-envelope[1])/1e6,
                   'boroughs': BOROUGHS})
    save(cache / 'greater_manchester.geojson', {'type': 'Feature', 'properties': record,
                                              'geometry': mapping(county)})
    save(cache / 'boundary.json', record)
    print(json.dumps(record), flush=True)


def terrain50(cache, bounds, reuse):
    out = cache / 'terrain50'
    out.mkdir(parents=True, exist_ok=True)
    z, url, size, counter = remote_zip(TERRAIN50)
    names = {Path(n).name.split('_')[0].upper(): n for n in z.namelist() if n.endswith('.zip')}
    record = {'source': 'OS Terrain 50', 'url': url, 'release': url.split('/Terrain50/')[1].split('/')[0],
              'archive_bytes': size, 'licence': TERRAIN50_LICENCE, 'bounds_bng': bounds, 'tiles': []}
    cached = {}
    for folder in [*reuse, out]:
        manifest = folder / 'terrain50.json'
        if manifest.exists():
            old = json.loads(manifest.read_text())
            if old.get('url') == url:
                for tile in old['tiles']:
                    if not tile.get('missing'):
                        cached[tile['ref']] = (folder, tile)
    if shutil.disk_usage(out).free < 100 << 20:
        raise ValueError('need 100 MiB free for coarse source tiles')
    # A 50 m interpolation apron prevents clamping at the world edges.
    for e in range(math.floor((bounds[0]-50)/10000)*10000, math.ceil((bounds[2]+50)/10000)*10000, 10000):
        for n in range(math.floor((bounds[1]-50)/10000)*10000, math.ceil((bounds[3]+50)/10000)*10000, 10000):
            ref = grid_ref(e, n)
            member = names.get(ref)
            if member is None:
                raise ValueError(f'genuine terrain coverage missing: {ref}')
            previous = cached.get(ref)
            raw = None
            if previous:
                folder, tile = previous
                path = folder / f'{ref}.asc'
                if path.exists() and acquire.sha256_file(path) == tile['sha256']:
                    raw = path.read_bytes()
            reused = raw is not None
            if raw is None:
                with zipfile.ZipFile(io.BytesIO(z.read(member))) as inner:
                    asc = next(m for m in inner.namelist() if m.lower().endswith('.asc'))
                    raw = inner.read(asc)
            atomic(out / f'{ref}.asc', raw)
            record['tiles'].append({'ref': ref, 'member': member, 'asc': f'{ref}.asc',
                                    'sha256': hashlib.sha256(raw).hexdigest(), 'zip_crc32': z.getinfo(member).CRC,
                                    'llx': e, 'lly': n})
            record['bytes_transferred_this_run'] = counter[0]
            save(out / 'terrain50.json', record)
            print(json.dumps({'terrain50': ref, 'cached': reused, 'bytes_transferred': counter[0]}), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['boundary', 'terrain50'])
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--world', type=Path, required=True)
    p.add_argument('--reuse', type=Path, action='append', default=[])
    a = p.parse_args()
    w = json.loads((a.world / 'world.json').read_text(encoding='utf-8-sig'))
    if a.command == 'boundary':
        boundary(a.cache / 'boundary', w)
    else:
        b = json.loads((a.cache / 'boundary/boundary.json').read_text())
        terrain50(a.cache, b['bounds_bng'], a.reuse)
