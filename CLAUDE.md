# Bobbin Mill implementation handoff

Begin after the independent auditor returns their findings and blockers are corrected. Start with STARTER_AUDIT_REPORT.md and docs/AUDIT_GUIDE.md. Establish a clean commit per accepted gate. The final baseline is the supplied PDF, physical pages 64–75. The gate table in docs/IMPLEMENTATION_GATES.md is the status register. Source shapes live in schemas/. The implemented mesh wire contract is docs/WORLD_FORMAT.md. Record any incompatible change with fixtures, migration/version policy and an ADR.

## Working on Windows

Use an x64 VS Developer PowerShell with Python 3.12+, CMake 3.24+ and Ninja. Run `python -B -m unittest discover -s tests -v` at root. Run `./scripts/build.ps1` in that shell to self-test the guard, configure, build and run CTest. Then rerun the Python suite to include native corruption cases. Run the headless probe using `build/windows/bobbin.exe fixtures/golden/wedge.mesh`. It reports mesh counts. Open docs/evidence/ to compare outputs.

For heavy commands use `python scripts/guard.py --timeout 300 -- ABSOLUTE_EXE arguments`. Stop on failed memory, assignment, cap or child-cleanup checks. One heavy operation at a time, 2 build workers, 4 GiB available physical reserve, 6 GiB aggregate job commit ceiling, 60% CPU cap. Keep nested build parallelism disabled. Stop after an OOM and revise the load. Never kill unrelated applications or modify machine policy.

## Ownership and progression

The lead alone approves shared interfaces, schemas, gate status and integration. Runtime owns engine/renderer/world/physics/gameplay. Tools owns assetc, Blender and geographic worker. QA owns independent fixture comparisons and evidence. Release owns manifests, notices and clean installation. Sequential work is supported. At most two coding subagents may run alongside the lead. Assign disjoint files, a reproducer and an acceptance condition to each. No hooks are installed.

Preserve functioning code and existing tests. Follow docs/DEVELOPMENT_RULES.md. Develop new modules in this repository only. First finish G0 by validating dependency pins and measuring identical DX11/DX12 scenes. No backend selection, hardware performance or commercial dataset clearance has been assumed. For each gate record commit, tool versions, inputs, actual command, exit code, logs, defect/recovery and remaining checks. Fail or block unmet criteria. Follow docs/RELEASE_REQUIREMENTS.md for G7.

## Collision dependency order

G0 prepares the Jolt candidate, checks the licence, compiler and build options and records the sample build. Lock only dependencies exercised by that gate. G1 extends the lock after constructing a minimal Jolt shape from the fixture and comparing coordinates, bounds and support points. G2 adds the physics world, simulation, queries, dynamic bodies and streamed collision ownership. Ozz animation enters G6. Navigation, extra audio and Lua follow mandatory gates when needed.

## v0.2 audit checkpoint

Read AUDIT_CORRECTION_REPORT.md, STARTER_CHANGELOG_v0.2.md, docs/GLB_SUBSET.md and docs/REQUIREMENTS_TRACEABILITY.md before advancing G0. Use newly recorded evidence in docs/evidence/v0.2/. Preserve the original fixtures. Source/Blender verification on 5.3 does not establish 4.5 compatibility. Treat full G0 as pending an independent final audit plus backend and lock evidence.
