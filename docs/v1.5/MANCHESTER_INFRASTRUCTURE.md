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


## As built (2026-12-11)

World: `work\Greater-Manchester-V15-Urban`, a verified copy of the terrain county (`a728b3d84ef3`, left unchanged).
Active revision `60caee5a7ce7`. Castlefield and every source-county asset and placement are unchanged in it.

**Content (generated, recipe 4, from the cached November 2026 Overture release)**
- All 2,296 one-kilometre squares have a detailed ground surface; 2,115 also have a water surface.
- Water cut into the ground; roads with pavements, paths, tracks, rail and tram painted on it; flat bridge decks
  only where a mapped bridge crosses water. 39,053,176 surface triangles.
- 15,882 flat-topped building blocks in 97 groups of 500 m inside BNG [382000,396500,386500,400500]. Height from a
  height tag for 2,749, from floor count for 3,193, and a 10 m default for 9,940. 85 footprints over authored
  Castlefield ground were left out.

**How it works**
- `geo_worker/infrastructure.py` builds each surface on the published base-terrain triangles. Away from water it
  lies exactly on them. Assets marked `covers` collide in place of that base square and are drawn instead of it
  while resident; the base square remains the distant view. Assets marked `water_surface` use the water shader.
- `geo_worker/city_blockouts.py` stands the blocks on the published terrain.
- `geo_worker/county_lidar.py` fetched 76 Environment Agency 1 m DTM archives (5.38 GB, 2022 composite) into
  `data/cache/ea-county`. **Not used yet**: it is for the road and rail grading pass.

**Estimates, not survey data:** water depths (canal and river 1.5 m, stream 0.5 m, ditch 0.35 m, lake or
reservoir 2.5 m, pond 1.2 m), line widths for water mapped as a centreline, most road widths (class defaults) and
every height marked default above. Lake and reservoir levels are the median terrain height inside them. Within
150 m of authored water, flowing water eases from the authored level; the level depends only on position, so
overlapping records agree. The data's "sea" and "ocean" outlines are kept: they supply the tidal Mersey at the
western edge of the rectangle.

**Limitations**
- Roads are plain textured asphalt and pavement: no kerbs, markings or LAG-authored road detail. The owner noted
  this on 2026-12-11; revisit with the grading pass.
- Roads follow the ground: no cuttings, embankments or raised junctions. Flyovers not over water meet at ground
  level. Tunnels are left out.
- Where a road or railway crosses water without a mapped bridge it stays up as a causeway.
- No swimming in county water (no water features in the revision, limit 4,096): the character walks the bed.
- Canals follow the terrain; there are no level pounds or locks.
- Detail streams with the ordinary radius, so only plain terrain is visible further away.
- Startup validates 14,015 objects: about 36 s on this machine (terrain county about 8 s).
- Developing an area in Blender on this world has not been tried. Surfaces and blocks would need regenerating
  around newly authored ground.

**Verification**
- The four squares round Castlefield were generated again after a fix for water jumping by up to 2 m where
  overlapping canal records took different authored levels (`--redo`; 17 sampled squares elsewhere regenerate
  byte for byte identical, so the other squares were not rebuilt).
- Castlefield routes on this world, DX11: walk/run/jump 10/10, drive 6/6. Swim (2/6) and interior (4/9) fail
  identically on the untouched Castlefield test copy and with the 2026-12-09 engine: that copy has no interiors
  or doors and its routes have failed for data reasons before.
- `tests/verify_infrastructure.py --published` PASS: 2,296 squares, 39,633,422 ground vertices, ground at most
  0.3 mm above terrain, no edge step over 15 cm, no water more than 1 m above ground, no failures. Deepest cut
  7.66 m; the only four squares cut deeper than 4 m surround Castlefield, where water meets authored levels.
