# Infrastructure modelling handbook (Bobbin Mill / WorldBuilder V1.4)

This handbook tells you exactly what to model so that WorldBuilder can assemble, adapt, place, validate and publish
your infrastructure. You model the geometry and materials; WorldBuilder never stretches what must keep its size.

* Component sheets below are generated from `data/infrastructure/profiles/*.json` (machine-readable, the same files
  WorldBuilder validates against). Every dimension cites `docs/v1.4/DIMENSION_REGISTER.md`: check its **category**
  and **status** - many values are configurable defaults or unverified pending the primary standards.
* Templates: **WorldBuilder > Infrastructure > Create Template** builds an editable Blender scene for any sheet
  (reference geometry, dimension guides, connector empties, a scale figure). Replace the reference geometry with
  yours, keep the empties, then **Register Asset**.

## 1. Units, axes, origin

| Rule | Value |
|---|---|
| Units | metres, 1:1 (Blender Unit Scale 1.0, never scale objects to fit - model at size) |
| Up | Blender **+Z** |
| Forward | **+Y** along the length of linear components (roads, rails, walls, decks) |
| Across | **+X** across the width (for kerbs and walls +X points away from the road / water) |
| Origin | as each sheet states (always on the connection or running surface, never the bounding-box centre by accident) |
| Transforms | apply rotation and scale (Ctrl+A) before registering; object scale must be 1 |

These match WorldBuilder's export: Blender +Z up / +Y forward become glTF +Y up / -Z forward automatically, so you
never author in glTF axes.

## 2. Naming

| What | Convention | Example |
|---|---|---|
| Asset object / collection | `<family>_<variant>_<version>` lower case | `kerb_hb2_worn_v2` |
| Connector empties | `CONN_<name>`; +Y of the empty = the connector direction, +Z up | `CONN_start`, `CONN_end` |
| Collision proxy | child mesh `COL_<name>` (when the sheet asks for a proxy) | `COL_pier_box` |
| LODs | children `LOD1_<name>`, `LOD2_<name>` (about 50 % and 20 % of the triangles) | `LOD1_sleeper` |
| Cross-section curve (sweeps) | child curve `PROFILE` in the X-Z plane | `PROFILE` |
| Materials | named after the sheet's material slots | `concrete`, `rail_head` |

## 3. Kinds of component

| Kind | What WorldBuilder does with it | Examples |
|---|---|---|
| sweep | extrudes your cross-section along a curve; length comes from the curve | rails, ballast, canal walls |
| deformable_section | rebuilds a surface between edges at any width; UVs stay in world metres | carriageway, footway, towpath |
| rigid_module | places whole copies end to end (fixed size, never scaled) | kerb units |
| instance | places many copies drawn with GPU instancing | sleepers, paving flags, bollards |
| assembly | builds a structure from parts and parameters (span, rise, pier positions) | viaduct span, girder span |
| junction | a parameterised or custom piece joining several connectors | turnouts, road junctions |

**Fixed vs adjustable.** A *fixed* dimension is the physical size of a product (kerb 125 x 255 x 915 mm, brick
215 x 102.5 x 65 mm, sleeper): WorldBuilder never scales it - a narrower road uses the same kerbs. An *adjustable*
dimension has a range; WorldBuilder rebuilds geometry for it (road width, wall height, span) and keeps texture
scale constant through world-metre UVs.

## 4. Connection points

Each connector is an empty `CONN_<name>` at the exact joint: position on the running surface / joint plane, +Y
pointing *out of* the component (the direction the next piece continues), +Z up. Two components connect when
their connectors have compatible types (listed on each sheet), opposite forward vectors and the same position.
Placement tools snap connector to connector.

## 5. Materials, UVs, texel density

* One material per slot named on the sheet; slots let WorldBuilder swap materials (weathered/new) without touching
  geometry.
* **world_metres** UVs: 1 UV unit = the slot's `metres_per_repeat`; textures keep physical scale whatever the
  length or width. Use for continuous surfaces (asphalt, ballast, brick walls).
* **trim**: a trim sheet strip (WorldBuilder > Atlas Regions > Add Trim Strips); faces keep their length along U.
* **unique**: an unwrapped asset with its own texture (sleepers, flags).
* Texel density targets on each sheet (px per metre) keep neighbouring assets consistent. Bricks and setts must
  never be stretched: their courses come from the texture scale, not the mesh.
