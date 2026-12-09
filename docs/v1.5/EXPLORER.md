# Asset Explorer development preview

The separate application reads the active revision and loads only the selected compiled object. It never
publishes. Launch through the resource guard (see the Windows launchers); direct executable examples below
describe the arguments, not an exemption from the guard.

Models have **Shaded**, **Shaded + wire** and **Wire** views, an optional orange collision overlay, a clickable
LOD table, material dependencies and the placements that use them. Drag orbits, Shift+drag pans, wheel zooms,
and Frame resets. The preview is orthographic, with flat key lighting, base colour and a wrapped base DDS mip
of 256 pixels or less. It samples at most 40,000 triangles. A texture without a sufficiently small mip is
skipped with a message. It is a bounded inspection preview: no normal/ORM lighting, Window parallax, alpha
materials, perspective or full engine shading. Painter sorting can misorder intersecting triangles.

Readable labels come from `source/worldbuilder/names.json`. WorldBuilder refreshes them after successful
publication, or explicitly with **Refresh Explorer Names** beside Source Status. Refresh does not publish,
assign identities, save the blend, or change revision digests. It merges labels so unloaded chunks retain
their names, refuses duplicate identities, and excludes reference and foreign-world meshes. A names-write
failure is reported but does not invalidate a completed publish. Names are optional presentation metadata.

Search matches names and IDs. **Hierarchy** shows the *published* collections and their placements; loose
placements remain in a separate group. It does not reconstruct Blender's complete nested collection tree.
Source details use WorldBuilder's state record for the currently loaded revision, including GLB, collision
mode and LOD settings. Missing source records are allowed.

**Locate in Studio** sends select + frame to an already running, opted-in Studio with a fresh heartbeat and
the same revision. It refuses a stale Explorer revision. **Open in Blender** writes the selection packet
WorldBuilder consumes; it does not start Blender or modify the source scene. Open the matching world in
Blender and use WorldBuilder's Studio selection/session controls. Both handoffs use stable IDs.

Select a material and click Base, Normal, ORM or Splat texture to see actual DDS pixels. Choose a mip and
RGBA on a checkerboard, opaque RGB, or alpha as greyscale. Wheel zooms, drag pans, Fit resets. Exactly one
selected mip is uploaded (maximum 64 MiB); selecting another object releases it. The verified DDS payload
remains in CPU memory while selected, under the 64 MiB object limit. Alpha is displayed through sRGB output,
so 50% alpha appears around 188/255.

Repeatable capture arguments:
```powershell
& build/windows-runtime/engine/BobbinMillExplorer.exe "$world/store" d3d12 --asset <uuid> --object mesh --view shaded --screenshot model.png --report model.json
& build/windows-runtime/engine/BobbinMillExplorer.exe "$world/store" d3d12 --material <uuid> --object base --mip 3 --channel alpha --screenshot texture.png --report texture.json
python -B tests/explorer_gpu_smoke.py --backend d3d12 --out build/texture-test
```
The GPU smoke script guards its sequential children. It checks captured pixels, actual mip allocation,
invalid-mip/corrupt-payload refusals and report-only exit. Other capture flags are `--no-collision`, `--yaw`,
`--pitch`, `--hierarchy`, `--locate-studio`, `--open-blender`, `--placement` and `--lod`.

## Validation, 2026-12-09

Evidence: `docs/evidence/v1.5/windows/explorer-essentials/`.

- Guarded native build passed. DDS pixels: 8/8 on each of D3D11 and D3D12.
- Both backends rendered the building fixture, Castlefield brick arch with collision, and a real textured
  Liverpool Road asset (180 triangles, one textured slot). Captures were visually inspected. Cull and sort
  directions worked for these views; this is not exhaustive testing of intersecting/transparent geometry.
- LOD 0 table and out-of-range LOD clamping passed. All 1,330 copied Castlefield assets have one LOD;
  switching between genuinely different LODs remains unverified in this gate.
- The copied scene exported 1,426 placement labels, 1,313 asset labels and four collection names. Its blend
  hash and active revision stayed unchanged. Hierarchy capture shows four published collections and 1,422
  loose placements, matching the published data.
- Real Blender tests passed: publish callback, Unicode, unloaded-label preservation, reference/foreign-world
  exclusions, duplicate refusal and a successful publish despite an injected metadata-write failure.
- Real Studio + Explorer ran in one guarded job. Studio acknowledged select/frame, and the Blender selection
  packet matched world/revision/placement/asset exactly. The revision did not change.

Reference decision: Vortex `Editor/Core/Services/AssetVfs.cs`, commit
`2fb0ac869577041168d4db327e4e22a4bc7758dd` (MIT), informed selection-scoped load/unload lifetime. No code copied.
Existing Diligent, Dear ImGui, DDS readers and SHA-256 verification are reused without dependency upgrades.
