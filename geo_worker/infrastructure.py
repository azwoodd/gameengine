"""County infrastructure over the finished terrain: water cut into the ground, roads, paths and railways.

Every 1 km region that has any of these gets a detailed surface built on its published base-terrain triangles
(so edges meet and ground away from water is unchanged), which the engine draws and collides in place of the base
region nearby, plus a water surface. Blockout quality, stated plainly: water depths and most widths are estimates,
not survey data. Squares not graded follow the coarse ground and draw bridges only over water, as flat decks;
graded squares (see grading.py) use the 1 m survey, so they have cuttings, embankments and raised bridges.
Run under scripts/guard.py; works in a separate copy of the county world.
"""
import argparse
from collections import OrderedDict
import gc
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time
import uuid

import numpy as np
import shapely
import shapely.ops
from shapely import STRtree

from city_blockouts import fork
from common import MaterialTable, MeshBuilder, material_id
from glb import read_glb
import grading as grade
from playable import ROOT, MATERIALS as BASE_MATERIALS, ident as terrain_ident, read
from playable_sources import atomic, save
from roads import CLASS_DEFAULTS, _breaks, _cut, _flags_at, _rule_at
import revision

NS = uuid.UUID('7f0c0e52-6a21-4c2e-9d3b-0a6f4f3d9b11')
RECIPE = 6  # kerbs, raised pavements, road markings; city frontage paved
GRADE_RECIPE = 3  # separated overpass topology and underside clearance
PAVEMENT = {'primary', 'secondary', 'tertiary', 'residential', 'living_street'}
PAVEMENT_W = 2.0
FRONTAGE = 12.0  # in the city, ground within this of both a road and a building is paved (never over water)
PAVED_PATHS = {'footway', 'cycleway', 'pedestrian', 'steps'}
SOIL_PATHS = {'path', 'bridleway', 'track'}
SKIP_SUBCLASS = {'sidewalk', 'crosswalk', 'cycle_crossing', 'driveway'}  # pavements are drawn beside roads
SKIP_FLAGS = {'is_tunnel', 'is_indoor', 'is_under_construction', 'is_abandoned', 'is_disused'}
GAUGE = 1.435
FREEBOARD = 0.3
AUTHORED_BLEND = 150.0  # water meeting Castlefield eases from its authored level over this distance
# water kind -> (width given to a mapped centreline, depth, run of the sloping bank)
WATER = {'canal': (11.0, 1.5, 2.5), 'river': (14.0, 1.5, 3.0), 'stream': (2.8, 0.5, 1.1),
         'ditch': (1.6, 0.35, 0.6), 'still': (8.0, 2.5, 4.0), 'pond': (8.0, 1.2, 2.5)}
PRIORITY = ['rail', 'road', 'pavement', 'ballast', 'water', 'frontage', 'paved', 'soil']  # first wins
HARD = ['rail', 'road', 'pavement', 'ballast']  # these cross water as causeways where no bridge is mapped
PAINT_MATERIAL = {'rail': 'rail', 'road': 'asphalt', 'pavement': 'pavement', 'ballast': 'ballast',
                  'water': 'bed', 'frontage': 'pavement', 'paved': 'concrete', 'soil': 'soil'}
FLAT = {'ballast': ('County rail ballast', [.17, .15, .13, 1], 0, 1, 'stone'),
        'rail': ('County rail steel', [.10, .09, .09, 1], .8, .45, 'metal'),
        'bed': ('County water bed', [.09, .08, .06, 1], 0, 1, 'soil'),
        'water': ('County water', [.05, .11, .10, 1], 0, .1, 'default'),
        'kerb': ('County kerb', [.50, .50, .48, 1], 0, .85, 'concrete'),
        'paint': ('County road paint', [.82, .82, .78, 1], 0, .55, 'default')}
MAX_VERTICES = 65535
KERB = 0.12  # a pavement stands this far above its road at the kerb and returns to the ground behind
KERB_MATERIAL = 'kerb'
LINE_W, EDGE_IN, MARK_Z = 0.10, 0.30, 0.025  # painted line width, edge line inset, height above the road
CENTRE_MIN_W = 5.5  # narrower roads are single-track: no centre line
DASHES = {'motorway': (2.0, 7.0), 'trunk': (2.0, 7.0)}  # mark and gap, metres; others below
DASH = (3.0, 6.0)
EDGE_LINES = {'motorway', 'trunk', 'primary'}
NO_CENTRE = {'service', 'track', 'parking_aisle', 'alley', 'driveway', 'busway', 'unknown'}


def ident(text): return str(uuid.uuid5(NS, text))


# ---- what the source data means -------------------------------------------------------------------------
def water_kind(props, geom_type):
    """The kind of water a mapped feature is, or None where nothing should be cut (culverts, tanks, points)."""
    tags = dict(props.get('source_tags') or [])
    if tags.get('tunnel') not in (None, 'no') or tags.get('location') == 'underground' or tags.get('covered') == 'yes':
        return None
    cls, sub = props.get('class'), props.get('subtype')
    if cls in ('swimming_pool', 'wastewater', 'fountain', 'fish_pass') or 'Point' in geom_type: return None
    if cls in ('drain', 'ditch'): return 'ditch'
    if sub in ('canal', 'river', 'stream'): return sub
    if sub in ('reservoir', 'lake'): return 'still'
    return 'pond' if 'Polygon' in geom_type else 'stream'


def transport_pieces(props, coords):
    """Split a segment at its bridge/tunnel ranges. Returns [{kind, line, width, pavement, bridge}]."""
    subtype, cls = props.get('subtype'), props.get('class') or 'unknown'
    if subtype not in ('road', 'rail') or props.get('subclass') in SKIP_SUBCLASS: return []
    breaks = _breaks(props)
    pieces = []
    for f0, f1 in zip(breaks, breaks[1:]):
        if f1 - f0 < 1e-9: continue
        mid = (f0 + f1) / 2
        flags = _flags_at(props, mid)
        level = _rule_at(props.get('level_rules'), 'value', mid) or 0
        if flags & SKIP_FLAGS: continue  # below ground level but not a tunnel is an underpass: still a road
        if subtype == 'rail':
            kind, width = ('tram' if cls in ('tram', 'light_rail') else 'rail'), 4.8
        elif cls in PAVED_PATHS: kind, width = 'paved', CLASS_DEFAULTS[cls][0]
        elif cls in SOIL_PATHS: kind, width = 'soil', CLASS_DEFAULTS[cls][0]
        else: kind, width = 'road', CLASS_DEFAULTS.get(cls, CLASS_DEFAULTS['unknown'])[0]
        if subtype == 'road':
            given = _rule_at(props.get('width_rules'), 'value', mid)
            if given: width = float(np.clip(given, 1.0, 30.0))
        bridge = 'is_bridge' in flags or level > 0
        piece = {'kind': kind, 'width': width, 'pavement': kind == 'road' and cls in PAVEMENT, 'cls': cls,
                 'bridge': bridge, 'level': max(int(level), 1) if bridge else 0, 'span': [f0, f1]}
        last = pieces[-1] if pieces else None
        if last and last['span'][1] == f0 and all(last[k] == piece[k] for k in ('kind', 'width', 'pavement', 'bridge')):
            last['span'][1] = f1
            last['level'] = max(last['level'], piece['level'])
        else:
            pieces.append(piece)
    for piece in pieces:
        piece['line'] = _cut(coords, *piece.pop('span'))
    return [p for p in pieces if len(p['line']) >= 2]


