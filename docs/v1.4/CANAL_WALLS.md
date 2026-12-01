# Canal walls and terrain integration (WorldBuilder V1.4)

**To build:**

1. Draw a curve along the bank at the level of the coping's underside. This is the top of the brickwork, and the
   curve's height is used.
2. Make that curve the active object, then also select the terrain mesh or meshes.
3. Choose **WorldBuilder › Project › Infrastructure › Structures › Canal Wall From Curve**.

## Settings

| Setting | Meaning | Default |
| --- | --- | --- |
| Water side | Which side of the curve's direction of travel the water is on | left |
| Water level (z) | The water surface | 0 |
| Bed below water | Canal depth. LiDAR cannot see the bed, so this is an estimate or an authored value (artistic default) | 1.5 m |
| Wall thickness, batter | The body of the wall. The water face leans into the water by the batter | 0.45 m, 0.1 |
| Towpath width | The towpath runs behind the coping, 5 cm below the coping top | 2 m |
| Blend | Distance over which the grading fades back to the surveyed ground (behind the towpath, beyond the far edge of the water, and past both ends of the wall) | 3 m |
| Water width from wall | How far the water zone reaches. Use the far bank, or the centreline when the far bank has its own wall | 8 m |
| Water surface | Adds or updates a water body over the water zone, at the water level and with the bed depth. Two walls facing each other across one canal share one water body, from face to face | on |

The wall's dimensions (thickness, coping 0.55 × 0.15 m, towpath width) are configurable defaults. They are listed
in the dimension register with their status (`docs/v1.4/DIMENSION_REGISTER.md`). They are not verified
standards.

## What it builds

All parts are in the wall's structure collection and keep stable IDs across rebuilds.

- **The wall.** A battered brick water face, the back face, the base, and a sandstone coping that overhangs both
  faces. Brick UVs are in world metres (0.9 m per repeat), so the bricks never stretch.
- **The towpath.** A setts surface (cobble library material) behind the coping.
- **The water body** (optional), a `WATER` feature that can be swum in.
  - **One wall:** its outline runs from the wall's water face out to the water width.
  - **Two facing walls:** when a wall faces another canal wall across one canal, the two share **one** water
    body, from face to face, with no join at the centreline. The walls must be on each other's water side,
    roughly parallel, within both water widths, and at the same water level.
  - **Rebuilding:** rebuilding either wall updates the shared body in place. If one of the walls is deleted (or
    no longer faces the other), the next rebuild gives the remaining wall its own body again.

## How the terrain is integrated

The terrain is cut, not just snapped:

1. **Cuts.** The terrain mesh is cut exactly along every zone edge:
   - the far edge of the blend band beyond the water;
   - the far edge of the water zone;
   - the water face;
   - the back face;
   - the end of the towpath;
   - the end of the blend;
   - both ends of the wall.

   As a result, no terrain triangle spans the wall. A cut only affects faces the segment actually crosses, and
   vertices within 0.1 mm of a cut count as on it, so repeating a cut adds nothing. Faces with more than four
   sides left by the cuts are triangulated.
2. **Zones.** Every vertex is graded by its zone:

   | Zone | Height |
   | --- | --- |
   | water | the authored bed |
   | under (wall footprint) | the bed, hidden inside the wall |
   | towpath | 5 cm under the towpath surface |
   | blend bands | smoothstep back to the surveyed height |
   | outside | the surveyed height |

   Vertices within 1 mm of a cut line (float32 mesh coordinates) belong to the inner zone.
3. **Surveyed heights are kept.** The original height of every vertex is stored in the `bobbin_surveyed_z` mesh
   attribute. Grading always starts from it, so re-running the tool never compounds.
4. **Several walls on one terrain.** The terrain records every wall that graded it (`bobbin_graded_walls`). Each
   build re-grades every vertex against all of them, and the result does not depend on the order the walls were
   built in:
   - a water, footprint or towpath zone wins over blend bands;
   - otherwise the lowest blend wins.

   So walls on both banks of one canal do not undo each other. If you delete a wall's curve, the next build or
   rebuild of any other wall on that terrain restores the surveyed ground behind the deleted wall.

## Diagnostics

The tool counts terrain triangles that still rise through the wall footprint or above the bed in the water zone.
It checks vertices, edge midpoints and centroids. If any remain, it reports a warning with the count.

## Evidence

All of the following were run on Linux. Direct3D has not been run.

- **Unit tests:** `tests/test_walls.py`.
- **Blender 5.3:** `tests/blender_canal_wall.py`, run against LiDAR-like terrain with a curved 12 m canal and a
  wall on each bank:
  - before grading, 1228 triangles rise through the planned walls or the water zone;
  - after grading, none do, and no terrain edge crosses either wall's face lines;
  - the whole canal is at the bed;
  - the far-side band slopes, with no edge steeper than 45°;
  - re-grading changes nothing and adds no vertices;
  - removing one wall restores the survey behind it;
  - both water bodies publish.
- **Vulkan (lavapipe):** `docs/evidence/v1.4/canal_wall_towpath_lavapipe.png` and
  `docs/evidence/v1.4/canal_wall_water_lavapipe.png`.

## Known limitations

- **Faint line on the water at grazing angles.** In the low oblique lavapipe render, a faint straight line
  shows on the water.
  - It is not a join between water bodies: it was there with two bodies and is still there with one, and the
    top-down view shows uniform water.
  - It appears to be a reflection artefact of the software renderer. Check it on a real GPU (`WINDOWS_PLAN.md`
    § 4).
- **Locks, basins and bridges** (bridge-over-canal) are not generated. Model them as registered infrastructure
  assets (see the handbook).
- **Bed depth.** The bed depth is a single value per wall. LiDAR does not measure it.
