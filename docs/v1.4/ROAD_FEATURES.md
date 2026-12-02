# Dropped kerbs, zebra crossings and roundabouts (WorldBuilder V1.4)

All three tools are under **WorldBuilder › Project › Author › Roads**. They work on road curves built with **Road
From Curve**.

Each change is stored with the road, as `dropped` and `crossings` in `bobbin_road_params`. Changes survive
**Road From Curve** with new settings and **Rebuild All**.

Every change rebuilds the whole road network as one validated step, so a change that cannot be built leaves
everything as it was.

## Dropped kerbs

**To add one:** select the road, then choose **Dropped Kerb**. Set the side (left, right or both), **From** and
**To** in metres along the road, and whether to add tactile paving.

**What it builds:**

- **The kerb drops** from its normal upstand to **25 mm** over the range.
- **Transition kerbs** change the height smoothly over 1 m at each end.
- **The pavement ramps up** from the dropped kerb to its normal level, over a ramp of 1.2 m or 60 % of the pavement
  width, whichever is less. The back of the footway keeps its level.
- **Existing roads are unchanged.** A road gets the extra ramp vertex row only when it has a dropped kerb or a
  crossing, so existing roads keep their geometry exactly.
- **Tactile paving** (optional) adds a 0.8 m blister-paving strip lying on the ramp. It uses the `sandstone` library
  material as a buff stand-in; replace it with your own tactile paving material.

To remove drops, use **Action › Remove nearest** or **Remove all**.

## Zebra crossings

**To add one:** select the road, then choose **Crossing**. Set **At** in metres along the road, and the crossing
width along the road (3.2 m by default).

**What it builds:**

- **Stripes:** black-and-white stripes across the carriageway, running in the direction of traffic. The white
  stripes are 0.5 m wide with 0.5 m gaps; the black stripes are the road surface.
- **Give-way lines:** dashed lines across each approach lane, 1 m before the crossing.
- **Zig-zags:** eight 2 m zig-zag marks on each approach, along both kerbs and along the centre of a two-way road.
  Other longitudinal lines (centre, lane and edge lines, and yellow lines) are cleared from the zig-zag area.
- **Belisha beacons:** a post with an amber globe on both pavements. They are placed even when street furniture
  (lamps and trees) is switched off, because they are part of the crossing.
- **Dropped kerbs** with tactile paving on both sides.

**When it is refused.** A crossing is refused, with the reason, if:

- the road has no pavements;
- the crossing and its zig-zags do not fit on the road;
- it overlaps another crossing.

**The marking dimensions are provisional.** They come from `data/road_markings_uk.json` (entries `zebra_stripe`,
`zigzag` and `give_way`), which is still marked *provisional*: TSM Chapter 5 could not be read from this environment.
Correct the values there; no code changes are needed.

## Roundabouts

**To build one:**

1. Place the 3D cursor at the roundabout's centre.
2. Select the approach road curves (poly curves).
3. Choose **Roundabout**. Set the inscribed diameter (outer kerb to outer kerb, 36 m by default), the circulatory
   width (8 m), the outer footway (2 m) and the overrun apron (1.5 m).

**What it builds:**

- **The ring.** The circulatory carriageway is a **closed one-way road** running clockwise (traffic drives on the
  left), so the road network builds it like any other road. Its outer footway is on the left and its overrun
  apron on the right.
- **Approaches.** Each selected approach road is trimmed to end at the roundabout's outer edge. The network joins
  each approach as an entry, with kerb returns and give-way lines, and the ring has priority.
- **The ring's start point.** The ring starts in the middle of the widest gap between the approaches, because the
  network does not form a junction at a road's own ends.
- **Through sides follow the circle.** Through each entry, the ring's inner side follows the circle instead of a
  straight chord. This applies to every junction on a curved road.
- **The island.** A raised, kerbed grass central island fills the middle.

**When it is refused.** A ring that leaves less than 2 m of central island is refused. So is an approach that
starts inside the roundabout, or never reaches it.

**Defaults.** The default dimensions are configurable modelling values listed in the dimension register (family
`road`, status *unverified*), not design standards.

## Fixed along the way (all curved roads)

- **Tight curves.** A short piece of a curved road cut out between two junctions could fold its offset edges on a
  tight curve. The faces then turned upside down and disappeared, which showed as a gap in a roundabout's apron.
  Two changes fix it:
  - road pieces no longer keep points within 0.3 m of a cut;
  - a piece cut out of a longer road takes the road's own direction at the cut.
- **Closed rings.** A closed road's two ends now meet with a mitred seam, with no notch.

## Evidence

All of the following were run on Linux. Direct3D has not been run.

- **Unit tests:** `tests/test_road_features.py` (11).
- **Blender 5.3:** `tests/blender_road_features.py` checks that:
  - kerbs are 25 mm at the crossing and 125 mm elsewhere;
  - tactile paving, stripes and beacons are built with street furniture off;
  - the vehicle dropped kerb is built;
  - the features survive a rebuild with a new preset;
  - a roundabout with 2 approaches is built, with its outer footway at a constant 20 m radius (no seam notch);
  - the island is built;
  - the terrain is conformed and the world publishes.
- **Proving ground:** the roundabout, dropped-kerb and zebra-crossing bays are built.
- **Vulkan (lavapipe):**
  - `docs/evidence/v1.4/road_crossing_lavapipe.png`;
  - `docs/evidence/v1.4/road_roundabout_lavapipe.png`;
  - `docs/evidence/v1.4/road_roundabout_eye_lavapipe.png`.

## Not yet

- Signal-controlled crossings (pelican, puffin and toucan) and their signal heads.
- Mini-roundabouts (a painted dome), and splitter islands on the entries.
- Multi-lane roundabout lane markings, and spiral markings.