- `tests/routes/greater_manchester_urban.json` DX11 and DX12: 14/14 checks each (bridge over the Irwell, a drive
  on a real street, standing on a river bed, travel to Bolton, Oldham, Wigan and back, a city-centre street).
  180 / 171 fps, 464 / 483 MiB local GPU memory. This is selected spots, not a drive of the county.
- Publishing the county: 10 transactions, 49 minutes, peak job commit 1.29 GB, sampled system CPU peak 63.6%.

**Rebuild**
```
python -B scripts/guard.py --cpu-percent 40 --timeout 3600 -- <python> -B geo_worker/infrastructure.py --source <terrain county> --world <urban world> --cache data/cache/urban [--publish] [--regenerate] [--extent 4000]
python -B scripts/guard.py --cpu-percent 40 --timeout 3600 -- <python> -B geo_worker/city_blockouts.py --source <terrain county> --world <urban world> --cache data/cache/urban --publish
```
Both resume where they stopped. Water and road data: (c) OpenStreetMap contributors, Overture Maps Foundation.
LiDAR: (c) Environment Agency copyright and/or database right, Open Government Licence v3.0.

## Grading trial: central Manchester (2026-12-11)

World `work\Greater-Manchester-V15-Graded`, a copy of the urban world, which is unchanged. 20 squares
(local x -1000..4000, y -1000..3000) now use the Environment Agency 1 m terrain (`geo_worker/grading.py`):
cuttings and embankments as surveyed, roads and rail level across, bridges spanning between their real ends and
lifted to clear what they cross, with ramps and piers, parapets left open at junctions, canal water below real
walls, building blocks re-stood. Roads dipping under bridges (mapped below ground, not tunnels) are painted again.

Assumptions, not survey data: clearances (road 5.3 m, rail 5.0 m, path 2.8 m), gradient limits (road 10% on the
ground, 8% on structures; rail 3.5% and 3%), pier spacing.

Not done: tunnels (in Greater Manchester these are almost all rail and tram); LAG-style road detail; grading
outside the 20 squares, where a raised line stops at the trial edge. The urban world still lacks the underpass fix.

Evidence: `tests/test_grading.py` and `tests/test_infrastructure.py`; DX11 drop test at three central points 3/3;
screenshot of the Mancunian Way on piers. Awaiting the owner's look before grading the county.

Rebuild: `infrastructure.py --source <urban world> --world <graded world> --cache data/cache/urban --grade -1000
-1000 4000 3000 --publish --batch-mib 60`, then `city_blockouts.py ... --regrade --publish`.

## Continuity repair in progress (GPT, 2026-12-11)

Starting from 413b35a, clean. User rejected superficial roads and discontinuities and requested an overnight
quality pass, including blue sky and volumetric clouds. Original worlds remain unchanged; regeneration target
is `work/Greater-Manchester-V15-Continuity`, copied from Graded.

Reproduced two bridge defects with failing-first tests: coincident samples on different levels became a
junction; clearance omitted the 0.7 m deck thickness. Fixed level-separated graph nodes, explicit endpoint
approach joins, and underside clearance. Full-width curved deck ports now derive from the complete alignment
before clipping to regions. Fixed GDAL archive paths containing # in temporary directories.

A stricter read-only check of the EXISTING graded world found three coverage holes (625, 12500, 12500 m2)
and a 0.1481 m outer seam. BaseSurface.height previously looked only on the positive side of a region edge,
so authored ground there made valid negative-side terrain disappear during refinement. Boundary-only fallback
now queries incident regions, without filling authored interiors. Refined outer channel edges are constrained
to the actual neighbouring coarse mesh. Verifier now fails on seams over 2 cm (previously only reported >15 cm,
without failing). --graded-only checks graded regions and their bordering neighbours. Source checkpoints saved
after every regenerated square. 25 grading and 23 infrastructure tests pass under the guard.

NOT YET ACCEPTED: regenerated world, publishing, runtime routes, road appearance/LAG authoring, sky changes.
Do not describe this checkpoint as Castlefield-quality across Manchester. These are targeted continuity fixes.

