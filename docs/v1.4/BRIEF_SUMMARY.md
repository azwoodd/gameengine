# V1.4 brief - summary (production infrastructure, scalable geographic authoring)

Source: the user's "BOBBIN MILL & WORLDBUILDER V1.4" brief, 2026-12-01. Starting point: V1.3 checkpoint `5f63688`
on `claude/optimistic-knuth-vaxm98` (left untouched). V1.4 branch: `claude/bobbin-v1.4`.

**Goal:** tools that let the user rebuild Castlefield (Manchester) 1:1. Geographic generation gives a reference
layout. The user replaces it progressively with production-quality modular infrastructure and architecture,
authored once and reused. WorldBuilder assembles, adapts, places, validates and publishes. Bobbin Mill renders,
streams and plays.

**Rules:**
* Separate V1.4 branch.
* Preserve working systems, existing worlds, revisions and resource guards.
* Never weaken tests.
* No Windows/DirectX claims from Linux.
* No merge to main.
* Verify licences.
* Do not modify TerrainFlow or AssetForge.
* World construction happens in WorldBuilder and its workers, never in the engine.

**Windows evidence from the user (V1.3):**
* Confirmed working:
  * native build, tools and all 4 CTest suites;
  * the foot IK fix;
  * WorldBuilder 1.3 in Blender 5.3;
  * V1.2 projects opened and published;
  * the Sketchfab building rendered and walked;
  * a geographic project: EA, Overture (after manual steps), H0, calibration, provenance;
  * 9 of 36 Castlefield_Full chunks generated: 1,558 assets, 1,771 placements, peak commit 1.05 GiB, 0 conflicts.
* Outstanding (NOT verified on Windows):
  * D3D12 V1.3;
  * MSAA;
  * layered terrain on DirectX;
  * traffic/pedestrian stability;
  * swim camera;
  * fresh asset import;
  * the UV workflow;
  * road repair/conform;
  * custom vehicles;
  * humanoids;
  * real mocap.

**Phases (§32):**
* A: correctness
  * UTF-8 JSON;
  * GIS preflight;
  * acquisition diagnostics;
  * coverage-aware cache;
  * duplication IDs;
  * per-texture UV transforms (the Floor fixture);
  * import normal/material diagnostics.
* B: scalable geography
  * batch generation;
  * chunk manager;
  * generation modes;
  * expand world;
  * overview and selective loading;
  * partial publish.
* C: infrastructure foundations
  * dimension research and register;
  * modular asset contract and schema;
  * Blender templates;
  * registration and browser;
  * proving ground;
  * the **modelling handbook** (a major deliverable).
* D: construction
  * custom road profiles and width transitions;
  * railway alignment and track;
  * turnouts;
  * viaducts and bridges;
  * canal walls and towpaths;
  * infrastructure-driven terrain.
* E: visual quality and performance
  * materials;
  * decals;
  * lighting and shadows;
  * water;
  * instancing;
  * comparisons;
  * large-world benchmarks.
* F: architecture, characters, vehicles, mocap.

**Acceptance criteria (§33):** recorded PASS / PARTIAL / BLOCKED / NOT IMPLEMENTED in `ACCEPTANCE.md`.

**Deliverables (§34):**
* Engine_V1.4 (source) and WorldBuilder_V1.4 zips, with SHA256SUMS;
* migration notes;
* Windows plan;
* WorldBuilder guide;
* chunk management guide;
* infrastructure modelling handbook;
* dimension source register;
* templates;
* proving ground;
* performance and visual evidence;
* defect register;
* continuation document.
