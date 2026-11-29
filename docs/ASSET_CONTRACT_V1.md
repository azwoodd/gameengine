# Bobbin Mill V1 asset and world contract

Status: **lead-owned, frozen for V1 implementation** (ADR-010). Supersedes nothing: the GEO1 fixture
profile (docs/GLB_SUBSET.md, docs/WORLD_FORMAT.md) and revision versions 1 and 2 remain readable and
verifiable. All integers and floats are little-endian. All floats are IEEE-754 binary32 and must be
finite. Every compiled payload is stored inside the unchanged 64-byte OWPK 1.0 envelope; the object
file name is the SHA-256 of the whole envelope, as before.

Coordinates follow docs/COORDINATE_SYSTEM.md: authoring (Blender, source manifests) is +X east,
+Y north, +Z up; runtime is +X east, +Y up, -Z north; metres. The basis change happens once, in the
compiler, for placements and features. GLB mesh data is already Y-up and is never converted again.

## 1. Payload types and semantic validation

`tools/assetc/assetc.py:PAYLOAD_VALIDATORS` maps the first four payload bytes to a validator. The
revision verifier runs the validator for every object reachable from a revision before it can be
selected. The C++ runtime runs equivalent checks before use (engine/assets/). A matching digest is
never treated as proof of validity.

| Magic | Type | Limits |
|---|---|---|
| `GEO1` | positions + indices (fixture, unchanged) | 65536 vertices, 65536 indices |
| `MSH2` | shaded mesh with submeshes and LODs | 1,048,576 vertices; 8,388,608 indices; 64 submeshes; 8 LODs |
| `COL1` | collision shape | mesh 262,144 vertices / 1,572,864 indices; convex 4..256 points |
| `DDS ` | DDS texture with DX10 header | 2D, 1..4096 px per side, full or partial mip chain |

Maximum object size: 64 MiB. Maximum v3 revision index: 64 MiB. (Version 1/2 keep 8 MiB.)

### 1.1 MSH2 (shaded mesh), format_version 1

Fixed 64-byte header:

| Offset | Type | Field |
|---|---|---|
| 0 | char[4] | `MSH2` |
| 4 | u32 | format_version = 1 |
| 8 | u32 | vertex_count (1..1,048,576) |
| 12 | u32 | index_count, total over all LODs (3..8,388,608) |
| 16 | u32 | submesh_count S (1..64) |
| 20 | u32 | lod_count L (1..8) |
| 24 | u32 | flags = 0 (reserved; nonzero rejected) |
| 28 | u32 | reserved = 0 |
| 32 | f32[3] | aabb_min (local mesh space, runtime axes) |
| 44 | f32[3] | aabb_max |
| 56 | f32 | radius: bounding sphere about the AABB centre, >= half the AABB diagonal minus 1e-3 |
| 60 | u32 | reserved = 0 |

Then, in order, with no padding:

1. Submesh table: S x u32 `material_slot` (0..63). Slot indexes the asset's `materials` list.
2. LOD table: L records of `f32 error_m, u32 reserved(=0)` followed by S x `(u32 first_index, u32 index_count)`.
   LOD 0 has error 0 and every submesh count > 0. Errors are non-decreasing. Each range lies inside
   the index buffer and its count is a multiple of 3. A later LOD may have count 0 for a submesh.
   `error_m` is the simplifier's object-space geometric deviation in metres (meshoptimizer result error
   scaled by the mesh extent); the runtime converts it to projected pixels for selection.
3. Vertices: vertex_count x 48 bytes: position f32x3, normal f32x3 (unit length +-0.01), tangent f32x4
   (xyz unit length +-0.01, w = +1 or -1: bitangent = w * cross(normal, tangent)), uv0 f32x2.
   UV convention: glTF (origin top-left, v down). Normal maps are OpenGL/glTF convention (+Y up); the
   shader does not flip Y again.
4. Indices: index_count x u32, each < vertex_count.

