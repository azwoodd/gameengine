# WorldForge — current state

Read this first every session. Do not claim tests passed without evidence.

- Updated: 2026-12-11 (UK time)
- Owner-approved milestone/scope: **NONE — planning only until approval** (M1a proposed: [M1A_PROPOSAL.md](M1A_PROPOSAL.md))
- Repository / branch / HEAD: `github.com/azwoodd/gameengine`, `bobbinmill/v1.5`; planning docs committed locally on top of `b3b4384` (see `git log`)
- Base SHA / protected reference: `b3b4384` (remote tip at session start); research baseline `4baa5db`
- Worktree status: clean after the planning commit
- Active WorldForge world / cache / save / build paths: none yet (proposed `D:\WorldForge\`, D-02)
- Latest approved decisions: A-01…A-09 ([DECISIONS.md](DECISIONS.md))
- Next owner gate: **D-01 approve M1a** (with D-02, D-03)

## Next actions (ordered, bounded)

1. Owner answers D-01 (then D-02, D-03, D-04, one at a time).
2. On approval: create branch `worldforge/main` and its worktree; record HEAD; copy KNOWN_FAILURES into the test notes.
3. With ≥ 7 GiB available memory: one guarded full runtime build + CTest + Python suite to re-establish the regression baseline (READINESS_AUDIT §7).
4. Implement M1a work packages WP1–WP7 in order (MASTER_PLAN §10).

## Last completed work

| Task | Result | Evidence |
|---|---|---|
| Read handover, CLAUDE.md, engine core (World, Renderer, Physics, Save, AssetManager, Math), Jolt heightfield header | PASS | This session's notes in READINESS_AUDIT and system plans |
| Guard exit-125 investigation | PASS (cause: available memory < 4 GiB during links; timeout ruled out) | [READINESS_AUDIT.md](READINESS_AUDIT.md) §3 |
| Test failure analysis and totals | PASS (588 passed, 6 failed, 25 skipped, 1 class error with 9 tests not run; causes classified) | READINESS_AUDIT §5 |
| Binary check | `BobbinMill.exe` usable; `runtime_tests.exe` corrupt (partial link) | READINESS_AUDIT §4 |
| Master plan, 18 system plans, decisions, M1a proposal | PASS (documents) | [MASTER_PLAN.md](MASTER_PLAN.md), [systems/](systems/) |

## Verification

- Environment: Windows 11, Ryzen 7 5800, 16 GB, RTX 3070; toolchain in [handover/TOOLCHAIN.md](handover/TOOLCHAIN.md)
- Guard: self-test and audit passed 2026-12-11; builds need ~7 GiB available
- Regression: Python 588/6/25 (+1 set-up error) — see [KNOWN_FAILURES.md](KNOWN_FAILURES.md); native CTest NOT RUN (build incomplete)
- Frame / RAM / VRAM: NOT RUN
- Visual review: none yet
- Known failures: 7 Python results, all pre-existing (KNOWN_FAILURES.md)

## Resume and rollback

- Resume: read this file, then MASTER_PLAN §2 and §4, then the system plan for the active work.
- Last accepted checkpoint: none (planning)
- Running jobs: none
- Do not modify: protected V1.4 checkout, Manchester/Castlefield worlds and launchers, uncommitted user content, unrelated working systems; do not run `runtime_tests.exe` until it is relinked.

## Links

[MASTER_PLAN.md](MASTER_PLAN.md) · [DECISIONS.md](DECISIONS.md) · [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) · [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md) · [ASSET_PROVENANCE.md](ASSET_PROVENANCE.md) · [READINESS_AUDIT.md](READINESS_AUDIT.md) · [systems/](systems/)
