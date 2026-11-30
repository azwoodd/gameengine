// Ambient pedestrians (V1.2): walk lines along the pavements of the revision's road features (one each side,
// 1.3 m behind the kerb) and along footways/paths. Pedestrians are kinematic (no physics bodies): they follow a
// line on the ground, turn onto a line that starts nearby at its end (else walk back), and wait for the player
// or a vehicle in their way. Runtime axes: +X east, +Y up, -Z north.
#pragma once
#include "core/Math.hpp"

#include <utility>
#include <vector>

namespace bm {

struct RoadRecord;

struct WalkLine {
    std::vector<DVec3> pts;
    std::vector<double> s;  // cumulative plan length
    double length() const { return s.empty() ? 0.0 : s.back(); }
};

struct WalkNetwork {
    std::vector<WalkLine> lines;
    void build(const std::vector<RoadRecord>& roads);
    DVec3 point_at(int line, double s) const;
    DVec3 direction_at(int line, double s) const;  // unit plan direction along increasing s
    // Line ends within r (plan) of p: (line, true = its start / false = its end).
    std::vector<std::pair<int, bool>> ends_near(const DVec3& p, double r, int except = -1) const;
    bool empty() const { return lines.empty(); }
};

}  // namespace bm