def paint_geometry(pieces, buildings=()):
    """Painted areas per category from ground-level pieces; building footprints pave the street frontage."""
    out = {k: [] for k in PRIORITY if k != 'water'}
    if len(buildings):
        fronts = shapely.union_all([shapely.buffer(b, FRONTAGE, quad_segs=2) for b in buildings])
        reach = shapely.union_all([shapely.linestrings(p['line']).buffer(p['width'] / 2 + FRONTAGE, quad_segs=2)
                                   for p in pieces if p['kind'] == 'road' and len(p['line']) >= 2] or [shapely.Polygon()])
        street = shapely.intersection(fronts, reach)
        if not street.is_empty: out['frontage'].append(street)
    for piece in pieces:
        line = shapely.simplify(shapely.linestrings(piece['line']), 0.35)
        if line.length < 0.05: continue
        round_ends = dict(quad_segs=2)
        if piece['kind'] in ('rail', 'tram'):
            if piece['kind'] == 'rail': out['ballast'].append(line.buffer(2.4, **round_ends))
            for side in (-GAUGE / 2, GAUGE / 2):
                steel = shapely.offset_curve(line, side, quad_segs=2)
                if not steel.is_empty: out['rail'].append(steel.buffer(0.07, cap_style='flat'))
        elif piece['kind'] == 'road':
            out['road'].append(line.buffer(piece['width'] / 2, **round_ends))
            if piece['pavement']: out['pavement'].append(line.buffer(piece['width'] / 2 + PAVEMENT_W, **round_ends))
        else:
            out[piece['kind']].append(line.buffer(piece['width'] / 2, **round_ends))
    return {k: shapely.union_all(v, grid_size=0.001) for k, v in out.items() if v}


# ---- the base surface ------------------------------------------------------------------------------------
class BaseSurface:
    """The published base terrain as triangles per 1 km region, and as a height function (authoring metres)."""
    def __init__(self, folder, regions, keep=96):
        self.folder, self.regions, self.keep = folder, regions, keep
        self.cache = OrderedDict()

    def region(self, key):
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        record = self.regions.get(key)
        if not record or not record.get('sha256'): return None
        i, j = map(int, key.split(','))
        x0, y0, x1, y1 = record['bounds_local']
        origin = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 0.0])
        meta, primitives = read_glb((self.folder / f'region_{i}_{j}.glb').read_bytes())
        tris, normals, names = [], [], []
        for material, prim in zip(meta['materials'], primitives):
            back = lambda a: np.column_stack([a[:, 0], -a[:, 2], a[:, 1]]).astype(float)
            index = prim['INDICES'].reshape(-1, 3).astype(np.int64)
            tris.append((back(prim['POSITION']) + origin)[index])
            normals.append(back(prim['NORMAL'])[index])
            names += [material['name']] * len(index)
        tris = np.concatenate(tris)
        value = (tris, np.concatenate(normals), np.array(names),
                 STRtree(shapely.polygons(tris[:, :, :2])))
        self.cache[key] = value
        if len(self.cache) > self.keep: self.cache.popitem(last=False)
        return value

    def height(self, xy):
        """Base height at each point; NaN where there is no base terrain (outside, or under authored ground)."""
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        out = np.full(len(xy), np.nan)
        cells = np.floor(xy / 1000).astype(int)
        for dx, dy in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
            eligible = ~np.isfinite(out)
            if dx: eligible &= np.abs(xy[:, 0] - cells[:, 0] * 1000) < 1e-7
            if dy: eligible &= np.abs(xy[:, 1] - cells[:, 1] * 1000) < 1e-7
            candidates = cells + [dx, dy]
            for i, j in np.unique(candidates[eligible], axis=0):
                data = self.region(f'{i},{j}')
                if data is None: continue
                use = np.flatnonzero(eligible & (candidates[:, 0] == i) & (candidates[:, 1] == j))
                tris, tree = data[0], data[3]
                point, tri = tree.query(shapely.points(xy[use]), predicate='intersects')
                if not len(point): continue
                first = np.unique(point, return_index=True)[1]
                out[use[point[first]]] = plane(tris[tri[first]], xy[use[point[first]]])
        return out


