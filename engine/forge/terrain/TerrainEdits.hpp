#pragma once
// Persistent terrain edits (S2, S6). Truth is a per-tile raster of height deltas in centimetres, one per
// canonical chunk sample (129 x 129, index j * 129 + i). Samples shared by several tiles hold the same
// value in every tile's raster; the canonical owner tile's raster is the one read.
#include <cstdint>
#include <map>
#include <vector>

#include "forge/geo/CubeTile.hpp"
#include "forge/terrain/HeightSource.hpp"

namespace forge {

enum class BrushKind : uint8_t { Raise = 1, Lower = 2, Flatten = 3, Smooth = 4 };

struct BrushOp {
    BrushKind kind = BrushKind::Raise;
    DVec3 center;            // ECEF; only its foot point on the ellipsoid matters
    double radius = 10.0;    // metres along the surface
    double amount = 1.0;     // Raise/Lower: metres at the centre. Flatten/Smooth: strength 0..1
    double target_h = 0.0;   // Flatten: target height above the ellipsoid (m)
};

using Raster = std::vector<int16_t>;  // kChunkSamples * kChunkSamples centimetres
constexpr int kRasterSize = kChunkSamples * kChunkSamples;

// Owner tile of a chunk-lattice point (level kSampleLevel) and the point's index in that tile's raster.
Tile owner_tile(const CubeInt& p, int& ri, int& rj);

struct TileSample {
    Tile tile;
    int ri, rj;
};
// Every chunk tile whose 129 x 129 samples include p (1 to 4 on a face, up to 6 on cube edges/corners).
std::vector<TileSample> containing_tiles(const CubeInt& p);

class EditSet {
public:
    const Raster* find(uint64_t tile_key) const;
    void set(uint64_t tile_key, Raster r);
    // Delta at a chunk-lattice point in millimetres (0 where there is no edit).
    int32_t delta_mm(const CubeInt& p) const;
    const std::map<uint64_t, Raster>& rasters() const { return rasters_; }
    // Order-independent hash of all rasters: sum of row hashes mod 2^64.
    uint64_t state_hash() const;
    static uint64_t row_hash(uint64_t tile_key, const Raster& r);

private:
    std::map<uint64_t, Raster> rasters_;
};

// Base height plus edits. Edits apply only at chunk-lattice points.
class EditedHeight final : public HeightSource {
public:
    EditedHeight(const HeightSource& base, const EditSet& edits) : base_(base), edits_(edits) {}
    int32_t height_mm(const CubeInt& p) const override;

private:
    const HeightSource& base_;
    const EditSet& edits_;
};

// Chunk tiles whose area may contain samples within the brush radius.
std::vector<Tile> brush_tiles(const BrushOp& op);
// New full rasters for every tile the brush changes, computed from the current state only (the current
// set is not modified). Deterministic for a given build.
std::map<uint64_t, Raster> compute_brush(const BrushOp& op, const HeightSource& base, const EditSet& current);
void apply_changes(EditSet& edits, const std::map<uint64_t, Raster>& changes);

}  // namespace forge
