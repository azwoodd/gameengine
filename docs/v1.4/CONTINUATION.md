# Bobbin Mill V1.4 - continuation checkpoint

**Read this first.** Branch `claude/bobbin-v1.4` (from the V1.3 checkpoint `5f63688`, which stays on
`claude/optimistic-knuth-vaxm98`). Brief: `BRIEF_SUMMARY.md`. Defects: `DEFECTS.md`. Environment set-up and test
commands: `docs/v1.3/CONTINUATION.md` (unchanged: /tmp/venv with cmake 3.31 + GIS packages, Blender 5.3 at
/opt/blender, lavapipe via `mesa-vulkan-drivers xvfb`).

## Done
| Item | Result |
|---|---|
| U01 UTF-8 text I/O + repair | all pipeline text I/O UTF-8, per-chunk errors, Repair Text Encoding - Linux PASS |
| G05 GIS preflight + acquisition diagnostics | deps.py, staged acquisition with progress/logs/install - real data PASS |
| M04 Floor material / per-texture UV transforms | uv_transforms end to end - Blender + lavapipe PASS |
| ID01 automatic duplicate identities | auto_identity.py handlers - Blender 5.3 PASS |
| G06 coverage-aware cache | geocache.py, geo_sources.json, adopt - Linux PASS, real-data byte-identical |

## Next (priority order, brief §32)
1. **Phase T (user addition, high priority): DDS source textures + advanced material import** (see BRIEF_SUMMARY).
2. Phase A remainder: imported normal/winding diagnostics in Prepare Imported Asset.
2. Phase B: chunk manager + batch generation; generation modes; expand world; overview/selective loading.
3. Phase C: dimension register, asset contract + schema, templates, registration, proving ground, handbook.
4. Phase D: road profiles/transitions, railways + turnouts, viaducts, canal walls, infrastructure terrain.
5. Phase E/F, deliverables.

Add-on is now 1.4.0 (`dist/WorldBuilder_V1.4.zip`; Blender tests default to it).

## Uncommitted work
None after the latest commit.