def plane(tris, xy):
    """Height of each triangle's plane at its point."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    v0, v1, v2 = b[:, :2] - a[:, :2], c[:, :2] - a[:, :2], xy - a[:, :2]
    d = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / d
    v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / d
    return a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2])


# ---- one region ------------------------------------------------------------------------------------------
def authored_joins(authored_water, authored):
    """Where authored water reaches the edge of authored ground: [(stretch of edge, its water level)]."""
    edge = shapely.boundary(authored)
    joins = []
    for shape, level in authored_water:
        stretch = shapely.intersection(edge, shape.buffer(1.0))
        if not stretch.is_empty and stretch.length > 0.5: joins.append((stretch, level))
    return joins


def water_levels(xy, base, body, joins):
    """Water surface, bed target and which points are held by authored water. Flowing water follows the ground,
    easing from the authored level nearby; the level depends only on position, so overlapping records agree.
    Still water is flat. Neither is ever above the ground. Depth is an estimate."""
    depth = WATER[body['kind']][1]
    joined = np.zeros(len(base), dtype=bool)
    if body.get('level') is not None:
        surface = np.minimum(body['level'], base - 0.05)
    else:
        surface = base - FREEBOARD
        if joins:
            points = shapely.points(xy)
            distance = np.array([shapely.distance(points, stretch) for stretch, _ in joins])
            nearest = distance.argmin(axis=0)
            distance = distance[nearest, np.arange(len(base))]
            joined = distance < AUTHORED_BLEND
            w = np.clip(distance / AUTHORED_BLEND, 0, 1)
            level = np.array([y for _, y in joins])[nearest]
            surface = np.where(joined, np.minimum(level * (1 - w) + surface * w, base - 0.05), surface)
    return surface, surface - depth, joined


def bank_run(body):
    """Run of the sloping bank, narrowed for slivers. From the whole body, so every region agrees."""
    if 'bank' not in body:
        bank = WATER[body['kind']][2]
        while bank > 0.2 and body['polygon'].buffer(-bank, quad_segs=2).is_empty:
            bank /= 2
        body['bank'] = bank
    return body['bank']


def authored_walls(xyz, base, authored):
    """Close the step where water was cut right up to authored ground, which keeps its own height."""
    edge = shapely.boundary(authored)
    flat = xyz.reshape(-1, 3)
    on = (shapely.distance(shapely.points(flat[:, :2]), edge) < 0.003).reshape(-1, 3)
    drop = (base.reshape(-1, 3) - xyz[:, :, 2]) > 0.05
    walls = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        for t in np.flatnonzero(on[:, a] & on[:, b] & (drop[:, a] | drop[:, b])):
            p, q = xyz[t, a], xyz[t, b]
            middle = shapely.points((p[:2] + q[:2]) / 2)
            if shapely.distance(middle, edge) < 0.003:
                walls.append([p, q, [q[0], q[1], base.reshape(-1, 3)[t, b]], [p[0], p[1], base.reshape(-1, 3)[t, a]]])
    return walls


def kerb_lift(paint, xy, category):
    """How far each vertex stands above the ground: a kerb's height at a road edge that has a pavement, falling to
    nothing a pavement's width behind it. Roads, and anything lying in a road, stay as they are. A function of
    position alone, so every piece and every region agrees."""
    lift = np.zeros(len(xy))
    road = paint.get('road')
    walk = shapely.union_all([paint[k] for k in ('pavement', 'frontage') if k in paint] or [shapely.Polygon()])
    if road is None or road.is_empty or walk.is_empty: return lift
    edge = shapely.intersection(shapely.boundary(road), walk.buffer(0.01), grid_size=0.001)
    pieces = [g for g in shapely.get_parts(edge) if g.geom_type in ('LineString', 'LinearRing') and g.length > 0]
    if not pieces: return lift
    coords = [shapely.get_coordinates(g) for g in pieces]
    segments = shapely.linestrings(np.concatenate([np.stack([c[:-1], c[1:]], axis=1) for c in coords]))
    zone = shapely.union_all(segments).buffer(PAVEMENT_W)
    shapely.prepare(zone), shapely.prepare(road)
    use = np.flatnonzero((category != 'road') & (category != 'water') & shapely.contains_xy(zone, xy[:, 0], xy[:, 1]))
    if not len(use): return lift
    use = use[~shapely.contains_xy(road.buffer(-0.002), xy[use, 0], xy[use, 1])]  # rails set into the road
    _, distance = STRtree(segments).query_nearest(shapely.points(xy[use]), return_distance=True, all_matches=False)
    lift[use] = KERB * np.clip(1 - distance / PAVEMENT_W, 0, 1)
    return lift


def kerb_faces(xyz, category):
    """Upright faces where raised ground meets a road edge, facing the road: (xyz, normals, uv_metres, indices)."""
    road = category == 'road'
    if not road.any() or road.all(): return None
    def edges(tris):
        e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
        key = np.round(e[:, :, :2] * 1000).astype(np.int64)
        swap = (key[:, 0, 0] > key[:, 1, 0]) | ((key[:, 0, 0] == key[:, 1, 0]) & (key[:, 0, 1] > key[:, 1, 1]))
        key[swap] = key[swap][:, ::-1]
        return e, key.reshape(len(e), 4)
    road_e, road_key = edges(xyz[road])
    other = xyz[~road]
    own_e, own_key = edges(other)
    third = np.concatenate([other[:, 2], other[:, 0], other[:, 1]])  # the corner opposite each edge
    as_void = lambda k: np.ascontiguousarray(k).view(np.dtype((np.void, k.dtype.itemsize * 4))).ravel()
    found = np.isin(as_void(own_key), as_void(road_key))
    if not found.any(): return None
    corners = xyz[road].reshape(-1, 3)
    low = dict(zip(map(tuple, np.round(corners[:, :2] * 1000).astype(np.int64)), corners[:, 2]))
    quads = []
    for (a, b), opposite in zip(own_e[found], third[found]):
        za = low.get(tuple(np.round(a[:2] * 1000).astype(np.int64)), a[2])
        zb = low.get(tuple(np.round(b[:2] * 1000).astype(np.int64)), b[2])
        if max(a[2] - za, b[2] - zb) < 0.005: continue
        side = np.array([b[1] - a[1], a[0] - b[0], 0.0])
        side /= max(np.linalg.norm(side), 1e-12)
        if np.dot(side[:2], opposite[:2] - a[:2]) > 0: side = -side  # away from the raised ground, into the road
        quad = np.array([[a[0], a[1], za], [b[0], b[1], zb], [b[0], b[1], b[2]], [a[0], a[1], a[2]]])
        if np.dot(np.cross(quad[1] - quad[0], quad[2] - quad[0]), side) < 0: quad = quad[[1, 0, 3, 2]]
        quads.append((quad, side))
    if not quads: return None
    p = np.concatenate([q for q, _ in quads])
    n = np.repeat(np.array([s for _, s in quads]), 4, axis=0)
    along = np.tile([0.0, 1.0, 1.0, 0.0], len(quads)) * np.repeat([np.linalg.norm(q[1, :2] - q[0, :2]) for q, _ in quads], 4)
    uv = np.column_stack([along, p[:, 2] - np.repeat([q[0, 2] for q, _ in quads], 4)])
    index = (np.arange(len(quads))[:, None] * 4 + [0, 1, 2, 0, 2, 3]).ravel()
    return p, n, uv, index


def road_markings(pieces, bounds):
    """White lines painted on ground-level roads inside bounds: a dashed centre line on two-way roads, edge lines on
    main roads, both stopping short of junctions. Patterns run from each segment's own start, so neighbouring
    regions cut the same dashes."""
    roads = [p for p in pieces if p['kind'] == 'road' and not p['bridge'] and len(p['line']) >= 2]
    box = shapely.box(*bounds)
    if not roads: return shapely.MultiPolygon()
    ends = {}
    for k, p in enumerate(roads):
        for e in (p['line'][0], p['line'][-1]): ends.setdefault(tuple(np.round(e, 1)), []).append(k)
    surfaces = [shapely.linestrings(p['line']).buffer(p['width'] / 2 + 0.5) for p in roads]
    tree = STRtree(surfaces)
    clear = []
    for at, owners in ends.items():
        meeting = set(owners)
        if len(owners) < 3:  # a road ending on the middle of another is a junction too
            hits = set(tree.query(shapely.Point(at), predicate='intersects').tolist()) - meeting
            if not hits and len(owners) == 2: continue
            meeting |= hits
            if len(meeting) < 2: continue
        clear.append(shapely.Point(at).buffer(max(roads[k]['width'] for k in meeting) / 2 + 1.5, quad_segs=4))
    clear = shapely.union_all(clear) if clear else None
    reach = box.buffer(10)
    shapely.prepare(reach)
    marks = []
    for p in roads:
        line = shapely.linestrings(p['line'])
        if not line.intersects(reach) or p['width'] < CENTRE_MIN_W: continue
        if p.get('cls') not in NO_CENTRE:
            mark, gap = DASHES.get(p.get('cls'), DASH)
            starts = np.arange(0.0, line.length, mark + gap)
            for s in starts:
                dash = shapely.ops.substring(line, s, min(s + mark, line.length))
                if dash.length > 0.2 and dash.intersects(reach): marks.append(dash.buffer(LINE_W / 2, cap_style='flat'))
        if p.get('cls') in EDGE_LINES and p['width'] >= 7:
            for side in (1, -1):
                edge = shapely.offset_curve(line, side * (p['width'] / 2 - EDGE_IN), quad_segs=2)
                if not edge.is_empty: marks.append(edge.buffer(LINE_W / 2, cap_style='flat'))
    if not marks: return shapely.MultiPolygon()
    out = shapely.union_all(marks)
    if clear is not None: out = shapely.difference(out, clear)
    return shapely.intersection(out, box)


def build_region(tris, normals, kinds, paint, water, authored=None, joins=(), height=None, water_height=None,
                 extra_lines=(), edge_constraints=()):
    """Cut water into and paint transport onto base triangles.

    tris/normals (T,3,3), kinds (T,) base material names; paint {category: geometry};
    water [{polygon, kind, level}]; joins from authored_joins(). Graded squares give height(xy) for the ground,
    water_height(xy) for the level water is measured from, and extra_lines to put vertices on.
    Returns ({material: (xyz, normal, uv_metres, indices)}, water_triangles (N,3,3)).
    Every ground height is a function of position alone, so neighbouring pieces and regions meet exactly.
    """
    low, high = tris[:, :, :2].reshape(-1, 2).min(axis=0), tris[:, :, :2].reshape(-1, 2).max(axis=0)
    # Wider than the region: clipping water at the region edge would count that edge as a bank and dam it.
    box = shapely.box(*(low - 30), *(high + 30))
    def clipped(g):
        return shapely.intersection(g, box, grid_size=0.001)
    paint = {k: clipped(g) for k, g in paint.items()}
    hard = shapely.union_all([paint[k] for k in HARD if k in paint], grid_size=0.001)
    bodies = []
    for body in water:
        shape = shapely.difference(clipped(body['polygon']), hard, grid_size=0.001)
        if shape.is_empty or shape.area < 0.5: continue
        bank = bank_run(body)
        inner = shape.buffer(-bank, quad_segs=2)
        bodies.append({**body, 'shape': shape, 'bank': bank, 'inner': inner})
    all_water = shapely.union_all([b['shape'] for b in bodies], grid_size=0.001)
    if bodies: paint['water'] = all_water

    edges = np.round(np.concatenate([tris[:, [0, 1], :2], tris[:, [1, 2], :2], tris[:, [2, 0], :2]]), 3)
    swap = (edges[:, 0, 0] > edges[:, 1, 0]) | ((edges[:, 0, 0] == edges[:, 1, 0]) & (edges[:, 0, 1] > edges[:, 1, 1]))
    edges[swap] = edges[swap][:, ::-1]
    edges = np.unique(edges.reshape(len(edges), 4), axis=0).reshape(-1, 2, 2)
    lines = [shapely.multilinestrings(shapely.linestrings(edges))]
    lines += [shapely.boundary(g) for g in paint.values() if not g.is_empty]
    lines += [shapely.boundary(b['inner']) for b in bodies if not b['inner'].is_empty]
    lines += list(extra_lines)
    noded = shapely.union_all(lines, grid_size=0.001)
    faces = shapely.get_parts(shapely.polygonize(shapely.get_parts(noded)))

    # which base triangle each face lies in (faces over authored ground or outside lie in none)
    inside = shapely.point_on_surface(faces)
    face, tri = STRtree(shapely.polygons(tris[:, :, :2])).query(inside, predicate='intersects')
    first = np.unique(face, return_index=True)[1]
    face, tri = face[first], tri[first]
    faces, xy = faces[face], shapely.get_coordinates(inside)[face]
    category = np.full(len(faces), 'ground', dtype=object)
    for name in reversed(PRIORITY):
        if name in paint and not paint[name].is_empty:
            shapely.prepare(paint[name])
            category[shapely.contains_xy(paint[name], xy[:, 0], xy[:, 1])] = name

    simple = (shapely.get_num_coordinates(faces) == 4) & (shapely.get_num_interior_rings(faces) == 0)
    corners = [shapely.get_coordinates(faces[simple]).reshape(-1, 4, 2)[:, :3]]
    owner = [np.flatnonzero(simple)]
    if (~simple).any():
        parts, index = shapely.get_parts(shapely.constrained_delaunay_triangles(faces[~simple]), return_index=True)
        corners.append(shapely.get_coordinates(parts).reshape(-1, 4, 2)[:, :3])
        owner.append(np.flatnonzero(~simple)[index])
    corners, owner = np.concatenate(corners), np.concatenate(owner)
    u, v = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    corners[area < 0] = corners[area < 0][:, ::-1]
    keep = np.abs(area) > 1e-6
    corners, owner = corners[keep], owner[keep]
    base_tri = tri[owner]
    flat = corners.reshape(-1, 2)
    repeated = np.repeat(base_tri, 3)
    base = plane(tris[repeated], flat) if height is None else np.asarray(height(flat), dtype=float)
    reference = base if water_height is None else np.asarray(water_height(flat), dtype=float)

    level_of = base.copy()
    if bodies:
        points = shapely.points(flat)
        distance = shapely.distance(points, shapely.boundary(all_water))
        for body in bodies:
            shapely.prepare(body['shape'])
            use = np.flatnonzero(shapely.contains_xy(body['shape'], flat[:, 0], flat[:, 1]))
            if not len(use): continue
            _, bed, joined = water_levels(flat[use], reference[use], body, joins)
            fraction = np.clip(distance[use] / body['bank'], 0, 1)
            cut = base[use] - fraction * np.maximum(base[use] - bed, 0)
            # a doubtful level must not dig a pit; next to authored water the depth is what it is
            cut = np.where(joined, cut, np.maximum(cut, reference[use] - (WATER[body['kind']][1] + FREEBOARD + 1.0)))
            level_of[use] = np.minimum(level_of[use], cut)
    level_of += kerb_lift(paint, flat, np.repeat(category[owner], 3))
    # A refined surface must meet the actual neighbouring mesh, not a new
    # evaluation of a nonlinear channel between that mesh's coarse vertices.
    for axis, value, along, heights in edge_constraints:
        use = (np.abs(flat[:, axis] - value) < 0.002) & \
            (flat[:, 1-axis] >= along[0]) & (flat[:, 1-axis] <= along[-1])
        level_of[use] = np.interp(flat[use, 1-axis], along, heights)
    xyz = np.column_stack([flat, level_of]).reshape(-1, 3, 3)

    # smooth normals from the base surface; carved ground uses its own facets
    a, b, c = tris[repeated, 0, :2], tris[repeated, 1, :2], tris[repeated, 2, :2]
    d = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    s = ((flat[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (flat[:, 1] - a[:, 1])) / d
    t = ((b[:, 0] - a[:, 0]) * (flat[:, 1] - a[:, 1]) - (flat[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])) / d
    if height is None:
        n = normals[repeated]
        smooth = (n[:, 0] * (1 - s - t)[:, None] + n[:, 1] * s[:, None] + n[:, 2] * t[:, None]).reshape(-1, 3, 3)
    else:  # from the ground itself, so shading carries across squares
        gx = (np.asarray(height(flat + [1.0, 0])) - np.asarray(height(flat - [1.0, 0]))) / 2
        gy = (np.asarray(height(flat + [0, 1.0])) - np.asarray(height(flat - [0, 1.0]))) / 2
        n = np.column_stack([-np.nan_to_num(gx), -np.nan_to_num(gy), np.ones(len(flat))])
        smooth = (n / np.linalg.norm(n, axis=1)[:, None]).reshape(-1, 3, 3)
    facet = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    facet /= np.maximum(np.linalg.norm(facet, axis=1)[:, None], 1e-12)
    wet = category[owner] == 'water'
    smooth[wet] = facet[wet][:, None, :]

    kerbs = kerb_faces(xyz, category[owner])
    material = np.array([PAINT_MATERIAL.get(c, '') for c in category[owner]], dtype=object)
    material[material == ''] = kinds[base_tri][material == '']
    corner_uv = flat.reshape(-1, 3, 2) - np.floor(low / 1000) * 1000
    parts = {}
    for name in sorted(set(material)):
        use = material == name
        p, nn, uv = xyz[use].reshape(-1, 3), smooth[use].reshape(-1, 3), corner_uv[use].reshape(-1, 2)
        key = np.round(np.column_stack([p, nn]), 3)
        _, first_use, index = np.unique(key, axis=0, return_index=True, return_inverse=True)
        parts[name] = (p[first_use], nn[first_use], uv[first_use], index.reshape(-1))
    if kerbs is not None: parts[KERB_MATERIAL] = kerbs
    if bodies and authored is not None:
        walls = authored_walls(xyz, base, authored)
        if walls:
            mb = MeshBuilder(MaterialTable(), [0, 0, 0])
            for a, b, c, d in walls:
                mb.quad('concrete', a, b, c, d)
                mb.quad('concrete', b, a, d, c)  # seen from either side
            pos, nor, uv, index, _ = mb.parts['concrete']
            joined = [np.concatenate(pos), np.concatenate(nor), np.concatenate(uv), np.concatenate(index)]
            if 'concrete' in parts:
                old = parts['concrete']
                joined = [np.concatenate([old[0], joined[0]]), np.concatenate([old[1], joined[1]]),
                          np.concatenate([old[2], joined[2]]), np.concatenate([old[3], joined[3] + len(old[0])])]
            parts['concrete'] = tuple(joined)

    surfaces = []
    if bodies:
        wet_index = np.flatnonzero(wet)
        centre = corners[wet_index].mean(axis=1)
        done = np.zeros(len(wet_index), dtype=bool)
        for body in sorted(bodies, key=lambda b: -WATER[b['kind']][1]):
            use = ~done & shapely.contains_xy(body['shape'], centre[:, 0], centre[:, 1])
            if not use.any(): continue
            done |= use
            ids = wet_index[use]
            level, _, _ = water_levels(corners[ids].reshape(-1, 2), reference.reshape(-1, 3)[ids].ravel(), body, joins)
            surfaces.append(np.column_stack([corners[ids].reshape(-1, 2), level]).reshape(-1, 3, 3))
    return parts, (np.concatenate(surfaces) if surfaces else np.zeros((0, 3, 3)))


# ---- bridges ---------------------------------------------------------------------------------------------
def outside_authored(piece, authored):
    """The parts of a bridge outside authored ground, which already has its own viaducts and bridges."""
    if authored is None: return [piece]
    rest = shapely.difference(shapely.linestrings(piece['line']), authored)
    return [{**piece, 'line': shapely.get_coordinates(part)} for part in shapely.get_parts(rest)
            if part.geom_type == 'LineString' and part.length > 0.5]

def deck(mb, line, width, z, kind, is_open=None, offsets=None):
    """A flat deck with parapets along `line` (N,2), top heights z (N,). Water carries on underneath.
    is_open(point, height) marks stretches of edge where another deck joins, which get no parapet."""
    thickness, parapet = (0.35, 0.9) if kind in ('paved', 'soil') else (0.7, 1.0)
    top = {'road': 'asphalt', 'rail': 'ballast', 'tram': 'ballast', 'paved': 'concrete', 'soil': 'concrete'}[kind]
    tangent = np.gradient(line, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1)[:, None], 1e-9)
    side = (np.column_stack([-tangent[:, 1], tangent[:, 0]]) if offsets is None else offsets) * width / 2
    left, right = line + side, line - side
    at = lambda p, h: [p[0], p[1], h]
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    for k in range(len(line) - 1):
        a, b, u, v = z[k], z[k + 1], along[k], along[k + 1]
        flat = [[u, 0], [v, 0], [v, width], [u, width]]  # texture metres, so nothing is stretched
        mb.quad(top, at(right[k], a), at(right[k + 1], b), at(left[k + 1], b), at(left[k], a), flat)
        mb.quad('concrete', at(left[k], a - thickness), at(left[k + 1], b - thickness),
                at(right[k + 1], b - thickness), at(right[k], a - thickness), flat)
        h = thickness + parapet
        for edge in (left, right):
            if is_open is not None and is_open((edge[k] + edge[k + 1]) / 2, (a + b) / 2): continue
            p, q = at(edge[k], a - thickness), at(edge[k + 1], b - thickness)
            r, s = at(edge[k + 1], b + parapet), at(edge[k], a + parapet)
            mb.quad('concrete', p, q, r, s, [[u, h], [v, h], [v, 0], [u, 0]])
            mb.quad('concrete', q, p, s, r, [[v, h], [u, h], [u, 0], [v, 0]])
    if kind in ('rail', 'tram'):
        for offset in (-GAUGE / 2, GAUGE / 2):
            steel = line + side / (width / 2) * offset
            for k in range(len(line) - 1):
                d = side[k] / (width / 2) * 0.07
                mb.quad('rail', at(steel[k] - d, z[k] + 0.02), at(steel[k + 1] - d, z[k + 1] + 0.02),
                        at(steel[k + 1] + d, z[k + 1] + 0.02), at(steel[k] + d, z[k] + 0.02))


def deck_profile(surface, line):
    """Points every 5 m with deck heights: straight between the two ends, never below the ground."""
    line = shapely.get_coordinates(shapely.segmentize(shapely.linestrings(line), 5.0))
    ground = surface.height(line)
    if not np.isfinite(ground).any(): return line, None
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    ground = np.interp(s, s[np.isfinite(ground)], ground[np.isfinite(ground)])
    straight = ground[0] + (ground[-1] - ground[0]) * s / max(s[-1], 1e-9)
    return line, np.maximum(straight, ground) + 0.05


# ---- source queries --------------------------------------------------------------------------------------
class Sources:
    def __init__(self, cache, world):
        self.db = sqlite3.connect(f'file:{(cache / "features.sqlite").as_posix()}?mode=ro', uri=True)
        self.origin = np.array([world['origin_e'], world['origin_n']], dtype=float)

    def query(self, dataset, box):
        """(fid, geometry in local authoring metres, properties) whose bounds meet the local box."""
        e0, n0, e1, n1 = box[0] + self.origin[0], box[1] + self.origin[1], box[2] + self.origin[0], box[3] + self.origin[1]
        rows = self.db.execute(
            # CROSS JOIN: search the spatial index first (SQLite otherwise walks every feature of the dataset)
            'SELECT f.fid, f.geometry, f.properties FROM bounds b CROSS JOIN features f ON f.rowid = b.rowid '
            'WHERE b.maxx >= ? AND b.minx <= ? AND b.maxy >= ? AND b.miny <= ? AND f.dataset = ? ORDER BY f.fid',
            (e0, e1, n0, n1, dataset)).fetchall()
        for fid, raw, props in rows:
            geometry = shapely.transform(shapely.from_wkb(raw), lambda c: c - self.origin)
            yield fid, geometry, json.loads(props)


def still_level(surface, polygon):
    """The terrain data over a lake or reservoir already lies at its water surface, so take the middle height
    inside it. (The shoreline will not do: on a dam it runs along the foot of the dam face.)"""
    x0, y0, x1, y1 = polygon.bounds
    step = max(3.0, math.sqrt(polygon.area) / 20)
    x, y = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    inside = shapely.contains_xy(polygon, x.ravel(), y.ravel())
    heights = surface.height(np.column_stack([x.ravel()[inside], y.ravel()[inside]])) if inside.any() else np.array([])
    heights = heights[np.isfinite(heights)]
    if not len(heights):
        heights = surface.height(shapely.get_coordinates(shapely.segmentize(shapely.boundary(polygon), 10.0)))
        heights = heights[np.isfinite(heights)]
    return float(np.median(heights)) - FREEBOARD if len(heights) else None


class Water:
    """Mapped water as areas with levels, computed once per source feature so every region agrees."""
    def __init__(self, sources, surface, authored_water, authored):
        self.sources, self.surface = sources, surface
        self.joins = authored_joins(authored_water, authored) if authored is not None else []
        self.cache = {}

    def body(self, fid, geometry, props):
        if fid in self.cache: return self.cache[fid]
        kind = water_kind(props, geometry.geom_type)
        value = None
        if kind and 'Line' in geometry.geom_type:
            polygon = geometry.buffer(WATER[kind][0] / 2, quad_segs=2)
        elif kind:
            polygon = shapely.union_all(shapely.get_parts(shapely.make_valid(geometry))[
                [p.geom_type.endswith('Polygon') for p in shapely.get_parts(shapely.make_valid(geometry))]])
        if kind and not polygon.is_empty:
            level = None
            if kind in ('still', 'pond') and 'Polygon' in geometry.geom_type:
                level = still_level(self.surface, polygon)
            value = {'polygon': polygon, 'kind': kind, 'level': level}
        self.cache[fid] = value
        if len(self.cache) > 4000: self.cache.pop(next(iter(self.cache)))
        return value

    def near(self, box):
        found = [self.body(*f) for f in self.sources.query('base/water', box)]
        return [b for b in found if b and b['polygon'].intersects(shapely.box(*box))]

    def crosses(self, line):
        geometry = shapely.linestrings(line)
        return any(b['polygon'].intersects(geometry) for b in self.near(geometry.bounds))


def region_content(sources, water, bounds, graded=False):
    """Ground-level painted pieces, bridge decks owned by this region, and water around it. In a graded square
    every bridge is a structure of its own (drawn from the grading), so none is painted on the ground."""
    x0, y0, x1, y1 = bounds
    ground, decks = [], []
    for fid, geometry, props in sources.query('transportation/segment', [x0 - 30, y0 - 30, x1 + 30, y1 + 30]):
        if geometry.geom_type != 'LineString': continue
        for piece in transport_pieces(props, shapely.get_coordinates(geometry)):
            if graded:
                if not piece['bridge']: ground.append(piece)
            elif piece['bridge'] and water.crosses(piece['line']):
                mid = shapely.linestrings(piece['line']).interpolate(0.5, normalized=True)
                if x0 <= mid.x < x1 and y0 <= mid.y < y1: decks.append(piece)
            else:
                ground.append(piece)  # includes flyovers: drawn as level crossings in this blockout
    return ground, decks, water.near([x0 - 30, y0 - 30, x1 + 30, y1 + 30])


def nearest_road(pieces, point, limit):
    """The closest point on an open, ground-level road, or None within the limit."""
    lines = [shapely.linestrings(p['line']) for p in pieces if p['kind'] == 'road' and not p['bridge']]
    if not lines: return None
    here = shapely.points(point)
    line = min(lines, key=here.distance)
    if here.distance(line) > limit: return None
    return shapely.get_coordinates(line.interpolate(line.project(here)))[0]


def snap_places(world_dir, sources):
    """Move Travel arrivals onto a road, so arriving does not mean landing on a roof or in a canal."""
    path = world_dir / 'places.json'
    document = read(path)
    for place in document['places']:
        if 'y' in place or place['name'].lower().startswith('highest'): continue
        point = (place['x'], -place['z'])
        pieces = []
        for _, geometry, props in sources.query('transportation/segment', [point[0] - 600, point[1] - 600,
                                                                          point[0] + 600, point[1] + 600]):
            if geometry.geom_type == 'LineString':
                pieces += transport_pieces(props, shapely.get_coordinates(geometry))
        found = nearest_road(pieces, point, 600)
        if found is not None:
            place['x'], place['z'] = round(float(found[0]), 1), round(float(-found[1]), 1)
    save(path, document)


def split_parts(parts):
    """Keep each primitive within the 16-bit vertex limit of the mesh profile."""
    for name, (p, n, uv, index) in sorted(parts.items()):
        tri = index.reshape(-1, 3)
        step = MAX_VERTICES // 3
        if len(p) <= MAX_VERTICES:
            yield name, p, n, uv, index
            continue
        for number, start in enumerate(range(0, len(tri), step)):
            ids, local = np.unique(tri[start:start + step], return_inverse=True)
            yield f'{name}#{number}', p[ids], n[ids], uv[ids], local.reshape(-1)


def deck_width(piece):
    return piece['width'] + (2 * PAVEMENT_W if piece['pavement'] else 0)


def graded_decks(mb, grading, bounds, paint, height):
    """Every bridge across this square at its graded height: no parapet where another deck or a road joins it,
    and a pier here and there where it stands high and nothing runs underneath. Returns the number drawn."""
    own = grading.decks(bounds)
    if not own: return 0
    around = grading.decks((bounds[0] - 25, bounds[1] - 25, bounds[2] + 25, bounds[3] + 25))
    shapes = shapely.STRtree([shapely.linestrings(xy).buffer(deck_width(p) / 2 - 0.25, cap_style='flat')
                              for p, xy, _ in around])
    roads = shapely.union_all([paint[k] for k in HARD if k in paint], grid_size=0.001)
    clearance = roads.buffer(1.2)
    shapely.prepare(roads)
    shapely.prepare(clearance)

    def others(point):
        """Heights of the decks covering a point."""
        here = shapely.points(point)
        for k in shapes.query(here, predicate='intersects'):
            _, xy, z = around[k]
            along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
            yield float(np.interp(shapely.linestrings(xy).project(here), along, z))

    def is_open(point, level):
        if any(abs(other - level) < 1.2 for other in others(point)): return True
        return bool(shapely.contains_xy(roads, point[0], point[1])) and level - float(height(point[None])[0]) < 1.0

    for piece, xy, z in own:
        width = deck_width(piece)
        deck(mb, xy, width, z, piece['kind'], is_open=is_open, offsets=piece['deck_offsets'])
        if piece['kind'] not in ('road', 'rail', 'tram'): continue
        along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
        for s in np.arange(12.0, along[-1], 24.0):
            point = np.array([np.interp(s, along, xy[:, 0]), np.interp(s, along, xy[:, 1])])
            level, foot = float(np.interp(s, along, z)), float(height(point[None])[0])
            if level - foot < 3.5 or shapely.contains_xy(clearance, point[0], point[1]): continue
            if any(other < level - 1.5 for other in others(point)): continue
            half = 0.7
            ring = point + np.array([[-half, -half], [half, -half], [half, half], [-half, half], [-half, -half]])
            for a, b in zip(ring, ring[1:]):
                mb.wall('concrete', a, b, foot - 1.0, level - 0.7)
    return len(own)


def generation_order(keys, graded):
    """Ungraded squares first: a graded square pins its edges to its ungraded neighbours as they are on disk."""
    graded = set(graded)
    return [k for k in keys if k not in graded] + [k for k in keys if k in graded]


def pins(key, graded, regions):
    """The ungraded neighbours a graded square's edges were pinned to, and what each was when it was built."""
    i, j = map(int, key.split(','))
    return {n: (regions.get(n) or {}).get('sha256') for n in (f'{i-1},{j}', f'{i+1},{j}', f'{i},{j-1}', f'{i},{j+1}')
            if n not in graded}


