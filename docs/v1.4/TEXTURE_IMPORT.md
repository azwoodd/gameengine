# Texture import: DDS, naming profiles and packed maps (V1.4 Phase T)

WorldBuilder V1.4 reads an existing texture folder as it is: DDS, PNG and JPEG files, standard PBR names or
legacy game-style names. You check or change each file's role, then create materials that publish into Bobbin
Mill. The source files are never renamed, converted or written to.

The workflow takes ideas from game-modding importers such as Sollumz: role suffixes, DDS as a first-class format,
and per-channel interpretation. No code or assets were taken from them. Only synthetic, original textures are used
in the tests and fixtures (`tests/ddsgen.py`).

## Workflow

1. In **WorldBuilder › Project › Texture Import**, choose the **Naming** profile (below). Then use **Open Texture
   Folder** and pick the folder. Tick **Subfolders** to include nested folders.
2. The list shows one row per file:
   - a thumbnail, made only for rows on screen;
   - the include tick box;
   - the format (e.g. `BC1`, `BC5`, `PNG`);
   - the suggested role.
3. Select a row to see its details:
   - **DDS header facts:** size, mip count, alpha and channel count.
   - **Colour space:** sRGB for base colour, Non-Color for data maps. It follows the role.
   - **Notes and problems** for the file.
   - **Set:** files that share a set name become one material.
   - **Role.**
   - **Channel, Invert and Multiplier,** for roughness, metallic, AO and gloss maps.
   - **Normal convention:** OpenGL or DirectX.
   - **View RGB/R/G/B/A:** shows the texture in an Image Editor one channel at a time, so you can see what a
     packed map holds before you assign its role.
4. **Create Materials** makes one material per included set:
   - A set with a problem (an unsupported format, or no usable base colour or normal map) is skipped and reported.
   - Your choices are saved for the folder in `<Blender config>/bobbin_worldbuilder/texture_mappings.json`. They are
     restored the next time you open the folder.
   - **Rebuild existing** applies new choices to materials already imported from the same sets. Otherwise those
     materials are reused unchanged.
5. Assign the materials, then publish as usual.
   - DDS files are staged into the project as they are (content-addressed) and compiled by `bobbin_texc`.
   - Blender shows the same file, so the viewport and the engine agree on orientation and channels.

A file with no suffix is a single-texture material: a base colour only, such as a sign or decal sheet.

## Naming profiles

| Profile | Rules |
|---|---|
| Standard | Role words at the end of the name: `diff`/`albedo`/`color`, `nor_gl`/`normal`, `nor_dx`/`NormalDX`, `arm`/`orm`, `rough`, `metal`, `ao`, `gloss`, `opacity`, `emission`, `disp`/`height`, `spec`. A `1k`/`2k`/`4k` token selects the resolution. (Poly Haven, ambientCG, Quixel.) |
| Legacy | Game-style suffixes. No suffix or `_d` is base colour; `_n` is normal. `_s`, `_h`, `_m`, `_a` and `_e` are **not interpreted**: they appear as *Unassigned* with a note until you choose a role. `_s` can mean specular, gloss or packed surface data, depending on the source. |
| Auto | Standard words first, then legacy suffixes. Use it for mixed folders. |
| Custom | Your rules come first, written as `_s=specular; _h=height; _g=gloss`. The legacy suffixes follow. |

Example (legacy): `im_road_001.dds`, `im_road_001_n.dds` and `im_road_001_s.dds` form one set, `im_road_001`.
The base colour and normal map are used. The `_s` map waits for you: if its alpha holds gloss, choose *Glossiness*
with channel *A*.

## Roles

| Role | Used by the runtime material | How |
|---|---|---|
| Base colour | yes | sRGB. Its alpha is used for cut-outs (*mask*) or blending. |
| Normal | yes | Tangent space, OpenGL (+Y). DirectX maps are flipped (R, 1 − G, B). Two-channel maps have Z rebuilt; see **Normal channels** below. |
| Roughness, Metallic, AO | yes | Any channel (L, R, G, B or A), optionally inverted. The roughness and metallic multipliers become material factors. |
| Glossiness | yes | Roughness = 1 − gloss. It is ignored if the set also has a roughness map. |
| Packed ORM/ARM | yes | R = AO, G = roughness, B = metallic. |
| Opacity | no | The runtime reads alpha from the base colour. Use a base colour with alpha. |
| Emission | no | Set an emissive strength on the material instead. |
| Specular, Height, Detail normal, Material mask, Decal | no | Listed and kept, but not used. The notes say why. |
| Unassigned | no | Waits for your choice. |

