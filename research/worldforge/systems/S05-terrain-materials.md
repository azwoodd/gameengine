# S5 — Terrain materials

Status: Proposed. Detailed now; implemented in M3 (M1b uses a single flat material).

## Purpose and what the player experiences

Ground that reads correctly: rock on steep faces, scree below crags, mud and moss in wet hollows, leaf litter under trees, worn paths where people walk, bare soil where the player cleared.

## First-demo scope vs later

- **M1b:** one material (existing pipeline) so terrain can be judged geometrically.
- **M3:** 8–10 layers in a texture array; rule-driven weights; triplanar on steep slopes; macro variation; clearing and path masks.
- **Later:** player-painted surfaces, snow, seasonal layers.

## Data model

| Item | Truth or cache |
|---|---|
| Layer set: base/normal/ORM per layer in texture arrays | Asset |
| Rules (JSON): slope → rock, wetness → mud/moss, height → scree, canopy → litter, clearing/path/road masks, macro noise | Data |
| Per-tile weight map: top-4 layer indices + weights at ~1 m | Cache |
| Clearing / wear / road masks | From S6 field edits and S10 entities |

## Algorithms

- Per tile, evaluate the rules at each sample → keep the 4 largest weights → pack indices (RGBA8) and weights (RGBA8) into two small tile textures.
- Pixel shader: `Texture2DArray` sampling of the 4 indexed layers (DX11 SM5 supports it), height-blend between layers, triplanar above ~45°, macro variation to break tiling.
- Keep the existing 4-layer splat terrain shader (ADR-024, `create_terrain_material`) as the fallback path.

## Integration points

`engine/render/Shaders.hpp` and `Renderer.cpp`: new terrain-array pipeline (additive). `engine/forge/runtime/TerrainLayer.*` builds the weight maps.

## Persistence

None beyond S6 masks.

## Performance budget

Terrain pixel shading ≤ 2 ms at 1080p on the 1660-proxy preset; weight-map build ≤ 3 ms per tile.

## Tests and measurable acceptance

Rule unit tests (known fields → expected top-4); determinism hashes; fixed screenshots; owner approval with S4.

## Manual assets

8–10 PBR texture sets (owner chooses or approves; CC0 candidates such as ambientCG and Poly Haven, subject to the download rule).

## Dependencies

S2, S1, S3 (canopy), S7 (clearing), S10 (roads).

## Risks

Tiling repetition; mitigated with macro variation and owner review.

## Explicitly out of scope

Virtual texturing, decal systems beyond simple masks.
