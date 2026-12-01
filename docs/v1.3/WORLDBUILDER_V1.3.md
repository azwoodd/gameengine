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

## Material Browser (Assets › Material Browser)
- **Sources**: *Starter library* (measured CC0 materials, now including gravel and rock), *This project* (the
  materials in your .blend, with user counts) and *My textures*: your own folders of PBR sets. Add those folders in
  *Preferences › Add-ons › WorldBuilder › Texture libraries*, separated by `;`, then press *Rescan*.
- **Search and categories**: Ground & nature, Roads & paving, Buildings, Lights, Custom. A thumbnail grid; the box
  under it shows the provider, real-world size, maximum texture size and licence.
- **Recognised texture sets**: Poly Haven, ambientCG, Quixel-style file names (diff/albedo/color, nor_gl/NormalGL,
  arm/orm, rough, metal, ao). Each set becomes **one shared material**, never a copy per object.
  - A set with only a DirectX normal map, or a gloss map instead of roughness, is refused with the reason (it would
    render wrongly).
  - Displacement maps are ignored.
- **Assign**: to the selected faces (Edit Mode), the active slot, or a new slot. *Import PBR Folder* creates
  materials for every set in a folder.
- **Duplicate as Variation**: tint, roughness and texture size, as a new independent material. The original and its
  other users are unchanged.
- **Replace Everywhere**: swaps the active material for the chosen one in every slot of the file.
- **Merge Duplicate Materials**: Brick, Brick.001 … with the same definition become one.
- **Check Textures**: before publishing, it reports missing, damaged, unsupported or oversized textures, maps of
  different sizes, starter textures that need `scripts/fetch_materials.py`, and missing terrain splats. The results
  go to the panel and the *WorldBuilder Texture Report* text.

## Layered terrain (Assets › Paint Terrain Layers)
1. Select **all** neighbouring terrain tiles, then run *Paint Terrain Layers*.
2. Grass, soil, gravel and rock are weighted by:
   * slope (rock on steep ground, soil on banks);
   * optionally, height;
   * distance to road surfaces (gravel verges).
3. Each tile gets a splat image in `source/worldbuilder/terrain/` and a layered material. Its Material Preview shows
   the mix.
4. The engine blends the four library textures, each tiled in real-world metres. Neighbouring tiles share identical
   weights along their edges, so there are no seams.

**Manual overrides:** switch to Texture Paint on UV map `bobbin_splat` and paint the splat directly:
* red = soil, green = gravel, blue = rock, black = grass.

A later *Paint Terrain Layers* keeps a hand-painted splat unless you tick *Overwrite hand-painted splats*. Unsaved
paint is saved when you publish.

## Geographic projects (World › Geographic)
- *New Geographic Project*: an area in British National Grid metres. *Acquire Geographic Data* downloads (or reuses)
  EA LiDAR DTM + DSM and Overture vectors, fixes H0, calibrates the alignment and records provenance.
  - Without the OSTN15 grid it reports a metre-level Helmert fallback.
- *Import OSM* options:
  - **Buildings**: *Footprints* (reference outlines, never published), *Plain blocks* (default), or *Storeys and
    windows*.
  - **Clip to area**: buildings outside the area are skipped; roads and railways are cut at its edge.
  - **Heights: OSM + LiDAR**:
    * height tags are kept;
    * levels-derived and default heights are replaced by the LiDAR estimate (DSM minus DTM, the same method chunk
      generation uses);
    * each building records `height_source`, and a `height_note` where a tag disagrees with the LiDAR.
  - **Sloping sites**:
    * *Plinth*: a level ground floor at the highest ground + *Entrance step*, with a stone plinth down to the
      lowest ground.
    * *Level platform + retaining walls*: the floor at the lowest corner + step. A level platform is cut into the
      terrain, and stone retaining walls are placed where the ground differs by more than 0.3 m.
    * Run *Conform Terrain* to cut the platforms. They follow the building if you move it, and Conform restores
      the old ground.
  - **Ground floor height**: a taller ground storey for shopfronts.
  - **Structures**:
    * bridge decks run straight between their ends (they are not draped over what they cross);
    * tunnels and railways are reference curves in their own collections;
    * *Roads From Selected Curves* skips tunnels and railways.

## Engine (what you will notice)
- **HUD** shows `FPS (vsync)  CPU ms  GPU ms`. With vsync on, the FPS is the display's pace: at 180 Hz it reads
  about 180 and drops to about 90 as soon as a frame takes longer than 5.6 ms. Judge performance by CPU and GPU ms.
  `--no-vsync` now really turns vsync off.
- **F1 diagnostics**: GPU time per pass (shadows / scene / transparent + UI) and material changes.
  `scripts/compare_benchmarks.py` compares two `--report` runs (see `docs/v1.3/PERFORMANCE.md`).
- **Anti-aliasing**: 4x MSAA by default. Use `--msaa 1|2|4|8` or `"msaa"` in settings.json.

## Not in V1.3 yet (honest list)
- Roundabouts; dropped kerbs, crossings and lane arrows.
- Verified TSM marking dimensions (provisional table `data/road_markings_uk.json`).
- Bridges and tunnels as built structures (they are reference lines and deck heights only).
- DSM-derived roof shapes.
- Retaining walls for roads (only building platforms have them).
