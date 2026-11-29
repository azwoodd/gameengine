# Evidence reproduction

The logs in docs/evidence/ record Windows build 26200.9974 (25H2), MSVC 19.51.36246.0 x64 and Blender 5.3.0. Windows 10 remains a separate compatibility target. Builds used the VS x64 developer environment. Configure initially failed with C1902 in CMake's Debug compiler probe. Selecting Release for CMAKE_TRY_COMPILE_CONFIGURATION fixed the failure under the guard. The CMake preset retains the fix.

| Proof | Command from repository root |
|---|---|
| Windows child cleanup/cap | python -B scripts/guard_selftest.py |
| Configure/build/CTest | scripts/build.ps1 in x64 Developer PowerShell |
| Schema and lock shape | scripts/check_schemas.ps1 |
| Python regression | python -B -m unittest discover -s tests -v |
| Generate GLB | python fixtures/golden/build_fixture.py |
| Generate DDS inputs | python scripts/make_dds_inputs.py fixtures/golden/maps |
| Base DDS | guarded texconv -nologo -nogpu -srgb -m 0 -f BC7_UNORM_SRGB -dx10 -o OUTPUT fixtures/golden/maps/base.png |
| ORM / normal | same command without -srgb, using BC7_UNORM for orm.png and BC5_UNORM for normal.png |
| Independent pixel decode | python scripts/check_pixels.py (Pillow is needed only for this supplementary check) |
| Native mesh probe | build/windows/bobbin.exe fixtures/golden/wedge.mesh |
| Actual Blender export | guarded Blender --background --factory-startup --threads 2 --python-exit-code 1 --python tests/blender_smoke.py |
| Extension | guarded Blender --background --command extension build --source-dir blender_addon --output-file NEW.zip, followed by extension validate NEW.zip and extension install-file -r user_default -e NEW.zip in an isolated profile |

For heavy commands substitute the exact installed executable into python scripts/guard.py --timeout 120 -- ABSOLUTE_EXE ARGS. Use a fresh output directory for each DDS recheck. A 4 GiB preflight refusal occurred before texture conversion. After headroom recovered we used a 256 MiB cap for those three 4×4 texture jobs. The conversion log records each actual result.
