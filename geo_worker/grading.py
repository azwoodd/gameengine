"""Real ground and structure levels for county roads and railways, from the Environment Agency 1 m terrain.

The terrain data is bare earth: it already holds cuttings and embankments, and has bridges removed. So roads and
rail on the ground take their height from it (smoothed only where it would make an impossible gradient), and
bridges run between their real ends, raised where needed to clear what passes under them. Clearances and gradient
limits are blockout assumptions, not surveyed values.
"""
from collections import OrderedDict
from pathlib import Path
import re
import zipfile

import numpy as np
import shapely
from shapely import STRtree
from scipy.ndimage import minimum_filter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import spsolve

STEP = 6.0  # spacing of height points along a line
GROUND_GRADIENT = {'road': 0.10, 'rail': 0.035, 'tram': 0.08}  # footpaths follow the ground as it is
BRIDGE_GRADIENT = {'road': 0.08, 'rail': 0.03, 'tram': 0.06, 'paved': 0.12, 'soil': 0.12}
CLEARANCE = {'road': 5.3, 'rail': 5.0, 'tram': 5.0, 'paved': 2.8, 'soil': 2.8}  # headroom over what is crossed
DECK_THICKNESS = {'road': 0.7, 'rail': 0.7, 'tram': 0.7, 'paved': 0.35, 'soil': 0.35}


class Raster:
    """Heights on a 1 m grid in local metres: values[row from south, column from west], NaN where unknown."""
    def __init__(self, x0, y0, values):
        self.x0, self.y0, self.values = x0, y0, values

    def sample(self, xy):
        """Bilinear between cell centres, using whichever of the four neighbours are known."""
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        rows, cols = self.values.shape
        fx, fy = xy[:, 0] - self.x0 - 0.5, xy[:, 1] - self.y0 - 0.5
        j, i = np.floor(fx).astype(int), np.floor(fy).astype(int)
        total, weight = np.zeros(len(xy)), np.zeros(len(xy))
        for di in (0, 1):
            for dj in (0, 1):
                a, b = np.clip(i + di, 0, rows - 1), np.clip(j + dj, 0, cols - 1)
                value = self.values[a, b]
                w = (fy - i if di else 1 - (fy - i)) * (fx - j if dj else 1 - (fx - j))
                known = np.isfinite(value)
                total += np.where(known, value, 0) * w * known
                weight += w * known
        inside = (xy[:, 0] >= self.x0) & (xy[:, 0] <= self.x0 + cols) & (xy[:, 1] >= self.y0) & (xy[:, 1] <= self.y0 + rows)
        out = np.full(len(xy), np.nan)
        use = inside & (weight > 1e-6)
        out[use] = total[use] / weight[use]
        return out


class Dtm:
    """The Environment Agency 1 m terrain, read from its downloaded archives."""
    def __init__(self, folder, origin, h0, keep=6):
        import rasterio
        self.h0, self.keep, self.cache, self.tiles = h0, keep, OrderedDict(), []
        for archive in sorted(Path(folder).glob('*.zip')):
            with zipfile.ZipFile(archive) as z:
                name = next(n for n in z.namelist() if n.lower().endswith('.tif'))
            # The name goes into a GDAL path: a plain relative path only.
            if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_./-]*', name) or '..' in name.split('/'):
                raise ValueError(f'{archive.name}: unexpected tile name {name!r}')
            # GDAL path syntax avoids URL parsing of '#' in Windows temporary directories.
            path = f'/vsizip/{{{archive.resolve().as_posix()}}}/{name}'
            with rasterio.open(path) as ds:
                b = ds.bounds
                box = (round(b.left - origin[0]), round(b.bottom - origin[1]),
                       round(b.right - origin[0]), round(b.top - origin[1]))
            self.tiles.append((box, path))
        if not self.tiles: raise ValueError(f'no terrain tiles in {folder}')

    def _tile(self, number):
        if number in self.cache:
            self.cache.move_to_end(number)
            return self.cache[number]
        import rasterio
        with rasterio.open(self.tiles[number][1]) as ds:
            values = ds.read(1).astype(np.float32)[::-1]
            if ds.nodata is not None: values = np.where(values == np.float32(ds.nodata), np.nan, values)
        values = values - np.float32(self.h0)
        self.cache[number] = values
        if len(self.cache) > self.keep: self.cache.popitem(last=False)
        return values

    def window(self, box):
        x0, y0 = int(np.floor(box[0])), int(np.floor(box[1]))
        x1, y1 = int(np.ceil(box[2])), int(np.ceil(box[3]))
        out = np.full((y1 - y0, x1 - x0), np.nan, dtype=np.float32)
        for number, ((left, bottom, right, top), _) in enumerate(self.tiles):
            l, r, lo, hi = max(left, x0), min(right, x1), max(bottom, y0), min(top, y1)
            if l >= r or lo >= hi: continue
            out[lo - y0:hi - y0, l - x0:r - x0] = self._tile(number)[lo - bottom:hi - bottom, l - left:r - left]
        return Raster(x0, y0, out)

    def height(self, xy):
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        out = np.full(len(xy), np.nan)
        blocks, index = np.unique(np.floor(xy / 1000).astype(int), axis=0, return_inverse=True)
        index = index.ravel()
        for number, (i, j) in enumerate(blocks):
            use = index == number
            out[use] = self.window((i * 1000 - 2, j * 1000 - 2, i * 1000 + 1002, j * 1000 + 1002)).sample(xy[use])
        return out


