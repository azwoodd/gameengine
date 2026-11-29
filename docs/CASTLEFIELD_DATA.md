# Castlefield data: provenance and coverage (V1)

Status 2026-11-29. Machine-readable record: `worlds/castlefield/provenance.json` (gate:
`python -B geo_worker/provenance.py validate`, exit 0). Evidence logs: `docs/evidence/v1/geo-*.txt`.
The generated world is an **estimate built from real open data**: terrain is measured LIDAR; buildings,
roads, bridges and canal geometry are procedural interpretations of mapped vectors with recorded
confidence. Nothing here is an exact reconstruction.

## World frame

| Setting | Value |
|---|---|
| CRS | EPSG:27700 (OSGB36 / British National Grid) |
| Origin | E 383000, N 397500 |
| H0 | **22.0 m above Ordnance Datum Newlyn** (OSGM15) |
| Chunk / cell / overlap | 250 m / 125 m / 25 m |
| Generated chunks | (0,0) E 383000-383250 N 397500-397750; (1,0) E 383250-383500 N 397500-397750 |
| Acquisition box | E 382875-383625, N 397375-397875 (both buffered contexts + 100 m) |

H0 is the rounded minimum of the EA 1 m DTM over the buffered contexts of both chunks (22.357 m ODN ->
22.0). It is recorded in `worlds/castlefield/world.json` and is never reset per tile.
`tests/test_geo_castlefield.py` re-derives it from the cache.

## Datasets used

| Dataset | Provider / host | Version | Licence | File and SHA-256 |
|---|---|---|---|---|
| LIDAR Composite DTM 1 m, tile SJ89nw (`SJ8095`) | Environment Agency, Defra Data Services Platform, environment.data.gov.uk | 2022 composite; survey flown 2020-02-05..2020-03-10 | OGL v3.0 | `lidar_composite_dtm-2022-1m-SJ89nw.zip`, 62,109,753 B, `d3a7f7c6...5034`; GeoTIFF `cb8bfc88...c24c` |
| LIDAR Composite First Return DSM 1 m, SJ89nw | as above | 2022 composite; same survey | OGL v3.0 | `lidar_composite_first_return_dsm-2022-1m-SJ89nw.zip`, 70,554,101 B, `c44818c1...f499`; GeoTIFF `fe618723...2874` |
| Overture buildings/building | Overture Maps Foundation, overturemaps-us-west-2.s3.amazonaws.com | release 2026-11-18.0 | ODbL 1.0 (sources: OpenStreetMap, Microsoft ML Buildings) | 221 features |
| Overture transportation/segment | as above | 2026-11-18.0 | ODbL 1.0 (OpenStreetMap) | 769 features |
| Overture base/water, land_use, land, infrastructure | as above | 2026-11-18.0 | ODbL 1.0 | 54 / 87 / 44 / 813 features |

Full digests, Overture file keys, ETags and row groups, raster transforms, nodata values and the
attribution text for each dataset are in `provenance.json`; the acquisition log is
`docs/evidence/v1/geo-acquisition.txt`. Both rasters: EPSG:27700, 5000 x 5000 px at 1 m, origin
(380000, 400000), Float32, nodata -3.4028235e+38, **0 % nodata** in the acquisition box; vertical datum
ODN via OSTN15/OSGM15, stated accuracy +/-15 cm RMSE.

Required attribution:

* (c) Environment Agency copyright and/or database right 2020 (DTM) / 2022 (DSM). All rights reserved.
  Contains Environment Agency information licensed under the Open Government Licence v3.0.
* (c) Overture Maps Foundation (release 2026-11-18.0); (c) OpenStreetMap contributors, ODbL 1.0;
  includes Microsoft ML building footprints (ODbL). The generated world is a derived database of ODbL
  data: share-alike and attribution obligations must be reviewed before distribution.

## What could not be obtained

| Wanted | Result | Consequence |
|---|---|---|
| OSM via Overpass (overpass-api.de) | probe (3 attempts) and bounded query (3 attempts) all reset in the proxy tunnel (`ws_closed_mid_exchange`) | Overture used; its buildings/transportation/base themes are themselves OSM-derived (plus Microsoft ML footprints). Raw OSM tags such as `lanes`, `sidewalk`, `building:levels`, `roof:shape` are only available where Overture carries them. |
| OSTN15 grid (cdn.proj.org) | HTTP 403 from the egress proxy | WGS84 -> OSGB36 uses pyproj's Helmert transformation; a single translation (-0.5, -2.5) m measured against LIDAR (IoU of footprints vs DSM-DTM > 3 m: 0.519 -> 0.557) is applied to all vectors (`geo.json` `vector_alignment_offset_m`). Residual local misalignment of about 1 m is expected. |
| Overture STAC index (stac.overturemaps.org) | HTTP 403 | Remote Parquet footers probed directly (about 227 MB of range reads in total). |
| OS OpenData (OGL vector alternative) | Not attempted in this pass | Only ODbL vectors are in use; an OGL vector source remains a follow-up. |
| Overture building_part (tower parts) | Not acquired (single 640 MB file) | Tall buildings are extruded over their whole footprint (see Beetham Tower below). |

