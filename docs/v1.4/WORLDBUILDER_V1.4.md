# WorldBuilder V1.4: what is new and how to use it

**Installing.** Install `WorldBuilder_V1.4.zip` as a new extension (Blender 5.3 was tested in the Linux
container). All V1.3 tools keep working; see `docs/v1.3/WORLDBUILDER_V1.3.md`.

**Where the tools are.** The panels are in the N-panel, under the **WorldBuilder** tab: **Author**, **Geo /
Chunks**, **Assets / Collections**, **Material Browser**, **Texture Import**, **Atlas Regions**,
**Infrastructure**, **Publish**, **Revisions** and **Diagnostics**.

**Before you start.** Read `MIGRATION.md` and back up your worlds first.

## 1. Large geographic projects (Geo / Chunks)

The full guide is `CHUNK_GUIDE.md`.

1. **Choose the area.** Type a grid reference or coordinates, then press **Centre Area Here**. **Search Online**
   finds a place name or postcode. **Open Map** lets you draw the area on a map, and **Paste Area** brings it back
   into Blender. The panel shows estimates of size and time and which data is available.
2. **Generate in batches.** Select chunks in the grid: a rectangle, all missing chunks, or the loaded chunks.
   Then run **Generate Chunks**. Chunks are generated one at a time. You can pause, cancel, resume or retry, and
   completed chunks are skipped. The generation mode can be:
   - **full**: everything;
   - **blockout**: simple building blocks;
   - **reference**: lines you trace over, which are never published;
   - **terrain**: terrain only.
3. **Load only what you are editing.** **Load Overview** shows the whole area cheaply. Use **Load Selected** and
   **Unload Selected**. Unloading parks your edits safely, and loading restores them exactly. While anything is unloaded,
   Publish uses DELTA and refuses FULL, so content you are not looking at is never removed.
4. **Expand World** grows the area without moving any existing coordinates.
5. **Repair Text Encoding** fixes old chunk files that were written in the Windows code page.

## 2. Imported models (Assets › Imported model)

**Prepare Imported Asset** now also reports faces wound the wrong way, inside-out meshes and backwards custom
normals. With **Inspect only** ticked, it reports without changing anything. Its **Fix normals** option, on by
default, repairs them. Ordinary Blender duplication now gives copies their own IDs
automatically: Shift+D makes a new asset, while Alt+D keeps the shared mesh, so it is instanced.

## 3. Texture libraries and DDS (Texture Import, Atlas Regions)

The full guide is `TEXTURE_IMPORT.md`.

- **Scan a folder.** Scan a folder of PNG, JPEG or DDS textures, including legacy names such as `_d`, `_n` and
  `_s`.
- **Check the roles.** Check the role of each file, its colour space and its channels. `_s` is never assumed to be
  roughness.
- **Channel operations.** Invert, gloss to roughness, multipliers, a green flip for DirectX normals, and
  two-channel normals.
- **Normal channels.** Each normal map row has a **Normal channels** choice: RGB, RG (BC5) or AG (DXT5nm, with X
  in alpha). It is suggested from the file, and a BC3 normal is classified from its colour data. Two-channel
  normals preview correctly in Blender (Z is rebuilt) and publish with their layout.
- **Mappings.** Mappings are remembered for each folder.
- **Atlas Regions.** Define regions on trim sheets and atlases, then assign a region to the selected faces.
- **Road surface variation.** Gives a library road material macro colour, wear, damp and detail. The variation is
  in world space, so neighbouring chunks match.

## 4. Infrastructure (Infrastructure panel)

The handbook is `handbook/INFRASTRUCTURE_HANDBOOK.md`, with dimensions in `DIMENSION_REGISTER.md`. Each dimension
has a category and verification status; none is presented as a verified standard unless it was verified.

1. **Create Template** for a component, such as an HB2 kerb, a sleeper, a viaduct span or a canal wall. Model your
   asset inside it at full size.
2. **Register Asset.** It measures the asset, checks it against the profile, and versions it. An asset scaled down
   is refused, with the reason.
