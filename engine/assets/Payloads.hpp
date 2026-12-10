// Compiled payload readers (docs/ASSET_CONTRACT_V1.md). Every reader validates the full semantic
// contract; a matching digest is not treated as proof of validity.
#pragma once
#include "core/Core.hpp"
#include "core/Math.hpp"

#include <string>
#include <vector>

namespace bm {

constexpr std::uint64_t kMaxObjectBytes = 64ull << 20;

// Verifies the OWPK 1.0 envelope and payload digest. Returns the payload span inside `envelope`.
ByteSpan unwrap_owpk(ByteSpan envelope);

struct MeshVertex {
    float px, py, pz;
    float nx, ny, nz;
    float tx, ty, tz, tw;
    float u, v;
};
static_assert(sizeof(MeshVertex) == 48);

struct IndexRange {
    std::uint32_t first = 0, count = 0;
};

struct MeshLod {
    float error_m = 0;
    std::vector<IndexRange> submeshes;  // one per submesh
};

struct MeshData {
    std::vector<MeshVertex> vertices;
    std::vector<std::uint32_t> indices;
    std::vector<std::uint32_t> material_slots;  // per submesh
    std::vector<MeshLod> lods;
    AABB bounds;
    float radius = 0;
    bool from_geo1 = false;  // positions-only fixture; normals derived per face
};

MeshData parse_geo1(ByteSpan payload);
MeshData parse_msh2(ByteSpan payload);
MeshData parse_mesh(ByteSpan payload);  // dispatch on magic

enum class CollisionKind : std::uint32_t { Mesh = 1, Convex = 2, Box = 3 };
enum class Surface : std::uint32_t {
    Default = 0, Asphalt, Concrete, Cobble, Grass, Soil, Wood, Metal, Brick, Glass, Stone, WaterEdge, Window, Count
};
const char* surface_name(Surface s);
Surface surface_from_name(const std::string& s);

struct CollisionData {
    CollisionKind kind = CollisionKind::Mesh;
    Surface surface = Surface::Default;
    std::vector<Vec3> vertices;
    std::vector<std::uint32_t> indices;
    Vec3 half_extents{}, center{};
    AABB bounds;
};
CollisionData parse_col1(ByteSpan payload);

// DXGI format numbers permitted by the contract.
enum class DxgiFormat : std::uint32_t {
    R8G8B8A8_UNORM = 28, R8G8B8A8_UNORM_SRGB = 29, BC1_UNORM = 71, BC1_UNORM_SRGB = 72, BC3_UNORM = 77,
    BC3_UNORM_SRGB = 78, BC4_UNORM = 80, BC5_UNORM = 83, BC6H_UF16 = 95, BC7_UNORM = 98, BC7_UNORM_SRGB = 99
};
struct DdsMip {
    std::uint32_t width, height;
    std::size_t offset, size, row_pitch;
};
struct DdsImage {
    DxgiFormat format{};
    std::uint32_t width = 0, height = 0;
    std::vector<DdsMip> mips;   // offsets into `data`
    Bytes data;                 // pixel data only (header stripped)
    std::size_t bytes_from_mip(std::uint32_t first_mip) const;
};
// Validates and parses a DDS payload. If first_mip > 0, only mips >= first_mip are copied into data
// (offsets rebased), so the CPU never holds unused high-resolution levels.
DdsImage parse_dds(ByteSpan payload, std::uint32_t first_mip = 0);
bool dxgi_is_block_compressed(DxgiFormat f);
std::uint32_t dxgi_block_bytes(DxgiFormat f);  // bytes per 4x4 block, or per pixel for uncompressed

}  // namespace bm
