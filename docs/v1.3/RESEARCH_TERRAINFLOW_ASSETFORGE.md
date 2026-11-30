# Research notes: TerrainFlow V1.8.1, AssetForge V0.2.5, LAG Asset Browser 1.7 (V1.3)

The user supplied three Blender add-on packages as **research material only** (2026-11-30). They are separate
projects: **nothing from them is copied into this repository, and they are not modified or depended on.**
WorldBuilder may adopt architectural ideas. Licence position (checked from the packages themselves):

| Package | Licence found | Consequence |
|---|---|---|
| TerrainFlow 1.8.1 | none chosen (`OPEN_SOURCE_READINESS.md`: "Choose a specific code licence … only with the rights holder's approval") | ideas only; no code reuse |
| AssetForge 0.2.5 | none in the package | ideas only |
| LAG Asset Browser 1.7.0 | GPL-3.0-or-later (`License.txt`) | ideas only; copying code would impose GPL on WorldBuilder |

## Transferable ideas (with where V1.3 uses them)

### Roads (TerrainFlow `road_math.py`, `road_network.py`, `road_junctions.py`, `connected_geometry.py`)
1. **The editable route is the source of truth; everything else is derived and rebuildable** (cites Unreal
   Landscape Splines and CityEngine graphs). Source curves are never edited by the solver; endpoint snaps,
   junction levelling and trimming work on *copies*. → V1.3 road network: source curves untouched, derived
   alignment stored separately, repair tools are explicit user actions.
2. **One network pass over all roads**: junctions are found by segment intersection plus "T endpoint within
   snap distance of another segment", with a spatial hash (cell = max(8, 2.5 × width)); near-duplicate hits are
   merged; grade separation (|Δz| > threshold) means *not* a junction (a bridge/underpass). → V1.3
   `services/road_network.py` junction discovery.
3. **Trimmed spans**: every road is split into spans between junction stations; each junction trims its arms by a
   radius and *all layers* (carriageway, markings, footways) consume the same span decisions so ends match.
   Close junctions (radius overlap) are reported, and spans clamp to 47 % of the gap so they never invert.
4. **Junction deck levelling**: approaches are eased into a common junction elevation with a smoothstep taper
   over ≥ 3 road widths; overlapping tapers are *blended* (max weight), not summed.
5. **Fail closed, never silently**: ear-clipping triangulation validates simple polygons and area conservation
   and returns "no patch" instead of a bad mesh; the caller then keeps a fallback. Connected-surface build
   checks that terrain + road partitions conserve the total XY area. → V1.3 transactional junction rebuild.
6. **Validation that leads to a fix**: tight-turn detection by circumradius vs. half width; earthworks check
   samples centre *and both edges* against the original terrain with max cut/fill limits and offers a
   "fit within limits" vertical shift rather than raising limits.
7. **Vertical profile**: smooth the sampled ground profile with a Gaussian (σ ≈ smooth_m / 2.5) then enforce a
   maximum grade by forward/backward clamping passes. → V1.3 vertical profile repair.
8. **Terrain grading from roads is non-cumulative and derived from a stored base**: each terrain sample takes
   the *strongest* corridor influence (nearest line breaks ties), so X/T junctions never dig double. Rebuild
   is exact because the original heights are kept. → V1.3 road-driven terrain reconstruction.
9. **Shared cut boundary**: terrain and road foundation are split along the same interpolated isoline so the
   two meshes share boundary vertices exactly (no skirts, no cracks).

### Terrain materials (TerrainFlow `terrain_math.py`)
- Slope/height/aspect driven weights with low-frequency deterministic noise (reproducible after tiling); manual
  paint mixes with — rather than replaces — procedural weights; organic paint still exposes rock on steep slopes.
  → V1.3 four-layer terrain weights (grass/soil/gravel/rock) with manual overrides.

### Asset handling (AssetForge, LAG)
- AssetForge: bounded, cancellable batch jobs; preflight resource checks with clear user messages; staged
  extraction into a temporary file, validated, then committed; contextual "Browse / Prepare / Check / Use" flow;
  versioned JSON metadata on Blender objects. → V1.3 Prepare Imported Asset: stage → validate → commit, never
  overwrite the source.
- LAG: when localising library assets, mark each local datablock with its source (library path + name, or
  Blender's `LibraryWeakReference`) so repeated imports **reuse** one local material instead of creating
  `.001` duplicates. → V1.3 material management: shared material identity, no duplicates on repeated import.

## What V1.3 does *not* take
GTA/YMAP/Sollumz export paths, private asset catalogues, the 12-stage UI, the Blender Lab MCP agent API, and
any code. TerrainFlow's own limits (no bridges/tunnels, no closed loops, single grid ≤ 513²) are noted as
things WorldBuilder must handle differently (multi-tile terrain, grade separation).
