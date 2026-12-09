# Asset Explorer development preview

Run `build/windows-runtime/engine/BobbinMillExplorer.exe WORLD/store d3d11` (or `d3d12`).
The separate application reads the active revision and loads only the selected compiled object. It never publishes.

Select a material and click Base, Normal, ORM or Splat texture. The viewer displays the actual DDS pixels;
choose a mip and RGBA on a checkerboard, opaque RGB, or alpha as greyscale. Wheel zooms, drag pans, Fit resets.
Exactly one selected mip is uploaded (maximum 64 MiB); selecting another object releases the previous preview.
The verified DDS payload remains in CPU memory while selected, under the existing 64 MiB object limit.
Alpha is displayed through the normal sRGB output, so 50% alpha appears around 188/255, not 128/255.

Models and collision retain their clearly labelled sampled wireframe/bounds preview. Drag orbits, Shift+drag
pans, wheel zooms, Frame resets. Requested LOD changes take effect when Inspect model / LOD is pressed.
Full shaded materials, hierarchy, source names/provenance, history and background indexing remain unfinished.

Repeatable capture:
```powershell
& build/windows-runtime/engine/BobbinMillExplorer.exe "$world/store" d3d12 --material <uuid> --object base --mip 3 --channel alpha --screenshot view.png --report view.json
python -B tests/explorer_gpu_smoke.py --backend d3d12 --out build/texture-test
```
Use the repository's preflight/resource guard for GPU runs. The GPU smoke script guards its sequential children.
It uses a disposable generated store, checks captured pixels and actual mip allocation, and verifies invalid-mip
and corrupt-payload refusals. Reports alone also exit automatically; output-file errors return failure.

Reference decision: the bundled source anthology's Vortex `Editor/Core/Services/AssetVfs.cs`, commit
`2fb0ac869577041168d4db327e4e22a4bc7758dd`, MIT, informed selection-scoped load/unload lifetime. No code was copied;
archive-wide decompression and another rendering engine were rejected for this bounded viewer. Existing
Diligent, Dear ImGui, DDS readers and SHA-256 verification are reused without dependency upgrades.
