# Claude, prepare the tree interaction systems

Aaron wants to punch a tree repeatedly with empty hands, watch it fall, then gather the timber. While I am away, deliver the **headless engineering proof** below. I will handle the player-facing work on my return. Work independently in this order. Return tested code, measurements and a short integration note. Finish at the last verified checkpoint if time runs out.

## Boundary for this assignment

Start from the current tip of `worldforge/main` in `C:\Users\Work\.codex\worktrees\worldforge\gameengine`. The last playable checkpoint was `11967f3`. Expect later planning commits. Verify branch, status, current jobs, disk and free memory. Preserve newer work. No checkout, new worktree, reset, clean, force push or merge. The current brief supersedes the earlier overnight task list for this assignment.

**Make zero visual changes.** Leave `engine/app`, `engine/render`, `engine/gameplay`, `engine/anim`, physics integration, shaders, lighting, water, vegetation placement, camera, inputs, UI, sound, animation, characters, Blender, art and every launcher alone. Leave the playable world, all existing saves, packs, textures and test evidence untouched. No GUI, games, screenshots, downloads, dependencies or expenditure. No live save migration or change to the production terrain journal. This is isolated preparation for M3 and M4, with no change to what Aaron sees or plays.

Use new C++ files in `engine/forge/ecology/` and, if useful, `engine/forge/gameplay/`, focused tests in `tests/forge/`, minimal wiring in `engine/forge/CMakeLists.txt`, and notes in `research/worldforge/`. Keep experimental persistence in the test target. Preserve existing golden fixtures. Read [current state](CURRENT_STATE.md), [A3–A7](MASTER_PLAN.md), [S3](systems/S03-ecology-overgrowth.md), [S6](systems/S06-world-state-persistence.md), [S7](systems/S07-clearing-regrowth.md), [S8](systems/S08-items-crafting.md) and D-20–D-30. The [next-stage plan](LOWESWATER_NEXT_STAGE.md) assigns later work to Codex.

## 1. Establish a stable identity for each possible tree

- Read `WorldForgeNature::scatter` as a reference. Its draw vectors, material variants, camera distance and current visual scale are unsuitable as persistent keys. A 128 × 128 interval tile currently tests one candidate per 2 × 2 stratum. For the pilot fixture use zero-based index `(j / 2) * 64 + (i / 2)`, assigned **before** acceptance. Leave the visual RNG and its call order alone.
- Preserve the existing three-argument `forge::site_id` and its golden values. A5 also needs world seed, species group and generator major. Add a separate versioned natural-site key using the established integer hashing primitives, explicit ordered fields and a distinct domain. Use a fixed woody group independent of cosmetic species variants. Exclude generator minor, density, current position, LOD and frame time. Record the full identity tuple for diagnostics and reject conflicting tuples sharing a digest.
- Use the canonical owning tile and immutable candidate coordinates. Anchor in ECEF doubles with orientation per A3. Keep dimensions in physical units, independent of mesh bounds or rendering. Derive the root height from the same terrain triangle after a brush edit. Never reassign a felled site's identity to a neighbour. Use synthetic fixtures and the existing lattice implementation. Avoid a second implementation of the visual scatterer.
- Show a sorted digest and counts for a 250 m square stand with a halo, including a tile corner. Prove repeatability under changed iteration order, tile eviction, different display densities, a minor generator bump and a local terrain edit. Include one cube-face boundary test. No duplicate owners or missing edge sites. A major or seed change must be distinguishable.

**Checkpoint 1** should include deterministic test vectors and the identity contract. Commit after the focused tests and existing identity tests pass.

## 2. Prove the empty-hand interaction as a pure simulation

Use scripted player poses and fixed simulation ticks. All initial constants are editable test values. Use an eight-contact tree and a 0.5 s minimum interval for the first fixture. Final timing, reach and balance belong to playtesting.

1. Resolve the nearest eligible trunk by finite trunk geometry, reach from the character and unobstructed line of sight. Accept an injected blocker distance so the tests need no renderer or Jolt. Break ties deterministically. Test misses, behind-player targets, range limits, blocking terrain, a nearer tree and crossing a tile edge.
2. One swing ID may produce at most one accepted contact. At the contact tick revalidate the intended target, distance and eligibility. Reject stale, duplicate, too-early or cancelled requests. Never transfer a missed hit to the next tree. The first seven valid contacts accumulate damage on that tree alone.
3. The eighth enters **falling** exactly once. Emit one event with source ID, pivot, physical dimensions, direction and start tick. Use a deterministic direction away from the actor on the local tangent plane, with a defined fallback for degenerate vectors. Leave visible motion, rigid bodies, impacts and sound to me.
4. A separate, idempotent settlement event records a final pose, leaves a stump and makes the downed stem harvestable. Supply the pose from a fixture for now. A delayed or repeated settle cannot create another stem. Collection while standing or falling must fail.
5. A distinct gather command transfers stock once. Preserve species, dimensions, source site, piece IDs and a balance of recovered material, remainder and waste in integer units. A full inventory leaves the stock recoverable. No award for the last punch. Leave stump and root removal for a later action.
6. Output one concise machine-readable event trace. Repeat identical commands at 30, 60 and 144 display frames per second with the same simulation tick schedule. Compare state hashes, event counts and recovered stock. Ensure simultaneous final hits or gather requests cannot double-pay.

