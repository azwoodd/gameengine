# Synthetic 1 km² benchmark world (G2)

**SYNTHETIC: not real geography.** `worlds/synthetic/` is an invented town. It exists so the
streaming, rendering, LOD and collision paths can be measured under a meaningful open-world load
without relying on survey data. Nothing in it corresponds to a real place. `world.json` keeps
`crs: "EPSG:27700"` only because `schemas/world.schema.json` requires that constant. The origin is
`(0, 0)`, far from Castlefield (383000, 397500).

| Item | Value |
|---|---|
| Generator | `tools/synth/synthetic_world.py` (with `tools/synth/meshkit.py` and `tools/synth/archetypes.py`) |
| Command | `python3 -B tools/synth/synthetic_world.py --out worlds/synthetic` (about 8 s; standard library + numpy) |
| Seed | 20261129 (hash-based noise, so no dependence on numpy RNG streams) |
| World UUID | `20259749-10c9-5e5d-ab1b-80fe0d1ab17a` = `uuid5(URL, "bobbinmill:synthetic:world:benchmark-1km-v1")` |
| IDs | `uuid5(URL, "bobbinmill:synthetic:benchmark-1km-v1:<kind>:<name/index>")`; materials use the shared convention `uuid5(URL, "bobbinmill:material:<name>")` |
| Publish | `python3 -B tools/assetc/revision.py worlds/synthetic/store none --source worlds/synthetic/source/manifest.json` |
| Validate | `build/linux/engine/bobbin_probe worlds/synthetic/store` (exit 0, `ok: true`) |
| Tests | `python3 -B -m unittest tests.test_synthetic_world -v` |

Two runs produce byte-identical output: the manifest, every GLB and `report.json`
(`tests/test_synthetic_world.py:test_deterministic`). The generator rewrites `source/meshes/` each
run. `source/tex/<material>/` holds hard links (or copies) of the starter maps in `assets/materials/`.
`source/vehicles/hatchback.json` is a copy of `data/vehicles/hatchback.json`. The v2 contract names
the definition by path, and the compiler inlines it into the revision index.

## Layout

Authoring frame: x east, y north, z up, in metres. The origin is the south-west corner. The world
spans 0 ≤ x, y < 1000, which is 8 × 8 runtime cells of 125 m.

* **Terrain:** one mesh per cell on a 1.5625 m grid (80 × 80 squares, at most 5,383 vertices per
  cell), with mesh collision. Heights come from an analytic sum of sinusoids, 5.1 to 14.8 m. The steepest slope is 9.4°, on the
  pond banks; elsewhere slopes stay under about 6°. Normals come from central differences of the same function, so the seams
  between cells are bit-identical (tested). The materials are grass with soil patches, and
  `pavement` in the plazas. No terrain triangles are emitted under roads and pavements.
* **Streets:** a 100 m grid of centrelines at x, y = 50 + 100k (k = 0..9), 20 streets in all, giving
  100 four-way junctions.
  * The asphalt carriageway is 9.375 m wide and follows the terrain.
  * The 3.125 m pavements are raised 0.15 m, with vertical kerb faces towards the road and the verge.
  * Each cell has a separate `road_i_j` asset (asphalt surface) and a `pavement_i_j` asset (concrete
    surface), both with mesh collision. These meshes share their vertices with the terrain grid,
    which avoids z-fighting.
  * `features.roads` holds 20 street centrelines (kind `residential`, 2 lanes,
    `driving_side: left`).
* **Blocks (9 × 9 interior):**
  * 74 urban perimeter blocks of the ten archetypes. Buildings face the street with a 1 m
    setback, and about 18 % of lots are left as empty yards with a tree.
  * Three landmark plazas: `tower_concrete` at about 68 m, `tower_sandstone` at about 51 m and
    `clock_tower_brick` at about 48 m with a roof. Benches and trees surround each landmark.
  * Three wooded parks.
  * The pond park at the centre, block (5, 5).
  * The outer strips are a tree belt.
* **Pond:** an elliptical pond of 26 × 18 m semi-axes centred on (500, 500).
  * `features.water` holds a 48-point polygon, with the surface at 9.539 m and the bed at 8.039 m.
  * There are 14 `exits`, all on the bank 0.07 to 0.08 m above the surface.
  * The bank slopes at 7 to 9.5°.
* **Spawn:** (500.0, 473.9, 9.889), yaw 0. This is on the lawn south of the pond, facing north over
  the water.
* **Vehicle:** the `hatchback` definition at (512.0, 452.3, 9.280), yaw -90. It faces east in the
  northern (left-hand) lane of the street at y = 450.

### Assets (211) and materials (12)