## Coverage and agreement per chunk

(`report.coverage` in each `chunk.json`; "elevated" = first-return DSM - DTM > 3 m.)

| | (0,0) | (1,0) |
|---|---|---|
| DTM / DSM nodata | 0 % / 0 % | 0 % / 0 % |
| Terrain height range (ODN) | 23.74 - 34.53 m | 23.74 - 36.05 m |
| LIDAR elevated area | 37.9 % | 52.8 % |
| Mapped building footprints | 14.4 % | 28.7 % |
| Elevated but no footprint | 25.0 % | 26.4 % |
| Footprint but not elevated | 1.5 % | 2.4 % |

The elevated-without-footprint share includes trees, the railway and Metrolink viaducts (which dominate
Castlefield) and any unmapped buildings. Footprint completeness has **not** been checked against an
independent building inventory.

## Generated content (chunks (0,0) / (1,0))

| | (0,0) | (1,0) |
|---|---|---|
| Terrain cells (1 m grid, 15,876 vertices each) | 4 | 4 |
| Buildings (owned by centroid) | 26 | 43 |
| Ground road/path ribbon pieces | 109 | 151 |
| Bridge / viaduct decks | 26 | 45 |
| `features.roads` records | 127 | 191 |
| Water features / canal wall meshes | 2 / 2 | 3 / 3 |
| Trees (mapped + procedural) | 14 (4 procedural) | 10 (2 procedural) |
| Spawn | 1 | 0 |
| Flagged for manual review (viaducts, spans > 30 m) | 26 | 45 |
| Buildings flagged uncertain | 7 | 7 |

Building height methods: (0,0) 16 DSM-DTM median, 3 OSM height tags, 3 levels x 3.2 m, 4 class default
(10 m, confidence none); (1,0) 31 DSM-DTM, 3 tags, 9 levels. Most roofs are rendered flat because
the source rarely carries a roof shape: 1 gabled roof (Merchant's Warehouse) and 1 hipped roof are modelled.
Road widths are class-default estimates for 125 of 127 and 189 of 191 road records; lane counts are
always class estimates (Overture carries no lane count).

Water levels (constant per connected body; locks and pounds are separate bodies; depth 1.5 m is an
estimate because LIDAR does not measure the bed):

| Body | Surface (ODN) | Chunks |
|---|---|---|
| Castlefield Basin (named in source; Overture `6acc22ff...`) | 25.24 m | (0,0), (1,0) |
| unnamed canal polygon `8b06cd1b...` (a canal pound above the basin) | 27.98 m | (0,0), (1,0) |
| unnamed canal polygon `66978462...` (next pound up) | 30.21 m | (1,0) |

Every water feature lists `exits`: points on the bank where the DTM bank top is at most 1.2 m above the
water surface. Natural exits exist in chunk (0,0), so no access steps were generated.
The spawn is on a mapped footway 3.3 m from the 27.98 m canal pound in chunk (0,0), facing the water.

## Known limitations

* Beetham Tower carries an OSM height tag of 169 m, but the tower occupies only part of its footprint
  (DSM-DTM median 19.8 m). It is extruded at 169 m over the whole footprint and flagged as uncertain.
  This needs building_part data or a manual edit.
* Several buildings have a levels-based height that disagrees with the LIDAR (for example, Upper Campfield
  Market Hall: 3.2 m from levels against 10.9 m from LIDAR). They are flagged uncertain; the rule order
  follows the brief (tag -> levels -> DSM).
* Viaducts are simplified to straight decks with parapets and placeholder piers taken from the
  first-return DSM. Arches, the true soffit, and the railway and Metrolink structures need manual
  modelling. Ground-level railways are not generated.
* At junctions, ribbons overlap with small vertical offsets. Steps are modelled as ramps. Pavements are
  generated with class-default widths. Tunnels have features but no mesh.
* Canal edges come from a 1 m terrain grid next to a vertical wall, so a sloped sliver of up to about
  1 m can remain inside the wall line above the bed. Islands are cut out of the terrain but dropped from
  the feature polygon.
* Window bands and roofs are procedural. Tree collision is `none`. Texture tiling uses each material's
  `tile_m`.
