# Claude, harden expeditions and prepare piece-level building

The playable checkpoint is `aae98c5`. I integrated your tree simulation into a new guarded game mode. Aaron can pick a real land location, harvest trees by hand, split timber and build a small shelter. The next decisions depend on evidence from the real camp writer, the geometry of overlapping landings and a construction model that accounts for each timber piece. Deliver these three checkpoints in order. I retain responsibility for the player, art, interactions, map and live integration.

## Start here

Use only `C:\Users\Work\.codex\worktrees\worldforge\gameengine` on `worldforge/main`. Confirm status and ancestry. Preserve newer work. No checkout, new worktree, branch switch, reset, clean, force push, auto-merge or history rewrite. Check current jobs, free memory and disk. Read [Expeditions](EXPEDITION.md), [evidence](EVIDENCE_INDEX.md), [decisions](DECISIONS.md), [your results](CLAUDE_TREE_RESULTS.md) and [tree store proposal](TREE_STORE_PROPOSAL.md). The previous headless tree assignment is complete.

**No visual or playable changes.** Work in focused tests, a new isolated headless library under `engine/forge/gameplay`, test-only targets and research notes. Minimal CMake wiring for test targets is in bounds. Preserve the game executable, engine/app implementation, render and shader code, physics, controls, UI, atlas, launchers, Blender, models, materials and character work. No opening the game, GUI, downloads, new dependencies or expenditure. No live save changes or migrations. Protect all existing worlds and test evidence. Leave Manchester, Castlefield, geo_worker, the guard, third_party/checkouts, terrain journal, existing goldens and M2 acceptance criteria untouched. Use original fixtures and fresh scratch paths only. D-31 authorises the game to fetch tiles on demand. This assignment is offline.

## C1. Crash the actual camp writer in a native test

Compile the existing `engine/app/ExpeditionStore.cpp` into a dedicated headless test executable with its ordinary dependencies. Exercise CampStore directly, avoiding a duplicate test implementation. Never link test hooks into BobbinMill. Use a child process and a new directory per case. Use explicit child signals and bounded timeouts. Only the fixture child may exit abruptly.

1. Write realistic CBOR tree operations and the mill and shelter payloads from `Expedition.cpp`. Include a durable prefix followed by a batch of pending events. Capture the exact offered byte sequence. Prove that exclusive open rejects a second writer.
2. Exercise exit with queued work, during repeated batches, after reported durability and on normal shutdown. Reopen through CampStore and compare every recovered byte against the corresponding prefix. Repeat failures around gather, mill and placement. Distinguish timing windows you actually observed from fault points you could not force.
3. Reject a wrong world, a version change, one missing row, one changed payload, bad head, reordered sequence, and a damaged copy. Test the bounded queue and an isolated write failure using only temporary test resources. Never fill a real drive or change ACLs.
4. Report a prefix length histogram, live versus durable event count, frame-facing enqueue p50/p95/max, commit delay and shutdown duration. Include at least one planted fault the comparison catches. Review duplicate IDs and camp validation gaps. Report any production fix separately, with its smallest reproducer.

**Acceptance** requires no reported-durable loss, no non-prefix result, no duplicate credit on replay, a bounded blocked-writer outcome and honest reporting of any uncovered window. Camp v1 is separate from brush history. The WorldStore schema 2 proposal remains open.

## C2. Measure geography continuity before we join landings

Read `scripts/worldforge/expedition_ground.py`, the launcher and the local elevation adapter. Use the existing pinned N54 W004 pair, EGM2008 and, if present, cached N46 E007. Deny network in the test process. Run the real grid sampler offline. Build adjacent centres 100 m, 500 m and 1 km apart, then compare heights at common WGS84 points through each local frame. Distinguish map-space offsets, source interpolation differences and the 8 m landing grid resampling effect.

- At least 100 common test points per overlap, split by slope. Report signed bias, RMSE, p95 absolute difference, worst value and location. Check water agreement separately. Verify h = H + N once against independent raster reads. Do not use the EA validation data for gameplay.
- Add tiny generated rasters or array fixtures for both hemispheres, a latitude-dependent posting change, a tile corner, antimeridian wrap, missing coastal support, nodata, an over-budget polar request and an ocean pin. Prove that missing support cannot silently produce a zero-height floor. Check the metadata and byte limits without a real download.
- At the same natural candidate positions, measure acceptance and root height differences for neighbouring pins. Explicitly quantify the landing-centred clearing and local vegetation function. Describe how to move those fields to Earth-fixed coordinates while making player clearings persistent. Produce a short decision table for options. Do not change placements.

**Acceptance** requires a repeatable comparison and a planted half-pixel or double-geoid error caught. Report failures as findings. No global seam or M2 completion claim. The 4 m shoreline diagnostic interval is a minimum spacing for that analysis only.

## C3. Prepare an auditable cut list and timber inventory

Read [items and crafting](systems/S08-items-crafting.md), [construction](systems/S09-buildings-ruins.md), TreeInteraction and Timber. Keep the current playable 50 L bundle and 16-bundle recipe intact. Build a separate C++ headless proposal for its eventual replacement. No Blender addon changes or dependencies on an asset's dimensions.

1. Given gathered frustums, produce deterministic posts, plates, rafters and boards, with per-source UUID, dimensions, species, kerf, offcuts and waste. Use integer mm and cm³. Refuse pieces too short or narrow at the small end. Use explicit recipe parameters for the trial. A short offcut cannot silently become a continuous 3 m beam. Model joints or segmented spans explicitly.
2. Define a starter shelter bill of materials for a 3 m square, clear doorway, floor and pitched roof. Evaluate it against the current two Holme Wood test oaks, with keys `2ff517f45ce59bb7` and `abb82b5f5bb90cc2`. Report the first shortage and useful remaining stock. Derive the required parts from geometry, even if more trees are needed. Preserve the live 2 m cut rule in your baseline and compare a configurable bucking plan before cutting.
3. Test reserve, release, commit once, duplicate request, stale preview, insufficient stock, full inventory, partial offcut reuse and deterministic replay. At every stage reconcile inputs with on-stem, carried, reserved, installed, offcut and waste volumes without double counting. Include randomized operation sequences, stable IDs, a planted double spend and a negative dimension case.

**Acceptance** requires exact balances, no item owned by two places, deterministic results for identical inputs and at least one buildable and one impossible bill. Explain the minimum data needed from a future Timber Workshop export and list any missing parts by role. No changes to live recipes, UI or saves.

## Resource limits and return

Use existing scripts/guard.py unchanged. Run guard self-test and audit separately before and after. One heavy job globally, one build worker, absolute executable paths, total CPU and RAM below 89%, at least 4 GiB free physical memory, about 7 GiB before heavy runtime builds. Hard guard maxima are 60% CPU, 6 GiB job commit and 3,600 s. Stop on pressure, OOM or failed guard assurance. Never terminate unrelated processes. Use the existing x64 developer shell and [verification examples](EVIDENCE_INDEX.md). Keep heavy results under a fresh `D:\WorldForge\tests` directory. No player files in fixtures.

Commit each verified checkpoint on the existing branch. Finish by writing **research/worldforge/CLAUDE_EXPEDITION_RESULTS.md**. Include commits, paths, commands, exit codes, executable and evidence hashes, measured results, faults caught, unresolved defects, a recommended first integration test and an explicit list of untouched systems. If time runs low, finish the current verification and report the first incomplete checkpoint. Follow D-04 for a verified fast-forward push to origin/worldforge/main. If the remote has moved incompatibly, preserve the local commits and report the divergence.
