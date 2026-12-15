#include "forge/gameplay/Archery.hpp"

#include <algorithm>
#include <cmath>

#include "forge/geo/Hash.hpp"

namespace forge::play {
namespace {
constexpr double kTick = 1 / 60., kGravity = 9.81, kFull = 45;  // a full shot leaves at about this many metres a second
double square(double v) { return v * v; }
double smooth(double v) { v = std::clamp(v, 0., 1.); return v * v * (3 - 2 * v); }
}  // namespace

const std::vector<BowDef>& bows() {
    static const std::vector<BowDef> list = [] {
        std::vector<BowDef> v(1);
        v[0].id = item::Bow, v[0].name = "Longbow", v[0].arrows = {item::Arrow};
        return v;
    }();
    return list;
}
const std::vector<ArrowDef>& arrows() {
    static const std::vector<ArrowDef> list = [] {
        std::vector<ArrowDef> v(1);
        v[0].id = item::Arrow, v[0].name = "Arrow";
        return v;
    }();
    return list;
}
const BowDef* find_bow(ItemId id) {
    for (const BowDef& b : bows()) if (b.id == id) return &b;
    return nullptr;
}
const ArrowDef* find_arrow(ItemId id) {
    for (const ArrowDef& a : arrows()) if (a.id == id) return &a;
    return nullptr;
}

double arrow_speed(const BowDef& b, const ArrowDef& a, double draw, double worn) {
    draw = std::clamp(draw, 0., 1.);
    // The limbs pull a little harder early on than a plain spring does.
    const double stored = .5 * b.draw_n * (b.draw_m - b.brace_m) * 1.15 * draw * draw;
    return std::sqrt(2 * stored * b.efficiency * (1 - .18 * smooth((worn - .6) / .4)) / (a.mass_kg + b.limb_kg));
}
double string_back(const BowDef& b, double draw) { return b.brace_m + (b.draw_m - b.brace_m) * std::clamp(draw, 0., 1.); }
LimbPoint limb_point(const BowDef& b, double bend, double u) {
    // Stiff in the hand, then bending evenly and a little more towards the tip, as a longbow does.
    constexpr int kParts = 48;
    const double half = b.length_m * .5 * 1.012;
    const int n = std::max(1, (int)std::ceil(std::clamp(u, 0., 1.) * kParts));
    const double h = std::clamp(u, 0., 1.) / n;
    auto turn = [&](double at) { return bend * std::pow(std::max(0., (at - .06) / .94), 1.12); };
    LimbPoint p;
    for (int i = 0; i < n; ++i) {
        const double t = turn((i + .5) * h);
        p.y += std::cos(t) * h * half, p.z += std::sin(t) * h * half;
    }
    p.turn = turn(n * h);
    return p;
}
BowShape bow_shape(const BowDef& b, double back) {
    // At rest the string is straight from tip to tip and stands at the brace height.
    auto solve = [&](double low, double high, auto over) {
        for (int i = 0; i < 40; ++i) {
            const double mid = (low + high) * .5;
            (over(limb_point(b, mid, 1)) ? high : low) = mid;
        }
        return (low + high) * .5;
    };
    const double rest = solve(0, 1.4, [&](const LimbPoint& p) { return p.z > b.brace_m; });
    BowShape s;
    s.string_half = limb_point(b, rest, 1).y;
    s.bend = solve(rest, 2.1, [&](const LimbPoint& p) { return std::hypot(p.y, back - p.z) < s.string_half; });
    const LimbPoint tip = limb_point(b, s.bend, 1);
    s.tip_y = tip.y, s.tip_z = tip.z;
    return s;
}
double bow_spread(const BowState& s, const BowDef& b, bool tired, double speed_mps) {
    const double settled = s.phase == BowPhase::Hold ? smooth(double(s.ticks) / b.settle_ticks) : 0;
    const double wild = std::max({(1 - settled) * .42, s.strain, std::clamp(speed_mps / 3.2, 0., 1.) * .85, tired ? .5 : 0.});
    return b.steady_deg + (b.loose_deg - b.steady_deg) * wild;
}
int arrow_damage(const ArrowDef& a, double speed, double vital) {
    if (speed < 9) return 0;  // it does not go in
    return std::max(1, (int)std::lround(62 * a.damage * a.mass_kg * speed * vital));
}

BowTurn step_bow(BowState& s, const BowDef& b, ItemId next, int64_t left, const BowInput& in, double speed_mps) {
    BowTurn out;
    auto go = [&](BowPhase p) { s.phase = p, s.ticks = 0; };
    if (!in.held || (s.bow != kEmptyHands && s.bow != b.id)) {  // put away: the arrow goes back in the quiver
        s = {};
        if (!in.held) return out;
    }
    s.bow = b.id;
    ++s.ticks;
    switch (s.phase) {
        case BowPhase::Idle:
            s.draw = s.strain = 0;
            if (s.ticks < 14) break;
            if (left > 0) s.arrow = next, go(BowPhase::Nock);
            else if (in.pull && s.ticks % 60 == 14) out.empty = true;
            break;
        case BowPhase::Nock:
            if (left <= 0) { s.arrow = kEmptyHands, go(BowPhase::Idle); break; }
            if (s.ticks >= b.nock_ticks) out.nock = true, go(BowPhase::Ready);
            break;
        case BowPhase::Ready:
            if (left <= 0) { s.arrow = kEmptyHands, go(BowPhase::Idle); break; }
            if (in.pull && !in.ease) out.start = true, go(BowPhase::Draw);
            break;
        case BowPhase::Draw: {
            if (in.ease) { go(BowPhase::Lower); break; }
            if (!in.pull) {
                if (s.draw < b.least) { go(BowPhase::Lower); break; }
                out.loose = true;
                break;
            }
            const double was = s.draw, most = in.tired ? .62 : 1;
            // Quick at first, slower as the weight comes on.
            s.draw = std::min(most, s.draw + (1.55 - 1.1 * s.draw) / b.draw_ticks);
            out.cost = (int32_t)std::lround(b.draw_cost * (square(s.draw) - square(was)));
            if (s.draw >= most) go(BowPhase::Hold);
            break;
        }
        case BowPhase::Hold:
            if (in.ease) { go(BowPhase::Lower); break; }
            if (!in.pull) { out.loose = true; break; }
            s.strain = smooth(double(s.ticks - (in.tired ? b.hold_ticks / 3 : b.hold_ticks)) / 180);
            out.cost = s.ticks % 60 == 0 ? b.hold_cost : 0;
            // Nobody holds it for ever: the string creeps forward.
            if (s.strain >= 1) s.draw = std::max(.55, s.draw - .0012);
            break;
        case BowPhase::Loose:
            s.draw = 0;
            if (s.ticks >= 16) go(BowPhase::Idle), s.ticks = 13;
            break;
        case BowPhase::Lower:
            s.draw = std::max(0., s.draw - 1.6 / b.draw_ticks);
            if (s.draw <= 0) out.eased = true, s.strain = 0, go(BowPhase::Ready);
            else if (in.pull && !in.ease && s.ticks > 12) go(BowPhase::Draw);
            break;
    }
    if (out.loose) {
        out.draw = s.draw;
        out.spread_deg = bow_spread(s, b, in.tired, speed_mps);
        s.strain = 0, s.arrow = kEmptyHands;
        go(BowPhase::Loose);
    }
    return out;
}

const char* struck_name(Struck s) {
    constexpr const char* names[] = {"", "wood", "soil", "stone", "flesh", "water", "cloth", "metal"};
    return names[(size_t)s];
}

DVec3 scatter(const DVec3& aim, double spread_deg, uint64_t seed) {
    const DVec3 f = normalize(aim), up = std::abs(f.y) < .95 ? DVec3{0, 1, 0} : DVec3{1, 0, 0};
    const DVec3 x = normalize(cross(f, up)), y = cross(x, f);
    const double off = std::tan(spread_deg * 3.14159265358979 / 180) * std::sqrt(hash01(mix64(seed)));
    const double turn = 6.28318530717959 * hash01(mix64(seed ^ 0xA22031ull));
    return normalize(f + x * (off * std::cos(turn)) + y * (off * std::sin(turn)));
}

bool fly(Flight& f, const ArrowWorld& w, const DVec3& wind, uint64_t seed, Landing& out) {
    const ArrowDef* a = find_arrow(f.item);
    if (!a || f.done) return f.done = true;
    f.was = f.p;
    const DVec3 air = f.v - wind;
    f.v = f.v + (DVec3{0, -kGravity, 0} - air * (a->drag * length(air))) * kTick;
    const DVec3 to = f.p + f.v * kTick;
    ++f.ticks;
    out = {};
    out.flight = f.id;
    const double speed = length(f.v);
    ArrowHit h = w.strike ? w.strike(f.p, to) : ArrowHit{};
    if (h.what == Struck::Nothing) {
        f.p = to;
        if (f.ticks < 60 * 14) return false;
        out.hit.at = f.p, out.way = speed > 1e-6 ? f.v * (1 / speed) : DVec3{0, -1, 0};
        return f.done = true;  // out of the world
    }
    const DVec3 way = speed > 1e-6 ? f.v * (1 / speed) : DVec3{0, -1, 0};
    const double square_on = std::abs(dot(way, h.normal)), force = std::clamp(speed / kFull, 0., 1.3);
    out.hit = h, out.way = way, out.speed = speed;
    f.p = h.at;
    const bool hard = h.what == Struck::Stone || h.what == Struck::Metal;
    if (hard && hash01(mix64(seed ^ (uint64_t)f.ticks)) < a->snaps * force * force * (.35 + .65 * square_on)) {
        out.broke = true;
        return f.done = true;
    }
    const bool skims = square_on < (h.what == Struck::Wood ? .2 : h.what == Struck::Soil ? .1 : 0.) && speed > 6;
    const bool spent = speed < 7 && h.what != Struck::Flesh && h.what != Struck::Water;
    if ((hard || skims) && !spent) {  // it goes on, with what is left
        DVec3 back = f.v - h.normal * (2 * dot(f.v, h.normal));
        f.v = (back - h.normal * (dot(back, h.normal) * .45)) * (skims ? .55 : .2);
        f.p = h.at + h.normal * .02;
        if (f.ticks > 60 * 10) return f.done = true;
        out.glanced = true;
        return false;
    }
    if (spent || hard) {  // it lies where it fell
        DVec3 flat = way - h.normal * dot(way, h.normal);
        out.way = length(flat) > 1e-3 ? normalize(flat) : normalize(cross(h.normal, DVec3{.31, 0, .95}));
        out.glanced = true;
        f.p = h.at + h.normal * (a->thick_m * .5);
        out.hit.at = f.p;
        return f.done = true;
    }
    const double soft = h.what == Struck::Soil ? 2.2 : h.what == Struck::Flesh ? 3.4 : h.what == Struck::Cloth ? 2.6 : 1;
    out.depth = std::min(a->length_m * .55, a->bite_m * soft * force * (.4 + .6 * square_on));
    f.p = h.at + way * out.depth;
    return f.done = true;
}

}  // namespace forge::play