The payload length must equal the sum exactly. Positions must lie within the AABB (+-1e-3 m).

### 1.2 COL1 (collision), format_version 1

64-byte header: `COL1`, u32 version=1, u32 kind (1 triangle mesh, 2 convex hull, 3 box),
u32 vertex_count, u32 index_count, u32 surface (table below), f32[3] aabb_min, f32[3] aabb_max,
u32[4] reserved = 0. Body:

* kind 1: vertex_count (3..262,144) x f32x3, index_count (3..1,572,864, multiple of 3) x u32 < vertex_count.
* kind 2: vertex_count (4..256) x f32x3, index_count = 0.
* kind 3: vertex_count = 0, index_count = 0, then f32x3 half_extents (> 0) and f32x3 centre.

Coordinates are local to the asset, runtime axes, metres. Degenerate triangles (zero area) are
removed by the compiler and rejected by the validator.

Surface IDs: 0 default, 1 asphalt, 2 concrete, 3 cobble, 4 grass, 5 soil, 6 wood, 7 metal, 8 brick,
9 glass, 10 stone, 11 water_edge. The runtime maps them to friction/restitution (engine/physics).

### 1.3 DDS

`DDS ` magic, 124-byte header, `DX10` FourCC and 20-byte DX10 header are mandatory. Resource
dimension 3 (2D), array size 1, no cube flag. Allowed DXGI formats: 71/72 BC1 (UNORM/SRGB),
77/78 BC3, 80 BC4_UNORM, 83 BC5_UNORM, 95 BC6H_UF16, 98/99 BC7 (UNORM/SRGB), 28/29 R8G8B8A8.
Mip count 1..floor(log2(max(w,h)))+1. The data length must equal the sum of all mip sizes
(block-compressed mips round up to whole 4x4 blocks). Colour-space usage: base colour SRGB,
normal BC5 UNORM (RG = XY, Z reconstructed), ORM BC7 UNORM (R occlusion, G roughness, B metallic).

## 2. Source manifest version 2 (authoring -> compiler)

`schemas/source.v2.schema.json`. Version 1 manifests stay valid and compile to GEO1 as before.
Paths are relative to the manifest directory and pass `assetc.safe`. Positions are authoring axes.

```json
{
  "version": 2,
  "id": "<world uuid>",
  "cell_m": 125,
  "materials": [{"id": "<uuid>", "name": "brick_wall_001", "base_color": [1,1,1,1],
                 "metallic": 0, "roughness": 1, "alpha": "opaque", "alpha_cutoff": 0.5,
                 "surface": "brick", "max_size": 1024,
                 "textures": {"base": "tex/brick_diff.png", "normal": "tex/brick_nor_gl.png",
                              "orm": null, "ao": "tex/brick_ao.png", "roughness": "tex/brick_rough.png",
                              "metallic": null}}],
  "assets": [{"id": "<uuid>", "glb": "meshes/lamp.glb", "materials": ["<material uuid>", "..."],
              "collision": "mesh", "lod": {"ratios": [0.5, 0.25], "max_error": 0.02},
              "cast_shadow": true}],
  "placements": [{"id": "<uuid>", "asset": "<uuid>", "position_m": [x,y,z],
                  "rotation_xyzw": [0,0,0,1], "scale": 1}],
  "collections": {"<collection uuid>": ["<placement uuid>", "..."]},
  "features": {"spawns": [], "water": [], "interiors": [], "doors": [], "vehicles": [], "roads": []}
}
```

* `materials[].textures`: `orm` is a pre-packed map; otherwise the compiler packs `ao`, `roughness`
  and `metallic` greyscale maps into ORM (missing channels take the material constants: AO 1,
  roughness, metallic). Any map may be null; constants then apply.
* `assets[].materials[i]` is the material for GLB material index i. Primitives with no material use
  slot 0. `collision`: `mesh` | `convex` | `box` | `none`. `lod`: null for none; ratios are target
  index fractions for LOD1.. (max 7). `max_error` bounds simplification (relative to mesh extent).
