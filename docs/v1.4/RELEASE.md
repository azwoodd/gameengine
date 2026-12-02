# V1.4 release record

## Packages

The packages are built in `release/V1.4/`, which is gitignored and handed over directly:

| File | Contents |
| --- | --- |
| `Engine_V1.4.zip` | The source package: `git archive --prefix=BobbinMill_V1.4/` of the release commit, which is the commit that adds this file on branch `claude/bobbin-v1.4`. The archive comment holds the commit hash. No binaries are included. Windows binaries are built on your PC (`WINDOWS_PLAN.md` § 1); none were fabricated. |
| `WorldBuilder_V1.4.zip` | The Blender extension, built from the same commit (`scripts/package_worldbuilder.py`, add-on version 1.4.0). |
| `SHA256SUMS.txt` | SHA-256 of both archives. |

To check the downloads:

```bash
sha256sum -c SHA256SUMS.txt
```

**What the packages leave out.**

- **Excluded content:** caches, credentials, raw GIS downloads, and proprietary game textures or other third-party
  game assets.
- **Test fixtures:** DDS test fixtures are synthetic (`tests/ddsgen.py`).
- **Licences:** third-party licences are as listed in the repository.

## Checks at release

Platform: Linux container (clang release build, 4 cores, no GPU), Blender 5.3.0, Mesa lavapipe Vulkan.

This release is the **V1.4 refresh**. It adds the completion work: crossover, two-channel normals, the shared
canal water body, steel and concrete bridges, road features, rendering (E01), building replacement (W01), and
the video-to-motion workflow. It supersedes the first V1.4 packages, which were built from `6a6de00`.

| Check | Result |
| --- | --- |
| Native build (`cmake --build build/linux --parallel 2`) | exit 0 |
| `runtime_tests` | 425 checks, 0 failures |
| `streaming_tests` | 536 checks, 0 failures |
| Python suite (`python -B -m unittest discover -s tests`) | 461 tests, OK, 4 skipped |
| Blender 5.3 suites (all 34 `tests/blender_*.py`) | 34 / 34 pass (see below) |

**How the checks were run.** The full sequence ran, one step at a time, at commit `572da80`:

- the native build and both native test suites;
- the Python suite (461 tests, OK, 4 skipped);
- all 34 Blender suites.

33 suites passed. `blender_worldbuilder` **failed** at Rollback with a `NameError`. This was a regression from
this refresh: the building-replacement publish check had also been inserted into rollback. It was fixed as
**W02**, in commit `a5ba4b4`. At that commit:

- `blender_worldbuilder` passes;
- the Python suite was rerun and passes.

No other suite rolls back, so the other 33 were not rerun.

Earlier in the refresh, writing the migration notes exposed **D10**: replaced canal water bodies stayed
published after a delta. It was fixed before this run, and `blender_canal_wall` checks it.

**The 34 suites:**

- **The 29 from the first V1.4 release:** assets, canal_wall, character, chunk_manager, dds_import, devworld,
  floor_material, geo, identity, import_normals, infrastructure, material_browser, mocap, osm, osm_sites,
  project_area, proving_ground, publish_play, railway, rig_fit, road_network, road_transition, road_variation,
  roads, smoke, terrain_layers, vehicle, viaduct and worldbuilder.
- **New in the refresh:** bridges, building_replace, crossover, decals and road_features.

`chunk_manager`, `geo` and `osm_sites` ran with `--gis-python` on the real offline cache.

## Not run

- Windows, D3D11, D3D12, and real-GPU performance. See `WINDOWS_PLAN.md`.
- Blender versions other than 5.3.0.
- Checking the dimension register against primary UK standards: the hosts were unreachable. See
  `DIMENSION_REGISTER.md`.

## Related documents

- Acceptance status: `ACCEPTANCE.md`
- Defects: `DEFECTS.md`
- Migration: `MIGRATION.md`
- Performance: `PERFORMANCE.md`
- Continuation: `CONTINUATION.md`
