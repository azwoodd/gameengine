# Provider-independent geography

Import a provider file into an immutable hash cache. Record product/version, source URL, download date, archive checksum, licence, required attribution, horizontal/vertical CRS, nodata, affine transform, survey date and covered bounds. Validate the buffered footprint before sampling windows. Sample DTM on global grid. Estimate heights from robust DSM-minus-DTM samples inside footprints. Preserve uncertainty. Distinguish deck and ground profiles, fit limited road earthworks, then build canal walls and towpath. Apply locked edits last and report border conflicts.

## Research basis

The following design notes come from physical page 35 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

For V1 use local files as the reliable pathway; automated provider acquisition is a convenience layer. Overture’s
CLI can retrieve bounding-box subsets rather than an entire country [70]. Geofabrik offers the Greater
Manchester extract [71].

Acquire in this order
• 1. Download the 1 m DTM and DSM covering the initial tile plus overlap via Defra Data Services Platform.
Record dataset edition, CRS, vertical datum, nodata value, raster transform and SHA-256. Check the actual
coverage in both rasters.
• 2. Obtain OS OpenData building/road layers as an OGL option. Obtain OSM Greater Manchester PBF or an
Overture bounded building and transportation extract for comparison. Freeze the source edition; do not
regenerate with a moving latest URL.
• 3. Clip vector features only after resolving required topology; retain complete intersecting building footprints
and road references. Transform all layers to British National Grid. Keep source geometries and IDs in a separate
cache.
• 4. Compare source agreement, heights, road level tags, bridges, water polygons, building completeness and
missing data. Store per-feature provenance and confidence; do not silently replace absent data with fictional
accuracy.
Example acquisition command (candidate, not executed)
overturemaps download --bbox=-2.257980,53.473727,-2.253444,53.476433 -f geojson --type=building -o
castlefield_buildings.geojson

Repeat for type=segment if evaluating transportation. The CLI must be pinned and its help/format flags
validated. Capture the release and source metadata. Bounds may need widening to fetch complete network
topology.

Important licensing refinement
Overture’s attribution page explicitly identifies Buildings, Transportation and Base themes as ODbL [72]. Do not
treat these as permissively licensed just because Overture is open data. Keep OGL and ODbL provenance,
transformations and derived database obligations traceable. Commercial use is possible, but distribution terms
must be assessed independently from the engine licence.

Acceptance evidence
 Check                          Required output

 Terrain                        Coverage map, min/max, missing values, aligned edge samples and datum.

 Buildings and roads            Feature counts, source coverage differences, height confidence, crossing/level review.

 Adjacency                      Generate A→B and B→A; compare seams and stable IDs; manual edits unchanged.

 Reproducibility                Offline rerun from cached inputs; identical logical geometry and metadata.

## V1 implementation (geo_worker, 2026-11-29)

Everything below lives in `geo_worker/` and writes only to `data/cache/` (provider cache) and
`worlds/<name>/` (world). The world is configured by `worlds/<name>/world.json` (schemas/world.schema.json,
H0 fixed) and `worlds/<name>/geo.json` (acquisition chunks, provider products, Overture release,
driving side, measured vector alignment offset). `geo_worker/grid.py` is unchanged.
Provenance, coverage and limitations for Castlefield: docs/CASTLEFIELD_DATA.md.

### Commands

| Step | Command | Network |
|---|---|---|
| EA LIDAR DTM + first-return DSM | `python -B geo_worker/acquire.py ea --world worlds/castlefield` | environment.data.gov.uk |
| Overture vectors (frozen release) | `python -B geo_worker/acquire.py overture --world worlds/castlefield` | overturemaps-us-west-2.s3.amazonaws.com |
| OSM via Overpass (attempt is logged) | `python -B geo_worker/acquire.py osm --world worlds/castlefield` | overpass-api.de |
| Vector/LIDAR alignment | `python -B geo_worker/calibrate.py --world worlds/castlefield --write` | none |
| Provenance record / gate | `python -B geo_worker/provenance.py build` / `validate` | none |
| Generate a chunk | `python -B geo_worker/generate.py --world worlds/castlefield --chunk 0 0 --offline [--force]` | none |
| AC-19 order test | `python -B geo_worker/generate.py --world worlds/castlefield --order-test 0 0 1 0 --offline` | none |
| Source manifest v2 | `python -B geo_worker/assemble.py --world worlds/castlefield` | none |
| Tests | `python -B -m unittest tests.test_geo_worker tests.test_geo_castlefield -v` | none |

Every network request is bounded (3 attempts, exponential backoff). The EA tile URIs come from the
Data Services Platform search response (`POST https://environment.data.gov.uk/tiles/collections/survey/search`
with a WGS84 GeoJSON AOI); Overture keys come from the bucket listing of the frozen release. Overture
files are located by decoding only the first row group of each remote Parquet footer
(`geo_worker/thrift_lite.py`), then reading full footers of candidate files and only the row groups
whose bbox statistics intersect the acquisition box.

### Frames, ownership and IDs

* Authoring frame: x = E - origin_e, y = N - origin_n, z = height - H0 (metres, ODN). Records and
  manifest positions use it; GLB vertices are glTF Y-up `(x, z, -y)` relative to the record's
  placement origin and are never converted again.
