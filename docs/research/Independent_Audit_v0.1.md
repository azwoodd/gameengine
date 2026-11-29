# Bobbin Mill — independent starter audit

**Verdict: CONDITIONAL PASS — appropriate architecture and starter, not unconditional implementation approval.** Resolve A01–A03 in a narrow pre-G0/G1 correction pass, rerun the original tests, then proceed. A04–A06 are requirements for the named gates. No project or GitHub files changed. This is an audit of a starter, not an assertion that V1 is functional.

## Audited baseline

- Repository: https://github.com/azwoodd/gameengine
- Commit: `26dbdfbaddb5c54870b0d0dce91cbb14d7f1bf1f` (main)
- Git tree: `2c6bd90c447c9621279c81af3144b1b7d42b59a5`. Reconstructed from all 116 ZIP members using Git; exact tree match.
- ZIP SHA-256: `38ae7d65b735fb7e0fad744e62d31021e57f3a2ed0d946206b3195f14ba14e85`.
- Manifest: all 115 listed file sizes and SHA-256 hashes matched; only intentionally excluded manifest itself.
- Research PDF SHA-256: `3821cad586937626e14a2da8df5eb53d4091d17babbdd3937c479bf7f8f439db`; embedded PDF identical to uploaded reference. Controlling baseline physical pages 64–75.
- Blender starter ZIP: Python and TOML match source; GPL text matches after CRLF/LF normalization.

## Independent execution in Linux audit environment

- `python -B -m unittest discover -s tests -v`: 13 discovered, 11 passed, 2 skipped (Windows native mesh and Windows revision writer).
- `g++ -std=c++20 -Wall -Wextra -Wpedantic tests/coordinates.cpp -o /tmp/owe_coordinate_test` followed by `/tmp/owe_coordinate_test fixtures/golden/coordinates.tsv`: exit 0.
- Python jsonschema Draft 2020-12: seven schema definitions and four supplied examples valid.
- `python -B scripts/check_pixels.py`: base, ORM and normal stored channels pass independent CPU decoding of supplied DDS files. Not a GPU or real-material test.
- Additional temporary negative tests: empty default GLB scene accepted; morph target and nonzero node weight silently ignored; finite position 1e308 accepted and produces a 306-digit cell coordinate. These are new negative findings, not original regression failures.
- Windows logs in docs/evidence/ report two native CTests, 13 Python tests, Blender 5.3 export/installation, real 4x4 DirectXTex conversion and guard tests. Those are supplied evidence, not independently rerun here. No Windows, GPU, real GIS, live engine or dependency integration benchmark was run in this audit.

## Findings and required corrections

### A01 — Major; before G1 contract freeze: bounded coordinate contract
`tools/assetc/assetc.py` lines 135–136 and 160–170, `schemas/source.schema.json`, `world/coordinates.hpp`.
A finite position of 1e308 is accepted; cell owner has 306 digits, which cannot be represented in a conventional signed native cell key. C++ returns double cell components, rather than a defined integral key. Specify one signed integer representation (e.g. int64), explicit project extent/coordinate and cell range checks before conversion, and matching Python/C++ tests for limits and rejection. Preserve working basis conversion and negative floor behaviour. Also validate consistent chunk/cell sizes and fixed H0 for real-data publish. No need to change current fixture bytes if valid under the limits.

### A02 — Major; before G1 contract freeze: unsupported GLB semantics silently accepted
`tools/assetc/assetc.py` lines 83–115. In temporary copies of the golden GLB, removing nodes from the scene and introducing morph targets with nonzero node weights both still yielded the original four vertices. The narrow mesh reader is correctly described as a fixture subset, but must reject unsupported meaningful geometry changes instead of silently compiling them. Validate scene/node reachability, reject morph targets/weights and unsupported geometry-affecting extensions, check integer offsets/counts and valid accessor alignment. Add regression fixtures; explicitly document attributes intentionally ignored in the positions-only profile. Use cgltf for production ingest as planned; do not rewrite working OWPK reader without need.

