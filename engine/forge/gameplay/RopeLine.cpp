#include "forge/gameplay/RopeLine.hpp"

#include <algorithm>

namespace forge::play {

bool FieldWorld::push_out(const DVec3& a, const DVec3& b, double r, DVec3& out) const {
    const DVec3 mid = (a + b) * .5;
    const double reach = forge::length(b - a) * .5 + r;
    bool hit = false;
    double most = 0;
    auto against = [&](const DVec3& foot, const DVec3& top, auto&& radius) {
        double u, v;
        const double gap = segment_gap(a, b, foot, top, u, v), thick = radius(v) + r;
        if (gap >= thick || thick - gap <= most) return;
        DVec3 way = lerp3(a, b, u) - lerp3(foot, top, v);
        if (gap < 1e-6) way = cross(b - a, top - foot), way = forge::length(way) > 1e-9 ? way : DVec3{1, 0, 0};
        out = normalize(way) * (thick - gap), most = thick - gap, hit = true;
    };
    for (const Trunk& t : trunks(mid.x, mid.z, reach + 2))
        against(t.foot, t.foot + DVec3{0, t.height, 0}, [&](double v) { return t.radius_at(v * t.height); });
    for (const Stump& s : stumps(mid.x, mid.z, reach + 2))
        against(s.foot, s.foot + DVec3{0, std::max(.01, s.height - s.radius), 0}, [&](double) { return s.radius; });
    for (const Boulder& k : boulders(mid.x, mid.z, reach + 4))
        against(k.centre, k.centre + DVec3{0, .001, 0}, [&](double) { return k.radius; });
    return hit;
}

std::vector<DVec3> RopeLine::path() const {
    std::vector<DVec3> p{a_};
    p.insert(p.end(), pins.begin(), pins.end());
    p.push_back(b_);
    return p;
}

double RopeLine::length() const {
    double sum = 0;
    DVec3 was = a_;
    for (const DVec3& p : pins) sum += forge::length(p - was), was = p;
    return sum + forge::length(b_ - was);
}

double RopeLine::turned() const {
    const auto p = path();
    double sum = 0;
    for (size_t i = 1; i + 1 < p.size(); ++i) {
        const DVec3 in = p[i] - p[i - 1], out = p[i + 1] - p[i];
        const double size = forge::length(in) * forge::length(out);
        if (size > 1e-12) sum += std::acos(std::clamp(dot(in, out) / size, -1.0, 1.0));
    }
    return sum;
}

void RopeLine::follow(const FieldWorld& w, const DVec3& a, const DVec3& b, double clear_a, double clear_b) {
    if (fresh_ || forge::length(a - a_) > 1.5 || forge::length(b - b_) > 1.5) pins.clear(), a_ = a, b_ = b, fresh_ = false;
    const DVec3 a0 = a_, b0 = b_;
    // In short steps, so it comes up against a thin post instead of finding itself on the far side of it.
    const int steps = std::clamp((int)std::ceil(std::max(forge::length(a - a0), forge::length(b - b0)) / .04), 1, 12);
    for (int i = 1; i <= steps; ++i) {
        const double u = i / double(steps);
        a_ = lerp3(a0, a, u), b_ = lerp3(b0, b, u);
        step(w, clear_a, clear_b);
    }
}

void RopeLine::step(const FieldWorld& w, double clear_a, double clear_b) {
    constexpr double kBears = .006, kLeaves = .003, kApart = 2.1 * kRadius;
    constexpr size_t kMost = 120;
    ++round_;
    auto at = [&](size_t i) -> DVec3 { return i == 0 ? a_ : i > pins.size() ? b_ : pins[i - 1]; };
    // How far the stretch between two points of the rope is inside something.
    auto depth = [&](size_t i, size_t j, DVec3& p, DVec3& q, DVec3& out) {
        p = at(i), q = at(j);
        const double size = forge::length(q - p), from = i == 0 ? clear_a : 0, to = j > pins.size() ? clear_b : 0;
        if (size < from + to + .01) return 0.;
        const DVec3 way = (q - p) * (1 / size);
        p = p + way * from, q = q - way * to;
        return w.push_out(p, q, kRadius, out) ? forge::length(out) : 0.;
    };
    // The ends move, the middle of a long winding hardly does: that part takes its turn.
    auto due = [&](size_t i) { return i <= 3 || i + 3 > pins.size() || (i + round_) % 4 == 0; };
    DVec3 p, q, out;
    for (size_t i = 1; i <= pins.size();) {
        if (!due(i)) { ++i; continue; }
        DVec3& pin = pins[i - 1];
        const DVec3 before = at(i - 1), after = at(i + 1);
        double u;
        point_gap(pin, before, after, u);
        // It draws straight, and slips along what it bears on. Never so far at once that it is through a thin post.
        DVec3 slip = (lerp3(before, after, u) - pin) * .5;
        if (const double far = forge::length(slip); far > .6 * kRadius) slip = slip * (.6 * kRadius / far);
        pin = pin + slip;
        const DVec3 run = after - before;
        const double size = forge::length(run);
        if (size > 1e-6) for (size_t j = 1; j <= pins.size(); ++j) {  // turns lie beside each other
            if (j + 3 > i && i + 3 > j) continue;
            DVec3 off = pin - pins[j - 1];
            const DVec3 along = run * (1 / size);
            const double past = dot(off, along);
            if (std::abs(past) > .08) continue;
            off = off - along * past;
            const double gap = forge::length(off);
            if (gap >= kApart) continue;
            DVec3 side = DVec3{0, 1, 0} - along * along.y;
            side = forge::length(side) > .2 ? normalize(side) : DVec3{1, 0, 0};
            const double to = std::abs(dot(off, side)) > .002 ? (dot(off, side) > 0 ? 1. : -1.) : i > j ? 1. : -1.;
            pin = pin + side * (to * (kApart - gap) * .5);
        }
        if (w.push_out(pin, pin, kRadius, out)) pin = pin + out;
        // It comes off when the straight way is clear, and nothing stands between it and that way: on the far side
        // of a post the straight way is clear as well.
        point_gap(pin, before, after, u);
        const DVec3 straight = lerp3(before, after, u);
        const bool off = depth(i - 1, i + 1, p, q, out) <= kLeaves &&
                         (!w.push_out(pin, straight, kRadius, out) || forge::length(out) <= kLeaves);
        if (off) pins.erase(pins.begin() + (std::ptrdiff_t)(i - 1));
        else ++i;
    }
    for (int pass = 0; pass < 3; ++pass) {
        bool added = false;
        for (size_t i = 0; i <= pins.size() && pins.size() < kMost; ++i) {
            if (!due(i) || depth(i, i + 1, p, q, out) <= kBears) continue;
            for (int k = 0; k < 6 && forge::length(q - p) > .1; ++k) {  // which part of it
                const DVec3 mid = (p + q) * .5;
                DVec3 near, far;
                const double x = w.push_out(p, mid, kRadius, near) ? forge::length(near) : 0, y = w.push_out(mid, q, kRadius, far) ? forge::length(far) : 0;
                if (x <= 0 && y <= 0) break;
                if (x >= y) q = mid, out = near;
                else p = mid, out = far;
            }
            DVec3 pin = (p + q) * .5 + out;
            if (w.push_out(pin, pin, kRadius, out)) pin = pin + out;
            pins.insert(pins.begin() + (std::ptrdiff_t)i, pin);
            added = true;
            ++i;
        }
        if (!added) break;
    }
}

}  // namespace forge::play
