# Railways (WorldBuilder V1.4)

In WorldBuilder a railway is a first-class infrastructure type, not a variant of a road. The tools are in
**WorldBuilder › Project › Infrastructure › Railways**.

## Railway From Curve

1. **Draw the centreline as a curve at rail level.** The curve's elevations are the rail-seat level.
   WorldBuilder never drapes a railway onto the DTM: embankments, viaduct decks and cuttings are where you put
   the curve.
2. **Choose the parameters:**
   - **tracks** (1–4) and **track centres** (3.4 m default, unverified);
   - **gauge** (1.435 m between the inner running faces);
   - **sleeper spacing** (0.65 m);
   - **cant**;
   - **rail profile**: 60E2 by default, or 56E1. A registered rail asset's `PROFILE` replaces it.
   - **ballast**.

WorldBuilder then generates the track:

- **Rails** are swept from the cross-section along exact parallel offsets of the track centre, so the gauge holds
  through curves. On an R 300 m curve the test measures 1.4350 m on the generated meshes. Cant raises the outer
  rail.
- **Sleepers** are placed every *spacing* metres of track length. Placement is distance-based, so it does not
  depend on how many points the curve has. They are placements of **one shared mesh**, which the runtime draws
  with GPU instancing. A sleeper asset chosen in the Infrastructure browser replaces the placeholder.
- **Ballast** is swept from its profile, with the crest just below the sleeper tops.
- **Meshes are cut every 100 m and on chunk edges**, so they stream and cull like the rest of the world.
- **Validation** reports the minimum horizontal radius, gradient and cant against configurable limits. These
  default to 150 m, 2.5 % and 150 mm, which are not verified standards.

## Rebuild

**Rebuild Railways** regenerates every railway from its curve and stored parameters. Use it after editing the
curve, or to apply a new rail profile, sleeper asset ("Use the chosen sleeper asset") or spacing; you never
redraw the alignment.

- Generated objects keep their placement IDs.
- Published pieces that a rebuild no longer needs are deleted with explicit tombstones, so the next delta
  removes them from the world. In the test, changing the spacing from 0.65 to 0.70 m removed 68 sleepers this way.

## Turnouts

**Add Turnout** works on a single-track alignment. Set:
- the toe position (metres from the start);
- the hand (left or right);
- the crossing angle (1 in 8 / 9.25 / 15; these are unverified options);
- the lead radius;
- the branch length.

It then builds:

- **A diverging alignment:** a circular lead tangent at the toe, reaching the crossing angle, then straight. It is
  a railway in its own right, with plain track beyond the turnout zone.
- **A turnout zone with its own rails:**
  - the stock rails are continuous;
  - the inner rails stop at the switch and resume at the crossing nose;
  - check rails sit 44 mm inside the stock rails opposite the nose.
- **Long bearers** across both routes. They come in 0.5 m length steps, so a few shared meshes cover every bearer
  and nothing is scaled.
- **No plain rails or sleepers in the zone.** The plain track's rails and sleepers are removed there; this is not
  two overlapping tracks.

This is visual and connectivity geometry for authoring. It is not a certified switch-and-crossing design.

## Crossovers

**To add one:**

1. Build the two parallel tracks with **Railway From Curve**, one alignment per track.
2. Select both, with the track that should get the facing turnout active.
3. Choose **Infrastructure › Railways › Add Crossover**.

**What it builds:**

- **Two turnouts and a link.** A facing turnout on the active track and a trailing turnout on the other, joined by
  one link track (`services/railway.crossover`). Each turnout has stock, switch, nose and check rails and long
  bearers.
- **Rails meeting in the middle.** With usual track centres, the two turnout zones cover the whole link. Each
  turnout's diverging rails stop at the middle of the link, so they meet exactly: no gap, and no overlapping rails.
- **Direction-independent.** The second track can be on either side and drawn in either direction.
- **Connected graph.** Both tracks are split exactly where the link joins them, so each end of the link is a
  railway-graph node joining three tracks.

**When it is refused.** Tracks that are not parallel, or that are too close for the chosen crossing angle and lead
radius, are refused with the reason.

**Defaults.** The default 1 in 9.25 crossing with a 245 m lead radius is a configurable default, not a verified
standard (see the dimension register).

## Railway graph

The graph is written to `source/worldbuilder/railway_graph.json`. It holds every track as an edge between nodes.
Tracks are split at turnout toes, so a turnout is a node joining the approach, the straight-through track and the
branch. This is the basis for future train movement, switching and signalling. It is not published to the
runtime yet.

## Not yet

- Double (scissors) crossovers and diamond crossings.
- Overhead line equipment and signals placement.
- Tram (grooved-rail) street track.
- Per-sleeper local overrides that survive a rebuild.

## Evidence

The Blender 5.3 tests are `tests/blender_railway.py` and `tests/blender_crossover.py`. The renders below are Vulkan on lavapipe; D3D11 and D3D12
have not been run.

| Image | Shows |
|---|---|
| `docs/evidence/v1.4/railway_curve_lavapipe.png` | Double track on an R 300 m curve, 2 m formation. |
| `docs/evidence/v1.4/railway_turnout_lavapipe.png` | Approach to a turnout. |
| `docs/evidence/v1.4/railway_crossing_lavapipe.png` | The turnout zone: diverging rails, crossing, long bearers. |
| `docs/evidence/v1.4/crossover_plan_lavapipe.png` | A crossover from above: the link's rails crossing between the tracks, with bearers in both zones. |
| `docs/evidence/v1.4/crossover_oblique_lavapipe.png` | The crossover at eye level. |
