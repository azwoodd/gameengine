# V1.3 brief — summary (user's brief, 2026-11-30: "Real-world validation and quality update")

V1.2 was compiled, installed and played on the user's Windows PC (Ryzen 7 5800X, RTX 3070 8 GB, 16 GB RAM,
Blender 5.3.0, external Python 3.14, Blender Python 3.13). Interactive use exposed problems the automated tests
missed. V1.3 fixes them and moves towards professional workflows. Both Bobbin Mill (C++ runtime) and
WorldBuilder (Blender) are primary products.

**Rules**: preserve working functionality and the V1.1/V1.2 baselines; no engine replacement; research before
complex algorithms; verify licences; never claim untested features; never weaken tests; commit/push milestones;
keep `docs/v1.3/CONTINUATION.md` current; do not modify TerrainFlow/AssetForge (ideas only:
`RESEARCH_TERRAINFLOW_ASSETFORGE.md`); do not include proprietary GTA assets; protect the user's local worlds
(`worlds\TestWorld.blend`, `worlds\test_island`, `worlds\Manchester.blend`, `worlds\Manchester`) with backward
compatible migration (backup first). Local install: `D:\Projects\Aarons Brain\Projects\gameengine\BobbinMill-V1.2`.

**Confirmed on Windows (V1.2)**: D3D11/D3D12, WorldBuilder install, Blender↔engine link, new world, dev test world,
Publish & Play, incremental publish + runtime ack, live geometry add, driving, flooding, exiting, swimming,
interiors, bridges/ramps/terrain collision, EA LiDAR import (temporary script), OSM import, roads + junctions,
external Sketchfab building after manual workarounds. Dev world ≈ 176–181 FPS; one uncontrolled screenshot
89 FPS with a detailed building (investigate, don't assume).

**Engine defects**: (4.1) `runtime_tests.cpp:907 length(R1 - R0) < 1e-4f` fails on Windows (foot IK) — find the
cause, don't widen tolerance; (4.2) crash after `player entered vehicle 'hatchback' (driver seat)` with
`--traffic 12 --pedestrians 16`; (4.3) swimming camera feels laggy/stuttery — measure frame-time variation and
camera motion, not average FPS; (4.4) "Engine flooded" HUD message persists after leaving the car; (4.5)
placeholder characters/vehicles (support realistic imported ones progressively).

**Priorities (dependency order)**: A baseline/stability (defects, diagnostics) → B external asset + material
correctness (packed textures, glTF factors/ORM/transforms, multiple UV maps, invalid tangents, normals,
preflight, hierarchy collision, textured Blender previews, readable publish errors) → C road network + terrain
(persistent curves, stable IDs, explicit junction nodes, horizontal/vertical alignment, cross-sections, repair
tools for "Gradient 41.8% exceeds 20%" / "Bend radius 0.8 m" OSM cases, transactional junction rebuild that never
deletes working roads, road-driven non-destructive multi-tile terrain reconstruction validated against real
triangles, UK presets and markings) → D native geographic authoring (EA LiDAR DTM/DSM, EPSG:27700, OSTN15,
Manchester fixture E 383000–383500 N 397500–397750 h0 22 m, OSM clipping, building blockout modes,
foundations) → E material authoring (real-world UVs, material browser, layered terrain materials) → F vehicles,
humanoids, animation, mocap research, rendering quality, performance.

**Acceptance**: regression fixtures for each real failure (assets, roads, materials, engine), PASS / PARTIAL /
FAILED / BLOCKED / NOT RUN reporting, no Windows claims from Linux runs. Deliverables: V1.3 branch, milestone
commits, defect register, status, docs, migration + Windows build + Windows validation plan, fixtures,
continuation document, `Engine_V1.3.zip` / `WorldBuilder_V1.3.zip` where practical.
