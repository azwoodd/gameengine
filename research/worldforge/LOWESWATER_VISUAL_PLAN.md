# Loweswater visual plan, 12 December 2026

Aaron approved an opt-in landscape pilot in parallel with M2. The target is recognisable Earth geography at real scale, with the vegetation that could grow there in the absence of modern settlement. Players create clearings, farms and settlements. Ruins are a later authored layer. The nine reference images set the quality bar for depth, light, plant density and regional variety. They are not in-game assets.

## What to look for in the first kilometre

Start [Play Loweswater](../../scripts/worldforge/play_loweswater.cmd) from the existing worktree. It uses the guarded launcher with `-World D:\WorldForge\worlds\loweswater-nature`. Quit before the 60 minute guard limit. WASD moves, Shift runs, F1 shows diagnostics and B opens the brush. The pilot starts on foot without the default car. The previous launcher still defaults to synthetic terrain.

Walk from the open meadow into the broadleaf grove ahead. At the edge, young trees and low plants should interrupt the canopy line. In the wood, the sky is visible in gaps and the ground changes to leaf litter. A steep shoulder shows exposed stone and smaller plants. At the waterline, look for a transition through wet shingle and reeds into reflective water. The distant fells should lose contrast with distance. Use the existing shore, smooth, rolling and steep camera routes at 1600 by 900 on both backends. Review a walking traverse as well as stills. Check the default spawn separately.

| Distance | First pilot | Next visual test |
|---|---|---|
| Hand to 10 m | Real-scale ground textures, blades, small flowers, rocks, foliage sprays | Inspect roots and feet against edited ground. Replace flat flower and fern approximations with identifiable species. Add deadwood, moss, heather, bracken and leaf litter clusters. |
| 10–50 m | Shared tree forms, clearings, young trees, projected terrain layers | Check repeated silhouettes, overdraw, scale and shadows against measured tree dimensions. Add crown asymmetry, age and wind response. |
| 50–430 m | Two reduced crown representations, common positions, fading ground cover | Compare continuous woodland mass against the near stand on a moving ridge traverse. Replace shrinking trees with coverage-preserving transitions. |
| Beyond | Haze over the 600 m streamed area | Add a real distant terrain representation before promising flights over the UK. |

The local pack contains 1 m-class samples interpolated from a 30 m surface. No new relief is implied by normal maps. Keep the original pack pinned for reproducible side-by-side comparisons. The [EA checks](EA_GROUND_VALIDATION.md) show where sub-30 m roughness is missing. Maintain a separate raw-ground inspection view with the same camera route. The one-colour terrain remains available in the M2 control world.

## Placement and materials

1. Generate visual weights from the verified production analysis only. Elevation, slope, the mapped lake, wetness and seeded variation at 98, 33 and 9 m govern cover. The 4 m visual grid is registered to the Loweswater anchor. The 8 m spawn opening is an explicit playability choice. Trees can return across present-day pastures. No modern crop, road or building polygons, present tree boundaries or UK validation maps drive placement.
2. Sample one field for both ground blending and vegetation. Use grass in openings, litter below trees, exposed rock on steeper land and gravel by water. Anchor small clusters to the triangles used by physics. Avoid trees in water and on exposed rock. The current lake is a cosmetic layer with an 8 cm depth bias. Its surface extends over a flat ground proxy. Surveyed depth, swimming and physical water flow are absent.
3. The first palette comes from visual inspection of sixteen local Poly Haven albedos and eight ambientCG bark textures. The [inventory](MATERIAL_LIBRARY_INVENTORY.md) is a search aid. Use ground cover, colour, physical tile size, normal orientation and visible repetition to select materials. Preserve CC0 page links, individual hashes and licence in the pilot manifest. Keep ZIPs, source textures and derived assets outside Git.
4. Before increasing forest density, measure CPU submission, GPU alpha overdraw and shadow cost with the same seed and camera. The first pilot uses original procedural models and leaf sprays. Future geometry can come from a reviewed asset pipeline. Keep Blender projects independent. No new downloads are authorised by this plan.

## From scenery to a world players can change

