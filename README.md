# Bobbin Mill

An independent open-world game engine (C++20, Diligent Core, Jolt Physics, SDL3, ozz-animation) with a
Blender-first WorldBuilder extension, starting with Castlefield, Manchester.

## V1.0 development preview

- **Play:** `Engine_V1.0.zip` → `Launch_Game.cmd` (Windows x64, Vulkan GPU). Controls: `docs/CONTROLS` in the archive.
- **Build (Windows, MSVC, D3D11/D3D12):** `./scripts/build_runtime.ps1` — see `release_kit/BUILD_WINDOWS.md`.
- **Build (Linux dev host):** `python -B scripts/fetch_deps.py && cmake --preset linux-runtime && cmake --build --preset linux-runtime`.
- **Status, gates and what remains:** [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).
- **Contracts:** [docs/ASSET_CONTRACT_V1.md](docs/ASSET_CONTRACT_V1.md); tools: [docs/TOOLS_V1.md](docs/TOOLS_V1.md); Blender: [docs/WORLDBUILDER_V1.md](docs/WORLDBUILDER_V1.md); data: [docs/CASTLEFIELD_DATA.md](docs/CASTLEFIELD_DATA.md).

## Starter (v0.2) notes

A standalone Windows open-world engine starter for building Manchester at street scale. The first authoring target is a warehouse, canal and street crossing the Castlefield tile boundary. This release supplies a headless contract probe and offline tools. The playable city is a later milestone.

## First inspection

1. Read AUDIT_CORRECTION_REPORT.md, docs/AUDIT_GUIDE.md and docs/IMPLEMENTATION_GATES.md.
2. Inspect schemas/, fixtures/golden/, tools/assetc/ and scripts/guard.py.
3. From this directory, use Python 3.12 x64: `python -B -m unittest discover -s tests -v`.
4. Run `python -B tools/assetc/assetc.py inspect fixtures/golden/source.json` and `python geo_worker/grid.py 1 0`.
5. Follow CLAUDE.md only after independent review. See docs/RESOURCE_SAFETY.md before any heavy operation.

Open_World_Engine_Final_Research_v1.0.pdf is under docs/research/. The final baseline occupies physical pages 64–75. The stable repository slug is gameengine. Bobbin Mill is its display name.

The v0.2 corrections are listed in STARTER_CHANGELOG_v0.2.md. The original v0.1 audit evidence is retained separately from docs/evidence/v0.2/.
