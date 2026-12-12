#pragma once
// A single bounded, immutable M2 region. The loader must verify the world pin,
// manifest, source policy and payload hashes before handing over decoded tiles.
#include <unordered_map>
#include <vector>

#include "forge/terrain/HeightSource.hpp"

namespace forge {

class BakedHeight final : public HeightSource {
public:
    static constexpr const char* kGenerator = "terrain.baked";
    static constexpr int kMajor = 1;
    static constexpr int kMinor = 0;
    static constexpr size_t kMaxTiles = 1024;  // M2 pilot, ~98 MiB of immutable samples at the limit

    struct Chunk {
        std::vector<int32_t> millimetres;
        std::vector<uint16_t> blend;  // 0 = unchanged synthetic, 65535 = entirely regional
    };
    using Region = std::unordered_map<uint64_t, Chunk>;

    // Throws invalid_argument before exposure to stream workers on any bad edge or field.
    BakedHeight(uint64_t seed, Region region);
    int32_t height_mm(const CubeInt& p) const override;

private:
    SyntheticHeight outside_;
    Region region_;
    int face_ = 0;
};

}  // namespace forge
