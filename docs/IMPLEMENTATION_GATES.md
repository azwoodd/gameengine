# Implementation gates

Each gate requires the previous gate to pass before promotion. Independent starter proofs may run earlier. PASS requires reproducible evidence, FAIL a measured defect, BLOCKED an unavailable prerequisite, NOT RUN no execution and PARTIAL a subset of checks. A failed run preserves the last accepted revision. Record its input, command, exit, log and the smallest corrective action, then rerun the affected case and regression suite.

## Status vocabulary (V1.1)

Gate status is the *overall* development gate. Individual feature checks and independent subsystem tests can pass while the gate stays PARTIAL, because a gate is only promoted once its own acceptance criteria and all prerequisite gates pass.

## G0 · Toolchain and backend

**PARTIAL** (2026-11-29: pins locked, Linux + MinGW builds; MSVC build and D3D11/D3D12 bake-off NOT RUN — see IMPLEMENTATION_STATUS.md) · Owner lead. Prerequisite isolated checkout and resource preflight. Research pp. 64–66, 73.

- Isolated workspace.
- Verified operating environment.
- Verified Blender version.
- Verified compiler.
- Resource-safe launcher self-test.
- Dependency acquisition.
- Upstream sample builds.
- DirectX 11 versus DirectX 12 comparison.
- Selected primary backend decision.
- Reproducible dependency lock.

**Procedure.** Replay the cap self-test and build the upstream Diligent samples twice from clean pins. Run the matched GPU route defined in RENDERER_SPEC.md and write a selection ADR.

**Required evidence.** Build logs, recursive pins, clean replay, adapter/driver and two timed captures.

## G1 · Golden fixture

**PARTIAL** (2026-11-29: all pipeline checks pass on Linux/Vulkan; promotion waits for G0) · Owner assetc + runtime. Prerequisite G0. Research pp. 39–41, 68–69.

- Blender interchange export.
- Compiler ingestion.
- Independent runtime ingestion.
- Correct coordinates.
- Shared asset references.
- Actual DDS conversion.
- LOD preparation.
- Collision preparation.
- Schema consistency.
- Invalid input rejection.

**Procedure.** Export the asymmetric Blender asset, compile, load independently in the runtime and compare placement, collision and material samples. Mutate each header range and reference.

**Required evidence.** Source/compiled hashes, exporter log, decoded DDS, CTest, LOD error and Jolt shape comparison.

## G2 · Runtime foundation

**PARTIAL** (V1.1: audit found major streaming defects B01/B02/B04/B05 — see docs/V1.1_AUDIT_CORRECTIONS.md; GPU timing/VRAM on real hardware NOT RUN) · Owner world + renderer. Prerequisite G1. Research pp. 7–8, 71–72.

- Synthetic 1 km² test environment.
- World streaming.
- Shared assets.
- Geometry LODs.
- Texture residency.
- Collision readiness.
- Resource eviction.
- Telemetry.
- Rapid movement testing.
- Bounded memory consumption.

**Procedure.** Populate a synthetic 1 km² city, cross cells quickly, teleport, turn 180 degrees and return along the same route. Delay collision IO.

**Required evidence.** Resident bytes per resource class, upload timings, cell counts and releases, frame data and collision invariants.

## G3 · WorldBuilder

**PARTIAL** (2026-11-29: full flow passes in Blender 5.3.0 and 4.5.17 on Linux; Windows Blender NOT RUN) · Owner tools. Prerequisite G2. Research pp. 13–17, 42–44.

- Clean Blender extension installation.
- Source editing.
- Asset library.
- Collections.
- Direct publishing.
- Transform-only updates.
- Safe failed publication.
- Rollback.
- Cancellation.

**Procedure.** Install extension into a clean Blender profile. Share a mesh, move a placement, publish a selected collection, inject compiler failure, cancel and roll back.

**Required evidence.** Blender install log, source/revision hashes, runtime safe-boundary swap log and preserved previous state.

## G4 · Real Castlefield

**PARTIAL** (V1.1 correction: all geographic subsystem checks pass — real data, provenance gate, seams, reversed order, offline rerun — but gate promotion is blocked because prerequisite gates G0–G3 have not passed; limitations in docs/CASTLEFIELD_DATA.md) · Owner geo_worker. Prerequisite G3. Research pp. 34–35, 67.

- Actual geographical data acquisition.
- Provenance.
- Valid coverage.
- Starting 250-metre chunk.
- East neighbour.
- Connected terrain.
- Basic roads.
- Building footprints.
- Canal water.
- Manual overrides.
- Offline rerun.
- Generation-order consistency.

**Procedure.** Acquire both real buffered tiles, report coverage, validate datum and generate neighbours in both orders with one manually locked edge.

**Required evidence.** Dataset manifests, bounds, nodata and confidence reports, identical seams and offline replay hashes.

## G5 · Interiors

**PARTIAL** (2026-11-29: warehouse route + portal unit tests pass; hardware captures NOT RUN) · Owner world + gameplay. Prerequisite G4. Research pp. 15, 43, 70.

- Fictional accessible building.
- At least two rooms.
- Exterior shell.
- Door and window portals.
- Visibility behaviour.
- Independent collision.
- Safe unloading.
- No loading screen during normal entry.

**Procedure.** Walk through a fictional two-room building with exterior window and opaque door. Exercise alternate portal paths, ambiguous membership and unloading.

**Required evidence.** Camera captures, portal decisions, collision trace and persistent state before/after.

## G6 · Playable prototype

**PARTIAL** (2026-11-29: scripted routes pass; physical keyboard/gamepad play-test NOT RUN) · Owner physics + gameplay. Prerequisite G5. Research pp. 18–19, 60, 70.

- Third-person character.
- Walking and running.
- Jumping.
- Basic animation.
- Stairs and slopes.
- Keyboard and controller.
- One drivable car.
- Entering and exiting vehicles.
- Basic swimming.
- Returning to land.
- Basic save and reload.

**Procedure.** Replay walk/run/jump, stairs, enter/drive/exit car, swim/exit and open door, save and reload on keyboard and gamepad.

**Required evidence.** Possession IDs, controller traces, save recovery and integrated route recording.

## G7 · Release

**PARTIAL** (2026-11-29: development-preview archives built; clean Windows install NOT RUN) · Owner QA + release. Prerequisite G6. Research pp. 47, 71–74.

- Regression tests.
- Performance logs.
- Installation testing.
- Packaging validation.
- Dependency notices.
- Checksums.
- Known limitations.
- Windows quick-start instructions.
- Two release ZIPs.

**Procedure.** On clean supported Windows install the engine and extension archives, run offline, replay regression/benchmark routes and verify checksums.

**Required evidence.** Two release archives, licence inventory, data provenance, benchmark logs, install and rollback records.

## Collision dependency order

G0 prepares the Jolt candidate, checks the licence, compiler and build options and records the sample build. Lock only dependencies exercised by that gate. G1 extends the lock after constructing a minimal Jolt shape from the fixture and comparing coordinates, bounds and support points. G2 adds the physics world, simulation, queries, dynamic bodies and streamed collision ownership. Ozz animation enters G6. Navigation, extra audio and Lua follow mandatory gates when needed.
