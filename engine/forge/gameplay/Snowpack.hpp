#pragma once

#include <algorithm>
#include <cmath>

namespace forge::play {

// Metres of loose snow above the original ground. A boot compresses the layer.
// A rake clears a rectangle and leaves a low ridge around the perimeter.
struct Snowpack {
    static constexpr double full = .24;
    double base, remaining, ridge = 0;

    explicit Snowpack(double cover) : base(full * std::clamp(cover,0.,1.)), remaining(base) {}
    void mark(double across, double along, bool rake) {
        const double d = rake ? std::max(std::abs(across)/.64,std::abs(along)/.53)
                              : std::hypot(across/.135,along/.22);
        const double edge = std::clamp((d-.65)/.52,0.,1.);
        remaining = std::min(remaining, base * (1.-(rake?1.:.48)*(1.-edge)));
        if (rake) ridge = std::max(ridge, base*.27*std::max(0.,1.-std::abs(d-1.25)*3.2));
    }
    double depth() const { return remaining + (remaining>=base*.99 ? ridge : 0.); }
    double pace() const { return 1.-std::min(.44,1.55*depth()); }
};
}  // namespace forge::play
