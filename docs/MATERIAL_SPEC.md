# GPU material profiles

Decode base colour to linear for filtering, then encode sRGB. Keep normal and ORM data linear. Normalize input normal into +Y tangent space once, use tangent.w for bitangent sign, renormalize filtered vectors before storing BC5 XY and reconstruct positive Z. Encode masks in AO/Roughness/Metallic order. Preserve coverage across alpha-test mips. Score compressed samples against the same source under matched lighting. Count each mip as ceil(w/4) × ceil(h/4) blocks, at least one in each dimension, times 8 bytes for BC1/BC4 or 16 for BC3/5/6H/7. Include old and new residents during swaps.

## Research basis

The following design notes come from physical page 55 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Use glTF metallic-roughness and a single declared tangent basis as the source contract. Normal maps are vectors,
not colours. DDS is a runtime container; BC compression is the memory-saving representation. Keep
uncompressed source files for editing.

 Role                         Preferred DDS / treatment

 Base colour                  BC7_UNORM_SRGB; BC1_UNORM_SRGB for tested opaque low tier. sRGB decoding at sample;
                              linear lighting.

 Normal                       BC5_UNORM, XY stored linear; reconstruct positive Z and normalise. Convert source convention
                              once to canonical glTF +Y; never flip merely because renderer uses DirectX.

 ORM packed                   R=AO, G=roughness, B=metallic; BC7_UNORM (linear); alpha 1. Missing AO=1, metallic=0 for
                              dielectric, roughness=material parameter.

 Single scalar                BC4_UNORM when genuinely needed. Prefer constants for flat maps.

 Height                       Retain 16-bit source; use only for offline baking, blend masks or explicit near-detail mode. No
                              global tessellation/parallax requirement.

 Alpha masked                 BC7 sRGB RGBA, preserve coverage across mip levels; straight alpha unless declared otherwise.

 Emissive / HDR               BC7 sRGB emissive with linear intensity factor; HDR environment BC6H_UF16 if
                              supported/validated.

Illustrative commands for pinned texconv
texconv -f BC7_UNORM_SRGB -srgb -m 0 -o stage base.png

texconv -f BC5_UNORM -m 0 -o stage normal_gl.png

texconv -f BC7_UNORM -m 0 -o stage orm.png

texconv -f BC7_UNORM_SRGB -srgb -m 0 --keep-coverage 0.5 -o stage leaf.png

These commands illustrate official texconv options, not an executed Windows conversion. Verify selected release help and use
unique outputs/staging. Before BC5 compression, generate correctly filtered/renormalised vector mips, including tangent sign tests
on mirrored UVs. For data maps avoid sRGB conversion and unwanted embedded colour metadata. Use a bounded CPU/GPU
compression worker; do not monopolise the RTX 3070 while the engine is running.
