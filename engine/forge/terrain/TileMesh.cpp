#include "forge/terrain/TileMesh.hpp"

#include <cmath>

#include "forge/geo/Hash.hpp"

namespace forge {

TileMesh build_tile_mesh(const Tile& t, const HeightSource& heights) {
    TileMesh m;
    m.tile = t;
    const int64_t I0 = (int64_t)t.i * kChunkIntervals, J0 = (int64_t)t.j * kChunkIntervals;
    CubeInt centre;
    lattice_point(t.face, kSampleLevel, I0 + kChunkIntervals / 2, J0 + kChunkIntervals / 2, centre);
    m.frame = LocalFrame::at_ecef(lattice_ecef(centre, 0.0));

    // Positions with a one-sample halo (halo corners that do not exist at cube corners are skipped).
    constexpr int H = kChunkSamples + 2;
    std::vector<DVec3> grid((size_t)H * H);
    auto at = [&](int i, int j) -> DVec3& { return grid[(size_t)(j + 1) * H + (i + 1)]; };
    const size_t nv = (size_t)kChunkSamples * kChunkSamples;
    m.heights_mm.resize(nv);
    m.sample_keys.resize(nv);
    m.ecef.resize(nv);
    for (int j = -1; j <= kChunkSamples; ++j)
        for (int i = -1; i <= kChunkSamples; ++i) {
            const bool halo_corner = (i < 0 || i >= kChunkSamples) && (j < 0 || j >= kChunkSamples);
            if (halo_corner) continue;
            CubeInt c;
            if (!lattice_point(t.face, kSampleLevel, I0 + i, J0 + j, c)) continue;
            const int32_t h = heights.height_mm(c);
            at(i, j) = lattice_ecef(c, h / 1000.0);
            if (i >= 0 && i < kChunkSamples && j >= 0 && j < kChunkSamples) {
                const size_t v = (size_t)j * kChunkSamples + i;
                m.heights_mm[v] = h;
                m.sample_keys[v] = canonical_sample_key(c);
                m.ecef[v] = at(i, j);
            }
        }

    m.positions.resize(nv * 3);
    m.normals.resize(nv * 3);
    m.uvs.resize(nv * 2);
    for (int j = 0; j < kChunkSamples; ++j)
        for (int i = 0; i < kChunkSamples; ++i) {
            const size_t v = (size_t)j * kChunkSamples + i;
            const DVec3 l = m.frame.to_local(m.ecef[v]);
            const DVec3 n = m.frame.dir_to_local(normalize(cross(at(i + 1, j) - at(i - 1, j), at(i, j + 1) - at(i, j - 1))));
            m.positions[3 * v] = (float)l.x, m.positions[3 * v + 1] = (float)l.y, m.positions[3 * v + 2] = (float)l.z;
            m.normals[3 * v] = (float)n.x, m.normals[3 * v + 1] = (float)n.y, m.normals[3 * v + 2] = (float)n.z;
            m.uvs[2 * v] = (float)i / kChunkIntervals, m.uvs[2 * v + 1] = (float)j / kChunkIntervals;
        }

    m.indices.reserve((size_t)kChunkIntervals * kChunkIntervals * 6);
    for (int j = 0; j < kChunkIntervals; ++j)
        for (int i = 0; i < kChunkIntervals; ++i) {
            const uint32_t a = (uint32_t)(j * kChunkSamples + i), b = a + 1, d = a + kChunkSamples, c = d + 1;
            // u x v = outward normal, so (a, b, c) is counter-clockwise seen from above
            m.indices.insert(m.indices.end(), {a, b, c, a, c, d});
        }
    return m;
}

uint64_t mesh_hash(const TileMesh& m) {
    std::vector<int64_t> q;
    q.reserve(m.positions.size() * 2 + m.indices.size());
    for (float p : m.positions) q.push_back(std::llround((double)p * 1e4));
    for (float n : m.normals) q.push_back(std::llround((double)n * 1e6));
    for (uint32_t i : m.indices) q.push_back(i);
    return hash_bytes(q.data(), q.size() * sizeof(int64_t), tile_key(m.tile));
}

}  // namespace forge
