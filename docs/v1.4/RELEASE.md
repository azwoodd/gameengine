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

| Check | Result |
| --- | --- |
| Native build (`cmake --build build/linux --parallel 2`) | exit 0 |
| `runtime_tests` | 425 checks, 0 failures |
| `streaming_tests` | 536 checks, 0 failures |
| Python suite (`python -B -m unittest discover -s tests`) | 436 tests, OK, 4 skipped |
| Blender 5.3 suites (all 29 `tests/blender_*.py`) | 29 / 29 pass (see below) |

**How the Blender suites were run.** The full sequence ran at commit `6adb9ef`. In that run, 28 suites passed and
`blender_vehicle` **failed**: identical wheels published as four assets.

That failure was a V1.4 regression from the automatic duplicate-ID repair (ID01). It was fixed as **ID02**, in
commit `dda947a`. At that commit:

- `blender_vehicle` passes;
- `blender_identity`, `blender_smoke`, `blender_worldbuilder` and `blender_viaduct` were rerun and pass;
- the Python suite was rerun and passes (436 tests, OK, 4 skipped).

The other suites were not rerun after ID02. The fix touches only meshes that carry the new `bobbin_derived_id`
flag, which is set only by the vehicle bake.

**The 29 suites:** assets, canal_wall, character, chunk_manager, dds_import, devworld, floor_material, geo,
identity, import_normals, infrastructure, material_browser, mocap, osm, osm_sites, project_area, proving_ground,
publish_play, railway, rig_fit, road_network, road_transition, road_variation, roads, smoke, terrain_layers,
vehicle, viaduct and worldbuilder.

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
