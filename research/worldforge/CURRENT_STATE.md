# WorldForge — current state

Read this first every session. Do not claim tests passed without evidence.

- Updated: 2026-12-11 (UK time)
- Owner-approved milestone: **M1b (D-17)** — implemented and passing its acceptance routes on D3D11 and D3D12; awaiting owner review (playable build: [PLAY_M1B.md](PLAY_M1B.md)). Proposed next: [M2_PROPOSAL.md](M2_PROPOSAL.md) (not started)
- Repository / branch: `github.com/azwoodd/gameengine`, branch `worldforge/main`; HEAD = the M1b records commit (see `git log`)
- Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`; `third_party/checkouts` is a junction to the V1.5 worktree's checkouts (D-16, read-only use). The V1.5 worktree and the protected V1.4 checkout are untouched.
- Data: `D:\WorldForge\` — `logs\` (builds, tests, WP0), `baseline\` (legacy synthetic world + benchmark reports and minidumps), `tests\m1b\` and `tests\m1b-perf\` (route and performance runs, deletable), `downloads\` (SQLite zip, Poly Haven material zips), `worlds\` (the launcher's default world is created here on first launch)
- Latest decisions: D-16, D-17, D-18 and A-12 accepted; T-19…T-22 and the T-08 outcome recorded; proposals P-006 (outcome), P-007, P-008 open ([DECISIONS.md](DECISIONS.md))
- Next owner gates: review the M1b build; approve or change M2 (region, downloads); P-007 and P-008 (existing-engine defects, separate from WorldForge)

## Next actions (ordered, bounded)

1. Owner plays the build ([PLAY_M1B.md](PLAY_M1B.md)) and reviews [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) §M1b.
2. On approval of M2: WP0 of [M2_PROPOSAL.md](M2_PROPOSAL.md) (region decision, licence review, download list for approval). Do not begin M2 implementation before that.
3. Independently, if the owner wants: P-007 (intermittent legacy crash) and P-008 (per-second hitch) as separate tasks.

## Last completed work

| Task | Result | Evidence |
|---|---|---|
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
- Running jobs: none
- Do not modify: protected V1.4 checkout, Manchester/Castlefield worlds and launchers, uncommitted user content, unrelated working systems.

## Links

[MASTER_PLAN.md](MASTER_PLAN.md) · [DECISIONS.md](DECISIONS.md) · [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) · [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md) · [ASSET_PROVENANCE.md](ASSET_PROVENANCE.md) · [KNOWN_FAILURES.md](KNOWN_FAILURES.md) · [PLAY_M1B.md](PLAY_M1B.md) · [M2_PROPOSAL.md](M2_PROPOSAL.md) · [systems/](systems/)
