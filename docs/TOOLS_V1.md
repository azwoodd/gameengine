# V1 asset tools

The tools implement docs/ASSET_CONTRACT_V1.md: source manifest version 2 compiles to MSH2 meshes, COL1 collision
and DDS textures, which revision index version 3 publishes. The GEO1 fixture path (source version 1, revision
versions 1 and 2, v1 delta packets) still works as before.

| Path | Role |
|---|---|
| `tools/native/` | Standalone CMake project with `bobbin_meshtool` (meshoptimizer) and `bobbin_texc` (DirectXTex and stb_image). |
| `tools/assetc/assetc.py` | GEO1 compiler (unchanged), `PAYLOAD_VALIDATORS`, and the `inspect-v2` and `compile-v2` commands. |
| `tools/assetc/payloads.py` | MSH2, COL1 and DDS semantic validators. |
| `tools/assetc/mesh2.py` | Shaded GLB reader, normal/tangent generation, meshtool round trip, MSH2 and COL1 assembly. |
| `tools/assetc/textures.py` | Material to DDS conversion through `bobbin_texc`, using the content-hash cache. |
| `tools/assetc/v3.py` | v2 source checks, feature conversion, v3 index validation and object verification, v2 deltas and transactions. |
| `tools/assetc/revision.py` | Store, lock, expected parent, rollback and pointer replacement, for revision versions 1, 2 and 3. |
| `tools/assetc/toolchain.py` | Tool discovery, process calls, cancellation, progress and the cache. |
| `tools/assetc/glbwrite.py` | Small GLB and PNG writers for test fixtures. |
| `tools/assetc/starter.py` | Batch compile and decode check of `assets/starter_materials.json`. |
| `schemas/source.v2.schema.json`, `schemas/revision.v3.schema.json` | Source and index shapes, checked by `v3.check`. |