**Checkpoint 2** should take one tree from standing through partial damage, falling, downed and gathered. Keep standing neighbours unchanged. Test invalid transitions as thoroughly as the happy path.

## 3. Prove recovery on disposable data

The real `WorldStore` has schema 1, brush operations and terrain hashes. Keep that format intact. Use the vendored SQLite and a **test-only** fixture in a fresh folder under `D:\WorldForge\tests`. Mirror S6's single writer, versioned operations, atomic log plus materialised records and committed hash checks. Do not introduce a second shipping database or a runtime loader. Write a short proposal for eventual integration with `WorldStore` and `EditJournal`.

- Reopen after partial hits, immediately after the final hit, after settling and after collection. Rehydrate the recorded fall once. Replayed events must reuse recorded entity identifiers and poses. Follow the project's UUIDv7 convention for owned entities. Inject deterministic IDs in fixtures.
- Interrupt a child process at pre-commit and post-commit points in felling and gathering. After recovery require either the complete previous state or the complete next state, with log, materialised rows and replay hash agreeing. Retrying must preserve the timber balance. Test malformed records, incompatible major versions and a minor upgrade with a felled tree.
- Delete only disposable caches created by the test itself. Regenerate the stand and show the harvested tree stays absent, the stump remains and inventory is unchanged. Report storage per touched site and time for replay and reopen. Do not infer a production performance guarantee.

**Checkpoint 3** should demonstrate crash recovery and explicitly identify the remaining live integration work. If time is tight, prioritise the first two checkpoints, then prove restart before crash injection.

## 4. Optional numerical work only

After the tree proof passes, prepare a read-only shoreline diagnostic under `tools/worldforge_bake/` with synthetic tests. Use the pinned production analysis fields, local coordinates and lake mask. Report signed shore distance in metres (positive on land), height above the lake in the same vertical datum, slope, wetness, confidence and sample spacing along at least three bank transects. Include a steep bank, a gentle bank and a tile crossing. Test sign, continuity, missing data and the 4 m resampling limit. Output JSON or CSV under a fresh tests folder. No texture generation, masks for the game, visual weights, colour choices, lake edits or invented water depths. Never pipe validation data into the game. Leave the 25.5% stream result and 90% target untouched.

## Run and return

Use the existing guard unchanged. One heavy job globally, one build worker, below 89% total CPU and RAM, at least 4 GiB physical free and about 7 GiB before a heavy runtime build. Hard maxima are 60% job CPU, 6 GiB job commit and 3,600 seconds. Stop on pressure or failed guard assurance. Never terminate other applications. Protect legacy worlds, Manchester, Castlefield, `geo_worker`, `third_party/checkouts`, the asset library and Blender work. Use the existing developer shell. Run the guard self-test and audit separately because they own their guards. Example for the standalone target follows.

```powershell
$py = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe"
$cm = (Get-Command cmake.exe).Source
$tests = (Join-Path $PWD 'build\windows\engine\forge\forge_tests.exe')
$tmp = Join-Path 'D:\WorldForge\tests' ('trees-' + [guid]::NewGuid())
& $py -B scripts\guard_selftest.py
if ($LASTEXITCODE) { throw 'guard self-test failed' }
& $py -B scripts\guard_audit.py
if ($LASTEXITCODE) { throw 'guard audit failed' }
& $py -B scripts\guard.py --timeout 900 --memory-mib 1024 --cpu-percent 25 -- $cm --build --preset windows --target forge_tests --parallel 1
if ($LASTEXITCODE) { throw 'build failed' }
& $py -B scripts\guard.py --timeout 900 --memory-mib 1024 --cpu-percent 25 -- $tests --golden tests\forge\golden\m1a_golden.txt --tmp $tmp
if ($LASTEXITCODE) { throw 'tests failed' }
```

Use focused filters while iterating and run the complete native forge suite before calling a checkpoint verified. Never regenerate M1 goldens. Keep heavy output local. Follow D-04 for verified commits and a fast-forward-only push at the end. Stop on unexpected divergence. Leave `research/worldforge/CLAUDE_TREE_RESULTS.md` with commits, changed paths, measured evidence and hashes, failures, one event trace, the eventual integration points and the first remaining test. End there. Do not spend spare time on visual improvements.