def _reach(count, a, b, weight, sources, values):
    """For every node, the least of value + path weight over the source nodes."""
    values = np.asarray(values, dtype=float)
    least = values.min()
    pair = np.sort(np.column_stack([a, b]), axis=1)
    order = np.lexsort((weight, pair[:, 1], pair[:, 0]))
    pair, weight = pair[order], np.asarray(weight)[order]
    first = np.ones(len(pair), dtype=bool)
    first[1:] = (pair[1:] != pair[:-1]).any(axis=1)  # repeated segments would otherwise add up
    pair, weight = pair[first], weight[first] + 1e-9
    order = np.lexsort((values, sources))
    sources, values = np.asarray(sources)[order], values[order]
    first = np.ones(len(sources), dtype=bool)
    first[1:] = sources[1:] != sources[:-1]
    sources, values = sources[first], values[first]
    rows = np.concatenate([pair[:, 0], pair[:, 1], np.full(len(sources), count)])
    cols = np.concatenate([pair[:, 1], pair[:, 0], sources])
    data = np.concatenate([weight, weight, values - least + 1e-9])
    graph = coo_matrix((data, (rows, cols)), shape=(count + 1, count + 1)).tocsr()
    return dijkstra(graph, indices=count)[:count] + least


def solve(lines, ground):
    """Heights along every line.

    lines: [{'line': (N,2), 'kind': 'road'|'rail'|'tram'|'paved'|'soil', 'bridge': bool, 'level': int}];
    ground(xy) -> terrain heights. Lines are joined where they share a point. Returns [(xy, z)] in the same order,
    with a point at least every STEP metres.
    """
    if not lines: return []
    dense = [shapely.get_coordinates(shapely.segmentize(shapely.linestrings(l['line']), STEP)) for l in lines]
    stacked = np.concatenate(dense)
    # Coincident samples on an overpass and the road beneath are NOT a junction.
    # Keep levels separate; only explicit line endpoints may connect a bridge to
    # its ground approach. Interior crossings must retain independent heights.
    layers = np.concatenate([np.full(len(d), l['level'] if l['bridge'] else 0)
                             for l, d in zip(lines, dense)])
    keys = np.column_stack([np.round(stacked, 2), layers])
    endpoints = {}
    offset = 0
    for l, d in zip(lines, dense):
        for local in (0, len(d) - 1):
            endpoints.setdefault(tuple(keys[offset + local, :2]), []).append((offset + local, l))
        offset += len(d)
    for members in endpoints.values():
        ground_kinds = {l['kind'] for _, l in members if not l['bridge']}
        for at, l in members:
            if l['bridge'] and l['kind'] in ground_kinds:
                keys[at, 2] = 0
    _, first, index = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    xy, count = stacked[first], len(first)
    per = np.split(index.ravel(), np.cumsum([len(d) for d in dense])[:-1])
    a = np.concatenate([p[:-1] for p in per])
    b = np.concatenate([p[1:] for p in per])
    owner = np.concatenate([np.full(len(p) - 1, k) for k, p in enumerate(per)])
    bridge = np.array([l['bridge'] for l in lines], dtype=bool)[owner]
    kind = np.array([l['kind'] for l in lines])[owner]
    level = np.array([l['level'] if l['bridge'] else 0 for l in lines])[owner]
    length = np.linalg.norm(xy[a] - xy[b], axis=1)

    terrain = np.asarray(ground(xy), dtype=float)
    on_bridge = np.zeros(count, dtype=bool)
    on_bridge[a[bridge]] = on_bridge[b[bridge]] = True

    # Where a bridge starts, the terrain data is often worn back: take the highest ground a few metres away.
    z = terrain.copy()
    for here, there in ((a, b), (b, a)):
        use = ~bridge & on_bridge[here]
        np.maximum.at(z, here[use], terrain[there[use]])

    # Ground-level road and rail: the terrain, evened out only where it is steeper than they could be.
    vehicle = np.isin(kind, list(GROUND_GRADIENT))
    limit = np.where(bridge, [BRIDGE_GRADIENT[k] for k in kind], [GROUND_GRADIENT.get(k, 1.0) for k in kind])
    _even_out(z, a, b, length * limit, vehicle & ~bridge)

    if bridge.any():
        # A structure stands on the ground where it meets ground of its own sort, or where the mapping stops.
        # (Steps and paths joining a road deck halfway do not hold it down.)
        def nodes_of(mask):
            out = np.zeros(count, dtype=bool)
            out[a[mask]] = out[b[mask]] = True
            return out

        rail = np.isin(kind, ('rail', 'tram'))
        road = kind == 'road'
        feet = (nodes_of(bridge & road) & nodes_of(~bridge & road)) | (nodes_of(bridge & rail) & nodes_of(~bridge & rail))
        feet |= nodes_of(bridge) & ~nodes_of(bridge & vehicle) & nodes_of(~bridge)
        degree = np.bincount(np.concatenate([a, b]), minlength=count)
        ways = np.bincount(np.concatenate([a[vehicle], b[vehicle]]), minlength=count)
        feet |= nodes_of(bridge) & ((degree == 1) | (ways == 1))
        inner = np.flatnonzero(nodes_of(bridge) & ~feet)
        _span(z, a, b, bridge, length, terrain, feet, inner)
        _even_out(z, a, b, length * limit, vehicle)  # ramps wherever the two ends cannot be joined directly
        _headroom(z, xy, a, b, bridge, level, kind, length * limit, terrain, feet, inner)
    return [(d, z[p]) for d, p in zip(dense, per)]


