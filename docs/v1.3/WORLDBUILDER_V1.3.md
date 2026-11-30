# WorldBuilder V1.3 — what is new and how to use it

Install `dist/WorldBuilder_V1.3.zip` (Blender 5.3 tested in the Linux container; 4.5 LTS remains the minimum). All V1.2
tools keep working (`docs/v1.2/WORLDBUILDER_V1.2.md`). Panel locations: N-panel › WorldBuilder.

## Imported models (Sketchfab, Poly Haven, Meshy, photogrammetry, your own .blend)
1. *File › Import › glTF* (or FBX/OBJ). Leave textures packed — WorldBuilder extracts them when publishing.
2. Select the model's **root** (the Empty) — every tool below works on the whole hierarchy.
3. *Assets › Imported model › Inspect*: lists what Prepare would change, material problems and notes, nothing is modified.
4. *Prepare*: bakes mirrored / non-uniform scale into the meshes (faces keep pointing outwards; shared meshes are
   split first), assigns IDs, sets alpha modes from the materials, triangle-mesh collision for structure and **no
   collision for small or decorative parts** (leaves, cables, bottles…), LODs for meshes above 20 000 triangles, and
   warns about unit mistakes (a building 3 cm or 4 km across). Undo with Ctrl+Z; the file on disk is never touched.
5. *Collision for All* sets Auto/Mesh/Convex/Box/None on every part at once (Box/Convex closes doorways: you get a
   warning). *Show Collision* colours parts: green mesh, yellow convex, blue box, grey none (the second button restores
   material colours).
6. *Validate Materials*, then *Publish & Play*.

What is supported in materials (everything else is reported by name — never silently replaced): Principled BSDF with
image textures; base-colour factor (Mix › Multiply or the socket colour); metallic/roughness factors (Math › Multiply);
packed metallic-roughness or ORM images (Separate Color channels: roughness G, metallic B, occlusion R when the glTF
importer's occlusion group uses it); separate greyscale maps; tangent-space Normal Map with Strength (baked into the
compiled map); alpha from the base image; a UV Map node or Mapping node (location, Z rotation, scale) — baked into the
exported UVs; emission from the base image. Packed PNG/JPEG are extracted, other formats (TIFF, TGA, WebP, EXR, DDS…)
converted to PNG, all into `source/worldbuilder/extracted/` with content-hash names.

## Materials
- *Show Library Textures*: library materials (brick, asphalt…) show their real textures in Material Preview.
- *Fit Real-World UVs*: one texture repeat per the material's real size (brick 3 m, asphalt 2.08 m… or the
  material's *Texture size*). Box keeps walls upright; Planar; *Align to active face* for sloped roofs. Rotation,
  Scale, Offset; *Selected faces only* (Edit Mode) or *Active material only*. Your previous UVs are kept once as
  "UVMap (before WorldBuilder fit)". What you see in Blender is exactly what is published.

## Publishing problems
The Publish box shows the whole error and every problem, which objects it concerns (*Select Affected*), stage timings,
*Copy Report* (paste it to us) and *Log* (`source/worldbuilder/publish-log.jsonl` + full compiler output in `logs/`).
Mesh problems are now found in seconds, before any texture is compressed. A failed publish never changes the active
revision.

## Roads
- *Road From Curve*: choose a *Street type* (Residential, Narrow urban, Rural, Main road, Dual carriageway, One-way,
  Service, Alleyway, Cycle route, Pedestrian area) or Custom widths, and *Left/Right kerb* markings (single/double
  yellow, bus lane, cycle lane, parking bays). Values are starting points — edit any of them.
- *Marking Range*: a marking on part of a road ("double yellow 0–15 m on the left"); ranges survive rebuilds.
- The whole network is planned and validated before anything changes: one street split into several OSM ways joins
  smoothly (no junction); close junctions shrink their kerb returns or become one junction; a failure leaves your
  roads as they were and names the problem.
- *Repair Alignment* (selected curves): rounds tight bends to the radius the road needs while staying within *Max
  offset* of the surveyed line, and smooths heights to *Max gradient* within *Max height change*; it reports how far it
  moved. *Restore* returns to the surveyed points. *Rebuild All* rebuilds the network.
- *Conform Terrain (selected tiles)*: grades every selected tile to the roads; neighbouring tiles share identical edge
  heights; regrading after moving a road gives back the ground it left; your sculpting since the last conform is
  kept. It then checks the real terrain triangles against the finished road surfaces and refines until nothing is
  above a road (or reports where something still is).

## Not in V1.3 yet (honest list)
Material browser with thumbnails; layered terrain materials; native LiDAR/OSM geographic project wizard and building
blockout modes; bridges/tunnels as structures; roundabouts; dropped kerbs, crossings and lane arrows; verified TSM
marking dimensions (provisional table `data/road_markings_uk.json`).