* Chunk ownership is half-open with `floor` (negative indices supported). Buildings, trees and manual
  additions belong to the chunk containing their centroid/position; road and water-edge polylines are
  split on the global chunk grid (`common.split_polyline_on_grid`) so the split vertex is computed once
  from the source segment and is bit-identical on both sides.
* IDs: `uuid5(NAMESPACE_URL, "bobbinmill:<provider>:<source id>:<part>")`; materials
  `uuid5(NAMESPACE_URL, "bobbinmill:material:<name>")`. Overture GERS ids are the source ids; road
  pieces add `#<piece>` and `run/<i>/<j>/<n>/` parts.

### Generation (per chunk, deterministic)

* Terrain: one grid mesh per 125 m runtime cell at `terrain_spacing_m` (1 m: 126 x 126 vertices).
  H(x, y) = bilinear DTM -> blended to ground-road profiles (flat over carriageway + pavement + 0.5 m,
  smoothstep falloff 6 m, strongest road wins, order-independent) -> cut to the bed inside every water
  polygon shrunk by 0.3 m. Normals use a one-sample apron, so seam vertices and normals are identical.
  Materials per triangle from land use (grass / soil / pavement / concrete; soil for canal bed).
* Roads: Overture segments split into pieces at `between` ranges of bridge/tunnel flags and level
  rules. Ground pieces: DTM profile smoothed over 12 m, ends pinned to a 5 x 5 m junction stencil so
  connected pieces meet; ribbon + kerbs (0.12 m) + 2 m pavements for urban classes unless a mapped
  sidewalk runs alongside; small per-class vertical offsets. Elevated pieces (bridge or level > 0): deck
  from the DSM along the centreline, no terrain influence (no junction with ground roads), slab +
  parapets + paired columns every 20 m (skipped over roads/water) so the space below stays walkable;
  spans > 30 m and all rail viaducts are flagged `manual_review`. Underground pieces: feature only.
  `features.roads` carry kind, name, lanes, oneway, width, layer, points and `source` (Overture id,
  connectors, OSM ids, estimated fields, `driving_side: "left"`).
* Buildings: footprint extruded; height = OSM height tag -> levels x 3.2 m -> DSM-DTM median inside the
  footprint -> Overture ML height estimate -> 10 m default; method, confidence and DSM disagreement are
  recorded. Flat roofs, or gabled/hipped slate roofs on near-rectangular footprints; brick unless the
  facade material says otherwise; procedural glass window bands per floor. UVs are texture repeats
  (metres / `tile_m` from assets/starter_materials.json).
* Water: polygons grouped into bodies (touching and interior levels within 0.3 m; locks separate);
  surface = 10th percentile of DTM samples along the body's edge inside the acquisition box (same for
  every chunk); bed = surface - 1.5 m (estimated). Features carry `exits` (bank points <= 1.2 m above
  the surface, one per 10 m); if the spawn chunk had none, stone steps would be generated near the
  spawn. Canal walls run from bed to the DTM bank top.
* Trees: one shared original low-poly asset (`source/shared/tree_broadleaf.glb`) placed at mapped trees
  and tree rows, plus sparse deterministic park trees; scale from DSM-DTM where available.
* Spawn: on a footway in `spawn_chunk` 1.5-8 m from water, lowest above the water surface, facing it
  (yaw 0 = north, positive counter-clockwise).

### Chunk output, preservation and overrides

`source/chunks/c_<i>_<j>/chunk.json` holds `status: complete`, input digests, every record (asset,
placement or feature, bounds, meta/confidence, sha256 hash), and a report (counts, coverage vs LIDAR,
per-cell terrain stats, seam digests of float32 edge heights, road split vertices, manual review and
uncertain lists). `conflicts.json` is separate so chunk.json does not depend on generation order.
A complete chunk is not overwritten without `--force`.

`source/overrides.json` (version 1):

```json
{"version": 1,
 "locks": [{"id": "<record id>", "reason": "...", "record_hash": "<hash when locked>"}],
 "deletions": [{"id": "<record id>", "reason": "..."}],
 "replacements": [{"id": "<record id>", "placement": {"position_m": [...]}, "feature": {...}, "reason": "..."}],
 "additions": [{"id": "<uuid>", "kind": "manual", "asset": {"id": "...", "glb": "manual/x.glb", "materials": ["brick"],
                "collision": "mesh", "lod": null, "cast_shadow": true}, "placement": {...}}
               | {"id": "<uuid>", "kind": "manual", "feature_list": "spawns", "feature": {...}}]}
```

* Lock: on `--force` the previously published record and its GLB bytes are kept verbatim. Conflicts:
  `locked_source_disappeared`, `regenerated_differs_lock_retained`, `locked_record_changed_since_lock`.
* Replacement: deep-merges `placement`/`feature` fields (mesh unchanged). Deletion removes the record.
  Additions are owned by the chunk containing their position and are passed through to the manifest.
* Neighbour generation reads published neighbour chunks: a locked neighbour record whose bounds cross
  into the chunk is reported (`locked_neighbour_record_crosses_chunk`); a road end within 0.5 m of a
  locked neighbour road end is snapped to it and reported. Locked chunks are never edited automatically.

### Assembly

`assemble.py` validates provenance, gathers complete chunks, maps material names to UUIDs, hard-links
(or copies) starter textures into `source/tex/<material>/` (`orm` = Poly Haven ARM), checks every path
like `assetc.safe`, rejects duplicate IDs and water polygons outside 3..256 points, and writes
`source/manifest.json` (version 2) with one collection per chunk.
