"""Conforming channel geometry for the urban terrain pass.

The mapped bank outline is real source geometry; bed depth and bank width are
explicit gameplay parameters, not bathymetric measurements. Partitioning each
terrain cell at both bank outlines avoids losing narrow canals on a 25 m grid.
This module never writes to a world or flattens a river to a single elevation.
"""
from dataclasses import dataclass
import numpy as np
import shapely


@dataclass
class Channel:
    footprint: object
    depth_m: float = 1.5
    bank_m: float = 1.0
    freeboard_m: float = .3

    def __post_init__(self):
        if self.footprint.geom_type not in ('Polygon', 'MultiPolygon') or not self.footprint.is_valid:
            raise ValueError('valid mapped water polygon required')
        if not (0 < self.depth_m <= 20 and 0 < self.bank_m <= 20 and 0 <= self.freeboard_m <= 5):
            raise ValueError('channel gameplay dimensions out of range')
        self.bed = self.footprint.buffer(-self.bank_m, join_style='mitre')
        if self.bed.is_empty:
            raise ValueError('waterway too narrow for this bank width; choose an explicit smaller width')


def polygon_parts(geometry):
    if geometry.is_empty: return []
    if geometry.geom_type == 'Polygon': return [geometry]
    return [p for g in geometry.geoms for p in polygon_parts(g)] if hasattr(geometry, 'geoms') else []


def triangulate(geometry):
    """Constrained triangles preserve concave banks and islands; reject area loss."""
    triangles = []
    for polygon in polygon_parts(geometry):
        if polygon.area < 1e-9: continue
        parts = list(shapely.constrained_delaunay_triangles(polygon).geoms)
        if abs(sum(t.area for t in parts)-polygon.area) > max(1e-7, polygon.area*1e-8):
            raise ValueError('channel triangulation lost area')
        for part in parts:
            if not polygon.covers(part): raise ValueError('channel triangle crosses a bank or island')
            points = np.asarray(shapely.orient_polygons(part).exterior.coords)[:3, :2]
            triangles.append(points)
    return triangles


def partition_cell(cell, channels):
    """Disjoint ground, bank and bed polygons. Overlapping mapped bodies must be resolved upstream."""
    used = shapely.Polygon()
    pieces = []
    for channel in channels:
        footprint = cell.intersection(channel.footprint)
        if footprint.is_empty: continue
        if footprint.intersection(used).area > 1e-6:
            raise ValueError('overlapping water bodies require a shared level/ownership decision')
        bed = footprint.intersection(channel.bed)
        bank = footprint.difference(channel.bed)
        pieces += [('bed', bed, channel), ('bank', bank, channel)]
        used = used.union(footprint)
    pieces.append(('ground', cell.difference(used), None))
    if abs(sum(g.area for _,g,_ in pieces)-cell.area) > 1e-6:
        raise ValueError('channel partition has an unexplained gap')
    return pieces


def mesh_cell(cell, channels, ground_height):
    """Triangles in authoring XYZ, sampled from a continuous local ground height function.

Water surfaces follow local ground minus freeboard in this low-level primitive.
A canal-pound/river longitudinal planner must supply a suitable profile before
this becomes publishable geographic water. Do not call this bathymetric accuracy.
"""
    result = {'ground': [], 'bank': [], 'bed': [], 'water': []}
    for kind, geometry, channel in partition_cell(cell, channels):
        for xy in triangulate(geometry):
            z = np.asarray(ground_height(xy[:,0], xy[:,1]), dtype=float)
            if not np.isfinite(z).all(): raise ValueError('missing terrain under channel')
            if channel is not None:
                # Both adjacent polygons evaluate the identical boundary rule.
                points = shapely.points(xy)
                d = shapely.distance(points, channel.footprint.boundary)
                fraction = np.clip(d/channel.bank_m, 0, 1)
                z -= (channel.depth_m+channel.freeboard_m)*fraction
            result[kind].append(np.column_stack([xy,z]))
        if kind == 'bed' and channel is not None:
            for xy in triangulate(geometry):
                z = np.asarray(ground_height(xy[:,0], xy[:,1]), dtype=float)-channel.freeboard_m
                result['water'].append(np.column_stack([xy,z]))
    return {k: np.asarray(v).reshape(-1,3,3) for k,v in result.items()}