Python dependencies: the standard library and numpy (Blender's bundled Python has both). Pillow is not used.
Images are decoded only in the native texture tool.

## Building the native tools

```
cmake -S tools/native -B build/tools -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/tools -j2
```

The project uses the pinned checkouts in `third_party/checkouts/` and never modifies them. On Linux and MinGW,
DirectXTex needs the `directxmath` and `directx-headers` CMake packages. Both are header-only. At configure time
they are configured and installed once into `build/tools/prefix` (the stamp files are `.DirectXMath.installed`
and `.DirectX-Headers.installed`). DirectXMath also includes `<sal.h>`, which only the Windows SDK provides.
`tools/native/compat/sal.h` supplies empty SAL macros, and only non-Windows builds put it on the include path.

On Windows/MSVC the same commands apply in an x64 Developer prompt. DirectXTex builds against the Windows SDK with
`BUILD_TOOLS`, `BUILD_SAMPLE`, `BUILD_DX11`, `BUILD_DX12` and `BC_USE_OPENMP` all OFF. The CRT is dynamic (`/MD`).
**The MSVC build has not been run**: only the Linux GCC 13 build is evidenced
(`docs/evidence/v1/tools-build.txt`). Use `flock`/`nice` or the repository guard for builds and batches, with at
most `-j2`.

### Tool discovery

The Python side looks for the tools in this order: `--tools-dir DIR`, then the `BOBBIN_TOOLS_DIR` environment
variable, then `<repo>/build/tools/`. On Windows the names get `.exe`. If a tool is missing, the run stops with a
compile failure (exit 6) and a message giving the build commands. Tests that need the tools skip with that message.

## bobbin_meshtool

`bobbin_meshtool INPUT.bmi OUTPUT.bmo` prints one JSON report. `bobbin_meshtool --version` prints the tool and
meshoptimizer versions. Exit codes: 0 ok, 2 invalid input, 6 IO failure. The binary formats are documented at the
top of `tools/native/src/meshtool.cpp`:

* **BMI1 input**: vertex count, submesh count, LOD target ratios (0..7, strictly decreasing in (0,1)),
  `max_error` (relative to the mesh extent), vertices (12 floats: position, normal, tangent, uv0), and
  per-submesh indices.
* **BMO1 output**: the final vertex buffer, the LOD table (`error_m`, relative error, and per-submesh
  `(first, count)`), and the index buffer laid out as LOD-major, then submesh.

Processing steps:

1. Remove exact duplicate vertices.
2. Optimise LOD0 for the vertex cache, per submesh.
3. Build each LOD from LOD0 with `meshopt_simplifyWithAttributes`:
   * attributes are normal (weight 0.5) and uv0 (weight 1.0);
   * options are `LockBorder | Sparse`, run per submesh, so open boundaries, silhouette borders and material
     boundaries stay locked;
   * the target is `ratio x LOD0 count`;
   * the error limit is `max_error` converted to the submesh's own extent.
4. `error_m` is the result error times the extent scale (`meshopt_simplifyScale`). It is the maximum over
   submeshes, clamped so it never decreases.
5. If a LOD would remove less than 10 % of the previous LOD's indices, or would have no triangles, the tool stops
   and reports the reason in `stopped`. It never emits a copy LOD.
6. Optimise each LOD for the vertex cache, then reorder vertex fetch over LOD0. LODs reference only LOD0 vertices.

## bobbin_texc

```
bobbin_texc --role base   --base IMG [--alpha opaque|mask|blend] [--alpha-cutoff C] [--format bc7|bc3|bc1]
bobbin_texc --role normal --normal IMG
bobbin_texc --role orm    (--orm IMG | [--ao IMG] [--roughness IMG] [--metallic IMG])
                          [--ao-const A] [--roughness-const R] [--metallic-const M]
common: --out OUT.dds [--max-size N] [--quality default|quick] [--threads N] [--no-wrap] [--decode-check]
```

Input and sizing:

* Input is PNG (8- or 16-bit, grey, RGB or RGBA) or JPEG, decoded with stb_image 2.34.
* The output size is the largest input, scaled so its longer side is at most `--max-size` (default 1024), aspect
  preserved. Each side is then rounded down to a multiple of 4 so that D3D can create BC textures.
* Resizing uses a triangle filter with the DirectXTex non-WIC path and wraps at the edges, because these are
  tiling textures.
* The tool always builds a full mip chain with `GenerateMipMaps`: box filter for power-of-two sizes, triangle
  otherwise.

Each role is processed as follows:

| Role | Processing | Output |
|---|---|---|
| base | sRGB is decoded to linear float once. Resize and mips run in linear float. The `_SRGB` encoder re-encodes once. DirectXTex applies linear to sRGB only for a float source and an `_SRGB` target, so nothing is converted twice. For `opaque`, alpha is forced to 1. For `mask`, `ScaleMipMapsAlphaForCoverage` keeps alpha-test coverage at the cutoff. | BC7_UNORM_SRGB (99), or BC3_UNORM_SRGB (78) / BC1_UNORM_SRGB (72, opaque only) |
| normal | Input is an OpenGL/glTF +Y map. Each vector is decoded, normalised, filtered, then renormalised at every mip; negative Z is folded onto the hemisphere. RG = XY. | BC5_UNORM (83) |
| orm | Linear data. Either a pre-packed map (Poly Haven ARM: R AO, G roughness, B metallic) or greyscale maps (R channel) packed into R=AO, G=roughness, B=metallic. Missing channels use the constants. | BC7_UNORM (98) |

Output and quality:

* The DDS is written with `DDS_FLAGS_FORCE_DX10_EXT`.
* The JSON result has `format`, `width`, `height`, `mips`, `bytes`, `sha256`, and the source hashes, sizes and bit
  depths.
* `--decode-check` reloads the written file with DirectXTex and decompresses every mip. It reports metrics for mip
  0 against the exact uncompressed image given to the encoder: PSNR in sRGB8 for base, PSNR in linear8 for ORM,
  and mean/p99/max angular error for normals. It also reports each mip's mean value and alpha coverage.
* `--quality quick` uses `TEX_COMPRESS_BC7_QUICK`. On one 1K brick map it was about 20x faster than default, at
  42.5 dB against 45.0 dB.
* `--threads` splits each mip into 64-row bands. Block results do not depend on the split. The default is 1.

## assetc commands (version-2 sources)

```
python tools/assetc/assetc.py inspect-v2 WORLD.json [--tools-dir D] [--cache-dir C]
python tools/assetc/assetc.py compile-v2 WORLD.json NEW_DIR [--tools-dir D] [--cache-dir C]
```

`compile-v2` writes `NEW_DIR/objects/<digest>` (OWPK envelopes) and `NEW_DIR/index.json`, a version-3 index with
`parent: "none"`. An existing directory is never reused. Exit codes: 0 ok, 1 invalid input, 5 cancelled, 6
tool/IO failure. The version-1 `inspect`/`compile` commands are unchanged.

### Shaded GLB profile (MSH2)

* The GEO1 scene rules still apply: one scene, one node, one mesh, identity transform, no skins, morphs,
  animation, cameras, sparse or compressed data, and an embedded buffer and images.
* A mesh can have 1..256 triangle-list primitives. Primitives with the same material index are merged into one
  submesh (at most 64). A primitive with no material uses slot 0.
* Allowed attributes: POSITION, NORMAL, TANGENT, TEXCOORD_0 (float, or normalized u8/u16), TEXCOORD_1 and COLOR_0
  (both ignored). Any other attribute, including JOINTS or WEIGHTS, is rejected.
* `KHR_materials_*` and `KHR_texture_transform` may appear in `extensionsUsed` and inside `materials`, and are
  ignored. Any required extension, any other extension, and any extension outside materials is rejected.
* Missing normals are generated as smooth, area-weighted normals over vertices that share a position. glTF itself
  specifies flat normals in this case; smooth normals were requested for V1.
* Missing tangents are generated by per-triangle accumulation plus Gram-Schmidt. Supplied tangents are kept,
  normalised, with w snapped to ±1.
* **Tangent convention (MSH2):** tangent.xyz points towards increasing u. w is chosen so that
  `B = w * cross(N, T)` points towards *decreasing* v (image up, since glTF v points down):
  `w = +1 if dot(cross(N,T), -dP/dv) >= 0 else -1`. This is the glTF/MikkTSpace convention that Blender's
  exporter writes; the shader applies OpenGL (+Y) normal maps without flipping Y again.
* Positions stay in GLB Y-up mesh space and are never converted again. The AABB and radius (half the diagonal,
  rounded up to float32) are computed from the final vertices.

### Collision (COL1)

* `mesh`: LOD0 positions are welded by exact float32 value. Triangles are removed when
  `|cross(b-a, c-a)| <= 1e-12 m²`, computed in float64. The validator rejects exactly those triangles.
* `convex`: support points along 1024 Fibonacci directions plus the ±axes, halving the direction count until there
  are at most 256 points. Flat or degenerate sets are rejected.
* `box`: the LOD0 AABB, with a minimum half extent of 1 mm.
* The surface ID comes from the asset's slot-0 material.

## Revision store, version 3

```
python tools/assetc/revision.py STORE EXPECTED (--source WORLD.json | --delta PACKET.json | --rollback DIGEST)
       [--cancel-file PATH] [--tools-dir D] [--cache-dir C] [--progress] [--collections MEMBERS.json (v1 only)]
```

* **Full snapshot.** A version-2 source produces a version-3 index. As for version 2, IDs already published
  (assets, materials, placements, collections and every feature) must stay present; remove them with an explicit
  delete. The world UUID and cell size are fixed.
* **Migration.** A version-1 or version-2 store migrates when the snapshot has matching IDs. Rollback to the
  older revisions keeps working.
* **Mixing versions.** A version-1 source or a v1 delta packet on a version-3 store is rejected.
* **Delta packets, version 2.** Every packet has `{"version": 2, "world": <uuid>, "kind": ...}` plus:

  | Kind | Fields |
  |---|---|
  | `asset` | `value` (source asset) |
  | `material` | `value` (source material) |
  | `placement` | `value` |
  | `collection` | `id`, `attach`, `detach` |
  | `feature` | `list`, `value` (insert, or replace by id) |
  | `delete` | `type` (asset, material, placement, collection or `feature:<list>`), `id` |
  | `transaction` | `operations`: 1..4096 operation objects `{kind, ...fields}` with no nested transaction |

  Operations apply in order to one copy of the index. The result is validated once and selected atomically,
  otherwise nothing changes. Relative paths in a packet resolve against the packet's directory. A transform-only
  placement update stores no new objects.
* **Checks.** The expected parent is checked inside the writer lock. If the lock is held, or the parent is stale,
  the publish fails with `ParentConflict` (exit 4).
* **Cancellation.** If the `--cancel-file` path exists at any checkpoint, nothing is selected and the run exits
  with code 5. Checkpoints: before compiling, before each material, asset and delta operation, before storing,
  and before pointer replacement. Objects already stored are immutable and unreachable, and are harmless.
* **Progress.** `--progress` writes JSON lines to stderr: `stage`, `texture`, `asset` and `selected` (with cache
  statistics).
* **Exit codes.**

  | Code | Meaning |
  |---|---|
  | 0 | Selected. |
  | 1 | Invalid input or validation failure. This is the existing documented code. ASSET_PIPELINE.md proposes 2, and 2 is still argparse usage. |
  | 4 | Stale parent or writer lock busy. |
  | 5 | Cancelled. |
  | 6 | IO, native tool or compile failure. Before V1 this was 1. |

Version-3 limits:

| Limit | Value |
|---|---|
| Index | 64 MiB |
| Object | 64 MiB |
| v2 source manifest and v2 packet | 64 MiB |
| Records | 16,384 assets; 16,384 materials; 262,144 placements; 4,096 per feature list; 16,384 collections |
| Aggregate verified bytes | 8 GiB per revision (a resource guard, not set by the contract) |

Versions 1 and 2, and v1 packets, keep the 8 MiB limits.

### What verify() checks for version 3

* **Index schema.** `schemas/revision.v3.schema.json`: field sets, types, numeric ranges, canonical UUIDs,
  64-hex digests and list limits.
* **References.**
  * IDs are unique across the world, materials, assets, placements, collections, features, rooms and portals.
  * Asset materials exist. Placement assets exist. Rotations are unit length, and the owner cell matches the cell
    size.
  * Collection members are existing placements, each in at most one collection.
  * Interior shells are placements. Portal ends are rooms of that interior or `outside`, and the two ends
    differ. Portal doors are door features.
  * Door placements and door portals resolve.
  * Water bottom is at or below the surface.
  * Vehicle definitions and roads hold bounded JSON.
* **Objects.** Every reachable digest is loaded and its SHA-256 and envelope are checked. The object must be the
  right type for its role, and it is semantically validated:

  | Role | Object |
  |---|---|
  | mesh | MSH2 or GEO1 |
  | collision | COL1 |
  | base texture | DDS with an sRGB format (72/78/99/29) |
  | normal texture | DDS 83 |
  | ORM texture | DDS 98 |

  The asset's `bounds` must equal the MSH2 header AABB (for GEO1, the position bounds). Every submesh material
  slot must be below the length of the asset's material list.

### Semantic payload validators (`PAYLOAD_VALIDATORS`)

| Magic | Rejects |
|---|---|
| `MSH2` | Wrong magic or version; counts outside limits (vertices, indices, submeshes, LODs); nonzero flags or reserved fields; length not exactly equal to the sum; nonfinite AABB or radius; min > max; radius below half the diagonal minus 1e-3; slot > 63; LOD reserved field; LOD0 error ≠ 0; negative or decreasing errors; ranges outside the index buffer or not multiples of 3; an empty LOD0 submesh; nonfinite vertex data; positions outside the AABB ±1e-3; normal or tangent length outside 1±0.01; tangent w not exactly ±1; index ≥ vertex count. |
| `COL1` | Wrong version, kind or surface; reserved fields; bad AABB; exact length; mesh counts (3..262,144 vertices, 3..1,572,864 indices, multiple of 3); convex 4..256 points with zero indices; box counts; box half extents ≤ 0; box disagreeing with the AABB; nonfinite values; vertices outside the AABB; index range; degenerate triangles. |
| `DDS ` | Wrong magic or header size; missing required flags; volume or cube textures; missing DX10 FourCC or pixel-format size; DXGI format outside the allowed list; dimension other than 2D; array size other than 1; miscFlags2 > 4; sides outside 1..4096; mip count above floor(log2(max))+1 (mipMapCount 0 means 1); data length not exactly the sum of the mips, with BC mips rounded up to 4x4 blocks. |

## Cache behaviour

`--cache-dir`, otherwise `BOBBIN_ASSET_CACHE`, otherwise `<repo>/build/assetc-cache`, holds:

* `texture/xx/<key>.bin|.json`. The key is SHA-256 over: the compiler version, the texc executable's SHA-256 and
  `--version`, the role, every input map's name and SHA-256, and all settings (size, alpha, cutoff, constants,
  quality).