## DDS compatibility

| DDS format (header) | Typical use | Blender 5.3 viewport | `bobbin_texc` v3 | Notes |
|---|---|---|---|---|
| DXT1 / BC1 (FourCC or DX10) | opaque colour, 1-bit alpha | yes | yes | alpha shown as "1-bit?" |
| BC1_SRGB (DX10) | colour | yes | yes | sRGB decoded once |
| DXT2/DXT3 / BC2 | colour + sharp alpha | yes | yes | |
| DXT4/DXT5 / BC3 | colour + alpha; DXT5nm normals | yes | yes | DXT5nm (X in A, Y in G): detected from the data and set to channels **AG**; Blender and the engine both rebuild Z. |
| ATI1 / BC4 (UNORM/SNORM) | single-channel masks, gloss, height | yes | yes | |
| ATI2 / BC5 (UNORM/SNORM) | two-channel normals | yes (Z rebuilt) | yes (Z rebuilt) | |
| BC7 (UNORM/SRGB) | high-quality colour/data | yes | yes | |
| RGBA8 / BGRA8 / BGRX8 / RGB8 / A8R8G8B8 | uncompressed | yes | yes | read as stored (byte-identical to the same image as PNG) |
| R8 / A8 / RG8 / B5G6R5 / RGBA16 | data | yes | yes | |
| BC6H (HDR) | sky/IBL | — | **refused** | named in the list: "HDR - not supported for material textures" |
| cube maps, volume textures, texture arrays | environment | — | **refused** | not material textures |

Mip maps in the source are not reused. `bobbin_texc` decodes the top level and rebuilds the mip chain with
its own filters (normal renormalisation, alpha coverage), so every material is compiled the same way. The
compiled result is cached by the source's content hash.

## Normal channels

A normal-map row has a **Normal channels** setting:

| Setting | Meaning | Suggested for |
| --- | --- | --- |
| **RGB** | A full normal map, with X, Y and Z in red, green and blue. | Everything else, including a BC3 file whose colour carries Z. |
| **RG (BC5)** | Two channels: X in red, Y in green. Z is rebuilt. | BC5 / ATI2 and RG8 files. |
| **AG (DXT5nm)** | Two channels: X in alpha, Y in green. Z is rebuilt. | BC3 / DXT5 files whose colour channels are unused (no Z). |

**How a BC3 normal is classified.** It is read from the file's first blocks:

- little blue in the colour endpoints means DXT5nm;
- strong blue means a plain RGB normal;
- otherwise the row says it could not tell, and you choose.

**What the setting affects.**

- **Blender.** For RG and AG, Blender rebuilds Z in a `Bobbin Two-Channel Normal (…)` node group, so the preview
  matches the engine.
- **Publishing.** The material analyser recognises the group, and publishing writes `normal_options.layout`
  (`rg` / `ag`). The compiler rebuilds Z the same way.
- **DirectX maps.** A DirectX convention is applied inside the group too.

The setting is remembered per folder with your other choices.

## Atlas and trim-sheet regions

Use **WorldBuilder › Project › Atlas Regions** with a mesh selected.

- **Where regions live.** Regions are stored on the material in the `bobbin_atlas_regions` property. Every map of
  the material (base colour, normal, ORM) shares them.
- **Defining regions.** There are four ways:
  - **Add Region:** a pixel rectangle. X and Y are measured from the top-left corner, as image editors show them.
  - **Add Grid:** equal cells named `cell_<row>_<col>`, with row 0 at the top.
  - **Add Trim Strips:** full-width horizontal strips, given as their pixel heights from the top. A face mapped
    to a strip keeps its length along U, so kerbs, copings and mouldings repeat the trim.
  - **Region from UV Selection:** place a face over the area in the UV Editor, then name it.