def _even_out(z, a, b, rise, mask):
    """Change heights as little as possible so no marked segment climbs more than its allowed rise."""
    if not mask.any(): return
    nodes = np.unique(np.concatenate([a[mask], b[mask]]))
    upper = _reach(len(z), a[mask], b[mask], rise[mask], nodes, z[nodes])
    lower = -_reach(len(z), a[mask], b[mask], rise[mask], nodes, -z[nodes])
    z[nodes] = (upper[nodes] + lower[nodes]) / 2


def _span(z, a, b, bridge, length, terrain, feet, inner):
    """Straight between the places where a structure meets the ground, shared out where it forks."""
    if not len(inner): return
    count = len(z)
    ba, bb = a[bridge], b[bridge]
    conductance = 1 / np.maximum(length[bridge], 0.01)
    adjacency = coo_matrix((np.concatenate([conductance, conductance]),
                            (np.concatenate([ba, bb]), np.concatenate([bb, ba]))), shape=(count, count)).tocsr()
    laplacian = coo_matrix((np.asarray(adjacency.sum(axis=1)).ravel(), (np.arange(count), np.arange(count))),
                           shape=(count, count)).tocsr() - adjacency
    _, label = connected_components(adjacency, directed=False)
    known = np.flatnonzero(feet)
    anchored = np.isin(label[inner], np.unique(label[known]))
    for loop in np.unique(label[inner[~anchored]]):  # a loop with no end: level, clear of the ground
        members = inner[label[inner] == loop]
        z[members] = np.median(terrain[members]) + CLEARANCE['road']
    inner = inner[anchored]
    if len(inner):
        rhs = -laplacian[inner][:, known] @ z[known]
        z[inner] = np.atleast_1d(spsolve(laplacian[inner][:, inner].tocsc(), rhs))


