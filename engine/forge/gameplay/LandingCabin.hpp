#pragma once
#include "forge/geo/Frames.hpp"
#include <cmath>

namespace forge::play {
// Farms allocate groups of four and only use the first three IDs. This single
// building has no garden or loot chest. Keep its identity stable across visits.
inline constexpr uint32_t kLandingCabin = 0x8e414703u;
inline bool niagara_landing(const LocalFrame& frame) {
    constexpr double radians = 3.141592653589793 / 180.;
    static const auto here = LocalFrame::at_geodetic(43.094823*radians,-79.036943*radians,0.);
    const auto p=here.to_local(frame.origin);
    return std::hypot(p.x,p.z)<1. && std::abs(p.y)<12000.;
}
} // namespace forge::play
