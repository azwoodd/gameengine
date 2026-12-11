# WorldForge milestone ledger

One section per milestone: scope, approved acceptance tests, changes, commit IDs, blockers, next steps, reproducible commands and evidence.

## M0 — Plan

- **Scope:** readiness audit, master plan, 18 system plans, contracts, decisions, first-milestone proposal. Documentation only, inside `research/worldforge/` (A-07).
- **Status:** delivered for owner review 2026-12-11; awaiting D-01.
- **Changes:** new files `READINESS_AUDIT.md`, `MASTER_PLAN.md`, `M1A_PROPOSAL.md`, `DECISIONS.md`, `CURRENT_STATE.md`, `MILESTONE_LEDGER.md`, `EVIDENCE_INDEX.md`, `ASSET_PROVENANCE.md`, `KNOWN_FAILURES.md`, `systems/*.md`; an amendments note appended to `ENVIRONMENT_BASELINE.md`.
- **Commits:** local commit on `bobbinmill/v1.5` (see `git log -- research/worldforge`); not pushed (push policy D-04 open).
- **Commands used (read-only or guarded):**
  - `python -B scripts/guard.py --timeout 60 --memory-mib 1024 -- <abs>\BobbinMill.exe --help` → exit 0
  - `ninja -C build\windows-runtime -n -d explain` (dry run)
  - memory sampling with `Get-Counter` and `Get-Process`
- **Blockers:** none for planning. M1a needs D-01, D-02, D-03 and ~7 GiB available memory for the baseline build.
- **Next:** owner review; then M1a.

## M1a — Contracts

Not started.
