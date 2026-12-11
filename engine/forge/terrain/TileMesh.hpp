#pragma once
// Chunk tile mesh: 129 x 129 canonical samples -> vertex/index arrays in a local frame at the tile
// centre (float positions, engine axes), with normals from a one-sample halo that crosses tile and face
// edges. This is a derived cache (contract A4): it can always be rebuilt from heights and edits.
#include <cstdint>
#include <vector>

#include "forge/geo/CubeTile.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/terrain/HeightSource.hpp"

namespace forge {

struct TileMesh {
    Tile tile;
    LocalFrame frame;                  // origin: tile centre on the ellipsoid
    std::vector<float> positions;      // 3 per vertex, local frame (m)
    std::vector<float> normals;        // 3 per vertex, local frame, unit length
    std::vector<float> uvs;            // 2 per vertex, 0..1 across the tile
    std::vector<uint32_t> indices;     // triangles, counter-clockwise seen from above
    std::vector<int32_t> heights_mm;   // canonical sample heights
    std::vector<uint64_t> sample_keys; // canonical sample keys
    std::vector<DVec3> ecef;           // double-precision vertex positions
};

// t.level must be kChunkLevel. Vertex index = j * kChunkSamples + i.
TileMesh build_tile_mesh(const Tile& t, const HeightSource& heights);
// Hash of positions (quantised to 0.1 mm), normals (1e-6) and indices.
uint64_t mesh_hash(const TileMesh& m);

}  // namespace forge
