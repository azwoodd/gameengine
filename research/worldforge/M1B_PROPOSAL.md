# Proposed next milestone — M1b "Walk the tiles"

Status: **Proposed — awaiting owner approval.** Refines MASTER_PLAN §5 (M1b) and §10 with what M1a measured. No M1b code is written until it is approved.

## Goal

An opt-in WorldForge mode in the existing `BobbinMill.exe`. In it, the synthetic world from M1a streams level-16 canonical tiles (about 142 m across), rendered and with collision. The existing character walks on them, and a terrain brush raises, lowers, flattens or smooths the ground. Edits persist across restart. The legacy 125 m streaming, the existing worlds and the launchers are not changed. WorldForge mode is a separate code path that is only entered when asked for.

## What M1a changes in the plan

| M1a finding | Consequence for M1b |
|---|---|
| A commit takes 34.6 ms on average, 44 ms p95 and 226 ms max (brush maths plus fsync) | Never commit on the frame thread. The brush applies in memory and to the mesh at once. A single store-writer thread then commits ops in order. A held brush is coalesced into one op per ~100 ms of stroke. "Edit-to-durable" latency is measured as a separate figure |
| Opening a save loads every edited raster (71 tiles, 2.5 MB after 1,000 ops) | Fine at M1b scale. Measure open time; lazy per-tile loading is added only if a measured save makes opening slow (> 250 ms) |
| Replaying 1,000 ops takes 42.5 s | Replay is a verification tool, not a load path (T-14). The game loads materialised rasters |
| Tile meshes are canonical in doubles; float32 is exact to < 0.1 mm near the anchor | Render and collide in the local frame of one anchor (S18). Re-anchoring stays in M9; the M1b test area stays within 4 km of the anchor |
| Shared edge heights are exactly equal across all faces and corners | Neighbouring tile meshes need no skirts or stitching. Any visible crack is a bug |
| The cube-corner cases are now tested | M1b's test area includes one face edge, so the runtime crosses a face boundary at least once |
| WorldForge's worktree has no `third_party/checkouts` | Resolve D-16 before any runtime build |
| Suspected MSVC loop miscompile (T-18) | Keep shift-based loop bounds hoisted; P-006 investigates separately |

## Work packages

0. **Baseline first.** Resolve D-16. Then, with ≥ 7 GiB available, run the guarded full `windows-runtime` build, runtime CTest and the existing benchmark route on `worldforge/main`, unchanged. This gives the regression baseline that M1b is compared with. It was blocked in M1a.
1. **Engine study (read-only):** how `World` streams the legacy chunks, where the camera-relative transform is applied, and the triangle winding and `CollisionData` conventions of `PhysicsWorld::build_shape` (thread-safe; `MeshShapeSettings`). Write the integration notes into S2 before writing code.
2. **Tile streaming layer** (`engine/forge/runtime/`): rings of level-16 tiles around the player, built on worker jobs (heights → `TileMesh` → GPU buffers + `build_shape`). Uses the disk mesh cache from M1a. Memory and job budgets are fixed in S2.
3. **Render integration:** one draw per tile through the existing renderer, flat-shaded material only (no texturing in M1b). Winding is verified against the engine with a test, not assumed.
4. **Collision:** one Jolt `MeshShape` per tile, swapped atomically when a tile is edited. Measure build time for a 129 × 129 tile. As an experiment, compare with `HeightFieldShape` on the same tile and record the result. Mesh collision stays the default unless the measurement says otherwise (T-08, approved as A-10).
5. **Opt-in mode and world folder:** a command-line switch, plus a synthetic world under `D:\WorldForge\worlds\synthetic-m1b\` (`world.json` + save store). No existing launcher or world file is touched.
6. **Brush and persistence:** a debug brush tool (4 kinds, radius and strength keys), the store-writer thread, and coalescing. Restarting gives the same state hash.
7. **Route tests and measurements:** a 10-minute scripted walk-and-edit route, screenshots, a ledger entry.

## Acceptance (measurable)

1. Scripted 10-minute route (walk, cross a face edge, 50 brush ops): the character is never below the terrain (sampled each physics step, tolerance 1 cm).
2. CPU seam check on every streamed tile pair: 0 mm height difference; float vertex gap < 0.1 mm.
3. Edit-to-visible and edit-to-collision p95 ≤ 250 ms (target); edit-to-durable p95 recorded.
4. Kill the process mid-route, restart, and you get the state hash of the last committed op. Clean restart gives the identical hash.
5. DX11 and DX12 both run the route.
6. The existing benchmark route on the legacy synthetic world is unchanged within noise (compared with the WP0 baseline). Runtime CTest and the Python suite show no new failures.
7. p95 frame time, process RAM and VRAM are recorded at the 1660-proxy preset. The D-15 targets are reported as measured, not claimed.
8. Owner gate: you walk it and say whether it feels right.

## Out of scope

Real terrain data (M2), texturing and terrain materials, vegetation (D-11, M3), re-anchoring (M9), water, any change to legacy streaming, Manchester, Castlefield or WorldBuilder.

## Owner decisions needed

- Approve M1b as scoped.
- D-16: a directory junction from the WorldForge worktree's `third_party/checkouts` to the V1.5 worktree's checkouts (no download, same pinned versions). The alternative is a full `fetch_deps.py` run in the new worktree, which downloads several hundred MB and needs its own approval.
- Close heavy applications before WP0 (the runtime link needs about 7 GiB available; 6.1–6.6 GiB were available during M1a).

## Risks

- Runtime link memory. Mitigation: one guarded job, `--parallel 2`, run only when enough memory is free; otherwise report a blocker.
- MeshShape rebuild cost on large edits. Mitigation: measure in WP4; heightfield fallback per tile.
- Engine conventions (winding, axis, units) differ from the forge library's. Mitigation: WP1 study plus a winding test before rendering.
