"""Regional analysis on a north-up orthometric grid. No modification of baked elevations."""
import heapq
import math

import numpy as np

# Clockwise from grid north. Offsets are in row, column order.
D8 = ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))


def drainage(terrain, water, spacing=30., initiation_m2=90000., outlets=None):
    """Priority flood and D8 drainage. Boundary cells are open outlets, and so
    are any `outlets` cells (mapped water as sinks: streams end where it
    begins instead of flooding its basin to the lowest spill). By default
    there are no extra outlets.

    The priority queue orders ties by linear index. A flat routes to the
    previously popped parent. Strictly descending alternatives use greatest
    drop per metre. Thus every link goes to a lower flood rank, without
    adding epsilon to the measured heights. All derived arrays are regional.
    """
    z = np.asarray(terrain, dtype=np.float64)
    water = np.asarray(water, dtype=bool)
    if (z.ndim != 2 or min(z.shape) < 3 or z.size > 1024**2 or water.shape != z.shape or
            not np.isfinite(z).all() or not math.isfinite(spacing) or spacing <= 0 or
            not math.isfinite(initiation_m2) or initiation_m2 <= 0):
        raise ValueError("expected bounded complete metric analysis grid")
    rows, cols = z.shape
    sea = water.ravel()
    filled = z.flatten()
    receptor = np.full(z.size, -1, dtype="<i4")
    direction = np.full(z.size, 255, dtype="u1")
    order = np.empty(z.size, dtype="<i4")
    boundary = np.ones(z.shape, dtype=bool)
    boundary[1:-1, 1:-1] = False
    if outlets is not None:
        outlets = np.asarray(outlets, dtype=bool)
        if outlets.shape != z.shape:
            raise ValueError("outlet mask differs from the analysis grid")
        boundary |= outlets  # open: seeded, never re-routed
    seen = boundary.ravel().copy()
    q = [(float(filled[i]), int(i)) for i in np.flatnonzero(seen)]
    heapq.heapify(q)
    offsets = [(dr, dc, spacing*math.hypot(dr, dc)) for dr, dc in D8]
    count = 0
    while q:
        level, p = heapq.heappop(q)
        order[count] = p
        count += 1
        r, c = divmod(p, cols)
        steepest = 0.
        for d, (dr, dc, distance) in enumerate(offsets):
            y, x = r+dr, c+dc
            if not (0 <= y < rows and 0 <= x < cols):
                continue
            k = y*cols+x
            if not seen[k]:
                seen[k] = True
                filled[k] = max(level, filled[k])
                receptor[k] = p
                direction[k] = (d+4) % 8
                heapq.heappush(q, (float(filled[k]), k))
            elif not boundary[r, c]:
                slope = (level-filled[k])/distance
                if slope > steepest:
                    steepest = slope
                    receptor[p] = k
                    direction[p] = d
    if count != z.size:
        raise ValueError("unvisited grid cells")
    # A cell touching the analysis margin may receive runoff from outside.
    # Carry that uncertainty downstream instead of claiming a full catchment.
    edge = np.ones(z.shape, dtype=bool)
    edge[2:-2, 2:-2] = False
    truncated = edge.ravel()
    cells = np.ones(z.size, dtype="<u4")
    strahler = np.zeros(z.size, dtype="u1")
    highest = strahler.copy()
    ties = strahler.copy()
    for entry in order[::-1]:
        p = int(entry)
        k = receptor[p]
        if cells[p]*float(spacing**2) >= initiation_m2:
            strahler[p] = max(1, int(highest[p])+int(ties[p] >= 2))
        if k >= 0:
            cells[k] += cells[p]
            truncated[k] |= truncated[p]
            if strahler[p] > highest[k]:
                highest[k], ties[k] = strahler[p], 1
            elif strahler[p] == highest[k]:
                ties[k] += 1
    outlet = np.empty(z.size, dtype="<u4")
    drainage_z = np.empty_like(filled)
    for entry in order:
        p = int(entry)
        k = receptor[p]
        outlet[p] = p if k < 0 else outlet[k]
        drainage_z[p] = filled[p] if sea[p] or strahler[p] else (np.nan if k < 0 else drainage_z[k])
    if int(cells[receptor < 0].sum()) != z.size:
        raise ValueError("flow conservation failed")
    # Regional derivatives use measured H, not the geoid gradient or filled grid.
    south, east = np.gradient(z, spacing)
    gradient = np.hypot(east, south)
    azimuth = np.degrees(np.arctan2(-east, south)) % 360.
    azimuth[gradient < 1e-10] = np.nan
    area = cells.reshape(z.shape)*float(spacing**2)
    twi = np.log((area/spacing)/np.maximum(gradient, .001))
    streams = strahler.copy()
    streams[sea] = 0
    return {
        "conditioned_m": filled.reshape(z.shape),
        "fill_depth_m": filled.reshape(z.shape)-z,
        "flow_d8": direction.reshape(z.shape),
        "catchment_outlet": outlet.reshape(z.shape),
        "contributing_area_m2": area,
        "strahler": streams.reshape(z.shape),
        "touches_margin": truncated.reshape(z.shape),
        "height_above_drainage_m": (filled-drainage_z).reshape(z.shape),
        "slope_deg": np.degrees(np.arctan(gradient)),
        "aspect_deg": azimuth,
        "laplacian_per_m": np.gradient(south, spacing, axis=0)+np.gradient(east, spacing, axis=1),
        "wetness_index": twi,
    }
