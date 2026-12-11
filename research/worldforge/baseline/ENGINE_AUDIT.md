# Engine audit: what BobbinMill has today

Audited 2026-12-11 on branch `bobbinmill/v1.5` at commit `14eac26`, in the worktree `C:\Users\Work\.codex\worktrees\bobbinmill-v15\gameengine`.
Everything here is **Confirmed** from the source unless marked otherwise. Paths are relative to the worktree.

## Runtime (C++, `engine/`, about 19k lines)

| Area | What exists | Files |
|---|---|---|
| App | SDL3 window, ImGui, options (`--traffic`, `--pedestrians`, `--ao`, `--clouds`, …), candidate validation, revision watcher, benchmark and diagnostics | `engine/app/main.cpp`, `Benchmark.*`, `Diagnostics.*` |
| Rendering | Diligent D3D11 and D3D12 forward renderer: PBR, MSAA 4×, reversed-Z, cascaded sun shadows, hemisphere ambient, sky pass with volumetric clouds, half-resolution AO (when MSAA is on), window interior mapping, water material, terrain material with **4 splat layers per tile** | `engine/render/Renderer.cpp/.hpp`, `Shaders.hpp` |
| Instancing | Draws are batched by (mesh, LOD, submesh, material) into instanced calls; 64-byte instance records uploaded per frame in blocks of 16,384. Every instance is still **submitted from the CPU each frame**; no persistent per-cell instance buffers | `Renderer.cpp` (InstanceData, batches near lines 1213–1370) |
| Runtime meshes | `Renderer::create_mesh(MeshData, name, dynamic)` and `update_mesh_vertices`: generated geometry can be drawn **without** the offline compiler | `Renderer.hpp` |
| Physics | Jolt 5.6 in double precision (`DOUBLE_PRECISION ON`, `cmake/Dependencies.cmake`). Mesh colliders built at runtime from vertex and triangle data (`MeshShapeSettings`). **`HeightFieldShape` is not used yet**, but Jolt 5.6 supports `SetHeights`/`GetHeights`/`SetMaterials` for partial updates | `engine/physics/Physics.cpp`, `third_party/checkouts/JoltPhysics/.../HeightFieldShape.h` (lines 218, 231, 256) |
| World streaming | 125 m runtime cells (radius-based with an unload margin); base terrain streamed by a separate radius (`terrain_radius` 12 km); detailed ground replaces base terrain where present | `engine/world/World.cpp/.hpp` |
| Revision | Immutable compiled catalogue **loaded whole**: materials, assets, placements (asset index, double position, rotation, scale, owner cell), placement IDs, collections, spawns, water polygons, interiors, doors, vehicles, `RoadRecord` (id, kind, name, lanes, one-way, width, points) | `engine/world/Revision.hpp/.cpp` |
| Assets | Streaming with texture residency and budgets | `engine/world/AssetManager.*`, `engine/assets/Payloads.*` |
| Gameplay | Character, camera rig, vehicle (JSON definition), interiors and doors, water and swimming. **Traffic** (`LaneGraph::build(roads)`) and **pedestrians** (`WalkNetwork::build(roads)`) are built from `RoadRecord` lists, so any road source that produces `RoadRecord`s can feed them | `engine/gameplay/*` |
| Animation | ozz-animation runtime, CPU-skinned characters | `engine/anim/*` |
| Save | `SaveGame` v1: world, revision, player position, spawn, time, settings and **door overrides by stable ID**. Atomic write with `.bak` fallback and fault injection for tests. **No world-change persistence** | `engine/gameplay/Save.*`, `schemas/save.schema.json` |
| Scripting | Sandboxed Lua | `engine/script/*`, `docs/v1.5/SCRIPTING.md` |
| Studio (CodeWalker-like editor) | Docked ImGui editor: selection, gizmos, multi-select, staged edits, catalogue and asset explorer, scripted UI automation, MCP adapter. Edits **never publish directly**: they go to `store/studio_edits.json` → WorldBuilder (Blender) → publish. `World::set_preview` overrides a placement's transform at runtime | `engine/studio/*`, `docs/v1.5/STUDIO.md`, `EXPLORER.md`, `ENGINE_MCP.md` |

