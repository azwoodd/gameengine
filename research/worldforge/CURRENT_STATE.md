# WorldForge — current state

Read this first every session. Do not claim tests passed without evidence.

- Updated: 2026-12-11 (UK time)
- Owner-approved milestone: **M1a (D-01)** — implemented; awaiting owner review. Proposed next: [M1B_PROPOSAL.md](M1B_PROPOSAL.md)
- Repository / branch: `github.com/azwoodd/gameengine`, branch `worldforge/main` (from `74dc89a`); HEAD = the M1a records commit (see `git log`)
- Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine` (clean after the records commit). The V1.5 worktree is untouched.
- Data: `D:\WorldForge\` — `logs\` (all build and test logs), `tests\m1a\` (test scratch, deletable), `downloads\sqlite\` (verified SQLite 3.55.0 zip); `worlds\`, `caches\`, `saves\` empty
- Latest decisions: D-01…D-04, D-07, D-08, D-11, D-15, A-10, A-11 accepted; technical T-13…T-18 recorded ([DECISIONS.md](DECISIONS.md))
- Next owner gates: review M1a; approve M1b; D-16 (dependency junction); P-006 (miscompile investigation)

## Next actions (ordered, bounded)

1. Owner reviews M1a ([MILESTONE_LEDGER.md](MILESTONE_LEDGER.md)).
2. Resolve D-16, then (with ≥ 7 GiB available, heavy apps closed) one guarded `windows-runtime` build + runtime CTest + benchmark route on `worldforge/main`: the regression baseline still owed from M1a.
3. On M1b approval: work packages in [M1B_PROPOSAL.md](M1B_PROPOSAL.md), starting with the read-only engine study.

## Last completed work

| Task | Result | Evidence |
|---|---|---|
| M1a forge library: geodesy, frames, cube tiles, IDs, synthetic terrain, tile meshes, edits, world store, mesh cache | PASS — 40/40 `forge_tests`, 0 build warnings | `D:\WorldForge\logs\20261211-155832-hardening2-tests.log` |
| Clean rebuild + CTest, `windows` preset | PASS — 3/3 (`mesh_fixture`, `coordinates`, `forge_tests`) | `20261211-155324-ctest.log` |
| Golden values in a Debug build | PASS — equal to Release | `20261211-155324-debug-golden.log` |
| Python suite in this worktree | No new failures (619 run, 4 F, 1 E, 56 skipped; all known) | `m1a-python-suite.log`, [KNOWN_FAILURES.md](KNOWN_FAILURES.md) |
| Native runtime build + runtime CTest | **NOT RUN — blocked** (memory 6.1–6.6 GiB; no `third_party/checkouts` here) | MILESTONE_LEDGER M1a |

## Verification

- Environment: Windows 11, Ryzen 7 5800, 16 GB, RTX 3070; MSVC 19.51.36246, CMake 4.2.3, Ninja; every job under `scripts/guard.py` (test jobs capped at 1.5 GiB, T-17)
- Measurements: [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md) M1a, S18 tile table, S6 store table
- Frame / RAM / VRAM in the game: NOT RUN (M1b)
- Visual review: none (M1a is headless)
- Known failures: 7 Python results, all pre-existing

## Resume and rollback

- Resume: read this file, then MILESTONE_LEDGER M1a, then M1B_PROPOSAL.
- Build/test commands: MILESTONE_LEDGER M1a "Reproduce".
- Last accepted checkpoint: `c10af48` (code) plus the records commit; pushed to `origin/worldforge/main`.
- Rollback: WorldForge is additive (root `CMakeLists.txt` has one `add_subdirectory(engine/forge)` line); removing that line and the new folders restores the previous build exactly.
- Running jobs: none
- Do not modify: protected V1.4 checkout, Manchester/Castlefield worlds and launchers, uncommitted user content, unrelated working systems; do not run `runtime_tests.exe` in the V1.5 worktree until it is relinked.

## Links

[MASTER_PLAN.md](MASTER_PLAN.md) · [DECISIONS.md](DECISIONS.md) · [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) · [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md) · [ASSET_PROVENANCE.md](ASSET_PROVENANCE.md) · [KNOWN_FAILURES.md](KNOWN_FAILURES.md) · [M1B_PROPOSAL.md](M1B_PROPOSAL.md) · [systems/](systems/)
