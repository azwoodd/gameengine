# Bobbin Mill V1.0 — development preview delivery report (2026-11-29)

**Repository:** azwoodd/gameengine, branch `claude/v1-implementation`, archives built from commit `bb3f5c6c260c1a03c377ecb0019f65914224c8b1`
(this report is committed on top of it). Gate details, evidence paths and next steps: docs/IMPLEMENTATION_STATUS.md.

## Archives
| File | Bytes | SHA-256 |
|---|---|---|
| Engine_V1.0.zip | 151896990 | d03958eccfc26693fdf0a47d935a4f7ec8460758a161c7252964e7c623470327 |
| WorldBuilder_V1.0.zip | 76060 | a6ec5a8ed63fa0f0518ca06e55a0f0e114ee7f17ab9a160a0e7d74ff99061dab |

Built in the cloud session at /home/user/gameengine/release/ (not committed: size). Engine archive: 2,256
files, each listed with SHA-256 in Engine_V1.0/release_manifest.json; integrity re-verified after extraction
to a path containing spaces (0 mismatches); both packaged worlds validate with bobbin_probe; the packaged
Castlefield world passes the drive route headless (Linux build).

## Gates
G0 PARTIAL · G1 PARTIAL (all checks pass, awaits G0) · G2 PARTIAL · G3 PARTIAL · G4 PASS (limitations recorded) ·
G5 PARTIAL · G6 PARTIAL · G7 PARTIAL — labelled a development preview because no Windows host, MSVC, GPU or
GitHub Actions run was available (Actions refused: account locked due to billing).

## Tests on the final code (Linux container)
- Python unittest: 131 run, 130 pass, 1 skipped (Windows-only native probe).
- Native runtime_tests: 69 checks, 0 failures.
- Scripted gameplay routes on real Castlefield: 6 routes, 38/38 checks.
- Blender WorldBuilder flow: pass on Blender 5.3.0 and 4.5.17 LTS (Linux, background).
- Store validation: Castlefield 875 objects, synthetic 454 objects, all valid.
- Not run: MSVC build, D3D11/D3D12 rendering, GPU benchmarks, Windows install, Windows execution of the
  MinGW binaries (Wine unusable in the container), physical keyboard/gamepad play.

## Measurements (functional, not performance)
Synthetic 1 km² rapid streaming loop, headless, 30 FPS virtual time, 3 × 60 s: identical settled state after
every loop (working set 51 MiB, private 107 MiB, resident geometry 36 MiB, peak 52 MiB), 733 evictions,
0 load failures. Software-Vulkan (llvmpipe) frame times (~4 FPS on 4 CPU cores) are **not** performance data.
