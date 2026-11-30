# WorldBuilder V1.2 — install, set up and author a world in Blender

WorldBuilder is the Blender extension that authors Bobbin Mill worlds. Blender is the editor and the
source of truth: what you model, place and mark in Blender is what the engine runs. The engine never builds
permanent world geometry itself. V1.2 adds a **Blender-first** workflow: start a blank world, model it,
publish it, and play it, with no geographic data, terminal commands or engine rebuilds.

Tested: Blender **4.5.17 LTS** on Linux x64, in background mode (`tests/blender_worldbuilder.py` 16/16,
`tests/blender_devworld.py` 16/16 including the real runtime, `tests/blender_publish_play.py` 4/4). **Not yet tested:** Windows Blender, Blender 5.x
with this V1.2 build, and looking at the panels in an interactive Blender window.

## 1. Install (once)

1. Build or download `WorldBuilder_V1.2.zip` (from source: `python scripts/package_worldbuilder.py --blender <blender.exe>`;
   it lands in `dist/`).
2. Blender > Edit > Preferences > Get Extensions > the drop-down (top right) > **Install from Disk…** >
   choose the ZIP. Enable **Bobbin Mill WorldBuilder**.
3. In the extension's preferences set **Engine location** to the Bobbin Mill folder (the folder with
   `tools/assetc/revision.py`, `assets/` and the built engine). The native asset tools must be built
   (`./scripts/build_runtime.ps1` builds them into `build/tools`).
4. GIS Python is only needed for importing real geographic chunks (Castlefield-style); ignore it for
   Blender-authored worlds.

## 2. Start a world

3D Viewport > Sidebar (N) > **WorldBuilder** > **Author**:

* **New World Project** — pick an empty folder. It creates `world.json`, `source/` and `store/` and makes it
  this scene's world project. It refuses a folder that already holds files or a world.
* **Create Dev Test World** (optional) — builds the reference test scene described in
  `docs/v1.2/DEV_TEST_WORLD.md` so you can see every feature working before modelling your own.

Save the `.blend` next to the world folder; the scene remembers its world project.

## 3. Model the world

Everything is normal Blender modelling. Units: metres. Axes: **+X east, +Y north, +Z up**.

| You want | Do this in Blender |
|---|---|
| Terrain, roads, pavements, kerbs, bridges, buildings, props | Model meshes. Each object is a *placement*; objects sharing one mesh share one *asset*. Select them and **Identity > Assign Missing IDs**. Apply non-uniform scale (Ctrl+A) |
| Collision | Per mesh (Assets panel): mesh (exact, for terrain/roads/buildings), convex, box (cheap, for props/steps), none |
| Materials | **Assign Library Material** (brick, asphalt, pavement, grass, concrete, slate, glass, wood, metal, stone, …) or a Principled BSDF with image textures (base colour, roughness/metallic or packed ORM, normal map) |
| Water you can swim in | Model a **flat** sheet (plane or any flat mesh, one piece, no holes) at the water surface height, select it, **Water Body**, set **Depth**. The outline and Z are the water surface |
| Places a swimmer climbs out | Select the water body, put the 3D cursor on the bank, **Water Exit** |
| Player start | **Spawn** at the 3D cursor; its green +Y arrow is the facing direction |
| A drivable car | **Vehicle** at the 3D cursor; +Y arrow = the car's heading. *Definition* = `hatchback` (from the engine's `data/vehicles/`) or any vehicle JSON file (copied into `source/vehicles/` on publish) |
| A motorbike / bicycle | **Vehicle** with *Definition* = `motorbike` or `bicycle`: two wheels, leans into turns, held upright when stopped, no reverse gear (the bicycle tops out near 25 km/h) |
| LODs, shadows, always-resident | Assets panel per mesh |
| Interiors with portals and doors | Interiors panel (unchanged from V1, see `docs/WORLDBUILDER_V1.md`) |

### Real-world data: one step (Real-World Block From OSM)

1. On openstreetmap.org, zoom to your block (Great Britain), **Export** → save the `.osm` file.
2. **Author > New World Project** (an empty folder; leave the origin at 0).
3. **Author > Real-World Block From OSM** → pick the file. WorldBuilder sets the world origin to the block's
   National Grid centre, makes a flat grass terrain covering it (or uses the terrain mesh you selected),
   imports the buildings and roads, builds every road with its junctions, conforms the terrain, puts a
   spawn on a pavement near the centre and parks a car by the kerb.
   Buildings get storeys (from `building:levels` or 3 m each), window bays with recessed glass, a door on
   the longest wall and a roof from `roof:shape` (gabled / hipped on rectangles, pyramidal on convex
   footprints, otherwise flat). The facade follows the tags: shops/cafés/pubs get a glazed shopfront, offices
   (4+ levels) more glass, warehouses/industrial wide high windows, churches/schools tall windows; walls
   use `building:material` when tagged, otherwise brick/sandstone/render varied per building.
   Choose *Plain blocks* (F9) for fewer faces. Example:
   `docs/evidence/v1.2/osm-block-procedural-buildings-vulkan-lavapipe.jpg`.