| Asset | Collision | LOD (ratios / max_error) | Notes |
|---|---|---|---|
| 10 building archetypes: `terrace_brick`, `terrace_wide_brick`, `shop_sandstone`, `mill_brick`, `office_concrete`, `slab_concrete`, `villa_sandstone`, `corner_brick`, `hall_sandstone`, `flats_brick` | mesh | [0.5, 0.25] / 0.02 | See below |
| 3 landmarks: `tower_concrete`, `tower_sandstone`, `clock_tower_brick` | mesh | [0.5, 0.25] / 0.02 | |
| `streetlight` | convex | [0.5, 0.25] / 0.02 | Post-top lantern; glass panes |
| `bench` | box | [0.5, 0.25] / 0.02 | |
| `bollard` | convex | [0.5, 0.25] / 0.02 | |
| `litter_bin` | convex | [0.5, 0.25] / 0.02 | |
| `bus_shelter` | mesh | [0.5, 0.25] / 0.02 | Open front, glass back and sides |
| `tree` | none | [0.5, 0.25] / 0.02 | Original low-poly broadleaf, about 9 m |
| `terrain_i_j` (64) | mesh | [0.5, 0.25] / 0.002 | |
| `road_i_j`, `pavement_i_j` (64 + 64) | mesh | null | Planar ribbons conform to the terrain |

The building archetypes come in footprints from 8 × 10 m to 24 × 18 m and have 2 to 8 storeys.

* **Walls:** each facade is one connected relief surface. Window openings are recessed 0.15 m with
  4 cm slanted reveals, so the simplifier can flatten distant windows. Glass panes in the `glass`
  material (blend) sit 2 cm proud of the wall.
* **Trim:** plinth and string courses.
* **Roofs:** either flat, with a parapet, cornice and plant boxes, or a pitched slate roof with brick
  gables and chimneys.
* **Front door:** wooden, with a canopy.

Wall materials are brick, sandstone or concrete. All starter materials are reused, and no new
textures were added. The world uses 12 of the 14 starter materials: asphalt, brick, concrete, glass,
grass, metal, pavement, slate, soil, stone, sandstone and wood.

## Counts (revision `c0936f8bdaff29b3ef20dc05fc572620122a86d899402e9a017d80802ceaa0d4`)

The world has 4,628 placements in 64 collections, one per runtime cell. All placements lie inside
0..1000 m.

| Kind | Placements |
|---|---|
| streetlight | 1,600 (one asset) |
| tree | 888 |
| bollard | 800 |
| building | 677 (10 archetypes) |
| bench | 216 |
| litter_bin | 192 |
| bus_shelter | 60 |
| terrain, road, pavement | 64 each |
| landmark | 3 |

Triangles after compilation, from the MSH2 LOD tables. "All LOD0" means every placement drawn at
LOD0; the LOD1 and LOD2 figures fall back to the asset's last LOD where it has fewer.

| | LOD0 | LOD1 | LOD2 |
|---|---|---|---|
| Instanced, all placements | 5,012,444 | 3,265,316 | 3,142,872 |
| Unique (sum over assets), from `report.json` before welding | 1,005,086 | | |

Achieved LODs per asset, as triangles (LOD0 → LOD1 → LOD2). The meshtool stops a level when it
removes less than 10 % (docs/TOOLS_V1.md):

| Asset | LOD0 → LOD1 → LOD2 |
|---|---|
| terrain (typical cell) | 9,800 → 4,906 → 2,922 |
| tower_concrete | 30,948 → 16,346 → 14,472 |
| slab_concrete | 7,684 → 4,486 |
| mill_brick | 6,454 → 4,060 |
| terrace_brick | 1,410 → 872 |
| bench | 532 → 296 → 186 |
| bus_shelter | 404 → 226 → 140 |
| streetlight | 202 → 134 |
| tree | 616 → 518 |
| bollard | 220 → 164 |
| litter_bin | 252 → 220 |

The other building archetypes reach 2 LODs at about 55 to 65 % of LOD0. Roads and pavements have
one LOD (`lod: null`).

| Store | Size |
|---|---|
| `worlds/synthetic/store` on disk | 114 MB |
| Objects | 454 (211 MSH2, 210 COL1, 33 DDS) |
| Payload | 117,346,116 B |
| DDS textures | Shared with the starter materials through the assetc cache |

## Limits and notes

* Ground placements sit at the exact mesh height. `Grid.surface` uses the same triangulation as the
  meshes, and pavement items include the 0.15 m kerb rise.
* Building walls continue 2 m below the ground-floor origin. On slopes the plinth therefore meets the
  ground without gaps. Buildings are exterior shells only, with no interiors.
* Trees have no collision, as in Castlefield V1. Streetlights, bollards and bins use convex
  collision. The bus shelter uses mesh collision. Benches use box collision.
* The world edge at 0 and 1000 m has no boundary wall. The tree belt marks it visually.
* Box-built props (benches) and closed boxes (string courses, parapets) do not simplify. Their
  instanced LOD1 and LOD2 counts therefore stay close to LOD0. The table above gives the measured
  results rather than the requested ratios.