- **Assign Region to Faces** (Edit Mode). The selected faces' UVs are fitted into the chosen region:
  - **Padding** is the inset in texels on each side. With 4 px, three mip levels stay free of neighbouring
    regions.
  - **Rotation:** 0, 90, 180 or 270 degrees.
  - **Mirror** U or V.
  - **Keep proportions:** the selection fits without stretching, centred in the region.

  The faces also take the active material.
- **At runtime.** Nothing changes in the runtime: the published mesh carries the remapped UVs. Faces cannot
  repeat inside a cell (wrapping would sample the neighbouring cell), except along a trim strip's tiling axis.
- **Constants.** For maps a set does not have, the constants are the material's own Principled BSDF values
  (metallic, roughness). The runtime uses them as factors, as glTF does.

## Road surface variation

Long runs of the same road texture repeat visibly. To break this up, **Material Browser › Active › Surface
variation** adds procedural variation in the engine's shader. The amounts run from 0 to 1:

| Setting | What it does |
|---|---|
| Macro | Broad patches of colour and roughness: repairs, binder and aggregate differences. |
| Wear | Lighter, polished patches. |
| Damp | Darker patches with near-mirror roughness, where water lies. The normal flattens towards the surface. |
| Detail | Fine bumps of about 6 cm, added on top of the normal map. |
| Patch size | The size of the macro patches, in metres. |
| Seed | Picks a different pattern for the same settings. |

How it works:

- **Repeatable and seamless.** The pattern is integer-hashed value noise on **absolute world coordinates**: the
  camera-relative position plus the camera's world position. Neighbouring chunks, separately published meshes and
  repeated runs give the same result. The plane used follows the surface: x/z for roads, x/y or z/y for walls.
- **No extra data.** No textures are needed. Materials without variation skip the code: the amounts are all zero,
  and the branch depends only on the material.
- **Record.** The settings are stored as `variation {macro, wear, damp, detail, scale_m, seed}` in the material
  record (source v2 and revision v3). The record is absent when every amount is 0, so existing records are
  byte-identical.
- **Library materials.** A starter-library material with variation gets a derived record:
  - its own deterministic ID and name (`asphalt_var<hash>`);
  - the same textures.

  The shared library record, which geo-generated chunks also use, is unchanged.
- **Blender preview.** Variation is a runtime effect. The Blender preview shows the unvaried material.
- **Decals and markings** are separate: they are road markings and decals (Phase D), not this effect.

Evidence (Vulkan, lavapipe):

- `docs/evidence/v1.4/road_variation_topdown_lavapipe.png`:
  - the north strip is varied and the south strip is plain;
  - both cross the cell edge at x = 125 m.
- `docs/evidence/v1.4/road_variation_oblique_lavapipe.png`: damp patches reflect the sky.
- Seam check: the mean column difference at the cell edge is 1.94, against a median of 2.09 across the strip.
- Repeatability: two runs with `--virtual-fps 30` give bit-identical road pixels.
- D3D11 and D3D12 have not been run.

## Limits

- A scan lists at most 4000 files. Open a subfolder for larger libraries.
- Thumbnails are made only for rows on screen.
- Textures above the material's *Max texture size* are compiled down to it. The source is unchanged.
- Each source texture can be at most 256 MiB (`TEXTURE_SOURCE_LIMIT`).

## Verification

- `tests/test_texture_naming.py`: naming profiles and DDS header facts.
- `tests/test_texture_import.py`: rows, remembered mappings, sets → materials.
- `tests/test_dds_sources.py`: `bobbin_texc` DDS decoding, layouts, flip and inversion.
- `tests/blender_dds_import.py`: the acceptance flow in Blender 5.3. It covers:
  - a legacy DDS folder;
  - `_s` assigned as gloss-in-alpha;
  - a DirectX kerb normal;
  - a cut-out sign;
  - BC6H refused;
  - the publish;
  - the compiled roughness value (191/255 for gloss 0.25);
  - DDS orientation in Blender;
  - the source folder byte-identical afterwards.

These tests ran on Linux with Blender 5.3. Windows has not been verified (see the Windows test plan).