* Features (authoring axes):
  * `spawns`: `{id, position_m, yaw_deg}`
  * `water`: `{id, polygon_m: [[x,y],...] (3..256), surface_z_m, bottom_z_m}`
  * `interiors`: `{id, shell: <placement uuid>, rooms: [{id, bounds: [[min],[max]]}], portals: [...]}`
    with rooms and portals exactly as schemas/interior.schema.json but expressed in the shell
    placement's local **runtime** frame (Y up), as in fixtures/golden/interior.json.
  * `doors`: `{id, placement: <uuid>, hinge_local_m: [x,y,z], open_deg: 90, portal: <uuid>|null, open: false}`
  * `vehicles`: `{id, definition: "vehicles/hatchback.json", position_m, yaw_deg}`
  * `roads`: `{id, kind, name, lanes, oneway, width_m, layer, points_m: [[x,y,z],...], source: {...}}`

## 3. Revision index version 3

Written by `tools/assetc/revision.py`, read by the runtime (engine/world/Revision.cpp).

```json
{"version": 3, "parent": "none|<digest>", "world": "<uuid>", "cell_m": 125,
 "assets": {"<uuid>": {"mesh": "<digest>", "collision": "<digest>|null",
                       "materials": ["<material uuid>"], "cast_shadow": true,
                       "bounds": [minx, miny, minz, maxx, maxy, maxz], "streaming": "cell|always"}},
 "materials": {"<uuid>": {"name": "...", "base_color": [r,g,b,a], "metallic": m, "roughness": r,
                          "alpha": "opaque|mask|blend", "alpha_cutoff": c, "surface": "brick",
                          "textures": {"base": "<digest>|null", "normal": "<digest>|null", "orm": "<digest>|null"}}},
 "placements": [{"id", "asset", "runtime_m", "rotation_xyzw", "scale", "owner_cell"}],
 "collections": {"<uuid>": ["<placement uuid>"]},
 "features": {"spawns": [...], "water": [...], "interiors": [...], "doors": [...], "vehicles": [...], "roads": [...]}}
```

* Placement records are identical to version 2 (runtime axes, owner cell = floor of runtime X and -Z).
* Features are in runtime axes: spawns `position_m`; water `polygon_m` becomes `[[x,z],...]` runtime
  with `surface_y_m` and `bottom_y_m`; vehicles carry the validated definition object inline under
  `definition` plus `position_m`, `yaw_deg`; roads `points_m` runtime.
* Limits: 16,384 assets; 16,384 materials; 262,144 placements; 4,096 per feature list.
* Every mesh/collision/texture digest must name a stored object of the right payload type. Every
  material referenced by an asset must exist. Every door placement, interior shell and portal door
  reference must resolve. IDs are unique across worlds, assets, materials, placements, collections
  and features.

### 3.1 Publishing operations for version 3

* Full snapshot: `--source` with a version-2 manifest. As for version 2, previously published IDs
  that are missing require explicit deletion.
* `--delta PACKET.json` with `version: 2` packets. Kinds: `asset`, `material`, `placement`,
  `collection`, `feature` (`list`, `value`: insert or replace by id), `delete` (`type`: asset,
  material, placement, collection, or `feature:<list>`), and `transaction` (`operations`: a list of
  the other kinds, applied in order to one copy of the index; the result is validated once and
  selected atomically, or nothing changes). Transform-only placement updates reuse every stored
  object. Version-1 delta packets continue to work on version-2 stores.

## 4. Runtime activation

The runtime watches `<store>/active`. When it changes it verifies and prepares the new revision in the
background, swaps at a frame boundary after collision for the player's surroundings is ready, keeps
old GPU and physics resources until they are no longer referenced, and writes
`<store>/runtime_ack.json`: `{"revision": "<digest>", "state": "active|rejected", "reason": "..."}`.
Published does not mean active; tools wait for the acknowledgement.
