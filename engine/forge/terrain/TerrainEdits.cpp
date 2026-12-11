#include "forge/terrain/TerrainEdits.hpp"

#include <algorithm>
#include <cmath>
#include <deque>
#include <set>

#include "forge/geo/Geodesy.hpp"
#include "forge/geo/Hash.hpp"

namespace forge {

namespace {

constexpr int64_t kTilesPerFace = (int64_t)1 << kChunkLevel;

DVec3 foot_point(DVec3 p) {
    const Geodetic g = ecef_to_geodetic(p);
    return geodetic_to_ecef({g.lat, g.lon, 0.0});
}

// Smooth falloff, 1 at the centre and 0 at the radius.
double falloff(double t) {
    const double s = 1.0 - t * t;
    return s * s;
}
// Flatten keeps full strength over the inner half of the radius.
double plateau(double t) { return t <= 0.5 ? 1.0 : falloff((t - 0.5) * 2.0); }

int16_t raster_at(const EditSet& e, const Tile& t, int ri, int rj) {
    const Raster* r = e.find(tile_key(t));
    return r ? (*r)[(size_t)rj * kChunkSamples + ri] : (int16_t)0;
}

}  // namespace

Tile owner_tile(const CubeInt& p, int& ri, int& rj) {
    const int f = canonical_face(p);
    int64_t I, J;
    face_coords(p, f, I, J);
    const int64_t i = std::min(I / kChunkIntervals, kTilesPerFace - 1);
    const int64_t j = std::min(J / kChunkIntervals, kTilesPerFace - 1);
    ri = (int)(I - i * kChunkIntervals);
    rj = (int)(J - j * kChunkIntervals);
    return Tile{f, kChunkLevel, (uint32_t)i, (uint32_t)j};
}

std::vector<TileSample> containing_tiles(const CubeInt& p) {
    std::vector<TileSample> out;
    for (int g = 0; g < 6; ++g) {
        if (!on_face(p, g)) continue;
        int64_t I, J;
        face_coords(p, g, I, J);
        auto candidates = [](int64_t X) {
            std::vector<int64_t> c;
            const int64_t a = X / kChunkIntervals;
            if (a < kTilesPerFace) c.push_back(a);
            if (X % kChunkIntervals == 0 && a > 0) c.push_back(a - 1);
            return c;
        };
        for (int64_t i : candidates(I))
            for (int64_t j : candidates(J))
                out.push_back({Tile{g, kChunkLevel, (uint32_t)i, (uint32_t)j}, (int)(I - i * kChunkIntervals),
                               (int)(J - j * kChunkIntervals)});
    }
    return out;
}

const Raster* EditSet::find(uint64_t tile_key) const {
    auto it = rasters_.find(tile_key);
    return it == rasters_.end() ? nullptr : &it->second;
}

void EditSet::set(uint64_t tile_key, Raster r) { rasters_[tile_key] = std::move(r); }

int32_t EditSet::delta_mm(const CubeInt& p) const {
    if (p.level != kSampleLevel) return 0;
    int ri, rj;
    const Tile t = owner_tile(p, ri, rj);
    return (int32_t)raster_at(*this, t, ri, rj) * 10;
}

uint64_t EditSet::row_hash(uint64_t tile_key, const Raster& r) {
    return hash_combine(hash_bytes(r.data(), r.size() * sizeof(int16_t), 0x45444954ull /* "EDIT" */), tile_key);
}

uint64_t EditSet::state_hash() const {
    uint64_t h = 0;
    for (auto& [k, r] : rasters_) h += row_hash(k, r);
    return h;
}

int32_t EditedHeight::height_mm(const CubeInt& p) const { return base_.height_mm(p) + edits_.delta_mm(p); }

std::vector<Tile> brush_tiles(const BrushOp& op) {
    const DVec3 c0 = foot_point(op.center);
    std::vector<Tile> out;
    std::set<uint64_t> seen;
    std::deque<Tile> queue{tile_at(c0, kChunkLevel)};
    seen.insert(tile_key(queue.front()));
    while (!queue.empty()) {
        const Tile t = queue.front();
        queue.pop_front();
        const DVec3 centre = tile_center_ecef(t);
        double rb = 0.0;
        for (int ci = 0; ci < 2; ++ci)
            for (int cj = 0; cj < 2; ++cj) rb = std::max(rb, length(lattice_ecef(tile_corner(t, ci, cj, kSampleLevel), 0.0) - centre));
        const bool first = out.empty();
        if (!first && length(centre - c0) > op.radius + rb * 1.02) continue;
        out.push_back(t);
        for (int di = -1; di <= 1; ++di)
            for (int dj = -1; dj <= 1; ++dj) {
                Tile n;
                if ((di || dj) && tile_neighbor(t, di, dj, n) && seen.insert(tile_key(n)).second) queue.push_back(n);
            }
    }
    std::sort(out.begin(), out.end(), [](const Tile& a, const Tile& b) { return tile_key(a) < tile_key(b); });
    return out;
}

std::map<uint64_t, Raster> compute_brush(const BrushOp& op, const HeightSource& base, const EditSet& current) {
    const DVec3 c0 = foot_point(op.center);
    struct Hit {
        CubeInt c;
        double t;
    };
    std::map<uint64_t, Hit> hits;  // keyed by canonical sample: shared samples are computed once
    for (const Tile& t : brush_tiles(op)) {
        for (int j = 0; j < kChunkSamples; ++j)
            for (int i = 0; i < kChunkSamples; ++i) {
                CubeInt c;
                lattice_point(t.face, kSampleLevel, (int64_t)t.i * kChunkIntervals + i, (int64_t)t.j * kChunkIntervals + j, c);
                const double d = length(lattice_ecef(c, 0.0) - c0);
                if (d <= op.radius) hits.emplace(canonical_sample_key(c), Hit{c, d / op.radius});
            }
    }
    auto total_mm = [&](const CubeInt& c) -> double { return (double)base.height_mm(c) + (double)current.delta_mm(c); };

    std::map<uint64_t, Raster> changes;
    for (auto& [key, hit] : hits) {
        const CubeInt& c = hit.c;
        const int32_t base_mm = base.height_mm(c);
        const int32_t old_cm = current.delta_mm(c) / 10;
        const double cur = (double)base_mm + old_cm * 10.0;
        double next = cur;
        switch (op.kind) {
            case BrushKind::Raise: next = cur + op.amount * 1000.0 * falloff(hit.t); break;
            case BrushKind::Lower: next = cur - op.amount * 1000.0 * falloff(hit.t); break;
            case BrushKind::Flatten:
                next = cur + (op.target_h * 1000.0 - cur) * std::clamp(op.amount * plateau(hit.t), 0.0, 1.0);
                break;
            case BrushKind::Smooth: {
                const int f = canonical_face(c);
                int64_t I, J;
                face_coords(c, f, I, J);
                double sum = 0.0;
                const int64_t nb[4][2] = {{I + 1, J}, {I - 1, J}, {I, J + 1}, {I, J - 1}};
                for (auto& n : nb) {
                    CubeInt q;
                    lattice_point(f, kSampleLevel, n[0], n[1], q);
                    sum += total_mm(q);
                }
                next = cur + (sum * 0.25 - cur) * std::clamp(op.amount * falloff(hit.t), 0.0, 1.0);
                break;
            }
        }
        const int64_t cm = std::clamp<int64_t>(std::llround((next - (double)base_mm) / 10.0), -32768, 32767);
        if (cm == old_cm) continue;
        for (const TileSample& ts : containing_tiles(c)) {
            const uint64_t k = tile_key(ts.tile);
            auto it = changes.find(k);
            if (it == changes.end()) {
                const Raster* r = current.find(k);
                it = changes.emplace(k, r ? *r : Raster((size_t)kRasterSize, 0)).first;
            }
            it->second[(size_t)ts.rj * kChunkSamples + ts.ri] = (int16_t)cm;
        }
    }
    return changes;
}

void apply_changes(EditSet& edits, const std::map<uint64_t, Raster>& changes) {
    for (auto& [k, r] : changes) edits.set(k, r);
}

}  // namespace forge