Make each resource site addressable by world seed, canonical tile key, generation version, stable candidate ordinal and resource kind. Persist an explicit ID and initial dimensions when a site becomes interactive. Keep one physical placement across graphics settings. Cosmetic grass and individual leaves can scale independently. A far tree and its close version must refer to the same trunk.

First implement a small, bounded stand with stem collision, a clearance test, axe interactions, falling direction, log recovery and stumps. Retain biomass, dimensions, usable stock and waste per tree. Removing roots permits construction. Buildings and maintained land suppress regrowth until abandonment. Keep player modifications as local change records over a deterministic baseline. Prove that felling one tree, leaving the tile, editing nearby terrain and restarting cannot resurrect the tree, duplicate resources, move a neighbour or change the shape of a building site. Do this before promoting display sites to gameplay. The current pilot grants no resources and has no tree collision.

## Regional extension and distance

| Landscape | Use these constraints | Distinguishing structure |
|---|---|---|
| Cool wet temperate | Slope, moisture, shelter, exposed height | Broadleaf canopy, mossy stone, pasture-like natural glades, upland scrub |
| Alpine and high latitude | Climate, exposure, freeze and snow duration | Treeline, scree, wind-pruned plants, persistent snow pockets |
| Floodplain and marsh | Drainage, bank height and inundation | Willow, sedge, open reed beds, shallow pools |
| Tropical upland and coast | Heat, rainfall, salinity, wind and substrate | Layered canopy and vines inland, wind-shaped palms and drift lines on shore |
| Savanna and arid land | Seasonal rainfall, soil moisture and erosion | Widely spaced crowns and tall grass grading to dry washes, bare rock and sparse scrub |

These are hypotheses for later regions. Loweswater has no global climate or soil input. Secure approval for any additional data. Keep continuous transitions across tile and biome boundaries, with local hydrology taking precedence over regional averages.

For the far-terrain prototype, reuse the existing measured coverage first. Sample a decimated level from the same ellipsoid surface outside the collision radius, with a shared transition strip, error-based selection and a separate draw budget. Compare the silhouette against the near mesh from shore and from altitude. Gate wider coverage on measured storage, frame cost and source approval. No UK-wide or planet-wide real terrain is currently supplied.

## Review gates

- The owner judges the visuals from real engine frames and the playable world. Record specific camera locations where the effect breaks down.
- Keep M2 stream alignment at the original 90% within 30 m. Do not place authored streams along an unvalidated channel network.
- A candidate canopy correction must beat the existing pack on held-out woodland **and** preserve open terrain, slope, shore, streams, seams and edit compatibility before any migration. Generate two byte-identical candidate bakes and use fresh save roots.
- Separate measured findings on the RTX 3070 from future performance targets. Retain the existing guard for every build, bake, acquisition, test and run.

## Reproduce from the pinned bake

Use the existing developer shell. Run one guarded process tree at a time, including the two Python commands below. Use absolute executables and single-threaded numerical libraries. The preparation script requires the verified southern C bake, inventory report and local library. The test script runs its engine children inside the same guard. Each output folder must be new.

```powershell
$py = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe"
$cm = (Get-Command cmake.exe).Source
& $py -B scripts\guard.py --timeout 420 --memory-mib 1140 --cpu-percent 18 -- $cm --build --preset windows-runtime --target BobbinMill --parallel 1
& $py -B scripts\guard.py --timeout 240 --memory-mib 680 --cpu-percent 18 -- $py -I -B scripts\worldforge\prepare_nature.py --out D:\WorldForge\tests\nature-repeat
& $py -B scripts\guard.py --timeout 240 --memory-mib 1480 --cpu-percent 43 -- $py -I -B scripts\worldforge\check_nature.py --reference D:\WorldForge\tests\nature-repeat --out D:\WorldForge\tests\nature-repeat-check
```

The build command above is for an incremental build with current dependencies. Recheck available RAM before a heavy build. The nature package version is 2. The normal renderer and existing saves remain available without a nature manifest. The pilot's rendered vegetation follows freshly rebuilt triangle surfaces. The regional weights and lake outline stay fixed during local edits. No authoritative ecological state is saved yet.
