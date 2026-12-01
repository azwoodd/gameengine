# Masonry viaducts (WorldBuilder V1.4)

**To build:** make the railway or road alignment the active object (its curve is at deck level), select the roads,
railways or paths it crosses as well, then choose **WorldBuilder › Project › Infrastructure › Structures ›
Viaduct From Alignment**.

## What the tool does

- **Piers.** Piers are placed every *span + pier width* along the alignment. Any pier that would stand in a
  crossing's footprint is moved past it, so the span over the crossing becomes wider (asymmetric). A crossing's
  footprint is its width widened by the crossing angle.
- **Pier overrides.** **Pier stations** (e.g. `14, 30, 46.5`) replace the automatic layout. **Extra exclusions**
  (e.g. `20-28; 60-64`) add zones where no pier may stand.
- **Spans.** Each opening has:
  - spandrel walls on both faces;
  - a semicircular or segmental arch barrel;
  - half piers down to the ground beneath, found by a ray against the terrain, roads and other meshes;
  - a deck, plus parapets with stone copings.
- **Abutments** close both ends.
- **Curved viaducts.** Curved alignments work, because everything is built in station coordinates along the
  curve.
- **Wide openings.** If a semicircular arch would put the springing below the ground, the arch is flattened to
  segmental so that the springing stays 1 m above the ground, and the tool reports it.
- **Fixed brick scale.** UVs are in world metres (0.9 m per brick-texture repeat), so changing a span, rise or
  height never stretches the bricks.
- **Diagnostics.** The tool reports:
  - spans longer than 25 m (suggesting a steel or concrete span);
  - piers inside exclusion zones;
  - overlapping piers;
  - clearance under the arch above each crossing (required clearance is configurable, 5 m by default; this is
    not a verified standard).
- **Rebuilds.** Re-running rebuilds the same objects with the same IDs. Spans that are no longer needed are
  tombstoned if they were published.

## Defaults and limits

The defaults are a 9.144 m span (30 ft) and an 8.534 m deck (28 ft). These are historical averages for the
MSJ&AR viaduct, quoted in the brief and still unverified (see `DIMENSION_REGISTER.md`), and are not universal
dimensions.

This is visual game-world construction, not structural engineering.

## Not yet

- Your own registered span kit (arch ring, pier, parapet, coping) replacing the generated geometry. The profile
  `viaduct.masonry_span` and its template exist, but the viaduct builder does not yet consume registered parts.
- Infilled arches, archway entrances, decorative masonry.
- Steel and concrete spans inside the same masonry viaduct (steel and concrete bridges are separate structures: `BRIDGES.md`).

## Evidence

The Blender 5.3 test is `tests/blender_viaduct.py`. It checks:

- piers keep out of the road's 13.3 m footprint;
- pier heights run 1.0–6.2 m on a 2 % slope;
- the span over the road is flattened and reported;
- brick UVs stay at 0.9 m on all 9 spans;
- pier overrides rebuild with the same IDs;
- the publish succeeds.

The renders are Vulkan on lavapipe: `docs/evidence/v1.4/viaduct_side_lavapipe.png` and
`viaduct_over_road_lavapipe.png`.
