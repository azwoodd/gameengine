# WorldForge — current state

**Tonight's work: [the first playable survival game](PLAYABLE_SURVIVAL_PLAN.md)** (13 December 2026). What was found on six real landings, what to build in order, what to leave alone and three tested pieces to copy.

**Next GPT agent, start with [Claude's gameplay results](CLAUDE_GAMEPLAY_RESULTS.md)** (13 December 2026). Gathering, crafting, fires, water, rest, log handling, ropes, hanging trees, building by hand and wildlife are tested headless and wait to be connected. The live game does not use them yet. [FIELD_TRIAL.md](FIELD_TRIAL.md) has the brief. After that the work returns to the original Codex agent.

**Play the new expedition** using [play_survival.cmd](../../scripts/worldforge/play_survival.cmd). Read [controls, scope, save decision and verification](EXPEDITION.md). [Claude's tree results](CLAUDE_TREE_RESULTS.md) have been integrated into this opt-in mode. M2 accuracy and owner visual review remain open. Codex owns the character, art and gameplay integration. The earlier nature pilot below is still available.

**Codex, start with [Claude's atlas results](CLAUDE_ATLAS_RESULTS.md).** The globe, item wheel, survival state, landing comparison and timber cut lists are tested and wait for integration.

Claude's earlier [nonvisual expedition assignment](CLAUDE_EXPEDITION_HANDOFF.md) covers save recovery, continuity between landings and timber accounting. For M2 start with the [ground comparison](EA_GROUND_VALIDATION.md) and [Loweswater visual plan](LOWESWATER_VISUAL_PLAN.md). [Claude's report](CODEX_HANDOFF_FROM_CLAUDE.md) describes the earlier two-tile bake. D-29 and D-30 cover the parallel visual pilot and EA acquisition.

**Play the opt-in nature pilot** using [play_loweswater.cmd](../../scripts/worldforge/play_loweswater.cmd). The local world is `D:\WorldForge\worlds\loweswater-nature`. Version 2 of the visual package is pinned at `67e75d57…8388` over the existing M2 pack. Both backends passed spawn and four camera views. The test copy passed the three new refusals and a cross-backend terrain edit restart. See [evidence](EVIDENCE_INDEX.md) for paths. Trees, ground cover and water are visual. The player can edit the ground but cannot harvest or clear vegetation yet.

- Updated 2026-12-12 afternoon. M2 remains open.
  - Items 1–9 and O1 are verified. Only items 1–4 supply production inputs.
  - **Current ground pack: `c11b4e53…73bd`** (`D:\WorldForge\tests\m2-ground-south-C`, baked twice, byte-identical, 644 tiles). It uses both canopy tiles: 031311031 and the D-28 southern tile 031311033.
    - Against the northern-only pack, UNKNOWN cells fall from 3,171 to 278 (built-up only).
    - α moves from 0.504 to 0.532.
    - Worlds pass on both backends, the views pass, streams still fail at 25.5 %.
  - Earlier northern-only packs: `75f6ead2…` (A/B), `e5475677…` (D/E) and `29b7343a…` (F, the same tiles with the two-tile configuration hash).
  - Relief classes evaluated on the real bake ([RELIEF_VALIDATION.md](RELIEF_VALIDATION.md)):
    - classes and blend weights PASS: transitions at least 96.7 m wide, against ≥ 60 m required;
    - the baked ground has no sub-30 m geometry (reconstruction is off), so no class relief was added;
    - 60 m RMSE passes at 3.0913 m. Local slope changes and spectral slopes fail their bands. Some small classes have no clean spectral patches.
  - Performance against matched M1b settings ([M2_PERFORMANCE.md](M2_PERFORMANCE.md)), RTX 3070:
    - frame times equal to the synthetic world on both backends;
    - both 300 s Loweswater soaks pass at 0.01054 mm after `1cb3a28`, against the original 0.1 mm limit;
    - the durable-save tail is intermittent and appears in both worlds (one synthetic D3D12 run reached 207 ms).
  - The environment material library has been verified read-only ([MATERIAL_LIBRARY_INVENTORY.md](MATERIAL_LIBRARY_INVENTORY.md)):
    - files match their listings, 0 problems;
    - all CC0;
    - no candidates found for bracken, heather, peat or bog, or dry-stone wall; slate and scree are thin.
  - The Loweswater world passes on D3D11 and D3D12 (RTX 3070): refusals, edit, walk, save, identical restart, substitution refused.
  - The four views pass on both backends. Aaron has not yet reviewed the visuals.
  - Holme Wood is confirmed by WorldCover and canopy coverage. Spawn candidate 1 is the world anchor.
  - Canopy mask reading settled for both tiles: 0 is valid, by WorldCover evidence, checked tile by tile, and approved by the owner for this dataset only ([CANOPY_MASK_EVIDENCE.md](CANOPY_MASK_EVIDENCE.md), `tools/worldforge_bake/canopy_mask.json`). GDAL's general convention is unchanged.
  - The pinned pack uses α = 0.532. A validation-only candidate at the upper bound of 1.0 improved the eastern Holme Wood holdout. See the comparison before deciding whether to rebake.
  - The stream target fails on the current bake (25.5 % against ≥ 90 %).
  - O1 acquired and inspected (validation only). It includes a superficial layer: 25 ha of peat in the play square, where the relief classes find almost no wet ground.
- Repository `github.com/azwoodd/gameengine`, branch `worldforge/main`. M1b completed by automated routes, owner manual acceptance partial. Launcher fix `fa62dbb`.
- Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`; `third_party/checkouts` is a junction to the V1.5 worktree's checkouts (D-16, read-only use). The V1.5 worktree and the protected V1.4 checkout are untouched.
- Data: `D:\WorldForge\` — `logs\` (builds, tests, WP0), `baseline\` (legacy synthetic world + benchmark reports and minidumps), `tests\m1b\` and `tests\m1b-perf\` (route and performance runs, deletable), `downloads\` (SQLite zip, Poly Haven material zips), `worlds\` (the launcher's default world is created here on first launch)
- Decisions D-20 through D-30 record the owner's current direction. Limited rendering changes apply to the opt-in nature pilot. P-007, P-008 and P-009 remain separate.
- See [M2 offline evidence](M2_OFFLINE_CHECKS.md) for guarded fixture checks and outstanding gaps.

## Next actions

1. Review the pilot from spawn, shore, smooth, rolling and steep viewpoints with the owner. Keep the unmodified M2 views as controls.
2. Check the canopy candidate on a separate bake. Investigate drainage independently of the OS reference and test bounded zero-mean relief. Preserve the failed targets and retain the unchanged synthetic world.
3. Require explicit approval before expanding the pilot into resource gameplay, wider terrain or additional datasets.

## Last completed work

| Task | Result | Evidence |
|---|---|---|
| M2 afternoon (Claude Code): southern canopy tile 031311033 acquired, its mask checked on its own, baked twice and run through streams, relief, worlds and views | Mask zero_valid on its own evidence; two fixes were needed (site outside the tile; ragged footprint MultiPolygons), each with a test seen failing first. Bakes C = D byte-identical; the northern-only regression F matches D in every tile. Worlds and views PASS on both backends; streams FAIL at 25.5 % | [EVIDENCE_INDEX](EVIDENCE_INDEX.md#m2-southern-canopy-tile-031311033-by-claude-code-2026-12-12-afternoon) |
| M2 midday (Claude Code): canopy mask reading checked against WorldCover and configured per dataset; relief classes; performance against M1b; material library inventory | Mask: zero_valid at every site. Classes PASS; EA comparisons BLOCKED. Performance equal on both backends; seam check FAIL in the Loweswater soak. Library 0 problems, all CC0, category gaps listed | [EVIDENCE_INDEX](EVIDENCE_INDEX.md#m2-relief-classes-material-library-and-performance-by-claude-code-2026-12-12-midday) |
| M2 real bake (Claude Code): item 4 inspected and used; real canopy-corrected pack baked twice; Loweswater world and views on both backends | Bakes byte-identical; world PASS and views 4/4 on D3D11 and D3D12; streams 23.1 % (FAIL, reported) | [EVIDENCE_INDEX](EVIDENCE_INDEX.md#m2-real-canopy-bake-by-claude-code-054b24d3c08045-2026-12-12-morning) |
| M2 overnight (Claude Code): pack reader and terrain pin, canopy pipeline, bake driver, lake-outlet hydrology, stream validation, world and view runners, items 7–9 | Dry-run world PASS on D3D11 and D3D12; smoke bakes byte-identical; streams 15.3 % (FAIL, reported) | [EVIDENCE_INDEX](EVIDENCE_INDEX.md#m2-overnight-work-by-claude-code-e6d29255f52fc9-2026-12-12) |
| M2 WP1 recovered on the original checkout, Python and freshly linked C++ bridge | 17/17 checks passed on fixtures. Live acquisition started separately | [Integrated checks](M2_OFFLINE_CHECKS.md#integrated-checks) |
| WP0 baseline: dependency integrity, runtime build + CTest, materials (P-005), legacy world publish, D3D11/D3D12 benchmarks | PASS (legacy D3D11 crash 2 of 3 runs: pre-existing, P-007) | MILESTONE_LEDGER §M1b WP0 |
| Brush coalescing and backpressure | 0 of 107 held-stroke ops refused (was 196 of 200 refused in the stress test) | forge_tests, T-19 |
| Runtime integration: opt-in mode, streaming, rendering, Jolt collision, character and camera, brushes, journal, launcher | PASS | MILESTONE_LEDGER §M1b |
| Acceptance routes A–E, D3D11 and D3D12 (final build) | PASS: 57/57 checks per backend; restart identical; crash recovers the last durable op | `D:\WorldForge\tests\m1b\*\summary.json`, `evidence/m1b/` |
| Performance (RTX 3070 only) | 359–360 fps at 1600×900; p95 5.05–5.33 ms; 0 frames > 33 ms; edit visible p95 82–84 ms, durable p95 37–38 ms | `evidence/m1b/perf-*.json` |
| Mesh vs heightfield collision | Mesh kept (0.6 mm vs 42–65 mm error) | `evidence/m1b/collision_bench.json` |
| Native CTest (`windows-runtime`), final build | 6/6, 0 build warnings | `D:\WorldForge\logs\20261211-215938-m1b-final-ctest.log` |
| Python suite | 628 run, 4 failed (all recorded: P-003, P-004, P-009, protected Castlefield store), 0 errors; P-005 fixed 3 failures + 1 error; my 9 encoding-guard regressions fixed | `D:\WorldForge\logs\m1b-python-suite.log`, [KNOWN_FAILURES.md](KNOWN_FAILURES.md) |

## Verification

- Environment: Windows 11, Ryzen 7 5800, 16 GB, RTX 3070; MSVC 19.51.36246, CMake 4.2.3, Ninja; every build, test and engine run under `scripts/guard.py` (one heavy job at a time, one build worker)
- Visual review: screenshots in `evidence/m1b/` are actual engine frames; the owner is the sole approver of visual quality (A-06)
- Not measured: GTX 1660 / RTX 3050 class hardware (D-15)
- Known failures: [KNOWN_FAILURES.md](KNOWN_FAILURES.md) (Python list, P-007 crash, P-008 hitch)

## Resume and rollback

- Resume: read this file, then MILESTONE_LEDGER §M1b, then M2_PROPOSAL.
- Rebuild: `. .\scripts\windows\Enter-DevShell.ps1`, then guarded `cmake --preset windows-runtime` and `cmake --build --preset windows-runtime --parallel 1`, then `ctest --preset windows-runtime`.
- Re-verify: `python -B scripts/worldforge/m1b_routes.py --out D:\WorldForge\tests\m1b --backend d3d11` (and `d3d12`); performance: `python -B scripts/worldforge/m1b_perf.py --out D:\WorldForge\tests\m1b-perf --backend d3d11`.
- Rollback: WorldForge stays additive. The engine changes are `engine/app/WorldForgeRuntime.*`, the `--worldforge` blocks in `main.cpp` (each guarded by `wf`), the 4-line `World::external_collision_ready` hook and two CMake target lines; reverting those files to `7efae01` restores the previous runtime exactly.
- Recheck current workloads before guarded jobs. Blender and the environment collector are separate.
- Do not modify: protected V1.4 checkout, Manchester/Castlefield worlds and launchers, uncommitted user content, unrelated working systems.

## Links

[MASTER_PLAN.md](MASTER_PLAN.md) · [DECISIONS.md](DECISIONS.md) · [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) · [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md) · [ASSET_PROVENANCE.md](ASSET_PROVENANCE.md) · [KNOWN_FAILURES.md](KNOWN_FAILURES.md) · [PLAY_M1B.md](PLAY_M1B.md) · [M2_PROPOSAL.md](M2_PROPOSAL.md) · [systems/](systems/)
