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
| T01 texc v3 DDS sources | DDS decode, layouts, green flip, invert/scale - Linux PASS |
| T03 atlas / trim-sheet regions | Atlas Regions panel, services/atlas.py - Blender 5.3 PASS |
| T04 road surface variation | world-space procedural variation, derived library records - lavapipe + Blender 5.3 PASS |
| N01 import normal/winding diagnostics | Prepare Imported Asset inspects and fixes winding - Blender 5.3 PASS (Phase A complete) |
| B01 chunk manager / batch / modes / overview / parking / partial publish / expand | docs/v1.4/CHUNK_GUIDE.md - Blender 5.3 PASS on the real cache |
| B02 project area: location, estimates, availability, map page | Blender 5.3 + Chromium PASS (Phase B complete) |
| C01-C03 infrastructure foundations | register, profiles, schemas, handbook, templates, registration/browser, proving ground - Blender 5.3 + lavapipe PASS (Phase C complete; primary standards still to read) |
| D01 railways: alignment, track, sleepers, turnouts, graph | docs/v1.4/RAILWAYS.md - Blender 5.3 + lavapipe PASS |
| D02 masonry viaducts | docs/v1.4/VIADUCTS.md - Blender 5.3 + lavapipe PASS |
| D03 canal walls + exact terrain integration | docs/v1.4/CANAL_WALLS.md - Blender 5.3 + lavapipe PASS |
| D04 road cross-section changes / width transitions | docs/v1.4/ROAD_TRANSITIONS.md - Blender 5.3 + lavapipe PASS (across-road UVs now world metres: migration note) |
| ID02 content-derived IDs skipped by duplicate repair (vehicle wheels) | found by the release run - Blender 5.3 PASS |
| D06 crossovers | docs/v1.4/RAILWAYS.md - Blender 5.3 + lavapipe PASS |
| D08 dropped kerbs, zebra crossings, roundabouts (+ D09 curved-piece fold fix) | docs/v1.4/ROAD_FEATURES.md - Blender 5.3 + lavapipe PASS; proving ground 23/23 built |
| E01 rendering audit: cascade blending, wetness, mesh decals | docs/v1.4/RENDERING.md - lavapipe PASS (D3D NOT RUN) |
| D07 steel / concrete bridge families | docs/v1.4/BRIDGES.md - Blender 5.3 + lavapipe PASS |
| W01 replace generated buildings with authored ones (§27) | docs/v1.4/BUILDING_REPLACEMENT.md - Blender 5.3 PASS |
| §29 video to motion: research + workflow | docs/v1.4/VIDEO_TO_MOTION.md (no pose estimator built in; licences reported, not verified from LICENSE files) |
| D10 replaced canal water bodies retired with tombstones | Blender 5.3 PASS (found while writing migration notes) |
| T05 two-channel normals (BC5 / DXT5nm) in Texture Import | Blender 5.3 PASS |
| D05 proving ground bays on the Phase D tools + canal cut fix | Blender 5.3 + lavapipe PASS (now 23/23 built after D06-D08) |
| T02 DDS folder import | naming profiles, Texture Import panel, channel ops, remembered mappings, DDS publish - Blender 5.3 PASS (docs/v1.4/TEXTURE_IMPORT.md) |

## Deliverables (brief §34)
| Deliverable | Where |
| --- | --- |
| Acceptance criteria (§33) | docs/v1.4/ACCEPTANCE.md |
| Migration instructions | docs/v1.4/MIGRATION.md |
| Windows build and validation plan | docs/v1.4/WINDOWS_PLAN.md |
| WorldBuilder guide | docs/v1.4/WORLDBUILDER_V1.4.md (+ CHUNK_GUIDE, TEXTURE_IMPORT, RAILWAYS, VIADUCTS, BRIDGES, CANAL_WALLS, ROAD_TRANSITIONS, ROAD_FEATURES, RENDERING, BUILDING_REPLACEMENT, VIDEO_TO_MOTION, PROVING_GROUND) |
| Infrastructure handbook, dimension register, templates | docs/v1.4/handbook/, docs/v1.4/DIMENSION_REGISTER.md, Create Template |
| Performance evidence | docs/v1.4/PERFORMANCE.md (lavapipe: draw counts, instancing, scaling; real-GPU timings NOT RUN) |
| Visual evidence | docs/evidence/v1.4/*_lavapipe.png |
| Defect register | docs/v1.4/DEFECTS.md |
| Packages | release/V1.4/ (gitignored): Engine_V1.4.zip (git archive of the release commit), WorldBuilder_V1.4.zip, SHA256SUMS.txt; see docs/v1.4/RELEASE.md |

## Next (priority order)
1. Windows: run docs/v1.4/WINDOWS_PLAN.md on the user's PC (D3D11/D3D12 incl. wetness, cascade blending, decals,
   two-channel normals and the grazing-angle canal water line; real-GPU benchmarks; 36 real chunks).
2. Phase C follow-up: verify the register against the primary standards once gov.uk / historicengland.org.uk /
   networkrail.co.uk are reachable (update data/infrastructure/dimensions.json, run scripts/build_infra_handbook.py).
3. Phase D remainder: double crossovers and diamonds; signal-controlled crossings; mini-roundabouts; locks/basins.
4. Phase E remainder (docs/v1.4/RENDERING.md "Not yet"): reflection probes / SSR, SSAO, atmosphere, rain particles,
   deferred/projected decals.
5. Phase F: a licence-clean video pose path if wanted (docs/v1.4/VIDEO_TO_MOTION.md "What is not done").
6. Kerb template reference mesh has n-gon caps: publishing it warns "Could not calculate tangents" (harmless;
   triangulate the caps in build_template).

Add-on is now 1.4.0 (`dist/WorldBuilder_V1.4.zip`; Blender tests default to it).

Render recipe (lavapipe): `tests/blender_road_variation.py --keep /tmp/var_world`, then
`VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json xvfb-run -a -s "-screen 0 1280x720x24" build/linux/engine/BobbinMill
--world /tmp/var_world --backend vulkan --width 800 --height 600 --camera 125 30 0 0 -89.9 --time 12 --virtual-fps 30
--screenshot OUT.png --screenshot-at 2 --duration 3`. Native tests must run from the repository root.

## Uncommitted work
None after the latest commit.
