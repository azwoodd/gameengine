# Castlefield material selection

assets/materials.json carries all 41 exact asset pages. Start with seven selected materials. Treat a null scale, channel list or digest as a measurement/acquisition task before admitting the item. Check courses against a metre reference, avoid baking UK markings into asphalt, and choose the same texel density across masonry and road surfaces.

## Research basis

The following design notes come from physical page 68 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

The complete 41-link asset shortlist on pages 51–53 remains the acquisition catalogue. The PBR workflow on
pages 54–59 governs conversion. Do not download every listed material automatically: V1 needs a small coherent
kit, selected by visual fit, physical scale and provenance.

 Priority                             Selected material / usage

 A: main architecture                 Poly Haven Brick Wall 001; Sandstone Blocks 04; Roof Slates 03. Warehouses, arches,
                                      canal walls and roofs. Choose 1K resident default, 2K where close detail justifies it.

 A: urban ground                      Poly Haven Cobblestone Pavement, ambientCG Asphalt012. Roads, pavement and
                                      towpath; use metre-based tiling, explicit scale and road markings separate from asphalt.

 A: blending / details                ambientCG Ground037, suitable grass/soil, metal and concrete from the catalogue;
                                      cgbookcase Manhole Cover 16 or equivalent cleared decal. Use masks for moss, wetness
                                      and repairs.

 B: lighting / props                  One overcast and one clear HDRI from the catalogue; original low-poly bollard, lamp,
                                      bench, modular arch, stairs, car and fictional interior. Verified CC0 humanoid and
                                      compatible animations; use placeholders if missing.

Compiler rules
• Source maps retained unmodified with manifest of provider, URL, licence, archive hash and map semantics.
Download selectively and respect API terms. Use source 2K when useful; 1K default runtime, 512 for cheap details.
No runtime dependency on the texture websites.
• BC1 or BC7 sRGB base colour, BC5 linear normals, BC7 linear ORM (R AO / G roughness / B metallic); single
channels BC4 or material constants when appropriate. Set explicit normal-map convention and tangent
handedness, renormalise normal mips; avoid double Y flipping. Height maps retained offline for blending/baking
where useful.
• Test actual DDS files with DirectXTex, verify headers and mip counts, inspect shader samples for channel/colour
errors and compare original vs compressed under identical lighting. Pack and deduplicate by semantic content;
texture memory includes swap overlap.
V1 art goal: consistent PBR and readable architecture, not photorealistic reconstruction. Simple roads, wetness controls and light
previews must not displace core gates. No copyrighted game assets, private floor plans or unresolved-license files in release ZIPs.
