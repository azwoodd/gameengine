#include "forge/gameplay/TreeFall.hpp"

#include <algorithm>

namespace forge::play {

namespace {
constexpr double kTick = 1 / 240.0;

// Where a stem leaning at `tilt` in `dir` crosses the line of an upright trunk.
struct Crossing {
    bool touches = false;
    double q = 0, h = 0;            // metres along the stem, height on the neighbour
    double side = 0, reach = 0;     // sideways distance, and the distance at which they touch
};
Crossing cross_trunk(const Stem& s, const FallRules& r, const DVec3& butt, const DVec3& dir, double tilt, const Trunk& t) {
    Crossing c;
    const DVec3 d = t.foot - butt;
    const double along = d.x * dir.x + d.z * dir.z;
    c.side = d.x * -dir.z + d.z * dir.x;
    if (along <= .05 || std::sin(tilt) < 1e-6) return c;
    c.q = along / std::sin(tilt);
    c.h = butt.y + c.q * std::cos(tilt) - t.foot.y;
    if (c.q > s.length || c.h <= 0 || c.h >= t.height) return c;
    if (s.radius_at(c.q) < r.twig_m || t.radius_at(c.h) < r.twig_m) return c;
    const double soft = (c.q > s.crown_from ? s.crown_radius : 0) + (c.h > t.bole ? t.crown : 0);
    c.reach = s.radius_at(c.q) + t.radius_at(c.h) + r.crown_grip * soft;
    c.touches = std::abs(c.side) <= c.reach;
    return c;
}

double balance_point(const Stem& s) { return s.length / 4; }  // centre of mass of a cone, from the butt

bool holds(const Stem& s, const FallRules& r, const Trunk& t, const Crossing& c, double tilt, double speed) {
    const double lean = s.mass_kg * r.gravity * balance_point(s) * std::sin(tilt) / c.q * std::cos(tilt);  // sideways push
    const double d = 2 * t.radius, second = kPi / 64 * d * d * d * d;
    const double stiff = 3 * r.bend_stiffness * second / (c.h * c.h * c.h);
    const double energy = r.impact_share * .05 * s.mass_kg * s.length * s.length * speed * speed;  // I = m L^2 / 10
    return (std::sqrt(2 * stiff * energy) + lean) * c.h <= r.bend_strength * kPi / 32 * d * d * d;
}

DVec3 leaning(const DVec3& dir, double tilt) { return dir * std::sin(tilt) + DVec3{0, std::cos(tilt), 0}; }
}  // namespace

FallPose lay_down(const FieldWorld& w, const Stem& s, const DVec3& butt, const DVec3& direction) {
    const DVec3 dir = normalize(flattened(direction));
    FallPose p;
    // The butt lies on the ground, or on the stump it came from when that is higher.
    p.butt = {butt.x, std::max(butt.y, w.ground(butt.x, butt.z) + s.butt_radius), butt.z};
    double slope = -4;  // rise over run: the steepest line any point of the ground asks for
    const int n = std::max(24, (int)std::ceil(s.length / .2));
    for (int i = 1; i <= n; ++i) {
        const double d = s.length * i / n;
        const DVec3 at = p.butt + dir * d;
        const double need = (w.ground(at.x, at.z) + s.radius_at(d) - p.butt.y) / d;
        if (need > slope && d * std::hypot(1, need) <= s.length + .02) slope = need;
    }
    p.axis = normalize(dir + DVec3{0, slope, 0});
    return p;
}

RestLine rest_line(const std::vector<double>& need, double balance) {
    const int n = (int)need.size();
    if (n < 2) return {n ? need[0] : 0, 0};
    std::vector<int> hull;  // from above: the line rests on one of its edges
    for (int i = 0; i < n; ++i) {
        while (hull.size() > 1) {
            const int a = hull[hull.size() - 2], b = hull.back();
            if ((need[(size_t)b] - need[(size_t)a]) * (i - a) > (need[(size_t)i] - need[(size_t)a]) * (b - a)) break;
            hull.pop_back();
        }
        hull.push_back(i);
    }
    const double at = std::clamp(balance, 0., 1.) * (n - 1);
    size_t k = 1;
    while (k + 1 < hull.size() && hull[k] < at) ++k;
    const int a = hull[k - 1], b = hull[k];
    const double slope = (need[(size_t)b] - need[(size_t)a]) / (b - a);
    return {need[(size_t)a] - slope * a, slope * (n - 1)};
}

FallPose come_to_rest(const Stem& s, const DVec3& pivot, double stump_radius, const DVec3& direction,
                      const std::function<double(double, const DVec3&)>& need) {
    constexpr double kClear = .06, kBalance = .3;  // of a tapering stem with its crown
    const DVec3 dir = normalize(flattened(direction)), from = flattened(pivot) + dir * (stump_radius + kClear);
    const int n = std::max(24, (int)std::ceil(s.length / .05));
    std::vector<double> heights((size_t)n + 1);
    RestLine line;
    double reach = s.length, slope = 0;  // in plan: shorter when it lies on a slope
    for (int pass = 0; pass < 3; ++pass) {
        for (int i = 0; i <= n; ++i) heights[(size_t)i] = need(s.length * i / n, from + dir * (reach * i / n));
        line = rest_line(heights, kBalance);
        slope = line.rise / reach;
        reach = s.length / std::hypot(1, slope);
    }
    FallPose p;
    p.butt = {from.x, line.butt, from.z};
    p.axis = normalize(dir + DVec3{0, slope, 0});
    return p;
}

Fall fell_tree(const FieldWorld& w, const Stem& s, const FallRules& r, const DVec3& pivot, const DVec3& direction,
               const std::vector<uint64_t>& ignore, double from_tilt) {
    Fall f;
    DVec3 dir = normalize(flattened(direction));
    std::vector<Trunk> near = w.trunks(pivot.x, pivot.z, s.length + 2);
    std::sort(near.begin(), near.end(), [](const Trunk& a, const Trunk& b) { return a.key < b.key; });
    std::erase_if(near, [&](const Trunk& t) {
        return flat_length(t.foot - pivot) < .05 || std::find(ignore.begin(), ignore.end(), t.key) != ignore.end();
    });
    double tilt = std::max(from_tilt, r.start_tilt), speed = 0;
    // Trees it already overlaps where it starts cannot catch it.
    std::erase_if(near, [&](const Trunk& t) { return cross_trunk(s, r, pivot, dir, tilt, t).touches; });

    FallPose ground = lay_down(w, s, pivot, dir);
    double stop = std::acos(std::clamp(ground.axis.y, -1.0, 1.0));
    double t = 0;
    for (int step = 0; tilt < stop && step < 240 * 60; ++step) {
        if (step % 8 == 0) f.track.push_back({t, pivot, leaning(dir, tilt)});
        // Hinged cone: torque m g L/4 sin, inertia m L^2/10.
        speed += (2.5 * r.gravity * std::sin(tilt) / s.length - r.crown_drag * speed) * kTick;
        tilt += speed * kTick;
        t += kTick;
        for (size_t i = 0; i < near.size(); ++i) {
            const Crossing c = cross_trunk(s, r, pivot, dir, tilt, near[i]);
            if (!c.touches) continue;
            const double part = std::min(.999, std::abs(c.side) / c.reach);
            const bool central = part / std::sqrt(1 - part * part) <= r.hold_slip;
            if (central && holds(s, r, near[i], c, tilt, speed)) {
                f.end = FallEnd::Lodged;
                f.holder = near[i].key;
                f.held_at = c.q;
                f.rest = {t, pivot, leaning(dir, tilt)};
                f.speed = speed;
                f.track.push_back(f.rest);
                return f;
            }
            f.brushed.push_back(near[i].key);
            if (central) {
                speed *= std::sqrt(1 - r.push_loss);
            } else {  // slides off: turn just enough to clear the trunk, away from it
                const double along = (near[i].foot.x - pivot.x) * dir.x + (near[i].foot.z - pivot.z) * dir.z;
                const double turn = (c.reach - std::abs(c.side) + .05) / along * (c.side > 0 ? -1 : 1);
                dir = normalize(dir + DVec3{-dir.z, 0, dir.x} * std::tan(std::clamp(turn, -.6, .6)));
                speed *= .9;
                ground = lay_down(w, s, pivot, dir);
                stop = std::acos(std::clamp(ground.axis.y, -1.0, 1.0));
            }
            near.erase(near.begin() + (std::ptrdiff_t)i);
            break;
        }
    }
    ground.seconds = t;
    f.rest = ground;
    f.speed = speed;
    f.track.push_back(f.rest);
    return f;
}

Fall holder_gone(const FieldWorld& w, const Stem& s, const FallRules& r, const Fall& hung) {
    std::vector<uint64_t> ignore = hung.brushed;
    ignore.push_back(hung.holder);
    return fell_tree(w, s, r, hung.rest.butt, hung.rest.axis, ignore, std::acos(std::clamp(hung.rest.axis.y, -1.0, 1.0)));
}

double pull_force(const Stem& s, const FallRules& r, const Fall& hung) {
    // The holder carries the share of the weight that the lever gives it. The butt carries the rest.
    const double share = std::clamp(balance_point(s) / std::max(hung.held_at, .1), 0.0, 1.0);
    return r.drag_friction * s.mass_kg * r.gravity * (1 - share * (1 - hung.rest.axis.y * hung.rest.axis.y));
}

Fall pull_butt(const FieldWorld& w, const Stem& s, const FallRules& r, const Fall& hung, double metres) {
    const DVec3 dir = normalize(flattened(hung.rest.axis));
    const DVec3 caught = hung.rest.butt + hung.rest.axis * hung.held_at;  // stays at its height on the holder
    const DVec3 back = hung.rest.butt - dir * std::max(0.0, metres);
    const DVec3 butt{back.x, w.ground(back.x, back.z) + s.butt_radius, back.z};
    const DVec3 lean = caught - butt;
    Fall f = hung;
    f.track.clear();
    if (length(lean) < s.length && lean.y > r.free_below_m) {
        f.held_at = length(lean);
        f.rest = {0, butt, normalize(lean)};
        f.speed = 0;
        return f;
    }
    Fall free = hung;
    free.rest = {0, butt, normalize(lean)};
    return holder_gone(w, s, r, free);
}

Fall cut_butt(const FieldWorld& w, Stem& s, const FallRules& r, const Fall& hung, double metres) {
    const double cut = std::clamp(metres, 0.0, s.length * .9);
    const DVec3 up = hung.rest.butt + hung.rest.axis * cut;
    const double taper = s.radius_at(cut), kept = 1 - cut / s.length;
    s.mass_kg *= kept * kept * kept;  // a cone
    s.butt_radius = taper;
    s.length -= cut;
    s.crown_from = std::max(0.0, s.crown_from - cut);
    Fall f = hung;
    f.track.clear();
    f.rest.seconds = 0;
    f.rest.butt = {up.x, w.ground(up.x, up.z) + s.butt_radius, up.z};  // straight down
    f.held_at = hung.held_at - cut;
    f.speed = 0;
    const DVec3 caught = f.rest.butt + f.rest.axis * std::max(f.held_at, 0.0);
    if (f.held_at > .5 && caught.y - w.ground(caught.x, caught.z) > r.free_below_m) return f;
    return holder_gone(w, s, r, f);
}

}  // namespace forge::play