### A03 — Major; before gate execution plan frozen: G1/G2 collision dependency ordering
`docs/IMPLEMENTATION_GATES.md` G1 requires Jolt shape comparison; `docs/DEPENDENCIES.md` and `dependencies/candidates.json` schedule Jolt at G2, which requires G1. Move only the minimal offline Jolt collision cooking/shape-validation dependency proof into G1 (or explicitly define G1 neutral collision proof and adjust its evidence requirement through an ADR). Full runtime physics remains G2. Clarify G0 lock covers its required dependencies and is extended per gate, rather than requiring future untested libraries to be locked as validated.

### A04 — Major; G3 publishing / asset identity
`blender_addon/__init__.py` lines 15–28 checks duplicate placement IDs but not distinct mesh datablocks carrying the same asset ID. Blender copies can inherit custom properties; Make Unique needs a deliberate identity policy. Validate UUIDs and asset-ID ownership, preserve intentional shared datablocks, and assign fresh IDs to unique copies without changing original IDs. Add Blender tests for duplicate object, linked mesh, copied mesh, rename, repeated assignment and deliberate Make Unique. Current shared-mesh test is useful; retain it. `tools/assetc/revision.py` is a private fixture store, not production publication: it writes a complete replacement index, and verify checks payload hashes, not full placement semantics. Before real publishing implement validated merge/delta ownership, safe paths/reparse-point policy and crash/revision recovery. No deletion of unchanged collections on incremental publish.

### A05 — Major; G0 resource assurance on target Windows
`scripts/guard.py` lines 80–125 and `scripts/guard_selftest.py`. Positive: suspended process creation, job assignment before resume, job-wide commit ceiling, CPU cap, 4 GiB preflight/polling and kill-on-close; supplied test logs confirm limited tests. Gap: named Local mutex is session-scoped and only participating commands use it; parent completion and job-handle closure do not themselves prove descendants have finished before next launch. Add tests for second concurrent guarded invocation, parent success leaving descendants, cancellation, sustained CPU rate and cleanup before admitting another heavy job. Use one Windows session and one participating heavy command until cross-session coordination is proven. Guard all expensive downloads/builds/geo/Blender/texture/benchmark operations; no unguarded fallback. Keep original safety defaults. Do not run the heavy pipeline until G0 guard checks pass on the user's actual machine.

### A06 — Major; requirements acceptance coverage before G6/G7
`docs/REQUIREMENTS_TRACEABILITY.md` maps 79 gate bullets but repeats gate-level tests instead of atomic criterion status. Add explicit acceptance IDs for native camera collision, falling/landing, configurable four-wheel handling, persistent door state, time/settings recovery, direct publish preview, provenance and the minimum-spec benchmark; ensure every mandatory item on PDF pp. 64–73 is tested, not only gate headings. Preserve existing 79 rows. Dependency manifest still needs stage-specific real pins and licence audit; verify at relevant gates, not fabricate. Keep all candidate sources and 41-material catalogue, seven selected; no actual third-party downloads or real Castlefield tiles yet. Check Blender 4.5 separately; current logs are Blender 5.3.0 and Windows 11 build 26200, not proof of Windows 10 compatibility.

## Repository/privacy observations
GitHub reports repository visibility public, while starter audit calls this a private-project starter. Confirm intended visibility before further source or local logs are pushed. Evidence logs include absolute Windows user/workspace paths; redact unnecessary machine-specific details from future public evidence. No engine-wide public licence selected; Blender extension explicitly GPL-3.0-or-later. Public visibility is not a licence grant for arbitrary reuse. No write made, no privacy settings changed, no exhaustive secret scanner run. ZIP checksum sidecar was not supplied separately; computed actual checksum above. Preserve baseline; work on a dedicated branch and commit only reviewed corrections.

## Gate readiness
G0 partial; G1 partial; G2 not run; G3 partial fixture-only; G4 blocked by real data and height datum; G5/G6/G7 not run. This is correct for a starter. Absence of graphics, gameplay, real-world maps and full Blender tooling is not a starter failure. The next agent should correct A01–A03 and verify A05 before advancing G0, track A04/A06 at their gates, then implement G0–G7 with evidence. Do not request a replacement starter or a broad refactor. No release claim until both ZIPs are verified and the playable integrated slice passes.
