# WorldForge evidence index

Exact measured values only. Heavy logs stay local (path + SHA-256); compact summaries here.

| Test / check | Commit | Environment | Command | Timestamp | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|---|---|
| Guard self-test | b3b4384 | Win 11, dev shell | `python -B scripts/guard_selftest.py` | 2026-12-11 14:58 | PASS | PASS | PASS | Haiku session log (not kept) |
| Guard assurance | b3b4384 | same | `python -B scripts/guard_audit.py` | 2026-12-11 14:58 | 5 OK | 5 OK | PASS | scratch `audit.log` (not kept) |
| Configure `windows-runtime` | b3b4384 | same | guarded `cmake --preset windows-runtime` | 2026-12-11 14:58 | exit 0 | exit 0, 5.9 s, peak commit 106 MB | PASS | scratch `configure.log` |
| Build `windows-runtime` #1 | b3b4384 | same, ~5 GiB available | guarded `cmake --build --preset windows-runtime --parallel 1` | 2026-12-11 14:58:50 | exit 0 | guard exit 125 after 32 s during a link | BLOCKED | READINESS_AUDIT §3 |
| Build `windows-runtime` #2 | b3b4384 | same | same | 2026-12-11 14:59:29 | exit 0 | guard exit 125 after 4 s during `runtime_tests.exe` link | BLOCKED | READINESS_AUDIT §3 |
| Python suite | b3b4384 | same | guarded `python -B -m unittest discover -s tests -v` | 2026-12-11 14:59 | all pass | 619 run: 588 pass, 6 fail, 25 skip; 1 class set-up error (9 not run) | FAIL (pre-existing causes) | READINESS_AUDIT §5, [KNOWN_FAILURES.md](KNOWN_FAILURES.md) |
| Engine binary smoke | b3b4384 | same | guarded `BobbinMill.exe --help` | 2026-12-11 (Opus) | exit 0 | exit 0, usage printed | PASS | this row |
| Binary integrity | b3b4384 | same | PE section check (PowerShell) | 2026-12-11 (Opus) | complete PE | `BobbinMill.exe`, `bobbin_probe.exe`, `streaming_tests.exe` complete; `runtime_tests.exe` 2 MiB zero-filled, no PE header | PARTIAL | READINESS_AUDIT §4 |
| Native CTest | — | — | — | — | — | — | NOT RUN | build incomplete |