4. **Publish & Play**. Then improve it: model the real buildings over the blocks, add props, water, vehicles.

Only Great Britain is supported (the world frame is the British National Grid); other areas are refused.
OSM has no ground heights: the terrain is flat until you sculpt it or use a heightmap.

### Real-world data step by step: Import OSM

1. On openstreetmap.org, zoom to your block, **Export** → save the `.osm` file (keep it small: one or a few
   streets).
2. Create the world with **New World Project** and give it the British National Grid origin of your block
   (easting/northing, e.g. from the OS grid reference) so coordinates stay small.
3. Select your terrain mesh (optional - buildings and roads are then placed on it), **Import OSM**. You get
   one editable building per footprint (`height`, or `building:levels` x 3 m, or 9 m; storeys, windows,
   door and roof as above; brick, glass, wood, slate/concrete) and one curve per road (width from the tags or
   the road class).
4. Select the road curves → **Roads From Curves** (sharp OSM corners are rounded to the road's radius) →
   select the terrain → **Conform Terrain**. Then model the real buildings over the blocks.

Accuracy: WGS84 → National Grid uses the OS Helmert transformation (about 5 m; verified against pyproj to
2 cm on 20 points); align by eye against aerial reference if needed. Licence: OSM data is (c) OpenStreetMap
contributors, ODbL 1.0 — the import is recorded in `source/osm_provenance.json`, and a released game must
credit OpenStreetMap contributors. Example: `docs/evidence/v1.2/osm-import-block-vulkan-lavapipe.png`
(synthetic test data).

### Roads and terrain

1. Draw a curve (Add > Curve > Bezier, or a poly curve) along the road's centre line, at the road height
   (give the points Z for gradients).
2. **Author > Road From Curve** builds editable meshes: a crowned carriageway (default 7.3 m, 2.5 %
   crossfall), kerbs (0.125 m) and pavements (2 m), with UVs, asphalt/pavement library materials and mesh
   collision. Adjust the cross-section in the operator panel (F9). It refuses gradients over 20 % and bends
   tighter than the road's half width, and warns above 10 % or under 15 m radius.
3. Select the terrain mesh, **Conform Terrain**: coarse terrain beside the roads is first subdivided to about
   1 m (*Refine near roads*, F9), then the ground under every road, pavement and junction is set inside the
   0.3 m road slab (each road with its own width), and cut/fill embankments (1:2 by default) blend back to
   the original ground from the back of the pavement. Ctrl+Z undoes. Example (software Vulkan):
   `docs/evidence/v1.2/osm-junction-kerb-returns-vulkan-lavapipe.jpg`; with traffic:
   `docs/evidence/v1.2/osm-block-traffic-vulkan-lavapipe.jpg`; with street furniture:
   `docs/evidence/v1.2/osm-block-street-furniture-traffic-vulkan-lavapipe.jpg`; before the V1.2 fix the ground showed
   through wide roads and kerb returns (`osm-junction-before-conform-fix-vulkan-lavapipe.jpg`).
   *Street lamps and trees* (on by default): lamp posts 0.5 m behind both kerbs every 30 m (staggered, arm
   over the road) and trees in the verge every 15 m, kept clear of junctions and buildings. They are four
   shared meshes (one asset each), so thousands cost little; posts and trunks collide, arms and crowns do
   not. Move or delete any of them by hand: a moved one is kept on regeneration.
4. Move the curve and run **Road From Curve** again: road meshes you have not edited update in place (same
   IDs, so the publish is a small delta); a road mesh you edited by hand is kept and the new part is added
   beside it — your edits are never overwritten.

The engine never moves your terrain or roads: what you see in Blender is what is published. Rendered result
(software Vulkan in the cloud container): `docs/evidence/v1.2/road-from-curve-conformed-terrain-vulkan-lavapipe.png`.

## 3a. Your own vehicle (template)

1. Put the 3D cursor where the car should park and click **Author > Vehicle Template**. You get a correctly
   scaled hatchback: a `vehicle template` empty (its green +Y arrow is the car's forward direction; its origin
   is the ground under the car), a placeholder body, four wheels, a driver seat, two exits and a centre of mass.
2. Import or model your car body (Meshy, Sketchfab, photogrammetry or your own; check the licence). Join it
   into one mesh (Ctrl+J). Select it, then shift-select the template so it is active, **Set As Body**. With
   *Fit to template* it is scaled to the template's length (handles centimetre-scale imports) and set on the
   template's ground clearance; move/scale it afterwards if needed.
3. Select one wheel mesh (modelled as a **left** wheel, axle left-right), shift-select the template,
   **Set As Wheels**. It is copied to all four wheel positions (rotated for the right side) and scaled to the
   template tyre size. Move the wheels to your body's wheel arches; the wheel centre is measured from the
   geometry, so the object origin does not matter.
4. Move **driver seat** (hip point), **exit** markers (on the ground beside the doors) and **centre of mass**
   if needed. Choose *Drive* (FWD/RWD/AWD) on the template.
5. Publish. WorldBuilder fits the definition from the parts: wheel order and pairs, steering (front axle),
   handbrake (rear axle), tyre radius/width from the wheel mesh, collision box from the body, seat, exits,
   centre of mass. Mass, engine, gearbox, brakes and suspension tuning come from *Dynamics from* (default
   `hatchback`; point it at your own JSON to tune). Problems are listed and nothing is published: e.g. a seat
   outside the body, an exit under the car, wheels that do not pair left/right, a two-wheeler (bike controller
   wheels in centimetres.
6. With the engine running, every republish rebuilds the car in place (you keep driving).

## 4. Publish and play

**Author > Publish & Play** (or Publish > Publish & Play) is the one-button way: it publishes everything
that changed and then starts Bobbin Mill on the world. If the engine is already running, the running engine
loads the new revision by itself (no second engine). If the publish finds problems, nothing is published and
nothing starts; the problems are listed. With nothing changed it just starts the engine.

**Publish > Publish All** (or Publish Collection). WorldBuilder validates first and lists every problem
(missing IDs, copied placements, non-uniform scale, missing materials, a water sheet that is not flat or has
holes, a vehicle definition the engine would reject), and **nothing is published** while any problem remains.
Then it exports changed meshes, compiles them in the background (progress bar, Cancel) and activates a new
revision. Unchanged scenes publish nothing; after the first publish only changes are sent (moving a car
sends one vehicle operation, changing a pond's depth sends one water operation).

**World > Launch Engine** starts Bobbin Mill on the world. While it runs, every publish appears in the game
without restarting (the engine validates the new revision completely before swapping; a bad revision is
rejected and the previous one stays). The World panel shows the engine's acknowledgement: *active* or
*rejected* with the reason.

**Revisions > Roll back** returns to any earlier revision.

### Night

At dusk the street lamps' lanterns and about a third of the windows of imported buildings light up
(emissive library materials `lamp_glow` and `window_lit`; use them on your own meshes too). Anything using
`lamp_glow` also lights its surroundings (the 32 lamps nearest the camera, unshadowed). Example:
`docs/evidence/v1.2/osm-block-night-street-lights-vulkan-lavapipe.jpg`. Cars drive with headlights at night
(`osm-block-night-headlights-vulkan-lavapipe.jpg`).

### Traffic

Roads built with **Road From Curve** (and Real-World Block From OSM) are published as road features, and
the engine drives AI cars along their lanes (left-hand traffic, speed from the road class, slowing for
bends, junctions and the car ahead, giving way from minor roads at junctions - where WorldBuilder paints the
give-way lines - and overtaking parked cars when the other lane is clear). The number of cars is the extension preference **Traffic cars**
(default 10; 0 = none), passed to the engine by Launch Engine / Publish & Play (`--traffic N` on the
command line). Roads narrower than 5 m carry no two-way traffic; footways never do. You can take an AI car
with E like any other. Not yet: traffic lights, lane changes, parked-car parking.

**Pedestrians** walk the pavements of the same roads (and footpaths): the extension preference
**Pedestrians** (default 12; `--pedestrians N`). They wait for you and for cars in their way, and cars stop
for people in their path. They use the simple placeholder figure in varied clothes for now.

## 5. In the game

WASD move, Shift run, Space jump, E enter/exit vehicle, **R put an overturned car back on its wheels**,
F1 diagnostics, F2 free camera, F5/F9 quick save/load. Driving into deep water floods the engine; press E to
get out and swim.

## Known limitations (V1.2)

* Vehicles are entered by walking to the driver's door of the nearest one (E). There is no traffic AI yet.
* Junctions: where roads cross or meet (T), each road stops at a junction circle (sized from the crossing
  angle, so acute crossings get room too) and the junction is rebuilt automatically: an asphalt patch out to
  curved kerb returns (6 m corner radius by default), kerbed corner pavements, and UK-style give-way lines
  across the minor road(s) (the widest road passing through has priority). Hand-edited junction pieces are
  kept. Not generated yet: pedestrian crossings, dropped kerbs, traffic islands, roundabouts, lane arrows.
  Retaining walls, bridges and tunnels from curves are not generated (model them; the dev test world shows a
  bridge built by hand).
* Vehicle parts are rigid (body + spinning/steering wheels). Doors and steering-wheel parts are not
  implemented yet (give your own lamp meshes the `lamp_glow` material to light them at night). Motorbikes and
  bicycles use Jolt's motorcycle controller; the rider uses the seated pose (no pedalling animation).
* Delete a vehicle with **Assets > Delete From World** (it also removes its template parts); deleting the
  object with X leaves the published vehicle in the world.
* Windows Blender has not been tested with V1.2.