def pinned_current(record, key, graded, regions):
    """False when a graded square's ungraded neighbours have been rebuilt since it was."""
    return key not in graded or record.get('pins') == pins(key, graded, regions)


def neighbour_edges(folder, key, bounds, graded):
    """Published coarse edge profiles bordering this graded region; never sample deck tops."""
    i, j = map(int, key.split(','))
    out = []
    for axis, value, ni, nj in ((0, bounds[0], i-1, j), (0, bounds[2], i+1, j),
                                (1, bounds[1], i, j-1), (1, bounds[3], i, j+1)):
        if f'{ni},{nj}' in graded: continue
        path = folder / f'surface_{ni}_{nj}.glb'
        if not path.exists(): continue
        meta, primitives = read_glb(path.read_bytes())
        points = []
        for material, prim in zip(meta['materials'], primitives):
            if '~deck' in material['name']: continue
            p = prim['POSITION'].astype(float)
            p = np.column_stack([p[:, 0] + ni*1000+500, -p[:, 2] + nj*1000+500, p[:, 1]])
            points.append(p[np.abs(p[:, axis] - value) < 0.002])
        if not points: continue
        p = np.concatenate(points)
        if len(p) < 2: continue
        along = np.round(p[:, 1-axis], 3)
        order = np.lexsort((p[:, 2], along))
        along, heights = along[order], p[order, 2]
        first = np.unique(along, return_index=True)[1]
        out.append((axis, value, along[first], heights[first]))
    return out


