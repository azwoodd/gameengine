# Manchester early playable infrastructure

User scope, 2026-12-10: retain Claude's completed Greater Manchester terrain, add county-wide roads,
pathways, railways and defined waterways, then building blockouts throughout Manchester city centre.
County-wide buildings are optional after those essentials. User explicitly prioritised county-wide
roads and waterways over a centre-first rollout. Existing Castlefield must stay intact.

Starting checkout: `2666b08`, clean. County terrain has 2,296 published regions at revision
`a728b3d84ef345406c7db56af125abc80c0d51f133205082d4ee801a4446fcff` (verify current pointer before any write).
No terrain regeneration is needed merely to establish geographical coverage. Narrow water channels
and road corridors need selective geometric refinement; the existing 25 m lattice cannot represent
them reliably by height displacement alone.

## Required construction reference

Read the user's `C:/Users/Work/Documents/Codex/2026-12-01/can/outputs/BobbinMill_LAG_Blender_Field_Guide.md`.
It covers verified LAG Personal v1.1 and Blender 5.3 workflows. Sections 12–13 specify network topology
and road port centre/direction/width/elevation first, road surfaces and junctions next, then dependent
kerbs/pavements/markings and terrain fitting. Bridge decks must remain outside the ground-cut target;
check soffits, approaches and full-width junction continuity. Keep purchased vendor content external.

## Acquisition in progress

`geo_worker/urban_sources.py` reads every frozen Overture release file's footer rather than relying on
the preview's first-row-group heuristic. It reads selected groups in 512-record batches, one thread,
and checkpoints each group as a SQLite transaction. Geometry and its RTree entry roll back together.
No output is published to the world by acquisition. Retained road properties include connectors,
bridge/tunnel flags, level rules, widths and sources. Preview extracts omit several of these fields,
so the preview road lines alone are not a suitable engineering input.

```
python -B geo_worker/urban_sources.py --cache data/cache/urban --boundary data/cache/playable/boundary/boundary.json --dataset base/water --dataset transportation/segment
```

Run through the existing guard, 25% job CPU, one heavy job. Add `--cancel PATH` to stop at a safe
batch boundary. The next run resumes completed row groups. Provider source is frozen November 2026
Overture, matching Castlefield. Attribution: © OpenStreetMap contributors, Overture Maps Foundation.
Transportation is ODbL; retain per-feature source attribution and consult
https://docs.overturemaps.org/attribution/ for each theme.

## Geometry and acceptance work still required

- Inspect acquired water classes/geometries and filter to the actual county envelope (bbox candidates
  can include large remote polygons). Preserve islands. Do not turn line features into zero-width cuts.
- Original Castlefield uses estimated 1.5 m water depth. DTM does not measure submerged beds. New depths
  must be explicit gameplay estimates. Rivers need longitudinal fall; canals need pound/lock separation.
  Do not flatten a whole river to a single polygon's lowest bank elevation.
- Refine terrain locally around banks and road corridors; preserve shared boundaries and collision.
  Validate a representative canal/river/road crossing before bulk publication.
- Use shared road junction constraints and source bridge/tunnel tags; relative layer is not metre height.
  Reuse the LAG road-first workflow and existing WorldBuilder infrastructure where appropriate.
- Preserve all original Castlefield objects and avoid duplicate surfaces/colliders. Publish small atomic
  transactions with existing limits. Keep an independently launchable terrain-only checkpoint.
- City-centre building footprints may be reusable from the verified 17 km preview cache; retain measured
  versus estimated height distinctions. Define and record the exact centre extent before generation.
- Current revision schema limits water and road feature lists to 4,096 each. County meshes can be grouped
  by region, but interactive water/road graphs need a scalable design; do not simply raise the limits.
- Complete rendered DX11/DX12 driving/walking/swimming, crossing and seam tests, residency measurements,
  updated launchers and a per-region coverage report. Acquisition is not completion of this task.

## Verified source/geometry checkpoint
All 32 water-source file footers checked: 14,945 bounding-box candidates cached. Actual geometry clipping/filtering remains required. Reused 15,967 city-centre building footprints inside BNG [382000,396500,386500,400500] (18 km2 broad development envelope, not an administrative city-centre boundary). Import took 3.61 s with zero network bytes; guarded peak commit 564,301,824 bytes. County transport acquisition is still running/resumable.
Four channel topology tests pass (narrow canal depth, shared seams and longitudinal fall, dry island, overlap/width refusal); two cache transaction/statistics tests pass. channels.py is a tested low-level geometry primitive, not a completed river/canal level planner and not yet published. No runtime/launcher changes in this milestone. Existing full-county gameplay remains unchanged.

