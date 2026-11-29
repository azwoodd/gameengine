# Independent audit

Begin with the standalone checksum. Compare it to the downloaded archive using Get-FileHash -Algorithm SHA256. Open the archive as data. Check names for absolute paths, traversal, duplicate entries and unexpected binaries. Read STARTER_FILE_MANIFEST.json, recompute the hashes of the members and check that all declared sizes match. Read STARTER_AUDIT_REPORT.md before executing code.

| Entry | What to inspect |
|---|---|
| docs/FINAL_REQUIREMENTS.md and docs/IMPLEMENTATION_GATES.md | Check precedence, statuses, mandatory acceptance and eight-gate order. |
| schemas/, fixtures/golden/, engine/main.cpp | Validate shared geometry, coordinates, little-endian header, safe counts and negative cases. |
| tools/assetc/ | Check file bounds, identity, colour-space boundary, immutable objects and expected-parent checks. |
| scripts/guard.py and guard_selftest.py | Inspect suspended process launch, failure paths, kill-on-close, child cleanup and resource preflight. |
| blender_addon/, geo_worker/ | Check independent registration, no heavy GIS imports, basis, real-vs-synthetic labels. |
| dependencies/, assets/, LICENSES/ | Verify untested candidates, provenance and licence obligations. |
| docs/evidence/, tests/, benchmarks/ | Inspect original logs and run scoped reproductions. Native corruption tests skip if the reader has not been built. |
| CLAUDE.md, docs/decisions/ | Verify ownership and the first unresolved decision before handing over. |

Report each finding with severity, path, reproduction, impact, proposed correction and verification. A missing starter contract, misleading test statement or unsafe launcher blocks handoff. Planned engine features belong to their gate backlog. Return pass, conditional or fail and record the exact ZIP SHA. Do not promote a gate based on source inspection alone.