* Use physically plausible PBR values; do not bake directional shadows into base colour. Variation (dirt, damp,
  wear) belongs in masks and the material's Surface variation settings.

## 6. Collision

Follow the sheet: `mesh` (exact surface - roads, walls, decks), `box`/`convex` (simple repeated units),
`proxy` (a child `COL_` mesh), `none` (decoration carried by another surface - rails, sleepers, flags).
Never let two collision surfaces overlap where a vehicle drives.

## 7. LODs

Repeated and distant components need LODs: children `LOD1_`, `LOD2_` at roughly 50 % and 20 % triangles, same
silhouette, same UV layout and materials. Sheets give suggested switch distances.

## 8. Export and registration

No manual export or JSON editing: select the asset (object or collection) and use **WorldBuilder >
Infrastructure > Register Asset**. WorldBuilder measures it, reads the connectors, collision and LOD children,
validates it against the sheet (dimensions, connectors, slots, UVs) and adds it to your infrastructure library
(`infrastructure_library.json` next to your kit .blend). Problems are listed with the fix; warnings are kept with
the asset. Registered assets can replace placeholders and reference geometry in the proving ground.

## 9. First-kit checklist

1. Kerb HB2 (rigid) with LOD1 - connectors start/end.
2. Footway surface material (600 mm flags, world metres 1.2 m).
3. Asphalt material (world metres 4 m) with a separate road-paint trim.
4. Running rail profile (PROFILE curve) and rail_head / rail_side materials.
5. Concrete sleeper (instance) with LOD1/LOD2 - rail-seat connectors.
6. Ballast material.
7. One masonry viaduct span kit: arch ring, spandrel, pier, parapet, coping (brick 215 x 65 courses).
8. Canal wall section with coping (PROFILE curve) and towpath setts material.
9. Scale check in the proving ground: person 1.75 m, car 4.2 m, at eye height and vehicle camera.
10. Visual approval in the engine by you - the automated checks never approve artwork.

---

# Component sheets


# Roads

## Carriageway surface (`road.carriageway`)

**Family:** Roads  **Kind:** deformable_section  **Profile version:** 1

Asphalt running surface between the kerb faces. WorldBuilder sweeps it along the road centreline at the width of each road (presets or measured), with crossfall/camber; transitions between widths are generated, never stretched textures.

**Origin:** on the road centreline at finished surface level (crown). Axes: +Z up, +Y forward, +X across (metres).

