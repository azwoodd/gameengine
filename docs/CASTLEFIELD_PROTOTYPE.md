# Two real neighbouring tiles

geo_worker/grid.py emits exact windows from sample_worlds/castlefield.world.json. H0 is null pending validated OS Newlyn elevations. Generate (0,0) then (1,0), rerun offline, reverse order and compare edge samples, road IDs and owner IDs. Edit and lock a boundary object. Regenerate and require either the retained edit or an explicit conflict. Missing provider coverage blocks real generation.

## Research basis

The following design notes come from physical page 67 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

The first tile is deliberately small. Historical bounds and WGS84 download coordinates are on page 34; provider
acquisition instructions are on page 35. Use EPSG:27700 as authoritative project grid, not a rounded
latitude/longitude rectangle for geometry. Keep OS Newlyn vertical references and a fixed H0 after actual source
validation.

 Setting                                Initial value

 Project origin / tile (0,0)            E 383000, N 397500; E max 383250, N max 397750 (half-open ownership). H0 to be
                                        selected from validated terrain; never reset independently per tile.

 Generation context                     25 m overlap: E 382975–383275; N 397475–397775. First east neighbour E
                                        383250–383500, N 397500–397750.

 Source tile candidate                  5 km grid E 380000–385000, N 395000–400000 (SJ89 NW candidate). Resolve actual
                                        provider index and file IDs; do not invent a download URL.

 Progression                            Start 0.0625 km²; one adjacent tile mandatory; optional 2 × 2 (0.25 km²), then 1 km².
                                        World expansion is designer-triggered, not automatic nationwide generation.

Dataset preflight and fallback
• Acquire 1 m DTM/DSM from the official provider [127,128]; check coverage, CRS, datum, raster transform,
nodata and dates. Download once, cache on disk, read windows. Use local-file import as the guaranteed pathway;
network connectors optional.
• Use OS OpenData as the permissive initial vector route if suitable, compare OSM/Overture for detail. Buildings
and Transportation in Overture contain ODbL data [129]; preserve provider-specific provenance and legal review.
Do not mix sources blindly.
• Create a coverage and feature report before generating geometry. Flag absent or uncertain
elevation/height/bridge/water depth. Build real road profiles from available tags; approximate unknown widths and
roof styles explicitly. No fabricated geography presented as measured.
• Keep global source IDs, road connectivity and cross-cell ownership. Neighbour generation must read published
border overrides; conflicts require an explicit review, not automatic edits of locked chunks.
New local checks confirmed the proposed warehouse reference and buffered bounds fit the stated tile; this is arithmetic only. Actual
DTM/DSM/vector files have not been acquired, and no accuracy comparison has been performed. If data cannot be fetched, deliver
synthetic fixture separately and mark G4 BLOCKED, never pretend it is Castlefield.