## Overnight pass: kerbs, markings, frontage, sky (Claude Code, 2026-12-11)

Continues GPT's continuity repair above (commit 1afb03e), in `work\Greater-Manchester-V15-Continuity`. The urban,
graded and terrain-only worlds and Castlefield are unchanged.

- Roads, recipe 5 (c1842a1): pavements stand a 12 cm kerb above the road with an upright kerb face, falling back
  to the ground over the 2 m pavement width; tram rails set in a road stay level with it. Road markings are a
  separate mesh 2.5 cm above the road: dashed centre lines on two-way roads 5.5 m and wider (not service roads,
  tracks or busways), edge lines on motorway, trunk and primary roads 7 m and wider, cleared at junctions.
- City frontage, recipe 6 (5d25448): inside the central building data (about 4.5 x 4 km), ground within 12 m of
  both a road and a building is paved, as the streets are, instead of grass. It is its own category below water,
  so a canal between a street and buildings stays water (a failing-first test caught the first version paving
  over one); kerbs form along it; water at a road edge is never lifted into a kerb.
- Sky (eb832b1): GPT's blue daylight sky and bounded volumetric cloud layer for county worlds, tuned to
  fair-weather cover. `--clouds 0` turns it off.
- Ambient occlusion (eb832b1): half-resolution screen-space occlusion from the MSAA depth, 1.3 m radius, faded
  out by 260 m, multiplied into the opaque scene. It darkens corners, kerb feet, building feet and the ground
  under things. This is not ray tracing; there is still no bounced light. `--ao 0` turns it off; it needs MSAA.
- Review fixes: archive tile names are checked before GDAL opens them; `--regrade` refuses a copy that is not a
  finished copy of the named source, or whose source has published since.

Evidence: tests (test_infrastructure 38, test_grading 26, test_city_blockouts 6, test_county_lidar 2, all pass);
D3D11 screenshots at Peter Street and Deansgate, about 175 fps at 1600 x 900 with and without occlusion (GPU
about 5.4 ms); D3D12 142 fps.

County result (2026-12-11 13:25, revision 97c560498dec): all 2,296 squares rebuilt with recipe 6 and published;
15,882 central buildings re-stood, none without ground. Full check (`verify_infrastructure.py --published`): ground
never more than a kerb (0.12 m) above the terrain, no cut deeper than 4 m, no water over 1 m above its ground, no
graded water above its banks; 3 square edges exceed the 2 cm seam tolerance:
- 2,-2 / 2,-1: 3.4 cm at 2 points where a pavement crosses into a graded square, whose pinned edge is a straight
  line where its neighbour has extra points. Real, small.
- -3,-3 / -2,-3 (6 cm) and -22,-7 / -22,-6 (2.4 cm): one sample each at a kerb step on the edge; both sides hold the
  same points, 1 cm apart, so this is how the check samples a vertical step, not a gap.
The first county check found 16: graded squares built before their ungraded neighbours had been pinned to the
neighbours' old, kerb-less edges (12 cm steps). Rebuilding the 14 graded edge squares fixed that; generation now
builds graded squares last and rebuilds one whenever a neighbour it was pinned to changes (each graded record keeps
`pins`; records from before this rule have none, so the next run rebuilds the 20 graded squares once).

Screenshots outside the centre (the M60 west of the centre, Newbridge Lane in Stockport, Mouldsworth Avenue, Great Moor Street in Bolton): kerbs, pavements and
centre lines present, about 175 fps. Not driven. A motorway junction is a wide sheet of tarmac with one centre line:
no lane lines yet.

Publishing the county in 60 MiB batches took about 5 minutes per batch whatever its size, because each
transaction re-verifies the store; 200 MiB batches publish about 145 squares per batch, peaking under 1 GiB.

Not done: grading (cuttings, embankments, flyovers) outside the 20 central squares; tunnels; street furniture,
lamps, crossings and LAG materials; trees; building detail. Castlefield's 23 cm seams are untouched.