![road.carriageway](img/road.carriageway.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| width | 6 m | no | 3 m - 12 m | `carriageway.preset.urban_two_way` | configurable_default / unverified |
| crossfall (fall from the crown to each channel) | 0.025 (1 in 40) | no | 0 - 0.05 (1 in 20) | `road.camber_crossfall` | configurable_default / unverified |
| surface_thickness (visible only at cut edges; artistic) | 100.0 mm | no | 40.0 mm - 300.0 mm | - | - |

**Cross-section** (open, X-Z metres): (-3, -0.075), (0, 0), (3, -0.075)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | road_end | road_end, junction_arm |
| `CONN_end` (y = the swept length) | [0, 1, 0] | [0, 1, 0] | road_end | road_end, junction_arm |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `asphalt` | running surface; markings are separate decals | world_metres | 4.0 m | 512 px/m |

* **Collision:** mesh - the swept surface itself (one collision surface per span, no overlaps)
* **LODs:** 50 % at 150 m
* **Permitted transformations:** WorldBuilder may adapt along x, y; mirror allowed.
* **Placement:** along_curve, aligned to curve, snaps to curve, connector
* **Works with:** `kerb.hb2`, `pavement.footway`, `marking.line`
* UVs are in world metres: changing the width never changes the asphalt scale.
* Presets 3.0/4.8/5.5/6.0/7.3 m are modelling defaults from the brief, not UK standards (see the register).


# Kerbs

## Half-battered kerb HB2 (125 x 255 x 915 mm) (`kerb.hb2`)

**Family:** Kerbs  **Kind:** rigid_module  **Profile version:** 1

Precast concrete kerb unit laid end to end along the road edge. Fixed size: narrowing a road never shrinks it; curves use short units or radius kerbs.

**Origin:** bottom of the battered face line at carriageway channel level: x = 0 is the kerb face at the channel, +X into the footway, z = 0 the carriageway surface; y from 0 to 0.915. Axes: +Z up, +Y forward, +X across (metres).

![kerb.hb2](img/kerb.hb2.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| width | 125.0 mm | yes | - | `kerb.hb2.width` | manufacturer / secondary_source |
| height | 255.0 mm | yes | - | `kerb.hb2.height` | manufacturer / secondary_source |
| length | 915.0 mm | yes | - | `kerb.hb2.length` | manufacturer / secondary_source |
| upstand (set by how deep the unit is bedded, not by scaling it) | 125.0 mm | no | 0.0 mm - 180.0 mm | `kerb.upstand` | configurable_default / unverified |

**Cross-section** (closed, X-Z metres): (0, -0.13), (0, 0.05), (0.025, 0.125), (0.125, 0.125), (0.125, -0.13)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | kerb_end | kerb_end |
| `CONN_end` | [0, 0.915, 0] | [0, 1, 0] | kerb_end | kerb_end |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `concrete` | precast concrete with a slight face texture; arrises worn | world_metres | 1.0 m | 1024 px/m |

* **Collision:** box - a box per unit is enough; the road surface carries wheel contact
* **LODs:** 50 % at 40 m, 20 % at 120 m
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror allowed.
* **Placement:** repeat, every 0.915 m, aligned to curve, snaps to road_edge, connector
* **Works with:** `road.carriageway`, `pavement.footway`
* The batter shape here is schematic: take the exact chamfer from the manufacturer's drawing.
* Dropped kerbs at crossings are a separate unit with a flush (<= 6 mm) upstand.


# Pavements

## Concrete paving flag 600 x 600 x 50 mm (`pavement.flag_600`)

**Family:** Pavements  **Kind:** instance  **Profile version:** 1

Individual flag for hero areas (broken, lifted or replaced flags); ordinary footways use the textured surface.

**Origin:** centre of the top face. Axes: +Z up, +Y forward, +X across (metres).

![pavement.flag_600](img/pavement.flag_600.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| size | 600.0 mm | yes | - | `flag.600x600.size` | manufacturer / secondary_source |
| thickness | 50.0 mm | yes | - | `flag.600x600.size` | manufacturer / secondary_source |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `concrete` | flag top and arrises | unique | - | 1024 px/m |

* **Collision:** none - the footway surface collides
* **LODs:** none needed
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror allowed.
* **Placement:** point, aligned to terrain, snaps to grid

## Footway surface (`pavement.footway`)

**Family:** Pavements  **Kind:** deformable_section  **Profile version:** 1

Pedestrian surface between the kerb back and the building line or verge. Width per side, per street.

**Origin:** on the kerb top back edge (x = 0, z = 0), +X away from the road. Axes: +Z up, +Y forward, +X across (metres).

![pavement.footway](img/pavement.footway.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| width (1.5 m absolute minimum in constrained places) | 2 m | no | 1.5 m - 6 m | `footway.width.normal` | verified_standard / secondary_source |
| crossfall (falls towards the road; artistic default) | 0.025 (1 in 40) | no | 0 - 0.04 (1 in 25) | - | - |

**Cross-section** (open, X-Z metres): (0, 0), (2, 0.05)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | footway_end | - |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | footway_end | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `paving` | 600 x 600 flags, setts or asphalt; joints in the texture | world_metres | 1.2 m | 512 px/m |

* **Collision:** mesh
* **LODs:** 50 % at 120 m
* **Permitted transformations:** WorldBuilder may adapt along x, y; mirror allowed.
* **Placement:** along_curve, aligned to curve, snaps to road_edge, curve
* **Works with:** `kerb.hb2`, `pavement.flag_600`
* A paving texture with 600 mm flags repeats every 1.2 m (two flags) at world-metre UVs.


# Road markings

## Road marking line segment (`marking.line`)

**Family:** Road markings  **Kind:** instance  **Profile version:** 1

Painted line laid as a thin decal strip along a road; widths, marks and gaps come from data/road_markings_uk.json (PROVISIONAL until checked against TSM Chapter 5).

**Origin:** centre of the line at its start, on the road surface. Axes: +Z up, +Y forward, +X across (metres).

![marking.line](img/marking.line.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| width | 100.0 mm | yes | - | `marking.table` | configurable_default / unverified |
| lift (height above the surface; artistic) | 4.0 mm | yes | - | - | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `paint` | thermoplastic paint with wear mask | trim | - | 512 px/m |

* **Collision:** none
* **LODs:** none needed
* **Permitted transformations:** WorldBuilder may adapt along y; mirror not allowed.
* **Placement:** along_curve, aligned to curve, snaps to curve


# Railway track

## Running rail 56E1 (cross-section) (`railway.rail_56e1`)

**Family:** Railway track  **Kind:** sweep  **Profile version:** 1

Continuous rail swept along each rail line of a track. WorldBuilder offsets each rail from the track centreline so the gauge (1.435 m between inner running faces) holds through curves.

**Origin:** centre of the rail foot at the sleeper top (rail seat); +X towards the field side. Axes: +Z up, +Y forward, +X across (metres).

![railway.rail_56e1](img/railway.rail_56e1.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| height | 158.8 mm | yes | - | `rail.56e1` | manufacturer / secondary_source |
| head_width | 69.8 mm | yes | - | `rail.56e1` | manufacturer / secondary_source |
| foot_width | 140.0 mm | yes | - | `rail.56e1` | manufacturer / secondary_source |
| web | 20.0 mm | yes | - | `rail.56e1` | manufacturer / secondary_source |
| gauge | 1.435 m | yes | - | `rail.gauge.standard` | verified_standard / secondary_source |
| inclination | 0.05 (1 in 20) | no | 0 - 0.05 (1 in 20) | `rail.inclination` | configurable_default / unverified |

**Cross-section** (closed, X-Z metres): (-0.07, 0), (0.07, 0), (0.07, 0.012), (0.01, 0.04), (0.01, 0.11875), (0.034925, 0.12875), (0.034925, 0.15875), (-0.034925, 0.15875), (-0.034925, 0.12875), (-0.01, 0.11875), (-0.01, 0.04), (-0.07, 0.012)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | rail_end | rail_end |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | rail_end | rail_end |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `rail_head` | polished running band | world_metres | 2.0 m | - |
| `rail_side` | rusted web and foot | world_metres | 2.0 m | - |

* **Collision:** none - track bed carries collision; trains follow the graph
* **LODs:** 50 % at 60 m, 15 % at 200 m
* **Permitted transformations:** WorldBuilder may adapt along y; mirror not allowed.
* **Placement:** along_curve, aligned to rail, snaps to rail_alignment
* **Works with:** `sleeper.concrete`, `sleeper.timber`, `ballast.profile`
* The section shape is a simplified outline built from the published height, head, web and foot widths; model the real head radii from the profile drawing.
* Rail centre offset from the track centreline = gauge/2 + head width/2 (measured 14 mm below the top in practice).

## Running rail 60E2 (cross-section) (`railway.rail_60e2`)

**Family:** Railway track  **Kind:** sweep  **Profile version:** 1

Continuous rail swept along each rail line of a track. WorldBuilder offsets each rail from the track centreline so the gauge (1.435 m between inner running faces) holds through curves.

**Origin:** centre of the rail foot at the sleeper top (rail seat); +X towards the field side. Axes: +Z up, +Y forward, +X across (metres).

![railway.rail_60e2](img/railway.rail_60e2.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| height | 172.0 mm | yes | - | `rail.60e2` | manufacturer / secondary_source |
| head_width | 72.0 mm | yes | - | `rail.60e2` | manufacturer / secondary_source |
| foot_width | 150.0 mm | yes | - | `rail.60e2` | manufacturer / secondary_source |
| web | 16.5 mm | yes | - | `rail.60e2` | manufacturer / secondary_source |
| gauge | 1.435 m | yes | - | `rail.gauge.standard` | verified_standard / secondary_source |
| inclination | 0.05 (1 in 20) | no | 0 - 0.05 (1 in 20) | `rail.inclination` | configurable_default / unverified |

**Cross-section** (closed, X-Z metres): (-0.075, 0), (0.075, 0), (0.075, 0.012), (0.00825, 0.04), (0.00825, 0.132), (0.036, 0.142), (0.036, 0.172), (-0.036, 0.172), (-0.036, 0.142), (-0.00825, 0.132), (-0.00825, 0.04), (-0.075, 0.012)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | rail_end | rail_end |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | rail_end | rail_end |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `rail_head` | polished running band | world_metres | 2.0 m | - |
| `rail_side` | rusted web and foot | world_metres | 2.0 m | - |

* **Collision:** none - track bed carries collision; trains follow the graph
* **LODs:** 50 % at 60 m, 15 % at 200 m
* **Permitted transformations:** WorldBuilder may adapt along y; mirror not allowed.
* **Placement:** along_curve, aligned to rail, snaps to rail_alignment
* **Works with:** `sleeper.concrete`, `sleeper.timber`, `ballast.profile`
* The section shape is a simplified outline built from the published height, head, web and foot widths; model the real head radii from the profile drawing.
* Rail centre offset from the track centreline = gauge/2 + head width/2 (measured 14 mm below the top in practice).


# Sleepers

## Concrete monoblock sleeper (G44-like) (`sleeper.concrete`)

**Family:** Sleepers  **Kind:** instance  **Profile version:** 1

Repeated along each track at the sleeper spacing and drawn with GPU instancing (one mesh, many transforms) - never thousands of separate meshes.

**Origin:** centre of the sleeper top surface (x across the track, y along it). Axes: +Z up, +Y forward, +X across (metres).

![sleeper.concrete](img/sleeper.concrete.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| length | 2.5 m | yes | - | `sleeper.concrete.size` | configurable_default / unverified |
| width | 285.0 mm | yes | - | `sleeper.concrete.size` | configurable_default / unverified |
| depth | 210.0 mm | yes | - | `sleeper.concrete.size` | configurable_default / unverified |
| spacing | 650.0 mm | no | 600.0 mm - 700.0 mm | `sleeper.spacing` | configurable_default / secondary_source |

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_rail_seat_left` | [-0.7535, 0, 0] | [0, 1, 0] | rail_seat | - |
| `CONN_rail_seat_right` (x = +/-(gauge/2 + head/2) for 60E2) | [0.7535, 0, 0] | [0, 1, 0] | rail_seat | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `concrete` | weathered concrete | unique | - | 512 px/m |
| `fastening` | clips and pads | trim | - | - |

* **Collision:** none
* **LODs:** 40 % at 40 m, 10 % at 120 m
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror not allowed.
* **Placement:** repeat, every 0.65 m, aligned to rail, snaps to rail_alignment
* Dimensions are configurable defaults not yet confirmed against Network Rail drawings (see the register).

## Timber sleeper (`sleeper.timber`)

**Family:** Sleepers  **Kind:** instance  **Profile version:** 1

Heritage/sidings track; same instancing as concrete sleepers.

**Origin:** centre of the sleeper top surface. Axes: +Z up, +Y forward, +X across (metres).

![sleeper.timber](img/sleeper.timber.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| length | 2.6 m | yes | - | `sleeper.timber.size` | configurable_default / unverified |
| width | 250.0 mm | yes | - | `sleeper.timber.size` | configurable_default / unverified |
| depth | 130.0 mm | yes | - | `sleeper.timber.size` | configurable_default / unverified |
| spacing | 700.0 mm | no | 600.0 mm - 800.0 mm | `sleeper.spacing` | configurable_default / secondary_source |

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_rail_seat_left` | [-0.7535, 0, 0] | [0, 1, 0] | rail_seat | - |
| `CONN_rail_seat_right` | [0.7535, 0, 0] | [0, 1, 0] | rail_seat | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `timber` | creosoted timber | unique | - | 512 px/m |

* **Collision:** none
* **LODs:** 40 % at 40 m
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror not allowed.
* **Placement:** repeat, every 0.7 m, aligned to rail, snaps to rail_alignment


# Ballast

## Ballast and track bed (single track) (`ballast.profile`)

**Family:** Ballast  **Kind:** sweep  **Profile version:** 1

Track bed swept along the track centreline; the sleepers sit in it with their tops at z = 0.

**Origin:** track centreline at sleeper top level. Axes: +Z up, +Y forward, +X across (metres).

![ballast.profile](img/ballast.profile.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| depth_below_sleeper | 300.0 mm | no | 200.0 mm - 400.0 mm | `ballast.depth_below_sleeper` | configurable_default / secondary_source |
| shoulder | 300.0 mm | no | 150.0 mm - 450.0 mm | `ballast.shoulder` | configurable_default / secondary_source |
| side_slope (horizontal per vertical; artistic) | 1.5 (1 in 0.6667) | no | 1 (1 in 1) - 2 (1 in 0.5) | - | - |

**Cross-section** (open, X-Z metres): (-2.315, -0.51), (-1.55, 0), (1.55, 0), (2.315, -0.51)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | trackbed_end | - |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | trackbed_end | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `ballast` | crushed stone with oil/dirt between the rails | world_metres | 2.0 m | 512 px/m |

* **Collision:** mesh
* **LODs:** 50 % at 150 m
* **Permitted transformations:** WorldBuilder may adapt along x, y; mirror allowed.
* **Placement:** along_curve, aligned to rail, snaps to rail_alignment
* Double track: two profiles at the track centre spacing, or one widened bed.


# Railway turnouts

## Turnout (left or right hand) (`turnout.parametric`)

**Family:** Railway turnouts  **Kind:** junction  **Profile version:** 1

Parameterised switch and crossing assembly: stock rails, switch rails, crossing (frog), check rails and long bearers, generated from the hand, crossing angle and gauge. Connects three track ends; the railway graph records the branch.

**Origin:** switch toe on the track centreline at rail-seat level; +Y towards the heel. Axes: +Z up, +Y forward, +X across (metres).

![turnout.parametric](img/turnout.parametric.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| crossing_angle (1 in N; options 1:8, 1:9.25, 1:15 (unverified designs)) | 0.1081 (1 in 9.25) | no | 0.06667 (1 in 15) - 0.125 (1 in 8) | `turnout.crossing_angle.1_in_9_25` | configurable_default / unverified |
| gauge | 1.435 m | yes | - | `rail.gauge.standard` | verified_standard / secondary_source |
| lead_length (computed from the angle and switch radius) | - | no | - | - | - |

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_toe` | [0, 0, 0] | [0, -1, 0] | rail_track_end | rail_track_end |
| `CONN_straight_heel` | [0, 1, 0] | [0, 1, 0] | rail_track_end | rail_track_end |
| `CONN_diverging_heel` (position and direction from the crossing angle) | [0, 1, 0] | [0, 1, 0] | rail_track_end | rail_track_end |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `rail_head` | as running rails | world_metres | 2.0 m | - |
| `rail_side` | as running rails | world_metres | 2.0 m | - |
| `bearer` | long concrete bearers | unique | - | - |

* **Collision:** none
* **LODs:** 50 % at 80 m
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror allowed.
* **Placement:** parametric, aligned to rail, snaps to connector, rail_alignment


# Brick viaducts

## Brick arch viaduct span (`viaduct.masonry_span`)

**Family:** Brick viaducts  **Kind:** assembly  **Profile version:** 1

One span of a masonry viaduct: arch ring, barrel, spandrel walls, pier, parapet. WorldBuilder builds spans under a railway or road alignment; span, rise, pier width and height vary per span while bricks keep their size (world-metre UVs, brick courses never stretched).

**Origin:** deck centreline at rail/road level above the span start (pier centre); +Y along the alignment. Axes: +Z up, +Y forward, +X across (metres).

![viaduct.masonry_span](img/viaduct.masonry_span.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| span (30 ft historical average (MSJ&AR), not a universal dimension) | 9.144 m | no | 3 m - 25 m | `viaduct.msjar.arch_span` | historical / unverified |
| rise (artistic default) | 3 m | no | 1 m - 12 m | - | - |
| deck_width | 8.534 m | no | 4 m - 20 m | `viaduct.msjar.width` | historical / unverified |
| pier_width (artistic default) | 2 m | no | 1 m - 4 m | - | - |
| parapet_height | 1.1 m | no | 900.0 mm - 1.5 m | `railing.height` | configurable_default / unverified |
| brick (215 x 102.5 x 65 mm, 10 mm joints) | 215.0 mm | yes | - | `brick.work_size` | verified_standard / secondary_source |

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_span_start` | [0, 0, 0] | [0, -1, 0] | deck_end | deck_end, abutment |
| `CONN_span_end` | [0, 9.144, 0] | [0, 1, 0] | deck_end | deck_end, abutment |
| `CONN_pier_base` (z from the terrain under the pier) | [0, 0, -9.0] | [0, 1, 0] | foundation | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `brick` | common brick with soot/efflorescence variation | world_metres | 0.9 m | 1024 px/m |
| `stone_trim` | copings, string courses, impost blocks | trim | - | - |
| `brick_arch` | arch ring headers | world_metres | 0.9 m | - |

* **Collision:** mesh
* **LODs:** 50 % at 150 m, 20 % at 500 m
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror allowed.
* **Placement:** parametric, aligned to deck, snaps to connector, rail_alignment, terrain
* Pier positions are per span: exclusion zones keep piers out of roads, paths and water.
* Never derive the deck level from the DSM alone; it is reference only.


# Steel bridges

## Steel girder or lattice span (`steel_bridge.girder_span`)

**Family:** Steel bridges  **Kind:** assembly  **Profile version:** 1

Plate or lattice girder span on steel columns or masonry abutments (Castlefield steel viaduct type: steel columns tied by lattice girders).

**Origin:** deck centreline at rail level above the span start. Axes: +Z up, +Y forward, +X across (metres).

![steel_bridge.girder_span](img/steel_bridge.girder_span.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| span (330 m / 8 spans ~ 41 m average for the Castlefield steel viaduct) | 41 m | no | 8 m - 80 m | `viaduct.castlefield_steel.length` | historical / secondary_source |
| girder_depth (artistic default) | 3 m | no | 800.0 mm - 8 m | - | - |
| deck_width | 8 m | no | 4 m - 20 m | - | - |
| height | 17 m | no | 3 m - 40 m | `viaduct.castlefield_steel.height` | historical / secondary_source |

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_span_start` | [0, 0, 0] | [0, -1, 0] | deck_end | deck_end, abutment |
| `CONN_span_end` | [0, 41.0, 0] | [0, 1, 0] | deck_end | deck_end, abutment |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `steel` | painted/rusted riveted steel | trim | - | - |
| `deck` | deck plates or ballast trough | world_metres | 2.0 m | - |

* **Collision:** mesh
* **LODs:** 50 % at 150 m
* **Permitted transformations:** WorldBuilder may adapt along y; mirror allowed.
* **Placement:** parametric, aligned to deck, snaps to connector, rail_alignment
* Lattice members are rigid repeated modules along the girder (not stretched).


# Concrete bridges

## Concrete road bridge deck (`concrete_bridge.deck`)

**Family:** Concrete bridges  **Kind:** assembly  **Profile version:** 1

Modern road bridge: deck slab, barriers, piers and abutments under a road alignment.

**Origin:** road centreline at finished surface level above the span start. Axes: +Z up, +Y forward, +X across (metres).

![concrete_bridge.deck](img/concrete_bridge.deck.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| span | 20 m | no | 5 m - 60 m | - | - |
| deck_depth (artistic) | 1.2 m | no | 500.0 mm - 3 m | - | - |
| barrier_height | 1.1 m | no | 800.0 mm - 1.5 m | `railing.height` | configurable_default / unverified |

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_span_start` | [0, 0, 0] | [0, -1, 0] | deck_end | deck_end, abutment, road_end |
| `CONN_span_end` | [0, 20.0, 0] | [0, 1, 0] | deck_end | deck_end, abutment, road_end |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `concrete` | fair-faced concrete with staining | world_metres | 2.0 m | - |
| `barrier` | steel or concrete barrier | trim | - | - |

* **Collision:** mesh
* **LODs:** 50 % at 150 m
* **Permitted transformations:** WorldBuilder may adapt along y; mirror allowed.
* **Placement:** parametric, aligned to deck, snaps to connector, curve


# Canal walls

## Canal retaining wall with coping (`canal.wall`)

**Family:** Canal walls  **Kind:** sweep  **Profile version:** 1

Wall along a canal bank curve from the authored bed to the coping; terrain is cut and graded against its back face (no LiDAR triangles through the wall).

**Origin:** top of the water-side face under the coping (x = 0 water face, +X into the bank, z = 0 coping underside). Axes: +Z up, +Y forward, +X across (metres).

![canal.wall](img/canal.wall.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| height (from the authored canal bed) | 2.5 m | no | 800.0 mm - 6 m | - | - |
| thickness (artistic) | 450.0 mm | no | 300.0 mm - 1 m | - | - |
| batter (horizontal per vertical; artistic) | 0.1 (1 in 10) | no | 0 - 0.2 (1 in 5) | - | - |
| coping | 550.0 mm | yes | - | `canal.coping.size` | artistic / unverified |

**Cross-section** (open, X-Z metres): (-0.25, -2.5), (0, 0), (-0.05, 0), (-0.05, 0.15), (0.5, 0.15), (0.5, 0), (0.45, 0), (0.45, -2.5)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | wall_end | wall_end, lock |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | wall_end | wall_end, lock |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `brick` | engineering brick with water staining and moss | world_metres | 0.9 m | - |
| `stone` | coping stones | world_metres | 1.0 m | - |

* **Collision:** mesh
* **LODs:** 50 % at 120 m
* **Permitted transformations:** WorldBuilder may adapt along y, z; mirror allowed.
* **Placement:** along_curve, aligned to curve, snaps to curve, terrain
* **Works with:** `canal.towpath`
* Water level is separate from terrain height; the bed below the water is estimated or authored.


# Towpaths

## Towpath (`canal.towpath`)

**Family:** Towpaths  **Kind:** deformable_section  **Profile version:** 1

Path along the canal behind the coping; setts, cobbles or gravel.

**Origin:** back edge of the coping at its top (x = 0), +X away from the water. Axes: +Z up, +Y forward, +X across (metres).

![canal.towpath](img/canal.towpath.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| width | 2 m | no | 1.2 m - 3.5 m | `canal.towpath.width` | configurable_default / unverified |
| crossfall (falls towards the water; artistic) | 0.02 (1 in 50) | no | 0 - 0.04 (1 in 25) | - | - |

**Cross-section** (open, X-Z metres): (0, 0), (2, 0.04)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | path_end | - |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | path_end | - |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `setts` | granite setts with dirt in joints | world_metres | 1.0 m | - |

* **Collision:** mesh
* **LODs:** 50 % at 120 m
* **Permitted transformations:** WorldBuilder may adapt along x, y; mirror allowed.
* **Placement:** along_curve, aligned to curve, snaps to curve, connector


# Retaining walls

## Retaining wall (brick or stone) (`retaining_wall.gravity`)

**Family:** Retaining walls  **Kind:** sweep  **Profile version:** 1

Retains a level change beside roads, railways or buildings; the high side is graded to its top.

**Origin:** top of the exposed face (x = 0), +X into the retained ground. Axes: +Z up, +Y forward, +X across (metres).

![retaining_wall.gravity](img/retaining_wall.gravity.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| height | 2 m | no | 500.0 mm - 8 m | - | - |
| thickness (artistic) | 500.0 mm | no | 250.0 mm - 1.5 m | - | - |
| coping (spans the 0.5 m wall with 25 mm overhangs) | 550.0 mm | yes | - | `canal.coping.size` | artistic / unverified |

**Cross-section** (open, X-Z metres): (0, -2), (0, 0), (-0.025, 0), (-0.025, 0.15), (0.525, 0.15), (0.525, 0), (0.5, 0), (0.5, -2)

| Connector | Position | Forward | Type | Joins |
|---|---|---|---|---|
| `CONN_start` | [0, 0, 0] | [0, -1, 0] | wall_end | wall_end |
| `CONN_end` | [0, 1, 0] | [0, 1, 0] | wall_end | wall_end |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `brick` | brick or stone facing | world_metres | 0.9 m | - |
| `stone` | coping | world_metres | 1.0 m | - |

* **Collision:** mesh
* **LODs:** 50 % at 120 m
* **Permitted transformations:** WorldBuilder may adapt along y, z; mirror allowed.
* **Placement:** along_curve, aligned to curve, snaps to curve, terrain


# Scale references

## Scale reference: car (`scale.car`)

**Family:** Scale references  **Kind:** rigid_module  **Profile version:** 1

4.2 m hatchback block for road width and clearance checks; never published.

**Origin:** centre of the footprint on the ground; +Y forward. Axes: +Z up, +Y forward, +X across (metres).

![scale.car](img/scale.car.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| size | 4.2 m | yes | - | `scale.car.size` | artistic / unverified |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `reference` | flat colour | unique | - | - |

* **Collision:** none
* **LODs:** none needed
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror allowed.
* **Placement:** point, aligned to terrain, snaps to terrain, road_edge

## Scale reference: person (`scale.humanoid`)

**Family:** Scale references  **Kind:** rigid_module  **Profile version:** 1

1.75 m figure placed in templates and the proving ground to judge scale; never published.

**Origin:** between the feet on the ground. Axes: +Z up, +Y forward, +X across (metres).

![scale.humanoid](img/scale.humanoid.svg)

| Dimension | Value | Fixed | Range | Register | Category / status |
|---|---|---|---|---|---|
| height | 1.75 m | yes | - | `scale.humanoid.height` | artistic / unverified |

| Material slot | Purpose | UVs | Repeat | Texel density |
|---|---|---|---|---|
| `reference` | flat grey | unique | - | - |

* **Collision:** none
* **LODs:** none needed
* **Permitted transformations:** WorldBuilder may adapt along none (fixed size); mirror allowed.
* **Placement:** point, aligned to terrain, snaps to terrain
