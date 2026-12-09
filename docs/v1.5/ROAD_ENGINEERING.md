# Road engineering and ground layers (V1.5)

## Audit Roads (WorldBuilder > Roads > Audit Roads)

Checks every road and railway curve, water body and bridge in the open scene and puts a marker (an empty in
the "Road audit (reference)" collection, never published) on each finding. The report is also written to
`<world>/source/worldbuilder/road_audit.json`. Nothing in the scene is changed.

| Finding | Meaning |
|---|---|
| gradient | steeper than the road class allows, over a 10 m window |
| step / approach step | abrupt height change along a road, or across a bridge end joint (a deck that does not meet its approach) |
| depression | a sag deep enough to read as a dip and hold water |
| cutting / embankment | the road well below / above the terrain for 10 m or more (not checked on bridge decks) |
| at-grade crossing, level crossing | roads (or a road and a railway) crossing at one level |
| overpass, footbridge, subway, road over rail, rail over road, bridge over water | grade-separated crossings, with their separation |
| insufficient separation | crossing neither at one level nor with clearance + deck depth |
| road at water level, low bridge over water | a road crossing water without a bridge, or too low |
| wrong-level junction | a road ending on another road at a different height |
| tight radius, narrow | below the class's gameplay turning radius / width |
| bridge collision | a bridge span whose collision is not its render mesh |

Road classes, widths, turning radii, gradients, clearances and thresholds are in `data/roads/engineering.json`.
They are **gameplay defaults, configurable, not design standards** (verified dimensions belong in
`data/infrastructure/dimensions.json`). The audit reads WorldBuilder road/railway curves and the LAG road-first
convention used in Castlefield ("Road index"/"Road class" centrelines, superseded curves skipped, LAG track
curves as railways).

Bridges built with Bridge From Alignment use mesh collision (collision = render), and the audit reports any
span that does not. Approach steps are found by sampling the top surface across each bridge end.

## Ground layers (WorldBuilder > Roads > Ground Layer)

Draw a closed curve or a flat mesh outline, make it active, choose the ground: paving, cobbles, concrete,
tarmac, soil, gravel, grass or industrial. The layer is a separate placement projected onto the terrain
(2 cm above it, exact outline, no collision, no shadow). It is non-destructive: the terrain is never modified,
the outline becomes a Reference, **Rebuild Ground Layers** re-projects every layer after terrain edits, and
deleting the layer restores the original look. Each class is a starter-library material with procedural
variation (industrial = concrete with heavy wear and damp), published as a derived library record so the
shared library material is unchanged.

## Verified (2026-12-09)

- `tests/test_road_audit.py`: 12 unit tests, one or more per finding.
- `tests/blender_road_engineering.py` on a new synthetic world: road at water level, level crossing, gradient,
  wrong-level junction, overpass (concrete bridge built by the existing tool, mesh collision) and its unramped
  approach steps found, with no false positives (`fixture-audit.json`); 9 reference markers, not published; two
  ground layers 0.020 m above the terrain, terrain unchanged, rebuilt after a terrain edit, published with
  varied library materials. Studio D3D11 10/10 shows the layer over the edited terrain.
- The copied Castlefield area (`Castlefield-V15-Test/Castlefield_V14_LAG_Review.blend`, opened read-only, file
  unchanged): 141 roads, 14 railway tracks, 16 terrain objects, 5.8 s. 2 errors: Duke Street passes 5.67/5.78 m
  under the Manchester and Ordsall Lane Junction Branch tracks, below the configured 5 m clearance + 1 m deck
  (the deck depth is an assumption: check the real structure); 25 tight-radius warnings (gameplay radii);
  20 rail-over-road crossings. `castlefield-copy-audit.json`.

Limits: no water bodies are tagged as Water in that file, so water crossings were not checked there; the
ground-layer screenshot uses constant colours because this worktree has no downloaded library textures; road
building presets do not yet read `engineering.json` (only the audit does).
