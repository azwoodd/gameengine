# M2 offline checkpoint, 12 December 2026

Prepared against worldforge/main 42d5dd0, outside the checkout because the originating chat had read-only access to the worktree and D drive. No second checkout, source asset changes, engine launches, data transfers or changes to existing saves. This is partial WP1 and WP2 evidence. The local library was used as found. A clean rebuild of the integrated target remains outstanding.

## Reproduction

Use the existing Windows developer shell from the repository root, one job at a time with the existing guard and a fresh headroom check. Use explicit paths for the real Python interpreter, CMake and executables. The proposed CMake target is excluded from default builds. Build it with the windows-runtime preset, target worldforge_lattice and --parallel 1 after configuration. The direct compiler check used the existing engine/forge/bobbin_forge.lib from build/windows-runtime, SHA-256 403c99d953dcc1edf65de6db52da42735416c34deaf01c9ff6c5d99cf49f88b1. A guarded MSVC 19.51 x64 invocation compiled only lattice.cpp using /W4 /WX /MD /std:c++20 /O2 /permissive- /EHsc, with engine as include directory and this library as link input.

For the lightweight checks use the following arguments after the guard's absolute Python executable, with --timeout 140 --cpu-percent 15 --memory-mib 384 on guard.py itself. Set PROJ_NETWORK=OFF and OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=1. Replace EXE with the absolute bridge path. The guard must remain active. Follow the main project rules for runtime builds.

- -I -B tests/test_worldforge_m2_acquisition.py -v
- -I -B tools/worldforge_bake/check_lattice.py --exe EXE --golden tests/forge/golden/m1a_golden.txt
- -I -B tools/worldforge_bake/check_elevation.py --exe EXE
- -I -B scripts/worldforge/fetch_m2_data.py --datasets 1 2 3 4 7 8 (dry run)
- -I -B scripts/worldforge/inventory_environment.py --hash --out NEW_JSON_PATH (never write inside the downloader directory)
- Added 2026-12-12 by Claude Code (no bridge or provider files needed):
  - -I -B tools/worldforge_bake/check_validate_canopy_mask.py
  - -I -B tools/worldforge_bake/check_relief.py

## Evidence and limits

- Acquisition/inventory 7/7. A failed Windows hard-link publication in the initial fixture prompted a change to same-volume, no-overwrite rename on Windows. The corrected tests passed. The downloader defaults to a plan only, checks size before publication and verifies prior records. No live acquisition was tested. Copernicus object names and exact sizes must match the source listing. Confirm all notices, raster contents, extents, masks and datums before use. Resolve items 5, 6, 9 and O1 separately. Keep every validation input isolated.
- Lattice 6/6. All 16,641 sample keys on the centre tile agreed with the independent +Z test formula. Maximum positional difference was 2.64e-9 m against that mathematical oracle, unrelated to real elevation accuracy. The M1a reference point and pilot centre are different. Across the +X/+Y/+Z corner each neighbouring pair shared 129 identical samples. Four-tile repeat with reverse input order produced SHA-256 1aa884fed37b4aa9f3d9efe95f031345ad5fb123e5292e6d3468e6e09f7b9a0f. Inconsistent borders, malformed keys and damaged data were refused.
- Conservative pilot envelope using four approximate corners plus a one-tile margin, 644 fixture chunks, 10,716,804 sample entries including shared borders, 42,867,216 payload bytes. Manifest SHA-256 772609240a1d5794d79834fbcdbebcc7e79852d13d0276ad7c0bf158232a00e2. Guard measured 47,738,880 bytes peak job commit and 41.85% peak sampled machine CPU for this run. This measures placeholder integer heights and pack I/O only.
- Elevation 4/4. Checked ECEF foot points against pyproj, two grid resolutions, geoid offsets of either sign, nodata and halo refusal and a shared edge. The analytic windows do not exercise provider files or prove terrain quality.
- Source inventory snapshot 1b0f8fd506d1a8e6e26cb5a37640182e9c34f397cac035b04bda977e72d8e425. 40 completed records, 106 files, 2,644,358,446 bytes. Matched 77 supplied MD5 values on Poly Haven maps. The other 29 were ambientCG archives with local SHA-256 and map header checks. No provider hash comparison for those archives, full image decode, archive CRC, per-asset rights or visual approval. All 40 had primary category ForestFloor, including 16 barks. Keep bark and foliage cards out of ground palettes until reviewed. Recheck completed items and coverage after downloads finish.
- 20 m centre-sampled BNG grid with offline OSGB36 to WGS84 (6) and nominal zoom-9 QuadKey bounds. Candidate 031311033 accounts for 1,498/10,000 playable cells and 73,502/176,400 analysis cells south of approved 031311031. Verify against raster footprints, cloud masks and provider metadata. Do not acquire that additional tile without specific approval. Never silently treat unknown canopy as bare ground.

## Shared surface contract proposed for review

Keep level-16 tile keys, level-23 shared sample ownership and millimetres above the WGS84 ellipsoid. Fixture packs carry little-endian signed int32 heights in rows with increasing i. Production needs immutable input digests, processing versions, licence notices, datum tests, region support and explicit validity. Separate acquisition time from deterministic content. Preserve distinct measured, corrected and reconstructed layers. Maintain hydrological conditioning on a separate analysis surface over connected drainage areas.

For each analysis field record scale, units, support, halo ownership, uncertainty, nodata, algorithm version and provenance. Terrain shape, substrate, drainage, canopy, cover and disturbances have independent meaning. Preserve approved geometry bandwidth. Use the same scalar fields for material and ecology rules. Keep renderer weights and downsampled palettes disposable. No texture projection or graphical preset changes authoritative object identity, collision or yields. Use sparse saved changes to invalidate affected surface, drainage and vegetation caches. Renderer, vegetation and environmental simulation integration remain future work.

No acceptance claim for real terrain, production pack pinning, save migration, the full CMake build, DX11/DX12 or the hardware target.

## Integrated checks

On 2026-12-12, recovered the 19-file patch (SHA-256 `1383118420b1cecac12b3d4b56d4c0e9260efa5c65647ebaf3da87c55193c51f`) on the clean local and remote base `42d5dd0`. All nine added files matched the pending sources after newline normalisation. No previous binary was used. Temporary write and readback probes succeeded in the existing checkout, data root and Git metadata directories. Git metadata writes and HTTPS required sandbox escalation. All seven source sites responded, with BGS redirecting to the current listing.

The Windows guard self-test and all five audit tests passed. With about 4.9 GiB available, used the lightweight `windows` preset only. In the x64 developer shell, guarded CMake `--build --preset windows --target forge_tests --parallel 1` before recovery, then the same command targeting `worldforge_lattice` after recovery, both passed. The latter used 100,171,776 bytes peak job commit. Used 512 MiB job caps and 18% CPU. This did not run the entire native suite.

Using the new bridge at `build/windows/engine/forge/worldforge_lattice.exe`, the first three Python commands above passed 7, 6 and 4 tests respectively at 384 MiB, 140 seconds and 18% CPU. The four-tile hash, envelope size, key count and maximum residual matched the standalone results. Logs under `D:\WorldForge\logs\m2-20261212\` include guard_selftest.txt, guard_audit.txt, access-build.log, lattice-build.log, acquisition.log, lattice.log and elevation.log. The interpretation of the geographic checks remains unchanged.
