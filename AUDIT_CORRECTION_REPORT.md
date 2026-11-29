# Bobbin Mill v0.2 · Final starter correction report

**Recommendation:** submit this commit for final independent audit. G0 remains partial. Clean dependency builds, backend selection and target hardware measurements are open.

**Baseline:** public azwoodd/gameengine main and the clean local checkout both resolved to 26dbdfbaddb5c54870b0d0dce91cbb14d7f1bf1f. Verified all 115 original manifest entries and the controlling PDF SHA-256 3821cad586937626e14a2da8df5eb53d4091d17babbdd3937c479bf7f8f439db. The correction branch is audit/starter-v0.2. The delivered bundle embeds its final commit and parent. No D: checkout or GitHub history was changed in preparing the delivery.

| Finding | Original issue | Correction and files | Regression evidence | Result and remaining work |
|---|---|---|---|---|
| A01 | Finite 1e308 produced a 306-digit cell ID | assetc.py, coordinates.hpp, grid.py, source/world/collection schemas. Inclusive ±2 billion metre extent, minimum 1 m cells, bounded int32 ownership. | test_data_audit, shared coordinates.tsv, native coordinate test | PASS for starter data. Future production binary cell writer and Blender publishing must use the same limits. |
| A02 | Morph and scene information could be dropped | assetc.py checks reachable node, transform, animation, primitive, extension and accessor semantics. docs/GLB_SUBSET.md defines the positions-only result. | Malformed GLB variations, native corrupted envelopes, actual Blender export | PASS for limited geometry profile. Full shaded import deferred to G1. |
| A03 | G1 depended on physics scheduled in G2 | Gate plan, tests, CLAUDE.md, dependencies and candidate manifest distinguish G0 preparation, G1 fixture shapes and G2 physics world. | Reviewed dependency schedule against eight-gate sequence | PASS for scheduling. Jolt integration and a validated pin remain open. |
| A04.1 | Copied mesh IDs could silently conflict | blender_addon, identity operator, Make Unique, docs and rebuilt package | Blender 5.3 duplicate objects, copied mesh, shared IDs, rename, copy/unique, linked data, persistence and re-registration | PASS on 5.3. Verify 4.5 LTS separately. |
| A04.2 | A subset could remove unrelated placements | revision.py and shared assetc helpers validate a merged immutable index. Missing full-snapshot records require explicit deletion. | Four Windows revision tests incl. two-collection updates, invalid/stale parents, corrupted rollback and legacy migration | PASS for bounded fixture store. Chunk publishing, multi-record transactions, live runtime swaps and power-loss testing remain G3. |
| A05.1 | CPU configuration had no readback or measurement | scripts/guard.py reads kernel rate and logs total process-group CPU. guard_audit.py uses a bounded tighter test cap. | guard-audit.txt, 1% configured, observed 1.26% over a short run | PASS for configuration/readback and short measurement. Sustained saturation at 60% was not measured. |
| A05.2–3 | Overlapping heavy tasks and descendants after parent exit | Terminate remaining job processes and wait for zero active processes while holding the mutex. Added active-process ceiling. | Independent launcher exclusion, normal parent exit leaving a child, timeout and live cancellation | PASS in one Windows session. Cross-session coordination remains outside this guard. |
| A05.4–5 | Fail-closed and orchestration evidence missing | Mocked create/assign/memory/CPU failures plus real cap, timeout and nonzero child return. scripts/build.ps1 runs both guard tests before builds. | guard-basic.txt, guard-audit.txt, blender-pressure.txt | PASS for tested paths. Mocked failures are distinguished from actual OS refusal. Recheck locally before expensive work. |
| A06 | Gate-level evidence insufficiently precise | REQUIREMENTS_TRACEABILITY preserves 79 rows and adds 25 individual acceptance IDs for gameplay, persistence, publishing, streaming, art/data and release. | Reviewed against final PDF pp.64–75; each new criterion has a procedure, gate and status | PASS for starter documentation. Integrated V1 acceptance remains NOT RUN. |

## Tests executed

Environment: Windows x64, MSVC 19.51, Blender 5.3.0, Python 3.12 x64, local DirectXTex and Pillow. Logs below are in docs/evidence/v0.2/. Historical v0.1 evidence stays in the parent directory. Commands listed as guarded used scripts/guard.py and absolute installed executable paths. No Windows 10 or Blender 4.5 result is inferred.

| ID / finding | Command | Expected and observed | Exit / status / log |
|---|---|---|---|
| GUARD / A05 | python -B scripts/guard_selftest.py; python -B scripts/guard_audit.py | Commit ceiling, timeout, child cleanup; 4 assurance tests including CPU rate, concurrent invocation, cancellation and fail-closed faults | 0, PASS, guard-basic.txt and guard-audit.txt |
| NATIVE / A01–02 | Guarded x64 developer shell: cmake --fresh --preset windows, cmake --build --preset windows, ctest --preset windows | Compile + link; both native tests pass | 0, PASS, configure.txt/build.txt/ctest.txt |
| SOURCE / A01–04 | python -B -m unittest discover -s tests -v | 20 passed incl. all 13 original tests, zero skips | 0, PASS, python.txt |
| SCHEMA / A01 | scripts/check_schemas.ps1 | Four real examples valid, valid lock shape accepted, malformed digest rejected | 0, PASS, schemas.txt |
| PIXEL / regression | python scripts/check_pixels.py; guarded texconv with frozen v0.1 settings | Three decoded channels checks passed; regenerated BC5/BC7 DDS files byte-identical | 0, PASS, dds.txt and conversion.txt |
| DCC / A02,A04 | Guarded Blender --background --factory-startup --threads 1 --python-exit-code 1 --python tests/blender_smoke.py | Stable identities, Make Unique, save/reopen, actual GLB→compiler→native probe | 0, PASS, blender-smoke.txt. An earlier attempt stopped under memory pressure with exit 125 (blender-pressure.txt). |
| EXT / A04 | Guarded Blender extension build, validate, install-file -r user_default -e with isolated profile | ZIP built, manifest parsed, extension installed and all three packaged files matched source | 0, PASS, blender-package.txt, blender-validate.txt, blender-install.txt |

## Limits and self-audit

Coordinate boundary and negative-floor tests exercise Python and C++; huge values fail. Geometry limitations are explicit. Jolt is still a candidate. Independent mesh IDs can conflict in an unvalidated Blender scene; validation diagnoses the conflict and Make Unique resolves it without altering other placements. Shared meshes retain their identity. The delta store checks all references before pointer replacement. Corrupt targets and stale parents leave the active revision usable.

Concurrent participating heavy jobs were excluded, real descendants were observed to exit and failed protections prevented worker execution. The guarantee applies to participating commands in one Windows session. Total machine CPU, physical RAM reserve, job commit and GPU resource usage remain distinct. No large dependency build was attempted.

New acceptance rows describe required V1 behaviour. They have no passing gameplay or GPU evidence yet. Existing golden geometry/DDS files and research PDF were preserved. The final delivery verifies archive member hashes against Git and the extension source independently; the bundle is suitable for a fast-forward update. Final independent review should inspect the tests and resource model before Claude enters G0. No gate has been promoted.
