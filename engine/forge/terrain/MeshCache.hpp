#pragma once
// Disk cache of tile meshes (derived data, contract A4). Deleting the cache directory loses nothing: every
// entry is rebuilt from heights and edits. The key covers everything a mesh depends on: the tile, the
// height generator version, and the edit rasters of the tile and its eight neighbours (edge normals
// read one sample into the neighbours).
#include <cstdint>
#include <filesystem>

#include "forge/terrain/TerrainEdits.hpp"
#include "forge/terrain/TileMesh.hpp"

namespace forge {

struct MeshCacheKey {
    uint64_t tile_key = 0;
    int generator_major = 0;
    int generator_minor = 0;
    uint64_t edit_hash = 0;
};

uint64_t tile_edit_hash(const EditSet& edits, const Tile& t);
std::filesystem::path mesh_cache_path(const std::filesystem::path& dir, const MeshCacheKey& key);
bool write_mesh_cache(const std::filesystem::path& dir, const MeshCacheKey& key, const TileMesh& m);
// Restores positions, normals, uvs and indices. Returns false if the entry is missing or malformed.
bool read_mesh_cache(const std::filesystem::path& dir, const MeshCacheKey& key, TileMesh& out);

}  // namespace forge