def _headroom(z, xy, a, b, bridge, level, kind, rise, terrain, feet, inner):
    """Lift decks clear of the ground and of everything passing under, lowest structures first, with ramps."""
    if not len(inner): return
    count = len(z)
    ba, bb, weight = a[bridge], b[bridge], rise[bridge]
    stands = np.flatnonzero(feet)

    def lift(sources, needed):
        floor = -_reach(count, ba, bb, weight, sources, -needed)
        ceiling = _reach(count, ba, bb, weight, stands, z[stands]) if len(stands) else np.full(count, np.inf)
        raised = np.minimum(np.maximum(z[inner], floor[inner]), np.maximum(ceiling[inner], z[inner]))
        z[inner] = np.where(np.isfinite(raised), raised, z[inner])

    lift(inner, terrain[inner] + 0.05)
    ends = np.stack([a, b], axis=1)
    segments = shapely.linestrings(xy[ends])
    tree = STRtree(segments)
    for lv in np.unique(level[bridge]):
        over = np.flatnonzero(bridge & (level == lv))
        mine, other = tree.query(segments[over], predicate='intersects')
        mine = over[mine]
        use = (~bridge[other]) | (level[other] < lv)
        use &= (ends[mine][:, :, None] != ends[other][:, None, :]).all(axis=(1, 2))  # joined is not crossing
        mine, other = mine[use], other[use]
        if not len(mine): continue
        points = shapely.centroid(shapely.intersection(segments[mine], segments[other]))
        t = np.clip(shapely.line_locate_point(segments[other], points, normalized=True), 0, 1)
        under = z[a[other]] + (z[b[other]] - z[a[other]]) * t
        needed = under + np.array([CLEARANCE[k] for k in kind[other]]) + \
            np.array([DECK_THICKNESS[k] for k in kind[mine]])
        lift(np.concatenate([a[mine], b[mine]]), np.concatenate([needed, needed]))


# ---- the ground ------------------------------------------------------------------------------------------
RUN = 6.0    # beside a road or railway, the ground returns from its level to the terrain over this distance
FADE = 40.0  # graded ground eases back to the old ground at the edge of the graded area
CELL = 25.0  # the county's terrain lattice


def flatten(raster, segments, halves, cut_only=False):
    """Level the terrain across each segment (M,2,3: two ends with heights) out to its half width.
    cut_only: lower the ground where it stands above the line, never raise it."""
    values = raster.values
    rows, cols = values.shape
    strength, total, weight = np.zeros(values.shape), np.zeros(values.shape), np.zeros(values.shape)
    for (p, q), half in zip(segments, halves):
        reach = half + RUN
        j0 = max(int(np.floor(min(p[0], q[0]) - reach - raster.x0)), 0)
        j1 = min(int(np.ceil(max(p[0], q[0]) + reach - raster.x0)) + 1, cols)
        i0 = max(int(np.floor(min(p[1], q[1]) - reach - raster.y0)), 0)
        i1 = min(int(np.ceil(max(p[1], q[1]) + reach - raster.y0)) + 1, rows)
        if j0 >= j1 or i0 >= i1: continue
        x = raster.x0 + 0.5 + np.arange(j0, j1) - p[0]
        y = (raster.y0 + 0.5 + np.arange(i0, i1) - p[1])[:, None]
        dx, dy = q[0] - p[0], q[1] - p[1]
        t = np.clip((x * dx + y * dy) / max(dx * dx + dy * dy, 1e-9), 0, 1)
        k = np.clip(1 - (np.hypot(x - t * dx, y - t * dy) - half) / RUN, 0, 1)
        w = (k / (1.0001 - k)) ** 2  # the line a place is on decides its height, whatever runs nearby
        part = np.s_[i0:i1, j0:j1]
        strength[part] = np.maximum(strength[part], k)
        total[part] += w * (p[2] + t * (q[2] - p[2]))
        weight[part] += w
    out = values.copy()
    use = weight > 0
    line = total[use] / weight[use]
    terrain = np.where(np.isfinite(values[use]), values[use], line)
    if cut_only: line = np.minimum(line, terrain)
    out[use] = terrain + strength[use] * (line - terrain)
    return Raster(raster.x0, raster.y0, out)


