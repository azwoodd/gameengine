#include "forge/gameplay/Timber.hpp"

#include <algorithm>

namespace forge::play {

int64_t frustum_cm3(int64_t length_mm, int64_t d1_mm, int64_t d2_mm) {
    const int64_t s = d1_mm * d1_mm + d1_mm * d2_mm + d2_mm * d2_mm;
    return 355 * length_mm * s / (113LL * 12 * 1000);
}

StemCut cut_stem(const eco::TreeDimensions& d, const TimberRules& r) {
    StemCut out;
    const int64_t H = d.height_mm, cut = r.cut_height_mm;
    if (H <= 1300 || H <= cut || d.dbh_mm <= 0) return out;
    // Linear taper through the DBH at 1.3 m to zero at the tip; diameter at the cut:
    const int64_t d_cut = (int64_t)d.dbh_mm * (H - cut) / (H - 1300);
    auto diameter = [&](int64_t z) { return d_cut * (H - z) / (H - cut); };  // floor: never above the taper
    out.total_cm3 = frustum_cm3(H - cut, d_cut, 0);
    if (d_cut > r.top_diameter_mm) {
        const int64_t z_top = H - (int64_t)r.top_diameter_mm * (H - cut) / d_cut;  // diameter falls to the top size
        int64_t z = cut;
        for (int32_t index = 0; z_top - z >= r.min_piece_mm; ++index) {
            const int64_t len = std::min<int64_t>(r.piece_length_mm, z_top - z);
            Piece p;
            p.index = index;
            p.length_mm = (int32_t)len;
            p.large_mm = (int32_t)diameter(z);
            p.small_mm = (int32_t)diameter(z + len);
            p.volume_cm3 = frustum_cm3(len, p.large_mm, p.small_mm);
            out.pieces.push_back(p);
            z += len;
        }
    }
    int64_t sum = 0;
    for (const Piece& p : out.pieces) sum += p.volume_cm3;
    out.waste_cm3 = out.total_cm3 - sum;
    return out;
}

}  // namespace forge::play