3. **Use registered assets.** Browse, search and mark favourites. Then use **Place** (snaps by connectors),
   **Snap to Curve**, **Repeat Along Curve** (copies share one mesh), or **Replace Selected**.
4. **Create Proving Ground.** It builds 23 bays with scale references and five cameras each.
   - All 23 bays are built with the tools below. They include:
     - roads, transitions, a roundabout, dropped kerbs and a zebra crossing;
     - railways, a turnout and a crossover;
     - a viaduct and three bridges;
     - canals and terrain grading.
   - **Validation Report** checks dimensions, connectors and materials.
   - Approving the art is up to you. See `PROVING_GROUND.md`.

## 5. Building infrastructure

| Tool | Where | Guide |
| --- | --- | --- |
| **Cross-Section Change**: width, each pavement, kerb height and lanes change along a road with smooth tapers. **Edge Curves**: kerb lines for repeating fixed-size kerbs. | Author › Roads | `ROAD_TRANSITIONS.md` |
| **Dropped Kerb**, **Crossing** (zebra: stripes, give-way lines, zig-zags, Belisha beacons, dropped kerbs and tactile paving on both sides) and **Roundabout** (a one-way ring with an island; approaches trimmed and joined). | Author › Roads | `ROAD_FEATURES.md` |
| **Railway From Curve**: single or multi-track, gauge, cant, sleepers as one shared mesh, chunk-bounded pieces. **Rebuild Railways**. **Add Turnout**. **Add Crossover**: select two parallel tracks; a facing and a trailing turnout joined by one link. | Infrastructure › Railways | `RAILWAYS.md` |
| **Viaduct From Alignment**: piers placed clear of the roads and railways it crosses, custom pier stations, semicircular or segmental arches, brick at true scale. | Infrastructure › Structures | `VIADUCTS.md` |
| **Bridge From Alignment**: steel plate girder, steel lattice truss or concrete road bridge, sharing the viaduct's pier planning and clearance report. | Infrastructure › Structures | `BRIDGES.md` |
| **Canal Wall From Curve**: wall, coping, towpath and water. The terrain is cut and graded exactly, walls on both banks work together and share one water body, and re-grading never compounds. | Infrastructure › Structures | `CANAL_WALLS.md` |
| **Project Decal** / **Re-project**: a texture decal (stain, crack, marking) projected onto the surfaces under it. | Assets / Collections | `RENDERING.md` |
| **Replace Building** / **Restore**: your finished building replaces a generated one; the generated one stays as a wireframe reference, and the two are never published together. | Assets / Collections | `BUILDING_REPLACEMENT.md` |

Every generated part keeps a stable ID when you rebuild it. Parts that are no longer generated are removed from the
published world through tombstones.

## 6. Engine changes you will notice

- **Material scale on roads.** Road materials now have the same physical scale across the road as along it.
- **Road surface variation.** It shows on materials that use it.
- **Wet surfaces and shadows.** `--wetness 0..1` (or the F1 slider) darkens porous surfaces and adds sheen and
  puddles. `--shadow-blend 1` blends between shadow cascades. See `RENDERING.md`.
- **Instancing.** Many placements of one asset (sleepers, kerbs) draw as instances: 974 railway placements draw in
  about 63 calls. See `PERFORMANCE.md`.

## 7. Motion capture from video

`VIDEO_TO_MOTION.md` describes the route from video to game animation. You capture and reconstruct with an
external tool (for example FreeMoCap), then use the existing Map Names, Animation source, Motion Clean-up and
Publish Character tools. It also lists each candidate tool's licence status. No pose estimator is built into
WorldBuilder.

## 8. Not in V1.4 yet

- **Missing tools:**
  - double crossovers and diamond crossings;
  - signal-controlled crossings and mini-roundabouts;
  - locks and basins;
  - pose estimation from video inside WorldBuilder.
- **Dimensions from primary UK standards.** These could not be fetched from this environment, so the affected
  dimensions are marked secondary or unverified.
- **Not run:** Windows, D3D11, D3D12 and real-GPU performance. `WINDOWS_PLAN.md` lists what to run on your PC.