def region_glbs(surface_model, sources, water, authored, key, bounds, grading=None):
    """(surface glb, material names, water glb or None, markings glb or None, report) for one region; None if it
    has nothing."""
    graded = grading is not None and key in grading.squares
    ground, decks, bodies = region_content(sources, water, bounds, graded)
    data = surface_model.region(key)
    if data is None or not (graded or ground or decks or bodies): return None
    tris, normals, kinds, tree = data
    x0, y0, x1, y1 = bounds
    footprints = [g for _, g, _ in sources.query('buildings/building', [x0 - 40, y0 - 40, x1 + 40, y1 + 40])
                  if g.geom_type in ('Polygon', 'MultiPolygon') and not g.is_empty]
    paint = paint_geometry(ground, footprints)
    options = {}
    if graded:
        height, water_height = grading.surfaces(bounds)
        fine = grade.refine(bounds, lambda p: np.where(np.isfinite(surface_model.height(p)), height(p), np.nan))
        point, found = tree.query(shapely.points(fine[:, :, :2].mean(axis=1)), predicate='intersects')
        which = np.zeros(len(fine), dtype=int)
        which[point] = found
        tris, normals, kinds = fine, np.zeros_like(fine), kinds[which]  # ground type stays as mapped before
        rim = shapely.segmentize(shapely.boundary(shapely.box(*bounds)), grade.CELL / 8)  # shared with neighbours
        constraints = neighbour_edges(surface_model.folder.parent / 'urban', key, bounds, grading.squares) \
            if surface_model.folder is not None else []
        options = {'height': height, 'water_height': water_height, 'extra_lines': [rim],
                   'edge_constraints': constraints}
    parts, surfaces = build_region(tris, normals, kinds, paint, bodies, authored, water.joins, **options)
    x0, y0, x1, y1 = bounds
    origin = [(x0 + x1) / 2, (y0 + y1) / 2, 0.0]
    mt = MaterialTable()
    mb = MeshBuilder(mt, origin)
    for name, p, n, uv, index in split_parts(parts):
        mb.add(name, p, n, uv, index)
    bridge = MeshBuilder(mt, origin)
    drawn = len(decks)
    if graded:
        drawn = graded_decks(bridge, grading, bounds, paint, height)
    for piece in (part for d in decks for part in outside_authored(d, authored)):
        line, z = deck_profile(surface_model, piece['line'])
        if z is None or len(line) < 2: continue
        deck(bridge, line, deck_width(piece), z, piece['kind'])
    for name, (pos, nor, uv, idx, _) in bridge.parts.items():
        p, n = np.concatenate(pos) + origin, np.concatenate(nor)
        uv = np.concatenate(uv) * mt.tile_m(name)  # back to metres; add() divides again
        for part, pp, nn, tt, ii in split_parts({name: (p, n, uv, np.concatenate(idx))}):
            mb.add(f'{part}~deck', pp, nn, tt, ii)
    raw, names = mb.glb()
    water_raw = None
    if len(surfaces):
        wb = MeshBuilder(mt, origin)
        p = surfaces.reshape(-1, 3)
        _, first, index = np.unique(np.round(p, 3), axis=0, return_index=True, return_inverse=True)
        p = p[first]
        up = np.tile([0.0, 0.0, 1.0], (len(p), 1))
        for part, pp, nn, tt, ii in split_parts({'water': (p, up, p[:, :2] - origin[:2], index.reshape(-1))}):
            wb.add(part, pp, nn, tt, ii)
        water_raw, _ = wb.glb()
    marks_raw, painted = None, 0
    marks = road_markings(ground, bounds)
    if authored is not None and not marks.is_empty: marks = shapely.difference(marks, authored)
    if not marks.is_empty:
        ground_at = (lambda p: height(p)) if graded else surface_model.height
        tri = shapely.get_parts(shapely.constrained_delaunay_triangles(shapely.segmentize(marks, 1.0)))
        corners = shapely.get_coordinates(tri).reshape(-1, 4, 2)[:, :3]
        u, v = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
        flip = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0] < 0
        corners[flip] = corners[flip][:, ::-1]
        z = np.asarray(ground_at(corners.reshape(-1, 2)), dtype=float).reshape(-1, 3)
        keep = np.isfinite(z).all(axis=1)
        if keep.any():
            p = np.column_stack([corners[keep].reshape(-1, 2), z[keep].reshape(-1) + MARK_Z])
            _, first, index = np.unique(np.round(p, 3), axis=0, return_index=True, return_inverse=True)
            p = p[first]
            up = np.tile([0.0, 0.0, 1.0], (len(p), 1))
            mbm = MeshBuilder(mt, origin)
            for part, pp, nn, tt, ii in split_parts({'paint': (p, up, p[:, :2] - origin[:2], index.reshape(-1))}):
                mbm.add(part, pp, nn, tt, ii)
            marks_raw, _ = mbm.glb()
            painted = int(keep.sum())
    report = {'pieces': len(ground), 'decks': drawn, 'water_bodies': len(bodies), 'marks': painted,
              'triangles': sum(len(i) for *_, i in parts.values()) // 3}
    return raw, names, water_raw, marks_raw, report


# ---- grading ---------------------------------------------------------------------------------------------
def make_grading(world, terrain, surface, sources, authored, keys, dtm_folder):
    """The shared heights for the graded squares, from every road and railway on and around them."""
    squares = {k: terrain[k]['bounds_local'] for k in keys}
    edges = np.array(list(squares.values()), dtype=float)
    box = [edges[:, 0].min() - 600, edges[:, 1].min() - 600, edges[:, 2].max() + 600, edges[:, 3].max() + 600]
    pieces = []
    for _, geometry, props in sources.query('transportation/segment', box):
        if geometry.geom_type == 'LineString':
            pieces += transport_pieces(props, shapely.get_coordinates(geometry))
    dtm = grade.Dtm(dtm_folder, (world['origin_e'], world['origin_n']), world['h0'])
    return grade.Grading(dtm, surface.height, squares, pieces, authored, PAVEMENT_W)


def grading_stamp(keys):
    """Changes when the recipe or the set of graded squares does: the ramp at the edge moves with the set."""
    return hashlib.sha256(f'{GRADE_RECIPE}:{";".join(sorted(keys))}'.encode()).hexdigest()[:16]


# ---- publishing ------------------------------------------------------------------------------------------
def material_of(name):
    base = name.split('~')[0].split('#')[0]
    if base in BASE_MATERIALS: return terrain_ident(BASE_MATERIALS[base][0])
    if base in FLAT: return ident('material:' + base)
    return material_id(base)  # textured materials already in the world from Castlefield


def flat_material(key):
    name, colour, metallic, roughness, surface = FLAT[key]
    return {'id': ident('material:' + key), 'name': name, 'base_color': colour, 'metallic': metallic,
            'roughness': roughness, 'alpha': 'opaque', 'alpha_cutoff': .5, 'surface': surface, 'max_size': 1024,
            'textures': {k: None for k in ('base', 'normal', 'orm', 'ao', 'roughness', 'metallic')}}


def content(record):
    return record['sha256'] + record.get('water_sha256', '') + record.get('marks_sha256', '')


def batches(keys, sizes, count, limit):
    """Group keys by number and by source bytes: each transaction re-verifies the store, but holds its meshes."""
    batch, total = [], 0
    for key in keys:
        if batch and (len(batch) >= count or total + sizes[key] > limit):
            yield batch
            batch, total = [], 0
        batch.append(key)
        total += sizes[key]
    if batch: yield batch


def publish(args, world, path, manifest, keys):
    def due(key):
        record = manifest['regions'].get(key)
        return record and record.get('state') != 'empty' and record.get('published') != content(record)
    keys = [k for k in keys if due(k)]
    folder = path.parent
    sizes = {}
    for key in keys:
        i, j = key.split(',')
        sizes[key] = (folder / f'surface_{i}_{j}.glb').stat().st_size
    sent = 0
    for batch in batches(keys, sizes, args.batch, args.batch_mib << 20):
        if args.cancel and args.cancel.exists(): raise InterruptedError('cancelled; published batches are kept')
        current = (args.world / 'store/active').read_text().strip()
        index = read(args.world / 'store/revisions' / current)
        placed = {p['id'] for p in index['placements']}
        operations, done = [], []
        for key in batch:
            record = manifest['regions'][key]
            i, j = map(int, key.split(','))
            x0, y0, x1, y1 = record['bounds_local']
            place = {'position_m': [(x0 + x1) / 2, (y0 + y1) / 2, 0], 'rotation_xyzw': [0, 0, 0, 1], 'scale': 1}
            asset = ident('surface:' + key)
            operations += [
                {'kind': 'asset', 'value': {'id': asset, 'glb': f'urban/surface_{i}_{j}.glb',
                    'materials': [material_of(n) for n in record['materials']], 'collision': 'mesh', 'lod': None,
                    'cast_shadow': True, 'covers': terrain_ident('placement:' + key)}},
                {'kind': 'placement', 'value': {'id': ident('place-surface:' + key), 'asset': asset, **place}}]
            if record.get('water_sha256'):
                wet = ident('water:' + key)
                operations += [
                    {'kind': 'asset', 'value': {'id': wet, 'glb': f'urban/water_{i}_{j}.glb',
                        'materials': [ident('material:water')] * record['water_parts'], 'collision': 'none',
                        'lod': None, 'cast_shadow': False, 'water_surface': True}},
                    {'kind': 'placement', 'value': {'id': ident('place-water:' + key), 'asset': wet, **place}}]
            elif ident('place-water:' + key) in placed:  # regenerated without water
                operations += [{'kind': 'delete', 'type': 'placement', 'id': ident('place-water:' + key)},
                               {'kind': 'delete', 'type': 'asset', 'id': ident('water:' + key)}]
            if record.get('marks_sha256'):  # painted lines: seen, never collided with, casting no shadow
                paint = ident('marks:' + key)
                operations += [
                    {'kind': 'asset', 'value': {'id': paint, 'glb': f'urban/marks_{i}_{j}.glb',
                        'materials': [ident('material:paint')] * record['marks_parts'], 'collision': 'none',
                        'lod': None, 'cast_shadow': False}},
                    {'kind': 'placement', 'value': {'id': ident('place-marks:' + key), 'asset': paint, **place}}]
            elif ident('place-marks:' + key) in placed:
                operations += [{'kind': 'delete', 'type': 'placement', 'id': ident('place-marks:' + key)},
                               {'kind': 'delete', 'type': 'asset', 'id': ident('marks:' + key)}]
            done.append(key)
        missing = [{'kind': 'material', 'value': flat_material(k)} for k in FLAT
                   if ident('material:' + k) not in index['materials']]
        packet = args.world / 'source/urban.delta.json'
        save(packet, {'version': 2, 'world': world['id'], 'kind': 'transaction', 'operations': missing + operations})
        digest = revision.change(args.world / 'store', current, delta=packet, tools=args.tools,
                                 cancel=args.cancel, cache=ROOT / 'build/assetc-cache')
        for key in done:
            manifest['regions'][key]['published'] = content(manifest['regions'][key])
        save(path, manifest)
        sent += len(done)
        print(json.dumps({'published_regions': sent, 'of': len(keys), 'revision': digest}), flush=True)


def run(args):
    started = time.monotonic()
    fork(args.source, args.world)
    world = read(args.world / 'world.json')
    terrain = read(args.world / 'source/playable/generation.json')['regions']
    surface = BaseSurface(args.world / 'source/playable', terrain)
    active = (args.world / 'store/active').read_text().strip()
    index = read(args.world / 'store/revisions' / active)
    authored_water = [(shapely.polygons(np.array(w['polygon_m'], dtype=float) * [1, -1]), float(w['surface_y_m']))
                      for w in index['features']['water']]
    footprints = read(args.world / 'source/playable/authored_ground.json')['footprints']
    authored = shapely.union_all([shapely.box(*b) for b in footprints])
    sources = Sources(args.cache, world)
    water = Water(sources, surface, authored_water, authored)

    folder = args.world / 'source/urban'
    folder.mkdir(exist_ok=True)
    path = folder / 'generation.json'
    inputs = {'database_sha256': read(args.cache / 'acquisition-report.json')['database_sha256'], 'recipe': RECIPE}
    manifest = read(path) if path.exists() else {'inputs': inputs, 'regions': {}}
    if manifest['inputs'] != inputs:
        if not args.regenerate: raise ValueError('source or recipe changed; pass --regenerate')
        manifest = {'inputs': inputs, 'regions': {}}

    keys = sorted((k for k, r in terrain.items() if r.get('sha256')),
                  key=lambda k: math.dist((250, 250), centre(terrain[k])))  # Castlefield outwards
    if args.extent:
        keys = [k for k in keys if max(abs(a - 250) for a in centre(terrain[k])) <= args.extent / 2]
    graded = manifest.get('graded', [])
    if args.grade:
        x0, y0, x1, y1 = args.grade
        graded = sorted(k for k, r in terrain.items()
                        if r.get('sha256') and x0 <= centre(r)[0] < x1 and y0 <= centre(r)[1] < y1)
    if args.ungrade: graded = []
    manifest['graded'] = graded
    keys = generation_order(keys, graded)
    stamp = grading_stamp(graded)
    grading = None
    for key in args.redo or []:  # squares a change is known to affect, without rebuilding the county
        manifest['regions'].pop(key, None)
        manifest.setdefault('redone', []).append(key)
    made = 0
    for number, key in enumerate(keys):
        if args.cancel and args.cancel.exists(): raise InterruptedError('cancelled; completed regions are kept')
        i, j = map(int, key.split(','))
        record = manifest['regions'].get(key)
        target = folder / f'surface_{i}_{j}.glb'
        wanted = stamp if key in graded else None
        if record and record.get('graded') == wanted and pinned_current(record, key, graded, manifest['regions']) and (
                record['state'] == 'empty' or (
                target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == record.get('sha256'))): continue
        bounds = terrain[key]['bounds_local']
        if wanted and grading is None:
            grading = make_grading(world, terrain, surface, sources, authored, graded, args.dtm)
            print(json.dumps({'graded_squares': len(graded), 'seconds': round(time.monotonic() - started)}), flush=True)
        try:
            result = region_glbs(surface, sources, water, authored, key, bounds, grading)
        except Exception as error:
            raise RuntimeError(f'region {key}: {type(error).__name__}: {error}') from error
        if result is None:
            manifest['regions'][key] = {'state': 'empty'}
        else:
            raw, names, water_raw, marks_raw, report = result
            atomic(target, raw)
            record = {'state': 'generated', 'sha256': hashlib.sha256(raw).hexdigest(), 'materials': names,
                      'bounds_local': bounds, **report}
            if wanted: record.update(graded=wanted, pins=pins(key, graded, manifest['regions']))
            if water_raw:
                atomic(folder / f'water_{i}_{j}.glb', water_raw)
                record['water_sha256'] = hashlib.sha256(water_raw).hexdigest()
                record['water_parts'] = len(read_glb(water_raw)[1])
            if marks_raw:
                atomic(folder / f'marks_{i}_{j}.glb', marks_raw)
                record['marks_sha256'] = hashlib.sha256(marks_raw).hexdigest()
                record['marks_parts'] = len(read_glb(marks_raw)[1])
            manifest['regions'][key] = record
        made += 1
        if wanted or made % 25 == 0:  # every heavy graded square is a resumable checkpoint
            save(path, manifest)
            print(json.dumps({'regions': number + 1, 'of': len(keys), 'seconds': round(time.monotonic() - started)}),
                  flush=True)
    save(path, manifest)
    print(json.dumps({'generated': made, 'seconds': round(time.monotonic() - started),
                      'bytes': sum(f.stat().st_size for f in folder.glob('*.glb'))}), flush=True)
    if args.publish:
        grading = None  # the survey and heights are large, and publishing needs the memory
        surface.cache.clear()
        water.cache.clear()
        gc.collect()
        publish(args, world, path, manifest, keys)
        snap_places(args.world, sources)


def centre(record):
    x0, y0, x1, y1 = record['bounds_local']
    return (x0 + x1) / 2, (y0 + y1) / 2


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True, help='finished terrain county world')
    p.add_argument('--world', type=Path, required=True, help='separate urban world (created as a copy)')
    p.add_argument('--cache', type=Path, required=True, help='data/cache/urban')
    p.add_argument('--extent', type=int, help='only regions within this square (m) around Castlefield')
    p.add_argument('--publish', action='store_true')
    p.add_argument('--redo', action='append', help='square "i,j" to generate again (repeatable)')
    p.add_argument('--grade', type=float, nargs=4, metavar=('X0', 'Y0', 'X1', 'Y1'),
                   help='grade the squares centred in this box (local metres); remembered in the world')
    p.add_argument('--ungrade', action='store_true', help='return graded squares to the coarse ground')
    p.add_argument('--dtm', type=Path, default=ROOT / 'data/cache/ea-county', help='1 m survey archives')
    p.add_argument('--regenerate', action='store_true')
    p.add_argument('--batch', type=int, default=256, help='most regions per publish')
    p.add_argument('--batch-mib', type=int, default=220, help='most source mesh MiB per publish')
    p.add_argument('--tools', type=Path, default=ROOT / 'build/tools')
    p.add_argument('--cancel', type=Path)
    run(p.parse_args())
