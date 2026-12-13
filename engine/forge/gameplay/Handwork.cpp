#include "forge/gameplay/Handwork.hpp"

#include <algorithm>
#include <cmath>

#include "forge/geo/Vec.hpp"

namespace forge::play {

double balance_point(const Timber& t) {
    if (t.shape == Shape::Sawn) return .5;
    const double a = t.a_mm, b = t.b_mm, sum = a * a + a * b + b * b;  // a cone cut off at both ends
    return sum > 0 ? .25 * (a * a + 2 * a * b + 3 * b * b) / sum : .5;
}

Handling handling(const Timber& t, double mass_kg, const HandlingRules& r, double energy, int end) {
    Handling h;
    h.mass_kg = mass_kg;
    const double length = t.length_mm * .001, thick = t.a_mm * .001;
    h.felt_kg = mass_kg * (1 + r.long_share * std::max(0., length - r.long_m) + r.thick_share * std::max(0., thick - r.thick_m));
    const double at = balance_point(t);
    h.lift_kg[0] = mass_kg * (1 - at), h.lift_kg[1] = mass_kg * at;
    h.end = end == 0 || end == 1 ? end : h.lift_kg[1] < h.lift_kg[0] - 1e-9 ? 1 : 0;
    const double able = r.tired_share + (1 - r.tired_share) * std::clamp(energy / r.tired_from, 0., 1.);
    const double lift = h.lift_kg[h.end];
    if (h.felt_kg <= r.carry_kg * able) {
        h.grip = Grip::Carry;
        h.effort = h.felt_kg / r.carry_kg;
        h.pace = 1 - r.carry_slow * h.effort;
        h.run = h.felt_kg <= r.light_kg;
    } else if (lift <= r.lift_kg * able) {
        h.grip = Grip::Drag;
        h.effort = lift / r.lift_kg;
        h.pace = r.drag_pace - r.drag_slow * h.effort;
        h.run = false;
    } else {
        h.grip = Grip::Rope;
        h.effort = 1, h.pace = 0, h.run = false;
    }
    return h;
}

int32_t strokes_for(Work w, const Timber& t, double section_cm2, int64_t amount, bool stone) {
    const double across = 20 * std::sqrt(std::max(0., section_cm2) / kPi);  // mm, of a round piece with the same section
    const StrokeRules r;
    double n = 1;
    int low = 1, high = 9;
    switch (w) {
        case Work::Crosscut: n = 1 + across / 60, low = 2; break;
        case Work::Limb: n = 1 + std::ceil(amount / 8.), high = 4; break;
        case Work::Cleave: n = 1 + t.a_mm / 150. + t.length_mm / 2500., low = 2, high = 5; break;
        case Work::Firewood: n = 1 + amount / 4., low = 2, high = 5; break;
        case Work::Boards: n = 3 + amount / 3., low = 4; break;
    }
    const int strokes = std::clamp((int)std::lround(n), low, high);
    return stone && w != Work::Crosscut && w != Work::Boards ? (int)std::ceil(strokes * r.stone_axe) : strokes;
}

}  // namespace forge::play
