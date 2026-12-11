# S17 — Tests, tooling and evidence

Status: Proposed. Applies from M1a.

## Purpose

Make every claim checkable cheaply: determinism, seams, persistence, performance and visual review, without long interactive sessions.

## Scope by milestone

- **M1a:** `forge_tests` CTest target; golden-hash fixtures; known-failure list; evidence index.
- **M1b:** scripted engine routes in WorldForge mode; fall-through detector; frame-time capture; screenshot sets.
- **M3+:** visual review packs (fixed cameras, before/after), owner approval records.

## Tools and rules

| Item | Rule |
|---|---|
| Unit tests | C++ `forge_tests` (no GPU, no data); Python tests for `geo_worker/forge` |
| Golden hashes | Stored in `tests/forge/golden/`; updating one requires a ledger entry saying why |
| Known failures | `research/worldforge/KNOWN_FAILURES.md` (created in M1a) lists the 7 pre-existing Python results by test ID; any other failure is a regression |
| Heavy jobs | Always through `scripts/guard.py`, one at a time, after `Test-Preflight.ps1` and an available-memory check (≥ 7 GiB proposed, READINESS_AUDIT §3) |
| Engine routes | Existing options: `--headless`, `--script ROUTE.json`, `--virtual-fps`, `--duration`, `--screenshot`, `--benchmark`, `--report`, `--camera-trace` (Confirmed via `--help`) |
| 1660-proxy preset | 1080p, MSAA 4×, shadow 1536, defined settings file; results labelled "proxy" — never a minimum-hardware pass |
| Visual approval | Owner only. Screenshots and metrics support, never replace, approval |
| Evidence | Each result in [EVIDENCE_INDEX.md](../EVIDENCE_INDEX.md): test, commit, command, environment, timestamp, expected vs actual, PASS/FAIL/PARTIAL/BLOCKED/NOT RUN. Heavy logs stay local with hashes |

## Measurable acceptance (M1a)

`forge_tests` passes in Debug and Release; legacy CTest and Python suite show no failures outside the known-failure list; every acceptance item in the M1a table has an evidence row.

## Dependencies

All systems.

## Risks

Tests that only pass on this machine → golden values for integer functions only; float outputs compared with tolerances across builds.

## Out of scope

CI servers, automated image-quality scoring as an acceptance criterion.