* `mesh/xx/<key>.bin|.json` (MSH2 plus COL1). The key is SHA-256 over: the compiler version, the meshtool
  identity, the GLB SHA-256, the LOD settings, the material count, the collision kind and the surface.

The same bytes and settings reuse the cached output without starting the tool. Every hit is re-hashed against
its metadata, revalidated, and checked for the role's DXGI format. A torn or tampered entry is recompiled.
Rebuilding a tool changes its SHA-256, which invalidates its entries. The cache is a private build directory. The
store, not the cache, is the record of what was published. Environment knobs: `BOBBIN_TEXC_QUALITY`
(default `quick`) and `BOBBIN_TEXC_THREADS` (default 2).

## Starter materials

`assets/starter_materials.json` (version 1) lists 14 entries: 12 Poly Haven 2K materials with files under
`assets/materials/<name>/`, plus the constant-only `glass` and `water_edge`. Each entry records:

* provider, page and API URLs;
* exact download URLs, provider MD5 values and SHA-256 values;
* map semantics (base sRGB JPEG; OpenGL normal `nor_gl` PNG; ARM JPEG = R AO, G roughness, B metallic);
* `tile_m`, from the provider's physical dimensions;
* surface ID, runtime size and constants.

`assets/materials/<name>/provider_record.json` keeps the provider API response. `tools/assetc/starter.py`
compiles every map with `--decode-check`, writes `build/starter-dds/`, and fails if base/ORM PSNR is 30 dB or
less, or the normal mean error is 5° or more (evidence: `docs/evidence/v1/tools-materials.txt`).

