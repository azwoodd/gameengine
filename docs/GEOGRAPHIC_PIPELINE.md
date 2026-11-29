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
