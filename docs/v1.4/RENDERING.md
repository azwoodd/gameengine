# V1.4 rendering audit and improvements (brief §23-§25)

## Audit (V1.4 renderer, `engine/render/`)

| Brief item | Status in V1.4 |
| --- | --- |
| Linear / sRGB handling | Base colour is sampled as sRGB; normal and ORM maps are linear. Textures are compiled with the right colour space (`bobbin_texc`). |
| PBR lighting | GGX distribution, Smith visibility and Schlick Fresnel; metallic/roughness workflow. |
| Environment lighting | Hemisphere irradiance plus a blurred sky reflection with Fresnel and roughness (no baked image-based lighting or reflection probes yet). |
| Roughness / metallic / normal correctness | ORM channel packing, per-texture UV transforms, DirectX and two-channel normals (V1.4 T02/T05), and a tangent convention matching the glTF sample viewer. |
| Ambient occlusion | Material AO maps only (no screen-space AO). |
| Shadows | 3 cascades, 3×3 PCF, normal-offset bias. **V1.4: cascade transitions are now blended.** |
| Anti-aliasing | MSAA 1/2/4/8 (V1.3). |
| Anisotropic filtering | 8× on material samplers. |
| Exposure and tone mapping | Exposure parameter; ACES (Narkowicz) tone mapping. |
| Transparent and masked materials | Mask (alpha cut-off) and blend passes. |
| Water | Water shader with sky reflection (V1.2/V1.3). |
| Decals | **V1.4: mesh decals** (WorldBuilder Project Decal). |
| Wet surfaces | **V1.4: wetness** (global, runtime). |
| Surface variation | World-space procedural variation (V1.4 T04). |

## What V1.4 adds

### Shadow cascade blending

- **What changed.** The last 15 % of the first and second cascades now blend into the next cascade. The shadow
  resolution therefore no longer changes along a hard line.
- **Quality setting.** It is controlled by the `RenderSettings::shadow_blend` quality setting, on by default.
  Turn it off with `--shadow-blend 0`.
- **Cost.** Up to twice the shadow samples, only in those bands.
- **Measured result (honest).** In a still comparison of the synthetic town at a low sun, only **17 pixels** differ
  (`render_shadow_blend_{0,1}_lavapipe.png`). Consecutive cascades of this scene already filter to almost the same
  result.
- **What still needs measuring.** The benefit should mainly be in motion: shadow edges no longer jump when they
  cross a cascade boundary. This has to be judged on a real GPU, moving the camera (`WINDOWS_PLAN.md` § 4).

### Wet surfaces

Wetness is a global value from 0 to 1: `Lighting::wetness`, `--wetness 0..1`, or the F1 diagnostics slider. It
changes surfaces as follows:

- **Porous materials darken.** Their albedo moves towards albedo² (up to 55 %), and less on walls, where water runs
  off.
- **Surfaces get a wet sheen.** Roughness drops to `0.55 × roughness + 0.06`, so it is not a mirror.
- **Puddles collect on upward-facing surfaces.** They form in low patches of world-space noise: flat, near-mirror
  water that hides the material's normal detail.

Puddles are deterministic in world space, so they stay put across chunk seams and frames. Metals do not soak.

Comparison images: `render_wet_0_lavapipe.png` (dry) and `render_wet_0.8_lavapipe.png` (wetness 0.8, the zebra
crossing view). Rain particles, ripples and drying over time are not implemented.

### Mesh decals (WorldBuilder: Material Browser › Project Decal)

**To place one:** select the surfaces, put the 3D cursor where the decal should go, then choose **Project Decal**
with a material that has alpha (an oil stain, repair patch, manhole, wear or a sign).

**How it is built:**

- **It follows the surface.** A grid is projected down onto the selected surfaces and lifted 8 mm along their
  normals, so it follows road crowns and slopes without flickering.
- **It leaves gaps rather than bridging steps.** Cells that would bridge a step, such as a kerb, or that fall off
  the surface are left out.
- **It is lightweight.** It has no collision, casts no shadow, and its material is set to Blend.
- **It can follow its surface later.** **Re-project** fits it to its surfaces again after they move.

The decal is an ordinary placement, so the renderer draws it with the existing transparent pass. No engine change
is needed.

Evidence:

- **Blender 5.3:** `tests/blender_decals.py`. On a 2.5 % crown, 88 of 100 cells land 8 mm above the road; the cells
  across the kerb are left out; Re-project follows the road; the decal publishes.
- **Unit tests:** `tests/test_decals.py`.
- **Render:** `docs/evidence/v1.4/decal_oil_stain_lavapipe.png`.

## Verification

- **Native tests.** `runtime_tests` (425/0) and `streaming_tests` (536/0) pass after the frame constant buffer gained
  `g_Weather`.
- **Shaders.** The shaders compile and render on Vulkan through lavapipe.
- **Not run:** D3D11 and D3D12 shader compilation, and GPU cost on real hardware (`WINDOWS_PLAN.md` § 4-5).

## Not yet

- Reflection probes or screen-space reflections.
- Screen-space ambient occlusion and contact shadows.
- Physically based sky and atmosphere.
- Rain particles, splashes and ripple normals.
- Projected (deferred) decals.
- Water refraction and caustics.
- An automatic exposure histogram.
