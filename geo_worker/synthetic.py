"""Synthetic (clearly fictional) inputs for offline tests of the geographic worker.

Nothing here is Castlefield: a tilted plane with a ripple for terrain, a few invented features
crossing the chunk (0,0)/(1,0) boundary.  Used by tests/test_geo*.py so they need no network and
no GIS runtime beyond numpy + shapely.
"""
import json
from pathlib import Path

import numpy as np
import shapely

from sources import Feature, Raster, Sources

WORLD = {"version": 1, "id": "00000000-0000-4000-8000-0000000000aa", "crs": "EPSG:27700",
         "origin_e": 100000, "origin_n": 200000, "h0": 10.0, "chunk_m": 250, "cell_m": 125, "buffer_m": 25}
GEO = {"version": 1, "driving_side": "left", "acquire_chunks": [[0, 0], [1, 0]], "acquire_margin_m": 100,
       "terrain_spacing_m": 5.0, "spawn_chunk": [0, 0]}


def raster(x0=-125.0, y0=-125.0, w=750, h=500):
    xs = x0 + np.arange(w) + 0.5
    ys = y0 + h - np.arange(h) - 0.5
    X, Y = np.meshgrid(xs, ys)
    dtm = 2.0 + 0.01 * X + 0.004 * Y + 0.3 * np.sin(X / 17.0) * np.cos(Y / 23.0)
    return Raster(dtm, x0, y0 + h, 1.0)


def features():
    f = []
    seg = {"subtype": "road", "class": "residential", "names": {"primary": "Test Street"},
           "connectors": [{"at": 0.0, "connector_id": "c-a"}, {"at": 1.0, "connector_id": "c-b"}],
           "sources": [{"dataset": "synthetic", "record_id": "w1"}]}
    f.append(Feature("synthetic", "road-1", "segment",
                     shapely.LineString([(150.3, 80.7), (240.1, 101.9), (262.7, 97.3), (380.2, 140.9)]), seg))
    bridge = dict(seg, **{"class": "footway", "names": {"primary": "Test Bridge"},
                          "road_flags": [{"between": None, "values": ["is_bridge"]}],
                          "level_rules": [{"between": None, "value": 1}]})
    f.append(Feature("synthetic", "bridge-1", "segment",
                     shapely.LineString([(230.0, 20.0), (231.0, 60.0), (232.5, 140.0)]), bridge))
    walk = dict(seg, **{"class": "footway", "names": {"primary": "Towpath"}})
    f.append(Feature("synthetic", "path-1", "segment",
                     shapely.LineString([(60.0, 44.0), (200.0, 44.0), (300.0, 44.5)]), walk))
    b = {"subtype": "commercial", "class": "warehouse", "names": {"primary": "Straddle Mill"},
         "sources": [{"dataset": "synthetic"}], "num_floors": 4}
    # centroid at x = 251 -> owned by chunk (1, 0) although it starts in chunk (0, 0)
    f.append(Feature("synthetic", "bldg-straddle", "building", shapely.box(240.0, 150.0, 262.0, 180.0), b))
    f.append(Feature("synthetic", "bldg-west", "building", shapely.box(100.0, 150.0, 120.0, 170.0),
                     dict(b, names={"primary": "West Shed"}, num_floors=None, height=7.5,
                          roof_shape="gabled")))
    f.append(Feature("synthetic", "bldg-east", "building", shapely.box(400.0, 150.0, 430.0, 175.0),
                     dict(b, names={"primary": "East Block"}, num_floors=None)))
    f.append(Feature("synthetic", "canal-1", "water", shapely.box(40.0, 20.0, 330.0, 38.0),
                     {"subtype": "canal", "class": "canal", "names": {"primary": "Test Cut"}, "source_tags": []}))
    f.append(Feature("synthetic", "park-1", "land_use", shapely.box(300.0, 180.0, 360.0, 240.0),
                     {"subtype": "park", "class": "park"}))
    f.append(Feature("synthetic", "tree-1", "land", shapely.Point(120.0, 200.0), {"class": "tree"}))
    f.append(Feature("synthetic", "tree-2", "land", shapely.Point(255.0, 210.0), {"class": "tree"}))
    return sorted(f, key=lambda x: (x.layer, x.id))


def sources(drop=()):
    r = raster()
    dsm = Raster(r.data + 0.0, r.x0, r.y1, 1.0)
    src = Sources(world=dict(WORLD), dtm=r, dsm=dsm,
                  features=[f for f in features() if f.id not in drop])
    src.inputs = {"synthetic:terrain": "0" * 64}
    return src


def world_dir(tmp):
    d = Path(tmp)
    (d / "source").mkdir(parents=True, exist_ok=True)
    (d / "world.json").write_text(json.dumps(WORLD), encoding="utf-8", newline="\n")
    (d / "geo.json").write_text(json.dumps(GEO), encoding="utf-8", newline="\n")
    if not (d / "source/overrides.json").exists():
        (d / "source/overrides.json").write_text(json.dumps(
            {"version": 1, "locks": [], "deletions": [], "replacements": [], "additions": []}), encoding="utf-8", newline="\n")
    return d


def plans(src=None):
    from common import MaterialTable
    from generate import Plans
    geo = dict(GEO)
    geo["_area_xy"] = (-125.0, -125.0, 625.0, 375.0)
    return Plans(src or sources(), dict(WORLD), geo, MaterialTable(None))