class Ground:
    """Ground height as a function of position alone: the terrain inside the graded area, the old ground outside
    it, and a ramp between. Neighbouring squares therefore always meet."""
    def __init__(self, terrain, old, area):
        self.terrain, self.old, self.area = terrain, old, area
        self.edge = shapely.boundary(area)
        shapely.prepare(self.area)

    def __call__(self, xy):
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        if len(xy) > 1000:  # triangle corners repeat: work each place out once
            unique, back = np.unique(xy, axis=0, return_inverse=True)
            if len(unique) < len(xy) * 0.7: return self(unique)[back.ravel()]
        old = np.asarray(self.old(xy), dtype=float)
        new = self.terrain.sample(xy)
        weight = np.zeros(len(xy))
        inside = shapely.contains_xy(self.area, xy[:, 0], xy[:, 1])
        if inside.any():
            weight[inside] = np.clip(shapely.distance(shapely.points(xy[inside]), self.edge) / FADE, 0, 1)
        out = np.where(np.isfinite(new), old + weight * (new - old), old)
        return np.where(np.isfinite(old), out, new)


def refine(bounds, height, tolerance=0.25):
    """Ground triangles for one square: the 25 m lattice, each cell split 2, 4 or 8 ways where the ground bends.
    Cells without a height are left out (authored ground)."""
    x0, y0, x1, y1 = bounds
    fine = CELL / 8
    nx, ny = int(round((x1 - x0) / fine)), int(round((y1 - y0) / fine))
    gx, gy = np.meshgrid(x0 + np.arange(nx + 1) * fine, y0 + np.arange(ny + 1) * fine)
    h = np.asarray(height(np.column_stack([gx.ravel(), gy.ravel()])), dtype=float).reshape(gx.shape)
    out = []
    for i in range(0, ny, 8):
        for j in range(0, nx, 8):
            block = h[i:i + 9, j:j + 9]
            if not np.isfinite(block).all(): continue
            for step in (8, 4, 2, 1):
                if step == 1 or _misfit(block, step) <= tolerance: break
            for a in range(0, 8, step):
                for b in range(0, 8, step):
                    corner = lambda di, dj: (gx[i + a + di, j + b + dj], gy[i + a + di, j + b + dj], h[i + a + di, j + b + dj])
                    sw, se, ne, nw = corner(0, 0), corner(0, step), corner(step, step), corner(step, 0)
                    out.append((sw, se, ne))
                    out.append((sw, ne, nw))
    return np.array(out, dtype=float).reshape(-1, 3, 3)