## Offline pipeline (Python and Blender)

| Area | What exists | Files |
|---|---|---|
| `geo_worker` | Deterministic geographic world generation. `HeightModel` takes 1 m DTM, blends towards road profiles and cuts water beds (absolute-position based, so shared edges match). Channel carving (`channels.py`), LiDAR road grading with cut, fill and clearance (`grading.py`), roads, water, buildings from footprints. Recipe versions, `uuid5` stable IDs, resumable manifests with per-region sha256, `--redo` selective regeneration, neighbour pinning, seam verification. `vegetation.py` is a **placeholder**: one low-poly tree on mapped points and a jittered park grid | `geo_worker/*.py`, `docs/v1.5/MANCHESTER_INFRASTRUCTURE.md` |
| `assetc` | Compiler: meshes with LODs and collision (`mesh2.py`), DDS textures, content-addressed store, revision transactions (writer lock, expected parent, atomic active pointer). Each transaction **re-verifies the store: about 5 minutes measured** on the Manchester world | `tools/assetc/*` |
| WorldBuilder | Blender add-on: scoped delta publishing, background compile, runtime acknowledgement, rollback | `blender_addon/*` |
| Resource guard | Job wrapper: memory floor, CPU cap, single heavy job, timeout ≤ 3600 s | `scripts/guard.py`, `docs/RESOURCE_SAFETY.md` |

## Limits (Confirmed from earlier measurement)

- Per revision: 262,144 placements, 16,384 unique assets, 16,384 materials, and a 64 MiB index. The whole catalogue is loaded at once.
- The Greater Manchester world (only central buildings) already uses **10,180 of 16,384 assets (62%)**, 10,277 placements, 85 materials and a 6.0 MiB index.
- Vendored libraries (`third_party/checkouts`): DiligentCore, DirectXTex, JoltPhysics, Lua, SDL, imgui, json, meshoptimizer, ozz-animation, stb. **No Recast/Detour (navmesh) and no SQLite.**

## Reuse, extend or missing

| Need for the new game | Status | Note |
|---|---|---|
| Double-precision world positions, camera-relative rendering | **Reuse** | Already end to end |
| Cell streaming with generation tokens | **Extend** | Add a runtime "dynamic layer" per cell beside revision placements |
| Drawing and colliding with runtime-generated meshes | **Reuse** | `create_mesh`, `MeshShapeSettings` |
| Editable heightfield terrain (render and collision) | **Missing** | Terrain today is compiled mesh assets. Jolt heightfield edits are available |
| Dense vegetation rendering | **Extend** | Instanced batches exist; per-frame CPU submission won't scale to overgrown density. Persistent per-cell instance buffers, impostors and wind are needed |
| Terrain materials beyond 4 layers | **Extend** | Texture arrays and rule weights |
| Ecology and biome layers, region baking from global data | **Missing** | Build into `geo_worker` |
| Persistence of world changes | **Missing** | Save v1 pattern (stable-ID overrides, atomic write) is the seed |
| Stable IDs and versioned deterministic generation | **Reuse (concept)** | `geo_worker` already does it offline. The C++ runtime generators must follow the same rules |
| Road geometry, grading, channels | **Port** | Our own Python algorithms can be re-implemented in C++ for runtime. **Not** LAG (licence) |
| Lane graph from roads | **Reuse** | Feed player roads in as `RoadRecord` |
| Navigation mesh for NPCs and animals off-road | **Missing** | Recast/Detour (zlib licence) later |
| Inventory, items, crafting, survival stats, farming, wildlife AI | **Missing** | New gameplay modules |
| Studio editing of the start area | **Extend** | Today it edits revision placements via Blender; it must also edit runtime entities (ruins, tracks, clearings) |
| Global (planet) addressing | **Missing** | Design early, implement at M8 |
