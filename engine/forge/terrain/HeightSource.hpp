#pragma once
// Height sources. Heights are canonical integer millimetres per lattice point: every tile that contains
// a point gets exactly the same value (S2, contract A2).
#include <cstdint>

#include "forge/geo/CubeTile.hpp"

namespace forge {

struct HeightSource {
    virtual ~HeightSource() = default;
    // Height above the WGS84 ellipsoid in millimetres. p.level must be <= 28.
    virtual int32_t height_mm(const CubeInt& p) const = 0;
};

// Deterministic synthetic hills and valleys: 3D value-noise octaves over the integer cube coordinates.
// Uses only integer hashing and basic IEEE arithmetic (no transcendental functions), so results are
// reproducible across builds. Generator "terrain.synthetic" 1.0.
class SyntheticHeight final : public HeightSource {
public:
    static constexpr const char* kGenerator = "terrain.synthetic";
    static constexpr int kMajor = 1;
    static constexpr int kMinor = 0;

    explicit SyntheticHeight(uint64_t seed) : seed_(seed) {}
    int32_t height_mm(const CubeInt& p) const override;
    uint64_t seed() const { return seed_; }

private:
    uint64_t seed_;
};

}  // namespace forge