## Known limitations

* The MSVC build is unverified, and the C++ runtime's equivalents of these validators are separate work.
* `error_m` is meshoptimizer's combined result error, which includes the weighted attribute error, times the
  extent. It is a conservative upper bound on geometric deviation, not a measured Hausdorff distance.
* Convex hulls are support-point sets, not exact hull vertex sets. Some interior-adjacent points may remain, and
  Jolt rebuilds the hull at runtime.
* COL1 carries one surface ID per shape, taken from slot 0. Per-triangle surfaces need a contract change.
* BC7 `quick` is the batch default because of CPU cost: about 6 s per 1K map at 2 threads, against about 130 s
  for `default`. Use `--quality default` for final assets.
* Textures always wrap at the edges, and non-tiling maps need `--no-wrap` (not yet exposed per material).
* Alpha uses straight (not premultiplied) box filtering, so colour bleeds from transparent texels in `mask` and
  `blend` materials.
* Vehicle definitions are checked only as bounded JSON objects, because no vehicle schema exists yet.
* Poly Haven's CC0 licence page could not be fetched from the acquisition container, so the licence is recorded
  from the provider's published policy and must be rechecked before release. The `ambientcg.com` pages can be
  fetched, but its archives are served from `acg-download.struffelproductions.com`, which the proxy blocks.
