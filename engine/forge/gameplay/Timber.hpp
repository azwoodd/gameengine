#pragma once
// Timber from a felled stem in integer units (S8, D-25). Lengths and diameters are millimetres, volumes
// cubic centimetres. The stem is a cone from the cut to the tip; pieces are frustums cut upwards from the
// cut until the stem is thinner than the top diameter. Waste is the rest (tip and rounding), so for every
// tree: total = pieces + waste exactly. Branch and crown wood are not modelled yet.
#include <cstdint>
#include <vector>

#include "forge/ecology/TreeStand.hpp"
#include "forge/gameplay/Uuid7.hpp"

namespace forge::play {

struct TimberRules {  // test values, tuned later with the owner
    int32_t cut_height_mm = 300;
    int32_t piece_length_mm = 2000;
    int32_t min_piece_mm = 500;
    int32_t top_diameter_mm = 70;
};

struct Piece {
    Uuid id;                 // owned entity (UUIDv7), assigned when the stem settles
    int32_t index = 0;       // from the butt upwards
    int32_t length_mm = 0;
    int32_t large_mm = 0;    // diameter at the lower end
    int32_t small_mm = 0;    // diameter at the upper end
    int64_t volume_cm3 = 0;
    bool operator==(const Piece&) const = default;
};

struct StemCut {
    int64_t total_cm3 = 0;   // whole stem from the cut to the tip
    int64_t waste_cm3 = 0;   // total - sum of pieces
    std::vector<Piece> pieces;  // ids left nil
};

// floor(pi * L * (d1^2 + d1 d2 + d2^2) / 12) in cm^3 with pi as 355/113 (integer arithmetic only).
int64_t frustum_cm3(int64_t length_mm, int64_t d1_mm, int64_t d2_mm);
StemCut cut_stem(const eco::TreeDimensions& d, const TimberRules& r);

}  // namespace forge::play
