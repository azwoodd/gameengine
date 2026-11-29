# Bobbin Mill · Starter audit report

**29 November 2026 · v0.1 · Ready for independent review.** This private-project starter establishes a tested path from original Blender geometry to a standalone native mesh reader. It also exercises Windows resource limits, an offline asset revision store, real DDS compression and a separately installable WorldBuilder scaffold. The independent reviewer owns the handoff decision. No development gate has passed in full.

## What the reviewer can reproduce

| Test | Result on this host | Evidence under docs/evidence/ |
|---|---|---|
| Windows resource guard | Normal exit, capped allocation, timeout and descendant cleanup passed. A later preflight correctly declined a task below the physical reserve. | guard.txt; RESOURCE_SAFETY.md in docs/ |
| CMake/MSVC | C++20 x64 Release build. Two native tests passed: independent OWPK/GEO1 ingestion and shared coordinate cases. | configure.txt, build.txt, ctest.txt |
| Blender 5.3.0 | Registration, shared mesh IDs, distinct placements and repeat assignment passed. Blender exported an asymmetric wedge; assetc compiled it and the C++ reader accepted 12 split vertices and 12 indices. | blender.txt |
| Blender extension | Built, validated and installed the enclosed starter extension into an isolated user profile. | extension-build.txt, extension-validate.txt, extension-install.txt |
| Portable/reference tests | 13 Python tests passed on Windows, including the native rejection tests, coordinate boundaries, DDS headers, room connectivity and staged revision rollback. | python.txt |
| Source schemas | Source, world, interior and collection examples matched JSON Schema; synthetic lock shape accepted, malformed digest rejected. | schema.txt |
| DirectXTex | Installed texconv 2026.5.8.1 produced three actual DDS files, each 4×4 with three mips. DXGI formats 99, 98 and 83. Independent decode matched RGB base exactly, ORM within one byte and both stored normal channels exactly. | dds-base.txt, dds-orm.txt, dds-normal.txt, dds-decode.txt |

Run commands and prerequisites are in docs/handoff/COMMANDS.md. These small fixture runs establish functionality only. GPU timings, playable performance, production memory budgets and accuracy of any real Manchester geometry remain unmeasured.

## Repository and research

Read all 75 physical PDF pages and the master assignment. The original PDF and hyperlink index are under docs/research/. Pages 64–75 take precedence. docs/FINAL_REQUIREMENTS.md records superseded proposals. The requirements matrix maps the 79 enumerated gate criteria to pages, ownership, priority, test procedure and gate status. docs/decisions/REGISTER.md records eight decisions and open selections.

CMake builds the headless probe in engine/. world/ holds shared coordinate maths. tools/assetc/ owns source validation, the fixture compiler and local revision selection. geo_worker/ calculates Castlefield and east-neighbour windows. blender_addon/ and packages/ contain independent source and installable starter extension. schemas/, fixtures/golden/, tests/ and benchmarks/ provide contracts, known inputs, failure cases and future measurements. CLAUDE.md records ownership, safe execution and gate procedures.

## Upstream checks and rights

Checked the five named dependency candidates against upstream release records: Diligent 2.5.6, SDL 3.4.20, Jolt 5.6.0, meshoptimizer 1.3 and DirectXTex may2026. Tested the installed DirectXTex CLI on the fixture. Runtime dependencies still need joint builds, recursive commit pins, toolchain/ABI records and a clean replay. No validated runtime dependency lock has been issued.

Retained the 41 material page links in the PDF and selected seven for the Manchester kit. Checked the seven selected pages and provider rights information, Quaternius character/animation catalogues, Kenney Car Kit, EA elevation indices and Overture attribution. The manifests distinguish selected candidates from downloaded files. No commercial asset archive or real map dataset was acquired. Verify licences, scale, free animation inventory and per-file provenance at import. Only original generated fixture assets and their derived bytes ship here. The add-on includes GPL-3.0-or-later terms. No public licence has been chosen for the whole engine.

## Failures found and corrected

1. CMake's initial Debug compiler probe failed with MSVC C1902. The preset now probes Release; clean configure, native build and CTest succeeded. The initial failure log is retained.
2. A fixture colour test exposed a transfer-function error: source RGB (175,61,33) decoded as (214,134,100) when only the output format was marked sRGB. Explicit sRGB input/output conversion produced (175,61,33).
3. The guard refused the first texture job below 4 GiB available physical RAM. Work resumed after headroom recovered, with a smaller 256 MiB group ceiling. The guard stayed enabled.
4. The original DSM provider endpoint timed out on direct inspection. An official national catalogue index is linked in the provider worksheet. Actual tile selection and coverage remain open.

## Outstanding decisions and gate status

G0 and G1 are partial. G3 has independent starter proofs. G4 is blocked on actual data and a validated project height origin. G2, G5, G6 and G7 are unrun. The fixture geometry format stores positions and indices. Its two-room example tests graph connectivity only. The revision-store experiment lacks a running renderer safe-swap and production crash/power-loss validation. The job guard installed its CPU cap successfully; sustained CPU-rate measurement and multi-session coordination remain open. It enforces a session-wide project mutex for participating jobs. See docs/KNOWN_LIMITATIONS.md for remaining coverage.

**Next audit decision.** Inspect integrity, source versioning, GLB scope, Windows file handling, expected-parent updates and resource containment first. After independent approval, finish G0: clean third-party sample builds, target-machine driver inventory, identical DX11/DX12 runs and a justified backend decision. Freeze the wire contract only after G1 also validates LOD, collision, material ingestion and native placement behaviour.