def _misfit(block, step):
    """Largest difference between a 9 x 9 block of heights and triangles spanning every `step` samples."""
    v, u = np.mgrid[0:9, 0:9]
    i, j = np.minimum(v // step, 8 // step - 1) * step, np.minimum(u // step, 8 // step - 1) * step
    fv, fu = (v - i) / step, (u - j) / step
    sw, se = block[i, j], block[i, j + step]
    nw, ne = block[i + step, j], block[i + step, j + step]
    flat = np.where(fu >= fv, sw + fu * (se - sw) + fv * (ne - se), sw + fv * (nw - sw) + fu * (ne - nw))
    return float(np.abs(block - flat).max())


# ---- the whole graded area -------------------------------------------------------------------------------
VERGE = 1.0      # level ground beyond the edge of a road
RAIL_HALF = 3.4


class Grading:
    """Everything the graded squares need, worked out once for the whole area so that neighbours agree.

    squares: {key: bounds}; pieces: transport pieces with line, kind, bridge, level, width, pavement;
    old(xy): the ungraded ground (NaN where authored); dtm: the survey.
    """
    def __init__(self, dtm, old, squares, pieces, authored=None, pavement=2.0):
        self.dtm, self.old, self.squares, self.pieces, self.authored = dtm, old, squares, pieces, authored
        area = shapely.union_all([shapely.box(*b) for b in squares.values()])
        self.area = shapely.difference(area, authored) if authored is not None else area

        def survey(xy):
            z = np.array(dtm.height(xy), dtype=float)
            gap = ~np.isfinite(z)
            if gap.any(): z[gap] = old(xy[gap])
            return np.nan_to_num(z)

        self.profiles = solve(pieces, survey)
        sets = {False: ([np.zeros((0, 2, 3))], [np.zeros(0)]), True: ([np.zeros((0, 2, 3))], [np.zeros(0)])}
        for piece, (xy, z) in zip(pieces, self.profiles):
            if piece['kind'] not in GROUND_GRADIENT: continue
            half = RAIL_HALF if piece['kind'] != 'road' else \
                piece['width'] / 2 + (pavement if piece['pavement'] else 0) + VERGE
            segment = np.stack([np.column_stack([xy[:-1], z[:-1]]), np.column_stack([xy[1:], z[1:]])], axis=1)
            if piece['bridge']:  # only where the deck is not clear of the ground, which is then cut down for it
                segment = segment[survey((xy[:-1] + xy[1:]) / 2) > (z[:-1] + z[1:]) / 2 - 0.3]
                segment[:, :, 2] -= 0.08
            segments, halves = sets[piece['bridge']]
            segments.append(segment)
            halves.append(np.full(len(segment), half))
        self.lines = {}  # False: roads and rail on the ground; True: decks that need ground cut away
        for kind, (segments, halves) in sets.items():
            segments, halves = np.concatenate(segments), np.concatenate(halves)
            self.lines[kind] = (segments, halves, STRtree(shapely.linestrings(segments[:, :, :2])
                                                          if len(segments) else []))
        self.cache = {}
        self.bridges = [k for k, piece in enumerate(pieces) if piece['bridge']]
        self.bridge_tree = STRtree([shapely.linestrings(self.profiles[k][0]) for k in self.bridges])

    def surfaces(self, bounds):
        """(ground height, level water is measured from) as functions of position, for one square."""
        box = (bounds[0] - 60, bounds[1] - 60, bounds[2] + 60, bounds[3] + 60)
        raster = self.dtm.window(box)
        level = raster
        for cut_only, (segments, halves, tree) in self.lines.items():
            near = np.sort(tree.query(shapely.box(*box), predicate='intersects'))
            level = flatten(level, segments[near], halves[near], cut_only)
        lowest = minimum_filter(np.where(np.isfinite(raster.values), raster.values, 1e9), size=15)
        low = Raster(raster.x0, raster.y0, np.where(lowest < 1e8, lowest, np.nan))
        return Ground(level, self.old, self.area), Ground(low, self.old, self.area)

    def height(self, xy):
        """Ground anywhere: graded inside the graded squares, the old ground elsewhere."""
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        out = np.array(self.old(xy), dtype=float)
        for key, (x0, y0, x1, y1) in self.squares.items():
            use = (xy[:, 0] >= x0) & (xy[:, 0] < x1) & (xy[:, 1] >= y0) & (xy[:, 1] < y1)
            if not use.any(): continue
            if key not in self.cache: self.cache[key] = self.surfaces((x0, y0, x1, y1))[0]
            out[use] = self.cache[key](xy[use])
        return out

    def decks(self, bounds):
        """The parts of every structure inside the square, outside authored ground: [(piece, xy, z)]."""
        box = shapely.box(*bounds)
        if self.authored is not None: box = shapely.difference(box, self.authored)
        out = []
        for number in np.sort(self.bridge_tree.query(box, predicate='intersects')):
            xy, z = self.profiles[self.bridges[number]]
            line = shapely.linestrings(xy)
            along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
            for part in shapely.get_parts(shapely.intersection(line, box)):
                if part.geom_type != 'LineString' or part.length < 0.5: continue
                points = shapely.get_coordinates(part)
                at = shapely.line_locate_point(line, shapely.points(points))
                # Derive lateral directions BEFORE clipping. Recomputing endpoint
                # tangents in each tile gives different full-width ports at bends.
                tangent = np.gradient(xy, axis=0)
                tangent /= np.maximum(np.linalg.norm(tangent, axis=1)[:, None], 1e-9)
                side = np.column_stack([-tangent[:, 1], tangent[:, 0]])
                offsets = np.column_stack([np.interp(at, along, side[:, axis]) for axis in (0, 1)])
                piece = {**self.pieces[self.bridges[number]], 'deck_offsets': offsets}
                out.append((piece, points, np.interp(at, along, z)))
        return out
