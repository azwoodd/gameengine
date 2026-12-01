# Steel and concrete bridges (WorldBuilder V1.4)

**To build one:**

1. Make the railway or road alignment the active object. Its curve must be at deck level.
2. Also select the roads, railways or paths it crosses.
3. Choose **WorldBuilder › Project › Infrastructure › Structures › Bridge From Alignment**.

For masonry arch viaducts, see `VIADUCTS.md`. Both tools share the same pier planning, so an alignment can switch
between them. Rebuilding with the other tool retires the old parts, and the published world removes them through
tombstones.

## Families

| Type | Superstructure | Supports | Default span |
| --- | --- | --- | --- |
| **Steel plate girder** | Deck plate on two plate girders (I-sections with web stiffeners), cross-girders every 2.5 m, X-bracing between the girders, steel parapets | Brick piers with stone bearing caps; brick abutments | 18 m |
| **Steel lattice truss** | A Warren through truss on each side of the track (top and bottom chords, diagonals, verticals), cross-girders under the deck, top lateral bracing | Brick piers and abutments | 30 m |
| **Concrete road bridge** | A deck slab on a box girder, concrete barriers with a steel top rail, and expansion joints over every support | Columns (two under wide decks) with a crosshead; concrete abutments | 25 m |

Every default is a configurable modelling value. The values are listed in the dimension register (family
`bridge`, status *unverified*). They are not structural or standard values: this is visual game-world
construction, not engineering.

## Options

| Option | What it does |
| --- | --- |
| **Span**, **Deck width**, **Support width** | Leave at 0 for the family's default. |
| **Support stations** | Places supports at explicit stations, e.g. `24, 50`. Rebuilding with new stations keeps the same objects and IDs. |
| **Extra exclusions** | Adds station ranges with no supports, e.g. a canal: `16-34`. |
| **Required clearance** | The height needed above the crossed roads and paths (configurable; 5 m by default). |

## What the tool checks

- **Supports keep out of what the bridge crosses.** A crossed road's footprint (widened by the crossing angle)
  and every extra exclusion are kept free. If a support would land there, it moves past it, and the span over the
  crossing grows.
- **Clearance.** Clearance under the soffit is checked at each crossing. An unmet requirement is reported as a
  warning with the measured and required heights.
- **Span length.** Spans longer than the family's maximum are reported (35 m plate girder, 60 m lattice, 45 m
  concrete).
- **Support height.** A support too short for the family's structure depth (the deck is too low there) is reported.

## Material scale and geometry

- **Material scale.** UVs are in world metres: metal 1 m, concrete 2 m and brick 0.9 m per repeat. Changing a span,
  width or support height never stretches a material.
- **Following the alignment.** Everything is built in station coordinates along the alignment, so curved and
  sloping alignments work. Supports are founded 0.5 m below the lowest ground under them.
- **Closed, outward-facing parts.** Every part is closed and its faces point outward, and parts are split per span
  and per support. Each part keeps a stable ID through rebuilds.

## Evidence

All of the following were run on Linux. Direct3D has not been run.

- **Unit tests:** `tests/test_bridges.py` (7).
- **Blender 5.3:** `tests/blender_bridges.py`. All three families on a 2 % slope over a main road. The test checks:
  - supports are clear of the road;
  - clearance passes, and an unmet 12 m requirement is reported;
  - material scale holds on every face;
  - the deck faces up, and supports are founded below the ground;
  - explicit stations keep the IDs;
  - a viaduct switched to a lattice bridge;
  - everything publishes.
- **Proving ground:** `tests/blender_proving_ground.py` covers the steel lattice bay, the concrete bridge over a
  road, and the plate girder over a canal with walls on both banks.
- **Vulkan (lavapipe):**
  - `docs/evidence/v1.4/bridge_steel_plate_lavapipe.png`;
  - `docs/evidence/v1.4/bridge_steel_lattice_lavapipe.png`;
  - `docs/evidence/v1.4/bridge_concrete_lavapipe.png`;
  - `docs/evidence/v1.4/proving_ground_bay_bridge_over_canal_lavapipe.png`.

## Not yet

- Riveted detail is not modelled. Rivets come from the material, or from a registered span asset.
- Bowstring and arch steel bridges, and cable-stayed bridges.
- Skewed bearings: supports are square to the alignment.
- Transitions between bridge families within one structure. Build separate alignments that meet.
