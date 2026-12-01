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
| D05 proving ground bays on the Phase D tools + canal cut fix | 15 built / 4 placeholder / 4 pending - Blender 5.3 + lavapipe PASS |
| T02 DDS folder import | naming profiles, Texture Import panel, channel ops, remembered mappings, DDS publish - Blender 5.3 PASS (docs/v1.4/TEXTURE_IMPORT.md) |

## Next (priority order, brief §32)
1. **Phase T remainder:** DXT5nm authoring in the dialog (texc already supports `--normal-layout ag`);
   surface variation GPU cost on real hardware (Windows plan).
3. Phase C follow-up: verify the register against the primary standards once gov.uk / historicengland.org.uk /
   networkrail.co.uk are reachable (update data/infrastructure/dimensions.json, run scripts/build_infra_handbook.py).
4. Phase D remainder: steel / concrete bridge families (proving ground bays still placeholders); a crossover
   tool (services/railway.crossover exists); roundabouts, dropped kerbs, crossings (pending bays).
5. Phase E/F, deliverables.

Add-on is now 1.4.0 (`dist/WorldBuilder_V1.4.zip`; Blender tests default to it).

Render recipe (lavapipe): `tests/blender_road_variation.py --keep /tmp/var_world`, then
`VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json xvfb-run -a -s "-screen 0 1280x720x24" build/linux/engine/BobbinMill
--world /tmp/var_world --backend vulkan --width 800 --height 600 --camera 125 30 0 0 -89.9 --time 12 --virtual-fps 30
--screenshot OUT.png --screenshot-at 2 --duration 3`. Native tests must run from the repository root.

## Uncommitted work
None after the latest commit.
