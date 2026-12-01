# Road cross-section changes and width transitions (WorldBuilder V1.4)

A road built with **Road From Curve** can change its cross-section along its length. You can change:

- the carriageway width;
- the pavement on each side, independently (including no pavement);
- the kerb height;
- the number of lanes.

Each change is made over a smooth taper, so the result is one continuous road surface. It is not a set of
overlapping strips.

## To change a road's cross-section

1. Select the road curve.
2. Choose **WorldBuilder › Project › Author › Roads › Cross-Section Change**.
3. Enter:
   - **From** – the station, in metres along the road, where the change starts;
   - **Taper length** – how far the change takes to complete;
   - the new **carriageway width**, **left pavement**, **right pavement**, **kerb height** and **lanes**.

   The dialog opens with the cross-section that is in force at the station.

**Removing changes.** Use **Action › Remove nearest** to remove the change nearest to a station, or **Remove
all** to remove every change on the road.

**Rebuilding.** Changes are stored with the road (`sections` in `bobbin_road_params`). They survive **Road From
Curve** with new settings, **Rebuild All** and Repair Alignment.

**Refused changes.** A change is refused, with the reason, if:

- its taper overlaps the previous change;
- it runs off the end of the road;
- it would make the carriageway narrower than 2.5 m.

When a change is refused, nothing is modified.

The 15 m default taper is a configurable modelling default, not a standard. Verify the guidance that applies to
your road and use measured values where you have them.

## What follows the change

| Part | Behaviour |
| --- | --- |
| Carriageway | Its edges follow a smoothstep taper. The taper is tangent at both ends, so the kerb line has no kinks. |
| Kerbs | They are **moved, not scaled**: the upstand stays at the kerb height you set, and the pavement starts exactly at the kerb line. |
| Pavements | Each side has its own width. A side whose width tapers to 0 ends at the end of the taper. |
| Materials | UVs are in world metres both along and across the road (4 m per repeat), so widening or narrowing never stretches the asphalt or paving. |
| Markings | Edge lines, lane lines and kerb-side lines (yellow lines, bus, cycle and parking lanes) follow the local width. A lane line for an added lane starts once the taper has made room for it. |
| Junctions | A junction is laid out with the cross-section in force where its arms are cut, with each pavement on its own side. Junction detection and radii use the road's widest section, so they are conservative. |
| Terrain | **Conform Terrain** grades to the local footprint on each side. Where a pavement has ended, the ground stays open. |
| Street furniture | Lamps and trees follow the local pavement, and none are placed where a side has no pavement. |

## Fixed-size kerb, edging and wall assets

**Road Edge Curves** creates curves along the road's kerb lines, and optionally its pavement backs. These curves
follow every cross-section change, and re-running the tool updates them in place.

To lay your own modular assets along a road whose width changes:

1. Run **Road Edge Curves** on the road.
2. Choose a registered asset (for example HB2 kerbs, from the infrastructure handbook).
3. Run **Infrastructure › Repeat Along Curve** on an edge curve.

Each copy is placed and rotated at the asset's own size; none is scaled. All copies share one mesh, so they are
instanced at run time.

## Evidence

All of the following were run on Linux. Direct3D has not been run.

- **Unit tests:** `tests/test_road_transitions.py` (13).
- **Blender 5.3:** `tests/blender_road_transition.py`. A 7.3 m main road narrows at 40 m over 15 m to 5.5 m; the
  left pavement goes from 2.5 m to 3.5 m and the right from 2.5 m to nothing; a side street joins in the narrow
  part. The test checks that:
  - the carriageway is continuous, its edge follows the taper, and the pavement starts at the kerb line;
  - the kerb upstand stays 0.125 m;
  - all 312 surface faces have UVs at 4 m per repeat, 42 of them in the taper;
  - the T-junction uses the local section;
  - the change survives a rebuild;
  - the edge curves follow the kerb;
  - 132 registered HB2 kerbs on the tapering edge are all at scale 1.0;
  - Conform Terrain leaves open ground where the pavement ended;
  - the road publishes.
- **Vulkan (lavapipe):** `docs/evidence/v1.4/road_transition_oblique_lavapipe.png` and
  `docs/evidence/v1.4/road_transition_plan_lavapipe.png`.

## Migration note

V1.3 stretched one texture repeat across the whole cross-section. V1.4 maps both directions in world metres.
Roads that are rebuilt in V1.4 therefore show their asphalt and paving at the same physical scale across the road
as along it. Published worlds are not changed until you rebuild their roads.

## Known limitations

- **Generated kerbs.** The generated kerb is the vertical face of the pavement slab. Bevelled kerbs, dropped kerbs
  and gutters come from registered assets repeated along the edge curves.
- **Not changed by a cross-section change:** crossfall, a central reservation, and parking lanes as a separate
  strip. These keep the road's own value; a parking lane is drawn as a kerb-side marking range.
