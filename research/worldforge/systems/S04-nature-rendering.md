# S4 — Nature rendering

Status: Proposed. Detailed now; implemented in M3. The main performance risk of the project.

## Purpose and what the player experiences

Dense, layered, moving vegetation that looks good from ground level and holds 60 fps on a GTX 1660-class GPU at 1080p.

## First-demo scope vs later

- **M3:** per-tile static instance buffers, tree LOD0/LOD1/impostor, shrub and cover cards, wind, alpha-to-coverage, foliage shadows in the two nearest cascades only, grass near the player.
- **Later:** GPU culling/placement (only if CPU measurements fail), seasonal variation, interaction bending.

## Data model

| Item | Truth or cache |
|---|---|
| Vegetation asset per species: LOD meshes, leaf-card atlas, octahedral impostor atlas | Asset (provenance-tracked) |
| Per-tile instance sets (per species/LOD: instance array) | Cache, built when the tile's ecology is generated |
| Wind parameters (global, per species stiffness) | Data |

## Algorithms

- **Static instance buffers (renderer extension, additive):** today every instance is uploaded from the CPU each frame in 16,384-instance blocks (Confirmed, `Renderer.cpp`). For vegetation, a tile uploads its instances **once** to an immutable GPU buffer; per frame the CPU only decides which tile sets and which LOD bands to draw. New API proposed: `Renderer::create_instance_set(...)` and `submit_instance_set(...)`. Existing `submit()` is unchanged.
- **LOD bands (proposed starting values, tuned by measurement):** tree LOD0 < 40 m, LOD1 < 120 m, octahedral impostor (Brucks 2018 technique, implemented from the description) to the vegetation draw limit; shrubs/cover < 60 m; grass < 40–60 m.
- **Wind:** vertex-shader sway (trunk bend + branch + leaf flutter) from per-vertex weights generated with the mesh.
- **Alpha:** alpha-to-coverage with the existing MSAA 4× path; alpha-test fallback when MSAA is off.
- **Shadows:** foliage casts in cascades 0–1 only (the renderer has 3 cascades: Confirmed).
- **Tree assets (proposal D-11):** an offline procedural tree generator tool (branch graph by space colonisation or parametric rules, leaf cards, LOD reduction with meshoptimizer — already vendored — and impostor baking). Owner supplies or approves bark and leaf textures and the look per species.

## Integration points

- `engine/render/Renderer.*`: additive instance-set API and foliage pipeline variant (wind, alpha-to-coverage). DX11 and DX12 both.
- `engine/forge/runtime/VegetationLayer.*`: builds sets from S3 output on workers, uploads within the existing per-frame budget.
- Tool: `tools/forge_trees/` (C++ or Python + Blender batch; decided in M3 planning).

## Persistence

None (cache). Instance edits come from S6.

## Performance budget (proposed; set from measurement in M3)

At 1080p, 1660-proxy preset: whole frame p95 ≤ 16.7 ms; vegetation GPU ≤ 6 ms; vegetation CPU (main thread) ≤ 2 ms; vegetation VRAM ≤ 600 MB. **The RTX 3070 is only a proxy**; a real GTX 1660/RTX 3050 measurement is a separate later gate.

## Tests and measurable acceptance (M3)

- Fixed camera routes (existing `--script`, `--screenshot`, `--benchmark` options in `BobbinMill.exe`, Confirmed by `--help`) produce frame-time CSVs and screenshot sets on DX11 and DX12.
- Draw calls and instance counts reported per frame.
- No popping larger than an agreed threshold at LOD switches (screenshot diff along the route).
- Owner approval of the reference tile.

## Manual assets

Bark and leaf textures, look approval per species (owner). Geometry from the generator if D-11 is accepted.

## Dependencies

S3, S5, S16, S17.

## Risks

- Overdraw from cards → card shape tuning, density data.
- Impostor quality → owner review; LOD1 distance can rise if needed.
- DX11 instance-buffer limits → per-tile sets are small; measured.

## Explicitly out of scope

Ray tracing, GPU-driven placement before measurement, per-blade simulation, destruction physics for trees beyond felling (S7).
