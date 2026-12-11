#include "forge/terrain/MeshCache.hpp"

#include <cstdio>
#include <cstring>
#include <fstream>

#include "forge/geo/Hash.hpp"

namespace forge {

namespace {
constexpr char kMagic[8] = {'W', 'F', 'M', 'E', 'S', 'H', '0', '1'};

template <class T>
void write_vec(std::ofstream& out, const std::vector<T>& v) {
    const uint64_t n = v.size();
    out.write(reinterpret_cast<const char*>(&n), sizeof n);
    out.write(reinterpret_cast<const char*>(v.data()), (std::streamsize)(n * sizeof(T)));
}
template <class T>
bool read_vec(std::ifstream& in, std::vector<T>& v, uint64_t max_n) {
    uint64_t n = 0;
    if (!in.read(reinterpret_cast<char*>(&n), sizeof n) || n > max_n) return false;
    v.resize(n);
    return (bool)in.read(reinterpret_cast<char*>(v.data()), (std::streamsize)(n * sizeof(T)));
}
}  // namespace

uint64_t tile_edit_hash(const EditSet& edits, const Tile& t) {
    uint64_t h = tile_key(t);
    for (int dj = -1; dj <= 1; ++dj)
        for (int di = -1; di <= 1; ++di) {
            Tile n = t;
            if ((di || dj) && !tile_neighbor(t, di, dj, n)) continue;
            const uint64_t k = tile_key(n);
            const Raster* r = edits.find(k);
            h = hash_combine(h, r ? EditSet::row_hash(k, *r) : mix64(k));
        }
    return h;
}

std::filesystem::path mesh_cache_path(const std::filesystem::path& dir, const MeshCacheKey& key) {
    char name[96];
    std::snprintf(name, sizeof name, "%016llx-g%d.%d-%016llx.mesh", (unsigned long long)key.tile_key, key.generator_major,
                  key.generator_minor, (unsigned long long)key.edit_hash);
    return dir / name;
}

bool write_mesh_cache(const std::filesystem::path& dir, const MeshCacheKey& key, const TileMesh& m) {
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    const auto path = mesh_cache_path(dir, key);
    const auto tmp = std::filesystem::path(path.string() + ".tmp");
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        if (!out) return false;
        out.write(kMagic, sizeof kMagic);
        write_vec(out, m.positions);
        write_vec(out, m.normals);
        write_vec(out, m.uvs);
        write_vec(out, m.indices);
        if (!out) return false;
    }
    std::filesystem::rename(tmp, path, ec);  // a reader never sees a half-written entry
    return !ec;
}

bool read_mesh_cache(const std::filesystem::path& dir, const MeshCacheKey& key, TileMesh& out) {
    std::ifstream in(mesh_cache_path(dir, key), std::ios::binary);
    if (!in) return false;
    char magic[8];
    if (!in.read(magic, sizeof magic) || std::memcmp(magic, kMagic, sizeof kMagic) != 0) return false;
    constexpr uint64_t nv = (uint64_t)kChunkSamples * kChunkSamples;
    TileMesh m;
    if (!read_vec(in, m.positions, nv * 3) || !read_vec(in, m.normals, nv * 3) || !read_vec(in, m.uvs, nv * 2) ||
        !read_vec(in, m.indices, (uint64_t)kChunkIntervals * kChunkIntervals * 6))
        return false;
    out.positions = std::move(m.positions);
    out.normals = std::move(m.normals);
    out.uvs = std::move(m.uvs);
    out.indices = std::move(m.indices);
    return true;
}

}  // namespace forge
