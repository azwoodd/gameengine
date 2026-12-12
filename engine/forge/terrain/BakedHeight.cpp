#include "forge/terrain/BakedHeight.hpp"

#include <algorithm>
#include <stdexcept>
#include <utility>

namespace forge {
namespace {
constexpr int K = kChunkIntervals, S = kChunkSamples;
constexpr int64_t span = int64_t{1} << kSampleLevel;

int32_t rounded(int64_t n, int64_t d) {
    return static_cast<int32_t>((n + (n < 0 ? -d/2 : d/2)) / d);
}
}  // namespace

BakedHeight::BakedHeight(uint64_t seed, Region region) : outside_(seed), region_(std::move(region)) {
    if (region_.empty() || region_.size() > kMaxTiles) throw std::invalid_argument("invalid M2 region size");
    face_ = int(region_.begin()->first >> 61);
    for (const auto& [key, chunk] : region_) {
        Tile t;
        if (!tile_from_key(key, t) || t.level != kChunkLevel || t.face != face_ ||
            chunk.millimetres.size() != S*S || chunk.blend.size() != S*S)
            throw std::invalid_argument("invalid M2 chunk");
        for (int32_t h : chunk.millimetres)
            if (h < -12000000 || h > 12000000) throw std::invalid_argument("implausible ellipsoid height");
    }
    // Every exposed edge must meet the unmodified synthetic planet. Interior
    // edges are duplicated on disk, so reject conflicting copies even at zero weight.
    for (const auto& [key, a] : region_) {
        Tile t;
        tile_from_key(key, t);
        for (int side = 0; side < 4; ++side) {
            const int di = side == 0 ? -1 : side == 1 ? 1 : 0;
            const int dj = side == 2 ? -1 : side == 3 ? 1 : 0;
            Tile next;
            if (!tile_neighbor(t, di, dj, next)) throw std::invalid_argument("invalid M2 neighbour");
            const auto other = region_.find(tile_key(next));
            for (int i = 0; i < S; ++i) {
                const int u = di ? (di < 0 ? 0 : K) : i;
                const int v = dj ? (dj < 0 ? 0 : K) : i;
                const int index = v*S+u;
                if (other == region_.end()) {
                    if (a.blend[index]) throw std::invalid_argument("nonzero M2 boundary");
                } else {
                    const Chunk& b = other->second;
                    const int opposite = (v-dj*K)*S+(u-di*K);
                    if (a.millimetres[index] != b.millimetres[opposite] || a.blend[index] != b.blend[opposite])
                        throw std::invalid_argument("conflicting M2 edge");
                }
            }
        }
    }
}

int32_t BakedHeight::height_mm(const CubeInt& p) const {
    if (!on_face(p, face_)) return outside_.height_mm(p);
    // Coarser vertices are exact subsets. Finer queries use bilinear interpolation
    // within the canonical cell. No geodetic reprojection in the worker hot path.
    const CubeInt q = p.level < kSampleLevel ? to_level(p, kSampleLevel) : p;
    int64_t i, j;
    face_coords(q, face_, i, j);
    const int64_t scale = int64_t{1} << (q.level-kSampleLevel);
    const int64_t x = i/scale, y = j/scale;
    if (x >= span || y >= span) return outside_.height_mm(p);
    const Tile tile{face_, kChunkLevel, uint32_t(x/K), uint32_t(y/K)};
    auto found = region_.find(tile_key(tile));
    if (found == region_.end()) return outside_.height_mm(p);
    const Chunk& c = found->second;
    const size_t n = size_t(y%K)*S+size_t(x%K);
    auto interpolate = [&](const auto& v) -> int32_t {
        if (scale == 1) return v[n];
        const int64_t dx = i%scale, dy = j%scale;
        return rounded(((scale-dx)*v[n]+dx*v[n+1])*(scale-dy) +
                       ((scale-dx)*v[n+S]+dx*v[n+S+1])*dy, scale*scale);
    };
    const int64_t w = interpolate(c.blend);
    if (w == 0) return outside_.height_mm(p);
    const int32_t h = interpolate(c.millimetres);
    if (w == 65535) return h;
    return rounded(w*h+(65535-w)*outside_.height_mm(p), 65535);
}

}  // namespace forge
